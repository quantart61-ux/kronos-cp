#!/usr/bin/env python3 -I
"""T10 runner for ONE task and ONE arm. Records every parameter while it runs (JSON line on stdout).
usage: run_task.py TIER1_DIR COMMIT ARM(slice|full) MODEL
env:   KRONOS_BASE (default http://127.0.0.1:20128/v1), OMNIROUTE_API_KEY
Judge: the tests the fix commit added (red on the parent) + the whole tests/unit suite (regression).
Patch validity filter: must be a unified diff, must apply, may touch only governance/ runtime_shield/ harness/.
At most 2 repair rounds (3 model calls). The model never sees the fix commit, only the parent's files."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWED = re.compile(r"^(governance|runtime_shield|harness)/")
SYS = ("You fix a bug so that the given tests pass. Reply with ONE unified diff (git apply format, paths like "
       "a/governance/x.py) inside a ```diff fence and nothing else. Never edit tests.")


def sh(cmd, cwd, timeout=900):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)


def ask(model, messages):
    body = {**json.loads(os.environ.get("KRONOS_EXTRA", "{}")),       # e.g. {"reasoning": {"enabled": false}}
            "model": model, "messages": messages, "stream": False,
            "max_tokens": int(os.environ.get("KRONOS_MAX_TOKENS", "4000"))}
    req = urllib.request.Request(os.environ.get("KRONOS_BASE", "http://127.0.0.1:20128/v1") + "/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json",
                                          "authorization": "Bearer " + os.environ.get("OMNIROUTE_API_KEY", "")})
    with urllib.request.urlopen(req, timeout=300) as r:
        j = json.loads(r.read())
    if "error" in j:
        raise RuntimeError(f"model error: {j['error']}")
    ch = j["choices"][0]
    return ch["message"].get("content"), {**j.get("usage", {}), "finish_reason": ch.get("finish_reason")}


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


def main(t1, c, arm, model):
    rec = {"task": c, "arm": arm, "model": model, "start": time.strftime("%FT%TZ", time.gmtime()), "turns": []}
    wt = os.path.join(tempfile.mkdtemp(), "wt")
    sh(["git", "-C", t1, "worktree", "add", "-q", "--detach", wt, c + "^"], t1)
    try:
        tests = subprocess.run(["git", "-C", t1, "diff-tree", "--no-commit-id", "--name-only", "-r", c, "--", "tests/*.py"],
                               capture_output=True, text=True).stdout.split()
        for t in tests:
            open(os.path.join(wt, t), "w").write(subprocess.run(["git", "-C", t1, "show", f"{c}:{t}"],
                                                               capture_output=True, text=True).stdout)
        os.symlink(os.path.join(t1, ".venv"), os.path.join(wt, ".venv"))
        slice_ = subprocess.run([sys.executable, "-I", os.path.join(HERE, "build_slice.py"), t1, c],
                                capture_output=True, text=True).stdout
        ctx = slice_ if arm == "slice" else slice_ + "\n\n# FULL CONTEXT\n" + full_context(wt)
        rec["context_bytes"] = len(ctx.encode())
        msgs = [{"role": "system", "content": SYS}, {"role": "user", "content": ctx}]
        passed = False
        for turn in range(3):
            t = {"n": turn}
            try:
                reply, usage = ask(model, msgs)
            except Exception as e:           # API failure is not a failed fix: record it and stop
                t["api_error"] = str(e)[:300]; rec["turns"].append(t); rec["verdict"] = "API_ERROR"; break
            t["usage"] = usage
            t["reply_chars"], t["reply_head"] = len(reply or ""), (reply or "")[:300]    # kept so a failure can be diagnosed
            diff = extract_diff(reply or "")
            open(os.path.join(wt, "p.diff"), "w").write(diff)
            files = re.findall(r"^\+\+\+ b/(\S+)", diff, re.M)
            if not (reply or "").strip():
                t["patch"] = "EMPTY_REPLY"; fb = "Your reply was empty. Reply with ONE unified diff in a ```diff fence."
            elif not files or any(not ALLOWED.match(f) for f in files):
                t["patch"] = "REJECTED_PATH"; fb = "Rejected: the diff must touch only governance/, runtime_shield/ or harness/."
            elif sh(["git", "apply", "--check", "p.diff"], wt)[0] != 0:
                t["patch"] = "DOES_NOT_APPLY"; fb = "Rejected: git apply failed: " + sh(["git", "apply", "--check", "p.diff"], wt)[1][:600]
            else:
                sh(["git", "apply", "p.diff"], wt)
                b = sh(["./build.sh"], wt)
                r1 = sh([".venv/bin/python", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests], wt)
                r2 = sh([".venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit"], wt) if r1[0] == 0 else (None, "")
                t["patch"], t["build_rc"], t["task_rc"], t["suite_rc"] = "APPLIED", b[0], r1[0], r2[0]
                if b[0] == 0 and r1[0] == 0 and r2[0] == 0:
                    passed = True; rec["turns"].append(t); break
                fb = "Tests still fail:\n" + (b[1] if b[0] else r1[1] if r1[0] else r2[1])[-1500:]
                sh(["git", "checkout", "-q", "--", "governance", "runtime_shield", "harness"], wt)
            rec["turns"].append(t)
            msgs += [{"role": "assistant", "content": reply}, {"role": "user", "content": fb + "\nReply with a new full diff against the ORIGINAL files."}]
        rec.setdefault("verdict", "PASS" if passed else "FAIL")
    except Exception as e:      # never lose a task silently: the record says the RUNNER failed, not the model
        rec["verdict"] = "RUNNER_ERROR"; rec["runner_error"] = repr(e)[:500]
    finally:
        sh(["git", "-C", t1, "worktree", "remove", "--force", wt], t1)
        rec["end"] = time.strftime("%FT%TZ", time.gmtime())
        rec["command"] = " ".join(sys.argv)
        rec["extra"] = os.environ.get("KRONOS_EXTRA", ""); rec["max_tokens"] = os.environ.get("KRONOS_MAX_TOKENS", "4000")
    print(json.dumps(rec))


main(*sys.argv[1:5])
