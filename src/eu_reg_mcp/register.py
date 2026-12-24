"""Pure query functions over the observatory snapshot."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from datetime import date
from difflib import SequenceMatcher
from typing import Any

MAX_RESULTS = 25
MAX_CHANGES = 200  # most change records per page

# The observatory refreshes weekly; a copy older than this misses at least one
# refresh, whether the observatory skipped it or the server could not fetch it.
STALE_AFTER_DAYS = 10

OBSERVATORY_DATA_URL = (
    "https://github.com/sebastianfoerste/micar-register-observatory/blob/main/data"
)

NOTICE = (
    "Facts from the public ESMA interim MiCAR register (Arts. 109 and 110 MiCAR) "
    "as mirrored by the MiCAR Register Observatory. No legal assessment of any "
    "entity; not legal advice."
)

# In-band staleness lines, appended to `warnings` by the server; legal-effect
# wording like NOTICE, so it lives here and is reviewed the same way.
STALE_WARNING = (
    "Register data may be out of date: this snapshot is {age} days old "
    "(snapshot_date {snapshot_date}; answers are flagged stale after {threshold} "
    "days). The observatory refreshes weekly, so this copy misses at least one "
    "refresh and the ESMA register may have changed since. Check ESMA's current "
    "register file (esma_source_url in search and summary answers) before relying "
    "on this answer."
)
AGE_UNKNOWN_WARNING = (
    "Register data age is unknown: the snapshot date is missing or unparsable "
    "(snapshot_date {snapshot_date}), so this answer cannot be checked against "
    "the {threshold}-day staleness threshold. Check ESMA's current register file "
    "before relying on this answer."
)

# Added to the notice of every change answer. The kinds are the observatory's
# (docs/data-dictionary.md there); its records up to 2026-10-12 used "removed"
# for a first absence. ESMA's statement is on its MiCA page.
CHANGE_KINDS_NOTE = (
    "A 'missing' record is provisional: the row was absent from one export and "
    "may return. It is recorded as removed only if the next export also lacks "
    "it, so it is not a removal. 'removed': the row was absent from two "
    "consecutive exports (in records up to 2026-10-12, from one export). "
    "'added': a row the previous export did not list (in records up to "
    "2026-10-12, this includes rows coming back). 'restored': a row that had "
    "been absent is listed again. 'baseline': the first observation of a "
    "register. The export does not state why a row "
    "disappeared. ESMA states that records of withdrawn authorisations stay in "
    "the publication with the withdrawal date, Article 109(7) MiCAR keeps "
    "withdrawals published for five years, and Article 109(2) MiCAR keeps "
    "superseded white papers in a separate archive. A disappearance therefore "
    "does not by itself show a withdrawal. 'still_listed' says whether the "
    "entry is in the latest snapshot."
)

# The first snapshot with a `fields` column. A 'changed' record up to this date
# has no changed_fields, because the snapshot before it held nothing to compare.
# A later record can lack them for another reason: a blank column that ESMA adds
# changes every row's hash and no field's value.
FIRST_FIELDS_SNAPSHOT = "2026-10-19"
FIELD_DIFF_NOTE = (
    "The observatory could not compute a field diff for this record because "
    "the previous snapshot predates the field column; the record says that the "
    "row changed and names no field."
)

NCASP = "ncasp"
# Art. 110(1) MiCAR calls the register non-exhaustive. The second sentence follows
# ESMA's description of the column ae_competentAuthority. Under Art. 110(4) the
# register also covers cases that ESMA identified on its own initiative and decided
# under Article 17(6) of Regulation (EU) No 1095/2010, so the note does not say
# that the authorities reported every entry.
NCASP_NOTE = (
    "The ncasp register is the non-exhaustive register of entities that provide "
    "crypto-asset services in violation of Article 59 or 61 MiCAR, which ESMA "
    "keeps under Article 110 MiCAR. Each entry names the competent authority "
    "that declared the entity, and 'contributing_authorities' counts the "
    "entries per authority. An entity's absence from the register says nothing "
    "about that entity."
)


# ESMA's files mostly hold ISO 3166-1 alpha-2 codes (GR for Greece) but some
# rows carry an English country name (CYPRUS, FRANCE in the 2026-10-19
# snapshot), so member-state filters compare codes. Values are shown as published.
COUNTRY_CODES = {
    "AUSTRIA": "AT",
    "BELGIUM": "BE",
    "BULGARIA": "BG",
    "CROATIA": "HR",
    "CYPRUS": "CY",
    "CZECHIA": "CZ",
    "CZECH REPUBLIC": "CZ",
    "DENMARK": "DK",
    "ESTONIA": "EE",
    "FINLAND": "FI",
    "FRANCE": "FR",
    "GERMANY": "DE",
    "GREECE": "GR",
    "HUNGARY": "HU",
    "ICELAND": "IS",
    "IRELAND": "IE",
    "ITALY": "IT",
    "LATVIA": "LV",
    "LIECHTENSTEIN": "LI",
    "LITHUANIA": "LT",
    "LUXEMBOURG": "LU",
    "MALTA": "MT",
    "NETHERLANDS": "NL",
    "THE NETHERLANDS": "NL",
    "NORWAY": "NO",
    "POLAND": "PL",
    "PORTUGAL": "PT",
    "ROMANIA": "RO",
    "SLOVAKIA": "SK",
    "SLOVENIA": "SI",
    "SPAIN": "ES",
    "SWEDEN": "SE",
}


def _state_code(value: Any) -> str:
    """A published member_state as a code: 'CYPRUS' and 'cy' both give 'CY'."""
    text = " ".join(str(value or "").upper().split())
    return COUNTRY_CODES.get(text, text)


def _fold(text: str) -> str:
    """Case- and accent-insensitive form: 'Société' and 'societe' match."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())


