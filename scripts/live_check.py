"""Check the live observatory data the server reads, and fail on anything the
server does not handle. The weekly workflow runs it on Tuesdays.

Prints one FAIL line per problem and exits 1 when:

- a file cannot be loaded, or only a cached copy of it is available;
- the snapshot is undated, dated in the future, older than the last Monday
  refresh allows, or stale by the server's own threshold;
- a register is missing, unknown or was not fetched, its ESMA export has another
  URL or other columns than the ones pinned below, or `casps` or `other-wp`
  holds no entries;
- the change log is empty, or uses a change kind or a record version the server
  does not know;
- docs/feed.json reports a quarantined export.

An added ESMA column fails too, although the server reads none of them by name:
it is the first sign that ESMA changed the export. Compare the observatory's
source monitor and data dictionary, then update SOURCES.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any, NamedTuple

from eu_reg_mcp import data, register, server

FEED_URL = f"{data.OBSERVATORY_RAW}/docs/feed.json"
CHANGE_KINDS = set(server.CHANGE_TYPES) - {"all"}
MAX_RECORD_VERSION = 2
# Registers that are never empty: an answer without entries here means that the
# data is wrong, whatever the other checks say.
POSITIVE_CONTROLS = ("casps", "other-wp")
# The observatory refreshes on Mondays and records nothing when it fetched an
# export in the five days before (REFRESH_WINDOW_DAYS in its __main__.py).
REFRESH_WINDOW = timedelta(days=5)


class Source(NamedTuple):
    url: str
    columns: tuple[str, ...]


def _source(filename: str, columns: str) -> Source:
    base = "https://www.esma.europa.eu/sites/default/files/2024-12"
    return Source(f"{base}/{filename}", tuple(columns.split()))


_IDENTITY = (
    "ae_competentAuthority ae_homeMemberState ae_lei_name ae_lei ae_lei_cou_code"
)
# The five ESMA exports as the snapshot of 2026-12-21 describes them (`source_url`
# and `columns` per register).
SOURCES = {
    "other-wp": _source(
        "OTHER.csv",
        f"{_IDENTITY} ae_lei_name_casp ae_lei_casp ae_offerCode_cou ae_DTI_FFG "
        "ae_DTI wp_url wp_comments wp_lastupdate",
    ),
    "emt-wp": _source(
        "EMTWP.csv",
        f"{_IDENTITY} ae_commercial_name ae_address ae_website "
        "ac_authorisationNotificationDate ac_authorisationEndDate "
        "ae_exemption48_4 ae_exemption48_5 ae_authorisation_other_emt "
        "ae_DTI_FFG ae_DTI wp_url wp_authorisationNotificationDate "
        "wp_comments wp_lastupdate",
    ),
    "art-wp": _source(
        "ARTZZ.csv",
        f"{_IDENTITY} ae_commercial_name ae_address ae_website "
        "ac_authorisationNotificationDate ac_authorisationEndDate "
        "ae_credit_institution wp_url wp_authorisationNotificationDate "
        "wp_url_cou wp_comments wp_lastupdate",
    ),
    "casps": _source(
        "CASPS.csv",
        f"{_IDENTITY} ae_commercial_name ae_address ae_website "
        "ae_website_platform ac_authorisationNotificationDate "
        "ac_authorisationEndDate ac_serviceCode ac_serviceCode_cou ac_comments "
        "ac_lastupdate ac_legal_basis",
    ),
    "ncasp": _source(
        "NCASP.csv",
        f"{_IDENTITY} ae_commercial_name ae_website ae_infrigment ae_reason "
        "ae_decision_date ae_comments ae_lastupdate",
    ),
}


def load_feed() -> Any:
    try:
        return json.loads(data._get_with_retry(FEED_URL))
    except (OSError, ValueError) as error:
        raise data.DataError(f"could not load {FEED_URL}: {error}") from error


def load() -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    """The three files. A cached copy would hide a missing or moved file."""
    snapshot, changelog = data.load_snapshot(), data.load_changelog()
    warnings = data.fallback_warnings([data.SNAPSHOT_FILE, data.CHANGELOG_FILE])
    if warnings:
        raise data.DataError(" ".join(warnings))
    return snapshot, changelog, load_feed()


def oldest_current_snapshot(today: date) -> date:
    """The oldest snapshot date that the last due Monday refresh leaves in place.

    On a Monday the refresh may still be running, so it is due from Tuesday on.
    """
    last_monday = today - timedelta(days=(today.weekday() - 1) % 7 + 1)
    return last_monday - REFRESH_WINDOW


def freshness_problems(snapshot_date: Any, today: date) -> list[str]:
    try:
        recorded = date.fromisoformat(str(snapshot_date))
    except ValueError:
        return [f"the snapshot is undated (snapshot_date {snapshot_date!r})"]
    if recorded > today:
        return [f"the snapshot is dated {recorded}, after today ({today})"]
    oldest = oldest_current_snapshot(today)
    if recorded < oldest:
        return [
            f"the snapshot of {recorded} is {(today - recorded).days} days old: the "
            f"last Monday refresh would have replaced any snapshot before {oldest}"
        ]
    if register.data_freshness(snapshot_date, today)["stale"]:
        return [f"the snapshot of {recorded} is stale by the server's threshold"]
    return []


def source_problems(reg: dict[str, Any]) -> list[str]:
    """Differences between a register's export and the one pinned in SOURCES."""
    slug, pinned = reg["slug"], SOURCES[reg["slug"]]
    problems = []
    if reg.get("source_url") != pinned.url:
        problems.append(f"{slug} now comes from {reg.get('source_url')!r}")
    columns = reg.get("columns")
    if not isinstance(columns, list) or not columns:
        problems.append(f"{slug} does not list the columns of its export")
    elif set(columns) != set(pinned.columns):
        added = sorted(set(columns) - set(pinned.columns))
        gone = sorted(set(pinned.columns) - set(columns))
        problems.append(f"{slug} has other columns: new {added}, gone {gone}")
    return problems


