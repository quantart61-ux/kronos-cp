"""validate_task.sh must judge the parent WITH every test file of the fix commit (fixtures too), else a task is 'red on the parent'
only because a fixture is missing (blind spot of L22, found again 2026-12-04)."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "experiments", "t10", "validate_task.sh")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True, env=ENV).stdout.strip()


def _repo(tmp_path, code_fix: bool):
    r = tmp_path / "t1"
    (r / "governance").mkdir(parents=True)
    (r / "tests").mkdir()
    (r / "build.sh").write_text("#!/bin/sh\nexit 0\n"); (r / "build.sh").chmod(0o755)
    (r / "governance" / "v.py").write_text("V = 1\n")
    os.symlink(sys.prefix, r / ".venv")     # the running venv itself (pyvenv.cfg included), so its pytest is found
    (r / ".gitignore").write_text(".venv\n")
    (r / "tests" / "keep.txt").write_text("so tests/ exists on the parent\n")
    _git(r, "init", "-q"); _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "parent")
    (r / "tests" / "fixtures").mkdir()
    (r / "tests" / "fixtures" / "f.txt").write_text("ok")
    (r / "tests" / "test_x.py").write_text(
        "import os, sys\nsys.path.insert(0, os.getcwd())\nfrom governance.v import V\n"
        "def test_x():\n    assert open('tests/fixtures/f.txt').read() == 'ok'\n    assert V == %d\n" % (2 if code_fix else 1))
    if code_fix:
        (r / "governance" / "v.py").write_text("V = 2\n")
    _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "fix")
    return r, _git(r, "rev-parse", "HEAD")


def _run(r, c):
    return subprocess.run(["bash", SCRIPT, str(r), c], capture_output=True, text=True)


def test_fixture_only_commit_is_not_valid(tmp_path):
    r, c = _repo(tmp_path, code_fix=False)      # the test passes on the parent once its fixture is there
    p = _run(r, c)
    assert p.returncode != 0 and "INVALID" in p.stdout, p.stdout


def test_real_fix_is_valid(tmp_path):
    r, c = _repo(tmp_path, code_fix=True)
    p = _run(r, c)
    assert p.returncode == 0 and "VALID" in p.stdout, p.stdout + p.stderr


def test_task_needing_a_file_outside_the_editable_dirs_is_not_valid(tmp_path):
    """da080c9 pattern (L42): the new test reads a docs file the fix commit changes; the model may edit only code dirs."""
    r = tmp_path / "t1"
    (r / "governance").mkdir(parents=True); (r / "tests").mkdir(); (r / "docs").mkdir()
    (r / "build.sh").write_text("#!/bin/sh\nexit 0\n"); (r / "build.sh").chmod(0o755)
    (r / "governance" / "v.py").write_text("V = 1\n")
    (r / "docs" / "p.md").write_text("old policy\n")
    os.symlink(sys.prefix, r / ".venv")
    (r / ".gitignore").write_text(".venv\n")
    (r / "tests" / "keep.txt").write_text("x\n")
    _git(r, "init", "-q"); _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "parent")
    (r / "governance" / "v.py").write_text("V = 2\n")
    (r / "docs" / "p.md").write_text("new policy\n")
    (r / "tests" / "test_x.py").write_text(
        "import os, sys\nsys.path.insert(0, os.getcwd())\nfrom governance.v import V\n"
        "def test_x():\n    assert V == 2\n    assert open('docs/p.md').read() == 'new policy\\n'\n")
    _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "fix")
    p = _run(r, _git(r, "rev-parse", "HEAD"))
    assert p.returncode != 0 and "INVALID" in p.stdout and "solvable=1" in p.stdout, p.stdout
