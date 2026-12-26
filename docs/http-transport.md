# HTTP transport

The server speaks MCP over stdio by default. `--transport streamable-http` serves the Streamable HTTP transport instead, on one endpoint, `/mcp`; the older SSE transport is not offered. How to start it is in [tools.md](tools.md#command-line-and-http).

**It has no authentication and no TLS.** Keep it on localhost, or put it behind a proxy or gateway that authenticates callers. Authenticated remote HTTP is an open owner decision ([ADR 0007](adr/0007-docker-and-authenticated-http.md)).

## Checks on every request

They are the same for every `--host` value, `0.0.0.0` included:

| Request | Answer |
| --- | --- |
| `Host` is not `127.0.0.1`, `localhost` or `[::1]` with a port, such as `localhost:8000` | 421 |
| `Origin` is present and is not `http://` followed by one of those three names and a port | 403 |
| `POST` whose `Content-Type` is not `application/json` | 400 |
| Body larger than 4 MiB (the default of mcp 1.30.0 and 2.4.1) | 413 |

A request without an `Origin` header passes the second check.

The Host and Origin lists are in `src/eu_reg_mcp/_sdk/_localhost.py`, and the server passes them to the MCP SDK itself. The SDK's own default would not be enough on mcp 2.x, which checks these headers only when the server binds to localhost (see the [migration plan](mcp-2x-migration-plan.md#3-host-header-check-security)). `tests/test_http_transport.py` checks the 421, 403 and 400 answers, the first two for five `--host` values.

## What the checks do not do

They stop a web page from reaching the server through a visitor's browser (DNS rebinding). They are not access control: a program chooses its own `Host` header, so with `--host 0.0.0.0` anyone who can reach the port can use the server by sending `Host: localhost:8000`.

## Behind a reverse proxy

The proxy must authenticate callers, send an accepted `Host` header such as `localhost:8000`, and, for browser clients, check the `Origin` header itself and then remove it. Bind the server to `127.0.0.1` so that nothing can go around the proxy.
