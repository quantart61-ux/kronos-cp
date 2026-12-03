"""Tier 1 (paranoid-audit-infra) is used as is (decision D1): its audit_v2 writer and verifier.
Location: $KRONOS_TIER1, else a sibling checkout ../paranoid-audit-infra. Pinned commit: TIER1_COMMIT."""
from __future__ import annotations
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("KRONOS_TIER1", os.path.join(_HERE, "..", "..", "paranoid-audit-infra")))
if not os.path.isfile(os.path.join(ROOT, "governance", "audit.py")):
    raise ImportError(f"Tier 1 not found at {ROOT}; set KRONOS_TIER1 to a paranoid-audit-infra checkout")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from governance import audit  # noqa: E402

__all__ = ["audit", "ROOT"]
