"""Every change kind the observatory writes, records without a field diff, and
change counts per snapshot, on fixtures in the record version 2 format."""

import json
from datetime import date
from pathlib import Path

import anyio
import jsonschema
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from eu_reg_mcp import data, register, server
from eu_reg_mcp.register import FIELD_DIFF_NOTE, recent_changes

FIXTURES = Path(__file__).parent / "fixtures"

SNAPSHOT = json.loads((FIXTURES / "latest-v2.json").read_text(encoding="utf-8"))
CHANGELOG = [
    json.loads(line)
    for line in (FIXTURES / "changelog-v2.jsonl").read_text("utf-8").splitlines()
    if line.strip()
]
KINDS = {"added", "changed", "removed", "missing", "restored", "baseline"}


@pytest.fixture
def offline_data(monkeypatch):
    monkeypatch.setattr(data, "load_snapshot", lambda: SNAPSHOT)
    monkeypatch.setattr(data, "load_changelog", lambda: CHANGELOG)


def call(arguments):
    async def run():
        async with create_connected_server_and_client_session(server.mcp) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            name = "micar_register_changes"
            return tools[name], await client.call_tool(name, arguments)

    return anyio.run(run)


def test_fixture_and_tool_cover_every_kind():
    assert {record["change"] for record in CHANGELOG} == KINDS
    assert set(server.CHANGE_TYPES) == KINDS | {"all"}


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_every_kind_can_be_requested(offline_data, kind):
    tool, result = call({"change_type": kind})
    assert result.isError is False, result.content[0].text
    jsonschema.validate(result.structuredContent, tool.outputSchema)
    body = result.structuredContent
    expected = [record for record in CHANGELOG if record["change"] == kind]
    assert body["total_changes"] == len(expected) > 0
    assert {record["change"] for record in body["changes"]} == {kind}


def test_docs_define_every_kind():
    documented = (Path(__file__).parents[1] / "docs" / "tools.md").read_text("utf-8")
    for kind in KINDS:
        assert f"| `{kind}` |" in documented, kind


@pytest.mark.parametrize("kind", ["restored", "baseline"])
def test_cli_accepts_the_new_kinds(offline_data, capsys, kind):
    server.main(["changes", "--type", kind])
    out = json.loads(capsys.readouterr().out)
    assert out["total_changes"] > 0
    assert {record["change"] for record in out["changes"]} == {kind}


def test_baseline_records_are_left_out_unless_requested():
    kinds = {record["change"] for record in recent_changes(CHANGELOG)["changes"]}
    assert kinds == KINDS - {"baseline"}
    dates = [
        record["snapshot_date"]
        for record in recent_changes(CHANGELOG, change_type="baseline")["changes"]
    ]
    assert dates == ["2026-10-19", "2026-07-07"]


def test_baseline_records_carry_no_still_listed():
    # Their entry_id is "-": they describe a register, so "not listed" would
    # be a statement about an entry that does not exist.
    result = recent_changes(CHANGELOG, change_type="baseline", snapshot=SNAPSHOT)
    assert result["changes"]
    assert all("still_listed" not in record for record in result["changes"])


def test_restored_entry_is_listed_and_removed_entry_is_not():
    def listed(kind):
        result = recent_changes(CHANGELOG, change_type=kind, snapshot=SNAPSHOT)
        return {r["entry_id"]: r["still_listed"] for r in result["changes"]}

    assert listed("restored") == {"a5": True}
    assert listed("removed") == {"a6": False, "a7": False}


def test_notice_defines_every_kind_that_needs_it():
    notice = recent_changes(CHANGELOG)["notice"]
    assert notice.startswith(register.NOTICE)
    for kind in ("missing", "removed", "added", "restored", "baseline"):
        assert f"'{kind}'" in notice, kind
    assert "does not state why a row disappeared" in notice
    # Before record version 2, one export without the row was enough.
    assert "in records up to 2026-10-12, from one export" in notice
    assert "in records up to 2026-10-12, this includes rows coming back" in notice


def test_field_diff_flag_on_v1_and_v2_changed_records():
    changed = recent_changes(CHANGELOG, change_type="changed")["changes"]
    flags = {
        (record["snapshot_date"], record.get("record_version", 1)): record[
            "field_diff_available"
        ]
        for record in changed
    }
    assert flags == {
        ("2026-10-12", 1): False,  # version 1 records never carry a diff
        ("2026-10-19", 2): False,  # previous snapshot had no field column
        ("2026-11-09", 2): True,
    }


