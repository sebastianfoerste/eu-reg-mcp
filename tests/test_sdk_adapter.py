"""`_sdk/` is the only code that imports mcp, and it changes no answer."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import anyio
import pytest
from mcp_client import as_json, connect

from eu_reg_mcp import _sdk, models, register, server

SRC = Path(__file__).parents[1] / "src"


def _imports(path):
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module


def test_only_the_adapter_imports_mcp():
    importers = {
        path.relative_to(SRC / "eu_reg_mcp").parts[0]
        for path in SRC.rglob("*.py")
        if any(name.split(".")[0] in ("mcp", "mcp_types") for name in _imports(path))
    }
    assert importers == {"_sdk"}


def _listed():
    async def run():
        async with connect(server.mcp) as client:
            return (await client.list_tools())["tools"]

    return anyio.run(run)


def test_listed_schemas_are_compacted():
    for tool in _listed():
        for key in ("inputSchema", "outputSchema"):
            assert tool[key] == models.compact_schema(tool[key]), (tool["name"], key)
            assert "title" not in tool[key]
        for schema in tool["inputSchema"]["properties"].values():
            assert "title" not in schema


def test_tools_list_size_is_the_documented_one():
    # docs/mcp-2x-migration-plan.md: 9,874 bytes on 1.x, and on 2.x only with the
    # adapter's list_tools(); without it, 2.x sends 11,440.
    listed = json.dumps(_listed(), separators=(",", ":"), ensure_ascii=False)
    assert len(listed.encode()) == 9874


@pytest.mark.parametrize("name", sorted(server.ALL_TOOLS))
def test_unexpected_failures_keep_their_tools_notice(name):
    result = as_json(server._tool_error(name, RuntimeError("injected")))
    body = json.loads(result["content"][0]["text"])
    assert result["isError"] is True
    assert body["code"] == "upstream_failed"
    expected = register.NOTICE if name in server.REGISTER_TOOLS else None
    assert body["notice"] == (expected or server.REVIEW_NOTICE)


def test_unknown_tools_and_missing_arguments():
    async def run():
        async with connect(server.mcp) as client:
            return (
                await client.call_tool("nope", {}),
                await client.call_tool("lint_micar_whitepaper", {}),
            )

    unknown, missing = anyio.run(run)
    assert unknown["isError"] is True
    assert unknown["content"][0]["text"] == "Unknown tool: nope"
    body = json.loads(missing["content"][0]["text"])
    assert body["code"] == "invalid_input"
    assert "whitepaper_json" in body["error"]
    assert body["notice"] == server.REVIEW_NOTICE


def _import_with(tmp_path, files):
    """Import the adapter with a stub `mcp` package made of `files`."""
    for name, text in {"__init__.py": "", "types.py": "", **files}.items():
        path = tmp_path / "mcp" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
    return subprocess.run(
        [sys.executable, "-c", "import eu_reg_mcp._sdk"],
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(tmp_path), str(SRC)])},
        capture_output=True,
        text=True,
    ).stderr


def test_a_broken_2x_install_does_not_fall_back_to_1x(tmp_path):
    stderr = _import_with(
        tmp_path,
        {
            "types.py": "CallToolResult = None",
            "server/__init__.py": "",
            "server/mcpserver.py": "import a_missing_dependency",
        },
    )
    assert "No module named 'a_missing_dependency'" in stderr
    assert "_v1" not in stderr


def test_the_adapter_matches_the_installed_sdk():
    module = "_v2" if _sdk.MCP_V2 else "_v1"
    assert _sdk.Server.__module__ == f"eu_reg_mcp._sdk.{module}"
