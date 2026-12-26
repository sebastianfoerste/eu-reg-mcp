# Development

```bash
git clone https://github.com/sebastianfoerste/eu-reg-mcp
cd eu-reg-mcp
make install && make test   # `make run` starts the server over stdio
make smoke                  # install this checkout with uvx and list tools over MCP stdio
```

Released versions are on [PyPI](https://pypi.org/project/eu-reg-mcp/) (install: [tools.md](tools.md#install)). To try unreleased changes on `main` without cloning, run `uvx --from git+https://github.com/sebastianfoerste/eu-reg-mcp eu-reg-mcp`.

Tests run offline against the fixtures in `tests/fixtures/`. These fixtures are small **synthetic** snapshots, not real register data. Fixture LEIs contain EXAMPLE and deliberately fail the ISO 17442 check digits, so they cannot belong to a real entity. `tests/test_fixtures_synthetic.py` checks this, that fixture URLs use reserved hosts (`.example`, `example.com`, `.test`), and that the change log agrees with the snapshot. `latest-v2.json` and `changelog-v2.jsonl` hold all five registers and every change kind in the observatory's record version 2 format. The LEI and URL checks also cover the ranking benchmark's `tests/evals/ranking_snapshot.json`. `tests/evals/` holds the contract evals: each JSON file in `tests/evals/tasks/` sets up a data state, makes one MCP call through an in-memory client and states what the answer must contain (snapshot date, `notice`, error `code`, sibling output unchanged, no compliance-style keys); `test_ranking.py` scores search on 22 fictional queries. `uv run pytest -q tests/evals` runs them alone; they need no model, key or network. The server itself is MIT-licensed.

`make smoke` runs `scripts/smoke_list_tools.py`. It needs network access, because uvx installs this checkout's dependencies, including the linter and classifier, from PyPI. CI runs it with `--check-register`, which also fetches the register snapshot, on pushes to main and on pull requests; each run installs fresh with uvx and ignores uv.lock. The weekly live-data workflow (`.github/workflows/live.yml`, Tuesdays and on manual dispatch) runs the same script against the release on PyPI that [tools.md](tools.md#install) installs.

The same workflow runs `scripts/live_check.py`, which reads the observatory's `latest.json`, `changelog.jsonl` and `docs/feed.json` from raw.githubusercontent.com, prints the change counts of the newest snapshot and exits 1, with one `FAIL` line per problem, when:

- a file cannot be loaded or only a cached copy of it is available;
- the change log holds a change kind that `micar_register_changes` does not accept, or a `record_version` above 2;
- a register is missing, unknown or was not fetched, or `casps`, `other-wp` or the change log is empty;
- an ESMA export has another URL or other columns than the ones pinned in the script's `SOURCES`. An added column fails too: look at what changed in the observatory's data dictionary, then update `SOURCES`;
- `docs/feed.json` reports an export in quarantine;
- the last Monday refresh was missed. The observatory records nothing on a Monday when it fetched an export in the five days before, so on a Tuesday a snapshot may be up to six days old. The server's own `stale` flag (more than 10 days) is checked as well.

`tests/test_live_check.py` covers each case offline.

## MCP SDK versions

The server runs on mcp 1.x from 1.30.0 and on 2.x from 2.2.0; `uv.lock` pins a 2.x version, and a fresh install gets the newest. Only `src/eu_reg_mcp/_sdk/` imports the SDK: `_v1.py` runs on 1.x, `_v2.py` on 2.x, and `_sdk/__init__.py` picks one at import. Tests read answers through `tests/mcp_client.py`, which returns the same JSON on both.

`make test-mcp MCP=1.30.0` (`scripts/test_mcp.sh 1.30.0`; without a version, the newest one that `pyproject.toml` allows) runs the suite with its coverage gate, mypy and the smoke script against that mcp version in temporary environments; the checkout's `.venv`, `pyproject.toml` and `uv.lock` stay as they are. CI runs it for 1.30.0, 2.2.0 and the newest version. The last of these can fail on an unrelated pull request when a new mcp release breaks something; a fresh install then has the same problem. `uv run mypy` checks `_v2.py` and leaves out `_v1.py`; the script checks the one for the version it tests. Background: [mcp-2x-migration-plan.md](mcp-2x-migration-plan.md).

Design background: the October 2026 competitive research is in [`docs/research/`](research/) (landscape, feature matrix, design teardown, adaptation plan), and architecture decisions are in [`docs/adr/`](adr/). Live register captures made during research stay in the git-ignored `research/_captures/`.
