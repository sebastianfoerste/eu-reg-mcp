"""The adapter on mcp 1.x (FastMCP)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ResourceError, ToolError
from mcp.types import CallToolResult, ContentBlock, TextContent, Tool, ToolAnnotations

from eu_reg_mcp._sdk._localhost import localhost_only

__all__ = ["ResourceError", "ResourceNotFound", "Server", "error_result", "read_only"]

# 1.x has no error of its own for this; every resource error has JSON-RPC code 0.
ResourceNotFound = ResourceError


class Server(FastMCP):
    """FastMCP with one hook for tool errors and one for listed schemas.

    on_tool_error gets the tool name and the exception behind the failure, and
    returns the result to send, or None to leave the answer to the SDK.
    """

    def __init__(
        self,
        name: str,
        *,
        version: str,
        instructions: str,
        on_tool_error: Callable[[str, BaseException | None], CallToolResult | None],
        compact: Callable[[Any], Any],
    ) -> None:
        super().__init__(
            name, instructions=instructions, transport_security=localhost_only()
        )
        self._on_tool_error = on_tool_error
        self._compact = compact
        # FastMCP takes no version; serverInfo would report the SDK's instead.
        self._mcp_server.version = version
        self._survive_cancelled_answers()

    def _survive_cancelled_answers(self) -> None:  # pragma: no cover (1.x only)
        """Keep the server running if a cancel arrives while an answer is sent.

        mcp 1.30.0, the newest 1.x, catches the cancellation only while the
        request is handled. While the answer waits to be written, it leaves the
        request and stops the whole server. 2.x does not do this.
        """
        handle_request = self._mcp_server._handle_request

        async def handle(message: Any, *args: Any) -> None:
            try:
                await handle_request(message, *args)
            except anyio.get_cancelled_exc_class():
                if not message.cancelled:
                    raise  # the transport closed: the SDK ends its own tasks

        self._mcp_server._handle_request = handle  # type: ignore[assignment]

    async def call_tool(  # type: ignore[override]
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any] | CallToolResult:
        try:
            return await super().call_tool(name, arguments)
        except ToolError as exc:
            result = self._on_tool_error(name, exc.__cause__)
            if result is None:
                raise
            return result

    async def list_tools(self) -> list[Tool]:
        return [
            tool.model_copy(
                update={
                    "inputSchema": self._compact(tool.inputSchema),
                    "outputSchema": self._compact(tool.outputSchema),
                }
            )
            for tool in await super().list_tools()
        ]

    def serve_http(self, host: str, port: int) -> None:
        self.settings.host = host
        self.settings.port = port
        self.run(transport="streamable-http")


def error_result(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], isError=True)


def read_only(*, open_world: bool) -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=True, idempotentHint=True, openWorldHint=open_world
    )
