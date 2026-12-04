"""Paired comparison of two T10 arms on the same tasks: table + exact two-sided McNemar p (stdlib only)."""
import json
import os
import subprocess
import sys

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10")
sys.path.insert(0, HERE)
import paired_stats as ps  # noqa: E402


def test_set2_lookup_vs_slice_is_underpowered():
    a = {"bff52e9": True, "b184524": True, "0e1030e": False, "046457f": True}
    b = {"bff52e9": True, "b184524": False, "0e1030e": False, "046457f": False}
    r = ps.compare(a, b)
    assert (r["both_pass"], r["only_a"], r["only_b"], r["both_fail"]) == (1, 2, 0, 1)
    assert r["p_value"] == 0.5 and r["verdict"] == "UNDERPOWERED"


def test_exact_p_values():
    assert ps.mcnemar_exact(0, 0) == 1.0
    assert ps.mcnemar_exact(6, 0) == 0.03125
    assert abs(ps.mcnemar_exact(5, 1) - 0.21875) < 1e-12


def test_significant_when_p_below_alpha():
    a = {str(i): True for i in range(8)}
    b = {str(i): False for i in range(8)}
    assert ps.compare(a, b)["verdict"] == "A_BETTER"
    assert ps.compare(b, a)["verdict"] == "B_BETTER"


def test_only_common_tasks_and_cli(tmp_path):
    fa, fb = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    fa.write_text("\n".join(json.dumps({"task": t, "verdict": v}) for t, v in [("x", "PASS"), ("y", "FAIL"), ("z", "PASS")]) + "\n")
    fb.write_text("\n".join(json.dumps({"task": t, "verdict": v}) for t, v in [("x", "FAIL"), ("y", "FAIL")]) + "\n")
    out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "paired_stats.py"), str(fa), str(fb)], capture_output=True, text=True)
    assert out.returncode == 0
    r = json.loads(out.stdout)
    assert r["n"] == 2 and r["only_a"] == 1 and r["missing"] == ["z"]


def test_api_error_is_not_a_failure():
    a, b = {"x": True}, {"x": None}
    assert ps.compare(a, b)["n"] == 0
