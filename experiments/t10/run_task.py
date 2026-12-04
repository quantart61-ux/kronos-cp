#!/usr/bin/env python3 -I
"""T10 runner for ONE task and ONE arm. Records every parameter while it runs (JSON line on stdout).
usage: run_task.py TIER1_DIR COMMIT ARM(slice|full|lookup|rslice|rlookup) MODEL
env:   KRONOS_BASE (default http://127.0.0.1:20128/v1), OMNIROUTE_API_KEY
Judge: the tests the fix commit added (red on the parent) + the whole tests/unit suite (regression).
Edit format: SEARCH/REPLACE blocks (exact text, no line numbers; attempt 2 of the unified-diff format applied 0 of 5, see LESSONS L13).
Validity filter: only governance/ runtime_shield/ harness/; every SEARCH text must occur exactly once in the file.
At most 2 repair rounds (3 model calls). The model never sees the fix commit, only the parent's files."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWED = re.compile(r"^(governance|runtime_shield|harness)/")
SYS = ("You fix a bug so that the given tests pass. Reply with one or more edit blocks and nothing else. Each block is:\n"
       "path/to/file.py\n<<<<<<< SEARCH\n(exact existing lines, enough to be unique)\n=======\n(new lines)\n>>>>>>> REPLACE\n"
       "The SEARCH text must match the file exactly. Never edit tests.")
NEED = re.compile(r"^NEED:\s*(\S+)\s*$", re.M)
NEED_NOTE = ("\n\nIf the excerpt lacks code you need, you may instead reply with only lines `NEED: <path>` (at most 3 files "
             "under governance/, runtime_shield/ or harness/). I will send those files in full. That uses one of your turns.")


def parse_needs(text):
    return NEED.findall(text)[:3]


def read_needed(wt, paths, cap=40000):
    """Whole files for a NEED request, code directories only; each file is cut at cap characters."""
    out = []
    for p in paths:
        full = os.path.join(wt, p)
        if not ALLOWED.match(p) or ".." in p or not os.path.isfile(full):
            out.append(f"===== {p} =====\nnot available (only existing files under governance/, runtime_shield/, harness/)")
            continue
        txt = open(full, encoding="utf-8", errors="replace").read()
        out.append(f"===== {p} =====\n" + (txt[:cap] + "\n... truncated ..." if len(txt) > cap else txt))
    return "\n\n".join(out)


BLOCK = re.compile(r"^([^\n]+)\n<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n>>>>>>> REPLACE", re.S | re.M)


def parse_blocks(text):
    return [(m.group(1).strip().strip("`").strip(), m.group(2), m.group(3)) for m in BLOCK.finditer(text)]


def _ws_match(cur, search, replace):
    """Fallback when the exact SEARCH text is absent: compare whole lines with surrounding whitespace removed.
    Returns (new_text or None, number_of_matches). The replacement is shifted by the indentation difference."""
    cl, sl = cur.split("\n"), search.rstrip("\n").split("\n")
    key = [l.strip() for l in sl]
    j0 = next((k for k, l in enumerate(sl) if l.strip()), None)
    if j0 is None:
        return None, 0
    hits = [i for i in range(len(cl) - len(sl) + 1) if [l.strip() for l in cl[i:i + len(sl)]] == key]
    if len(hits) != 1:
        return None, len(hits)
    i = hits[0]
    fi, si = cl[i + j0][:len(cl[i + j0]) - len(cl[i + j0].lstrip())], sl[j0][:len(sl[j0]) - len(sl[j0].lstrip())]
    rl = replace.rstrip("\n").split("\n") if replace.strip("\n") else []
    if fi.startswith(si):
        add = fi[len(si):]
        rl = [add + l if l.strip() else l for l in rl]
    elif si.startswith(fi):
        cut = si[len(fi):]
        if any(l.strip() and not l.startswith(cut) for l in rl):
            return None, 0
        rl = [l[len(cut):] if l.strip() else l for l in rl]
    else:
        return None, 0          # tabs against spaces: no guess
    return "\n".join(cl[:i] + rl + cl[i + len(sl):]), 1


def apply_blocks(wt, blocks):
    """All or nothing. Returns (status, detail). Files are written only when every block is valid."""
    if not blocks:
        return "NO_BLOCKS", "no SEARCH/REPLACE block found"
    texts = {}
    for path, search, replace in blocks:
        if not ALLOWED.match(path) or ".." in path:
            return "REJECTED_PATH", f"{path}: only governance/, runtime_shield/ or harness/ may be edited"
        full = os.path.join(wt, path)
        if not os.path.isfile(full):
            return "NO_MATCH", (f"no such file {path!r}: the line before <<<<<<< SEARCH must be the bare file path "
                                f"(no colon, no backticks), e.g. governance/audit.py")
        cur = texts.get(path)
        if cur is None:
            cur = open(full, encoding="utf-8").read()
        n = cur.count(search)
        if n == 0:
            fixed, n = _ws_match(cur, search, replace)
            if fixed is None and n == 0:
                return "NO_MATCH", f"{path}: SEARCH text not found: {search[:120]!r}"
            if fixed is not None:
                texts[path] = fixed
                continue
        if n > 1:
            return "AMBIGUOUS_MATCH", f"{path}: SEARCH text occurs {n} times: {search[:120]!r}"
        texts[path] = cur.replace(search, replace, 1)
    for path, cur in texts.items():
        open(os.path.join(wt, path), "w", encoding="utf-8").write(cur)
    return "APPLIED", ""


def sh(cmd, cwd, timeout=900):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)


def flatten(messages):
    """One prompt from a conversation (same layout as manual.py): first user message, then each earlier reply and its feedback."""
    rest = messages[1:]
    parts = [rest[0]["content"]]
    for i in range(1, len(rest) - 1, 2):
        parts.append("\n\n===== YOUR EARLIER REPLY =====\n" + rest[i]["content"] + "\n\n===== FEEDBACK =====\n" + rest[i + 1]["content"])
    return "".join(parts)


def ask_cli(model, messages):
    """The owner's Claude Code as the model: print mode, no tools, empty working directory, no saved session."""
    with tempfile.TemporaryDirectory() as d:
        sysf, empty = os.path.join(d, "system.txt"), os.path.join(d, "empty")
        with open(sysf, "w") as f:
            f.write(messages[0]["content"])
        os.mkdir(empty)
        p = subprocess.run(["claude", "-p", "--model", model, "--tools", "", "--system-prompt-file", sysf,
                                "--output-format", "json", "--max-turns", "1", "--no-session-persistence", "--strict-mcp-config"],
                           input=flatten(messages), capture_output=True, text=True, cwd=empty, timeout=600)
    if p.returncode != 0:
        raise RuntimeError(f"claude exit {p.returncode}: {(p.stderr or p.stdout)[-300:]}")
    j = json.loads(p.stdout)
    if j.get("is_error"):
        raise RuntimeError(f"claude error: {str(j.get('result'))[:300]}")
    u = j.get("usage", {})
    prompt = sum(int(u.get(k, 0) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return j.get("result"), {"prompt_tokens": prompt, "completion_tokens": u.get("output_tokens"), "cost_usd": j.get("total_cost_usd"),
                             "finish_reason": j.get("stop_reason"), "retries": 0, "raw_usage": u}


def ask(model, messages):
    if os.environ.get("KRONOS_BACKEND") == "claude-cli":
        return ask_cli(model, messages)
    body = {**json.loads(os.environ.get("KRONOS_EXTRA", "{}")),       # e.g. {"reasoning": {"enabled": false}}
            "model": model, "messages": messages, "stream": False,
            "max_tokens": int(os.environ.get("KRONOS_MAX_TOKENS", "4000"))}
    req = urllib.request.Request(os.environ.get("KRONOS_BASE", "http://127.0.0.1:20128/v1") + "/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json",
                                          "authorization": "Bearer " + os.environ.get("OMNIROUTE_API_KEY", "")})
    retries = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                j = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:     # free tier: 429 = cool down, then try the same request again
            if e.code != 429 or retries >= 3:
                body = e.read(300).decode("utf-8", "replace") if hasattr(e, "read") else ""
                raise RuntimeError(f"HTTP {e.code} {e.reason}: {body}")
            retries += 1
            time.sleep(float(os.environ.get("KRONOS_RETRY_SLEEP", "30")))
    if "error" in j:
        raise RuntimeError(f"model error: {j['error']}")
    ch = j["choices"][0]
    return ch["message"].get("content"), {**j.get("usage", {}), "finish_reason": ch.get("finish_reason"), "retries": retries}


def full_context(wt):
    out = []
    for root in ("governance", "runtime_shield/src", "harness"):
        for dp, _, fs in os.walk(os.path.join(wt, root)):
            for f in sorted(fs):
                if f.endswith((".py", ".cpp", ".h")):
                    p = os.path.join(dp, f)
                    out.append(f"\n===== {os.path.relpath(p, wt)} =====\n" + open(p, errors="replace").read())
    return "".join(out)


def extract_diff(text):
    m = re.search(r"```(?:diff|patch)?\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip("\n") + "\n"


def overlay_tests(t1, c, wt):
    """Copy every file the fix commit added or changed under tests/ (fixtures too) into the worktree, as bytes."""
    names = subprocess.run(["git", "-C", t1, "diff-tree", "--no-commit-id", "--name-only", "--diff-filter=AM", "-r", c, "--", "tests/"],
                           capture_output=True, text=True).stdout.split()
    for t in names:
        dest = os.path.join(wt, t)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(subprocess.run(["git", "-C", t1, "show", f"{c}:{t}"], capture_output=True).stdout)


def overlay_code(t1, c, wt):
    """Apply the fix commit's changes under the editable code dirs ONLY (what a perfect model could do)."""
    out = subprocess.run(["git", "-C", t1, "diff-tree", "--no-commit-id", "--name-status", "-r", c, "--", "governance", "runtime_shield", "harness"],
                         capture_output=True, text=True).stdout.splitlines()
    for line in out:
        st, path = line.split("\t")[0], line.split("\t")[-1]
        dest = os.path.join(wt, path)
        if st.startswith("D"):
            if os.path.exists(dest):
                os.remove(dest)
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(subprocess.run(["git", "-C", t1, "show", f"{c}:{path}"], capture_output=True).stdout)


REPAIR = ("Your edits were reverted: the files are the ORIGINAL ones again. Reply with edit blocks against the ORIGINAL files "
          "that contain ALL edits needed: repeat every edit of your earlier reply that was correct and add what is missing.")


def repair_message(feedback):
    return feedback + "\n" + REPAIR


def suite_cmd(judge):
    """After the fix commit's own tests pass: tests/unit (default) or the full ./check.sh of Tier 1 (KRONOS_JUDGE=check)."""
    if judge in (None, "", "unit"):
        return [".venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit"]
    if judge == "check":
        return ["./check.sh"]
    raise ValueError(f"unknown KRONOS_JUDGE {judge!r} (unit or check)")


def slice_for(arm, t1, c, wt, tests):
    """Oracle arms read the fix commit (build_slice.py, L42); r-arms use only the parent and the failing output (L43)."""
    if arm in ("rslice", "rlookup"):
        if HERE not in sys.path:        # `python -I` does not add the script's directory
            sys.path.insert(0, HERE)
        import rslice
        real = [t for t in tests if "/fixtures/" not in t]
        sh(["./build.sh"], wt)
        rc, out = sh([".venv/bin/python", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *real], wt)
        return rslice.make_slice(wt, real, out)
    return subprocess.run([sys.executable, "-I", os.path.join(HERE, "build_slice.py"), t1, c], capture_output=True, text=True).stdout


def initial_messages(arm, slice_, wt):
    """slice and lookup see the slice; full sees the slice plus the whole code; only lookup is told about NEED."""
    ctx = slice_ if arm in ("slice", "lookup", "rslice", "rlookup") else slice_ + "\n\n# FULL CONTEXT\n" + full_context(wt)
    return [{"role": "system", "content": SYS + (NEED_NOTE if arm in ("lookup", "rlookup") else "")}, {"role": "user", "content": ctx}]


def need_feedback(wt, arm, status, reply):
    """Lookup arm: a reply without edit blocks but with NEED lines gets the whole files (counts as a turn)."""
    needs = parse_needs(reply) if arm in ("lookup", "rlookup") and status == "NO_BLOCKS" else []
    if not needs:
        return [], None
    return needs, "Files you asked for:\n\n" + read_needed(wt, needs) + "\n\nNow reply with edit blocks."


def main(t1, c, arm, model):
    rec = {"task": c, "arm": arm, "model": model, "start": time.strftime("%FT%TZ", time.gmtime()), "turns": []}
    wt = os.path.join(tempfile.mkdtemp(), "wt")
    sh(["git", "-C", t1, "worktree", "add", "-q", "--detach", wt, c + "^"], t1)
    try:
        tests = subprocess.run(["git", "-C", t1, "diff-tree", "--no-commit-id", "--name-only", "-r", c, "--", "tests/*.py"],
                               capture_output=True, text=True).stdout.split()
        overlay_tests(t1, c, wt)
        os.symlink(os.path.join(t1, ".venv"), os.path.join(wt, ".venv"))
        slice_ = slice_for(arm, t1, c, wt, tests)
        msgs = initial_messages(arm, slice_, wt)
        rec["context_bytes"] = len(msgs[1]["content"].encode())
        passed = False
        for turn in range(3):
            t = {"n": turn}
            try:
                reply, usage = ask(model, msgs)
            except Exception as e:           # API failure is not a failed fix: record it and stop
                t["api_error"] = str(e)[:300]; rec["turns"].append(t); rec["verdict"] = "API_ERROR"; break
            t["usage"] = usage
            t["reply_chars"], t["reply_head"] = len(reply or ""), (reply or "")[:300]    # kept so a failure can be diagnosed
            t["retries"], t["reply_full"] = usage.get("retries", 0), (reply or "")[:20000]
            if not (reply or "").strip():
                t["patch"] = "EMPTY_REPLY"; fb = "Your reply was empty. Reply with edit blocks."
            else:
                status, detail = apply_blocks(wt, parse_blocks(reply))
                t["patch"], t["detail"] = status, detail[:400]
                needs, nfb = need_feedback(wt, arm, status, reply or "")
                if needs:
                    t["patch"], t["needs"] = "NEED", needs
                    fb = nfb
                elif status != "APPLIED":
                    fb = f"Rejected ({status}): {detail}. Copy the SEARCH text exactly from the file."
                else:
                    b = sh(["./build.sh"], wt)
                    r1 = sh([".venv/bin/python", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests], wt)
                    r2 = sh(suite_cmd(os.environ.get("KRONOS_JUDGE")), wt) if r1[0] == 0 else (None, "")
                    t["build_rc"], t["task_rc"], t["suite_rc"] = b[0], r1[0], r2[0]
                    if b[0] == 0 and r1[0] == 0 and r2[0] == 0:
                        passed = True; rec["turns"].append(t); break
                    fb = "Tests still fail:\n" + (b[1] if b[0] else r1[1] if r1[0] else r2[1])[-1500:]
                    sh(["git", "checkout", "-q", "--", "governance", "runtime_shield", "harness"], wt)
            rec["turns"].append(t)
            msgs += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": fb if t["patch"] == "NEED" else repair_message(fb)}]
        rec.setdefault("verdict", "PASS" if passed else "FAIL")
    except Exception as e:      # never lose a task silently: the record says the RUNNER failed, not the model
        rec["verdict"] = "RUNNER_ERROR"; rec["runner_error"] = repr(e)[:500]
    finally:
        sh(["git", "-C", t1, "worktree", "remove", "--force", wt], t1)
        rec["end"] = time.strftime("%FT%TZ", time.gmtime())
        rec["command"] = " ".join(sys.argv)
        rec["judge"] = os.environ.get("KRONOS_JUDGE") or "unit"
        rec["extra"] = os.environ.get("KRONOS_EXTRA", ""); rec["max_tokens"] = os.environ.get("KRONOS_MAX_TOKENS", "4000")
    print(json.dumps(rec))


if __name__ == "__main__":
    main(*sys.argv[1:5])
