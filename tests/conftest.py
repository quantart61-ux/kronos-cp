from __future__ import annotations
import asyncio
import contextlib
import json

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from kronos.proxy import Kronos, ProxyConfig


class Upstream:
    """Mock OmniRoute: records every body it receives; answers with SSE chunks or JSON."""

    def __init__(self):
        self.bodies: list[bytes] = []
        self.chunks: list[bytes] = [b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n', b"data: [DONE]\n\n"]
        self.status = 200
        self.redirect = False

    def sse_with_usage(self, prompt: int, completion: int, n: int = 3):
        self.chunks = [f'data: {{"choices":[{{"delta":{{"content":"t{i}"}}}}]}}\n\n'.encode() for i in range(n)]
        self.chunks.append(("data: " + json.dumps({"choices": [], "usage": {
            "prompt_tokens": prompt, "completion_tokens": completion}}) + "\n\n").encode())
        self.chunks.append(b"data: [DONE]\n\n")

    async def handler(self, request):
        self.bodies.append(await request.read())
        if self.redirect:
            raise web.HTTPFound("http://example.com/")
        resp = web.StreamResponse(status=self.status, headers={"content-type": "text/event-stream"})
        await resp.prepare(request)
        for c in self.chunks:
            await resp.write(c)
        await resp.write_eof()
        return resp


@contextlib.asynccontextmanager
async def running(tmp_path, upstream: Upstream | None = None, **cfg_kw):
    """Start the mock upstream and kronos-proxy on loopback; yield (kronos, client session, base url)."""
    up = upstream or Upstream()
    ua = web.Application()
    ua.router.add_post("/v1/chat/completions", up.handler)
    ua.router.add_post("/v1/messages", up.handler)
    us = TestServer(ua, host="127.0.0.1")
    await us.start_server()
    cfg = ProxyConfig(upstream=f"http://127.0.0.1:{us.port}",
                      audit_path=cfg_kw.pop("audit_path", str(tmp_path / "audit_zone_b.jsonl")), **cfg_kw)
    k = Kronos(cfg)
    ps = TestServer(k.app(), host="127.0.0.1")
    await ps.start_server()
    try:
        async with aiohttp.ClientSession() as s:
            yield k, s, f"http://127.0.0.1:{ps.port}"
    finally:
        await ps.close()
        await us.close()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def upstream():
    return Upstream()
