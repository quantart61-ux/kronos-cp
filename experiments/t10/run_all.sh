#!/usr/bin/env bash
# Run the 5 pre-registered T10 tasks for one arm. One JSON line per task into OUT (parameters recorded by run_task.py).
# usage: OMNIROUTE_API_KEY=... run_all.sh TIER1_DIR ARM(slice|full) MODEL OUT.jsonl
set -u
T1="$1"; ARM="$2"; MODEL="$3"; OUT="$4"
HERE="$(cd "$(dirname "$0")" && pwd)"
for c in ac860e5 3a8f009 2e4e91b 555a199 7004722; do
  python3 -I "$HERE/run_task.py" "$T1" "$c" "$ARM" "$MODEL" | tee -a "$OUT" | python3 -c "import sys,json;r=json.loads(sys.stdin.read());print(r['task'],r['arm'],r['verdict'],[t.get('patch') for t in r['turns']])"
  sleep "${KRONOS_SLEEP:-25}"     # free tier cools down about 24 s after hitting limits (measured)
done
