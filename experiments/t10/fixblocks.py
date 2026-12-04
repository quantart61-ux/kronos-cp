"""The true fix of a Tier 1 commit written as SEARCH/REPLACE blocks (for self-tests only; never given to a model)."""
import difflib
import subprocess


def _git(t1, *a):
    return subprocess.run(["git", "-C", t1, *a], capture_output=True, text=True, check=True).stdout


def block(path, search, replace):
    return f"{path}\n<<<<<<< SEARCH\n{search}\n=======\n{replace}\n>>>>>>> REPLACE\n"


def real_blocks(t1, c):
    out = []
    for f in _git(t1, "diff-tree", "--no-commit-id", "--name-only", "-r", c, "--", "runtime_shield", "governance", "harness").split():
        old, new = _git(t1, "show", f"{c}^:{f}").splitlines(), _git(t1, "show", f"{c}:{f}").splitlines()
        # one block per group of nearby changes (3 lines of context each side), so blocks never overlap
        for g in difflib.SequenceMatcher(None, old, new).get_grouped_opcodes(3):
            i1, i2, j1, j2 = g[0][1], g[-1][2], g[0][3], g[-1][4]
            extra = 0
            while True:     # grow the context until the SEARCH text is unique in the old file
                s, e = max(0, i1 - extra), min(len(old), i2 + extra)
                search = "\n".join(old[s:e])
                if "\n".join(old).count(search) == 1 or extra > 40:
                    break
                extra += 3
            out.append(block(f, search, "\n".join(old[s:i1] + new[j1:j2] + old[i2:e])))
    return "".join(out)
