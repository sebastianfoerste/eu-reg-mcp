"""An in-memory MCP client that reads the same on mcp 1.x and 2.x.

Results are the JSON a client receives: dicts with the protocol's camelCase
keys, absent rather than None when the server did not send them. `ProtocolError`
is the SDK's exception for a JSON-RPC error.
"""

import os
from contextlib import asynccontextmanager

from eu_reg_mcp._sdk import MCP_V2

if MCP_V2:
    from mcp import Client
    from mcp import MCPError as ProtocolError
else:
    from mcp.shared.exceptions import McpError as ProtocolError
    from mcp.shared.memory import create_connected_server_and_client_session

__all__ = ["ProtocolError", "as_json", "connect"]

# How a 2.x client connects: "legacy" is the initialize handshake that 1.x
# clients use, "auto" prefers the 2026-07-28 protocol. No effect on 1.x.
MODE = os.environ.get("EU_REG_MCP_TEST_MODE", "legacy")


def as_json(model):
    return model.model_dump(by_alias=True, exclude_none=True, mode="json")


class _Client:
    def __init__(self, sdk_client):
        self._sdk = sdk_client

    async def server_info(self):
        if MCP_V2:
            return as_json(self._sdk.server_info)
        # The 1.x helper drops the handshake's result, so ask for it again.
        return as_json(await self._sdk.initialize())["serverInfo"]

    async def list_tools(self):
        return as_json(await self._sdk.list_tools())

    async def call_tool(self, name, arguments):
        return as_json(await self._sdk.call_tool(name, arguments))

    async def list_resources(self):
        return as_json(await self._sdk.list_resources())

    async def list_resource_templates(self):
        return as_json(await self._sdk.list_resource_templates())

    async def read_resource(self, uri):
        return as_json(await self._sdk.read_resource(uri))

    async def list_prompts(self):
        return as_json(await self._sdk.list_prompts())

    async def get_prompt(self, name, arguments):
        return as_json(await self._sdk.get_prompt(name, arguments))


@asynccontextmanager
async def connect(server):
    if MCP_V2:
        session = Client(server, mode=MODE)
    else:
        session = create_connected_server_and_client_session(server)
    async with session as sdk_client:
        yield _Client(sdk_client)
