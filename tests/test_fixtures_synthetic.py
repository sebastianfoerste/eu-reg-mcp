"""Guards that keep the fixtures invented and self-consistent.

A row copied from the live register would still pass the other tests, so
these check the fixture data itself, in the version 1 and the version 2 record
format, and the search ranking benchmark's snapshot in tests/evals/.
"""

import json
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

FIXTURES = Path(__file__).parent / "fixtures"


def _load(suffix):
    snapshot = json.loads((FIXTURES / f"latest{suffix}.json").read_text("utf-8"))
    changelog = [
        json.loads(line)
        for line in (FIXTURES / f"changelog{suffix}.jsonl")
        .read_text("utf-8")
        .splitlines()
        if line.strip()
    ]
    return snapshot, changelog


SNAPSHOT, CHANGELOG = _load("")
SNAPSHOT_V2, CHANGELOG_V2 = _load("-v2")
ENTRIES = [entry for reg in SNAPSHOT["registers"] for entry in reg.get("entries", [])]
ENTRIES_V2 = [entry for reg in SNAPSHOT_V2["registers"] for entry in reg["entries"]]

RANKING = json.loads(
    (Path(__file__).parent / "evals" / "ranking_snapshot.json").read_text("utf-8")
)
RANKING_ENTRIES = [
    entry for reg in RANKING["registers"] for entry in reg.get("entries", [])
]

# Reserved for documentation and testing (RFC 2606, RFC 6761).
RESERVED_HOST_SUFFIXES = (".example", ".test", ".example.com")
URL_KEYS = ("source_url", "fetched_from")


def _lei_number(lei: str) -> int:
    """ISO 7064 MOD 97-10 as used by ISO 17442: letters count as 10 to 35."""
    return int("".join(str(int(char, 36)) for char in lei))


def _lei_check_digits_ok(lei: str) -> bool:
    return len(lei) == 20 and _lei_number(lei) % 97 == 1


def _host(url: str) -> str:
    # Register exports often hold bare domains such as WWW.EXAMPLE.EXAMPLE.
    return (urlsplit(url if "://" in url else f"//{url}").hostname or "").lower()


def test_lei_check_digit_helper_accepts_valid_check_digits():
    base = "529900EXAMPLELEI00"
    check = 98 - _lei_number(base + "00") % 97
    assert _lei_check_digits_ok(f"{base}{check:02d}")


def test_fixture_leis_are_marked_and_fail_the_check_digits():
    leis = [entry["lei"] for entry in ENTRIES if entry.get("lei")]
    assert leis
    for lei in leis:
        assert len(lei) == 20 and "EXAMPLE" in lei, lei
        assert not _lei_check_digits_ok(lei), lei


def test_fixture_urls_use_reserved_hosts():
    urls = [reg["source_url"] for reg in SNAPSHOT["registers"]]
    urls += [entry.get("wp_url", "") for entry in ENTRIES]
    urls += [record.get("wp_url", "") for record in CHANGELOG]
    for url in filter(None, urls):
        assert f".{_host(url)}".endswith(RESERVED_HOST_SUFFIXES), url


def test_ranking_leis_are_marked_and_fail_the_check_digits():
    leis = [entry["lei"] for entry in RANKING_ENTRIES if entry.get("lei")]
    assert len(leis) == len(RANKING_ENTRIES)
    for lei in leis:
        assert len(lei) == 20 and "EXAMPLE" in lei, lei
        assert not _lei_check_digits_ok(lei), lei


def test_ranking_urls_use_reserved_hosts():
    urls = [reg["source_url"] for reg in RANKING["registers"]]
    urls += [entry.get("wp_url", "") for entry in RANKING_ENTRIES]
    assert any(urls)
    for url in filter(None, urls):
        assert f".{_host(url)}".endswith(RESERVED_HOST_SUFFIXES), url


def test_no_change_is_dated_after_the_snapshot():
    snapshot_date = date.fromisoformat(SNAPSHOT["snapshot_date"])
    for record in CHANGELOG:
        assert date.fromisoformat(record["snapshot_date"]) <= snapshot_date, record


def test_added_entries_are_listed_and_removed_ones_are_not():
    listed = {entry["entry_id"] for entry in ENTRIES}
    last_change = {
        record["entry_id"]: record["change"]
        for record in CHANGELOG
        if record["change"] in {"added", "removed"}
    }
    assert set(last_change.values()) == {"added", "removed"}
    for entry_id, change in last_change.items():
        assert (entry_id in listed) == (change == "added"), (entry_id, change)


def test_v2_fixture_leis_are_marked_and_fail_the_check_digits():
    leis = {row["lei"] for row in [*ENTRIES_V2, *CHANGELOG_V2] if row.get("lei")}
    assert leis
    for lei in leis:
        assert len(lei) == 20 and "EXAMPLE" in lei, lei
        assert not _lei_check_digits_ok(lei), lei


def test_v2_fixture_urls_use_reserved_hosts():
    urls = [reg[key] for reg in SNAPSHOT_V2["registers"] for key in URL_KEYS]
    urls += [row["wp_url"] for row in [*ENTRIES_V2, *CHANGELOG_V2]]
    assert any(urls)
    for url in filter(None, urls):
        assert f".{_host(url)}".endswith(RESERVED_HOST_SUFFIXES), url


def test_v2_change_log_agrees_with_the_snapshot():
    dates = [record["snapshot_date"] for record in CHANGELOG_V2]
    assert dates == sorted(dates) and dates[-1] <= SNAPSHOT_V2["snapshot_date"]
    listed = {entry["entry_id"] for entry in ENTRIES_V2}
    last_change = {
        record["entry_id"]: record["change"]
        for record in CHANGELOG_V2
        if record["change"] != "baseline"
    }
    assert set(last_change.values()) == {"added", "changed", "removed", "restored"}
    for entry_id, change in last_change.items():
        assert (entry_id in listed) == (change != "removed"), (entry_id, change)


def test_v2_kinds_appear_only_in_v2_records():
    for record in [*CHANGELOG, *CHANGELOG_V2]:
        if record["change"] in {"missing", "restored"}:
            assert record["record_version"] == 2, record