def test_field_diff_flag_is_only_on_changed_records():
    for record in recent_changes(CHANGELOG)["changes"]:
        assert ("field_diff_available" in record) == (record["change"] == "changed")


def test_field_diff_note_only_when_a_record_on_the_page_lacks_the_diff():
    assert recent_changes(CHANGELOG)["field_diff_note"] == FIELD_DIFF_NOTE
    newest = recent_changes(CHANGELOG, since=date(2026, 11, 1))
    assert newest["changes"] and "field_diff_note" not in newest
    first_page = recent_changes(CHANGELOG, change_type="changed", limit=1)
    assert first_page["changes"][0]["field_diff_available"] is True
    assert "field_diff_note" not in first_page


@pytest.mark.parametrize("day", ["2026-10-26", "2027-01-04", None])
def test_field_diff_note_gives_no_reason_for_later_records(day):
    # A blank column added by ESMA marks every row as changed and names no field.
    # The previous snapshot then does hold the field column.
    record = {**CHANGELOG[3], "snapshot_date": day}
    assert record["change"] == "changed" and record["changed_fields"] == []
    result = recent_changes([record])
    assert result["changes"][0]["field_diff_available"] is False
    assert "field_diff_note" not in result


def test_records_are_copied_before_they_are_labelled():
    before = json.dumps(CHANGELOG)
    recent_changes(CHANGELOG, snapshot=SNAPSHOT)
    assert json.dumps(CHANGELOG) == before


def test_counts_by_snapshot_are_newest_first_and_cover_every_page():
    result = recent_changes(CHANGELOG, limit=1)
    assert result["counts_by_snapshot"] == [
        {"snapshot_date": "2026-11-09", "counts": {"added": 1, "changed": 1}},
        {"snapshot_date": "2026-11-02", "counts": {"removed": 1, "restored": 1}},
        {"snapshot_date": "2026-10-19", "counts": {"changed": 1, "missing": 2}},
        {"snapshot_date": "2026-10-12", "counts": {"changed": 1, "removed": 1}},
    ]
    total = sum(
        count
        for row in result["counts_by_snapshot"]
        for count in row["counts"].values()
    )
    assert total == result["total_changes"] == 9


def test_counts_by_snapshot_follow_the_filters():
    result = recent_changes(CHANGELOG, entry_id="a5")
    assert result["counts_by_snapshot"] == [
        {"snapshot_date": "2026-11-02", "counts": {"restored": 1}},
        {"snapshot_date": "2026-10-19", "counts": {"missing": 1}},
    ]
    assert recent_changes(CHANGELOG, entry_id="none")["counts_by_snapshot"] == []


@pytest.mark.parametrize("undated", [{}, {"snapshot_date": None}])
def test_record_without_a_snapshot_date(undated):
    record = {k: v for k, v in CHANGELOG[-1].items() if k != "snapshot_date"}
    log = [*CHANGELOG, {**record, **undated}]
    counts = recent_changes(log)["counts_by_snapshot"]
    assert counts[0]["snapshot_date"] == "2026-11-09"
    assert counts[-1] == {"snapshot_date": None, "counts": {"added": 1}}
    # It cannot be placed in a date range, so neither bound matches it.
    dated = recent_changes(CHANGELOG)["total_changes"]
    assert recent_changes(log, until=date(2026, 12, 31))["total_changes"] == dated
    assert recent_changes(log, since=date(2026, 1, 1))["total_changes"] == dated


def test_labels_and_counts_reach_the_client(offline_data):
    tool, result = call({"until": "2026-10-19"})
    body = result.structuredContent
    jsonschema.validate(body, tool.outputSchema)
    assert json.loads(result.content[0].text) == body
    assert body["field_diff_note"] == FIELD_DIFF_NOTE
    assert body["counts_by_snapshot"][0]["counts"] == {"changed": 1, "missing": 2}
    flags = [r.get("field_diff_available") for r in body["changes"]]
    assert flags == [None, None, False, None, False]
    assert list(body)[-1] == "notice"

    _, newest = call({"since": "2026-11-09"})
    assert "field_diff_note" not in newest.structuredContent
    changed = newest.structuredContent["changes"][1]
    assert changed["field_diff_available"] is True
    assert changed["changed_fields"][0]["field"] == "wp_lastupdate"
