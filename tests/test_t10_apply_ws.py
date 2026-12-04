"""apply_blocks (experiments/t10/run_task.py): exact match first; a whitespace-tolerant fallback only when the exact text is absent."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402


def _tree(tmp_path, text):
    p = tmp_path / "governance"
    p.mkdir()
    (p / "x.py").write_text(text, encoding="utf-8")
    return str(tmp_path), p / "x.py"


def test_exact_match_still_applies(tmp_path):
    wt, f = _tree(tmp_path, "a = 1\nb = 2\n")
    assert rt.apply_blocks(wt, [("governance/x.py", "b = 2\n", "b = 3\n")])[0] == "APPLIED"
    assert f.read_text() == "a = 1\nb = 3\n"


def test_trailing_whitespace_difference_is_tolerated(tmp_path):
    wt, f = _tree(tmp_path, "a = 1   \nb = 2\n")
    assert rt.apply_blocks(wt, [("governance/x.py", "a = 1\n", "a = 9\n")])[0] == "APPLIED"
    assert f.read_text() == "a = 9\nb = 2\n"


def test_indentation_difference_is_tolerated_and_replacement_is_reindented(tmp_path):
    wt, f = _tree(tmp_path, "def g():\n        if x:\n            y()\n")
    blocks = [("governance/x.py", "    if x:\n        y()\n", "    if x:\n        z()\n        y()\n")]
    assert rt.apply_blocks(wt, blocks)[0] == "APPLIED"
    assert f.read_text() == "def g():\n        if x:\n            z()\n            y()\n"


def test_fallback_refuses_when_two_places_match(tmp_path):
    text = "if x:\n    y()\nif x:\n        y()\n"
    wt, f = _tree(tmp_path, text)
    assert rt.apply_blocks(wt, [("governance/x.py", "if x:\n  y()\n", "pass\n")])[0] == "AMBIGUOUS_MATCH"
    assert f.read_text() == text


def test_different_text_is_still_no_match_and_file_is_untouched(tmp_path):
    text = "a = 1\nb = 2\n"
    wt, f = _tree(tmp_path, text)
    assert rt.apply_blocks(wt, [("governance/x.py", "c = 3\n", "c = 4\n")])[0] == "NO_MATCH"
    assert f.read_text() == text


def test_fallback_deletion_removes_the_lines(tmp_path):
    wt, f = _tree(tmp_path, "a = 1\n    b = 2  \nc = 3\n")
    assert rt.apply_blocks(wt, [("governance/x.py", "b = 2\n", "")])[0] == "APPLIED"
    assert f.read_text() == "a = 1\nc = 3\n"
