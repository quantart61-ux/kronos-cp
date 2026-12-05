"""Loopback forwarder: kronos-proxy upstream -> one provider API. Bytes pass through unchanged; the key comes from
the environment only (never from the repo, never logged). Not part of the proxy: it is the only process that leaves loopback."""
from __future__ import annotations
import asyncio
import os
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "trailer",
        "upgrade", "proxy-authorization", "proxy-connection", "accept-encoding", "authorization", "x-api-key"}


class Forwarder:
    def __init__(self, target: str, key: str, passthrough: bool = False):
        u = urlsplit(target)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            raise ValueError("target must be an http(s) URL without credentials")
        if passthrough == bool(key):    # exactly one: our key, or the client's own auth headers
            raise ValueError("give a key, or passthrough of the client's auth headers, not both and not neither")
        self.target, self._key, self.passthrough = target.rstrip("/"), key, passthrough
        self.session: aiohttp.ClientSession | None = None

    def app(self) -> web.Application:
        @web.middleware
        async def loopback_only(request, handler):
            if request.remote not in LOOPBACK:
                return web.json_response({"error": "loopback only"}, status=403)
            return await handler(request)
        a = web.Application(middlewares=[loopback_only], client_max_size=64 * 1024 * 1024)
        a.on_startup.append(self._start)
        a.on_cleanup.append(self._stop)
        a.router.add_route("*", "/{tail:.*}", self.handle)
        return a

    async def _start(self, app):
        self.session = aiohttp.ClientSession(auto_decompress=True)

    async def _stop(self, app):
        await self.session.close()

    async def handle(self, request: web.Request) -> web.StreamResponse:
        drop = _HOP - {"authorization", "x-api-key"} if self.passthrough else _HOP
        headers = {k: v for k, v in request.headers.items() if k.lower() not in drop}
        if not self.passthrough:
            headers["Authorization"] = f"Bearer {self._key}"
        resp = None
        try:
            async with self.session.request(request.method, self.target + request.path_qs, data=await request.read(),
                                            headers=headers, allow_redirects=False) as up:
                if 300 <= up.status < 400:      # a redirect could carry the key to another host
                    return web.json_response({"error": "upstream redirect refused"}, status=502)
                resp = web.StreamResponse(status=up.status)
                if "content-type" in up.headers:
                    resp.headers["content-type"] = up.headers["content-type"]
                await resp.prepare(request)
                async for chunk in up.content.iter_any():
                    await resp.write(chunk)
                await resp.write_eof()
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as exc:
            if resp is None:
                return web.json_response({"error": f"upstream unavailable: {type(exc).__name__}"}, status=502)
        return resp


def serve(port: int = 18081, passthrough: bool = False) -> None:
    target, key = os.environ.get("KRONOS_FWD_TARGET", ""), "" if passthrough else os.environ.get("KRONOS_FWD_KEY", "")
    web.run_app(Forwarder(target, key, passthrough).app(), host="127.0.0.1", port=port)   # never 0.0.0.0