def register_problems(snapshot: dict[str, Any]) -> list[str]:
    registers = {reg.get("slug"): reg for reg in snapshot["registers"]}
    problems = [f"unknown register {slug}" for slug in registers if slug not in SOURCES]
    for slug in SOURCES:
        reg = registers.get(slug)
        if reg is None:
            problems.append(f"{slug} is missing from the snapshot")
        elif reg.get("fetched") is not True:
            error = reg.get("fetch_error") or "no fetch_error given"
            problems.append(f"{slug} was not fetched: {error}")
        else:
            problems += source_problems(reg)
            if slug in POSITIVE_CONTROLS and not reg.get("entries"):
                problems.append(f"{slug} holds no entries")
    return problems


def _known_version(version: Any) -> bool:
    return type(version) is int and 1 <= version <= MAX_RECORD_VERSION


def changelog_problems(changelog: list[dict[str, Any]]) -> list[str]:
    if not changelog:  # it holds at least the baseline records
        return ["the change log holds no records"]
    kinds = Counter(
        record["change"] for record in changelog if record["change"] not in CHANGE_KINDS
    )
    # Records up to 2026-10-12 carry no record_version: version 1.
    versions = [record.get("record_version", 1) for record in changelog]
    unknown = Counter(repr(v) for v in versions if not _known_version(v))
    return [
        f"{count} change log records have the unknown change kind {kind!r}"
        for kind, count in sorted(kinds.items())
    ] + [
        f"{count} change log records have the unknown record_version {version}"
        for version, count in sorted(unknown.items())
    ]


def feed_problems(feed: Any) -> list[str]:
    if not isinstance(feed, dict) or "quarantine" not in feed:
        return ["docs/feed.json does not say whether an export is in quarantine"]
    if feed["quarantine"] is not None:
        return [
            "docs/feed.json reports an export in quarantine: "
            + json.dumps(feed["quarantine"], ensure_ascii=False)
        ]
    return []


def newest_counts(snapshot_date: Any, changelog: list[dict[str, Any]]) -> str:
    counts = Counter(
        record["change"]
        for record in changelog
        if record.get("snapshot_date") == snapshot_date
    )
    return ", ".join(f"{kind} {n}" for kind, n in sorted(counts.items())) or "none"


def main(today: date | None = None) -> int:
    today = today or datetime.now(UTC).date()
    try:
        snapshot, changelog, feed = load()
    except data.DataError as error:
        print(f"FAIL: {error}")
        return 1
    summary = register.summarize(snapshot, today)
    fetched = [r for r in summary["registers"] if r["fetched"]]
    print(
        f"snapshot {summary['snapshot_date']} "
        f"(age {summary['data_age_days']} days), "
        f"{len(fetched)}/{len(summary['registers'])} registers fetched, "
        f"{sum(r['entries'] for r in fetched)} entries, "
        f"{len(changelog)} changelog records"
    )
    print(
        f"changes in the {summary['snapshot_date']} snapshot: "
        + newest_counts(summary["snapshot_date"], changelog)
    )
    problems = [
        *freshness_problems(snapshot.get("snapshot_date"), today),
        *register_problems(snapshot),
        *changelog_problems(changelog),
        *feed_problems(feed),
    ]
    for problem in problems:
        print(f"FAIL: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
