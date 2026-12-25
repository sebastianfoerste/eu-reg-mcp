"""Which requests the HTTP transport answers, whatever address it binds to.

The requests go to the app that `--transport streamable-http` hands to uvicorn;
nothing listens on a port.
"""

import json

import anyio
import pytest
import uvicorn

from eu_reg_mcp import server

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 0,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
LOCAL = "127.0.0.1:8000"
BINDS = ["127.0.0.1", "localhost", "0.0.0.0", "::", "192.0.2.1"]


async def _status(app, method="POST", **headers):
    headers = {
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
        **{name.replace("_", "-"): value for name, value in headers.items()},
    }
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": "/mcp",
        "raw_path": b"/mcp",
        "root_path": "",
        "query_string": b"",
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    }
    body = json.dumps(INITIALIZE).encode() if method == "POST" else b""
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    done = anyio.Event()
    statuses = []

    async def receive():
        if messages:
            return messages.pop()
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            statuses.append(message["status"])
        elif not message.get("more_body", False):
            done.set()

    with anyio.fail_after(10):
        await app(scope, receive, send)
    (status,) = statuses
    return status


def _serve(monkeypatch, bind, requests):
    """Start the CLI's HTTP server for `bind` and return each request's status."""
    fresh = server.new_server()  # an HTTP app runs once per server on mcp 1.x
    server.add_tools(fresh)
    monkeypatch.setattr(server, "mcp", fresh)
    monkeypatch.delenv(server.TOOLS_ENV, raising=False)
    statuses = []

    async def serve(self, sockets=None):
        assert self.config.host == bind
        app = self.config.app
        async with app.router.lifespan_context(app):
            for request in requests:
                statuses.append(await _status(app, **request))

    monkeypatch.setattr(uvicorn.Server, "serve", serve)
    server.main(["--transport", "streamable-http", "--host", bind])
    return statuses


@pytest.mark.parametrize("bind", BINDS)
def test_local_host_headers_are_answered(monkeypatch, bind):
    hosts = [LOCAL, "localhost:8000", "[::1]:8000"]
    statuses = _serve(monkeypatch, bind, [{"host": host} for host in hosts])
    assert statuses == [200, 200, 200]


@pytest.mark.parametrize("bind", BINDS)
def test_foreign_host_headers_get_421(monkeypatch, bind):
    foreign = ["evil.example", "evil.example:8000", "127.0.0.1.evil.example:8000"]
    requests = [
        *({"host": host} for host in foreign),
        {"host": "localhost"},  # no port
        {"host": "evil.example", "method": "GET"},
        {"host": "evil.example", "method": "DELETE"},
        # mcp 2.x serves this protocol version on a separate code path.
        {"host": "evil.example", "mcp_protocol_version": "2026-07-28"},
    ]
    assert _serve(monkeypatch, bind, requests) == [421] * len(requests)


@pytest.mark.parametrize("bind", BINDS)
def test_foreign_origins_get_403(monkeypatch, bind):
    origins = ["http://evil.example", "https://localhost:8000", "null"]
    requests = [{"host": LOCAL, "origin": origin} for origin in origins]
    assert _serve(monkeypatch, bind, requests) == [403, 403, 403]
    local = {"host": LOCAL, "origin": "http://localhost:8000"}
    assert _serve(monkeypatch, bind, [local]) == [200]


def test_other_content_types_get_400(monkeypatch):
    request = {"host": LOCAL, "content_type": "text/plain"}
    assert _serve(monkeypatch, "127.0.0.1", [request]) == [400]
