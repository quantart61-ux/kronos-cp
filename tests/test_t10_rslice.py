"""Slicer without the fix commit (L43): it gets only the parent worktree, the test file names and the failing output."""
import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import rslice  # noqa: E402

TARGET = "def target_fn(x):\n" + "".join(f"    x = x + {i}\n" for i in range(40)) + "    return x  # TARGET_END\n"
OTHER = "def other_fn(y):\n" + "".join(f"    y = y * {i}\n" for i in range(40)) + "    return y  # OTHER_END\n"


def _tree(tmp_path, traceback_only=False):
    (tmp_path / "governance").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "governance" / "mod.py").write_text("import os\nLIMIT = 3\n\n\n" + TARGET + "\n\n" + OTHER)
    (tmp_path / "governance" / "deep.py").write_text("def deep_fn():\n    return 1  # DEEP_END\n")
    imp = "" if traceback_only else "from governance.mod import target_fn\n"
    (tmp_path / "tests" / "test_t.py").write_text(imp + "def test_fail():\n    assert target_fn(1) == 2\n")
    return str(tmp_path)


def test_signature_has_no_commit_or_diff_input():
    params = set(inspect.signature(rslice.make_slice).parameters)
    assert params == {"wt", "test_files", "fail_output", "max_bytes"}
    assert "git" not in inspect.getsource(rslice)


def test_named_function_whole_other_function_only_its_first_line(tmp_path):
    wt = _tree(tmp_path)   # not a git repo: the slicer cannot look at history
    s = rslice.make_slice(wt, ["tests/test_t.py"], "E   assert 821 == 2")
    assert "# TARGET_END" in s and "def target_fn(x):" in s
    assert "def other_fn(y):" in s and "# OTHER_END" not in s and "ask with NEED" in s
    assert "LIMIT = 3" in s and "governance/deep.py" not in s


def test_traceback_frame_adds_a_file_the_tests_do_not_import(tmp_path):
    wt = _tree(tmp_path, traceback_only=True)
    out = f'  File "{wt}/governance/deep.py", line 2, in deep_fn\n    return 1\nE   NameError'
    s = rslice.make_slice(wt, ["tests/test_t.py"], out)
    assert "===== governance/deep.py" in s and "# DEEP_END" in s
    assert "governance/mod.py" not in s


def test_budget_marks_the_file_instead_of_cutting_it(tmp_path):
    wt = _tree(tmp_path)
    (tmp_path / "governance" / "mod.py").write_text("".join(f"def f{i}(a, b, c):\n    return a\n" for i in range(400)))
    s = rslice.make_slice(wt, ["tests/test_t.py"], "x", max_bytes=200)
    assert "governance/mod.py (not shown: over the size budget; ask with NEED)" in s


def test_traceback_line_wins_the_budget_over_a_name_in_the_tests(tmp_path):
    wt = _tree(tmp_path)
    big = lambda name, end: f"def {name}(x):\n" + "".join(f"    x = x + {i}  # padding padding\n" for i in range(150)) + f"    return x  # {end}\n"
    (tmp_path / "governance" / "mod.py").write_text(big("target_fn", "TARGET_END") + "\n\n" + big("other_fn", "OTHER_END"))
    src = (tmp_path / "governance" / "mod.py").read_text()
    other_line = src.splitlines().index("def other_fn(x):") + 3
    out = f'  File "governance/mod.py", line {other_line}, in other_fn\nE   boom'
    s = rslice.make_slice(wt, ["tests/test_t.py"], out, max_bytes=0)   # room for one body only (MIN_CODE)
    assert "# OTHER_END" in s and "# TARGET_END" not in s     # only one ~5 KB body fits in MIN_CODE


def test_cpp_file_found_by_its_name_in_the_tests(tmp_path):
    wt = _tree(tmp_path)
    (tmp_path / "runtime_shield" / "src").mkdir(parents=True)
    (tmp_path / "runtime_shield" / "src" / "welford.cpp").write_text("int welford_update() { return 0; } // CPP_END\n")
    (tmp_path / "runtime_shield" / "src" / "unused.cpp").write_text("int u() { return 1; }\n")
    (tmp_path / "tests" / "test_t.py").write_text("LIB = 'welford'\ndef test_fail():\n    assert 0\n")
    s = rslice.make_slice(wt, ["tests/test_t.py"], "E   assert 0")
    assert "// CPP_END" in s and "unused.cpp" not in s
