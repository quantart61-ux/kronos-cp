"""Plane 1 kronos-proxy (RFC SPEC-05 section 2.2): breaker -> zone -> DLP -> budget -> audit -> forward.
Fail-closed: no audit record, no egress. The request body is forwarded byte for byte (T4)."""
from __future__ import annotations
import asyncio
import hashlib
import time
import tomllib
import uuid
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from . import dlp, hidden, ledger
from .breaker import (ACK, CLEAN, DEGRADED, DLP_BLOCK, RECOVERY_PENDING, TRIPPED, UPSTREAM_ERROR,
                      Config, Event, Snapshot, bind_trip_hash, step)
from .usage import Budget, NonFiniteUsage, SideTap, estimate_tokens

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
NAMES = {101: "ERR_DLP_SECRET_DETECTED", 102: "ERR_ZONE_BOUNDARY_VIOLATION", 103: "ERR_PROMPT_INJECTION_BLOCKED", 104: "ERR_POLICY_DENIED",
         105: "ERR_PROXY_UPSTREAM_UNAVAILABLE", 106: "ERR_EGRESS_HOST_FORBIDDEN",
         501: "ERR_CIRCUIT_TRIPPED", 502: "ERR_BUDGET_CAP_EXCEEDED", 503: "ERR_AUDIT_WRITE_FAILED",
         505: "ERR_AUDIT_CHAIN_CORRUPTED", 506: "ERR_RECOVERY_ACK_INVALID", 507: "ERR_TOKEN_VELOCITY_SPIKE"}
_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "trailer",
        "upgrade", "proxy-authorization", "proxy-connection", "accept-encoding"}
_KEEP_RESP = ("content-type", "cache-control")


@dataclass(frozen=True)
class ProxyConfig:
    upstream: str = "http://127.0.0.1:20128"
    zone_id: str = "ZONE_B"
    audit_path: str = ".kronos/audit_zone_b.jsonl"
    max_session_tokens: int = 2_000_000     # UNMEASURED_TARGET
    max_tokens_per_5m: int = 120_000        # UNMEASURED_TARGET (RFC example)
    window_seconds: float = 300             # the "5m" window; tests shorten it
    k_clean: int = 3
    upstream_api_key: str | None = None
    custom_terms: tuple = ()
    db_allow_hosts: tuple = dlp.DB_ALLOW_HOSTS


def load_config(path: str) -> ProxyConfig:
    with open(path, "rb") as f:
        d = tomllib.load(f)
    d["custom_terms"] = tuple(t.encode() for t in d.get("custom_terms", ()))
    if "db_allow_hosts" in d:
        d["db_allow_hosts"] = tuple(d["db_allow_hosts"])
    return ProxyConfig(**d)


def check_upstream(url: str) -> None:
    """Egress allowlist: the upstream must be loopback (106 otherwise, refused at start)."""
    u = urlsplit(url)
    if u.scheme != "http" or u.hostname not in LOOPBACK:
        raise ValueError(f"106 {NAMES[106]}: upstream {url!r} is not a loopback http URL")


def _err(status: int, code: int, state: str) -> web.Response:
    return web.json_response({"error": {"kronos_code": code, "type": NAMES[code]}}, status=status,
                             headers={"X-Kronos-Code": str(code), "X-Kronos-State": state})


