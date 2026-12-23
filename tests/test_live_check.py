"""The weekly live-data check, offline: a healthy feed passes, and one variant
per way the feed can break fails."""

import copy
import importlib.util
import json
import urllib.error
from datetime import date
from pathlib import Path

import pytest

from eu_reg_mcp import data

SCRIPT = Path(__file__).parents[1] / "scripts" / "live_check.py"
FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOT_DATE = date(2026, 11, 9)  # a Monday, as in the fixture
RUN_DATE = date(2026, 11, 10)  # the Tuesday run after it


@pytest.fixture(scope="module")
def live_check():
    spec = importlib.util.spec_from_file_location("live_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def feed_files(live_check):
    """The three observatory files in a healthy state, ready to be broken.

    The fixture's source URLs are fictional; the check pins ESMA's, so the
    healthy state takes both URL and columns from the check itself.
    """
    snapshot = json.loads((FIXTURES / "latest-v2.json").read_text(encoding="utf-8"))
    for reg in snapshot["registers"]:
        source = live_check.SOURCES[reg["slug"]]
        reg["source_url"], reg["columns"] = source.url, list(source.columns)
    changelog = [
        json.loads(line)
        for line in (FIXTURES / "changelog-v2.jsonl").read_text("utf-8").splitlines()
    ]
    return {
        "snapshot": snapshot,
        "changelog": changelog,
        "feed": {"snapshot_date": "2026-11-09", "quarantine": None},
    }


@pytest.fixture
def serve(monkeypatch, tmp_path):
    """Serve the files as raw.githubusercontent.com would, from an empty cache."""
    monkeypatch.setenv("EU_REG_MCP_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(data.time, "sleep", lambda _: None)
    requested = []

    def install(files, missing=()):
        bodies = {
            "latest.json": json.dumps(files["snapshot"]),
            "changelog.jsonl": "\n".join(json.dumps(r) for r in files["changelog"]),
            "feed.json": json.dumps(files["feed"]),
        }

        def get(url):
            requested.append(url)
            name = url.rsplit("/", 1)[-1]
            if name in missing:
                raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
            return bodies[name].encode()

        monkeypatch.setattr(data, "_get", get)
        data.clear_cache()
        return requested

    yield install
    data.clear_cache()


def register_of(files, slug):
    return next(r for r in files["snapshot"]["registers"] if r["slug"] == slug)


def test_healthy_feed_passes_and_prints_the_newest_counts(
    live_check, feed_files, serve, capsys
):
    requested = serve(feed_files)
    assert live_check.main(RUN_DATE) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out
    assert "snapshot 2026-11-09 (age 1 days)" in out
    assert "5/5 registers fetched, 7 entries" in out
    assert "changes in the 2026-11-09 snapshot: added 1, changed 1" in out
    # SECURITY.md promises a single outbound host.
    assert {url.split("/")[2] for url in requested} == {"raw.githubusercontent.com"}


def test_week_without_changes_passes(live_check, feed_files, serve, capsys):
    feed_files["changelog"] = feed_files["changelog"][:-2]
    serve(feed_files)
    assert live_check.main(RUN_DATE) == 0
    assert "changes in the 2026-11-09 snapshot: none" in capsys.readouterr().out


def _unknown_kind(files):
    files["changelog"][-1]["change"] = "merged"


def _newer_record_version(files):
    files["changelog"][-1]["record_version"] = 3


def _unreadable_record_version(files):
    files["changelog"][-1]["record_version"] = "2"


def _unfetched_register(files):
    register_of(files, "casps").update(fetched=False, fetch_error="HTTP 403")


def _missing_register(files):
    files["snapshot"]["registers"] = [
        r for r in files["snapshot"]["registers"] if r["slug"] != "art-wp"
    ]


def _unknown_register(files):
    extra = copy.deepcopy(register_of(files, "art-wp"))
    files["snapshot"]["registers"].append({**extra, "slug": "new-wp"})


def _quarantine(files):
    files["feed"]["quarantine"] = {
        "snapshot_date": "2026-11-09",
        "shrinks": [{"slug": "other-wp", "before": 941, "after": 783}],
    }


def _feed_without_quarantine_key(files):
    del files["feed"]["quarantine"]


def _feed_not_an_object(files):
    files["feed"] = []


def _missed_refresh(files):
    files["snapshot"]["snapshot_date"] = "2026-11-02"


def _undated(files):
    files["snapshot"]["snapshot_date"] = None


def _future(files):
    files["snapshot"]["snapshot_date"] = "2026-11-11"


def _no_casps(files):
    register_of(files, "casps")["entries"] = []


def _no_white_papers(files):
    register_of(files, "other-wp")["entries"] = []


def _empty_change_log(files):
    files["changelog"] = []


def _new_column(files):
    register_of(files, "casps")["columns"].append("ac_new_column")


def _dropped_column(files):
    register_of(files, "ncasp")["columns"].remove("ae_reason")


def _no_columns(files):
    del register_of(files, "emt-wp")["columns"]


def _moved_export(files):
    register_of(files, "casps")["source_url"] = "https://registers.esma.example/casps"


@pytest.mark.parametrize(
    ("breakage", "message"),
    [
        (_unknown_kind, "change kind 'merged'"),
        (_newer_record_version, "record_version 3"),
        (_unreadable_record_version, "record_version '2'"),
        (_unfetched_register, "casps was not fetched: HTTP 403"),
        (_missing_register, "art-wp is missing from the snapshot"),
        (_unknown_register, "unknown register new-wp"),
        (_quarantine, "quarantine"),
        (_feed_without_quarantine_key, "quarantine"),
        (_feed_not_an_object, "docs/feed.json"),
        (_missed_refresh, "2026-11-02"),
        (_undated, "undated"),
        (_future, "2026-11-11"),
        (_no_casps, "casps holds no entries"),
        (_no_white_papers, "other-wp holds no entries"),
        (_empty_change_log, "change log holds no records"),
        (_new_column, "ac_new_column"),
        (_dropped_column, "ae_reason"),
        (_no_columns, "emt-wp"),
        (_moved_export, "https://registers.esma.example/casps"),
    ],
)
def test_each_breakage_fails_on_its_own(
    live_check, feed_files, serve, capsys, breakage, message
):
    breakage(feed_files)
    serve(feed_files)
    assert live_check.main(RUN_DATE) == 1
    failures = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("FAIL")
    ]
    assert len(failures) == 1, failures
    assert message in failures[0]


def test_every_problem_is_reported_in_one_run(live_check, feed_files, serve, capsys):
    _unknown_kind(feed_files)
    _quarantine(feed_files)
    _no_casps(feed_files)
    serve(feed_files)
    assert live_check.main(RUN_DATE) == 1
    assert capsys.readouterr().out.count("FAIL: ") == 3


@pytest.mark.parametrize("name", ["latest.json", "changelog.jsonl", "feed.json"])
def test_missing_file_fails(live_check, feed_files, serve, capsys, name):
    serve(feed_files, missing={name})
    assert live_check.main(RUN_DATE) == 1
    out = capsys.readouterr().out
    assert "FAIL: " in out and name in out and "404" in out


def test_cached_copy_does_not_hide_a_missing_file(
    live_check, feed_files, serve, capsys
):
    serve(feed_files)
    assert live_check.main(RUN_DATE) == 0  # fills the on-disk cache
    serve(feed_files, missing={"latest.json"})
    assert live_check.main(RUN_DATE) == 1
    assert "latest.json" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("today", "oldest"),
    [
        # The observatory skips a Monday refresh when it fetched an export in
        # the five days before, so a Wednesday snapshot is still current.
        ("2026-12-22", "2026-12-16"),  # Tuesday, the scheduled run
        ("2026-12-23", "2026-12-16"),  # Wednesday
        ("2026-12-27", "2026-12-16"),  # Sunday
        ("2026-12-28", "2026-12-16"),  # Monday: this week's refresh is not due yet
        ("2026-12-29", "2026-12-23"),  # Tuesday again
    ],
)
def test_oldest_current_snapshot_follows_the_monday_refresh(live_check, today, oldest):
    assert live_check.oldest_current_snapshot(
        date.fromisoformat(today)
    ) == date.fromisoformat(oldest)


