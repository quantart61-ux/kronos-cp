"""A path line the harness cannot find must say what is wrong with the PATH line (seen 2026-12-04: 7004722, full arm, the model wrote
'governance/audit.py:' three turns in a row while the feedback told it to copy the SEARCH text)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402


def test_missing_file_names_the_path_and_the_rule(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "audit.py").write_text("x = 1\n")
    status, detail = rt.apply_blocks(str(tmp_path), [("governance/audit.py:", "x = 1\n", "x = 2\n")])
    assert status == "NO_MATCH"
    assert "'governance/audit.py:'" in detail and "bare file path" in detail
    assert (tmp_path / "governance" / "audit.py").read_text() == "x = 1\n"     # format stays strict: nothing applied