class Kronos:
    def __init__(self, cfg: ProxyConfig, clock=time.monotonic_ns):
        check_upstream(cfg.upstream)
        self.cfg, self.clock = cfg, clock
        self.bcfg = Config(k_clean=cfg.k_clean)
        self.boot = uuid.uuid4().hex
        self.budget = Budget(cfg.max_session_tokens, cfg.max_tokens_per_5m, window_ns=int(cfg.window_seconds * 10**9))
        self.started = clock()
        self.snap = Snapshot(last_transition_ns=self.started)
        self.ledger_locked = False      # True when the log on disk is corrupt: never append to it
        self.recovery_busy = False
        self.lock = asyncio.Lock()
        self.session: aiohttp.ClientSession | None = None
        self.counts = {"requests": 0, "dlp_blocks": 0, "forwarded": 0}
        self._startup()

    # --- state ---------------------------------------------------------------------------
    def _startup(self) -> None:
        ok, msg, _ = ledger.verify(self.cfg.audit_path)
        if not ok:      # P5-T8: refuse NORMAL on a broken history
            self.ledger_locked = True
            self.snap = Snapshot(state=TRIPPED, trip_reason="CHAIN_CORRUPTED", last_transition_ns=self.started)
            self.startup_error = f"505 {NAMES[505]}: {msg}"
            return
        self.startup_error = ""
        self.budget.session_total = ledger.session_tokens(self.cfg.audit_path)
        last = ledger.last_breaker_transition(self.cfg.audit_path)
        if last:        # a restart never clears a trip
            to, h = last
            if to == TRIPPED:
                self.snap = Snapshot(state=TRIPPED, trip_reason="RESTORED", trip_event_hash=h,
                                     last_transition_ns=self.started)
            elif to in (DEGRADED, RECOVERY_PENDING):
                self.snap = Snapshot(state=to, last_transition_ns=self.started)

    def _audit(self, event_type: str, code: int = 0, layer0: int | None = None, metrics=None):
        """Write one record; on failure trip the breaker and return None."""
        if self.ledger_locked:
            return None
        try:
            return ledger.write(self.cfg.audit_path, event_type=event_type, error_code=code,
                                layer0_code=layer0, zone_id=self.cfg.zone_id,
                                boot_session_id=self.boot, metrics=metrics)
        except ledger.AuditWriteError:
            self._apply(Event("AUDIT_IO_ERROR"))
            return None

    def _apply(self, e: Event) -> int:
        old = self.snap.state
        self.snap, code = step(self.snap, e, self.clock(), self.bcfg)
        if self.snap.state != old:
            rec = self._audit("BREAKER_TRANSITION", 0, None,
                              {"from": old, "to": self.snap.state, "reason": e.kind})
            if rec is not None:
                self.snap = bind_trip_hash(self.snap, rec["entry_hash"])
        return code

    # --- HTTP ----------------------------------------------------------------------------
    async def _on_startup(self, app) -> None:
        self.session = aiohttp.ClientSession(auto_decompress=True)

    async def _on_cleanup(self, app) -> None:
        if self.session:
            await self.session.close()

    def app(self) -> web.Application:
        a = web.Application(middlewares=[_loopback_only])
        a.on_startup.append(self._on_startup)
        a.on_cleanup.append(self._on_cleanup)
        a.router.add_post("/v1/messages", self.handle)
        a.router.add_post("/v1/chat/completions", self.handle)
        a.router.add_get("/kronos/health", self.health)
        a.router.add_post("/kronos/ack", self.ack)
        return a

    async def health(self, request) -> web.Response:
        seq, h = -1, ""
        try:
            seq, h = ledger.audit.head(self.cfg.audit_path)
        except (OSError, ledger.AuditWriteError):
            pass
        return web.json_response({
            "breaker_state": self.snap.state, "trip_reason": self.snap.trip_reason,
            "trip_event_hash": self.snap.trip_event_hash, "zone_id": self.cfg.zone_id,
            "audit_head_seq": seq, "audit_head_hash_prefix": h[:12], "startup_error": self.startup_error,
            "uptime_s": (self.clock() - self.started) // 10**9,
            "session_tokens": self.budget.session_total,
            "budget_utilization_pct": 100 * self.budget.session_total // max(self.cfg.max_session_tokens, 1),
            **self.counts})

    async def ack(self, request) -> web.Response:
        try:
            body = await request.json()
            e = Event(ACK, trip_event_hash=str(body["trip_event_hash"]), reason=str(body["reason"]))
        except (ValueError, KeyError, TypeError):
            e = Event(ACK, trip_event_hash=None, reason="")
        async with self.lock:
            code = self._apply(e)
            if code:
                self._audit("ACK_REJECTED", 506, 5, {})
                return _err(400, 506, self.snap.state)
            self._audit("HUMAN_ACK", 0, 0, {"reason": e.reason, "trip_event_hash": e.trip_event_hash})
            return web.json_response({"breaker_state": self.snap.state})

    async def handle(self, request: web.Request) -> web.StreamResponse:
        self.counts["requests"] += 1
        raw = await request.read()
        m = {"req_body_sha256": hashlib.sha256(raw).hexdigest(), "path": request.path, "bytes": len(raw)}
        async with self.lock:
            state = self.snap.state
            if state == TRIPPED or (state == RECOVERY_PENDING and self.recovery_busy):
                self._audit("REQUEST_REJECTED", 501, 3, m)
                return _err(503, 501, self.snap.state)
            if request.headers.get("Content-Encoding"):    # a compressed body cannot be scanned
                self._audit("POLICY_DENIED", 104, 2, {**m, "why": "content-encoding"})
                return _err(403, 104, self.snap.state)
            zone = request.headers.get("X-Kronos-Zone")
            if zone is not None and zone != self.cfg.zone_id:
                self._audit("ZONE_VIOLATION", 102, 2, {**m, "zone_header": zone})
                self._apply(Event("ZONE_VIOLATION"))
                return _err(403, 102, self.snap.state)
            findings = dlp.scan(raw, self.cfg.custom_terms, self.cfg.db_allow_hosts)
            if findings:
                self.counts["dlp_blocks"] += 1
                rec = self._audit("DLP_BLOCK", 101, None, {**m, "findings": [asdict(f) for f in findings]})
                self._apply(Event(DLP_BLOCK))
                return _err(403, 101, self.snap.state) if rec else _err(503, 503, self.snap.state)
            block, soft = hidden.check(raw)
            if block and request.headers.get("X-Kronos-Override-Hash") == m["req_body_sha256"]:
                self._audit("HIDDEN_CHAR_OVERRIDE", 0, None, {**m, "rule_id": block})
                block = None    # the person confirmed exactly this body (anyone can compute it: not auth)
            if block:
                rec = self._audit("HIDDEN_CHAR_BLOCK", 103, None, {**m, "rule_id": block})
                return _err(403, 103, self.snap.state) if rec else _err(503, 503, self.snap.state)
            est = estimate_tokens(raw)
            kind = self.budget.precheck(est, self.clock())
            if kind:
                code = 502 if kind == "HARD_BUDGET_CAP" else 507
                self._audit("BUDGET_BLOCK", code, None, {**m, "input_tokens_est": est, "kind": kind})
                self._apply(Event(kind))
                return _err(403, code, self.snap.state)
            if self._audit("PROXY_REQUEST_ACCEPTED", 0, 0, {**m, "input_tokens_est": est,
                                                         "hidden_chars_logged": soft}) is None:
                return _err(503, 503, self.snap.state)      # P5-T3: no record, no egress
            if state == RECOVERY_PENDING:
                self.recovery_busy = True
        try:
            return await self._forward(request, raw, m, est)
        finally:
            self.recovery_busy = False

    async def _forward(self, request, raw: bytes, m: dict, est: int) -> web.StreamResponse:
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
        if self.cfg.upstream_api_key:
            headers = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "x-api-key")}
            headers["Authorization"] = f"Bearer {self.cfg.upstream_api_key}"
        tap, resp, status = SideTap(), None, 0
        try:
            async with self.session.post(self.cfg.upstream + request.path_qs, data=raw, headers=headers,
                                         allow_redirects=False) as up:
                status = up.status
                if 300 <= up.status < 400:      # a redirect could lead outside the allowlist
                    async with self.lock:
                        self._audit("EGRESS_REDIRECT_BLOCKED", 106, 2, {**m, "status": up.status})
                        self._apply(Event("ZONE_VIOLATION"))
                    return _err(403, 106, self.snap.state)
                resp = web.StreamResponse(status=up.status)
                for k in _KEEP_RESP:
                    if k in up.headers:
                        resp.headers[k] = up.headers[k]
                resp.headers["X-Kronos-State"] = self.snap.state
                await resp.prepare(request)
                async for chunk in up.content.iter_any():
                    await resp.write(chunk)     # pass on first, account after (side tap)
                    tap.feed(chunk)
                await resp.write_eof()
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as exc:
            async with self.lock:
                self._audit("UPSTREAM_UNAVAILABLE", 105, None, {**m, "error": type(exc).__name__})
                self._apply(Event(UPSTREAM_ERROR))
            if resp is None:
                return _err(502, 105, self.snap.state)
            return resp
        async with self.lock:
            self.counts["forwarded"] += 1
            ev = CLEAN
            try:
                tap.finish()
                tokens, source = tap.total(est)
                if tap.error_seen:      # the provider never ran the request: keepalive bytes are not usage
                    tokens, source, ev = est, "LOCAL_UPPER_BOUND_EST", UPSTREAM_ERROR
            except NonFiniteUsage:
                tokens, source, ev = est + len(tap._buf), "LOCAL_UPPER_BOUND_EST", "NON_FINITE_TELEMETRY"
            warn = self.budget.record(tokens, self.clock())
            self._audit("PROXY_REQUEST_DONE", 0, 0, {**m, "status": status, "tokens": tokens,
                                                    "usage_source": source,
                                                    "upstream_error": tap.error_seen})
            if ev == CLEAN:
                ev = UPSTREAM_ERROR if status >= 500 else ("SOFT_BUDGET_WARN" if warn else CLEAN)
            self._apply(Event(ev))
        return resp


@web.middleware
async def _loopback_only(request, handler):
    if request.remote not in LOOPBACK:
        return web.json_response({"error": "loopback only"}, status=403)
    return await handler(request)


def serve(cfg: ProxyConfig, port: int = 18080) -> None:
    web.run_app(Kronos(cfg).app(), host="127.0.0.1", port=port)   # never 0.0.0.0
