"""Plane 5 breaker (decision D2): a KRONOS layer, Tier 1 breaker.py is not modified.
Pure: step(snapshot, event, now_ns) reads no clock and no file, so every run is reproducible."""
from __future__ import annotations
from dataclasses import dataclass, replace
from typing import Optional

NORMAL, DEGRADED, TRIPPED, RECOVERY_PENDING = "NORMAL", "DEGRADED", "TRIPPED", "RECOVERY_PENDING"

# Event kinds that trip from any state (RFC SPEC-05 section 3.3).
HARD = {"AUDIT_IO_ERROR", "ZONE_VIOLATION", "NON_FINITE_TELEMETRY", "HARD_BUDGET_CAP", "CHAIN_CORRUPTED"}
# Kinds that move NORMAL -> DEGRADED.
SOFT = {"SOFT_BUDGET_WARN", "VELOCITY_WARN"}
CLEAN = "CLEAN"            # a request that finished with no warning
ACK = "HUMAN_ACK"
DLP_BLOCK = "DLP_BLOCK"
VELOCITY_TRIP = "VELOCITY_TRIP"  # more than 2x the 5-minute cap
UPSTREAM_ERROR = "UPSTREAM_ERROR"
ACK_MIN_REASON = 12
DLP_WINDOW_NS = 600 * 10**9
DLP_DEGRADE, DLP_TRIP = 3, 5


@dataclass(frozen=True, slots=True)
class Config:
    k_clean: int = 3       # D3: KRONOS default 3 (Tier 1 uses 5; the difference is intended)


@dataclass(frozen=True, slots=True)
class Snapshot:
    state: str = NORMAL
    consecutive_clean: int = 0
    trip_reason: str = ""
    trip_event_hash: Optional[str] = None   # entry_hash of the audit record that logged the trip
    last_transition_ns: int = 0
    dlp_block_ns: tuple = ()                # DLP blocks inside the 10-minute window


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    trip_event_hash: Optional[str] = None   # HUMAN_ACK only
    reason: str = ""                        # HUMAN_ACK only


def _to(s: Snapshot, state: str, now_ns: int, **kw) -> Snapshot:
    return replace(s, state=state, consecutive_clean=0, last_transition_ns=now_ns, **kw)


def _trip(s: Snapshot, why: str, now_ns: int) -> Snapshot:
    return _to(s, TRIPPED, now_ns, trip_reason=why, trip_event_hash=None)


def step(s: Snapshot, e: Event, now_ns: int, cfg: Config = Config()) -> tuple[Snapshot, int]:
    """Return (next snapshot, error code). The code is 506 for a rejected HUMAN_ACK, else 0."""
    if s.state == TRIPPED:
        if e.kind != ACK:
            return s, 0     # nothing but a valid ACK leaves TRIPPED; the first trip reason is kept
        ok = (s.trip_event_hash is not None and e.trip_event_hash == s.trip_event_hash
              and len(e.reason.strip()) >= ACK_MIN_REASON)
        return (_to(s, RECOVERY_PENDING, now_ns), 0) if ok else (s, 506)
    if e.kind == ACK:
        return s, 506       # nothing to acknowledge
    if s.state == RECOVERY_PENDING:
        if e.kind != CLEAN:
            return _trip(s, e.kind, now_ns), 0     # any fault in the recovery window trips again
        n = s.consecutive_clean + 1
        return (_to(s, NORMAL, now_ns) if n >= cfg.k_clean else replace(s, consecutive_clean=n)), 0
    if e.kind in HARD or e.kind == VELOCITY_TRIP:
        return _trip(s, e.kind, now_ns), 0
    if e.kind == DLP_BLOCK:
        recent = tuple(t for t in s.dlp_block_ns if now_ns - t < DLP_WINDOW_NS) + (now_ns,)
        s = replace(s, dlp_block_ns=recent)
        if len(recent) >= DLP_TRIP:
            return _trip(s, "DLP_REPEATED_LEAK", now_ns), 0
        if len(recent) >= DLP_DEGRADE and s.state == NORMAL:
            return _to(s, DEGRADED, now_ns), 0
        return replace(s, consecutive_clean=0), 0
    if e.kind in SOFT:
        return (_to(s, DEGRADED, now_ns) if s.state == NORMAL else replace(s, consecutive_clean=0)), 0
    if e.kind == CLEAN:
        if s.state == DEGRADED:
            n = s.consecutive_clean + 1
            return (_to(s, NORMAL, now_ns) if n >= cfg.k_clean else replace(s, consecutive_clean=n)), 0
        return s, 0
    if e.kind == UPSTREAM_ERROR:
        return replace(s, consecutive_clean=0), 0
    raise ValueError(f"unknown event kind {e.kind!r}")


def bind_trip_hash(s: Snapshot, entry_hash: str) -> Snapshot:
    """After the trip is written to the audit log, the ACK must name that record."""
    return replace(s, trip_event_hash=entry_hash) if s.state == TRIPPED else s