def data_freshness(
    snapshot_date: str | None, today: date | None = None
) -> dict[str, Any]:
    """How old the mirrored register data is, so answers can state it."""
    today = today or date.today()
    try:
        age = (today - date.fromisoformat(str(snapshot_date))).days
    except ValueError:
        return {"snapshot_date": snapshot_date, "data_age_days": None, "stale": None}
    return {
        "snapshot_date": snapshot_date,
        "data_age_days": age,
        "stale": age > STALE_AFTER_DAYS,
    }


def staleness_warning(result: Mapping[str, Any]) -> str | None:
    """The warning line a stale or undated answer carries; None when fresh."""
    if result.get("stale") is True:
        return STALE_WARNING.format(
            age=result.get("data_age_days"),
            snapshot_date=result.get("snapshot_date"),
            threshold=STALE_AFTER_DAYS,
        )
    if result.get("stale") is None:
        return AGE_UNKNOWN_WARNING.format(
            snapshot_date=result.get("snapshot_date"), threshold=STALE_AFTER_DAYS
        )
    return None


def _provenance(snapshot: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    return {
        **data_freshness(snapshot.get("snapshot_date"), today),
        "observatory_snapshot": f"{OBSERVATORY_DATA_URL}/latest.json",
    }


def _fetched_entries(register: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows answers may use: none when the register was not fetched."""
    return register.get("entries", []) if register.get("fetched") else []


def _all_entries(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        entry
        for register in snapshot.get("registers", [])
        for entry in _fetched_entries(register)
    ]


# Legal-form suffixes dropped before name comparison ("Foo GmbH" ~ "Foo AG").
LEGAL_FORMS = frozenset(
    "ab ag aps as asa bv co doo eu gmbh inc kft kg limited llc ltd ltda lda nv "
    "oo ou oy oyj plc sa sarl sas se sl sp spa sro srl ug uab z".split()
)
MAX_SIMILAR = 5
SIMILAR_MIN = 0.8  # SequenceMatcher ratio; below this, names are not shown

# (score, basis) per kind of match; higher ranks first. Scores describe how
# the query string matched the name or LEI, nothing about the entity.
_EXACT_LEI = (1.0, "exact_lei")
_EXACT_NAME = (1.0, "exact_name")
_NAME_WITHOUT_LEGAL_FORM = (0.95, "name_without_legal_form")
_PREFIX_WORDS = (0.9, "name_prefix_words")
_WORDS = (0.85, "whole_words")
_PREFIX = (0.8, "name_prefix")
_WORD_START = (0.7, "word_start")
_SUBSTRING = (0.6, "substring")


def _core(folded: str) -> str:
    """Folded name without punctuation and trailing legal-form tokens."""
    text = re.sub(r"[^\w\s]", " ", folded.replace(".", ""))
    tokens = text.split()
    while len(tokens) > 1 and tokens[-1] in LEGAL_FORMS:
        tokens.pop()
    return " ".join(tokens)


def _rank(needle: str, name: str, lei: str) -> tuple[float, str] | None:
    """How the query matched; None when it did not match at all."""
    if needle == lei:
        return _EXACT_LEI
    if needle not in name:
        return None
    if needle == name:
        return _EXACT_NAME
    if _core(needle) == _core(name):
        return _NAME_WITHOUT_LEGAL_FORM
    words = re.escape(needle) + r"(?!\w)"
    if name.startswith(needle):
        return _PREFIX_WORDS if re.match(words, name) else _PREFIX
    if re.search(r"(?<!\w)" + words, name):
        return _WORDS
    if re.search(r"(?<!\w)" + re.escape(needle), name):
        return _WORD_START
    return _SUBSTRING


def _similarity(needle: str, name: str) -> tuple[float, float]:
    """SequenceMatcher ratios of the query against the best run of as many
    words as the query has, and against the whole name (the tie-break)."""
    query, words = _core(needle), _core(name).split()
    width = max(1, len(query.split()))
    whole = SequenceMatcher(None, query, " ".join(words)).ratio()
    runs = (
        " ".join(words[i : i + width]) for i in range(max(1, len(words) - width + 1))
    )
    best = max([whole, *(SequenceMatcher(None, query, run).ratio() for run in runs)])
    return best, whole


def _looks_like_lei(needle: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-z]{20}", needle))


def _sources(snapshot: dict[str, Any]) -> dict[Any, Any]:
    return {
        reg.get("slug"): reg.get("source_url") for reg in snapshot.get("registers", [])
    }


def _row(entry: dict[str, Any], sources: dict[Any, Any]) -> dict[str, Any]:
    """An entry as answers show it, with the ESMA file it came from."""
    return {
        "register": entry.get("register_slug"),
        "entry_id": entry.get("entry_id"),
        "entity_name": entry.get("entity_name"),
        "lei": entry.get("lei"),
        "member_state": entry.get("member_state"),
        "authority": entry.get("authority"),
        "whitepaper_url": entry.get("wp_url"),
        "format_class": entry.get("format_class"),
        "register_last_update": entry.get("last_update"),
        "esma_source_url": sources.get(entry.get("register_slug")),
    }


def get_entry(
    snapshot: dict[str, Any], entry_id: str, today: date | None = None
) -> dict[str, Any] | None:
    """One register entry by entry_id, or None when the snapshot lacks it."""
    for entry in _all_entries(snapshot):
        if entry.get("entry_id") == entry_id:
            return {
                **_provenance(snapshot, today),
                "entry": _row(entry, _sources(snapshot)),
                "notice": NOTICE,
            }
    return None


def _searched_registers(
    snapshot: dict[str, Any], register: str, state: str
) -> list[dict[str, Any]]:
    """The registers a search covers, with the number of rows it read in each."""
    in_scope = [
        reg
        for reg in snapshot.get("registers", [])
        if register in ("all", reg.get("slug"))
    ]
    if not in_scope and register != "all":
        in_scope = [{"slug": register}]  # the snapshot lacks it: not fetched
    searched = []
    for reg in in_scope:
        entries = _fetched_entries(reg)
        row = {
            "register": reg.get("slug"),
            "fetched": bool(reg.get("fetched")),
            "entries": len(entries),
        }
        if state:
            row["entries_in_member_state"] = sum(
                _state_code(entry.get("member_state")) == state for entry in entries
            )
        if not row["fetched"] and reg.get("fetch_error"):
            row["fetch_error"] = reg["fetch_error"]
        searched.append(row)
    return searched


def _named(searched: list[dict[str, Any]]) -> str:
    noun = "register" if len(searched) == 1 else "registers"
    return f"{noun} {', '.join(str(reg['register']) for reg in searched)}"


# A listed entity can be known by a name or a website that the search does not read.
NOT_SEARCHED = "Commercial names and websites are not searched."


def _nothing_found(read: list[dict[str, Any]], state: str) -> str:
    """Why the fetched registers gave no result, filters included."""
    if not any(reg["entries"] for reg in read):
        verb = "holds" if len(read) == 1 else "hold"
        return f"The {_named(read)} {verb} no entries in this snapshot."
    if not state:
        return (
            f"No entry in the {_named(read)} matched the query by entity name or "
            f"LEI in this snapshot. {NOT_SEARCHED}"
        )
    if not any(reg["entries_in_member_state"] for reg in read):
        return (
            f"No entry in the {_named(read)} has member_state {state} in this snapshot."
        )
    return (
        f"No entry with member_state {state} in the {_named(read)} matched the "
        f"query by entity name or LEI in this snapshot. {NOT_SEARCHED}"
    )


def _miss(searched: list[dict[str, Any]], state: str) -> dict[str, Any]:
    """Why a search found nothing. A register that was not fetched comes first,
    because the answer then does not cover everything it was asked about."""
    read = [reg for reg in searched if reg["fetched"]]
    unread = [reg for reg in searched if not reg["fetched"]]
    if read and not unread:
        empty = not any(reg["entries"] for reg in read)
        return {
            "kind": "register_empty" if empty else "no_match_in_snapshot",
            "detail": _nothing_found(read, state),
        }
    miss = {"kind": "register_not_fetched"}
    if unread:
        miss["detail"] = (
            f"This snapshot holds no data for the {_named(unread)}, so this answer "
            f"does not cover {'it' if len(unread) == 1 else 'them'}."
        )
    else:
        miss["detail"] = "This snapshot holds no registers."
    if read:
        miss["detail"] += f" {_nothing_found(read, state)}"
    errors = [
        f"{reg['register']}: {reg['fetch_error']}"
        for reg in unread
        if "fetch_error" in reg
    ]
    if errors:
        miss["fetch_error"] = "; ".join(errors)
    return miss


def _coverage(
    snapshot: dict[str, Any], register: str, state: str, total_matches: int
) -> dict[str, Any]:
    """What a search covered. Left out when it found entries across all
    registers and every register was fetched."""
    searched = _searched_registers(snapshot, register, state)
    complete = all(reg["fetched"] for reg in searched)
    if register == "all" and total_matches and complete:
        return {}
    coverage: dict[str, Any] = {"searched_registers": searched}
    if not total_matches:
        coverage["miss"] = _miss(searched, state)
    if any(reg["register"] == NCASP and reg["fetched"] for reg in searched):
        authorities = Counter(
            entry.get("authority")
            for reg in snapshot.get("registers", [])
            if reg.get("slug") == NCASP
            for entry in _fetched_entries(reg)
        )
        coverage["contributing_authorities"] = [
            {"authority": name, "entries": count}
            for name, count in sorted(
                authorities.items(), key=lambda item: (-item[1], str(item[0]))
            )
        ]
        coverage["ncasp_note"] = NCASP_NOTE
    return coverage


def search_entries(
    snapshot: dict[str, Any],
    query: str,
    register: str = "all",
    member_state: str = "",
    today: date | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    needle = _fold(query)
    state = member_state.strip().upper()
    offset = max(0, offset)
    sources = _sources(snapshot)
    in_scope = [
        entry
        for entry in _all_entries(snapshot)
        if (register == "all" or entry.get("register_slug") == register)
        and (not state or _state_code(entry.get("member_state")) == state)
    ]
    ranked: list[tuple[float, int, tuple[float, str] | None, dict[str, Any]]] = []
    for position, entry in enumerate(in_scope):
        name = _fold(entry.get("entity_name", ""))
        if not needle:
            ranked.append((0.0, position, None, entry))
            continue
        hit = _rank(needle, name, _fold(entry.get("lei", "")))
        if hit is not None:
            # Equal scores keep register order, so paging stays stable.
            ranked.append((-hit[0], position, hit, entry))
    ranked.sort(key=lambda item: (item[0], item[1]))
    matches = [
        {
            **_row(entry, sources),
            "match": {"score": hit[0], "basis": hit[1]} if hit else None,
        }
        for _, _, hit, entry in ranked
    ]
    similar: list[dict[str, Any]] = []
    if not matches and needle and not _looks_like_lei(needle):
        scored = [
            (*_similarity(needle, _fold(entry.get("entity_name", ""))), position)
            for position, entry in enumerate(in_scope)
        ]
        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        for ratio, _, position in scored:
            if ratio < SIMILAR_MIN or len(similar) == MAX_SIMILAR:
                break
            entry = in_scope[position]
            similar.append(
                {
                    "entry_id": entry.get("entry_id"),
                    "entity_name": entry.get("entity_name"),
                    "register": entry.get("register_slug"),
                    "member_state": entry.get("member_state"),
                    "similarity": round(ratio, 2),
                    "label": "not a match",
                }
            )
    truncated = len(matches) > offset + MAX_RESULTS
    return {
        **_provenance(snapshot, today),
        "total_matches": len(matches),
        "offset": offset,
        "results": matches[offset : offset + MAX_RESULTS],
        "truncated": truncated,
        "next_offset": offset + MAX_RESULTS if truncated else None,
        "similar_names": similar,
        **_coverage(snapshot, register, state, len(matches)),
        "notice": NOTICE,
    }


def summarize(snapshot: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    registers = [
        {
            "register": register.get("slug"),
            "title": register.get("title"),
            "entries": len(register.get("entries", [])),
            "fetched": register.get("fetched"),
            "esma_source_url": register.get("source_url"),
        }
        for register in snapshot.get("registers", [])
    ]
    formats = Counter(
        entry.get("format_class")
        for register in snapshot.get("registers", [])
        if register.get("kind") == "whitepaper" and register.get("fetched")
        for entry in register.get("entries", [])
    )
    return {
        **_provenance(snapshot, today),
        "registers": registers,
        "whitepaper_format_coverage": dict(formats),
        "notice": NOTICE,
    }


def _counts_by_snapshot(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Records per change kind for each snapshot date, newest date first and
    records without a date last."""
    counts: dict[str | None, Counter[str]] = {}
    for record in records:
        day = record.get("snapshot_date") or None
        counts.setdefault(day, Counter())[str(record.get("change"))] += 1
    return [
        {"snapshot_date": day, "counts": dict(sorted(counts[day].items()))}
        for day in sorted(counts, key=lambda day: day or "", reverse=True)
    ]


def recent_changes(
    changelog: list[dict[str, Any]],
    limit: int = 50,
    change_type: str = "all",
    snapshot: dict[str, Any] | None = None,
    today: date | None = None,
    *,
    since: date | None = None,
    until: date | None = None,
    register: str = "all",
    member_state: str = "",
    entity: str = "",
    entry_id: str = "",
    lei: str = "",
    offset: int = 0,
) -> dict[str, Any]:
    state = member_state.strip().upper()
    wanted_lei = _fold(lei)
    name = _fold(entity)
    first, last = (str(day) if day else "" for day in (since, until))

    def in_range(day: str) -> bool:
        # A record without a date cannot be placed in a range.
        return first <= day and (not last or "" < day <= last)

    records = [
        record
        for record in changelog
        # Baseline records describe a register, not a change; only on request.
        if (
            record.get("change") != "baseline"
            if change_type == "all"
            else record.get("change") == change_type
        )
        and (register == "all" or record.get("register_slug") == register)
        and (not state or _state_code(record.get("member_state")) == state)
        and (not name or name in _fold(str(record.get("entity_name", ""))))
        and (not entry_id or record.get("entry_id") == entry_id)
        # Only records from 2026-10-19 on carry `lei`; older ones never match.
        and (not wanted_lei or _fold(str(record.get("lei") or "")) == wanted_lei)
        and in_range(str(record.get("snapshot_date") or ""))
    ]
    records = list(reversed(records))  # newest snapshot entries last in file
    offset = max(0, offset)
    size = max(1, min(limit, MAX_CHANGES))
    page = [dict(record) for record in records[offset : offset + size]]
    if snapshot is not None:
        listed = {entry.get("entry_id") for entry in _all_entries(snapshot)}
        for record in page:
            if record.get("change") != "baseline":  # names no entry
                record["still_listed"] = record.get("entry_id") in listed
    for record in page:
        if record.get("change") == "changed":
            record["field_diff_available"] = bool(record.get("changed_fields"))
    predates_fields = any(
        record.get("field_diff_available") is False
        and "" < str(record.get("snapshot_date") or "") <= FIRST_FIELDS_SNAPSHOT
        for record in page
    )
    more = len(records) > offset + size
    return {
        **_provenance(snapshot or {}, today),
        "total_changes": len(records),
        "counts_by_snapshot": _counts_by_snapshot(records),
        "offset": offset,
        "changes": page,
        "next_offset": offset + size if more else None,
        "changelog_source": f"{OBSERVATORY_DATA_URL}/changelog.jsonl",
        **({"field_diff_note": FIELD_DIFF_NOTE} if predates_fields else {}),
        "notice": f"{NOTICE} {CHANGE_KINDS_NOTE}",
    }
