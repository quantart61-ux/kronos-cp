"""P5-T4 (chain + NaN/Inf), P5-T5 (pure breaker, hypothesis), P5-T7 (8 concurrent writers)."""
from __future__ import annotations
import multiprocessing as mp
import subprocess
import sys

from hypothesis import given, settings, strategies as st

from kronos import breaker as B
from kronos import ledger


def _cli(*args):
    return subprocess.run([sys.executable, "-m", "kronos", *args], capture_output=True, text=True)


def _write100(p):
    specials = {10: float("nan"), 20: float("inf"), 30: float("-inf")}
    for i in range(100):
        ledger.write(str(p), event_type="PROXY_REQUEST_DONE", zone_id="ZONE_B", boot_session_id="b",
                     metrics={"i": i, "latency_ms": specials.get(i, 1.5)})


# P5-T4. Decision D1: Tier 1 format, so seq_id starts at 0 and NaN/Inf are {"$nf": ...}.
def test_p5_t4_chain_ok_and_non_finite_encoding(tmp_path):
    p = tmp_path / "a.jsonl"
    _write100(p)
    r = _cli("verify-chain", str(p))
    assert r.returncode == 0 and "100 entries" in r.stdout
    lines = p.read_bytes().split(b"\n")
    assert b'"latency_ms":{"$nf":"NaN"}' in lines[10]
    assert b'"latency_ms":{"$nf":"+Inf"}' in lines[20]
    assert b'"latency_ms":{"$nf":"-Inf"}' in lines[30]
    assert b'"latency_ms":null' not in p.read_bytes()     # orjson would write null for NaN


def test_p5_t4_one_byte_on_line_47_is_found(tmp_path):
    p = tmp_path / "a.jsonl"
    _write100(p)
    data = bytearray(p.read_bytes())
    start = sum(len(x) + 1 for x in bytes(data).split(b"\n")[:46])    # line 47 = seq_id 46
    i = data.index(b'"i":46', start) + 5
    data[i] = ord("7")
    p.write_bytes(bytes(data))
    r = _cli("verify-chain", str(p))
    assert r.returncode == 1 and r.stdout.startswith("505") and "seq_id=46" in r.stdout


def test_p5_t4_deleted_line_90_is_found(tmp_path):
    p = tmp_path / "a.jsonl"
    _write100(p)
    lines = p.read_bytes().split(b"\n")
    del lines[89]       # line 90 = seq_id 89; line 90 is now seq 90, whose prev_hash points at 89
    p.write_bytes(b"\n".join(lines))
    r = _cli("verify-chain", str(p))
    assert r.returncode == 1 and r.stdout.startswith("505") and "seq_id=89" in r.stdout


# P5-T5: step() is deterministic; TRIPPED leaves only on a valid ACK; any fault in recovery trips.
KINDS = sorted(B.HARD | B.SOFT | {B.CLEAN, B.DLP_BLOCK, B.VELOCITY_TRIP, B.UPSTREAM_ERROR, B.ACK})
TRIP_HASH = "ab" * 32
events = st.lists(st.tuples(
    st.sampled_from(KINDS), st.sampled_from([TRIP_HASH, "cd" * 32, None]),
    st.sampled_from(["", "short", "a valid reason text"]), st.integers(0, 10**9)), max_size=40)


def _run(seq):
    s, out, now = B.Snapshot(), [], 0
    for kind, h, reason, dt in seq:
        now += dt
        prev = s
        s, code = B.step(s, B.Event(kind, h, reason), now)
        if s.state == B.TRIPPED and prev.state != B.TRIPPED:
            s = B.bind_trip_hash(s, TRIP_HASH)      # what the proxy does after logging the trip
        out.append((prev, kind, h, reason, s, code))
    return out


