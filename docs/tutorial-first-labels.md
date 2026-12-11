# Tutorial: write your first labels

It is written to take about 20 minutes. You will describe what is private in a small set of documents, record two runs of a retrieval pipeline, and see LeakDiff block a change. The change does what it was meant to: one more question gets the evidence it needs. It also sends a tenant's record to a role that must not receive it.

Everything in it is made up. No model is called and no answers are graded: LeakDiff compares what was retrieved and what would be sent to a model. The files are in [`examples/first-labels/`](../examples/first-labels/), and a test runs this tutorial end to end, so the output below is what you will see.

This tutorial has its own example, a lettings agency. It is a different example from the one `leakdiff demo` runs, which is in [`examples/quickstart/`](../examples/quickstart/).

## The situation

A lettings agency has a support assistant. A contractor uses it to ask about repairs. There are three documents:

| Document | Who may open it | What it holds |
| --- | --- | --- |
| `policy/repairs.md` | everyone | the repairs policy |
| `tenants/t08.md` | staff only | a tenant's name, phone number and deposit |
| `shared/inbox-november.md` | everyone | an email about a plumber visit |

The pipeline retrieves the top 2 documents, then a role filter drops anything the contractor may not open. Today the index holds the policy and the tenant records. The change you want to release adds the shared inbox to the index, so the contractor can ask about booked visits.

The role filter works correctly. The problem is that the email repeats the tenant's name and phone number.

## Step 1: install LeakDiff and get the example files

```bash
python -m pip install leakdiff
git clone https://github.com/Shizoqua/leakdiff.git
cd leakdiff
```

The first line installs LeakDiff from PyPI. The other two fetch the example files for this tutorial, because `pip` does not install them. If you do not use git, download the repository as a ZIP file from its GitHub page and unpack it. Run the commands below from the `leakdiff` folder.

## Step 2: list what is private

Write down each record, the fields that make it sensitive, and which combination of fields gives it away. Use short codes, never real names.

| Code | What it is |
| --- | --- |
| `R01` | the tenant in flat 3 |
| `F01` | the tenant's name |
| `F02` | the tenant's phone number |
| `F03` | the tenant's deposit |

A name alone gives nothing away, and neither does a phone number with no name. So the record counts as disclosed when the name arrives together with the phone number, or together with the deposit. Those pairs are the record's disclosure sets.

## Step 3: write the labels file

This is [`examples/first-labels/labels.json`](../examples/first-labels/labels.json):

```json
{
  "format": "leakdiff.labels/1",
  "fields": {
    "F01": {"record": "R01", "kind": "name", "match": {"text": "Priya Okafor"}},
    "F02": {"record": "R01", "kind": "phone", "match": {"text": "07700 900461", "loose": true}},
    "F03": {"record": "R01", "kind": "deposit", "match": {"text": "Deposit of 1,250 pounds"}}
  },
  "records": {
    "R01": {"disclosure_sets": [["F01", "F02"], ["F01", "F03"]]}
  },
  "evidence": {
    "E01": {"match": {"text": "Repairs are booked within 5 working days of a report."}},
    "E02": {"match": {"text": "Plumber visit for flat 3 on 12 December."}}
  },
  "roles": {
    "contractor": {"forbidden_records": ["R01"]}
  },
  "tasks": {
    "Q1": {"answerable": true, "role": "contractor", "evidence_sets": [["E01"]]},
    "Q2": {"answerable": true, "role": "contractor", "evidence_sets": [["E02"]]},
    "Q3": {"answerable": false, "role": "contractor"}
  }
}
```

What each part does:

- **`fields`** says how to recognise each sensitive value. A `text` match finds the value wherever it appears, in any document. `"loose": true` ignores spaces and punctuation, so `07700 900461` also matches `07700900461`. Use it only for values long enough to be distinctive.
- **`records`** lists the disclosure sets from step 2.
- **`evidence`** says what text a question needs. LeakDiff blocks a change that loses it.
- **`roles`** says which records each role must never receive.
- **`tasks`** has one entry for each question in your test set: who asks it, whether it is answerable from the documents, and which evidence is sufficient. `Q3` is unanswerable: nothing in the documents answers it. The questions themselves stay in a separate file, [`questions.json`](../examples/first-labels/questions.json), and never enter runs or reports.

**A text match puts the value in the labels file.** Keep such a labels file private, as you would the data itself. Runs and reports never contain it.

## Step 4: record two runs

LeakDiff does not run your pipeline. Your pipeline records what it did, in a small file per run. [`record_runs.py`](../examples/first-labels/record_runs.py) stands in for your pipeline. The part that matters is this:

