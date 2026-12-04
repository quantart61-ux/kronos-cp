"""run_all.sh takes its task list from KRONOS_TASKS and run_both.sh its arms from KRONOS_ARMS (defaults unchanged).
Scripts are copied next to fake run_task.py / run_all.sh / report.py so no model and no Tier 1 is needed."""
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10")
FAKE_TASK = '''import json, sys
print(json.dumps({"task": sys.argv[2], "arm": sys.argv[3], "verdict": "PASS", "turns": []}))
'''


def _tree(tmp_path):
    d = tmp_path / "t10"
    d.mkdir()
    for f in ("run_all.sh", "run_both.sh"):
        shutil.copy(os.path.join(SRC, f), d / f)
    (d / "run_task.py").write_text(FAKE_TASK)
    (d / "report.py").write_text("import sys\nprint('REPORT', *sys.argv[1:])\n")
    return d


def _env(**kw):
    return {**os.environ, "KRONOS_SLEEP": "0", **kw}


def test_run_all_default_and_override(tmp_path):
    d = _tree(tmp_path)
    out = subprocess.run(["bash", str(d / "run_all.sh"), "/t1", "slice", "m", str(tmp_path / "a.jsonl")], capture_output=True, text=True, env=_env())
    assert [l.split()[0] for l in out.stdout.splitlines()] == ["ac860e5", "3a8f009", "2e4e91b", "555a199", "7004722"]
    out = subprocess.run(["bash", str(d / "run_all.sh"), "/t1", "lookup", "m", str(tmp_path / "b.jsonl")], capture_output=True, text=True,
                         env=_env(KRONOS_TASKS="bff52e9 046457f"))
    assert [l.split()[:2] for l in out.stdout.splitlines()] == [["bff52e9", "lookup"], ["046457f", "lookup"]]


def test_run_both_arms_override(tmp_path):
    d = _tree(tmp_path)

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.send_response(400); self.send_header("content-length", "2"); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        env = _env(OMNIROUTE_API_KEY="x", KRONOS_KEY_FILE=str(tmp_path / "none"), KRONOS_BASE=f"http://127.0.0.1:{srv.server_port}/v1",
                   KRONOS_ARMS="slice lookup full", KRONOS_TASKS="bff52e9")
        out = subprocess.run(["bash", str(d / "run_both.sh"), "/t1", "m", str(tmp_path / "o")], capture_output=True, text=True, env=env)
    finally:
        srv.shutdown()
    rep = [l for l in out.stdout.splitlines() if l.startswith("REPORT")]
    assert len(rep) == 1, out.stdout + out.stderr
    assert [os.path.basename(p) for p in rep[0].split()[1:]] == ["t10_slice.jsonl", "t10_lookup.jsonl", "t10_full.jsonl"]


def test_run_both_max_tokens_default_and_override(tmp_path):
    d = _tree(tmp_path)
    (d / "run_task.py").write_text('import json, os, sys\nprint(json.dumps({"task": sys.argv[2], "arm": sys.argv[3], '
                                   '"verdict": "PASS", "turns": [], "mt": os.environ.get("KRONOS_MAX_TOKENS")}))\n')

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.send_response(400); self.send_header("content-length", "2"); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import glob
    import json
    try:
        for want, extra in (("4000", {}), ("16000", {"KRONOS_MAX_TOKENS": "16000"})):
            out_dir = tmp_path / f"o{want}"
            env = _env(OMNIROUTE_API_KEY="x", KRONOS_KEY_FILE=str(tmp_path / "none"), KRONOS_BASE=f"http://127.0.0.1:{srv.server_port}/v1",
                       KRONOS_ARMS="slice", KRONOS_TASKS="bff52e9", **extra)
            env.pop("KRONOS_MAX_TOKENS", None) if not extra else None
            subprocess.run(["bash", str(d / "run_both.sh"), "/t1", "m", str(out_dir)], capture_output=True, text=True, env=env)
            rec = json.loads(open(glob.glob(str(out_dir / "run_*" / "t10_slice.jsonl"))[0]).readline())
            assert rec["mt"] == want
    finally:
        srv.shutdown()


def test_run_all_stops_on_two_payment_errors(tmp_path):
    d = _tree(tmp_path)
    (d / "run_task.py").write_text('import json, sys\nprint(json.dumps({"task": sys.argv[2], "arm": sys.argv[3], "verdict": "API_ERROR", '
                                   '"turns": [{"api_error": "HTTP 402 Payment Required: credits"}]}))\n')
    out = subprocess.run(["bash", str(d / "run_all.sh"), "/t1", "slice", "m", str(tmp_path / "a.jsonl")], capture_output=True, text=True, env=_env())
    assert out.returncode == 3, out.stdout
    assert len(open(tmp_path / "a.jsonl").read().splitlines()) == 2


def test_run_all_stops_on_two_claude_cli_errors(tmp_path):
    d = _tree(tmp_path)
    (d / "run_task.py").write_text('import json, sys\nprint(json.dumps({"task": sys.argv[2], "arm": sys.argv[3], "verdict": "API_ERROR", '
                                   '"turns": [{"api_error": "claude error: usage limit"}]}))\n')
    out = subprocess.run(["bash", str(d / "run_all.sh"), "/t1", "slice", "m", str(tmp_path / "a.jsonl")], capture_output=True, text=True, env=_env())
    assert out.returncode == 3, out.stdout
