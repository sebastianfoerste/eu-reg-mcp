.PHONY: install test test-mcp lint smoke run

install:
	uv sync --extra lint --extra classify

test:
	uv run pytest -q

# Another SDK version than the locked one: make test-mcp MCP=1.30.0
test-mcp:
	scripts/test_mcp.sh $(MCP)

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

smoke:
	uv run --isolated --no-project --with 'mcp>=2.2,<3' python scripts/smoke_list_tools.py -- \
		uvx --python 3.13 --refresh --from '.[lint,classify]' eu-reg-mcp

run:
	uv run eu-reg-mcp
