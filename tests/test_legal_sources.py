"""`eu-reg://about` lists verified, static identifiers of the instruments."""

import json
import re
from datetime import date

import anyio
import pytest
from mcp_client import connect

from eu_reg_mcp import data, server, sources

CELEX = re.compile(r"^[0-9]{5}[A-Z]{1,2}[0-9]{4}$")


def _about():
    async def run():
        async with connect(__import__("eu_reg_mcp.server").server.mcp) as client:
            result = await client.read_resource("eu-reg://about")
            return json.loads(result["contents"][0]["text"])

    return anyio.run(run)


def test_about_lists_verified_legal_sources():
    about = _about()
    listed = about["legal_sources"]
    assert listed == list(sources.LEGAL_SOURCES)
    instruments = " ".join(entry["instrument"] for entry in listed)
    for name in ("2023/1114", "2024/1689", "2026/1744"):
        assert name in instruments
    for entry in listed:
        assert entry["eli"].startswith("http://data.europa.eu/eli/")
        assert CELEX.fullmatch(entry["celex"]), entry["celex"]
        assert entry["provisions"] and entry["instrument"]
        assert date.fromisoformat(entry["verified_on"]) <= date.today()
        if "consolidated_eli" in entry:
            assert entry["consolidated_eli"].startswith("http://data.europa.eu/eli/")


def test_legal_sources_are_static_data_not_outbound_hosts():
    about = _about()
    # The identifiers are documentation; the server still fetches only
    # observatory data.
    assert about["outbound_hosts"] == ["raw.githubusercontent.com"]
    assert "data.europa.eu" not in about["outbound_hosts"]
    assert "eur-lex" not in json.dumps(about["data_sources"])


def test_consolidated_eli_pins_a_date():
    by_celex = {entry["celex"]: entry for entry in sources.LEGAL_SOURCES}
    ai_act = by_celex["32024R1689"]
    assert ai_act["consolidated_eli"].endswith("/2024/1689/2026-07-27")
    assert "consolidated_eli" not in by_celex["32026R1744"]


@pytest.mark.parametrize("entry", sources.LEGAL_SOURCES, ids=lambda e: e["celex"])
def test_find_returns_the_listed_entry_unchanged(entry):
    number = "/".join(entry["eli"].split("/")[-3:-1])
    identifiers = [
        entry["celex"],
        entry["eli"],
        number,
        f"(EU) {number}",
        f" Regulation (EU) {number} ",
    ]
    if "consolidated_eli" in entry:
        identifiers.append(entry["consolidated_eli"])
    for identifier in identifiers:
        found = sources.find(identifier)
        assert found == entry, identifier
        assert found is not entry  # a caller cannot change the list


@pytest.mark.parametrize(
    "identifier",
    ["", "2023/111", "2023/11140", "Directive (EU) 2023/1114", "MiCAR", "32022R2554"],
)
def test_find_does_not_guess(identifier):
    assert sources.find(identifier) is None


def test_cli_source_is_offline(monkeypatch, capsys):
    def no_network(url):
        raise AssertionError(f"fetched {url}")

    monkeypatch.setattr(data, "_get", no_network)
    server.main(["source", "2024/1689"])
    out = json.loads(capsys.readouterr().out)
    assert out == next(e for e in sources.LEGAL_SOURCES if e["celex"] == "32024R1689")

    with pytest.raises(SystemExit) as exit_info:
        server.main(["source", "2022/2554"])
    message = str(exit_info.value)  # printed to stderr, with exit status 1
    assert "'2022/2554' is not among the identifiers" in message
    assert "nothing was looked up online" in message
