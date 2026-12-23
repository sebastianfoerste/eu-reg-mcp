"""A search that finds nothing says why: the register was empty, the snapshot
holds no data for it, or it was searched without a match."""

import copy
import json
from pathlib import Path

import anyio
import jsonschema
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from eu_reg_mcp import data, server
from eu_reg_mcp.models import Miss
from eu_reg_mcp.register import NCASP_NOTE, search_entries

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOT = json.loads((FIXTURES / "latest-v2.json").read_text(encoding="utf-8"))
EXTRAS = {"searched_registers", "miss", "contributing_authorities", "ncasp_note"}
AUTHORITIES = [
    {"authority": "CONSOB", "entries": 2},
    {"authority": "FSMA", "entries": 1},
]


def unfetched(*slugs, error="HTTP Error 403: Forbidden", keep_entries=False):
    snapshot = copy.deepcopy(SNAPSHOT)
    for reg in snapshot["registers"]:
        if reg["slug"] in slugs:
            reg["fetched"], reg["fetch_error"] = False, error
            if not keep_entries:
                reg["entries"] = []
    return snapshot


def test_empty_register():
    result = search_entries(SNAPSHOT, "example", register="art-wp")
    assert result["total_matches"] == 0
    assert result["searched_registers"] == [
        {"register": "art-wp", "fetched": True, "entries": 0}
    ]
    assert result["miss"]["kind"] == "register_empty"
    assert "art-wp" in result["miss"]["detail"]
    assert "contributing_authorities" not in result and "ncasp_note" not in result


def test_no_match_names_every_register_searched():
    result = search_entries(SNAPSHOT, "nobody by this name")
    assert result["searched_registers"] == [
        {"register": "other-wp", "fetched": True, "entries": 2},
        {"register": "emt-wp", "fetched": True, "entries": 1},
        {"register": "art-wp", "fetched": True, "entries": 0},
        {"register": "casps", "fetched": True, "entries": 1},
        {"register": "ncasp", "fetched": True, "entries": 3},
    ]
    assert result["miss"]["kind"] == "no_match_in_snapshot"
    for slug in ("other-wp", "emt-wp", "art-wp", "casps", "ncasp"):
        assert slug in result["miss"]["detail"]
    # ncasp was among them, so its limits are stated here too.
    assert result["contributing_authorities"] == AUTHORITIES
    assert result["ncasp_note"] == NCASP_NOTE


@pytest.mark.parametrize("member_state", ["", "FR"])
def test_no_match_says_which_fields_were_compared(member_state):
    # The search does not read commercial names, so a miss must not deny that a
    # row carries the name.
    snapshot = copy.deepcopy(SNAPSHOT)
    casps = next(r for r in snapshot["registers"] if r["slug"] == "casps")
    casps["entries"][0]["commercial_name"] = "Example Trading Name"
    result = search_entries(
        snapshot, "example trading", register="casps", member_state=member_state
    )
    assert result["total_matches"] == 0
    assert "matched the query by entity name or LEI" in result["miss"]["detail"]
    assert "Commercial names and websites are not searched." in result["miss"]["detail"]


def test_no_match_with_a_member_state_filter_says_so():
    result = search_entries(
        SNAPSHOT, "example issuer", register="other-wp", member_state="fr"
    )
    assert result["miss"]["kind"] == "no_match_in_snapshot"
    assert "member_state FR" in result["miss"]["detail"]
    assert "matched the query" in result["miss"]["detail"]
    # entries counts the register; the filter's share is given beside it.
    assert result["searched_registers"] == [
        {
            "register": "other-wp",
            "fetched": True,
            "entries": 2,
            "entries_in_member_state": 1,
        }
    ]


@pytest.mark.parametrize("query", ["example", ""])
def test_no_entry_in_the_member_state_at_all(query):
    result = search_entries(SNAPSHOT, query, register="casps", member_state="MT")
    assert result["miss"]["kind"] == "no_match_in_snapshot"
    assert "member_state MT" in result["miss"]["detail"]
    assert "matched the query" not in result["miss"]["detail"]
    assert result["searched_registers"][0]["entries_in_member_state"] == 0


def test_empty_register_stays_empty_under_a_member_state_filter():
    result = search_entries(SNAPSHOT, "", register="art-wp", member_state="DE")
    assert result["miss"]["kind"] == "register_empty"


def test_register_not_fetched_carries_the_fetch_error():
    result = search_entries(unfetched("casps"), "casp one", register="casps")
    assert result["searched_registers"] == [
        {
            "register": "casps",
            "fetched": False,
            "entries": 0,
            "fetch_error": "HTTP Error 403: Forbidden",
        }
    ]
    assert result["miss"]["kind"] == "register_not_fetched"
    assert result["miss"]["fetch_error"] == "casps: HTTP Error 403: Forbidden"
    assert "does not cover" in result["miss"]["detail"]


def test_a_failed_fetch_outranks_the_other_misses():
    result = search_entries(unfetched("casps", "ncasp"), "casp one")
    assert result["miss"]["kind"] == "register_not_fetched"
    detail = result["miss"]["detail"]
    assert "casps, ncasp" in detail
    # The registers that were read did not match, which the answer also says.
    assert "other-wp, emt-wp, art-wp" in detail
    assert result["miss"]["fetch_error"].count("403") == 2
    # Without the ncasp rows there are no contributing authorities to name.
    assert "contributing_authorities" not in result and "ncasp_note" not in result


def test_a_match_does_not_hide_a_failed_fetch():
    result = search_entries(unfetched("casps"), "example issuer")
    assert result["total_matches"] == 1
    fetched = {r["register"]: r["fetched"] for r in result["searched_registers"]}
    assert fetched["casps"] is False and fetched["other-wp"] is True
    assert "miss" not in result


