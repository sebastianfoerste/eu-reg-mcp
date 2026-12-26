# Contributing

Issues and pull requests are welcome.

## Development

```bash
uv sync --extra lint --extra classify   # dev tools come with the default `dev` dependency group
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q
```

Python 3.13+. Tests run offline against `tests/fixtures/`; `scripts/live_check.py` checks the live observatory data.

## Ground rules

- Register answers must stay factual and traceable to the ESMA data (entry id, source file, snapshot date). No legal assessment of any entity.
- Changes to wording that describes legal effect (notices, hints, docs) are reviewed by the maintainer, a lawyer, before merging.
- The server runs on mcp 1.x and 2.x. Only `src/eu_reg_mcp/_sdk/` may import `mcp`; after a change there, also run `make test-mcp MCP=1.30.0` ([docs/development.md](docs/development.md#mcp-sdk-versions)).