@settings(max_examples=300, deadline=None)
@given(events)
def test_p5_t5_breaker_properties(seq):
    a, b = _run(seq), _run(seq)
    assert a == b                                       # deterministic, no hidden clock
    for prev, kind, h, reason, s, code in a:
        if prev.state == B.TRIPPED:
            valid = kind == B.ACK and h == TRIP_HASH and len(reason.strip()) >= B.ACK_MIN_REASON
            assert s.state == (B.RECOVERY_PENDING if valid else B.TRIPPED)
            assert code == (0 if valid or kind != B.ACK else 506)
        if prev.state == B.RECOVERY_PENDING and kind not in (B.CLEAN, B.ACK):
            assert s.state == B.TRIPPED
        if prev.state != B.TRIPPED and kind == B.ACK:     # a second ACK is refused, not a fault
            assert (s, code) == (prev, 506)
        if s.state == B.NORMAL and prev.state != B.NORMAL:
            assert prev.state in (B.DEGRADED, B.RECOVERY_PENDING) and kind == B.CLEAN


def test_recovery_needs_k_clean_in_a_row():
    s = B.Snapshot(state=B.TRIPPED, trip_event_hash=TRIP_HASH)
    s, code = B.step(s, B.Event(B.ACK, TRIP_HASH, "checked the disk, ok"), 1)
    assert (s.state, code) == (B.RECOVERY_PENDING, 0)
    for i in range(2):
        s, _ = B.step(s, B.Event(B.CLEAN), 2 + i)
        assert s.state == B.RECOVERY_PENDING
    s, _ = B.step(s, B.Event(B.CLEAN), 5)
    assert s.state == B.NORMAL


def test_every_fault_during_recovery_trips_again():
    """Deterministic version of one property: no fault kind is tolerated while RECOVERY_PENDING."""
    kinds = sorted(B.HARD | B.SOFT | {B.DLP_BLOCK, B.VELOCITY_TRIP, B.UPSTREAM_ERROR})
    for kind in kinds:
        s = B.Snapshot(state=B.TRIPPED, trip_event_hash=TRIP_HASH)
        s, _ = B.step(s, B.Event(B.ACK, TRIP_HASH, "checked the disk, ok"), 1)
        s, code = B.step(s, B.Event(kind), 2)
        assert (s.state, code, s.trip_reason) == (B.TRIPPED, 0, kind), kind


def test_dlp_window_degrades_at_3_and_trips_at_5():
    s, states = B.Snapshot(), []
    for i in range(5):
        s, _ = B.step(s, B.Event(B.DLP_BLOCK), i * 10**9)
        states.append(s.state)
    assert states == [B.NORMAL, B.NORMAL, B.DEGRADED, B.DEGRADED, B.TRIPPED]
    s2, _ = B.step(B.Snapshot(), B.Event(B.DLP_BLOCK), 0)
    s2, _ = B.step(s2, B.Event(B.DLP_BLOCK), 1)
    s2, _ = B.step(s2, B.Event(B.DLP_BLOCK), B.DLP_WINDOW_NS + 1)   # the first block left the window
    assert s2.state == B.NORMAL


# P5-T7: 8 processes x 50 records -> 400 lines, seq 0..399, chain valid.
def _writer(path, w):
    for i in range(50):
        ledger.write(path, event_type="STRESS", zone_id="ZONE_B", boot_session_id=f"w{w}", metrics={"i": i})


def test_p5_t7_eight_concurrent_writers(tmp_path):
    p = str(tmp_path / "a.jsonl")
    ctx = mp.get_context("spawn")
    procs = [ctx.Process(target=_writer, args=(p, w)) for w in range(8)]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join(120)
    assert [pr.exitcode for pr in procs] == [0] * 8
    ok, msg, _ = ledger.verify(p)
    assert ok and msg == "ok, 400 entries"
    seqs = [ledger.audit.parse_body(ledger.audit.split_line(l + b"\n")[0])["seq_id"]
            for l in open(p, "rb").read().split(b"\n") if l]
    assert seqs == list(range(400))
