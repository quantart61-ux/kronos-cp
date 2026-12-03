"""Rule 103, hidden-character part only (decision D6, measured in KRONOS_TEST_RESULTS.md section F).
BLOCK: bidi controls (Trojan Source), and any Unicode Tag outside a valid emoji tag sequence
       (U+1F3F4, 2..6 tag letters a-z / digits, U+E007F: the subdivision flags).
LOG:   zero-width characters, BOM, ZWJ/ZWNJ (emoji, Persian): counted, never blocked.
Scanned on the decoded JSON strings, so \\u escapes are seen; the bytes forwarded are still the raw body.
Not implemented: the injection signatures of SPEC-05 section 2.4 and X-Kronos-Override-Hash."""
from __future__ import annotations
import json
import re

_BIDI = re.compile("[‪-‮⁦-⁩]")
_EMOJI_TAG = re.compile("\U0001F3F4[\U000E0030-\U000E0039\U000E0061-\U000E007A]{2,6}\U000E007F")
_TAG = re.compile("[\U000E0000-\U000E007F]")
_SOFT = re.compile("[​‌‍⁠﻿]")


def _strings(obj):
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, str):
            yield o
        elif isinstance(o, dict):
            stack.extend(o.keys())
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)


def check(raw: bytes) -> tuple[str | None, int]:
    """(block rule id or None, number of soft hidden characters to log)."""
    try:
        texts = list(_strings(json.loads(raw)))
    except (ValueError, RecursionError):
        texts = [raw.decode("utf-8", "replace")]
    soft = 0
    for t in texts:
        if _BIDI.search(t):
            return "HIDDEN_BIDI_CONTROL", soft
        rest = _EMOJI_TAG.sub("", t)
        if _TAG.search(rest):
            return "HIDDEN_UNICODE_TAG", soft
        soft += len(_SOFT.findall(rest))
    return None, soft
