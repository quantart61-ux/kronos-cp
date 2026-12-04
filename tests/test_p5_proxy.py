"""Acceptance tests P5-T1, P5-T2, P5-T3, P5-T6, P5-T8 (RFC SPEC-05 section 7), through real HTTP."""
from __future__ import annotations
import errno
import hashlib
import json
import os

from conftest import Upstream, run, running
from kronos import ledger
from kronos.breaker import DEGRADED, NORMAL, RECOVERY_PENDING, TRIPPED

CHAT = "/v1/chat/completions"


async def _post(s, url, body: bytes, **headers):
    async with s.post(url + CHAT, data=body, headers={"content-type": "application/json", **headers}) as r:
        return r.status, await r.read(), dict(r.headers)


async def _health(s, url):
    async with s.get(url + "/kronos/health") as r:
        return await r.json()


def _events(path):
    out = []
    with open(path, "rb") as f:
        for line in f:
            body, _ = ledger.audit.split_line(line)
            out.append(ledger.audit.parse_body(body)["event"])
    return out


# P5-T1 (T4): the upstream receives the exact bytes; the SSE stream comes back unchanged.
def test_p5_t1_byte_for_byte(tmp_path, upstream):
    msgs = ",\n   ".join('{ "content" : "m%d \\u00e9 \\t x" ,"role":"user"}' % i for i in range(2000))
    body = ('{  "stream":true ,"model" :"m", "messages":[\n   ' + msgs + "\n] , \"a\":1 }").encode()
    upstream.chunks = [f"data: {{\"i\":{i}}}\n\n".encode() for i in range(50)] + [b"data: [DONE]\n\n"]

    async def go():
        async with running(tmp_path, upstream, max_session_tokens=10**9, max_tokens_per_5m=10**9) as (k, s, url):
            status, got, _ = await _post(s, url, body)
            return status, got
    status, got = run(go())
    assert status == 200
    assert len(upstream.bodies) == 1
    assert hashlib.sha256(upstream.bodies[0]).digest() == hashlib.sha256(body).digest()
    assert got == b"".join(upstream.chunks)


# P5-T2 (T5): 403/101, zero bytes upstream, a DLP record, and no raw secret in the log.
AWS = "AKIA" + "QWERTYUIOPASDFGH"
PEM = "-----BEGIN RSA PRIVATE KEY-----\\nMIIEow"
HIGH = "API_KEY=" + "Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd5Fg0Sa"


def test_p5_t2_dlp_blocks_and_never_logs_the_secret(tmp_path, upstream):
    async def go():
        async with running(tmp_path, upstream) as (k, s, url):
            res = []
            for secret in (AWS, PEM, HIGH):
                body = json.dumps({"messages": [{"role": "user", "content": f"here: {secret}"}]}).encode()
                res.append(await _post(s, url, body))
            return res, k.snap.state
    res, state = run(go())
    assert [(st, h["X-Kronos-Code"]) for st, _, h in res] == [(403, "101")] * 3
    assert upstream.bodies == []
    log = (tmp_path / "audit_zone_b.jsonl").read_bytes()
    for secret in (AWS, "MIIEow", "Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hc1Jd5Fg0Sa"):
        assert secret.encode() not in log
    kinds = [e["event_type"] for e in _events(tmp_path / "audit_zone_b.jsonl")]
    assert kinds.count("DLP_BLOCK") == 3
    assert state == DEGRADED        # 3 blocks in 10 minutes (RFC section 3.3)


# P5-T3 (T6): an audit write failure -> 503/503, nothing forwarded, health shows TRIPPED.
def test_p5_t3_audit_fsync_enospc_fails_closed(tmp_path, upstream, monkeypatch):
    def enospc(fd):
        raise OSError(errno.ENOSPC, "No space left on device")

    async def go():
        async with running(tmp_path, upstream) as (k, s, url):
            monkeypatch.setattr(os, "fsync", enospc)
            first = await _post(s, url, b'{"messages":[]}')
            monkeypatch.undo()
            second = await _post(s, url, b'{"messages":[]}')
            return first, second, await _health(s, url)
    first, second, health = run(go())
    assert (first[0], first[2]["X-Kronos-Code"]) == (503, "503")
    assert (second[0], second[2]["X-Kronos-Code"]) == (503, "501")     # stays tripped after the disk recovers
    assert upstream.bodies == []
    assert health["breaker_state"] == TRIPPED and health["trip_reason"] == "AUDIT_IO_ERROR"


def test_p5_t3_audit_path_unwritable_fails_closed(tmp_path, upstream):
    d = tmp_path / "log"

    async def go():
        async with running(tmp_path, upstream, audit_path=str(d)) as (k, s, url):
            d.mkdir()   # after start: open() of a directory fails even for root (chmod 0444 does not stop root)
            return await _post(s, url, b'{"messages":[]}'), await _health(s, url)
    (status, _, h), health = run(go())
    assert (status, h["X-Kronos-Code"]) == (503, "503")
    assert upstream.bodies == [] and health["breaker_state"] == TRIPPED


