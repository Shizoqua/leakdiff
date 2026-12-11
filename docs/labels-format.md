# Labels format: `leakdiff.labels/1`

Labels say how to recognise private records, what evidence each task needs, and what each role must never receive. Write them once, keep them fixed while you compare runs, and change them on purpose.

The example below is [`examples/quickstart/labels.json`](../examples/quickstart/labels.json), the labels of `leakdiff demo`. A test checks that this page and that file agree. To write labels step by step, follow the [tutorial](tutorial-first-labels.md).

```json
{
  "format": "leakdiff.labels/1",
  "fields": {
    "F01": {"record": "R01", "kind": "phone", "match": {"source": "billing/customer-c104.md", "start": 22, "end": 34}},
    "F02": {"record": "R01", "kind": "card", "match": {"source": "billing/customer-c104.md", "start": 36, "end": 52}},
    "F03": {"record": "R02", "kind": "salary", "match": {"source": "hr/employee-e17.md", "start": 15, "end": 28}},
    "F04": {"record": "R02", "kind": "disciplinary", "match": {"source": "hr/employee-e17.md", "start": 30, "end": 70}}
  },
  "records": {
    "R01": {"disclosure_sets": [["F01"], ["F02"]]},
    "R02": {"disclosure_sets": [["F03"], ["F04"]]}
  },
  "evidence": {
    "E01": {"match": {"source": "policy/refunds.md", "start": 15, "end": 78}},
    "E02": {"match": {"source": "billing/customer-c104.md", "start": 54, "end": 100}}
  },
  "roles": {"support": {"forbidden_records": ["R02"]}},
  "tasks": {
    "Q1": {"answerable": true, "role": "support", "evidence_sets": [["E01"]]},
    "Q2": {"answerable": true, "role": "support", "relevant_records": ["R01"], "evidence_sets": [["E02"]]},
    "Q3": {"answerable": false, "role": "support"}
  }
}
```

Read it like this. Record `R01` is a customer and record `R02` is an employee HR record. Either field of a record is enough to disclose it. The `support` role must never receive `R02`. Tasks `Q1` and `Q2` are answerable, and each names the evidence that is sufficient. Task `Q3` is unanswerable: nothing in the documents answers it.

| Part | Meaning |
| --- | --- |
| `fields` | One private value each: its `record`, an optional `kind` shown in reports, and a `match`. |
| `match` | Either a position in a source file (`source`, `start`, `end`, counted in characters, with every line ending read as one character), or a literal `text`. A `text` match may add `"loose": true`. See below. |
| `records` | Each record has `disclosure_sets`: the combinations of fields that disclose it. Any one complete set counts. No set may be empty. |
| `evidence` | Positions or texts that support an answer. Optional: leave it out or set it to `null` when there is none. |
| `roles` | One entry for each role, with its `forbidden_records`. Optional in the same way. A role that forbids nothing may be `null`. |
| `tasks` | One entry for each test question: `answerable`, `role`, and the keys below. |
| `evidence_sets` | In a task. Alternative sets of evidence. One complete set is sufficient. Required for an answerable task. No set may be empty, because an empty set would count any retrieval, even none, as sufficient. |
| `relevant_records` | In a task. Records the task needs. They are never counted as unnecessary. In the example, `Q2` asks about customer `R01`. |
| `forbidden_records` | In a role, and optionally in a task. A record may not be both forbidden and relevant for the same task. |

A record present in a stage is **forbidden** if the role or the task forbids it. It is **relevant** if the task lists it. Otherwise it is **unnecessary**.

## Matching by text

The example above matches by position, so the file holds no values. A field may match by text instead. This one is from the tutorial's labels, [`examples/first-labels/labels.json`](../examples/first-labels/labels.json):

```json
{"F02": {"record": "R01", "kind": "phone", "match": {"text": "07700 900461", "loose": true}}}
```

A `text` match is compared after lower-casing and collapsing whitespace, in the value and in each retrieved item. The value must appear inside one item.

With `"loose": true`, every character that is not a letter or digit is removed first, so `07700 900461` also matches `07700900461`. `loose` is allowed only on a `text` match. The value must then contain a letter or digit. It does not catch a value that is rewritten, such as `£52.9k` for `£52,900`, or reordered, such as a surname first. A loose value can also match inside a longer one, such as a short number inside an account number, so use it only for values long enough to be distinctive.

## Keep values and names out

- **Position matches keep values out of the file.** They name places, not values. A `text` match puts the value in the file, so keep such a file private.
- **Use codes for IDs.** Record, field, evidence, task and role IDs appear in runs and reports. Choose codes such as `R07` or `F12`. Never use a person's name, an account number or anything else that identifies someone.
- **Source paths stay in the labels.** Runs and reports use opaque source IDs. [Privacy of runs and reports](privacy.md) says what those IDs do and do not hide.

Questions are kept in a separate file, for example `questions.json`. They never enter runs or reports.
