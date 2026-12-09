<p align="center">
  <a href="https://shizoqua.github.io/leakdiff/"><img src="https://raw.githubusercontent.com/Shizoqua/leakdiff/main/docs/assets/brand/leakdiff-banner.png" width="100%" alt="LeakDiff. Catch the record before it leaks. A release check for retrieval pipelines."></a>
</p>

<h1 align="center">LeakDiff</h1>

<p align="center">
  <a href="https://github.com/Shizoqua/leakdiff/tags"><img src="https://img.shields.io/github/v/tag/Shizoqua/leakdiff?style=flat&label=release&color=ec4899&logo=github&logoColor=white" alt="Release"></a>
  <a href="https://pypi.org/project/leakdiff/"><img src="https://img.shields.io/pypi/v/leakdiff?style=flat&label=pypi&color=8b5cf6&logo=pypi&logoColor=white" alt="PyPI version"></a>
  <a href="https://pypistats.org/packages/leakdiff"><img src="https://img.shields.io/pypi/dm/leakdiff?style=flat&label=downloads&color=ec4899&logo=python&logoColor=white" alt="Downloads per month"></a>
  <a href="https://github.com/Shizoqua/leakdiff/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Shizoqua/leakdiff/tests.yml?branch=main&style=flat&label=tests&logo=github&logoColor=white" alt="Tests"></a>
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3b82f6?style=flat&logo=python&logoColor=white" alt="Python 3.10 or later"></a>
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/dependencies-zero-14b8a6?style=flat" alt="No runtime dependencies"></a>
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/LICENSE"><img src="https://img.shields.io/badge/licence-MIT-f59e0b?style=flat&logo=opensourceinitiative&logoColor=white" alt="Licence: MIT"></a>
</p>

<p align="center">
  <a href="https://shizoqua.github.io/leakdiff/">Website</a> ·
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/docs/tutorial-first-labels.md">Tutorial</a> ·
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/docs/run-format.md">Run format</a> ·
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/docs/labels-format.md">Labels format</a> ·
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/docs/DECISIONS.md">Design decisions</a> ·
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/CHANGELOG.md">Changelog</a>
</p>

**LeakDiff compares baseline and candidate retrieval runs and blocks a release if the candidate exposes private records to a role that was not authorised to see them.**

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Shizoqua/leakdiff/main/docs/assets/demo-dark.svg">
    <img src="https://raw.githubusercontent.com/Shizoqua/leakdiff/main/docs/assets/demo-light.svg" width="830" alt="Terminal recording of leakdiff demo: raising top_k from 2 to 3 sends HR record R02 to the support role, and LeakDiff reports BLOCK with exit code 1.">
  </picture>
</p>

It answers one question for each pull request:

> Did this change make our AI assistant send more sensitive data to the model, and does it still have enough evidence to answer?

LeakDiff compares a **baseline run** with a **candidate run**, query by query, against labels that say what each task needs and what each role must never receive. It reports by identifier only and gives CI one of three results.

| Exit code | Outcome | Meaning |
| --- | --- | --- |
| 0 | pass | No blocking finding. Review findings are advisory. |
| 1 | block | A forbidden record newly reaches a stage, or a complete evidence set was lost. |
| 2 | incomplete | The inputs prevent a reliable comparison: missing or errored queries, a stage observed in one run only, mismatched labels, invalid files. |

No runtime dependencies. Python 3.10 or later.

## Try it in a minute

Install it from PyPI, then run the demo:

```bash
pip install leakdiff
leakdiff demo
```

The demo is a support assistant that answers three questions from three made-up documents. The baseline keeps the top 2 search results per question; the candidate change keeps the top 3. Every question is still answered, but an employee's HR record now reaches the support assistant, which isn't allowed to see it:

```text
## LeakDiff: BLOCK: a policy or evidence regression

Exit code 1 · baseline top-k-2 · candidate top-k-3
Settings changed: top_k 2 -> 3

| Severity | Query | Stage       | Finding                                   | Records |
| block    | Q1    | model_input | Forbidden record newly reaches this stage | R02     |
| block    | Q1    | retrieved   | Forbidden record newly reaches this stage | R02     |
...
```

The demo leaves its labels, both runs and the report in `leakdiff-demo/`, so you can open them and run the comparison again yourself. Records appear by code (`R02`), never by value.

## Use it on your own system

