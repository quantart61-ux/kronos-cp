#!/usr/bin/env bash
# manual.py against the true fix and against wrong replies (no model). usage: test_manual.sh TIER1_DIR
set -u
T1="$1"; HERE="$(cd "$(dirname "$0")" && pwd)"; C=ac860e5; D=$(mktemp -d); bad=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (got '$3', want '$2')"; bad=1; fi; }
python3 -I "$HERE/manual.py" prepare "$T1" $C slice $D/a >/dev/null
python3 -c "import sys;sys.path.insert(0,'$HERE');import fixblocks;print(fixblocks.real_blocks('$T1','$C'),end='')" > $D/real.txt
check "true fix passes" PASS "$(python3 -I "$HERE/manual.py" apply $D/a $D/real.txt | cut -d' ' -f1)"
python3 -I "$HERE/manual.py" prepare "$T1" $C slice $D/b >/dev/null
printf 'no blocks here' > $D/junk.txt
r1=$(python3 -I "$HERE/manual.py" apply $D/b $D/junk.txt | head -1 | cut -d' ' -f1); check "wrong reply 1 continues" CONTINUE "$r1"
check "next prompt written and carries the feedback" 1 "$(grep -c 'FEEDBACK' $D/b/prompt_1.txt)"
r2=$(python3 -I "$HERE/manual.py" apply $D/b $D/junk.txt | head -1 | cut -d' ' -f1); check "wrong reply 2 continues" CONTINUE "$r2"
r3=$(python3 -I "$HERE/manual.py" apply $D/b $D/junk.txt | head -1 | cut -d' ' -f1); check "wrong reply 3 fails" FAIL "$r3"
check "record has 3 turns and verdict FAIL" "3 FAIL" "$(python3 -c "import json;r=json.load(open('$D/b/record.json'));print(len(r['turns']), r['verdict'])")"
# task 555a199: the fix commit adds fixtures under tests/ that its test reads; they must be overlaid too
python3 -I "$HERE/manual.py" prepare "$T1" 555a199 slice $D/f >/dev/null
check "fixtures from the fix commit are overlaid" yes "$([ -f $D/f/wt/tests/fixtures/audit_v2/manifest.json ] && echo yes || echo no)"
python3 -c "import sys;sys.path.insert(0,'$HERE');import fixblocks;print(fixblocks.real_blocks('$T1','555a199'),end='')" > $D/real2.txt
check "true fix of 555a199 passes" PASS "$(python3 -I "$HERE/manual.py" apply $D/f $D/real2.txt | cut -d' ' -f1)"
# lookup arm: the NEED note is only in the lookup arm; slice and full prompts do not carry it
python3 -I "$HERE/manual.py" prepare "$T1" ac860e5 lookup $D/l >/dev/null
check "lookup prompt has the NEED note" 1 "$(grep -c 'NEED: <path>' $D/l/prompt_0.txt)"
check "slice prompt has no NEED note" 0 "$(grep -c 'NEED: <path>' $D/a/prompt_0.txt)"
exit $bad
