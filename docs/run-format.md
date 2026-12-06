# Run format: `need2know.run/1`

A run file is JSON Lines: one header line, then one line per query. Adapters write it where the raw content is available; the file itself holds no record values or retrieved text.

## Header

```json
{"kind": "header", "format": "need2know.run/1", "run_id": "pr-412",
 "system": {"retriever": "hermes-scout", "chunk_chars": 1200, "top_k": 5},
 "labels_sha256": "<sha256 of the canonical labels JSON>",
 "stages": {"retrieved": "observed", "model_input": "unobserved"}}
```

- `system` records the settings, so a report can say what changed. Login details in URLs are removed when the header is written.
- `labels_sha256` ties the derived IDs to one labels file. A comparison with different labels stops with exit code 2.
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
| `items` | What the stage held, by identifier, with offsets where known. `[]` means observed-empty. |
| `fields` | Field IDs whose spans or values were fully present in the stage |
| `records` | Record IDs with at least one complete disclosure set present |
| `evidence` | Evidence IDs present |
| `chars` | Characters held, de-duplicated by source offset |
| `role` | Optional; overrides the task's role from the labels |

A query that failed has `"status": "error"` and an optional `error_code` (lowercase letters, digits, `_ . -`; anything else is reported as `other`). It carries no message, which could hold content.

A query absent from the file is **missing**. Missing and errored queries are reported as incomplete, never as zero exposure.

## Derivation rules

- A span counts as present when every non-whitespace character in it was returned, after merging the returned intervals of each source. This is the frozen Stage C rule.
- A `text` match is case-folded and whitespace-collapsed, then searched within each item.
- Records are derived from fields with the labels' disclosure sets, so the run and the labels must match.
