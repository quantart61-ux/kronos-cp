"""Plane 2, SPEC-02 section 4: canonical state hashes and the cycle guard (T9). Pure: no file, no clock.
Every field is length-prefixed ("<byte_len>:<bytes>") before hashing; rows are sorted by their UTF-8 bytes.
Hypothesis: the final StateRootHash joins three fixed-length hex digests with a fixed tag, so it needs no prefix."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, replace

CYCLE_CODE = 203        # ERR_MERKLE_CYCLE_DETECTED


def _lp(s: str) -> bytes:
    b = s.encode("utf-8")
    return str(len(b)).encode("ascii") + b":" + b


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tree_hash(files) -> str:
    """files: (canonical_path, zone_id, content_hash) rows."""
    rows = sorted(files, key=lambda r: r[0].encode("utf-8"))
    return _sha(b"".join(_lp(p) + _lp(z) + _lp(h) for p, z, h in rows))


def decision_hash(decisions) -> str:
    """decisions: (decision_id:int, scope_glob, severity, content_hash) rows with is_active = 1."""
    rows = sorted(decisions, key=lambda r: r[0])
    return _sha(b"".join(_lp(str(i)) + _lp(g) + _lp(s) + _lp(c) for i, g, s, c in rows))


def task_dag_hash(tasks) -> str:
    """tasks: (task_id, status, spec_md, target_nodes_json) rows."""
    rows = sorted(tasks, key=lambda r: r[0].encode("utf-8"))
    return _sha(b"".join(_lp(i) + _lp(st) + _lp(_sha(sp.encode("utf-8"))) + _lp(n) for i, st, sp, n in rows))


def state_root_hash(tree: str, decision: str, task_dag: str) -> str:
    return _sha(b"KRONOS_STATE_V1" + tree.encode("ascii") + decision.encode("ascii") + task_dag.encode("ascii"))


@dataclass(frozen=True, slots=True)
class CycleGuard:
    base: str
    visited: tuple = ()
    last_sig: str | None = None
    last_tier: str | None = None

    def record(self, candidate: str, error_signature: str, tier: str) -> tuple["CycleGuard", int]:
        """Rule 1: the candidate equals the base or an earlier candidate. Rule 2: the same error signature
        twice in a row on the same tier. Returns (next guard, 0 or 203)."""
        if candidate == self.base or candidate in self.visited:
            return self, CYCLE_CODE
        if self.last_tier == tier and self.last_sig == error_signature:
            return self, CYCLE_CODE
        return replace(self, visited=self.visited + (candidate,), last_sig=error_signature, last_tier=tier), 0
