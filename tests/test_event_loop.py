"""Slow tool work runs off the event loop, and concurrent misses fetch once."""

import inspect
import json
import subprocess
import sys
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import anyio
import pytest
from mcp_client import connect

from eu_reg_mcp import data, server

FIXTURES = Path(__file__).parent / "fixtures"
# The fixture below stubs time.sleep (no retry back-off in tests); the slow
# fakes need the real one.
REAL_SLEEP = time.sleep
TOOLS = [
    "search_micar_register",
    "micar_register_summary",
    "micar_register_changes",
    "lint_micar_whitepaper",
    "classify_eu_ai_act_system",
]


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("EU_REG_MCP_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(data.time, "sleep", lambda _: None)
    data.clear_cache()
    yield
    data.clear_cache()


def test_tools_run_through_threaded_wrappers_of_the_sync_functions():
    class Recorder:
        def __init__(self):
            self.functions = {}

        def add_tool(self, fn, **_):
            self.functions[fn.__name__] = fn

    # add_tools is what registers the tools on server.mcp; it gets a recorder
    # here because the SDK has no public way to read a registered function.
    recorder = Recorder()
    server.add_tools(recorder)
    assert list(recorder.functions) == TOOLS
    for name, registered in recorder.functions.items():
        assert inspect.iscoroutinefunction(registered), name
        sync = getattr(server, name)
        assert not inspect.iscoroutinefunction(sync)
        assert registered.__wrapped__ is sync
        assert registered.__doc__ == sync.__doc__
        assert inspect.signature(registered) == inspect.signature(sync)


def test_register_resources_are_threaded_too():
    for name in ("summary_resource", "changes_resource", "entry_resource"):
        assert inspect.iscoroutinefunction(getattr(server, name)), name


def test_slow_fetch_does_not_block_other_requests(isolated, monkeypatch):
    fixture = (FIXTURES / "latest.json").read_bytes()
    changelog = (FIXTURES / "changelog.jsonl").read_bytes()

    def slow_get(url):
        REAL_SLEEP(1.0)
        return changelog if url.endswith("changelog.jsonl") else fixture

    monkeypatch.setattr(data, "_get", slow_get)

    async def run():
        timings = {}
        async with connect(server.mcp) as client:

            async def summary():
                started = anyio.current_time()
                result = await client.call_tool("micar_register_summary", {})
                timings["tool"] = anyio.current_time() - started
                timings["ok"] = result["isError"] is False

            async with anyio.create_task_group() as tg:
                tg.start_soon(summary)
                await anyio.sleep(0.1)  # the tool is now sleeping in its thread
                started = anyio.current_time()
                tools = await client.list_tools()
                timings["list"] = anyio.current_time() - started
                timings["names"] = {t["name"] for t in tools["tools"]}
        return timings

    timings = anyio.run(run)
    assert timings["ok"] is True
    assert timings["tool"] >= 1.0
    assert timings["list"] < 0.5, timings  # served while the fetch slept
    assert timings["names"] == set(TOOLS)


def test_concurrent_cache_misses_fetch_once(isolated, monkeypatch):
    fixture = (FIXTURES / "latest.json").read_bytes()
    calls = []
    gate = threading.Barrier(4, timeout=5)

    def counted_get(url):
        calls.append(url)
        REAL_SLEEP(0.2)
        return fixture

    monkeypatch.setattr(data, "_get", counted_get)

    def load():
        gate.wait()  # all four threads miss the cache at once
        return data.load_snapshot()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: load(), range(4)))
    assert len(calls) == 1
    assert all(result == json.loads(fixture) for result in results)


def test_lock_does_not_hide_fetch_errors(isolated, monkeypatch):
    def offline(url):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(data, "_get", offline)
    with pytest.raises(data.DataError):
        data.load_snapshot()
    assert not data._lock_for(data.SNAPSHOT_FILE).locked()


@contextmanager
def raw_server(code):
    """The server over stdio, after the handshake: its process and a sender."""
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    watchdog = threading.Timer(30, process.kill)
    watchdog.start()

    def send(**message):
        process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        process.stdin.flush()

    try:
        send(
            id=1,
            method="initialize",
            params={
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        )
        assert json.loads(process.stdout.readline())["id"] == 1
        send(method="notifications/initialized")
        yield process, send
    finally:
        watchdog.cancel()
        process.kill()
        process.communicate()


def answers_up_to(process, request_id):
    """The answers by id, read until this one comes or the server ends."""
    answers = {}
    for line in process.stdout:
        answer = json.loads(line)
        answers[answer["id"]] = answer
        if answer["id"] == request_id:
            break
    return answers


@pytest.mark.parametrize(
    "method, params",
    [
        ("tools/call", {"name": "micar_register_summary", "arguments": {}}),
        ("resources/read", {"uri": "micar://summary"}),
        ("resources/read", {"uri": "micar://entry/a1"}),
    ],
)
def test_server_survives_a_cancelled_request(method, params):
    slow_server = (
        "import time\n"
        "from eu_reg_mcp import data, server\n"
        "def slow():\n"
        "    time.sleep(0.6)\n"
        "    raise data.DataError('offline')\n"
        "data.load_snapshot = slow\n"
        "server.main([])\n"
    )
    with raw_server(slow_server) as (process, send):
        send(id=2, method=method, params=params)
        REAL_SLEEP(0.2)  # the read is now sleeping in its thread
        send(method="notifications/cancelled", params={"requestId": 2})
        REAL_SLEEP(0.8)  # and has now ended
        send(id=3, method="ping")
        answers = answers_up_to(process, 3)
        assert answers.get(3) == {"jsonrpc": "2.0", "id": 3, "result": {}}
        assert process.poll() is None


def test_server_survives_a_cancel_while_the_answer_waits_to_be_sent():
    with raw_server("from eu_reg_mcp import server; server.main([])") as (
        process,
        send,
    ):
        # About 300 kB of unread answers fill the pipe, so the last ones wait.
        for request_id in range(2, 32):
            send(id=request_id, method="tools/list")
        REAL_SLEEP(1)
        send(method="notifications/cancelled", params={"requestId": 31})
        REAL_SLEEP(0.2)
        send(id=32, method="ping")
        answers = answers_up_to(process, 32)
        assert set(answers) >= {*range(2, 31), 32}
        assert process.poll() is None
