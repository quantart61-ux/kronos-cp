"""Plane 5 audit ledger: Tier 1 audit_v2 unchanged (D1): seq_id from 0, NaN/Inf as {"$nf": ...},
hash over the raw line bytes, O_APPEND + flock + fsync on every record."""
from __future__ import annotations
import os
import re
import uuid

from .tier1 import audit

AuditWriteError = audit.AuditWriteError
SCHEMA = "1.1"


def write(path: str, *, event_type: str, error_code: int = 0, layer0_code: int | None = None,
          zone_id: str, boot_session_id: str, metrics: dict | None = None) -> dict:
    """Append one record; raises AuditWriteError on any failure (the caller must trip)."""
    return audit.append(path, {
        "schema_version": SCHEMA, "trace_id": uuid.uuid4().hex, "boot_session_id": boot_session_id,
        "zone_id": zone_id, "event_type": event_type, "error_code": error_code,
        "layer0_code": layer0_code, "metrics": metrics or {},
    })


_LINE = re.compile(r"line (\d+):")


def verify(path: str) -> tuple[bool, str, int | None]:
    """(ok, message, seq_id of the first bad record). seq_id = line - 1 (Tier 1 starts at 0)."""
    if not os.path.exists(path):
        return True, "no log yet", None
    try:
        ok, msg = audit.verify_chain(path)
    except OSError as e:     # unreadable log: same answer as a broken one (fail closed)
        return False, f"cannot read the log: {e}", None
    m = _LINE.match(msg)
    return ok, msg, (int(m.group(1)) - 1 if (not ok and m) else None)


def last_breaker_transition(path: str) -> tuple[str, str] | None:
    """(to_state, entry_hash) of the last BREAKER_TRANSITION record. Call only after verify() is ok."""
    if not os.path.exists(path):
        return None
    last = None
    with open(path, "rb") as f:
        for line in f:
            body, h = audit.split_line(line)
            ev = audit.parse_body(body).get("event", {})
            if ev.get("event_type") == "BREAKER_TRANSITION":
                last = (ev["metrics"]["to"], h)
    return last


def session_tokens(path: str) -> int:
    """Sum of `tokens` over every PROXY_REQUEST_DONE record. Call only after verify() is ok."""
    if not os.path.exists(path):
        return 0
    total = 0
    with open(path, "rb") as f:
        for line in f:
            body, _ = audit.split_line(line)
            ev = audit.parse_body(body).get("event", {})
            if ev.get("event_type") == "PROXY_REQUEST_DONE":
                n = ev.get("metrics", {}).get("tokens")
                if type(n) is int and n >= 0:
                    total += n
    return total
