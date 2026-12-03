"""Token accounting for Plane 5: the SSE side tap, the local estimate, and the budget.

Estimate (decision D8): the UTF-8 byte count of the request body, labelled LOCAL_UPPER_BOUND_EST.
Hypothesis: it is an upper bound because a byte-level BPE token covers at least one byte and the
JSON framing of each message is longer than the few role tokens a provider adds. It is pessimistic
(about 3-4x for English); the RFC's ceil(1.15 * tiktoken) is not used until the real ratio is measured."""
from __future__ import annotations
import json
import math
from dataclasses import dataclass

WINDOW_NS = 300 * 10**9      # default; ProxyConfig.window_seconds overrides it


def estimate_tokens(raw: bytes) -> int:
    return len(raw)


class NonFiniteUsage(ValueError):
    pass


def _num(v):
    if isinstance(v, float) and not math.isfinite(v):
        raise NonFiniteUsage("usage field is NaN or Inf")
    return v if type(v) is int and v >= 0 else None


class SideTap:
    """Collects a copy of the response bytes and extracts provider usage at the end.
    Handles OpenAI chat chunks (usage.prompt_tokens / completion_tokens) and Anthropic
    message_start / message_delta (input_tokens / output_tokens), streamed or not."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.input_tokens: int | None = None
        self.output_tokens: int | None = None
        self.cache_creation = 0     # Anthropic style only: input_tokens excludes these (OpenAI prompt_tokens include them)
        self.cache_read = 0
        self._anthropic = False
        self.error_seen = False     # an {"error": ...} event inside the stream (OmniRoute sends it with HTTP 200)

    def feed(self, chunk: bytes) -> None:
        self._buf += chunk

    def _take(self, obj) -> None:
        if not isinstance(obj, dict):
            return
        if isinstance(obj.get("error"), (dict, str)):
            self.error_seen = True
        u = obj.get("usage")
        if obj.get("type") == "message_start" and isinstance(obj.get("message"), dict):
            u = obj["message"].get("usage")
        if isinstance(u, dict):
            if "input_tokens" in u and "prompt_tokens" not in u:
                self._anthropic = True
                for key, attr in (("cache_creation_input_tokens", "cache_creation"), ("cache_read_input_tokens", "cache_read")):
                    v = _num(u.get(key))
                    if v is not None:
                        setattr(self, attr, v)
            for key, attr in (("prompt_tokens", "input_tokens"), ("input_tokens", "input_tokens"),
                              ("completion_tokens", "output_tokens"), ("output_tokens", "output_tokens")):
                if key in u:
                    v = _num(u[key])
                    if v is not None:
                        setattr(self, attr, v)

    def finish(self) -> None:
        """Parse what was collected. Raises NonFiniteUsage on NaN/Inf (Python's json accepts them)."""
        data = bytes(self._buf)
        payloads = [ln[5:].strip() for ln in data.split(b"\n") if ln.startswith(b"data:")]
        if not payloads:
            payloads = [data]
        for p in payloads:
            if p == b"[DONE]":
                continue
            try:
                obj = json.loads(p)
            except ValueError:
                continue
            self._take(obj)

    def total(self, est_input: int) -> tuple[int, str]:
        """Tokens to charge and their source. Missing usage is never counted as 0: the input falls
        back to the estimate and the output to the response byte count (an over-estimate)."""
        if self.input_tokens is not None and self.output_tokens is not None:
            extra = self.cache_creation + self.cache_read if self._anthropic else 0
            return self.input_tokens + extra + self.output_tokens, "PROVIDER_REPORTED"
        return est_input + len(self._buf), "LOCAL_UPPER_BOUND_EST"


@dataclass
class Budget:
    max_session_tokens: int
    max_tokens_per_5m: int
    session_total: int = 0
    window: list = None     # [(now_ns, tokens)]
    window_ns: int = WINDOW_NS

    def __post_init__(self):
        self.window = [] if self.window is None else self.window

    def window_total(self, now_ns: int) -> int:
        self.window = [(t, n) for t, n in self.window if now_ns - t < self.window_ns]
        return sum(n for _, n in self.window)

    def precheck(self, est: int, now_ns: int) -> str | None:
        """None = allowed. Else the breaker event kind: HARD_BUDGET_CAP (502), VELOCITY_TRIP or
        VELOCITY_WARN (507)."""
        if self.session_total + est > self.max_session_tokens:
            return "HARD_BUDGET_CAP"
        w = self.window_total(now_ns) + est
        if w > 2 * self.max_tokens_per_5m:
            return "VELOCITY_TRIP"
        if w > self.max_tokens_per_5m:
            return "VELOCITY_WARN"
        return None

    def record(self, tokens: int, now_ns: int) -> bool:
        """Charge tokens. True when the session is at or above 80% of its cap (SOFT_BUDGET_WARN)."""
        self.session_total += tokens
        self.window.append((now_ns, tokens))
        return self.session_total * 10 >= self.max_session_tokens * 8
