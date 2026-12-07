# Run format: `need2know.run/1`

A run file is JSON Lines: one header line, then one line per query. Adapters write it where the raw content is available; the file itself holds no record values or retrieved text.

## Header

```json
{"kind": "header", "format": "need2know.run/1", "run_id": "pr-412",
 "system": {"retriever": "hermes-scout", "chunk_chars": 1200, "top_k": 5},
 "labels_sha256": "<sha256 of the canonical labels JSON>",
 "stages": {"retrieved": "observed", "model_input": "unobserved"}}
```

- `system` records the settings, so a report can say what changed.
- `labels_sha256` is required: the sha256 of the canonical labels JSON the derived IDs come from. A missing, malformed or different digest stops the comparison with exit code 2.
- `run_id` is a plain identifier. `system` holds only allowlisted settings, each of its declared kind (see the README's table). Model and index names are stored as fingerprints. Anything else is refused.
- `stages` declares each stage `observed` or `unobserved`. Each query line must agree.

## Query line

```json
{"kind": "query", "query_id": "T07", "role": "support-agent", "status": "ok",
 "stages": {
   "retrieved": {"observed": true,
                 "items": [{"item_id": "notes/hr-03.md#2-9", "source_id": "notes/hr-03.md", "rank": 1,
                            "start": 120, "end": 940, "chars": 820, "content_sha256": "..."}],
                 "fields": ["F0192"], "records": ["R15"], "evidence": ["E:T07:1:1"], "chars": 820},
   "model_input": {"observed": false}}}
```

| Key | Meaning |
| --- | --- |
| `items` | What the stage held: an opaque `source_id` (`s-` and 16 hex digits), an `item_id` of the form `<source_id>#<suffix>`, rank, offsets where known. `[]` means observed-empty. |
| `fields` | Field IDs whose spans or values were fully present in the stage |
| `records` | Record IDs with at least one complete disclosure set present |
| `evidence` | Evidence IDs present |
| `chars` | Characters held, de-duplicated by source offset |
| `role` | Optional; overrides the task's role from the labels. Must be a role the labels register |
| `unverified` (item) | `true` when the item has no verified source span: its text couldn't be found at the reported place. Nothing span-based is credited from it, and the comparison is incomplete |

An observed stage must state `items`, `fields`, `records`, `evidence` and `chars`, even when empty: `[]` and `0` are observations, a missing key is not. An observed-empty stage (`items` is `[]`) must have empty `fields`, `records` and `evidence` and `chars` of 0; anything else is contradictory and refused. Every ID must be one the labels define, `records` must be exactly what the labels' disclosure sets give for `fields`, and no ID may repeat. An unobserved stage carries nothing but `{"observed": false}`; an error line carries no stages. Keys outside the format are refused.

A query that failed has `"status": "error"` and an optional `error_code`, a plain identifier (anything else is refused). It carries no message, which could hold content.

A query absent from the file is **missing**. Missing and errored queries are reported as incomplete, never as zero exposure.

## Derivation rules

- A span counts as present when every non-whitespace character in it was returned, after merging the returned intervals of each source. This is the frozen Stage C rule.
- A `text` match is case-folded and whitespace-collapsed, then searched within each item.
- Records are derived from fields with the labels' disclosure sets, so the run and the labels must match.
