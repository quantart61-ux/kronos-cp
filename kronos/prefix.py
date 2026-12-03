"""Plane 2, SPEC-02 section 6: canonical prefix ordering. Pure.
A (frozen: output contract, active decisions by decision_id, ABI) and B (r=1 skeleton by (path, uid), never by PPR score)
form the cache prefix; C (r=2 bodies, task spec, scopes, counterexample) is the volatile suffix.
Decision: prefix_hash frames A and B with "<len>:" (as section 4.1), so the A/B boundary cannot move; the RFC writes a plain
concatenation. Hypothesis: a plain concatenation would let two different (A, B) pairs share one hash."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass


def _key(row) -> tuple:
    return (row[0].encode("utf-8"), row[1].encode("utf-8"))


def prefix_hash(segment_a: str, segment_b: str) -> str:
    a, b = segment_a.encode("utf-8"), segment_b.encode("utf-8")
    return hashlib.sha256(str(len(a)).encode() + b":" + a + str(len(b)).encode() + b":" + b).hexdigest()


@dataclass(frozen=True, slots=True)
class Prompt:
    segment_a: str
    segment_b: str
    segment_c: str
    prefix_hash: str

    @property
    def text(self) -> str:
        return self.segment_a + self.segment_b + self.segment_c


def compose(*, contract: str, decisions, abi: str | None, skeleton, bodies, spec: str, scopes, counterexample: str) -> Prompt:
    """decisions: (decision_id:int, scope_glob, severity, text); skeleton / bodies: (path, uid, text)."""
    a = ["## OUTPUT CONTRACT\n", contract, "\n## ACTIVE DECISIONS\n"]
    a += [f"[{i}] {g} {s}: {t}\n" for i, g, s, t in sorted(decisions, key=lambda r: r[0])]
    if abi:
        a += ["## ABI\n", abi, "\n"]
    b = ["## SKELETON (r=1)\n"] + [f"-- {p} {u}\n{t}\n" for p, u, t in sorted(skeleton, key=_key)]
    c = ["## TARGET BODIES (r=2)\n"] + [f"-- {p} {u}\n{t}\n" for p, u, t in sorted(bodies, key=_key)]
    c += ["## TASK\n", spec, "\n## EDIT SCOPES\n", "\n".join(sorted(scopes)), "\n## COUNTEREXAMPLE\n", counterexample, "\n"]
    sa, sb, sc = "".join(a), "".join(b), "".join(c)
    return Prompt(sa, sb, sc, prefix_hash(sa, sb))
