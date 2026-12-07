# need2know

**A release check for AI data exposure.** It answers one question for each pull request:

> Did this change make our AI assistant send more sensitive data to the model, and does it still have enough evidence to answer?

need2know compares a **baseline run** with a **candidate run**, query by query, against labels that say what each task needs and what each role must never receive. It reports by identifier only and gives CI one of three results.

| Exit code | Outcome | Meaning |
| --- | --- | --- |
| 0 | pass | No blocking finding. Review findings are advisory. |
| 1 | block | A forbidden record newly reaches a stage, or a complete evidence set was lost. |
| 2 | incomplete | The inputs prevent a reliable comparison: missing or errored queries, a stage observed in one run only, mismatched labels, invalid files. |

No runtime dependencies. Python 3.10 or later.

## Quick start

```bash
pip install need2know            # or: pip install -e . from a clone
need2know compare baseline.jsonl candidate.jsonl --labels labels.json \
    --json report.json --markdown report.md
```

For Hermes Scout users, `need2know export-scout` turns saved `hermes-scout search --json` outputs into a run file, and `examples/github-actions/` runs Scout with two settings files and compares them.

## What it checks

Each query is compared stage by stage, for every stage observed in **both** runs:

- **retrieved**: what the retriever returned;
- **model_input**: what actually crossed the model boundary, after filtering and truncation.

A Scout-only run observes retrieval and records the model input as unobserved; nothing is reported for a stage nobody observed. `need2know.boundary` provides a stand-in for the model call that records the final context, so an application can supply a real model-input stage.

| Finding | Severity | When |
| --- | --- | --- |
| `new_forbidden` | block | A record forbidden for this role or task appears that was absent in the baseline |
| `lost_evidence` | block | The baseline held a complete evidence set for an answerable task; the candidate doesn't |
| `missing_or_errored` | incomplete | A query is absent or errored in either run (never counted as zero exposure) |
| `unverified_content` | incomplete | Returned text couldn't be tied to the corpus at the reported place, so nothing was credited from it |
| `stage_unobserved_one_side` | incomplete | A stage is observed in one run only |
| `more_unnecessary` | review | More allowed-but-unnecessary records than the baseline, beyond `--unnecessary-margin` |
| `retrieved_not_sent` | review | Sensitive records retrieved but cut before the model input (candidate) |
| `existing_forbidden` | known | Forbidden data present in both runs: shown every time, never hidden, not blocking |
| `resolved_forbidden`, `gained_evidence`, `fewer_unnecessary` | info | Improvements |

Three states are kept apart: **observed-empty** (the stage held nothing), **unobserved** (no such stage), and **missing or errored**. A no-answer task with nothing retrieved passes.

`--fail-on-review` makes review findings blocking.

### What v0.1 blocks, and what it doesn't

- It blocks a **complete forbidden record**: every field of at least one of the record's configured disclosure sets reaches the stage. A forbidden record's fields arriving without a complete set (a name alone, say) don't block; choose disclosure sets with that in mind.
- It blocks the loss of a **complete evidence set** for an answerable task.
- It compares only stages observed in both runs, and only against one frozen labels file (the run header's `labels_sha256` must match).
- Inputs it can't trust make the result **incomplete** (exit 2), never pass: missing or errored queries, unregistered roles, annotations that don't follow from the labels, unverified text, or settings and identifiers outside the allowed forms.

## Privacy of reports and runs

Matching runs locally, where the content is available. Run files store derived IDs (fields, records, evidence), offsets, counts and content hashes; a hash is an identity check, not a detector. Reports and logs contain query IDs, record and field IDs, field kinds, source IDs and counts, never record values, retrieved text or questions.

Identifiers and settings are constrained so a value can't travel through them. IDs are short and plain (letters, digits and `_ . : # + = ~ -`; source and item IDs may also hold `/` and spaces). Settings are a flat set of numbers, booleans, short plain strings and URLs without login details or query strings. Anything else is refused with exit 2, and error messages name the file, line or key, never the value.

Two things stay on your machine or runner: labels that use `text` matches (they contain the values; prefer span matches), and raw retriever output.

## Formats

- [Run format](docs/run-format.md) (`need2know.run/1`, JSON Lines)
- [Labels format](docs/labels-format.md) (`need2know.labels/1`, JSON)
- [Stage C replay](docs/stagec-replay.md): reproducing a frozen study's results

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest
python -m pytest -q
```

Set `N2K_STAGEC_DIR` to the private Stage C harness folder to include the replay test. The end-to-end Scout test runs when `hermes-scout` is installed.

## Licence

MIT
