"""SPEC-02 section 6: canonical prefix ordering. Segment A+B are byte-stable; only segment C changes per call."""
from __future__ import annotations
import hashlib
import random

from kronos import prefix

CONTRACT = "OUTPUT: unified diff only"
DECISIONS = [(2, "src/**", "HIGH", "keep ABI"), (1, "*", "LOW", "no floats")]
ABI = "struct S { int a; };"
SKEL = [("governance/b.py", "n2", "def b(): ..."), ("governance/a.py", "n9", "def a(): ..."),
        ("governance/a.py", "n1", "class A: ...")]


def build(**kw):
    args = dict(contract=CONTRACT, decisions=DECISIONS, abi=ABI, skeleton=SKEL,
                bodies=[("governance/a.py", "n9", "def a():\n    return 1")], spec="fix a", scopes=["governance/a.py"],
                counterexample="expected 1 got 2")
    args.update(kw)
    return prefix.compose(**args)


def test_segment_order_and_skeleton_sort_is_lexicographic_not_by_score():
    p = build()
    a_pos, b_pos, c_pos = p.text.index(CONTRACT), p.text.index("class A"), p.text.index("fix a")
    assert a_pos < b_pos < c_pos
    assert p.segment_b.index("class A") < p.segment_b.index("def a") < p.segment_b.index("def b")   # (path, uid)
    assert p.text == p.segment_a + p.segment_b + p.segment_c


def test_prefix_is_byte_stable_when_only_the_task_changes():
    base = build()
    other = build(bodies=[("governance/b.py", "n2", "def b():\n    return 2")], spec="fix b",
                  scopes=["governance/b.py"], counterexample="different failure")
    assert other.segment_a + other.segment_b == base.segment_a + base.segment_b
    assert other.prefix_hash == base.prefix_hash
    assert other.segment_c != base.segment_c


def test_input_row_order_does_not_change_the_prefix():
    base = build()
    for seed in range(20):
        sk, dec = SKEL[:], DECISIONS[:]
        random.Random(seed).shuffle(sk)
        random.Random(seed).shuffle(dec)
        assert build(skeleton=sk, decisions=dec).prefix_hash == base.prefix_hash


def test_a_change_in_segment_a_or_b_changes_the_hash():
    base = build().prefix_hash
    assert build(contract=CONTRACT + "!").prefix_hash != base
    assert build(abi=None).prefix_hash != base
    assert build(decisions=DECISIONS[:1]).prefix_hash != base
    assert build(skeleton=SKEL[:2]).prefix_hash != base


def test_hash_frames_the_two_segments_so_the_boundary_cannot_move():
    h1 = prefix.prefix_hash("ab", "c")
    h2 = prefix.prefix_hash("a", "bc")
    assert h1 != h2
    assert prefix.prefix_hash("a", "b") == hashlib.sha256(b"1:a1:b").hexdigest()


def test_segment_c_bodies_are_sorted_by_path_then_uid_whatever_the_input_order():
    bodies = [("governance/b.py", "n2", "B2"), ("governance/a.py", "n9", "A9"), ("governance/a.py", "n1", "A1")]
    want = build(bodies=bodies).segment_c
    assert want.index("A1") < want.index("A9") < want.index("B2")
    for seed in range(10):
        shuffled = bodies[:]
        random.Random(seed).shuffle(shuffled)
        assert build(bodies=shuffled).segment_c == want
