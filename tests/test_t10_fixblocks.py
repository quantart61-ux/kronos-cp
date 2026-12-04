"""fixblocks (self-test helper) must give blocks that apply in order even when two changes are close together
(found 2026-12-05: 7004722 failed in the fake-model e2e with SEARCH not found)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import fixblocks  # noqa: E402
import run_task as rt  # noqa: E402

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True, env=ENV).stdout.strip()


def test_close_changes_apply_in_order(tmp_path):
    r = tmp_path / "r"
    (r / "governance").mkdir(parents=True)
    old = [f"line {i}" for i in range(30)]
    (r / "governance" / "m.py").write_text("\n".join(old) + "\n")
    _git(r, "init", "-q"); _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "p")
    new = list(old)
    new[10] = "changed 10"
    new[12] = "changed 12"           # 2 lines apart: the context windows of the two changes overlap
    new.insert(20, "inserted")
    (r / "governance" / "m.py").write_text("\n".join(new) + "\n")
    _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "f")
    c = _git(r, "rev-parse", "HEAD")
    wt = tmp_path / "wt"
    (wt / "governance").mkdir(parents=True)
    (wt / "governance" / "m.py").write_text("\n".join(old) + "\n")
    status, detail = rt.apply_blocks(str(wt), rt.parse_blocks(fixblocks.real_blocks(str(r), c)))
    assert status == "APPLIED", detail
    assert (wt / "governance" / "m.py").read_text() == "\n".join(new) + "\n"
