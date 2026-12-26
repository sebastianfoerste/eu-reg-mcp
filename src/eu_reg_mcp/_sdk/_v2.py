"""The adapter on mcp 2.x (MCPServer)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.server.mcpserver.exceptions import (
    ResourceNotFoundError as ResourceNotFound,
)
from mcp.types import (
    CallToolResult,
    InputRequiredResult,
    TextContent,
    Tool,
    ToolAnnotations,
)

from eu_reg_mcp._sdk._localhost import localhost_only

__all__ = ["ResourceError", "ResourceNotFound", "Server", "error_result", "read_only"]


class Server(MCPServer[Any]):
    """MCPServer with the hooks that `_v1.Server` describes."""

    def __init__(
        self,
        name: str,
        *,
        version: str,
        instructions: str,
        on_tool_error: Callable[[str, BaseException | None], CallToolResult | None],
        compact: Callable[[Any], Any],
    ) -> None:
        super().__init__(name, version=version, instructions=instructions)
        self._on_tool_error = on_tool_error
        self._compact = compact

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Any, Any] | None = None,
    ) -> CallToolResult | InputRequiredResult:
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as exc:
            result = self._on_tool_error(name, exc.__cause__)
            if result is None:
                raise
            return result

    async def list_tools(self) -> list[Tool]:
        return [
            tool.model_copy(
                update={
                    "input_schema": self._compact(tool.input_schema),
                    "output_schema": self._compact(tool.output_schema),
                }
            )
            for tool in await super().list_tools()
        ]

    def serve_http(self, host: str, port: int) -> None:
        self.run(
            "streamable-http",
            host=host,
            port=port,
            transport_security=localhost_only(),
        )


def error_result(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


def read_only(*, open_world: bool) -> ToolAnnotations:
    return ToolAnnotations(
        read_only_hint=True, idempotent_hint=True, open_world_hint=open_world
    )
