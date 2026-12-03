#!/usr/bin/env bash
# Attempt 3 in one go: both arms, same model, same parameters; then the summary. Old result files are kept (renamed with a timestamp).
# usage: OMNIROUTE_API_KEY=... run_both.sh TIER1_DIR MODEL OUTDIR
set -u
T1="$1"; M="$2"; OUT="$3"; HERE="$(cd "$(dirname "$0")" && pwd)"; TS="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"
export KRONOS_EXTRA='{"reasoning":{"enabled":false}}' KRONOS_MAX_TOKENS=4000
for arm in slice full; do
  [ -f "$OUT/t10_$arm.jsonl" ] && mv "$OUT/t10_$arm.jsonl" "$OUT/t10_${arm}_old_$TS.jsonl"
  "$HERE/run_all.sh" "$T1" "$arm" "$M" "$OUT/t10_$arm.jsonl" >/dev/null
done
python3 -I "$HERE/report.py" "$OUT/t10_slice.jsonl" "$OUT/t10_full.jsonl"
