"""EU_REG_MCP_TOOLS restricts which tools are served; the default is all."""

import json
import os
import subprocess
import sys

import anyio
import pytest
from mcp_client import connect

from eu_reg_mcp import server

ORDER = [
    "search_micar_register",
    "micar_register_summary",
    "micar_register_changes",
    "lint_micar_whitepaper",
    "classify_eu_ai_act_system",
]


@pytest.fixture
def served(monkeypatch):
    """Run `main` on a fresh server and return what a client then sees."""

    def run(value):
        fresh = server.new_server()
        server.add_tools(fresh)
        monkeypatch.setattr(server, "mcp", fresh)
        monkeypatch.setattr(fresh, "run", lambda: None)
        if value is None:
            monkeypatch.delenv(server.TOOLS_ENV, raising=False)
        else:
            monkeypatch.setenv(server.TOOLS_ENV, value)
        server.main([])

        async def ask():
            async with connect(fresh) as client:
                listed = [tool["name"] for tool in (await client.list_tools())["tools"]]
                call = await client.call_tool("classify_eu_ai_act_system", {})
                return listed, call

        return anyio.run(ask)

    return run


def test_every_tool_is_served_by_default(served):
    listed, _ = served(None)
    assert listed == ORDER
    assert set(ORDER) == server.ALL_TOOLS


def test_only_allowed_tools_are_listed_and_callable(served):
    listed, call = served(" micar_register_changes, search_micar_register ,")
    # In registration order, not in the order of the list.
    assert listed == ["search_micar_register", "micar_register_changes"]
    assert call["isError"] is True
    assert call["content"][0]["text"] == "Unknown tool: classify_eu_ai_act_system"


@pytest.mark.parametrize("value", ["", " , "])
def test_an_empty_list_is_an_error(served, capsys, value):
    with pytest.raises(SystemExit) as exit_info:
        served(value)
    assert exit_info.value.code == 2
    assert "names no tool" in capsys.readouterr().err


def test_an_unknown_name_is_an_error(served, capsys):
    with pytest.raises(SystemExit) as exit_info:
        served("search_micar_register,serach_micar_register")
    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert "unknown tools: serach_micar_register;" in err
    assert "classify_eu_ai_act_system" in err  # the known names are listed


def test_the_command_line_ignores_the_list(monkeypatch, capsys):
    monkeypatch.setenv(server.TOOLS_ENV, "nope")
    server.main(["source", "32023R1114"])
    assert json.loads(capsys.readouterr().out)["celex"] == "32023R1114"


def test_the_list_applies_to_the_real_stdio_server():
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    process = subprocess.Popen(
        [sys.executable, "-m", "eu_reg_mcp.server"],
        env={**os.environ, server.TOOLS_ENV: "micar_register_summary"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    with process:
        for message in messages:
            process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
        answers = [json.loads(process.stdout.readline()) for _ in range(2)]
        process.stdin.close()
    tools = next(a for a in answers if a["id"] == 2)["result"]["tools"]
    assert [tool["name"] for tool in tools] == ["micar_register_summary"]
