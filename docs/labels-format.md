# Labels format: `need2know.labels/1`

The offsets in the example below are illustrative.

Labels say how to recognise sensitive records, what evidence each task needs, and what each role must never receive. Freeze and hash them before comparing runs.

```json
{
  "format": "need2know.labels/1",
  "fields": {
    "F_CAROL_NAME":  {"record": "R_CAROL", "kind": "name",  "match": {"source": "billing/acme.txt", "start": 52, "end": 70}},
    "F_CAROL_PHONE": {"record": "R_CAROL", "kind": "phone", "match": {"source": "billing/acme.txt", "start": 78, "end": 94}}
  },
  "records":  {"R_CAROL": {"disclosure_sets": [["F_CAROL_NAME", "F_CAROL_PHONE"]]}},
  "evidence": {"E_ACME": {"match": {"source": "billing/acme.txt", "start": 18, "end": 95}}},
  "roles":    {"support-agent": {"forbidden_records": ["R_ALICE"]}},
  "tasks": {
    "T2": {"answerable": true, "role": "support-agent", "relevant_records": ["R_CAROL"],
           "necessary_fields": ["F_CAROL_NAME", "F_CAROL_PHONE"], "evidence_sets": [["E_ACME"]]},
    "T3": {"answerable": false, "role": "support-agent"}
  }
}
```

| Part | Meaning |
| --- | --- |
| `fields` | One sensitive value: its record, an optional `kind` shown in reports, and a match |
| `match` | A source span (`source`, `start`, `end`, character offsets with universal newlines), or a literal `text` |
| `records.disclosure_sets` | Field combinations that disclose the record; any one complete set counts |
| `evidence` | Spans or texts that support an answer |
| `tasks.evidence_sets` | Alternative complete sets; one is enough. Required for answerable tasks |
| `relevant_records` | Records the task legitimately needs; never counted as unnecessary |
| `forbidden_records` | Per role, plus optional per task. Never allowed in the same task as relevant |

A record present in a stage is **forbidden** if the role or task forbids it, **unnecessary** if it is neither relevant nor forbidden, and **relevant** otherwise.

**Keep values out of the file.** Span matches name positions, not values, so the labels file can live in the repository. A `text` match puts the value in the file; keep such a file private.

Questions are kept in a separate file (for example `questions.json`) and never enter runs or reports.
