"""Typed tool responses: the field-level outputSchema each tool declares.

Every model mirrors the dict the query functions already return, so the JSON
text block and structuredContent carry the same keys in the same order. The
schemas are compacted (no generated titles or null defaults) to keep
`tools/list` small.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)


def compact_schema(node: Any) -> Any:
    """Drop generated titles and empty defaults; fold `X | None` into a type list."""
    if isinstance(node, list):
        return [compact_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "title" and isinstance(value, str):
            continue
        if key == "default" and value in (None, ""):
            continue  # "optional" is already said by `required`
        if key in ("properties", "$defs"):
            out[key] = {name: compact_schema(schema) for name, schema in value.items()}
        else:
            out[key] = compact_schema(value)
    variants = out.get("anyOf")
    if (
        isinstance(variants, list)
        and variants
        and all(set(v) == {"type"} and isinstance(v["type"], str) for v in variants)
    ):
        out.pop("anyOf")
        out["type"] = [v["type"] for v in variants]
    return out


class _Model(BaseModel):
    # `register` would shadow a BaseModel attribute, so it is aliased.
    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)

    # Optional keys that are left out of the response when unset.
    _omit_if_none: ClassVar[frozenset[str]] = frozenset()

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:
        result: dict[str, Any] = compact_schema(
            super().model_json_schema(*args, **kwargs)
        )
        return result

    @model_serializer(mode="wrap")
    def _drop_unset(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        for key in self._omit_if_none:
            if data.get(key) is None:
                data.pop(key, None)
        return data


class Provenance(_Model):
    snapshot_date: str | None
    data_age_days: int | None
    stale: bool | None
    observatory_snapshot: str


class Match(_Model):
    score: float = Field(
        description="How the query string matched the name or LEI; not an "
        "assessment of the entity."
    )
    basis: str


class SimilarName(_Model):
    entry_id: str | None
    entity_name: str | None
    register_: str | None = Field(alias="register")
    member_state: str | None
    similarity: float
    label: str


class RegisterEntry(_Model):
    register_: str | None = Field(alias="register")
    entry_id: str | None
    entity_name: str | None
    lei: str | None
    member_state: str | None
    authority: str | None
    whitepaper_url: str | None
    format_class: str | None
    register_last_update: str | None
    esma_source_url: str | None
    match: Match | None = None

    _omit_if_none = frozenset({"match"})


class SearchedRegister(_Model):
    register_: str | None = Field(alias="register")
    fetched: bool = Field(description="false: the answer does not cover it.")
    entries: int = Field(description="Entries read, before the member_state filter.")
    entries_in_member_state: int | None = None
    fetch_error: str | None = None

    _omit_if_none = frozenset({"entries_in_member_state", "fetch_error"})


class Miss(_Model):
    """Why nothing matched: a fact about the snapshot, not about any entity."""

    kind: Literal["register_empty", "no_match_in_snapshot", "register_not_fetched"]
    detail: str
    fetch_error: str | None = None

    _omit_if_none = frozenset({"fetch_error"})


class AuthorityCount(_Model):
    authority: str | None
    entries: int


class SearchResponse(Provenance):
    total_matches: int
    offset: int
    results: list[RegisterEntry]
    truncated: bool
    next_offset: int | None
    similar_names: list[SimilarName] = Field(
        default_factory=list,
        description="Only when nothing matched: similarly spelt names, not matches.",
    )
    searched_registers: list[SearchedRegister] | None = Field(
        default=None,
        description="Only when nothing matched, a register_slug was given or a "
        "register was not fetched.",
    )
    miss: Miss | None = Field(default=None, description="Only when nothing matched.")
    contributing_authorities: list[AuthorityCount] | None = Field(
        default=None,
        description="With searched_registers, when ncasp is among them: who "
        "contributed its entries, before any filter.",
    )
    ncasp_note: str | None = None
    warnings: list[str] = Field(default_factory=list)
    notice: str

    _omit_if_none = frozenset(
        {"searched_registers", "miss", "contributing_authorities", "ncasp_note"}
    )


class RegisterTotal(_Model):
    register_: str | None = Field(alias="register")
    title: str | None
    entries: int
    fetched: bool | None
    esma_source_url: str | None


class SummaryResponse(Provenance):
    registers: list[RegisterTotal]
    whitepaper_format_coverage: dict[str, int]
    warnings: list[str] = Field(default_factory=list)
    notice: str


class ChangeRecord(_Model):
    # Changelog records pass through as published; new observatory fields stay.
    model_config = ConfigDict(
        extra="allow", serialize_by_alias=True, validate_by_name=True
    )

    snapshot_date: str | None = None
    register_slug: str | None = None
    change: str
    entry_id: str | None = None
    entity_name: str | None = None
    member_state: str | None = None
    wp_url: str | None = None
    detail: str | None = None
    still_listed: bool | None = Field(
        default=None, description="Whether the entry is in the latest snapshot."
    )
    field_diff_available: bool | None = Field(
        default=None,
        description="Only on 'changed' records: whether changed_fields names the "
        "fields that differ.",
    )

    _omit_if_none = frozenset({"still_listed", "field_diff_available"})


class SnapshotCounts(_Model):
    snapshot_date: str | None
    counts: dict[str, int]


class ChangesResponse(Provenance):
    total_changes: int
    counts_by_snapshot: list[SnapshotCounts] = Field(
        description="Change kinds per snapshot date over all pages, newest first."
    )
    offset: int
    changes: list[ChangeRecord]
    next_offset: int | None
    changelog_source: str
    field_diff_note: str | None = Field(
        default=None,
        description="Applies to records up to 2026-10-19 whose "
        "field_diff_available is false.",
    )
    warnings: list[str] = Field(default_factory=list)
    notice: str

    _omit_if_none = frozenset({"field_diff_note"})


class LintResponse(_Model):
    available: bool
    report: dict[str, Any]
    notice: str


class ClassifyResponse(_Model):
    available: bool
    classification: dict[str, Any] | None = None
    profile_schema: dict[str, Any] | None = None
    profile_json_schema: dict[str, Any] | None = None
    example_profile: dict[str, Any] | None = None
    hint: str | None = None
    notice: str

    _omit_if_none = frozenset(
        {
            "classification",
            "profile_schema",
            "profile_json_schema",
            "example_profile",
            "hint",
        }
    )
