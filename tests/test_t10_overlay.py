"""run_task.py must give the judge every file the fix commit added or changed under tests/ (fixtures too), as bytes.
Found 2026-12-04: 555a199 failed in both arms of both runs because tests/fixtures/audit_v2/manifest.json was never copied (same blind spot as L22)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()


def test_overlay_copies_py_and_fixture_bytes_but_not_other_dirs(tmp_path):
    repo, wt = tmp_path / "repo", tmp_path / "wt"
    (repo / "tests").mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "tests" / "old.py").write_text("old\n")
    _git(repo, "add", "-A"); _git(repo, "commit", "-q", "-m", "parent")
    (repo / "tests" / "fixtures").mkdir()
    blob = bytes(range(256)) + b"\r\n\xff"
    (repo / "tests" / "fixtures" / "m.json").write_bytes(blob)
    (repo / "tests" / "test_new.py").write_text("def test_x(): pass\n")
    (repo / "docs").mkdir(); (repo / "docs" / "d.txt").write_text("not a test file\n")
    _git(repo, "add", "-A"); _git(repo, "commit", "-q", "-m", "fix")
    c = _git(repo, "rev-parse", "HEAD")
    wt.mkdir()
    rt.overlay_tests(str(repo), c, str(wt))
    assert (wt / "tests" / "fixtures" / "m.json").read_bytes() == blob
    assert (wt / "tests" / "test_new.py").read_text() == "def test_x(): pass\n"
    assert not (wt / "docs").exists() and not (wt / "tests" / "old.py").exists()


def test_both_runners_call_the_shared_overlay():
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10")
    for f in ("run_task.py", "manual.py"):
        assert "overlay_tests(" in open(os.path.join(here, f)).read()
