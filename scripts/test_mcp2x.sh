#!/usr/bin/env bash
# Run the test suite, mypy and the smoke script against mcp 2.x, which the
# published bound (mcp<2) rejects. See docs/mcp-2x-migration-plan.md.
#
#   scripts/test_mcp2x.sh          # the newest 2.x
#   scripts/test_mcp2x.sh 2.3.0    # one version
#
# The environments are temporary: uv.lock as it is, and uv.lock with mcp 2.x
# installed over it. The checkout's .venv, pyproject.toml and uv.lock stay as
# they are. Every check runs even if an earlier one fails; the exit status is 1
# if any did.
set -euo pipefail
cd "$(dirname "$0")/.."

spec="mcp>=2,<3"
if [ $# -gt 0 ]; then spec="mcp==$1"; fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
v1="$work/v1/bin" v2="$work/v2/bin"
for env in v1 v2; do
  UV_PROJECT_ENVIRONMENT="$work/$env" \
    uv sync --quiet --locked --extra lint --extra classify
done
uv pip install --quiet --python "$v2/python" "$spec"
version='import sys; from importlib.metadata import version as v; print("mcp", v("mcp"), "on Python", sys.version.split()[0])'
echo "1.x side: $("$v1/python" -c "$version")"
echo "2.x side: $("$v2/python" -c "$version")"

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
# 2026-07-28 protocol that a 2.x client prefers.
pytest=("$v2/python" -m pytest -q -p no:cacheprovider)
start pytest-legacy env EU_REG_MCP_TEST_MODE=legacy COVERAGE_FILE="$work/coverage" \
  "${pytest[@]}" --cov=eu_reg_mcp --cov-fail-under=95
start pytest-auto env EU_REG_MCP_TEST_MODE=auto "${pytest[@]}"
finish

# Not with the suite: it has a timing test.
start mypy "$v2/python" -m mypy --config-file= --cache-dir "$work/mypy" \
  --python-version 3.13 --ignore-missing-imports \
  --always-true MCP_V2 --exclude '_sdk/_v1\.py$' src
smoke=scripts/smoke_list_tools.py
start smoke-client2-server2 "$v2/python" "$smoke" -- "$v2/eu-reg-mcp"
start smoke-client1-server2 "$v1/python" "$smoke" -- "$v2/eu-reg-mcp"
start smoke-client2-server1 "$v2/python" "$smoke" -- "$v1/eu-reg-mcp"
finish

exit "$failed"
