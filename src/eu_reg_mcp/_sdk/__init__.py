"""The MCP SDK, behind the few names this server needs.

Only this package imports `mcp`; `server.py` and `errors.py` use the names below
and never check the SDK version. `_v1.py` runs on mcp 1.x, which pyproject.toml
requires; `_v2.py` runs on 2.x and is tested with `scripts/test_mcp2x.sh` (see
docs/mcp-2x-migration-plan.md).
"""

from __future__ import annotations

from importlib.util import find_spec

from mcp.types import CallToolResult

# None only if this one module is missing: find_spec raises if `mcp` itself is,
# and a 2.x install that lacks a dependency fails in the import below instead of
# falling back to 1.x. mypy reads one branch per run (always_false in
# pyproject.toml, --always-true in scripts/test_mcp2x.sh).
MCP_V2 = find_spec("mcp.server.mcpserver") is not None

if MCP_V2:
    from eu_reg_mcp._sdk._v2 import ResourceError, Server, error_result, read_only
else:
    from eu_reg_mcp._sdk._v1 import ResourceError, Server, error_result, read_only

__all__ = [
    "MCP_V2",
    "CallToolResult",
    "ResourceError",
    "Server",
    "error_result",
    "read_only",
]
