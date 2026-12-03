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
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new).get_opcodes():
            if tag == "equal":
                continue
            ctx = 3
            while True:     # grow the context until the SEARCH text is unique in the old file
                s, e = max(0, i1 - ctx), min(len(old), i2 + ctx)
                search = "\n".join(old[s:e])
                if "\n".join(old).count(search) == 1 or ctx > 40:
                    break
                ctx += 3
            out.append(block(f, search, "\n".join(old[s:i1] + new[j1:j2] + old[i2:e])))
    return "".join(out)
