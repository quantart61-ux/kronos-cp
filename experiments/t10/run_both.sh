#!/usr/bin/env bash
# Attempt 3 in one go: both arms, same model, same parameters; then the summary. Old result files are kept (renamed with a timestamp).
# usage: OMNIROUTE_API_KEY=... run_both.sh TIER1_DIR MODEL OUTDIR
set -u
T1="$1"; M="$2"; OUT="$3"; HERE="$(cd "$(dirname "$0")" && pwd)"; TS="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"
# Key: the owner's file wins over the environment (a stale exported key in one terminal window gave 401 while another window worked).
KEYFILE="${KRONOS_KEY_FILE:-$HOME/.config/kronos/omniroute_key}"
SRC=env
if [ -f "$KEYFILE" ]; then
  [ "$(stat -c %a "$KEYFILE")" = "600" ] || { echo "STOP: $KEYFILE must have mode 600 (chmod 600 it)"; exit 2; }
  OMNIROUTE_API_KEY="$(tr -d '\r\n' < "$KEYFILE")"; export OMNIROUTE_API_KEY; SRC=file
fi
[ -n "${OMNIROUTE_API_KEY:-}" ] || { echo 'STOP: no key. Create it once with:'; echo '  mkdir -p ~/.config/kronos && (umask 077; read -rsp "key: " k; printf %s "$k" > ~/.config/kronos/omniroute_key); echo'; exit 2; }
echo "key source: $SRC (length ${#OMNIROUTE_API_KEY})"
# One run per output directory at a time (attempt 4 had two runs writing the same files).
mkdir -p "$OUT"; exec 9>"$OUT/.lock"
flock -n 9 || { echo "STOP: another run is using $OUT"; exit 2; }
# Preflight on the CHAT endpoint with an empty body: 401/403 = key refused; 400/422 = key accepted (body invalid, no model quota used).
# (/v1/models answered 200 even for a key that chat then refused with 401, so it proves nothing.)
code=$(curl -s -m 20 -o /dev/null -w '%{http_code}' -X POST -H "Authorization: Bearer $OMNIROUTE_API_KEY" -H 'content-type: application/json' -d '{}' "${KRONOS_BASE:-http://127.0.0.1:20128/v1}/chat/completions")
case "$code" in 401|403|000) echo "STOP: chat endpoint answered HTTP $code for this key (need an answer other than 401/403/000)"; exit 2;; esac
OUT="$OUT/run_$TS"; mkdir -p "$OUT"
echo "run started $(date -u +%FT%TZ), results in $OUT"
export KRONOS_EXTRA='{"reasoning":{"enabled":false}}' KRONOS_MAX_TOKENS="${KRONOS_MAX_TOKENS:-4000}"
ARMS="${KRONOS_ARMS:-slice full}"
for arm in $ARMS; do
  "$HERE/run_all.sh" "$T1" "$arm" "$M" "$OUT/t10_$arm.jsonl" | grep -E "^STOP" ; rc=${PIPESTATUS[0]}
  if [ "$rc" -eq 3 ]; then
    python3 -I "$HERE/report.py" "$OUT/t10_$arm.jsonl"; echo "STOP: quota or cool-down on the $arm arm; the other arm was not run."; exit 3
  fi
done
files=(); for arm in $ARMS; do files+=("$OUT/t10_$arm.jsonl"); done
python3 -I "$HERE/report.py" "${files[@]}"
