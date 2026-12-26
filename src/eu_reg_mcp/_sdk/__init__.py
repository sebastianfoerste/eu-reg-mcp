"""The MCP SDK, behind the few names this server needs.

Only this package imports `mcp`; `server.py` and `errors.py` use the names below
and never check the SDK version. `_v2.py` runs on mcp 2.x, which uv.lock pins and
a fresh install gets; `_v1.py` runs on 1.x. `scripts/test_mcp.sh` tests either.
"""

from __future__ import annotations

from importlib.util import find_spec

from mcp.types import CallToolResult

# None only if this one module is missing: find_spec raises if `mcp` itself is,
# and a 2.x install that lacks a dependency fails in the import below instead of
# falling back to 1.x. mypy reads one branch per run: always_true in
# pyproject.toml, or the option scripts/test_mcp.sh passes.
MCP_V2 = find_spec("mcp.server.mcpserver") is not None

if MCP_V2:
    from eu_reg_mcp._sdk._v2 import (
        ResourceError,
        ResourceNotFound,
        Server,
        error_result,
        read_only,
    )
else:
    from eu_reg_mcp._sdk._v1 import (
        ResourceError,
        ResourceNotFound,
        Server,
        error_result,
        read_only,
    )

__all__ = [
    "MCP_V2",
    "CallToolResult",
    "ResourceError",
    "ResourceNotFound",
    "Server",
    "error_result",
    "read_only",
]
