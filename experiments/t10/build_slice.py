#!/usr/bin/env python3 -I
"""Build the context slice for one T10 task, by script (no hand trimming).
Slice = the test files of the fix commit + the code files the fix changes, as they are on the commit's parent.
A code file is cut to +-CTX lines around the changed hunks if the slice would exceed MAX_BYTES.
MAX_BYTES = 13200 comes from KRONOS L5: smallest measured bytes/token ratio 2.64 (one model), so <= 5000 tokens.
usage: build_slice.py TIER1_DIR COMMIT   (prints the slice on stdout, sizes on stderr)"""
import re
import subprocess
import sys

MAX_BYTES, CTX = 13200, 30


def git(t1, *a):
    return subprocess.run(["git", "-C", t1, *a], check=True, capture_output=True, text=True).stdout


def hunks(t1, c, path):
    out = git(t1, "diff", "-U0", f"{c}^", c, "--", path)
    return [(int(m.group(1)), int(m.group(2) or 1)) for m in re.finditer(r"^@@ -(\d+)(?:,(\d+))? ", out, re.M)]


def main(t1, c):
    names = git(t1, "diff-tree", "--no-commit-id", "--name-only", "-r", c).split()
    code = [n for n in names if re.match(r"(governance|runtime_shield|harness)/", n) and not n.endswith(".md")]
    tests = [n for n in names if re.match(r"tests/.*\.py$", n)]
    parts = [f"# TASK: make these tests pass without editing them.\n# Test files: {' '.join(tests)}\n"]
    for t in tests:
        parts.append(f"\n===== {t} (tests, do not edit) =====\n" + git(t1, "show", f"{c}:{t}"))
    full = []
    for f in code:
        src = git(t1, "show", f"{c}^:{f}").splitlines()
        full.append((f, src, hunks(t1, c, f)))
    def render(cut):
        r = []
        for f, src, hs in full:
            if not cut:
                r.append(f"\n===== {f} (source, whole file) =====\n" + "\n".join(src))
                continue
            keep = set()
            for a, n in hs:
                keep.update(range(max(1, a - CTX), min(len(src), a + max(n, 1) + CTX) + 1))
            body, prev = [], 0
            for i in sorted(keep):
                if prev and i != prev + 1:
                    body.append("... (lines omitted) ...")
                body.append(src[i - 1]); prev = i
            r.append(f"\n===== {f} (source, parts around the change; text is exact, no line numbers) =====\n" + "\n".join(body))
        return "".join(r)
    text = "".join(parts) + render(False)
    mode = "whole"
    if len(text.encode()) > MAX_BYTES:
        text, mode = "".join(parts) + render(True), "cut"
    n = len(text.encode())
    print(text)
    print(f"{c}: {n} bytes, mode={mode}, {'OK' if n <= MAX_BYTES else 'OVER'} (max {MAX_BYTES})", file=sys.stderr)
    return 0 if n <= MAX_BYTES else 1


sys.exit(main(*sys.argv[1:3]))
