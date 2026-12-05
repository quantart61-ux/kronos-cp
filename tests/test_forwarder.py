"""Loopback forwarder (replaces OmniRoute for the Gate 0 measurement): bytes in = bytes out, the key lives only in env."""
from __future__ import annotations
import contextlib
import hashlib

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from conftest import Upstream, run
from kronos.forwarder import Forwarder

KEY = "sk-test-FORWARDER-KEY-0123456789"


@contextlib.asynccontextmanager
async def fwd(up: Upstream, handler=None, target=None):
    seen = {}

    async def h(request):
        seen["auth"] = request.headers.get("Authorization")
        seen["xkey"] = request.headers.get("x-api-key")
        seen["path"] = request.path_qs
        return await (handler or up.handler)(request)
    ua = web.Application()
    ua.router.add_route("*", "/{tail:.*}", h)
    us = TestServer(ua, host="127.0.0.1")
    await us.start_server()
    f = Forwarder(target or f"http://127.0.0.1:{us.port}", KEY)
    fs = TestServer(f.app(), host="127.0.0.1")
    await fs.start_server()
    try:
        async with aiohttp.ClientSession() as s:
            yield s, f"http://127.0.0.1:{fs.port}", seen
    finally:
        await fs.close()
        await us.close()


def test_bytes_and_stream_unchanged_key_replaced():
    up = Upstream()
    body = b'{ "b":1 ,\n "a" : [1,  2] , "stream":true }'
    up.chunks = [f"data: {i}\n\n".encode() for i in range(20)]

    async def go():
        async with fwd(up) as (s, url, seen):
            async with s.post(url + "/v1/chat/completions?x=1", data=body,
                              headers={"Authorization": "Bearer CLIENT", "x-api-key": "CLIENT"}) as r:
                return r.status, await r.read(), seen
    status, got, seen = run(go())
    assert status == 200 and got == b"".join(up.chunks)
    assert hashlib.sha256(up.bodies[0]).digest() == hashlib.sha256(body).digest()
    assert seen["auth"] == f"Bearer {KEY}" and seen["xkey"] is None and seen["path"] == "/v1/chat/completions?x=1"


def test_status_passes_through():
    up = Upstream()
    up.status = 429

    async def go():
        async with fwd(up) as (s, url, _):
            async with s.post(url + "/v1/chat/completions", data=b"{}") as r:
                return r.status
    assert run(go()) == 429


def test_redirect_not_followed_so_key_cannot_leave():
    up, other = Upstream(), Upstream()

    async def redirect(request):
        raise web.HTTPFound(f"http://127.0.0.1:{other_port[0]}/steal")
    other_port = [0]

    async def go():
        oa = web.Application()
        oa.router.add_route("*", "/{t:.*}", other.handler)
        os_ = TestServer(oa, host="127.0.0.1")
        await os_.start_server()
        other_port[0] = os_.port
        try:
            async with fwd(up, handler=redirect) as (s, url, _):
                async with s.post(url + "/v1/chat/completions", data=b"{}", allow_redirects=False) as r:
                    return r.status
        finally:
            await os_.close()
    assert run(go()) == 502
    assert other.bodies == []


def _closed_port() -> int:
    import socket
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]          # nothing listens here any more


def test_upstream_down_gives_502_without_key():
    async def go():
        async with fwd(Upstream(), target=f"http://127.0.0.1:{_closed_port()}") as (s, url, _):
            async with s.post(url + "/v1/chat/completions", data=b"{}") as r:
                return r.status, await r.text()
    status, text = run(go())
    assert status == 502 and KEY not in text
    import re
    assert re.fullmatch(r'\{"error": "upstream unavailable: \w+"\}', text)      # class name only, no host or message


def test_refuses_bad_setup():
    with pytest.raises(ValueError):
        Forwarder("https://api.example.com", "")
    with pytest.raises(ValueError):
        Forwarder("https://user:pw@api.example.com", KEY)
    with pytest.raises(ValueError):
        Forwarder("ftp://api.example.com", KEY)


def test_cli_forward_refuses_without_key(monkeypatch):
    from kronos import forwarder as fw
    from kronos.__main__ import main
    monkeypatch.delenv("KRONOS_FWD_KEY", raising=False)
    monkeypatch.setenv("KRONOS_FWD_TARGET", "https://api.example.com")
    monkeypatch.setattr(fw.web, "run_app", lambda *a, **k: None)     # a mutant that skips the check must fail, not serve forever
    with pytest.raises(ValueError):
        main(["forward"])


def test_passthrough_keeps_client_auth_headers():
    up = Upstream()
    seen = {}

    async def h(request):
        seen["auth"] = request.headers.get("Authorization")
        seen["xkey"] = request.headers.get("x-api-key")
        return await up.handler(request)

    async def go():
        ua = web.Application()
        ua.router.add_route("*", "/{tail:.*}", h)
        us = TestServer(ua, host="127.0.0.1")
        await us.start_server()
        f = Forwarder(f"http://127.0.0.1:{us.port}", "", passthrough=True)
        fs = TestServer(f.app(), host="127.0.0.1")
        await fs.start_server()
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(f"http://127.0.0.1:{fs.port}/v1/messages", data=b"{}",
                                  headers={"Authorization": "Bearer CLIENT-OAUTH", "x-api-key": "CLIENT-KEY"}) as r:
                    return r.status
        finally:
            await fs.close()
            await us.close()
    assert run(go()) == 200
    assert seen == {"auth": "Bearer CLIENT-OAUTH", "xkey": "CLIENT-KEY"}


def test_passthrough_and_key_are_exclusive():
    with pytest.raises(ValueError):
        Forwarder("https://api.example.com", KEY, passthrough=True)
    with pytest.raises(ValueError):
        Forwarder("https://api.example.com", "", passthrough=False)


def test_cli_passthrough_needs_no_key(monkeypatch):
    from kronos import forwarder as fw
    from kronos.__main__ import main
    got = {}
    monkeypatch.delenv("KRONOS_FWD_KEY", raising=False)
    monkeypatch.setenv("KRONOS_FWD_TARGET", "https://api.example.com")
    monkeypatch.setattr(fw.web, "run_app", lambda app, host, port: got.update(host=host, port=port))
    assert main(["forward", "--passthrough-auth", "--port", "18082"]) == 0
    assert got == {"host": "127.0.0.1", "port": 18082}
