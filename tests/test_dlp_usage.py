from __future__ import annotations
import pytest

from kronos import dlp
from kronos.usage import Budget, NonFiniteUsage, SideTap


@pytest.mark.parametrize("text,rule", [
    (b"key AKIAQWERTYUIOPASDFGH end", "DLP_AWS_ACCESS_KEY"),
    (b"-----BEGIN OPENSSH PRIVATE KEY-----", "DLP_PEM_PRIVATE_KEY"),
    (b"sk-ant-api03-abcdefghijklmnopqrstuv", "DLP_LLM_API_KEY"),
    (b"ghp_" + b"a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8", "DLP_GITHUB_TOKEN"),
    (b"postgres://app:hunter2@db:5432/x", "DLP_DB_URL_PASSWORD"),
    (b"TOKEN=Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd5Fg0Sa", "DLP_HIGH_ENTROPY_SECRET"),
    (b"Authorization: Bearer Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd5Fg0Sa", "DLP_HIGH_ENTROPY_SECRET"),
])
def test_dlp_finds(text, rule):
    f = dlp.scan(b'{"c":"' + text + b'"}')
    assert [x.rule_id for x in f] == [rule]
    start = text.index(b"Zx9") if rule == "DLP_HIGH_ENTROPY_SECRET" else {**dlp.PATTERNS, "DLP_DB_URL_PASSWORD": dlp._DB_URL}[rule].search(text).start()
    assert f[0].offset_byte == 6 + start
    assert len(f[0].secret_sha256_prefix) == 12


@pytest.mark.parametrize("text", [
    b"TOKEN=" + b"a" * 40,                                   # low entropy
    b"commit 0123456789abcdef0123456789abcdef01234567",       # 40-hex, no keyword (git hash)
    b"token: nextConfig.supportedLocalesList",                # identifier: no digit (measured FP)
    b"postgresql://acp:acp@127.0.0.1:5432/acp",              # loopback dev database
    b"postgres://u:u@localhost/x",                            # password = user name
    b"API_KEY=DUMMY_TEST_KEY_Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd",     # test key prefix
    b"Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd5Fg0Sa",                     # high entropy but no keyword
    b"the token = pending",                                  # keyword, short value
])
def test_dlp_ignores(text):
    assert dlp.scan(text) == ()


@pytest.mark.parametrize("text", [
    b"API_KEY=9f86d081884c7d659a2feaa0c55ad015",                                    # 32-hex
    b"SECRET=9f86d081884c7d659a2feaa0c55ad015a5b3c2d1",                             # 40-hex after a keyword
    b"TOKEN=9f86d081884c7d659a2feaa0c55ad015a5b3c2d19f86d081884c7d659a2feaa0c55ad0",  # 64-hex
])
def test_hex_secret_after_keyword_is_found(text):
    # Was a measured hole: hex entropy is at most 4.0, so the RFC's 4.5 never fired, and 40/64-hex was excluded.
    assert [f.rule_id for f in dlp.scan(text)] == ["DLP_HIGH_ENTROPY_SECRET"]


def test_secret_written_with_json_escapes_is_found():
    import json
    raw = json.dumps({"c": "key AKIAQWERTYUIOPASDFGH"}).replace("A", "\\u0041").encode()
    assert b"AKIA" not in raw
    f = dlp.scan(raw)
    assert [(x.rule_id, x.offset_byte) for x in f] == [("DLP_AWS_ACCESS_KEY", -1)]   # -1: seen only decoded


def test_db_url_allow_hosts():
    raw = b"postgresql://acp:acp-local-only@db:5432/acp"
    assert [f.rule_id for f in dlp.scan(raw)] == ["DLP_DB_URL_PASSWORD"]
    assert dlp.scan(raw, db_allow_hosts=("localhost", "127.0.0.1", "::1", "db")) == ()


def test_custom_term():
    assert [f.rule_id for f in dlp.scan(b"project falcon-7", (b"falcon-7",))] == ["DLP_CUSTOM_TERM"]


def test_sidetap_openai_and_anthropic():
    t = SideTap()
    t.feed(b'data: {"choices":[]}\n\ndata: {"usage":{"prompt_tokens":7,')
    t.feed(b'"completion_tokens":3}}\n\ndata: [DONE]\n\n')
    t.finish()
    assert t.total(999) == (10, "PROVIDER_REPORTED")
    a = SideTap()
    a.feed(b'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":11,"output_tokens":1}}}\n\n')
    a.feed(b'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":25}}\n\n')
    a.finish()
    assert a.total(999) == (36, "PROVIDER_REPORTED")


def test_sidetap_missing_or_bad_usage_falls_back_to_estimate():
    t = SideTap()
    t.feed(b'data: {"usage":{"prompt_tokens":"7","completion_tokens":-1}}\n\n')
    t.finish()
    assert t.total(100)[1] == "LOCAL_UPPER_BOUND_EST" and t.total(100)[0] > 100
    n = SideTap()
    n.feed(b'data: {"usage":{"prompt_tokens":NaN,"completion_tokens":1}}\n\n')
    with pytest.raises(NonFiniteUsage):
        n.finish()


def test_budget_precheck_and_window():
    b = Budget(max_session_tokens=1000, max_tokens_per_5m=100)
    assert b.precheck(100, 0) is None
    assert b.precheck(101, 0) == "VELOCITY_WARN"
    assert b.precheck(201, 0) == "VELOCITY_TRIP"
    assert b.precheck(1001, 0) == "HARD_BUDGET_CAP"
    assert b.record(90, 0) is False
    assert b.precheck(20, 1) == "VELOCITY_WARN"
    assert b.precheck(20, 300 * 10**9) is None          # the first record left the window
    assert b.record(710, 300 * 10**9) is True           # 800 of 1000 = 80%


# Audit round 2 (Risk 1): a loopback host alone must not exempt a real password.
@pytest.mark.parametrize("url,blocked", [
    (b"postgresql://acp:acp-local-only@db:5432/acp", False),        # real dev password in Tier 2 compose
    (b"postgresql://acp:acp-ci-only@127.0.0.1:5432/acp", False),    # real dev password in Tier 2 CI
    (b"postgres://acp:acp@localhost/x", False),                     # password equals the user name
    (b"postgres://app:changeme@localhost/x", False),
    (b"postgres://admin:Hunter2!@localhost/x", True),               # short, real, on loopback: must block
    (b"postgres://admin:Xk9-local-Qz7mPw@localhost/x", True),       # one dev word does not make it a dev password
    (b"postgres://app:changeme@prod-db.example.com/x", True),       # dev password, but a remote host
])
def test_db_url_needs_loopback_host_and_dev_password(url, blocked):
    got = dlp.scan(url, db_allow_hosts=("localhost", "127.0.0.1", "::1", "db"))
    assert bool(got) is blocked


# OmniRoute answers HTTP 200 and puts the error INSIDE the stream (measured on the owner's WSL, 2026-12-03).
def test_sidetap_sees_an_error_event_inside_a_200_stream():
    t = SideTap()
    t.feed(b'data: {"id":"chatcmpl-keepalive","model":"keepalive","choices":[]}\n\n' * 3)
    t.feed(b'data: {"error":{"message":"All credentials ... cooling down","code":"model_cooldown"}}\n\n')
    t.finish()
    assert t.error_seen is True
    ok = SideTap()
    ok.feed(b'data: {"choices":[{"delta":{"content":"error handling"}}]}\n\ndata: [DONE]\n\n')
    ok.finish()
    assert ok.error_seen is False       # the word "error" in the text is not an error event
