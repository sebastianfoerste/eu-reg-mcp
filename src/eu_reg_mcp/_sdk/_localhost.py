"""The Host and Origin headers the HTTP transport accepts, on either SDK major.

The transport has no authentication, so this check is what keeps a web page from
reaching the server through DNS rebinding. It is always passed explicitly: mcp
2.x adds its own localhost allow-list only when the server binds to localhost,
so `--host 0.0.0.0` would otherwise answer any Host header.
"""

from __future__ import annotations

from mcp.server.transport_security import TransportSecuritySettings

NAMES = ("127.0.0.1", "localhost", "[::1]")


def localhost_only() -> TransportSecuritySettings:
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{name}:*" for name in NAMES],
        allowed_origins=[f"http://{name}:*" for name in NAMES],
    )
