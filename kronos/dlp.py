"""Plane 1 AI-DLP, rule 101 (RFC SPEC-05 section 2.3). HEURISTIC, scanned on the raw request bytes.
Tier 2 thresholds come from a measured trial (KRONOS_TEST_RESULTS.md section H), not the RFC's 4.5,
which never fired on hex (hex entropy <= 4.0). Scanned on the raw bytes AND on the decoded JSON strings,
so \\u escapes are seen. The OS sandbox, not this scan, is INV-01."""
from __future__ import annotations
import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass

PATTERNS = {
    "DLP_AWS_ACCESS_KEY": re.compile(rb"AKIA[0-9A-Z]{16}"),
    "DLP_PEM_PRIVATE_KEY": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "DLP_LLM_API_KEY": re.compile(rb"sk-(?:ant-|or-v1-|proj-)[A-Za-z0-9_\-]{16,}"),
    "DLP_GITHUB_TOKEN": re.compile(rb"ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,}"),
}
_DB_URL = re.compile(rb"postgres(?:ql)?://([^:/\s@\"]+):([^@\s\"]+)@(\[[^\]]*\]|[^/:\s\"?]+)")
DB_ALLOW_HOSTS = ("localhost", "127.0.0.1", "::1")      # dev databases on loopback only
# A DB URL is exempt only if the host is allowed AND every token of the password (split on - _ .) is a
# dev word or the user name: acp-local-only, acp-ci-only, changeme pass; Hunter2! or Xk9-local-Qz7mPw do not.
DEV_WORDS = frozenset({"local", "ci", "only", "test", "dev", "dummy", "example", "changeme", "password",
                       "postgres", "secret", "docker", "compose"})
_KEYWORD = re.compile(
    rb"(?i:API_KEY|SECRET|TOKEN|PASSWORD)\s*[=:]\s*[\"']?|Authorization:\s*Bearer\s+")
_TOKEN = re.compile(rb"[A-Za-z0-9+/=_\-.]{24,128}")
_HEX = re.compile(rb"[0-9a-fA-F]+")
_UUID = re.compile(rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
HEX_MIN_LEN, HEX_THRESHOLD = 32, 3.3    # measured: 98% of random 32-hex, 0 false positives
TOKEN_THRESHOLD = 3.8                   # with a digit required: 98% of random 24-char alnum


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    offset_byte: int            # -1: seen only in the decoded JSON strings (escaped in the raw bytes)
    secret_sha256_prefix: str   # 12 hex chars; the secret itself is never stored


def shannon(b: bytes) -> float:
    n = len(b)
    return -sum(c / n * math.log2(c / n) for c in Counter(b).values()) if n else 0.0


def _finding(rule: str, off: int, secret: bytes) -> Finding:
    return Finding(rule, off, hashlib.sha256(secret).hexdigest()[:12])


def secret_like(tok: bytes) -> bool:
    """Tier 2 test for a token that follows a keyword. A 40/64-hex value here is treated as a secret:
    after API_KEY= / SECRET= it is far more likely a key than a git hash."""
    if tok.startswith(b"DUMMY_TEST_KEY_") or _UUID.fullmatch(tok):
        return False
    if _HEX.fullmatch(tok):
        return len(tok) >= HEX_MIN_LEN and shannon(tok) > HEX_THRESHOLD
    has_digit = any(48 <= c <= 57 for c in tok)
    has_alpha = any(65 <= c <= 90 or 97 <= c <= 122 for c in tok)
    return has_digit and has_alpha and shannon(tok) > TOKEN_THRESHOLD    # identifiers have no digit


def _scan(buf: bytes, terms, allow_hosts) -> list:
    out = []
    for rule, rx in PATTERNS.items():
        out += [_finding(rule, m.start(), m.group(0)) for m in rx.finditer(buf)]
    for m in _DB_URL.finditer(buf):
        user, pw = m.group(1).lower(), m.group(2).lower()
        host_ok = m.group(3).strip(b"[]").decode("ascii", "replace").lower() in allow_hosts
        dev_pw = all(t == user or t.decode("ascii", "replace") in DEV_WORDS for t in re.split(rb"[-_.]", pw))
        if not (host_ok and dev_pw):
            out.append(_finding("DLP_DB_URL_PASSWORD", m.start(), m.group(0)))
    for kw in _KEYWORD.finditer(buf):
        m = _TOKEN.match(buf, kw.end())
        if m and secret_like(m.group(0)):
            out.append(_finding("DLP_HIGH_ENTROPY_SECRET", m.start(), m.group(0)))
    for term in terms:
        i = buf.find(term)
        if term and i >= 0:
            out.append(_finding("DLP_CUSTOM_TERM", i, term))
    return out


def _decoded(raw: bytes) -> bytes | None:
    """All JSON string keys and values, one per line; None if the body is not JSON."""
    try:
        stack, parts = [json.loads(raw)], []
    except (ValueError, RecursionError):
        return None
    while stack:
        o = stack.pop()
        if isinstance(o, str):
            parts.append(o)
        elif isinstance(o, dict):
            stack.extend(o.keys())
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)
    return "\n".join(parts).encode("utf-8", "replace")


def scan(raw: bytes, custom_terms: tuple[bytes, ...] = (),
         db_allow_hosts: tuple[str, ...] = DB_ALLOW_HOSTS) -> tuple[Finding, ...]:
    out = _scan(raw, custom_terms, db_allow_hosts)
    dec = _decoded(raw)
    if dec is not None:
        seen = {(f.rule_id, f.secret_sha256_prefix) for f in out}
        out += [Finding(f.rule_id, -1, f.secret_sha256_prefix) for f in _scan(dec, custom_terms, db_allow_hosts)
                if (f.rule_id, f.secret_sha256_prefix) not in seen]
    return tuple(sorted(out, key=lambda f: f.offset_byte))
