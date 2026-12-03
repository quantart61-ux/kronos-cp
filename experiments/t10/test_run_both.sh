#!/usr/bin/env bash
# Checks of run_both.sh guards against fake endpoints (no model, no real key). usage: test_run_both.sh TIER1_DIR
set -u
T1="$1"; HERE="$(cd "$(dirname "$0")" && pwd)"; D=$(mktemp -d); bad=0
SRV=""
serve() {  # $1 = port, $2 = mode: authchat = /models 200 for anyone, chat 401 unless Bearer good; good = all 200/400 when authorised
python3 - "$1" "$2" <<'PY' &
import http.server, sys
port, mode = int(sys.argv[1]), sys.argv[2]
class H(http.server.BaseHTTPRequestHandler):
    def _send(s, code):
        s.send_response(code); s.send_header("content-length", "2"); s.end_headers(); s.wfile.write(b"{}")
    def do_GET(s): s._send(200)
    def do_POST(s):
        n = int(s.headers.get("content-length", 0)); s.rfile.read(n)
        ok = s.headers.get("authorization") == "Bearer good-key"
        s._send(400 if ok else 401)       # an empty body from an authorised caller is a validation error, not an auth error
    def log_message(*a): pass
srv = http.server.HTTPServer(("127.0.0.1", port), H)
for _ in range(30): srv.handle_request()
PY
SRV="$SRV $!"
}
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (got '$3', want '$2')"; bad=1; fi; }
serve 18981 x; sleep 1
printf 'good-key' > $D/k; chmod 600 $D/k
# 1. wrong key in the environment, right key in the file: the file wins, so preflight passes (and run starts; we stop it)
out=$(env OMNIROUTE_API_KEY=stale-key KRONOS_KEY_FILE=$D/k KRONOS_BASE=http://127.0.0.1:18981/v1 timeout 20 "$HERE/run_both.sh" /nonexistent m $D/o1 2>&1); echo "$out" | grep -q "key source: file" ; check "file key wins over a stale env key" 0 $?
# 2. wrong key only (env, no file): chat auth probe must STOP with 401
out=$(env -u OMNIROUTE_API_KEY OMNIROUTE_API_KEY=bad KRONOS_KEY_FILE=$D/none KRONOS_BASE=http://127.0.0.1:18981/v1 timeout 15 "$HERE/run_both.sh" /x m $D/o2 2>&1); rc=$?
check "wrong key stops at preflight (exit 2)" 2 $rc; echo "$out" | grep -q "HTTP 401"; check "message names HTTP 401" 0 $?
# 3. a second run in the same output directory must refuse
mkdir -p $D/o3
( exec 9>"$D/o3/.lock"; flock 9; sleep 6 ) & sleep 1
out=$(env OMNIROUTE_API_KEY=good-key KRONOS_KEY_FILE=$D/none KRONOS_BASE=http://127.0.0.1:18981/v1 timeout 15 "$HERE/run_both.sh" /x m $D/o3 2>&1); rc=$?
check "second run in the same directory refuses (exit 2)" 2 $rc; echo "$out" | grep -q "another run"; check "message says another run" 0 $?
kill $SRV 2>/dev/null; exit $bad