def test_rows_of_an_unfetched_register_are_neither_searched_nor_counted():
    snapshot = unfetched("casps", keep_entries=True)
    result = search_entries(snapshot, "casp one", register="casps")
    assert result["total_matches"] == 0
    assert result["searched_registers"][0]["entries"] == 0
    assert result["miss"]["kind"] == "register_not_fetched"


def test_truthy_fetched_is_read_the_same_way_everywhere():
    snapshot = copy.deepcopy(SNAPSHOT)
    for reg in snapshot["registers"]:
        reg["fetched"] = 1
    result = search_entries(snapshot, "casp one", register="casps")
    assert result["total_matches"] == 1
    assert result["searched_registers"][0]["fetched"] is True


def test_register_absent_from_the_snapshot_is_not_fetched():
    snapshot = {**SNAPSHOT, "registers": SNAPSHOT["registers"][:1]}
    result = search_entries(snapshot, "example", register="ncasp")
    assert result["searched_registers"] == [
        {"register": "ncasp", "fetched": False, "entries": 0}
    ]
    assert result["miss"]["kind"] == "register_not_fetched"
    assert "fetch_error" not in result["miss"]


def test_snapshot_without_registers_is_not_an_empty_register():
    result = search_entries({"snapshot_date": "2026-11-09", "registers": []}, "x")
    assert result["searched_registers"] == []
    assert result["miss"]["kind"] == "register_not_fetched"


def test_named_register_with_matches_lists_what_was_searched():
    result = search_entries(SNAPSHOT, "flagged", register="ncasp")
    assert result["total_matches"] == 3
    assert "miss" not in result
    assert result["searched_registers"][0]["entries"] == 3
    assert result["contributing_authorities"] == AUTHORITIES
    assert result["ncasp_note"] == NCASP_NOTE


def test_contributing_authorities_ignore_the_member_state_filter():
    result = search_entries(SNAPSHOT, "flagged", register="ncasp", member_state="BE")
    assert result["total_matches"] == 1
    assert result["contributing_authorities"] == AUTHORITIES


def test_docs_define_every_kind_of_miss():
    documented = (Path(__file__).parents[1] / "docs" / "tools.md").read_text("utf-8")
    for kind in Miss.model_fields["kind"].annotation.__args__:
        assert f"| `{kind}` |" in documented, kind


def test_plain_match_over_all_registers_stays_as_it_was():
    assert not EXTRAS & search_entries(SNAPSHOT, "example issuer").keys()


def test_page_past_the_last_match_is_not_a_miss():
    result = search_entries(SNAPSHOT, "example", offset=25)
    assert result["total_matches"] > 0 and result["results"] == []
    assert "miss" not in result


def test_ncasp_note_follows_art_110_micar():
    # Art. 110(1) MiCAR: "a non-exhaustive register of entities that provide
    # crypto-asset services in violation of Article 59 or 61" (OJ L 150,
    # 9.6.2023, p. 40).
    assert "non-exhaustive register of entities that provide" in NCASP_NOTE
    assert "in violation of Article 59 or 61 MiCAR" in NCASP_NOTE
    assert "Article 110 MiCAR" in NCASP_NOTE
    # Art. 110(4): the register also covers cases that ESMA identified on its own
    # initiative, so the note must not say that authorities reported every entry.
    assert "only" not in NCASP_NOTE


def test_no_miss_text_states_a_legal_status():
    answers = [
        search_entries(SNAPSHOT, "nobody"),
        search_entries(SNAPSHOT, "nobody", member_state="DE"),
        search_entries(SNAPSHOT, "", register="casps", member_state="MT"),
        search_entries(SNAPSHOT, "nobody", register="art-wp"),
        search_entries(unfetched("casps"), "nobody"),
    ]
    for answer in answers:
        text = answer["miss"]["detail"].lower()
        for word in ("authorised", "compliant", "licen", "legal", "unlisted"):
            assert word not in text, text


@pytest.mark.parametrize(
    ("snapshot", "arguments", "kind"),
    [
        (SNAPSHOT, {"query": "x", "register_slug": "art-wp"}, "register_empty"),
        (SNAPSHOT, {"query": "nobody"}, "no_match_in_snapshot"),
        (SNAPSHOT, {"query": "", "member_state": "MT"}, "no_match_in_snapshot"),
        (unfetched("casps"), {"query": "casp one"}, "register_not_fetched"),
        (SNAPSHOT, {"query": "flagged", "register_slug": "ncasp"}, None),
        (SNAPSHOT, {"query": "example issuer"}, None),
    ],
)
def test_empty_answers_over_mcp(monkeypatch, snapshot, arguments, kind):
    monkeypatch.setattr(data, "load_snapshot", lambda: snapshot)

    async def run():
        async with create_connected_server_and_client_session(server.mcp) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            result = await client.call_tool("search_micar_register", arguments)
            return tools["search_micar_register"], result

    tool, result = anyio.run(run)
    assert result.isError is False
    body = result.structuredContent
    jsonschema.validate(body, tool.outputSchema)
    assert json.loads(result.content[0].text) == body
    assert body.get("miss", {}).get("kind") == kind
    # Optional keys are left out when unset, never sent as null.
    assert all(body[key] is not None for key in EXTRAS & body.keys())
    assert list(body)[-1] == "notice"


def test_cli_search_prints_the_miss(monkeypatch, capsys):
    monkeypatch.setattr(data, "load_snapshot", lambda: SNAPSHOT)
    server.main(["search", "example", "--register", "art-wp"])
    out = json.loads(capsys.readouterr().out)
    assert out["miss"]["kind"] == "register_empty"
    assert out["searched_registers"][0]["register"] == "art-wp"
