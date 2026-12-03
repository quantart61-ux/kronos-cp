"""SPEC-02 section 4 (Plane 2): length-prefixed canonical hashes and the cycle guard (P2-T6, code 203)."""
from __future__ import annotations
import hashlib
import random

from kronos import merkle


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def lp(s: str) -> bytes:       # independent re-implementation of "<byte_len>:<bytes>"
    b = s.encode("utf-8")
    return str(len(b)).encode() + b":" + b


def test_tree_hash_matches_hand_built_bytes():
    files = [("src/b.py", "ZONE_B", "h2"), ("src/a.py", "ZONE_B", "h1")]
    want = sha(lp("src/a.py") + lp("ZONE_B") + lp("h1") + lp("src/b.py") + lp("ZONE_B") + lp("h2"))
    assert merkle.tree_hash(files) == want


def test_length_prefix_removes_boundary_collisions():
    assert merkle.tree_hash([("ab", "c", "d")]) != merkle.tree_hash([("a", "bc", "d")])
    assert merkle.tree_hash([("a", "b", "cd")]) != merkle.tree_hash([("a", "bc", "d")])


def test_row_order_does_not_matter_and_sort_is_utf8_bytes():
    rows = [(p, "ZONE_B", "h") for p in ["z.py", "é.py", "a.py", "～.py", "\U0001F600.py", "B.py"]]
    base = merkle.tree_hash(rows)
    for seed in range(20):
        shuffled = rows[:]
        random.Random(seed).shuffle(shuffled)
        assert merkle.tree_hash(shuffled) == base
    ordered = sorted(rows, key=lambda r: r[0].encode("utf-8"))
    assert base == sha(b"".join(lp(p) + lp(z) + lp(h) for p, z, h in ordered))


def test_decision_and_task_hashes_follow_the_spec_fields():
    d = [(2, "src/**", "HIGH", "c2"), (1, "*", "LOW", "c1")]
    assert merkle.decision_hash(d) == sha(b"".join(lp(str(i)) + lp(g) + lp(s) + lp(c) for i, g, s, c in sorted(d)))
    t = [("t2", "PENDING", "spec two", "[]"), ("t1", "DONE", "spec one", '["n1"]')]
    want = sha(b"".join(lp(i) + lp(st) + lp(sha(sp.encode())) + lp(n) for i, st, sp, n in sorted(t)))
    assert merkle.task_dag_hash(t) == want


def test_state_root_is_domain_separated():
    a, b, c = sha(b"1"), sha(b"2"), sha(b"3")
    assert merkle.state_root_hash(a, b, c) == sha(b"KRONOS_STATE_V1" + a.encode() + b.encode() + c.encode())
    assert merkle.state_root_hash(a, b, c) != merkle.state_root_hash(b, a, c)


def test_p2_t6_exact_state_cycle_h0_h1_h0():
    g = merkle.CycleGuard(base="H0")
    g, code = g.record("H1", "sigA", "tier1")
    assert code == 0
    g, code = g.record("H0", "sigB", "tier1")      # back to the base snapshot
    assert code == 203


def test_p2_t6_revisiting_an_earlier_candidate_is_a_cycle():
    g = merkle.CycleGuard(base="H0")
    for h, sig in (("H1", "a"), ("H2", "b")):
        g, code = g.record(h, sig, "tier1")
        assert code == 0
    _, code = g.record("H1", "c", "tier1")
    assert code == 203


def test_p2_t6_error_stagnation_needs_same_signature_twice_in_a_row_on_one_tier():
    g = merkle.CycleGuard(base="H0")
    g, c1 = g.record("H1", "sig", "tier1")
    g, c2 = g.record("H2", "sig", "tier1")
    assert (c1, c2) == (0, 203)
    # different tier: the signature resets
    g = merkle.CycleGuard(base="H0")
    g, _ = g.record("H1", "sig", "tier1")
    _, code = g.record("H2", "sig", "tier2")
    assert code == 0
    # same signature but not consecutive
    g = merkle.CycleGuard(base="H0")
    for h, sig in (("H1", "sig"), ("H2", "other")):
        g, _ = g.record(h, sig, "tier1")
    _, code = g.record("H3", "sig", "tier1")
    assert code == 0


def test_guard_is_immutable():
    g = merkle.CycleGuard(base="H0")
    g2, _ = g.record("H1", "s", "tier1")
    assert g.visited == () and g2.visited == ("H1",)
