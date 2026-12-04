"""Recall of the DLP entropy thresholds on uniformly random secrets. Usage: python3 -I experiments/dlp/threshold_recall.py
Fixed seed 12345, 10000 samples per class. Only recall on synthetic random strings; false positives on real code are NOT measured here."""
import os, random, string, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from kronos.dlp import shannon

rnd = random.Random(12345)
A = string.ascii_letters + string.digits


def hexs(n):
    return "".join(rnd.choice("0123456789abcdef") for _ in range(n)).encode()


def alnum(n):
    while True:
        s = "".join(rnd.choice(A) for _ in range(n))
        if any(c.isdigit() for c in s) and any(c.isalpha() for c in s):
            return s.encode()


N = 10000
for name, gen, cur, plan in [("hex32", lambda: hexs(32), 3.3, 3.5), ("hex40", lambda: hexs(40), 3.3, 3.5),
                             ("alnum24", lambda: alnum(24), 3.8, 4.3), ("alnum40", lambda: alnum(40), 3.8, 4.3)]:
    e = [shannon(gen()) for _ in range(N)]
    print(f"{name}: recall current(>{cur}) = {sum(x > cur for x in e)/N:.4f}   plan(>{plan}) = {sum(x > plan for x in e)/N:.4f}   mean H = {sum(e)/N:.3f}")
