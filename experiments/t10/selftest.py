#!/usr/bin/env python3
"""Self-test of run_task.py against a fake OpenAI-compatible server (no real model, no key).
The model answers with SEARCH/REPLACE blocks. Cases on task ac860e5:
real (the true fix as blocks) -> PASS; edit of a test file -> REJECTED_PATH; prose -> NO_BLOCKS; text not in the file -> NO_MATCH;
text found twice -> AMBIGUOUS_MATCH; null content -> EMPTY_REPLY; error body -> API_ERROR; one 429 then ok -> PASS (retried);
KRONOS_EXTRA reaches the request and cannot change the model.
usage: selftest.py TIER1_DIR"""
import difflib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
T1, C = sys.argv[1], "ac860e5"


def git(*a):
    return subprocess.run(["git", "-C", T1, *a], capture_output=True, text=True, check=True).stdout


def block(path, search, replace):
    return f"{path}\n<<<<<<< SEARCH\n{search}\n=======\n{replace}\n>>>>>>> REPLACE\n"


def real_blocks():
    out = []
    for f in git("diff-tree", "--no-commit-id", "--name-only", "-r", C, "--", "runtime_shield").split():
        old, new = git("show", f"{C}^:{f}").splitlines(), git("show", f"{C}:{f}").splitlines()
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new).get_opcodes():
            if tag == "equal":
                continue
            ctx = 3
            while True:     # grow the context until the SEARCH text is unique in the old file
                s, e = max(0, i1 - ctx), min(len(old), i2 + ctx)
                search = "\n".join(old[s:e])
                if "\n".join(old).count(search) == 1 or ctx > 40:
                    break
                ctx += 3
            out.append(block(f, search, "\n".join(old[s:i1] + new[j1:j2] + old[i2:e])))
    return "".join(out)


REAL = real_blocks()
MODE, SEEN, CALLS = {"m": "real"}, [], {"n": 0}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        CALLS["n"] += 1
        m = MODE["m"]
        if m == "rate" and CALLS["n"] == 1:
            self.send_response(429); self.send_header("content-length", "0"); self.end_headers(); return
        if m == "quota":
            b = json.dumps({"error": {"message": "Rate limit exceeded: free-models-per-day"}}).encode()
            self.send_response(429); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        replies = {"real": REAL, "rate": REAL,
                   "tests": block("tests/unit/test_var_es_pow2.py", "a", "b"),
                   "junk": "I would change the tolerance.",
                   "stale": block("runtime_shield/src/var_es.cpp", "this text is not in the file", "x"),
                   "ambig": block("runtime_shield/src/var_es.cpp", "}", "}}")}
        body = ({"error": {"message": "cooldown"}} if m == "error" else
                {"choices": [{"finish_reason": "stop", "message": {"content": None if m == "none" else replies[m]}}],
                 "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        b = json.dumps(body).encode()
        self.send_response(200); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
env = {**os.environ, "KRONOS_BASE": f"http://127.0.0.1:{srv.server_port}/v1", "OMNIROUTE_API_KEY": "fake", "KRONOS_RETRY_SLEEP": "0"}
expect = {"real": ("PASS", ["APPLIED"]), "rate": ("PASS", ["APPLIED"]),
          "tests": ("FAIL", ["REJECTED_PATH"] * 3), "junk": ("FAIL", ["NO_BLOCKS"] * 3),
          "stale": ("FAIL", ["NO_MATCH"] * 3), "ambig": ("FAIL", ["AMBIGUOUS_MATCH"] * 3),
          "none": ("FAIL", ["EMPTY_REPLY"] * 3), "error": ("API_ERROR", [None]), "quota": ("API_ERROR", [None])}


def run(extra_env=None):
    out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "run_task.py"), T1, C, "slice", "fake"],
                         capture_output=True, text=True, env={**env, **(extra_env or {})})
    if not out.stdout.strip():
        return None, f"run_task.py printed nothing, exit {out.returncode}\n{out.stderr[-1500:]}"
    return json.loads(out.stdout.strip().splitlines()[-1]), ""


bad = 0
for mode, (verdict, patches) in expect.items():
    MODE["m"] = mode; CALLS["n"] = 0
    rec, err = run()
    if rec is None:
        print(f"FAIL {mode}: {err}"); bad += 1; continue
    got = [t.get("patch") for t in rec["turns"]]
    ok = rec["verdict"] == verdict and got == patches
    if mode == "rate":
        ok = ok and rec["turns"][0].get("retries") == 1
    if mode == "quota":
        ok = ok and "free-models-per-day" in rec["turns"][0].get("api_error", "")
    print(f"{'ok  ' if ok else 'FAIL'} {mode}: verdict={rec['verdict']} patches={got}")
    bad += not ok
SEEN.clear(); MODE["m"] = "real"
rec, err = run({"KRONOS_EXTRA": '{"reasoning": {"enabled": false}, "model": "evil"}'})
ok = bool(SEEN) and SEEN[0].get("reasoning") == {"enabled": False} and SEEN[0]["model"] == "fake"
print(f"{'ok  ' if ok else 'FAIL'} extra params: seen={ {k: SEEN[0].get(k) for k in ('model', 'reasoning')} if SEEN else None}")
bad += not ok
# circuit breaker: run_all.sh must stop after 2 tasks in a row that end in HTTP 429 (a quota is not a model result)
import tempfile
MODE["m"] = "quota"
out = os.path.join(tempfile.mkdtemp(), "q.jsonl")
p = subprocess.run(["bash", os.path.join(HERE, "run_all.sh"), T1, "slice", "fake", out],
                   capture_output=True, text=True, env={**env, "KRONOS_SLEEP": "0"})
n = len(open(out).read().splitlines()) if os.path.exists(out) else 0
ok = p.returncode == 3 and n == 2 and "STOP" in p.stdout
print(f"{'ok  ' if ok else 'FAIL'} breaker: exit={p.returncode} records={n}")
bad += not ok
sys.exit(1 if bad else 0)
