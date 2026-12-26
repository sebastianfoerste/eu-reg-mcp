# Tools reference

Release notes and breaking error-handling changes in 0.2.0 are in [CHANGELOG.md](../CHANGELOG.md); to run the latest commit on `main` before a release, use `uvx --from git+https://github.com/sebastianfoerste/eu-reg-mcp eu-reg-mcp`.

| Tool | What it does | Needs |
| --- | --- | --- |
| `search_micar_register` | Look up an entity by name or LEI in the ESMA interim MiCAR register: white papers (Titles II–IV), authorised CASPs, non-compliant entities | — |
| `micar_register_summary` | Current register totals and white paper format coverage | — |
| `micar_register_changes` | Register movement: new filings, changed entries, entries missing, removed or listed again | — |
| `lint_micar_whitepaper` | Deterministic Annex I–III lint of a draft white paper: cited candidate findings | `lint` extra |
| `classify_eu_ai_act_system` | EU AI Act risk-tier classification with pinpoint Art. 5 / Annex III / GPAI citations | `classify` extra |

## Parameters

- `search_micar_register(query, register_slug="all", member_state="", offset=0)`: `query` is a case- and accent-insensitive entity-name substring or an exact LEI; `register_slug` is one of `all | other-wp | emt-wp | art-wp | casps | ncasp`; `member_state` is an optional two-letter country code (DE, IE, MT, …; GR for Greece, as ESMA's files write it): anything else, such as a country name, is an `invalid_input` error rather than an empty answer, and entries whose published `member_state` is an English country name (the live register writes CYPRUS and FRANCE for two white papers) are matched by their code while the value is shown as published; `offset` skips that many matches (0 or more; a negative value is `invalid_input`; results come 25 at a time; `truncated` says whether more follow and `next_offset` gives the next page, `null` on the last). Results are ranked, and each carries `match`: a `score` and its `basis` (`exact_lei` and `exact_name` 1.0, `name_without_legal_form` 0.95, `name_prefix_words` 0.9, `whole_words` 0.85, `name_prefix` 0.8, `word_start` 0.7, `substring` 0.6; equal scores keep register order). The score describes how the query string matched the name or LEI, nothing about the entity. When nothing matches, `similar_names` lists up to five names spelt similarly to the query (`similarity` ≥ 0.8, a `difflib` ratio after dropping legal-form suffixes such as GmbH or Ltd), each labelled `"not a match"`; LEI-shaped queries get none. An answer without a match, or with a `register_slug`, also says what the search covered (see [Empty answers](#empty-answers)).
- `micar_register_summary()`: no parameters.
- `micar_register_changes(limit=50, change_type="all", since=None, until=None, register_slug="all", member_state="", entity="", entry_id="", lei="", offset=0)`: newest first. `change_type` is `all | added | changed | removed | missing | restored | baseline` (see [Change kinds](#change-kinds)); `all` leaves out `baseline` records, which are returned only when asked for. `since` and `until` are snapshot dates (`YYYY-MM-DD`, inclusive); `entity` is a case- and accent-insensitive name substring; `lei` is an exact LEI. Only change records from the 2026-10-19 snapshot on carry an `lei` field (with `record_version`, `row_key`, `changed_fields` and others, passed through as published), so an LEI filter cannot find older changes; use `entry_id` for those. `limit` is 1 to 200 (larger values are capped at 200; 0 or less is `invalid_input`); page with `offset` (0 or more) and `next_offset`; `member_state` is validated and matched as in search. The CLI mirrors these as `changes --type --since --until --register --member-state --entity --entry-id --lei --offset` (default `--limit` is now 50, as in the tool).
- `lint_micar_whitepaper(whitepaper_json)`: a draft white paper as a JSON string.
- `classify_eu_ai_act_system(profile_json="")`: a SystemProfile as JSON. An empty string returns the SystemProfile JSON schema in `profile_json_schema` (every field with its type and allowed values; unknown fields are rejected), the classifier's schema payload in `profile_schema` (the allowed roles, Annex I sections, Annex III areas, prohibited-practice codes and excluded-use flags, plus the artifact names, dossier schema and review posture), a synthetic `example_profile` (a bank deploying a credit scoring model, Annex III point 5(b)) and a `hint` naming the required fields. With eu-ai-act-classifier 0.4.0 and 0.5.0, `example_profile` returns `high_risk` with the disposition `requires_review`: it does not set `deployer_public_authority`, and `open_questions` asks whether the deployer is, or acts on behalf of, a public authority or Union institution, body, office or agency (Art. 49(3) AIA). A profile the classifier rejects, invalid JSON and JSON that is not an object return an `invalid_input` error (see [Typed output and errors](#typed-output-and-errors)) whose `hint` points to the empty-string call; for a rejected profile, `error` names the failing fields and `validation_errors` lists each one with its `field`, `message` and `type`. From eu-ai-act-classifier 0.4.0, `roles` must hold at least one role, so `"roles": []` is rejected this way (`field` `roles`, `type` `too_short`); 0.2.2 accepted it and, for the CV-screening profile under [Sample lint and classify output](#sample-lint-and-classify-output), returned `high_risk` with no obligations. A profile that leaves `roles` out still gets `["provider"]`. `validation_errors` holds at most 20 entries, each `message` and `field` cut at 300 characters (an enum message lists every allowed value, each invalid list item is its own entry, and an unknown key is its own field name); when more fields failed, `validation_errors_omitted` gives the number left out, and `error` still names them all, up to 2,000 characters. Earlier releases (0.1.0 to 0.1.2) returned no `profile_json_schema`, `example_profile` or `validation_errors`; those fields were added in 0.2.0 (see [CHANGELOG.md](../CHANGELOG.md)).

## Empty answers

A search that finds nothing says why. When `total_matches` is 0, `miss` holds a `kind` and a `detail` sentence:

| `miss.kind` | When |
| --- | --- |
| `register_empty` | Every register searched holds no entries in this snapshot, as `art-wp` does in the snapshot of 2026-12-21 |
| `no_match_in_snapshot` | The registers were searched and no entry matched the query, or none has the `member_state` asked for; `detail` names the registers and the member state. The search compares entity names and LEIs only, so a firm listed under its company name is not found by a different commercial name |
| `register_not_fetched` | The snapshot holds no data for at least one of the registers, so the answer does not cover it. This kind takes precedence over the other two. `fetch_error` gives the observatory's error where it recorded one |

`searched_registers` lists each register the search covered with `fetched` and `entries`, the number of its entries in the snapshot before the `member_state` filter; with a `member_state`, `entries_in_member_state` gives the number after it. It is present when nothing matched, when a `register_slug` was given and, with or without a match, when a register was not fetched. If `ncasp` is among the registers searched, `contributing_authorities` lists the authorities its entries come from, with the number of entries each contributed (counted in the snapshot, before any filter), and `ncasp_note` says what the register is and what an entity's absence from it does not say. A search over all registers that finds an entry carries none of these fields. They describe the snapshot and say nothing about the legal status of any entity.

## Change kinds

The kinds are the observatory's; its [data dictionary](https://github.com/sebastianfoerste/micar-register-observatory/blob/main/docs/data-dictionary.md#change-kinds) defines them.

| `change` | Meaning |
| --- | --- |
| `added` | A row the previous export did not list. In records up to 2026-10-12 this includes rows coming back |
| `changed` | A row whose content differs from the previous export |
| `missing` | A row absent from one export for the first time. Provisional: it is recorded as `removed` only if the next export also lacks it, so it is not a removal |
| `removed` | A row absent from two consecutive exports; in records up to 2026-10-12, from one export |
| `restored` | A row listed again after it was `missing` or `removed` |
| `baseline` | The first observation of a register. `detail` gives the number of rows, `entry_id` is `-` and `still_listed` is left out, because the record names no entry |

The export does not state why a row disappeared, and the `notice` of every change answer says so.

`counts_by_snapshot` counts the records that match the filters, over all pages, per snapshot date and change kind, newest date first; `since` and `until` narrow it. A record without a `snapshot_date` is counted last, under `null`, and matches neither `since` nor `until`.

Each `changed` record carries `field_diff_available`: `true` when `changed_fields` names the ESMA columns that differ, with their old and new values, and `false` when the record says only that the row changed. In the live change log every `changed` record up to the 2026-10-19 snapshot is of the second kind, among them the 367 of 2026-10-19, and every later one names its fields (checked on 2026-12-22). When the page holds a record of the second kind dated 2026-10-19 or earlier, `field_diff_note` gives the reason. It does not apply to a later one, whose previous snapshot does hold the field column.

## Install

`eu-reg-mcp` is published on [PyPI](https://pypi.org/project/eu-reg-mcp/) and needs Python 3.13 or newer. The `lint` and `classify` extras add [micar-whitepaper-linter](https://pypi.org/project/micar-whitepaper-linter/) and [eu-ai-act-classifier](https://pypi.org/project/eu-ai-act-classifier/), also from PyPI.

With [uv](https://docs.astral.sh/uv/), `uvx` runs the server without a separate install step and downloads a compatible Python if none is installed:

```bash
uvx eu-reg-mcp                                      # the three register tools
uvx --python 3.13 --from 'eu-reg-mcp[lint,classify]' eu-reg-mcp   # all five tools; the extras need Python 3.13+
```

For one extra, name only that one: `'eu-reg-mcp[lint]'` or `'eu-reg-mcp[classify]'`. In an MCP client's JSON config, the second command is `"command": "uvx"` with `"args": ["--python", "3.13", "--from", "eu-reg-mcp[lint,classify]", "eu-reg-mcp"]`.

With pip, install into a virtual environment:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install 'eu-reg-mcp[lint,classify]'   # or, without the extras: pip install eu-reg-mcp
eu-reg-mcp                                # starts the server over stdio
```

`uv pip install` works the same way inside the environment. An MCP client can start the server by full path without activating the environment: `/path/to/.venv/bin/eu-reg-mcp` (on Windows, `.venv\Scripts\eu-reg-mcp.exe`), e.g. `claude mcp add eu-reg -- /path/to/.venv/bin/eu-reg-mcp` in Claude Code. The lint tool runs the linter's `micar-lint` command and looks for it next to the server's Python interpreter first (the environment's `bin`, or `Scripts` on Windows), then on `PATH`; failing both, it runs the installed linter package with that interpreter (`python -m micar_linter`). Before 0.1.1 it looked only on `PATH`, so the environment had to be active.

## Data sources and network use

Register data comes from the [MiCAR Register Observatory](https://github.com/sebastianfoerste/micar-register-observatory), which snapshots ESMA's public interim register weekly: crypto-asset white papers and authorised CASPs (Art. 109 of Regulation (EU) 2023/1114, MiCAR) and the register of non-compliant entities providing crypto-asset services (Art. 110 MiCAR); see [Legal currency](#legal-currency). The server reads the observatory's `data/latest.json` and `data/changelog.jsonl` from GitHub raw (`src/eu_reg_mcp/data.py`) and caches them in memory for one hour. The three register tools therefore need network access to GitHub; they do not contact ESMA directly. A fetch that fails with a transient error (timeout, connection error, HTTP 429 or 5xx) is tried up to three times. Each fetched copy that passes validation is also saved to disk, in `$EU_REG_MCP_CACHE_DIR` if set, else `$XDG_CACHE_HOME/eu-reg-mcp` or `~/.cache/eu-reg-mcp`. If the observatory files are unreachable or invalid, the register tools fall back to the last good copy (in memory, then on disk) and raise an error only if there is none. After such a fallback, the server serves that copy without contacting GitHub for five minutes from the failed refresh (`FALLBACK_RETRY_SECONDS` in `data.py`), so an outage does not repeat the retries on every call; the first call after that tries to refresh again, and a successful refresh ends the fallback. Throughout, the answer's `warnings` name each file served this way. Before 0.1.1 a failed fetch raised an error at once, with no retry or fallback. Tool calls and the register resource reads run in a worker thread, so a slow refresh (up to three 30-second attempts) or a long linter run (up to 120 seconds) does not stall other requests to the same server, such as another client's `tools/list`; a file is fetched once even when several calls miss the cache at the same moment.

The linter is [micar-whitepaper-linter](https://github.com/sebastianfoerste/micar-whitepaper-linter). Version 1.4.0, which `uv.lock` pins, has 222 distinct rule IDs for white papers (counted on 2026-12-21): `ANNEX_I.*`, `ANNEX_II.*` and `ANNEX_III.*` for the three white paper types (Annexes I to III MiCAR), `COMMON.*` for rules all three share, `ITS.*` for the templates of Implementing Regulation (EU) 2024/2984 and `RTS.*` for Delegated Regulations (EU) 2025/421 and 2025/422. Of the 222, 179 (174 point rules, each for one Annex point, and five template rules) run only on XHTML drafts in the numbered-field layout of that Implementing Regulation; on a JSON draft, the only input this tool accepts, 21 rules run for `other` and `art` and 19 for `emt`. Five further rules, `MARKETING.*` for marketing communications under Art. 7 MiCAR, run only with `micar-lint --marketing`, which this tool does not call. Version 0.2.1, the oldest the `lint` extra accepts, has 36 rule IDs. The classifier is [eu-ai-act-classifier](https://github.com/sebastianfoerste/eu-ai-act-classifier). Both are separate packages from their own repositories, MIT-licensed like this server. The lint tool does not validate the Inline XBRL (iXBRL) format that ESMA's MiCA page describes as the white paper format requirement under the MiCA technical standards, that is Implementing Regulation (EU) 2024/2984 (ESMA page and the regulation's title read 2026-10-31; see [Legal currency](#legal-currency)). Document input is an open decision ([ADR 0006](adr/0006-document-input-for-lint.md)). Without the extras, both tools return an `extra_missing` error whose `hint` says how to install them. The hint gives the `uvx --python 3.13 --from` form with both extras, the `claude mcp remove` and `claude mcp add` commands that re-register the server that way in Claude Code, and the `pip install` command for a virtual environment (see [Install](#install)).

## Legal currency

Each statement below was read from the official page named on the date given; re-check before relying on a date.

- **MiCAR register status.** ESMA's MiCA page states that Articles 109 and 110 of MiCA empower ESMA to publish a central register of crypto-asset white papers, authorised crypto-asset service providers and non-compliant entities, and that the interim register is available "as a collection of csv files until mid-2026 when it will be formally integrated into ESMA's IT systems" ([esma.europa.eu, MiCA page](https://www.esma.europa.eu/esmas-activities/digital-finance-and-innovation/markets-crypto-assets-regulation-mica), read 2026-12-24, when the page still said so although mid-2026 had passed, and dated the CSV files "Last update: 22 December 2026"). The CSV file URLs may therefore change, and the observatory would then need updating. The register's legal basis is Art. 109 MiCAR (white papers, issuers of asset-referenced and e-money tokens, crypto-asset service providers) and Art. 110 MiCAR (non-compliant entities providing crypto-asset services): ESMA Interactive Single Rulebook, [Article 109](https://www.esma.europa.eu/publications-and-data/interactive-single-rulebook/mica/article-109-register-crypto-asset-white) and [Article 110](https://www.esma.europa.eu/publications-and-data/interactive-single-rulebook/mica/article-110-register-non-compliant-entities), read 2026-10-31. The `ncasp` register slug is the Art. 110 list.
- **AI Act currency.** eu-ai-act-classifier 0.5.0, which `uv.lock` pins, and 0.2.2, the oldest version the `classify` extra accepts, apply Regulation (EU) 2024/1689 as amended by Regulation (EU) 2026/1744 (Digital Omnibus on AI), published in the Official Journal L series on 24 July 2026 and in force since 27 July 2026 (Publications Office metadata for CELEX 32026R1744, read 2026-10-31 through the SPARQL endpoint `https://publications.europa.eu/webapi/rdf/sparql`, because eur-lex.europa.eu answered this session's requests with challenge pages; the Commission's [AI policy page](https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai), read 2026-10-31, gives the same entry-into-force date). The application dates, as the consolidated Art. 113 shows them on the Commission's AI Act Service Desk ([Article 113](https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-113), "based on the EUR-Lex consolidated version of the AI Act as at 27 July 2026", read 2026-10-31):
  - Annex III high-risk systems (Chapter III, Sections 1 to 3): from 2 December 2027 (Art. 113(c)(i));
  - Annex I high-risk systems: from 2 August 2028 (Art. 113(c)(ii));
  - the new prohibitions in Art. 5(1), first subparagraph, points (ba) and (bb), and Art. 5(1a) and (1b): from 2 December 2026 (Art. 113(a));
  - Art. 50(2) marking for providers of AI systems, including general-purpose AI systems, generating synthetic content that were placed on the market before 2 August 2026: by 2 December 2026 (Art. 111(4), [Article 111](https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-111), read 2026-10-31).

  Starting points: ELI `http://data.europa.eu/eli/reg/2026/1744/oj`, the consolidated AI Act `http://data.europa.eu/eli/reg/2024/1689/2026-07-27` (both resolved through the Publications Office on 2026-10-31) and the Service Desk [timeline](https://ai-act-service-desk.ec.europa.eu/en/ai-act/timeline/timeline-implementation-eu-ai-act). The `eu-reg://about` resource lists these identifiers under `legal_sources`.
- **Lint scope.** Commission Implementing Regulation (EU) 2024/2984 lays down implementing technical standards under MiCAR "with regard to forms, formats and templates for the crypto-asset white papers" (title as recorded by the Publications Office for CELEX 32024R2984, ELI `http://data.europa.eu/eli/reg_impl/2024/2984/oj`, read 2026-10-31); ESMA's MiCA page links it as the technical standard behind the iXBRL format requirement for white papers (read 2026-10-31). `lint_micar_whitepaper` reads a JSON representation of a draft and does not validate that format.

## Sample lint and classify output

> **Synthetic inputs.** Produced on 2026-10-15 by calling both tools over MCP stdio on `uvx --from 'eu-reg-mcp[lint,classify]' eu-reg-mcp`, which installed eu-reg-mcp 0.1.0, micar-whitepaper-linter 0.2.0 and eu-ai-act-classifier 0.2.0 from PyPI. The inputs are made up; the outputs are abridged as noted. The classify excerpts were re-checked on 2026-12-07 the same way, on eu-reg-mcp 0.2.0 with eu-ai-act-classifier 0.4.0, the version `uv.lock` pinned then: the JSON excerpt reads the same with classifier 0.2.0, 0.2.2 (the minimum version of the `classify` extra) and 0.4.0; the obligation list and the two further profiles below give the output of 0.4.0, and that of 0.2.2 where it differs. With 0.5.0, which `uv.lock` pins, the excerpt, the listed articles, the dispositions and the open questions are the same (compared on 2026-12-26 by calling the tool function). The lint excerpt was re-checked on 2026-12-07 through an in-memory MCP client session with a stand-in draft rebuilt from it, which reproduces the excerpt on micar-whitepaper-linter 0.2.0 and 0.2.1. With 1.4.0, which `uv.lock` pins (re-checked on 2026-12-21; 1.3.0 gives the same report), every finding adds `citation_en` and `sources`, the second issue of the `ANNEX_I.A` finding reads "Missing review terms: name, address.", and the summary reads `{"pass": 2, "review": 5, "missing": 14, "blockers": 14, "total": 21}`: `COMMON.LEI_CHECK_DIGITS` and `COMMON.LEI_CONSISTENCY` (no LEI found), `ANNEX_I.A.P6` (no telephone number, e-mail address or response time in days found) and `ITS.NOTIFICATION_DATE_FORMAT` (the stand-in gives its notification date as "1 September 2026"; the rule asks for YYYY-MM-DD) are also `review`, `ANNEX_I.NOT_APPROVED_STATEMENT` is `missing`, and the report adds `not_run`, which lists the 78 point and template rules that do not run on a draft without template field numbers, with a note in `warnings`.

`lint_micar_whitepaper` on a `"type": "other"` draft that has only a notification date, a language statement and a one-sentence offeror section. The report's summary is `{"pass": 2, "review": 1, "missing": 13, "blockers": 11, "total": 16}`; this is the finding marked `review` (its `source_anchor` omitted):

```json
{
  "rule_id": "ANNEX_I.A",
  "citation": "Anhang I Teil A MiCAR",
  "section": "offeror",
  "label": "Information about the offeror or person seeking admission to trading",
  "severity": "BLOCKER",
  "status": "review",
  "word_count": 14,
  "issues": [
    "Section is thin: 14 words, expected at least 50.",
    "Missing review terms: name, legal form, address."
  ]
}
```

`classify_eu_ai_act_system` on a CV-screening profile (`"roles": ["provider"]`, `"annex_iii_area": "III.4.a"`). Abridged to the tier and the finding; the full response also lists 22 provider obligations (Art. 4, 9–21, 41, 43, 43(2), 47–49, 72 and 73 AIA), where 0.2.2 listed 14 (Art. 9–15, 17, 43, 47–49, 72 and 73 AIA):

```json
{
  "available": true,
  "classification": {
    "system": "cv-screening-assistant",
    "risk_tier": "high_risk",
    "disposition": "determined",
    "findings": [
      {
        "rule_id": "HIGHRISK.III.4.a",
        "citation": "Annex III(4)(a) AIA",
        "citation_verified": true,
        "title": "High-risk: Employment selection and worker management",
        "detail": "Annex III high-risk area (Art. 6(2) AIA); no derogation asserted.",
        "severity": "high",
        "tier": "high_risk"
      }
    ]
  },
  "notice": "Deterministic rule output. Every finding is a candidate gap in the submitted text pending human legal review; extraction artifacts occur. Not legal advice."
}
```

Two more profiles: workplace emotion recognition (`"prohibited_practices": ["5.1.f"]`) returns `prohibited` with `Art. 5(1)(f) AIA`; a general-purpose AI model (`"roles": ["gpai_provider"]`, `"is_gpai_model": true`, `"training_flops": 3e25`) returns `Art. 51 AIA` (systemic risk, above the 10^25 FLOP presumption) with obligations under Art. 53(1)(a)–(d), Art. 53(4), Art. 41, Art. 55(1)(a)–(d) and Art. 55(2) AIA and the disposition `requires_review`: the profile gives no placing date, and `open_questions` asks for `gpai_model_placing_on_market_date` (Art. 111(3) AIA). Without `roles`, so with the default `["provider"]`, 0.4.0 and 0.5.0 also list Art. 4 AIA and ask about the role. With 0.2.2, with or without the `gpai_provider` role, the model's answer listed the obligations under Art. 53(1)(a)–(d) and Art. 55(1)(a)–(d) AIA and was `determined`.

## Command line and HTTP

The same register tools work without an MCP client and print JSON:

```bash
uvx eu-reg-mcp search "<entity name>"          # case- and accent-insensitive substring
uvx eu-reg-mcp search "<20-character LEI>"     # exact LEI
uvx eu-reg-mcp search "<entity name>" --offset 25   # next page of 25
uvx eu-reg-mcp summary
uvx eu-reg-mcp changes --type removed --limit 10
uvx eu-reg-mcp --version                       # eu-reg-mcp <version>
```

From 0.2.1, `eu-reg-mcp source 2023/1114` prints the CELEX and ELI identifiers
of an EU act with the date they were verified. It takes a CELEX number, an ELI or
the number of a regulation, works offline and knows only the acts that
`eu-reg://about` lists under `legal_sources`; for any other act it says so and
exits with status 1. It does not query EUR-Lex or CELLAR.

Bad inputs fail the same way as any other error: `--member-state germany`, a
negative `--offset` or `--limit 0` print the `invalid_input` JSON (with its
`hint`) and exit with status 1, instead of printing an empty result.

To serve MCP over HTTP instead of stdio (for clients that connect by URL), run
`uvx eu-reg-mcp --transport streamable-http --host 127.0.0.1 --port 8000`; the
endpoint is `http://127.0.0.1:8000/mcp`. It has no authentication, so keep it on
localhost or behind your own access control. Only
requests whose Host header is `localhost`, `127.0.0.1` or `[::1]` with a port
(such as `localhost:8000`) are answered, whatever address `--host` binds to: a
reverse proxy must send such a Host header, otherwise the server returns
HTTP 421. The Origin check and what these checks do not protect against are in
[http-transport.md](http-transport.md).

## Restricting the tools

From 0.2.1, the environment variable `EU_REG_MCP_TOOLS` can hold an allow-list:
comma-separated names of the tools to serve. Without it, all five are served. In
an MCP client's JSON config:

```json
"env": { "EU_REG_MCP_TOOLS": "search_micar_register,micar_register_changes" }
```

The other tools are then missing from `tools/list`, and a call to one returns
`isError: true` with the text `Unknown tool: <name>`. A list that is empty or
holds an unknown name stops the server at start with exit status 2 and a message
that names the known tools, so a typo cannot expose or hide a tool unnoticed.

The list covers tools only. It is not access control over the data: the
`micar://` [resources](#resources-and-prompts) return register data whichever
tools are allowed, and the prompts and the command line are unchanged. Whoever
starts the server sets the variable, so it does not bind that person.

## Verifiable answers

Every register answer carries what you need to check it:

- search, summary and change answers: `snapshot_date`, `data_age_days` and
  `stale` (true when the mirrored data is more than 10 days old, i.e. it misses
  at least one weekly refresh), and `observatory_snapshot`, the observatory file the
  server reads (on `main`; use `snapshot_date` to find the matching revision);
- per search result, the register `entry_id` and `esma_source_url`, the ESMA
  file the entry came from; per register in the summary, its `esma_source_url`;
- change answers also carry `changelog_source`, the observatory change log file
  the server reads (on `main`), and per change record its `snapshot_date`,
  `entry_id` and, except on `baseline` records, `still_listed`: whether the
  entry is in the latest snapshot;
- when `stale` is true, the answer's `warnings` end with a line that says so
  in words: the snapshot date, its age in days, the 10-day threshold, that this
  copy misses at least one weekly observatory refresh and the ESMA register may
  have changed since, and to check ESMA's current file before relying on the answer; when
  the snapshot date is missing or unparsable (`stale` null), a line says the
  age is unknown. A fresh snapshot adds no line, so `warnings` is empty unless
  a cached fallback is in use. The wording is `STALE_WARNING` and
  `AGE_UNKNOWN_WARNING` in `register.py`, next to `NOTICE`.

## Typed output and errors

Each tool declares a field-level `outputSchema` for its successful answers; a
successful call returns the same object as `structuredContent` and as a JSON
text block, so clients that
read only text see the same data. `notice` is always the last key. Register
answers also carry `warnings`: empty normally; one line per data file served
from the last good cached copy after a failed refresh, then, when the snapshot
is stale or undated, one line saying so (see [Verifiable answers](#verifiable-answers)).

Lint and classify answers are not truncated, so their size depends on the input. Measured on 2026-12-26 through an in-memory MCP client session with the versions `uv.lock` pins (mcp 2.4.1, eu-ai-act-classifier 0.5.0, micar-whitepaper-linter 1.4.0), the JSON text block of a classify answer was 22,854 bytes for an empty `profile_json`, 16,960 bytes for `example_profile` (a deployer, Annex III point 5(b)) and 38,800 bytes for a provider profile under Annex III point 4(a), which lists the provider obligations, and a lint answer for the three-field synthetic draft in `scripts/smoke_list_tools.py` was 14,484 bytes. A successful result carries the same object again as `structuredContent`, so the whole result is about twice that: 79,966 bytes as JSON for the provider answer. Before mcp 2.4 the text block holds the same object indented, which makes it larger: 31,655, 19,546, 45,863 and 19,823 bytes with mcp 1.30.0, and 87,773 bytes for the whole provider result. A rejected profile with 26 failing fields gave a 4,604-byte error, with `validation_errors` capped as described under [Parameters](#parameters).

A failed call returns `isError: true` with this object as JSON in its text
block. It carries no `structuredContent`: the MCP spec requires
`structuredContent` to match the tool's `outputSchema`, which describes
successes, and the TypeScript SDK client checks it even on errors (`Client.callTool`,
typescript-sdk 1.x, read 2026-10-21). Clients should parse the text block:

```json
{
  "code": "data_unavailable",
  "error": "could not load https://raw.githubusercontent.com/…/latest.json: …",
  "hint": "The observatory data on raw.githubusercontent.com could not be fetched …",
  "notice": "…"
}
```

| `code` | When |
| --- | --- |
| `data_unavailable` | Register data could not be fetched and no cached copy exists |
| `extra_missing` | The `lint` or `classify` extra is not installed; `hint` says how to add it, `available` is `false` |
| `invalid_input` | Arguments failed validation (an unknown `register_slug`, a `member_state` that is not two letters, a negative `offset`, a `limit` below 1, a bad date), the JSON did not parse or is not an object, or the SystemProfile is invalid (`validation_errors` lists the failing fields) |
| `upstream_failed` | The linter failed or printed something other than JSON (`raw_output` holds the first 5,000 characters), or any other unexpected failure inside a tool or resource (the message names the exception) |
| `timeout` | The linter did not finish within 120 seconds |

Errors from the three register tools also carry `snapshot_date`, `data_age_days` and `stale` as `null`: there was no snapshot behind the answer. `hint` is present when there is a concrete next step. The CLI prints the same
object and exits with status 1; an unknown `--register` is rejected with
status 2. Before this change, register failures were plain-text errors without
a code, and a missing extra or invalid JSON returned an ordinary result with
`available`/`hint` or `error`.

## Resources and prompts

| URI or name | Kind | What it returns |
| --- | --- | --- |
| `eu-reg://about` | resource | Server version, the observatory files read, `legal_sources` (verified CELEX and ELI identifiers of MiCAR, the AI Act with its 27 July 2026 consolidation, and Regulation (EU) 2026/1744, each with the date it was verified; static data, see [Legal currency](#legal-currency)), outbound hosts, the staleness threshold, which extras are installed, the error codes and both notices |
| `micar://summary` | resource | The same answer as `micar_register_summary` |
| `micar://changes` | resource | The 50 newest changes, as `micar_register_changes` returns them |
| `micar://entry/{entry_id}` | resource template | One entry by the `entry_id` that search results carry, with `snapshot_date`, `data_age_days`, `stale`, `warnings` and `notice`; an unknown id is an error |
| `check_register_status(entity)` | prompt | Asks the model to search the register by name and by a known LEI and report the facts, the authority, the snapshot date and staleness, to say that a CASP match may carry a withdrawal date the answer does not show, to report the kind of miss when nothing matched and never call it "not authorised", to name a register the answer does not cover, to quote `ncasp_note`, to treat `similar_names` as non-matches and to make no assessment of the entity |
| `review_register_changes(since="")` | prompt | Asks the model to summarise changes with their dates, to take totals from `counts_by_snapshot`, to say for each removal that the register itself does not state why, not to report a provisional `missing` record as a removal or a `restored` record as a new entry, to say that an `added` record up to 2026-10-12 can be a row coming back, and to say which `changed` records name no field |

Resources are read-only views of the same data the tools return; every
register resource carries the snapshot date and the `notice`. A resource read
has no `isError` result, so its errors are JSON-RPC errors. The message starts
with the error code from the table above and ends with the register `notice`:
`data_unavailable: could not load … Notice: …`. An unknown `entry_id` gives
`invalid_input`. The JSON-RPC code depends on the mcp version the server runs on:

| Failure | mcp 2.x | mcp 1.x |
| --- | --- | --- |
| Unknown `entry_id`, or a URI that is no resource (the SDK's own message, without code or notice) | -32602 | 0 |
| Any other | -32603 | 0 |

On 1.x the SDK also puts a prefix before the message: `Error reading resource <uri>: `,
or, for the entry template, `Error creating resource from template: ` twice.

Prompt errors come from the SDK alone and carry neither an error code of this
server nor the notice. For an unknown prompt or a missing argument, mcp 2.4 sends
-32602 and mcp 1.x sends 0, both with a message that names the problem; for an
argument the prompt does not have, 2.4 sends -32603 with only `Internal server error`.
2.2 and 2.3 send 0, or -32603 with only `Internal server error` to clients on MCP
2026-07-28.

`serverInfo.version` in the MCP handshake now reports
this package's version (it reported the MCP SDK's before).
