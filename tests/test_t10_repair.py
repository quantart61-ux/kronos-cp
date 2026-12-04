"""Repair turns: the harness reverts the source before every non-passing turn, so the model must be told to repeat its good edits.
Observed 2026-12-04 (3a8f009, slice, turn 1): the model sent only the NEW edit, the earlier correct ones were gone, the task failed."""
import os
import sys

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10")
sys.path.insert(0, HERE)
import run_task as rt  # noqa: E402


def test_repair_message_says_reverted_and_asks_for_all_edits():
    m = rt.repair_message("Tests still fail:\nx")
    assert m.startswith("Tests still fail:\nx")
    assert "reverted" in m and "ALL edits" in m and "repeat" in m


def test_both_runners_use_the_shared_message():
    for f in ("run_task.py", "manual.py"):
        src = open(os.path.join(HERE, f)).read()
        assert "repair_message(" in src
        assert "new edit blocks against the ORIGINAL files" not in src
