"""Judge choice: default = fix tests then tests/unit; KRONOS_JUDGE=check = fix tests then the full ./check.sh (the plan's judge)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402

PY = [".venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def test_default_judge_is_unit_suite():
    assert rt.suite_cmd(None) == PY + ["tests/unit"]
    assert rt.suite_cmd("unit") == PY + ["tests/unit"]


def test_check_judge_runs_full_gate():
    assert rt.suite_cmd("check") == ["./check.sh"]


def test_unknown_judge_is_refused():
    import pytest
    with pytest.raises(ValueError):
        rt.suite_cmd("checks")
