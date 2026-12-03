#!/usr/bin/env bash
# Attempt 3 in one go: both arms, same model, same parameters; then the summary. Old result files are kept (renamed with a timestamp).
# usage: OMNIROUTE_API_KEY=... run_both.sh TIER1_DIR MODEL OUTDIR
set -u
T1="$1"; M="$2"; OUT="$3"; HERE="$(cd "$(dirname "$0")" && pwd)"; TS="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"
# The key comes from the environment, or else from the owner's own file (created once, mode 600, outside the repo).
KEYFILE="${KRONOS_KEY_FILE:-$HOME/.config/kronos/omniroute_key}"
if [ -z "${OMNIROUTE_API_KEY:-}" ] && [ -f "$KEYFILE" ]; then
  [ "$(stat -c %a "$KEYFILE")" = "600" ] || { echo "STOP: $KEYFILE must have mode 600 (chmod 600 it)"; exit 2; }
  OMNIROUTE_API_KEY="$(tr -d '\r\n' < "$KEYFILE")"; export OMNIROUTE_API_KEY
fi
# Preflight: stop before the first task if the key is missing or the endpoint refuses it (attempt 3 lost 10 tasks to a 401).
[ -n "${OMNIROUTE_API_KEY:-}" ] || { echo 'STOP: no key. Create it once with:'; echo '  mkdir -p ~/.config/kronos && (umask 077; read -rsp "key: " k; printf %s "$k" > ~/.config/kronos/omniroute_key); echo'; exit 2; }
code=$(curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $OMNIROUTE_API_KEY" "${KRONOS_BASE:-http://127.0.0.1:20128/v1}/models")
[ "$code" = "200" ] || { echo "STOP: ${KRONOS_BASE:-http://127.0.0.1:20128/v1}/models answered HTTP $code (need 200)"; exit 2; }
export KRONOS_EXTRA='{"reasoning":{"enabled":false}}' KRONOS_MAX_TOKENS=4000
for arm in slice full; do
  [ -f "$OUT/t10_$arm.jsonl" ] && mv "$OUT/t10_$arm.jsonl" "$OUT/t10_${arm}_old_$TS.jsonl"
  "$HERE/run_all.sh" "$T1" "$arm" "$M" "$OUT/t10_$arm.jsonl" | grep -E "^STOP" ; rc=${PIPESTATUS[0]}
  if [ "$rc" -eq 3 ]; then
    python3 -I "$HERE/report.py" "$OUT/t10_$arm.jsonl"; echo "STOP: quota or cool-down on the $arm arm; the other arm was not run."; exit 3
  fi
done
python3 -I "$HERE/report.py" "$OUT/t10_slice.jsonl" "$OUT/t10_full.jsonl"