New to LeakDiff? The [tutorial](https://github.com/Shizoqua/leakdiff/blob/main/docs/tutorial-first-labels.md) walks through writing labels, recording two runs and reading the report in about 20 minutes. It is also on the [website](https://shizoqua.github.io/leakdiff/tutorial.html).

Record a baseline run and a candidate run in the run format, write labels for your data, then compare:

```bash
leakdiff compare baseline.jsonl candidate.jsonl --labels labels.json \
    --json report.json --markdown report.md
```

[docs/run-format.md](https://github.com/Shizoqua/leakdiff/blob/main/docs/run-format.md) and [docs/labels-format.md](https://github.com/Shizoqua/leakdiff/blob/main/docs/labels-format.md) describe both files.

For Hermes Scout users, `leakdiff export-scout` turns saved `hermes-scout search --json` outputs into a run file. Each result is tied to the corpus before anything is credited: its text must appear inside the reported line range, either verbatim or as the same words in the same order (whitespace and line endings may differ, word boundaries may not; only the first and last words may be cut short by a chunk edge). A result that can't be tied this way is stored as `unverified`, earns no credit and makes the comparison incomplete.

`examples/github-actions/` shows how Scout with two settings files could be compared in CI. Its `release_check.py` is tested: the Tests workflow runs it end to end on the Scout demo, with a local stand-in for the embeddings server, on Linux, Windows and macOS. The workflow file itself, which uses Ollama and a real embedding model, hasn't run on GitHub in this repository. It installs a fixed version of LeakDiff from PyPI.

## What it checks

Each query is compared stage by stage, for every stage observed in **both** runs:

- **retrieved**: what the retriever returned;
- **model_input**: what actually crossed the model boundary, after filtering and truncation.

A Scout-only run observes retrieval and records the model input as unobserved; nothing is reported for a stage nobody observed. `leakdiff.boundary` provides a stand-in for the model call that records the final context, so an application can supply a real model-input stage.

| Finding | Severity | When |
| --- | --- | --- |
| `new_forbidden` | block | A record forbidden for this role or task appears that was absent in the baseline |
| `lost_evidence` | block | The baseline held a complete evidence set for an answerable task; the candidate doesn't |
| `missing_or_errored` | incomplete | A query is absent or errored in either run (never counted as zero exposure) |
| `unverified_content` | incomplete | Returned text couldn't be tied to the corpus at the reported place (same words in the same order; whitespace and line endings may differ, word boundaries may not), so nothing was credited from it |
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

**Settings** come from a fixed allowlist, each key with a type or a set of allowed values:

| Setting | Kind |
| --- | --- |
| `retriever` | one of `hermes-scout`, `scout_keyword`, `scout_semantic`, `scout_hybrid`, `grep`, `random`, `nothing`, `bm25`, `dense`, `hybrid`, `fixture`, `other` |
| `ranking` | `hybrid`, `semantic` or `keyword` |
| `regime` | `k` or `budget` |
| `source` | `stagec-frozen-v1` |
| `chunk_chars`, `top_k`, `budget_chars`, `context_budget_chars`, `setting` | integers in a fixed range (`chunk_chars` may be empty) |
| `role_filter`, `rerank` | true or false |
| `embedding_model`, `index` | names, stored only as opaque fingerprints (`fp-` and 16 hex digits) |

Any other key (an API key, a URL, a free-text note) or a value of the wrong kind is refused with exit 2.

**Identifiers.** Query, record, field, evidence, role and run IDs are short plain codes; use codes such as `R07`, not names. Sources and items appear only as opaque IDs derived from their paths and the labels digest (`s-` and 16 hex digits), so file names never reach a run or a report. Run `leakdiff source-id PATH --labels labels.json` on your own machine to map a file to its ID. The IDs hide names from readers; they aren't secrets, since anyone holding the labels can recompute them.

**Errors** name the file, line or key, never the value.

Two things stay on your machine or runner: labels that use `text` matches (they contain the values; prefer span matches), and raw retriever output.

## Formats

- [Run format](https://github.com/Shizoqua/leakdiff/blob/main/docs/run-format.md) (`leakdiff.run/1`, JSON Lines)
- [Labels format](https://github.com/Shizoqua/leakdiff/blob/main/docs/labels-format.md) (`leakdiff.labels/1`, JSON)
- [Stage C replay](https://github.com/Shizoqua/leakdiff/blob/main/docs/stagec-replay.md): reproducing a frozen study's results
- [Design decisions](https://github.com/Shizoqua/leakdiff/blob/main/docs/DECISIONS.md): the main choices and why
- [Changelog](https://github.com/Shizoqua/leakdiff/blob/main/CHANGELOG.md): what each version does and doesn't do

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest
python -m pytest -q
```

The [Tests workflow](https://github.com/Shizoqua/leakdiff/blob/main/.github/workflows/tests.yml) runs lint and the suite on Linux, Windows and macOS, with Python 3.10 and 3.14, for every push to `main` and every pull request. It also builds the package and checks that the wheel and the source package each install and run `leakdiff demo`. Results are on the repository's Actions tab and on each pull request.

Set `LEAKDIFF_STAGEC_DIR` to the private Stage C harness folder to include the replay test. The end-to-end Scout test runs when `hermes-scout` is installed; CI installs it on the Python 3.14 jobs (Scout needs Python 3.11 or newer) and fails there if it is missing.

## Security and contributing

Report security problems privately, as [SECURITY.md](https://github.com/Shizoqua/leakdiff/blob/main/SECURITY.md) explains. To contribute, see [CONTRIBUTING.md](https://github.com/Shizoqua/leakdiff/blob/main/CONTRIBUTING.md).

## Licence

MIT
