#!/usr/bin/env bash
# Run the test suite, mypy and the smoke script against another version of the
# MCP SDK than the one uv.lock pins.
#
#   scripts/test_mcp.sh           # the newest version pyproject.toml allows
#   scripts/test_mcp.sh 1.30.0    # one version, here the lowest supported
#
# The environments are temporary: uv.lock as it is, and uv.lock with the other
# mcp installed over it. The checkout's .venv, pyproject.toml and uv.lock stay
# as they are. Every check runs even if an earlier one fails; the exit status is
# 1 if any did.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ $# -gt 1 ]; then
  echo "usage: $0 [version]" >&2
  exit 2
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
locked="$work/locked/bin" other="$work/other/bin"
for env in locked other; do
  UV_PROJECT_ENVIRONMENT="$work/$env" \
    uv sync --quiet --locked --extra lint --extra classify
done
if [ $# -gt 0 ]; then
  uv pip install --quiet --python "$other/python" "mcp==$1"
else
  # Reads the requirement from pyproject.toml.
  uv pip install --quiet --python "$other/python" --upgrade-package mcp -e .
fi
version='import sys; from importlib.metadata import version as v; print("mcp", v("mcp"), "on Python", sys.version.split()[0])'
echo "locked: $("$locked/python" -c "$version")"
echo "tested: $("$other/python" -c "$version")"
# Each mypy run leaves out the adapter for the other SDK major.
if "$other/python" -c 'from eu_reg_mcp._sdk import MCP_V2; raise SystemExit(not MCP_V2)'; then
  mypy=(--always-true MCP_V2 --exclude '_sdk/_v1\.py$')
else
  mypy=(--always-false MCP_V2 --exclude '_sdk/_v2\.py$')
fi

names=() pids=() failed=0
start() { # start <name> <command...>: run in the background, output to a log
  local name="$1"
  shift
  "$@" >"$work/$name.log" 2>&1 &
  names+=("$name") pids+=("$!")
}
finish() { # wait for what was started; print the end of each log, all on failure
  local i
  for i in "${!names[@]}"; do
    if wait "${pids[$i]}"; then
      echo "== ${names[$i]}: ok"
      tail -n 3 "$work/${names[$i]}.log"
    else
      failed=1
      echo "== ${names[$i]}: FAILED"
      cat "$work/${names[$i]}.log"
    fi
  done
  names=() pids=()
}

# The handshake that 1.x clients use, with the coverage gate of ci.yml, and the
# 2026-07-28 protocol that a 2.x client prefers (on 1.x both are the handshake).
pytest=("$other/python" -m pytest -q -p no:cacheprovider)
start pytest-legacy env EU_REG_MCP_TEST_MODE=legacy COVERAGE_FILE="$work/coverage" \
  "${pytest[@]}" --cov=eu_reg_mcp --cov-fail-under=95
start pytest-auto env EU_REG_MCP_TEST_MODE=auto "${pytest[@]}"
finish

# Not with the suite: it has a timing test.
start mypy "$other/python" -m mypy --config-file= --cache-dir "$work/mypy" \
  --python-version 3.13 --ignore-missing-imports "${mypy[@]}" src
smoke=scripts/smoke_list_tools.py
start smoke-same-version "$other/python" "$smoke" -- "$other/eu-reg-mcp"
start smoke-locked-client "$locked/python" "$smoke" -- "$other/eu-reg-mcp"
start smoke-locked-server "$other/python" "$smoke" -- "$locked/eu-reg-mcp"
finish

exit "$failed"
