"""Plane 1 AI-DLP, rule 101 (RFC SPEC-05 section 2.3). HEURISTIC, scanned on the raw request bytes.
Measured limits (KRONOS_TEST_RESULTS.md section E): entropy > 4.5 never fires on a hex secret
(hex entropy <= 4.0) and rarely on tokens shorter than 32 chars; the prefix regexes do most of the
work. A secret written with JSON \\u escapes is not seen. The OS sandbox, not this scan, is INV-01."""
from __future__ import annotations
import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass

PATTERNS = {
    "DLP_AWS_ACCESS_KEY": re.compile(rb"AKIA[0-9A-Z]{16}"),
    "DLP_PEM_PRIVATE_KEY": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "DLP_LLM_API_KEY": re.compile(rb"sk-(?:ant-|or-v1-|proj-)[A-Za-z0-9_\-]{16,}"),
    "DLP_GITHUB_TOKEN": re.compile(rb"ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,}"),
    "DLP_DB_URL_PASSWORD": re.compile(rb"postgres(?:ql)?://[^:/\s@\"]+:[^@\s\"]+@"),
}
_KEYWORD = re.compile(
    rb"(?i:API_KEY|SECRET|TOKEN|PASSWORD)\s*[=:]\s*[\"']?|Authorization:\s*Bearer\s+")
_TOKEN = re.compile(rb"[A-Za-z0-9+/=_\-.]{24,128}")
_EXCLUDE = re.compile(rb"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}|"
                      rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
ENTROPY_THRESHOLD = 4.5     # UNMEASURED_TARGET in the RFC; see the measured limits above


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    offset_byte: int
    secret_sha256_prefix: str   # 12 hex chars; the secret itself is never stored


def shannon(b: bytes) -> float:
    n = len(b)
    return -sum(c / n * math.log2(c / n) for c in Counter(b).values()) if n else 0.0


def _finding(rule: str, off: int, secret: bytes) -> Finding:
    return Finding(rule, off, hashlib.sha256(secret).hexdigest()[:12])


def scan(raw: bytes, custom_terms: tuple[bytes, ...] = ()) -> tuple[Finding, ...]:
    out = []
    for rule, rx in PATTERNS.items():
        out += [_finding(rule, m.start(), m.group(0)) for m in rx.finditer(raw)]
    for kw in _KEYWORD.finditer(raw):
        m = _TOKEN.match(raw, kw.end())
        if not m:
            continue
        tok = m.group(0)
        if (_EXCLUDE.fullmatch(tok) or tok.startswith(b"DUMMY_TEST_KEY_")
                or shannon(tok) <= ENTROPY_THRESHOLD):
            continue
        out.append(_finding("DLP_HIGH_ENTROPY_SECRET", m.start(), tok))
    for term in custom_terms:
        i = raw.find(term)
        if term and i >= 0:
            out.append(_finding("DLP_CUSTOM_TERM", i, term))
    return tuple(sorted(out, key=lambda f: f.offset_byte))