# P5-T6: soft warning at 80% -> DEGRADED; hard cap -> 403/502 and TRIPPED; 5-minute window -> 403/507 (403: SDKs do not retry it, L19/plan).
def test_p5_t6_budget_with_reported_usage(tmp_path):
    up = Upstream()
    up.sse_with_usage(prompt=3000, completion=1000)

    async def go():
        async with running(tmp_path, up, max_session_tokens=10_000, max_tokens_per_5m=50_000) as (k, s, url):
            states, codes = [], []
            for _ in range(4):
                st, _, h = await _post(s, url, b'{"messages":[{"role":"user","content":"hi"}]}')
                codes.append((st, h.get("X-Kronos-Code")))
                states.append(k.snap.state)
            return states, codes, k.budget.session_total
    states, codes, total = run(go())
    assert codes[:3] == [(200, None)] * 3
    assert states[:3] == [NORMAL, DEGRADED, DEGRADED]      # 4000 then 8000 of 10000: 80% reached
    # The cap is checked BEFORE a request, and the answer's size is unknown then: request 3 starts
    # at 8000 and overshoots to 12000. Request 4 is refused and the breaker trips.
    assert codes[3] == (403, "502") and states[3] == TRIPPED
    assert total == 12000


def test_p5_t6_hidden_usage_is_never_counted_as_zero(tmp_path):
    up = Upstream()     # default chunks carry no usage field
    body = b'{"messages":[{"role":"user","content":"' + b"x" * 1000 + b'"}]}'

    async def go():
        async with running(tmp_path, up, max_session_tokens=10**9, max_tokens_per_5m=5_000) as (k, s, url):
            res = [await _post(s, url, body) for _ in range(6)]
            return [(st, h.get("X-Kronos-Code")) for st, _, h in res], k.snap.state, k.budget.session_total
    codes, state, total = run(go())
    per_request = len(body) + sum(len(c) for c in up.chunks)
    assert total == per_request * codes.count((200, None)) > 0
    assert (403, "507") in codes                # the 5-minute cap stops the loop
    assert state == DEGRADED


# P5-T8: a corrupted history -> TRIPPED at start (505), nothing forwarded, log not appended to.
def test_p5_t8_corrupt_log_at_start(tmp_path, upstream):
    p = tmp_path / "audit_zone_b.jsonl"
    for i in range(5):
        ledger.write(str(p), event_type="X", zone_id="ZONE_B", boot_session_id="b", metrics={"i": i})
    lines = p.read_bytes().split(b"\n")
    lines[2] = lines[2].replace(b'"i":2', b'"i":7')
    p.write_bytes(b"\n".join(lines))
    before = p.read_bytes()

    async def go():
        async with running(tmp_path, upstream) as (k, s, url):
            return await _post(s, url, b'{"messages":[]}'), await _health(s, url)
    (status, _, h), health = run(go())
    assert (status, h["X-Kronos-Code"]) == (503, "501")
    assert health["breaker_state"] == TRIPPED and health["startup_error"].startswith("505")
    assert upstream.bodies == [] and p.read_bytes() == before


# Restart and recovery: a restart never clears a trip; only a valid ACK + K clean requests do.
def test_restart_keeps_trip_and_ack_recovers(tmp_path, upstream):
    async def trip():
        async with running(tmp_path, upstream) as (k, s, url):
            await _post(s, url, b'{"messages":[]}', **{"X-Kronos-Zone": "ZONE_A"})   # zone violation
            return k.snap.trip_event_hash

    h = run(trip())
    assert h and len(h) == 64

    async def restart():
        async with running(tmp_path, upstream) as (k, s, url):
            out = {"after_restart": k.snap.state}
            for body in ({"trip_event_hash": h, "reason": "short"}, {"trip_event_hash": "0" * 64,
                                                                    "reason": "looked at it, fixed config"}):
                async with s.post(url + "/kronos/ack", json=body) as r:
                    out.setdefault("bad_acks", []).append((r.status, r.headers["X-Kronos-Code"]))
            async with s.post(url + "/kronos/ack", json={"trip_event_hash": h,
                                                         "reason": "zone header was a test, fixed"}) as r:
                out["ack"] = (r.status, k.snap.state)
            for _ in range(3):
                await _post(s, url, b'{"messages":[]}')
            out["end"] = k.snap.state
            return out
    out = run(restart())
    assert out["after_restart"] == TRIPPED
    assert out["bad_acks"] == [(400, "506"), (400, "506")]
    assert out["ack"] == (200, RECOVERY_PENDING)
    assert out["end"] == NORMAL
    assert len(upstream.bodies) == 3
    ok, _, _ = ledger.verify(str(tmp_path / "audit_zone_b.jsonl"))
    assert ok


