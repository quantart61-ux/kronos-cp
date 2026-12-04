"""NEED channel of the T10 'lookup' arm: the model may ask for whole files; only code directories, bounded size."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402


def test_parse_needs_reads_whole_lines_only_and_at_most_three():
    text = "NEED: governance/a.py\nsome prose NEED: governance/b.py\nNEED: runtime_shield/c.cpp\nNEED: harness/d.py\nNEED: harness/e.py\n"
    assert rt.parse_needs(text) == ["governance/a.py", "runtime_shield/c.cpp", "harness/d.py"]


def test_parse_needs_empty_when_no_request():
    assert rt.parse_needs("governance/a.py\n<<<<<<< SEARCH\nx\n=======\ny\n>>>>>>> REPLACE") == []


def _tree(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "a.py").write_text("print('a')\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.py").write_text("secret test\n")
    return str(tmp_path)


def test_read_needed_returns_labelled_content(tmp_path):
    out = rt.read_needed(_tree(tmp_path), ["governance/a.py"])
    assert "===== governance/a.py =====" in out and "print('a')" in out


def test_read_needed_refuses_tests_dotdot_and_missing(tmp_path):
    wt = _tree(tmp_path)
    out = rt.read_needed(wt, ["tests/t.py", "governance/../tests/t.py", "governance/nope.py"])
    assert "secret test" not in out
    assert out.count("not available") == 3


def test_read_needed_truncates_large_files(tmp_path):
    wt = _tree(tmp_path)
    (tmp_path / "governance" / "big.py").write_text("x = 1\n" * 20000)
    out = rt.read_needed(wt, ["governance/big.py"], cap=1000)
    assert "truncated" in out and len(out) < 1600
