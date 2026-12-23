# Guardrails: what "review-gated" means here

Every response carries its framing:

- **Register results** are facts from a public register, returned with the snapshot date. A `removed` change record means the entry left the register export; the export does not state why, and the `notice` of every change answer says that a disappearance does not by itself show a withdrawal. A `missing` record is provisional, and a `restored` record is an entry listed again. When the mirrored snapshot is older than the 10-day staleness threshold or undated, every register answer also says so in words in `warnings`, so neither a model nor a hurried reader has to notice the `stale` flag on its own.
- **Empty register answers** say why they are empty (`miss`): the register holds no entries, it was searched without a match, or the snapshot holds no data for it. None of the three is a statement about the entity. The `ncasp` register is non-exhaustive (Art. 110(1) MiCAR), so an answer that searched it without a match, or on its own, names the authorities that contributed entries and says that absence from it says nothing about an entity.
- **Lint and classification outputs** are candidate flags from deterministic rules, **pending human legal review**. Extraction artifacts exist.

The two prompts (`check_register_status`, `review_register_changes`) carry the same contract into the model's instructions: state the snapshot date, report the kind of miss and never describe a miss as "not authorised", treat `similar_names` as non-matches, never guess why an entry was removed, and end with the register `notice`. Search `match` scores and `similar_names` similarities describe string matching only, never the entity.

Nothing this server returns is a legal assessment of any entity or legal advice — that is a design contract, not a disclaimer. The text lives in the server instructions and in the `notice` field of each response (see `src/eu_reg_mcp/server.py`, `register.py`, `integrations.py`).