def test_redirect_from_upstream_is_blocked_and_trips(tmp_path, upstream):
    upstream.redirect = True

    async def go():
        async with running(tmp_path, upstream) as (k, s, url):
            return await _post(s, url, b'{"messages":[]}'), k.snap.state
    (status, _, h), state = run(go())
    assert (status, h["X-Kronos-Code"]) == (403, "106") and state == TRIPPED


def test_upstream_down_is_105(tmp_path, upstream):
    async def go():
        async with running(tmp_path, upstream) as (k, s, url):
            object.__setattr__(k.cfg, "upstream", "http://127.0.0.1:9")    # nothing listens on port 9
            return await _post(s, url, b'{"messages":[]}'), k.snap.state
    (status, _, h), state = run(go())
    assert (status, h["X-Kronos-Code"]) == (502, "105") and state == NORMAL


def test_non_loopback_upstream_refused_at_start():
    import pytest
    from kronos.proxy import Kronos, ProxyConfig
    for bad in ("http://10.0.0.5:20128", "https://127.0.0.1:20128", "http://example.com"):
        with pytest.raises(ValueError, match="106"):
            Kronos(ProxyConfig(upstream=bad, audit_path="/nonexistent/x"))


def test_unreadable_log_at_start_trips(tmp_path, upstream):
    d = tmp_path / "log"
    d.mkdir()

    async def go():
        async with running(tmp_path, upstream, audit_path=str(d)) as (k, s, url):
            return await _post(s, url, b'{"messages":[]}'), await _health(s, url)
    (status, _, h), health = run(go())
    assert (status, h["X-Kronos-Code"]) == (503, "501") and health["startup_error"].startswith("505")
    assert upstream.bodies == []


# Audit round 2 (Risk 2): the 5-minute window expires on the REAL clock, through real HTTP.
def test_p5_t6_window_expires_on_the_real_clock(tmp_path, upstream):
    import asyncio
    body = b'{"messages":[{"role":"user","content":"' + b"x" * 400 + b'"}]}'
    per = len(body) + sum(len(c) for c in upstream.chunks)

    async def go():
        async with running(tmp_path, upstream, max_session_tokens=10**9, max_tokens_per_5m=per * 2 - 1,
                           window_seconds=2) as (k, s, url):
            first = [await _post(s, url, body) for _ in range(3)]      # 2 fit in the cap, the 3rd does not
            await asyncio.sleep(2.3)
            return first, await _post(s, url, body)
    first, later = run(go())
    assert [(st, h.get("X-Kronos-Code")) for st, _, h in first] == [(200, None), (200, None), (403, "507")]
    assert later[0] == 200      # the old tokens left the window


def test_error_event_in_a_200_stream_is_an_upstream_error_not_a_clean_request(tmp_path):
    up = Upstream()
    up.chunks = [b'data: {"model":"keepalive","choices":[]}\n\n'] * 4 + [
        b'data: {"error":{"message":"cooling down","code":"model_cooldown"}}\n\n']
    body = b'{"messages":[{"role":"user","content":"hi"}]}'

    async def go():
        async with running(tmp_path, up, max_session_tokens=10**9, max_tokens_per_5m=10**9) as (k, s, url):
            k.snap = k.snap.__class__(state=DEGRADED, consecutive_clean=2, last_transition_ns=0)
            res = await _post(s, url, body)
            return res, k.snap, k.budget.session_total
    (status, got, _), snap, charged = run(go())
    assert status == 200 and got == b"".join(up.chunks)     # still passed through unchanged
    assert snap.state == DEGRADED and snap.consecutive_clean == 0   # not counted towards recovery
    assert charged == len(body)         # nothing ran: charge the estimate, not the keepalive bytes
    done = [e for e in _events(tmp_path / "audit_zone_b.jsonl") if e["event_type"] == "PROXY_REQUEST_DONE"]
    assert done[0]["metrics"]["upstream_error"] is True


# Budget survives a restart: session tokens are rebuilt from the PROXY_REQUEST_DONE records (RFC asks for it).
def test_restart_rebuilds_session_budget_from_the_log(tmp_path, upstream):
    body = json.dumps({"messages": [{"role": "user", "content": "x" * 300}]}).encode()

    async def first():
        async with running(tmp_path, upstream, max_session_tokens=10**6, max_tokens_per_5m=10**9) as (k, s, url):
            for _ in range(2):
                await _post(s, url, body)
            return k.budget.session_total

    spent = run(first())
    assert spent > 0

    async def second():
        async with running(tmp_path, upstream, max_session_tokens=spent + 10, max_tokens_per_5m=10**9) as (k, s, url):
            before = k.budget.session_total
            status, _, headers = await _post(s, url, body)
            return before, status, headers.get("X-Kronos-Code")
    before, status, code = run(second())
    assert before == spent
    assert (status, code) == (403, "502")
