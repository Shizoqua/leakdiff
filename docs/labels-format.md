# Labels format: `leakdiff.labels/1`

The offsets in the example below are illustrative.

Labels say how to recognise sensitive records, what evidence each task needs, and what each role must never receive. Freeze and hash them before comparing runs.

```json
{
  "format": "leakdiff.labels/1",
  "fields": {
    "F05":  {"record": "R03", "kind": "name",  "match": {"source": "billing/acme.txt", "start": 52, "end": 70}},
    "F06": {"record": "R03", "kind": "phone", "match": {"source": "billing/acme.txt", "start": 78, "end": 94}}
  },
  "records":  {"R03": {"disclosure_sets": [["F05", "F06"]]}},
  "evidence": {"E_ACME": {"match": {"source": "billing/acme.txt", "start": 18, "end": 95}}},
  "roles":    {"support-agent": {"forbidden_records": ["R01"]}},
  "tasks": {
    "T2": {"answerable": true, "role": "support-agent", "relevant_records": ["R03"],
           "necessary_fields": ["F05", "F06"], "evidence_sets": [["E_ACME"]]},
    "T3": {"answerable": false, "role": "support-agent"}
  }
}
```

| Part | Meaning |
| --- | --- |
| `fields` | One sensitive value: its record, an optional `kind` shown in reports, and a match |
| `match` | A source span (`source`, `start`, `end`, character offsets with universal newlines), or a literal `text`. A `text` match may add `"loose": true` (see below) |
| `records.disclosure_sets` | Field combinations that disclose the record; any one complete set counts. No set may be empty |
| `evidence` | Spans or texts that support an answer. Optional: omit it or set it to `null` when there is none; otherwise it must be an object |
| `roles` | One entry per role with its `forbidden_records`. Optional in the same way. A role entry must be an object, or `null` for a role that forbids nothing |
| `tasks.evidence_sets` | Alternative complete sets; one is enough. Required for answerable tasks. Omitted, `null` or `[]` means no sets; no set may be empty, since an empty set would count any retrieval, even none, as sufficient |
| `relevant_records` | Records the task legitimately needs; never counted as unnecessary |
| `forbidden_records` | Per role, plus optional per task. Never allowed in the same task as relevant |

A record present in a stage is **forbidden** if the role or task forbids it, **unnecessary** if it is neither relevant nor forbidden, and **relevant** otherwise.

**Text matches.** A `text` match is case-folded and whitespace is collapsed, in the value and in each retrieved item, and the value must appear inside one item. With `"loose": true`, both are case-folded and every character that is not a letter or digit is removed first, so `07700 900226` also matches `07700900226`, and `TEST-ACC-66035` also matches `TEST-ACC 66035`. `loose` is allowed only on a `text` match, must be `true` or `false`, and the value must then contain a letter or digit. It does not catch a value that is rewritten (`£52.9k` for `£52,900`) or reordered (a surname first). A loose value can also match inside a longer one, such as a short number inside an account number, so use it only for values long enough to be distinctive.

**Keep values out of the file.** Span matches name positions, not values, so the labels file can live in the repository. A `text` match puts the value in the file; keep such a file private.

**Use codes, not names, for IDs.** Record, field, evidence, task and role IDs appear in runs and reports. Choose codes such as `R07` or `F12`; never a person's name, an account number or anything else that identifies someone. Source paths stay in the labels file only; runs and reports use opaque source IDs.

Questions are kept in a separate file (for example `questions.json`) and never enter runs or reports.
