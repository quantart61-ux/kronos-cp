#!/usr/bin/env python3 -I
"""Paired comparison of two T10 arms on the same tasks (L43). Exact two-sided McNemar test on the discordant pairs.
A task counts only if both arms have a model result (PASS or FAIL); API_ERROR and missing tasks are listed, not counted.
usage: paired_stats.py A.jsonl B.jsonl [ALPHA]   (prints one JSON object)"""
import json
import math
import sys


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def compare(a: dict, b: dict, alpha: float = 0.05) -> dict:
    common = sorted(t for t in a if t in b and a[t] is not None and b[t] is not None)
    cells = {"both_pass": 0, "only_a": 0, "only_b": 0, "both_fail": 0}
    for t in common:
        cells["both_pass" if a[t] and b[t] else "only_a" if a[t] else "only_b" if b[t] else "both_fail"] += 1
    p = mcnemar_exact(cells["only_a"], cells["only_b"])
    verdict = "UNDERPOWERED" if p >= alpha else "A_BETTER" if cells["only_a"] > cells["only_b"] else "B_BETTER"
    missing = sorted((set(a) | set(b)) - set(common))
    return {"n": len(common), **cells, "p_value": p, "alpha": alpha, "verdict": verdict, "missing": missing}


def load(path: str) -> dict:
    out = {}
    for line in open(path):
        if line.strip():
            r = json.loads(line)
            out[r["task"]] = {"PASS": True, "FAIL": False}.get(r.get("verdict"))
    return out


if __name__ == "__main__":
    print(json.dumps(compare(load(sys.argv[1]), load(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 0.05)))
