"""KRONOS_BACKEND=claude-cli: the model is `claude -p` (owner's subscription) with NO tools, run in an empty directory,
so it sees only the prompt (the slice must stay a slice). A fake `claude` on PATH records what it got."""
import json
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "experiments", "t10"))
import run_task as rt  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
rec = {"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(), "cwd_list": os.listdir(".")}
i = sys.argv.index("--system-prompt-file")
rec["system"] = open(sys.argv[i + 1]).read()
open(os.environ["FAKE_LOG"], "w").write(json.dumps(rec))
mode = os.environ.get("FAKE_MODE", "ok")
if mode == "crash":
    print("boom", file=sys.stderr); sys.exit(1)
print(json.dumps({"type": "result", "is_error": mode == "error", "result": "Usage limit reached" if mode == "error" else "REPLY TEXT",
                  "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 2, "output_tokens": 7},
                  "total_cost_usd": 0.001, "stop_reason": "end_turn"}))
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    b = tmp_path / "bin"
    b.mkdir()
    (b / "claude").write_text(FAKE)
    (b / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    monkeypatch.setenv("KRONOS_BACKEND", "claude-cli")
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.json"))
    return tmp_path / "log.json"


MSGS = [{"role": "system", "content": "SYS RULES"}, {"role": "user", "content": "SLICE"},
        {"role": "assistant", "content": "FIRST REPLY"}, {"role": "user", "content": "FEEDBACK ONE"}]


def test_cli_call_has_no_tools_and_empty_cwd(fake):
    reply, usage = rt.ask("haiku", MSGS)
    rec = json.loads(fake.read_text())
    a = rec["argv"]
    assert reply == "REPLY TEXT"
    assert a[0] == "-p" and a[a.index("--model") + 1] == "haiku"
    assert a[a.index("--tools") + 1] == ""
    assert "--output-format" in a and a[a.index("--output-format") + 1] == "json"
    assert a[a.index("--max-turns") + 1] == "1" and "--no-session-persistence" in a and "--strict-mcp-config" in a
    assert rec["system"] == "SYS RULES"
    assert rec["cwd_list"] == [] and not rec["cwd"].startswith(os.getcwd())
    assert usage["prompt_tokens"] == 17 and usage["completion_tokens"] == 7 and usage["cost_usd"] == 0.001


def test_cli_conversation_is_flattened_in_order(fake):
    rt.ask("haiku", MSGS)
    s = json.loads(fake.read_text())["stdin"]
    assert s.index("SLICE") < s.index("YOUR EARLIER REPLY") < s.index("FIRST REPLY") < s.index("FEEDBACK") < s.index("FEEDBACK ONE")


def test_cli_error_and_crash_raise(fake, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "error")
    with pytest.raises(RuntimeError, match="Usage limit"):
        rt.ask("haiku", MSGS)
    monkeypatch.setenv("FAKE_MODE", "crash")
    with pytest.raises(RuntimeError, match="exit 1"):
        rt.ask("haiku", MSGS)
