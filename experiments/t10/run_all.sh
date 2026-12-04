#!/usr/bin/env bash
# Run the 5 pre-registered T10 tasks for one arm. One JSON line per task into OUT (parameters recorded by run_task.py).
# usage: OMNIROUTE_API_KEY=... [KRONOS_TASKS="c1 c2 ..."] run_all.sh TIER1_DIR ARM(slice|full|lookup) MODEL OUT.jsonl
set -u
T1="$1"; ARM="$2"; MODEL="$3"; OUT="$4"
HERE="$(cd "$(dirname "$0")" && pwd)"
# Circuit breaker: two tasks in a row that end in HTTP 429 or 402 mean a quota, cool-down or no credit, not a model result. Stop instead of burning requests
# (OpenRouter free tier with < 10 credits: 20 requests/min and 50/day, https://openrouter.ai/docs/api/reference/limits).
streak=0
for c in ${KRONOS_TASKS:-ac860e5 3a8f009 2e4e91b 555a199 7004722}; do
  line=$(python3 -I "$HERE/run_task.py" "$T1" "$c" "$ARM" "$MODEL")
  printf '%s\n' "$line" >> "$OUT"
  printf '%s\n' "$line" | python3 -c "import sys,json;r=json.loads(sys.stdin.read());print(r['task'],r['arm'],r['verdict'],[t.get('patch') for t in r['turns']])"
  if printf '%s' "$line" | grep -qE 'HTTP (429|402)|claude (exit|error)'; then streak=$((streak+1)); else streak=0; fi
  if [ "$streak" -ge 2 ]; then echo "STOP: two tasks in a row ended in HTTP 429 or 402 (quota, cool-down or no credit). Not a model result."; exit 3; fi
  sleep "${KRONOS_SLEEP:-25}"     # free tier cools down about 24 s after hitting limits (measured)
done
