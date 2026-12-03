#!/usr/bin/env bash
# Full gate. Judged by exit codes only. Prints === ALL_CHECKS_PASSED === only if every step passed.
set -u
cd "$(dirname "$0")/.."
export KRONOS_TIER1="${KRONOS_TIER1:-$(cd .. && pwd)/paranoid-audit-infra}" PYTHONPATH=.
want=$(cat TIER1_COMMIT); have=$(git -C "$KRONOS_TIER1" rev-parse HEAD 2>/dev/null || echo none)
[ "$want" = "$have" ] || { echo "FAIL: Tier 1 at $have, pinned $want (KRONOS_TIER1=$KRONOS_TIER1)"; exit 1; }
.venv/bin/python -m pytest -q -p no:cacheprovider tests || { echo "FAIL: pytest"; exit 1; }
bash scripts/mutate.sh || { echo "FAIL: mutate"; exit 1; }
echo "=== ALL_CHECKS_PASSED ==="
