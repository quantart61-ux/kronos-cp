#!/usr/bin/env python3
"""Self-test of run_task.py against a fake OpenAI-compatible server (no real model, no key).
Cases on task ac860e5: the real fix diff -> PASS; a diff that edits a test -> REJECTED_PATH;
garbage -> DOES_NOT_APPLY (x3 turns, FAIL); HTTP error body -> API_ERROR (not FAIL).
usage: selftest.py TIER1_DIR"""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
T1, C = sys.argv[1], "ac860e5"
real = subprocess.run(["git", "-C", T1, "diff", f"{C}^", C, "--", "runtime_shield"], capture_output=True, text=True).stdout
stale = ("--- a/runtime_shield/src/var_es.cpp\n+++ b/runtime_shield/src/var_es.cpp\n@@ -1 +1 @@\n-no such line\n+x\n")
test_edit = ("--- a/tests/unit/test_var_es_pow2.py\n+++ b/tests/unit/test_var_es_pow2.py\n@@ -1 +1 @@\n-x\n+y\n")
MODE = {"m": "real"}
SEEN = []


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        m = MODE["m"]
        body = {"error": {"message": "cooldown"}} if m == "error" else {"choices": [{"finish_reason": "length", "message": {"content": None if m == "none" else {
            "real": "```diff\n" + real + "```", "tests": "```diff\n" + test_edit + "```", "junk": "no diff here", "stale": "```diff\n" + stale + "```"}[m]}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        b = json.dumps(body).encode()
        self.send_response(200); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
import os
env = {**os.environ, "KRONOS_BASE": f"http://127.0.0.1:{srv.server_port}/v1", "OMNIROUTE_API_KEY": "fake"}
expect = {"real": ("PASS", ["APPLIED"]), "tests": ("FAIL", ["REJECTED_PATH"] * 3),
          "junk": ("FAIL", ["REJECTED_PATH"] * 3), "stale": ("FAIL", ["DOES_NOT_APPLY"] * 3), "none": ("FAIL", ["EMPTY_REPLY"] * 3), "error": ("API_ERROR", [None])}
bad = 0
for mode, (verdict, patches) in expect.items():
    MODE["m"] = mode
    out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "run_task.py"), T1, C, "slice", "fake"], capture_output=True, text=True, env=env)
    if not out.stdout.strip():
        print(f"FAIL {mode}: run_task.py printed nothing, exit {out.returncode}\n{out.stderr[-1500:]}")
        bad += 1
        continue
    rec = json.loads(out.stdout.strip().splitlines()[-1])
    got = [t.get("patch") for t in rec["turns"]]
    ok = rec["verdict"] == verdict and got == patches
    print(f"{'ok  ' if ok else 'FAIL'} {mode}: verdict={rec['verdict']} patches={got}")
    bad += not ok
# extra request parameters (KRONOS_EXTRA) reach the model request, and the model id is never changed by them
SEEN.clear(); MODE["m"] = "real"
env2 = {**env, "KRONOS_EXTRA": '{"reasoning": {"enabled": false}, "model": "evil"}'}
subprocess.run([sys.executable, "-I", os.path.join(HERE, "run_task.py"), T1, C, "slice", "fake"], capture_output=True, text=True, env=env2)
ok = bool(SEEN) and SEEN[0].get("reasoning") == {"enabled": False} and SEEN[0]["model"] == "fake"
print(f"{'ok  ' if ok else 'FAIL'} extra params: seen={ {k: SEEN[0].get(k) for k in ('model', 'reasoning')} if SEEN else None}")
bad += not ok
sys.exit(1 if bad else 0)
