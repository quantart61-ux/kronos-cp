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
    start = text.index(b"Zx9") if rule == "DLP_HIGH_ENTROPY_SECRET" else dlp.PATTERNS[rule].search(text).start()
    assert f[0].offset_byte == 6 + start
    assert len(f[0].secret_sha256_prefix) == 12


@pytest.mark.parametrize("text", [
    b"TOKEN=" + b"a" * 40,                                   # low entropy
    b"SECRET=" + b"0123456789abcdef" * 4,                    # 64-hex (excluded)
    b"API_KEY=DUMMY_TEST_KEY_Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd",     # test key prefix
    b"Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd5Fg0Sa",                     # high entropy but no keyword
    b"the token = pending",                                  # keyword, short value
])
def test_dlp_ignores(text):
    assert dlp.scan(text) == ()


def test_dlp_known_limit_hex_secret_is_not_found():
    # Documented limit (measured): hex entropy is at most 4.0, so the 4.5 threshold never fires.
    assert dlp.shannon(bytes(range(256))) == 8.0
    assert dlp.scan(b"API_KEY=9f86d081884c7d659a2feaa0c55ad015") == ()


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
