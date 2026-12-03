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
exit $bad