@pytest.mark.parametrize(
    ("snapshot_date", "status"),
    [
        ("2026-12-21", 0),  # Monday's refresh
        ("2026-12-22", 0),  # the Monday-evening slot, delivered after midnight
        ("2026-12-16", 0),  # recorded on Wednesday, so Monday recorded nothing
        ("2026-12-15", 1),  # Monday's refresh was due and is missing
        ("2026-12-14", 1),
    ],
)
def test_tuesday_run_against_the_refresh_window(
    live_check, feed_files, serve, snapshot_date, status
):
    feed_files["snapshot"]["snapshot_date"] = snapshot_date
    serve(feed_files)
    assert live_check.main(date(2026, 12, 22)) == status


@pytest.mark.parametrize(
    ("snapshot_date", "status"),
    [("2026-12-21", 0), ("2026-12-18", 0), ("2026-12-17", 1)],
)
def test_monday_run_waits_for_the_refresh_but_not_past_the_stale_flag(
    live_check, feed_files, serve, capsys, snapshot_date, status
):
    feed_files["snapshot"]["snapshot_date"] = snapshot_date
    serve(feed_files)
    assert live_check.main(date(2026, 12, 28)) == status
    assert ("stale" in capsys.readouterr().out) == bool(status)


def test_pinned_sources_cover_the_registers_the_tools_offer(live_check):
    from eu_reg_mcp import server

    assert set(live_check.SOURCES) == set(server.REGISTER_SLUGS) - {"all"}
    for source in live_check.SOURCES.values():
        assert source.url.startswith("https://www.esma.europa.eu/")
        assert len(source.columns) == len(set(source.columns)) > 10
