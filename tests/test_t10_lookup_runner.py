"""run_task.py arm 'lookup' (slice + NEED channel), same rules as manual.py (L30, L31)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402


def test_initial_messages_per_arm(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "a.py").write_text("WHOLE_FILE_MARK = 1\n")
    lk = rt.initial_messages("lookup", "SLICE", str(tmp_path))
    sl = rt.initial_messages("slice", "SLICE", str(tmp_path))
    fu = rt.initial_messages("full", "SLICE", str(tmp_path))
    assert rt.NEED_NOTE in lk[0]["content"] and lk[1]["content"] == "SLICE"
    assert rt.NEED_NOTE not in sl[0]["content"] and sl[1]["content"] == "SLICE"
    assert rt.NEED_NOTE not in fu[0]["content"] and "WHOLE_FILE_MARK" in fu[1]["content"]


def test_need_turn_only_for_lookup_and_only_without_blocks(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "a.py").write_text("CONTENT_A = 1\n")
    wt = str(tmp_path)
    needs, fb = rt.need_feedback(wt, "lookup", "NO_BLOCKS", "NEED: governance/a.py\n")
    assert needs == ["governance/a.py"] and "CONTENT_A = 1" in fb and rt.REPAIR not in fb
    assert rt.need_feedback(wt, "slice", "NO_BLOCKS", "NEED: governance/a.py\n") == ([], None)
    assert rt.need_feedback(wt, "lookup", "APPLIED", "NEED: governance/a.py\n") == ([], None)
