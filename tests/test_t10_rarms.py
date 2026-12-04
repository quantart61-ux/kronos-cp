"""Arms rslice / rlookup: the slice comes from rslice.make_slice (no fix-commit input), built from the failing output
of the task's tests on the parent; build_slice.py (which reads the fix commit) is not used."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402


def test_rslice_uses_failing_output_and_not_the_fix_commit(tmp_path, monkeypatch):
    (tmp_path / "governance").mkdir(); (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "governance" / "m.py").write_text("def f():\n    return 1  # F_END\n")
    (tmp_path / "tests" / "test_a.py").write_text("from governance.m import f\ndef test_a():\n    assert f() == 2\n")
    (tmp_path / "tests" / "fixtures" / "fx.py").write_text("DATA = 1\n")
    calls = []

    def fake_sh(cmd, cwd, timeout=900):
        calls.append(cmd)
        return (1, "E   assert 1 == 2 FAIL_MARK") if "pytest" in cmd else (0, "")
    monkeypatch.setattr(rt, "sh", fake_sh)
    monkeypatch.setattr(rt.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("oracle slicer called")))
    s = rt.slice_for("rslice", "/no/tier1", "deadbee", str(tmp_path), ["tests/test_a.py", "tests/fixtures/fx.py"])
    assert "FAIL_MARK" in s and "# F_END" in s
    assert any(c[0] == "./build.sh" for c in calls)
    assert all("tests/fixtures/fx.py" not in c for c in calls)        # fixtures are data, not tests


def test_need_and_note_for_rlookup_only():
    m = rt.initial_messages("rlookup", "S", "/x")
    assert rt.NEED_NOTE in m[0]["content"] and m[1]["content"] == "S"
    assert rt.NEED_NOTE not in rt.initial_messages("rslice", "S", "/x")[0]["content"]
    assert rt.need_feedback("/x", "rslice", "NO_BLOCKS", "NEED: governance/m.py") == ([], None)


def test_rslice_import_works_under_python_isolated_mode(tmp_path):
    """run_task.py runs as `python -I`, which does not put the script's directory on sys.path (found by the e2e run)."""
    import subprocess
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10", "run_task.py")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    assert 0\n")
    code = ("import importlib.util, sys\n"
            f"spec = importlib.util.spec_from_file_location('rtx', {path!r}); m = importlib.util.module_from_spec(spec)\n"
            "sys.argv = ['x']\n"
            "spec.loader.exec_module(m)\n"
            "m.sh = lambda cmd, cwd, timeout=900: (1, 'E boom')\n"
            f"print(len(m.slice_for('rslice', '/n', 'c', {str(tmp_path)!r}, ['tests/test_a.py'])))\n")
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=str(tmp_path))
    assert p.returncode == 0, p.stderr[-800:]


def test_rlookup_gets_the_files_it_asks_for(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "m.py").write_text("RLOOKUP_CONTENT = 1\n")
    needs, fb = rt.need_feedback(str(tmp_path), "rlookup", "NO_BLOCKS", "NEED: governance/m.py\n")
    assert needs == ["governance/m.py"] and "RLOOKUP_CONTENT = 1" in fb