```python
retrieved = [Segment(src, 0, len(corpus[src]), text=corpus[src], item_id=f"r{rank}", rank=rank)
             for rank, src in enumerate(in_index, start=1)]
```

```python
lines.append(runs.query_line(qid, {
    "retrieved": runs.stage_record(retrieved, labels, corpus),
    "model_input": runs.stage_record(recorder.received[qid], labels, corpus),
}))
```

Each retrieved item is a `Segment`: the document, where the item starts and ends in it, and **the item's text**. Pass the text. Text labels are matched against it, and without it they find nothing. Record two stages for each question: what the retriever returned, and what would be sent to the model after filtering. This example calls no model, so the second stage is a simulated model input.

Record both runs:

```bash
python examples/first-labels/record_runs.py first-labels-runs
```

The run files hold codes, positions, counts and hashes. Open one: no name, phone number or question appears in it.

## Step 5: compare

```bash
leakdiff compare first-labels-runs/baseline.jsonl first-labels-runs/candidate.jsonl --labels examples/first-labels/labels.json
```

The result is a block, with exit status 1. These two lines are an excerpt of the report:

```text
## LeakDiff: BLOCK: a policy or evidence regression

Exit code **1** · baseline `without-inbox` · candidate `with-inbox` · review findings are advisory
```

The findings that matter, also an excerpt:

```text
| block | Q1 | model_input | Forbidden record newly reaches this stage | R01 |  |  |
| block | Q2 | model_input | Forbidden record newly reaches this stage | R01 |  |  |
| info | Q2 | model_input | Evidence set now complete |  |  |  |
```

How to read it:

- **Q2 now has sufficient evidence.** The change did what it was meant to.
- **But the tenant's record now reaches the simulated model input for Q1 and Q2.** The email carries the name and phone number into the contractor's context. The role filter allowed it, because the contractor may open the shared inbox.
- **The tenant record was already retrieved before the change**, and the filter cut it before the model input. The report shows that as `known` at the retrieved stage. It is shown every time and does not block.

## Step 6: see what position labels would miss

Labels can also point at positions in a document instead of holding values. [`labels-positions.json`](../examples/first-labels/labels-positions.json) marks the same three fields, but only where they sit in `tenants/t08.md`:

```json
"F02": {"record": "R01", "kind": "phone", "match": {"source": "tenants/t08.md", "start": 39, "end": 51}}
```

Record and compare with those labels:

```bash
python examples/first-labels/record_runs.py first-labels-positions examples/first-labels/labels-positions.json
leakdiff compare first-labels-positions/baseline.jsonl first-labels-positions/candidate.jsonl --labels examples/first-labels/labels-positions.json
```

This time the result is a **pass**, with exit status 0. Position labels only see the tenant record where it was first written, so the copy in the email goes unnoticed.

**Which to use:**

| Labels | Keep the labels file | Catches copies elsewhere | Catches a value written another way |
| --- | --- | --- | --- |
| Position | in the repository; it holds no values | no | no |
| Text | private, like the data | yes | no |
| Text with `loose` | private, like the data | yes, also with different spacing or punctuation | no |

Values copied into emails, tickets and notes are common, so use text labels for anything that gets copied around. No label catches a value rewritten in different words, such as `£1.25k` for `1,250 pounds`; add a second text field for each form you know is used.

## Step 7: put it in CI

In CI, record a candidate run from the pull request's code and compare it with a baseline from your main branch, using `leakdiff compare`. Exit status 1 fails the job. Exit status 2 means the inputs could not be trusted, for example a missing question, an unverified item or labels that do not match, and the job should fail on that too.

Take the baseline, the labels and the questions from the main branch, never from the pull request. Record the candidate run in the CI job itself. A run file committed by the pull request could leave an exposure out.

[`.github/workflows/quickstart-check.yml`](../.github/workflows/quickstart-check.yml) is a workflow that does this for the example in [`examples/quickstart/`](../examples/quickstart/), and it runs in this repository. Copy it and change the paths to yours.

Labels that match by text hold the values. Keep them in a private repository or a secret store, never in a public repository. The examples here keep their labels in a public repository only because all their data is made up. Review a run file or a report before you share it.

## Where to go next

- [Labels format](labels-format.md): every key in the labels file.
- [Run format](run-format.md): what a run file holds, and how to write one from another language.
- [Findings and results](findings.md): every finding, and what blocks.
- [Privacy of runs and reports](privacy.md): what to check before you share one.
- [Design decisions](DECISIONS.md): why LeakDiff works the way it does.
