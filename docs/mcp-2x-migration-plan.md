# mcp 2.x migration plan

- **Status:** Steps 1 to 5 are built (steps 1 to 4 on 2026-12-25, step 5 on 2026-12-26; see [Implementation status](#implementation-status)). `pyproject.toml` requires `mcp>=1.30.0,<3,!=2.0.*,!=2.1.*` and `uv.lock` pins 2.4.1. Step 6 is open. The [Summary](#summary) and the sections from [Current SDK usage](#current-sdk-usage) on describe the code before the adapter, as measured on the commit named here.
- **Date:** 2026-12-24
- **Measured on:** commit `50d1ecd`; mcp 1.30.0 (locked), 2.3.0 and 2.4.1 (newest on PyPI on this date); Python 3.13, and 3.14 with 2.4.1 only.

## Summary

Lifting the bound breaks the server at import, as observatory issue #17 recorded for mcp 2.3.0. The import is only the first failure. Once it is fixed, six more differences appear. Three of them raise no error at all, and two of those three matter most:

- resource errors lose their `code` and `notice`;
- a straightforward port of `--host 0.0.0.0` stops checking the Host header.

A prototype adapter module, written outside this repository, ran the server on 1.30.0, 2.3.0 and 2.4.1. The design below is based on it.

## Implementation status

### Step 5 (2026-12-26)

The open decisions were settled as follows:

| Decision | Choice | Reason |
| --- | --- | --- |
| Range | both majors, `>=1.30.0,<3` | an environment that needs mcp 1.x for another package can still install the server |
| Lowest 2.x version | 2.2.0 | OSV lists the same five advisories for 2.0.0, 2.0.1, 2.1.0 and 2.1.1 (GHSA-5h93-6whr-6q8j, GHSA-84m7-p3x7-pcfv, GHSA-qx49-fqc8-xw99, GHSA-rwrf-2pqf-9j8j, GHSA-w4fh-qvv9-3v23); 2.2.0 and 1.30.0 fix them |
| Lockfile | 2.4.1, the newest | it is what a fresh install gets, so the main test job and `pip-audit` cover that |
| Text block | as the SDK sends it: compact JSON from 2.4.0 on, indented before | the object is the same, and the answers get shorter |
| Unknown `entry_id` | `ResourceNotFoundError` (-32602) on 2.x | MCP 2026-07-28 requires it for a missing resource; the message is unchanged. The 2.x SDK sends it to clients on older versions as well, whose specification names -32002 |

An unexpected exception inside a resource now carries `upstream_failed` and the notice on both majors, and its traceback is logged.

| SDK | Python | Suite, in each protocol mode | Coverage | mypy and smoke pairings |
| --- | --- | --- | --- | --- |
| 1.30.0 | 3.13, 3.14, 3.15 | 407 passed | 96.20 % | clean, pass |
| 2.2.0 | 3.13, 3.15 | 407 passed | 95.68 % | clean, pass |
| 2.3.0, 2.4.0 | 3.13 | 407 passed | 95.68 % | clean, pass |
| 2.4.1 | 3.13, 3.14, 3.15 | 407 passed | 95.68 % | clean, pass |

Also checked on 2026-12-26:

- **TypeScript clients.** `@modelcontextprotocol/sdk` 1.32.3 and `@modelcontextprotocol/client` 2.6.0, over stdio and HTTP: tool lists, five tool answers, two resources and a prompt are the same with the server on 1.30.0 and on 2.4.1. Only the resource errors differ, as described in [tools.md](tools.md#resources-and-prompts). That section also gives the prompt errors, which were compared separately.
- **`2026-07-28` over stdio and HTTP**, with the 2.4.1 Python client.
- **Entry resources.** All 1,762 entry ids of the 2026-12-21 snapshot give the same answers on 1.30.0 and 2.4.1. 2.x decodes percent-escapes in a resource URI and compares its scheme case-sensitively; entry ids are hexadecimal, so neither matters for them.
- **Telemetry.** 2.x installs `opentelemetry-api` and creates spans, which stay without effect until an OpenTelemetry SDK is configured. On 2.4.1 the server opened no other connection than on 1.30.0. If the environment sets `OTEL_PROPAGATORS` to a propagator that is not installed, such as `b3`, the 2.x SDK fails at import and the server does not start; unset the variable for the server.
- **Cancellation.** On 1.30.0 a client that cancelled a running tool call or `micar://` read ended the server process, in release 0.2.0 too. `_in_thread` now prevents this. A cancel that arrived while an answer was waiting to be sent did the same; the 1.x adapter now catches it (`_survive_cancelled_answers`, added after step 5). With three calls at a time, all cancelled within 40 ms, the server on 1.30.0 then survived 476 rounds over stdio and 332 over HTTP. 2.2.0 and 2.4.1 were not affected.
- **The [online migration guide](https://py.sdk.modelcontextprotocol.io/v2/migration/)**, read for differences not listed below. The points on percent-escapes and telemetry come from it.

### Steps 1 to 4 (2026-12-25)

Built together:

- **Adapter.** `src/eu_reg_mcp/_sdk/` as designed below. One addition: the localhost Host and Origin list (`_localhost.py`) is passed explicitly on 1.x as well, where it equals the SDK's default.
- **1.x is unchanged.** Before and after the change, the raw stdio lines and HTTP answers (status, headers, body) to 130 requests were byte-identical on 1.30.0: lists, tool answers and errors, resources, prompts, and Host and Origin headers with `--host 127.0.0.1` and `0.0.0.0`.
- **Tests.** The 421 and 403 answers are tested for five `--host` values, on 2.x also for a `2026-07-28` request. With the explicit list taken out, those tests fail on both majors. The compacted schemas and the 9,874 bytes of `tools/list` are tested too.
- **mypy.** The setting this plan had not tested was `always_false = ["MCP_V2"]` with an `exclude` in `pyproject.toml`; the 2.x run used `--always-true MCP_V2`. Step 5 swapped the two, because the lockfile now pins 2.x.
- **Runner.** `scripts/test_mcp2x.sh`, and the CI job "mcp 2.x (informational)", which installed the newest 2.x and did not fail the workflow. Step 5 turned them into `scripts/test_mcp.sh` and the CI jobs "mcp 1.30.0", "mcp 2.2.0" and "mcp newest", which do.

| SDK | Python | Suite | Coverage | mypy |
| --- | --- | --- | --- | --- |
| 1.30.0 | 3.13, 3.14, 3.15 | 400 passed | 96.22 % | clean |
| 2.3.0 | 3.15 | 400 passed in each protocol mode | 95.68 % | clean |
| 2.4.1 | 3.13, 3.15 | 400 passed in each protocol mode | 95.68 % | clean |

The two protocol modes of the in-memory client are the `initialize` handshake and `2026-07-28`.

What had to hold before step 5, on 2026-12-25. The open condition was met with step 5:

| Condition | State |
| --- | --- |
| Full suite, coverage of at least 95 % | met |
| Every tool and resource failure carries `code` and `notice` | **open for resources.** Every tool failure and every anticipated resource failure does. An unexpected exception inside a resource does not, on either major: 1.30.0 sends the exception's text, 2.4.1 only `Error reading resource <uri>`. Fixing it changes 1.x answers |
| A foreign Host header gets 421 for every `--host` value | met for the five values tested |
| Smoke script for each pairing of client and server | met; the script runs the three pairings with 2.x, the `install-smoke` job the one without |
| `pip-audit` reports nothing for the 2.x dependencies | met for the locked environment with 2.4.1 |

## Current SDK usage

Server code (`src/eu_reg_mcp/`):

| Where | What it uses | Kind |
| --- | --- | --- |
| `server.py`, imports | `mcp.server.fastmcp.FastMCP`, `mcp.server.fastmcp.exceptions.ToolError` | public, 1.x only |
| `server.py`, `errors.py`, imports | `CallToolResult`, `ContentBlock`, `TextContent`, `ToolAnnotations` from `mcp.types` | public, in both |
| `server.py`, `_Server.call_tool` | overrides `FastMCP.call_tool(name, arguments)` and maps `ToolError.__cause__` to the error model | public method, 1.x signature |
| `server.py`, after `mcp = _Server(...)` | sets `mcp._mcp_server.version` | private |
| `server.py`, end of registration | sets `Tool.parameters` through `mcp._tool_manager.list_tools()` | private |
| `server.py`, `_resource_error` | raises `ValueError` and relies on the SDK passing its text to the client | 1.x behaviour |
| `server.py`, `_run` | sets `mcp.settings.host` and `mcp.settings.port`, then calls `run()` | public, 1.x only |
| `models.py`, `_Model.model_json_schema` | relies on FastMCP calling this override to build `outputSchema` | 1.x behaviour |

Client code:

- `scripts/smoke_list_tools.py` uses `ClientSession`, `StdioServerParameters` and `stdio_client`, and reads `serverInfo`, `isError` and `structuredContent`.
- Seven test files import `create_connected_server_and_client_session` from `mcp.shared.memory`; one of them also imports `McpError`.
- Tests read camelCase attributes (`isError`, `structuredContent`, `inputSchema`, `outputSchema`, `resourceTemplates`, `uriTemplate`, `readOnlyHint`).
- Tests reach into `_mcp_server`, `_tool_manager` and `settings.port`.

The bound also appears in the `Makefile` (`smoke`), `.github/workflows/ci.yml` and `.github/workflows/live.yml`. `.github/dependabot.yml` ignores mcp major updates.

## Observed breakage

### 1. Import

The same on 2.3.0 and 2.4.1:

```text
File "src/eu_reg_mcp/server.py", line 14, in <module>
  from mcp.server.fastmcp import FastMCP
ModuleNotFoundError: No module named 'mcp.server.fastmcp'. This is mcp 2.x, where
FastMCP was renamed to MCPServer (from mcp.server.mcpserver import MCPServer) and
other APIs changed; see the migration guide at
https://py.sdk.modelcontextprotocol.io/v2/migration/#fastmcp-renamed-to-mcpserver
or pin 'mcp<2' to keep running v1 code.
```

The unmodified test suite stops at collection on 2.4.1 with errors in eight files.

### 2. Behind the import

Found by fixing one failure at a time in a scratch copy:

| # | Difference in 2.x | Effect here | Visible? |
| --- | --- | --- | --- |
| a | No `_mcp_server`; `MCPServer(version=...)` is a constructor argument | `AttributeError` at import | yes |
| b | `call_tool` receives a third argument, `context` | the server starts and lists five tools, but **every tool call** returns `isError` with a Python `TypeError` text instead of the error JSON | only when a tool is called |
| c | An exception other than `ResourceError` or `MCPError` in a resource is a crash, and its text is withheld from the client | resource errors read `Error creating resource from template micar://entry/zzz`, **without `code` or `notice`** | no |
| d | `settings` has no `host` or `port`; they are arguments of `run()` | `ValueError` when HTTP starts | yes |
| e | The localhost Host/Origin allow-list depends on the `host` given to `run()`, not on the one at construction | see below | no |
| f | `outputSchema` is built without calling `model_json_schema()` | the schemas are no longer compacted: `tools/list` grows from 9,874 to 11,440 bytes | no |

After (a), (b) and (d) are fixed, and with 1.x names restored for the tests, 8 of 323 tests fail on both 2.x versions. Four of the eight are (c). The other four are explained under [Prototype results](#prototype-results). No test covers (e) or (f).

### 3. Host header check (security)

With `--transport streamable-http --host 0.0.0.0`, an `initialize` request returned:

| Server | `Host: 127.0.0.1:<port>` | `Host: evil.example` |
| --- | --- | --- |
| current code, mcp 1.30.0 | 200 | 421 |
| port that passes `host` and `port` to `run()`, mcp 2.4.1 | 200 | **200** |
| adapter with an explicit allow-list, mcp 2.4.1 | 200 | 421 |

[tools.md](tools.md#command-line-and-http) documents the 421 answer "whatever address `--host` binds to". The HTTP transport has no authentication, so the port must pass `TransportSecuritySettings` explicitly.

### 4. Clients and tests

- `mcp.shared.memory.create_connected_server_and_client_session` is gone; 2.x has `mcp.Client(server)`.
- `McpError` is now `MCPError`.
- Python attributes are snake_case (`is_error`, `structured_content`, `server_info`). The JSON keys stay camelCase, and constructors still accept the camelCase names.
- The smoke script fails on a 2.4.1 client with `'InitializeResult' object has no attribute 'serverInfo'`. With a 1.30.0 client it passes against the adapter running on 2.4.1.

### 5. Other differences

- **Protocol version.** 1.30.0 supports up to `2025-11-25`. 2.4.1 also supports `2026-07-28`, which its in-process client chose by default; in `legacy` mode it negotiated `2025-11-25`.
- **Resource error codes.** The JSON-RPC code was 0 on 1.30.0. On 2.4.1 it is -32603 for `ResourceError` and -32602 for an unknown URI or `ResourceNotFoundError`.
- **Text block.** Successful answers are compact JSON on 2.4.1 and indented on 1.x (739 instead of 890 characters for the fixture summary). The object is the same. Answer sizes in [tools.md](tools.md) would have to be measured again.
- **Threads.** 2.x runs sync tools, resources and prompts in worker threads itself. `_in_thread` is still needed on 1.x and does no harm on 2.x.
- **Dependencies.** 2.4.1 replaces `httpx`, `httpcore`, `httpx-sse` and `pydantic-settings` with `httpx2` and `httpcore2`, and adds `mcp-types`, `opentelemetry-api` and `truststore`.

## Adapter design

One private package, `src/eu_reg_mcp/_sdk/`, becomes the only server code that imports `mcp`. `server.py` and `errors.py` use its names and never check the SDK version.

```text
_sdk/__init__.py   picks the implementation once, at import
_sdk/_v1.py        FastMCP
_sdk/_v2.py        MCPServer
```

| Adapter name | On 1.x | On 2.x |
| --- | --- | --- |
| `Server(name, version, instructions, on_tool_error, compact)` | sets `_mcp_server.version` (still private) | passes `version=` |
| `Server.call_tool` | catches `ToolError` and passes `__cause__` to `on_tool_error` | the same, and forwards `context` |
| `Server.list_tools` | applies `compact` to `inputSchema` and `outputSchema` | applies `compact` to `input_schema` and `output_schema` |
| `Server.serve_http(host, port)` | sets `settings`, then `run()` | `run(host=, port=, transport_security=)` with the localhost allow-list |
| `ResourceError` | `mcp.server.fastmcp.exceptions.ResourceError` | `mcp.server.mcpserver.exceptions.ResourceError` |
| `error_result(text)`, `read_only(open_world=)` | build `CallToolResult` and `ToolAnnotations` | the same |

`add_tool`, `resource`, `prompt` and `run()` over stdio are inherited; the calls this server makes work unchanged on both.

Design rules:

- **The error policy stays in `server.py`.** `on_tool_error(name, cause)` returns a result, or `None` to let the SDK answer, as it does today for an unknown tool. The adapter knows nothing about registers or notices.
- **Prefer public hooks.** Overriding the public `list_tools()` replaces the write through `_tool_manager`, and it fixes (f).
- **Raise `ResourceError` for every anticipated resource failure.** This also works on 1.30.0, so it can land before the bound moves.
- **Do not hide a broken install.** Fall back to 1.x only if the missing module is `mcp.server.mcpserver`; re-raise any other `ModuleNotFoundError`.
- **Two implementation files, not one with branches.** The single-file prototype passed mypy on 1.30.0 but gave seven errors on 2.4.1. Even with two files, each mypy run needs a setting that leaves out the other implementation. That setting has not been tested.

Tests need a matching helper, for example `tests/mcp_client.py`: `connect(server)`, the protocol error class, and results as JSON with camelCase keys (`model_dump(by_alias=True)`). The smoke script runs without the package installed, so it needs its own small fallback for the attribute names.

### Prototype results

Unmodified tests, with a test-only shim that restores the 1.x names on 2.x:

| SDK | Python | Result |
| --- | --- | --- |
| 1.30.0 | 3.13 | 323 passed |
| 2.3.0 | 3.13 | 319 passed, 4 failed |
| 2.4.1 | 3.13 | 319 passed, 4 failed |
| 2.4.1 | 3.14 | 319 passed, 4 failed |

On 2.x the same four tests fail each time, none because of a wrong answer from the server:

- `test_primitives_are_listed` reads `resourceTemplates`, which the shim did not cover.
- `test_server_info_reports_this_package_version` reads `_mcp_server`.
- `test_http_transport_is_configured` replaces `run` with a function that accepts no `host`.
- `test_version_is_single_sourced` needs installed package metadata, which the scratch environment did not have.

With the `list_tools()` override, the input and output schemas of all five tools have the same hashes on 1.30.0 and 2.4.1, and `tools/list` is 9,874 bytes on both. That final variant was run on Python 3.13 with 1.30.0 and 2.4.1, with the same test results as above.

## Steps

Each step is a separate pull request. Steps 1 to 3 keep `<2` and can be released on their own.

1. **Close the test gaps on 1.x.** Add tests for the 421 answer with `--host 0.0.0.0` and for compacted output schemas in `tools/list`.
2. **Add the adapter with the 1.x implementation only.** Move the SDK imports, raise `ResourceError`, and add a test that no other module in `src/` imports `mcp`. `tools/list` must stay byte-identical.
3. **Move the tests to the helper**, including the three that read SDK internals (`_mcp_server`, `_tool_manager`, `settings.port`), without loosening an assertion. Make the smoke script accept both spellings.
4. **Add the 2.x implementation and a CI job** that installs mcp 2.x over the locked environment and runs the suite and mypy. The published bound stays.
5. **Lift the bound (owner decision).** Change `pyproject.toml`, `uv.lock`, the `Makefile`, `ci.yml`, `live.yml` and the Dependabot ignore rule together, with CI legs for the lowest and the newest supported SDK. Update [tools.md](tools.md), `SECURITY.md`, ADR 0001 and the changelog.
6. **Drop 1.x later.** Delete `_v1.py`, the selection code and `_in_thread`.

Before step 5, all of these must hold on both majors:

- the full suite passes, with coverage of at least 95 %;
- every tool and resource failure carries its `code` and `notice`;
- a foreign Host header gets 421 for every `--host` value;
- the smoke script passes for each pairing of a 1.x and 2.x client and server;
- `pip-audit` reports nothing for the 2.x dependencies.

## Open decisions

Settled with [step 5](#step-5-2026-12-26); the text is as written before.

- **Range.** Support both majors for a time (`>=1.30.0,<3`), or go straight to `>=2,<3`. With both allowed, a fresh `uvx eu-reg-mcp` gets 2.x at once, because it ignores `uv.lock`.
- **Lowest 2.x version.** Only 2.3.0 and 2.4.1 were tested.
- **Text block.** Accept compact JSON on 2.x, or keep the indented form.
- **Unknown `entry_id`.** Keep `ResourceError` (-32603), or use `ResourceNotFoundError` (-32602) on 2.x.

## Not checked

- Client applications (Claude Desktop, Claude Code and others) against a server on 2.x. The client libraries they can be built on were tested, see [step 5](#step-5-2026-12-26).
- Windows and macOS.

## Reproducing the import failure

Run this on commit `50d1ecd`. The environment is created outside the repository, and `PYTHONPATH` avoids installing the package, whose bound rejected 2.x:

```bash
env_dir=$(mktemp -d)
uv venv --python 3.13 "$env_dir/venv"
uv pip install --python "$env_dir/venv/bin/python" 'mcp==2.4.1'
PYTHONPATH=src "$env_dir/venv/bin/python" -c 'import eu_reg_mcp.server'
```
