"""Slice WITHOUT the fix commit (Gate 0-R, L43). Inputs are only what exists before the fix: the worktree at the
parent (with the task's test files), the names of those test files, and the output of running them there.
No commit, no diff, no list of changed files: a slice must not tell the model where the answer is.

Files: code files under the editable dirs named in the failing output (traceback frames), imported by the tests, or
(C/C++) whose file stem occurs as a word in the tests or the output. Python files are cut by AST: every top-level
def/class first shows only its first line; whole bodies are added in priority order (a traceback line inside it,
then its name in the failing output, then its name in the tests) while the budget allows. The tests and the failing
output are always shown whole; the code gets at least MIN_CODE bytes even if the tests are long."""
from __future__ import annotations

import ast
import os
import re

CODE_DIRS = ("governance", "runtime_shield", "harness")
MAX_BYTES, MIN_CODE, FAIL_BYTES = 13200, 6000, 3000
NOTE = "  # ... body omitted, ask with NEED"


def _rel(wt: str, p: str) -> str | None:
    root = os.path.realpath(wt) + os.sep
    if os.path.isabs(p):
        rp = os.path.realpath(p)
        if not rp.startswith(root):
            return None
        p = rp[len(root):]
    p = os.path.normpath(p)
    return p if p.split(os.sep)[0] in CODE_DIRS and os.path.isfile(os.path.join(wt, p)) else None


def frames(wt: str, fail_output: str) -> list[tuple[str, int]]:
    out = []
    for m in re.finditer(r'(?:File "|^)([^\s":]+\.(?:py|c|cc|cpp|h|hpp))(?:", line |:)(\d+)', fail_output, re.M):
        p = _rel(wt, m.group(1))
        if p:
            out.append((p, int(m.group(2))))
    return out


def candidates(wt: str, tests: dict[str, str], fail_output: str) -> list[str]:
    out = [p for p, _ in frames(wt, fail_output)]
    for src in tests.values():
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            mods = [n.module, *(f"{n.module}.{a.name}" for a in n.names)] if isinstance(n, ast.ImportFrom) and n.module else \
                [a.name for a in n.names] if isinstance(n, ast.Import) else []
            for mod in mods:
                for cand in (mod.replace(".", "/") + ".py", mod.replace(".", "/") + "/__init__.py"):
                    p = _rel(wt, cand)
                    if p:
                        out.append(p)
    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", " ".join(tests.values()) + fail_output))
    for d in CODE_DIRS:
        for dp, _, fs in os.walk(os.path.join(wt, d)):
            for f in sorted(fs):
                stem, ext = os.path.splitext(f)
                if ext in (".c", ".cc", ".cpp", ".h", ".hpp") and stem in words:
                    out.append(os.path.relpath(os.path.join(dp, f), wt))
    return list(dict.fromkeys(out))


def cut_python(src: str, prio: dict[str, int], lines_hit: set[int], budget: int) -> str:
    """All top-level defs as first lines; whole bodies by priority while len <= budget."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return src
    lines = src.splitlines()
    defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    span = {id(n): (min([d.lineno for d in n.decorator_list] + [n.lineno]), n.end_lineno) for n in defs}

    def rank(n):
        a, b = span[id(n)]
        names = {n.name} | {c.name for c in ast.walk(n) if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))}
        return 0 if lines_hit & set(range(a, b + 1)) else min((prio.get(x, 9) for x in names), default=9)

    def render(whole):
        out, i = [], 1
        starts = {span[id(n)][0]: n for n in defs}
        while i <= len(lines):
            n = starts.get(i)
            if n is not None and id(n) not in whole:
                out.append(lines[n.lineno - 1].rstrip() + NOTE)
                i = span[id(n)][1] + 1
                continue
            out.append(lines[i - 1])
            i += 1
        return "\n".join(out)
    whole: set[int] = set()
    for n in sorted((n for n in defs if rank(n) < 9), key=rank):
        if len(render(whole | {id(n)}).encode()) <= budget:
            whole.add(id(n))
    return render(whole)


def make_slice(wt: str, test_files: list[str], fail_output: str, max_bytes: int = MAX_BYTES) -> str:
    tests = {t: open(os.path.join(wt, t), encoding="utf-8", errors="replace").read() for t in test_files}
    text = f"# TASK: make these tests pass without editing them.\n# Test files: {' '.join(test_files)}\n"
    for t, src in tests.items():
        text += f"\n===== {t} (tests, do not edit) =====\n{src}"
    fail = fail_output[-FAIL_BYTES:]
    text += f"\n===== output of the tests on the current code (last {FAIL_BYTES} bytes) =====\n{fail}\n"
    prio = {w: 1 for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", fail)}
    for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", " ".join(tests.values())):
        prio.setdefault(w, 2)
    hits = frames(wt, fail_output)
    left = max(max_bytes - len(text.encode()), MIN_CODE)
    for f in candidates(wt, tests, fail_output):
        src = open(os.path.join(wt, f), encoding="utf-8", errors="replace").read()
        head = f"\n===== {f} (source; omitted bodies can be asked for with NEED) =====\n"
        room = left - len(head.encode()) - 1
        body = cut_python(src, prio, {ln for p, ln in hits if p == f}, room) if f.endswith(".py") else src
        if room <= 0 or len(body.encode()) > room:
            text += f"\n===== {f} (not shown: over the size budget; ask with NEED) =====\n"
            continue
        text += head + body + "\n"
        left -= len((head + body + "\n").encode())
    return text
