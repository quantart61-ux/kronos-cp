#!/usr/bin/env python3
"""T10 with a model that is driven by hand (a sub-agent), judged by the SAME code as run_task.py.
  manual.py prepare TIER1 COMMIT ARM WORKDIR   -> WORKDIR/wt (red state), WORKDIR/prompt_0.txt, state.json
  manual.py apply   WORKDIR REPLYFILE          -> applies the reply, runs build + tests, prints PASS / CONTINUE / FAIL,
                                                  and for CONTINUE writes the next prompt_N.txt (conversation so far + feedback)
Records every turn in WORKDIR/record.json (reply stored in full)."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_task as rt   # noqa: E402  (same patch filter, same judge)

MAXTURN = 3


def prepare(t1, c, arm, work):
    os.makedirs(work, exist_ok=True)
    wt = os.path.join(work, "wt")
    rt.sh(["git", "-C", t1, "worktree", "add", "-q", "--detach", wt, c + "^"], t1)
    tests = subprocess.run(["git", "-C", t1, "diff-tree", "--no-commit-id", "--name-only", "-r", c, "--", "tests/*.py"],
                           capture_output=True, text=True).stdout.split()
    # overlay every file the fix commit changed under tests/ (fixtures too), as bytes; pytest still runs only the .py files
    overlay = subprocess.run(["git", "-C", t1, "diff-tree", "--no-commit-id", "--name-only", "--diff-filter=AM", "-r", c, "--", "tests/"],
                             capture_output=True, text=True).stdout.split()
    for t in overlay:
        dest = os.path.join(wt, t)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(subprocess.run(["git", "-C", t1, "show", f"{c}:{t}"], capture_output=True).stdout)
    os.symlink(os.path.join(t1, ".venv"), os.path.join(wt, ".venv"))
    sl = subprocess.run([sys.executable, "-I", os.path.join(HERE, "build_slice.py"), t1, c], capture_output=True, text=True).stdout
    ctx = sl if arm in ("slice", "lookup") else sl + "\n\n# FULL CONTEXT\n" + rt.full_context(wt)
    prompt = rt.SYS + (rt.NEED_NOTE if arm == "lookup" else "") + "\n\n" + ctx
    open(os.path.join(work, "prompt_0.txt"), "w").write(prompt)
    st = {"task": c, "arm": arm, "t1": t1, "tests": tests, "turn": 0, "context_bytes": len(ctx.encode()),
          "start": time.strftime("%FT%TZ", time.gmtime()), "turns": [], "conversation": [prompt]}
    json.dump(st, open(os.path.join(work, "state.json"), "w"))
    print(f"prepared {c} {arm}: prompt_0.txt {len(prompt.encode())} bytes")


def apply(work, replyfile):
    st = json.load(open(os.path.join(work, "state.json")))
    wt = os.path.join(work, "wt")
    reply = open(replyfile, encoding="utf-8").read()
    t = {"n": st["turn"], "reply_chars": len(reply), "reply_full": reply[:20000]}
    passed, fb = False, ""
    if not reply.strip():
        t["patch"] = "EMPTY_REPLY"; fb = "Your reply was empty. Reply with edit blocks."
    else:
        status, detail = rt.apply_blocks(wt, rt.parse_blocks(reply))
        t["patch"], t["detail"] = status, detail[:400]
        needs = rt.parse_needs(reply) if st["arm"] == "lookup" and status == "NO_BLOCKS" else []
        if needs:
            t["patch"], t["needs"] = "NEED", needs
            fb = "Files you asked for:\n\n" + rt.read_needed(wt, needs) + "\n\nNow reply with edit blocks."
        elif status != "APPLIED":
            fb = f"Rejected ({status}): {detail}. Copy the SEARCH text exactly from the file."
        else:
            b = rt.sh(["./build.sh"], wt)
            r1 = rt.sh([".venv/bin/python", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *st["tests"]], wt)
            r2 = rt.sh([".venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit"], wt) if r1[0] == 0 else (None, "")
            t["build_rc"], t["task_rc"], t["suite_rc"] = b[0], r1[0], r2[0]
            passed = b[0] == 0 and r1[0] == 0 and r2[0] == 0
            if not passed:
                fb = "Tests still fail:\n" + (b[1] if b[0] else r1[1] if r1[0] else r2[1])[-1500:]
                rt.sh(["git", "checkout", "-q", "--", "governance", "runtime_shield", "harness"], wt)
    st["turns"].append(t)
    st["turn"] += 1
    if passed:
        verdict = "PASS"
    elif st["turn"] >= MAXTURN:
        verdict = "FAIL"
    else:
        verdict = "CONTINUE"
        st["conversation"] += [reply, fb + "\nReply with new edit blocks against the ORIGINAL files."]
        parts = [st["conversation"][0]]
        for i in range(1, len(st["conversation"]), 2):
            parts.append("\n\n===== YOUR EARLIER REPLY =====\n" + st["conversation"][i] + "\n\n===== FEEDBACK =====\n" + st["conversation"][i + 1])
        open(os.path.join(work, f"prompt_{st['turn']}.txt"), "w").write("".join(parts))
    st["verdict"] = verdict if verdict != "CONTINUE" else st.get("verdict", "RUNNING")
    st["end"] = time.strftime("%FT%TZ", time.gmtime())
    json.dump(st, open(os.path.join(work, "state.json"), "w"))
    json.dump({k: v for k, v in st.items() if k != "conversation"}, open(os.path.join(work, "record.json"), "w"), indent=1)
    print(verdict, t["patch"], t.get("detail", "")[:160], f"build={t.get('build_rc')} task={t.get('task_rc')} suite={t.get('suite_rc')}")
    if verdict != "CONTINUE":
        rt.sh(["git", "-C", st["t1"], "worktree", "remove", "--force", wt], st["t1"])
    elif verdict == "CONTINUE":
        print(f"next prompt: {os.path.join(work, 'prompt_%d.txt' % st['turn'])}")


if sys.argv[1] == "prepare":
    prepare(*sys.argv[2:6])
elif sys.argv[1] == "apply":
    apply(*sys.argv[2:4])
