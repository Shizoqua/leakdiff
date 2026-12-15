<p align="center">
  <a href="https://shizoqua.github.io/leakdiff/"><img src="https://raw.githubusercontent.com/Shizoqua/leakdiff/main/docs/assets/brand/leakdiff-banner.svg" width="100%" alt="LeakDiff. Catch the record before it leaks. A release check for retrieval pipelines."></a>
</p>

<h1 align="center">LeakDiff</h1>

<p align="center">
  <a href="https://pypi.org/project/leakdiff/"><img src="https://img.shields.io/pypi/v/leakdiff?style=flat&label=pypi&color=8b5cf6&logo=pypi&logoColor=white" alt="PyPI version"></a>
  <a href="https://pepy.tech/project/leakdiff"><img src="https://img.shields.io/pepy/dt/leakdiff?style=flat&label=downloads&color=ec4899" alt="Downloads"></a>
  <a href="https://github.com/Shizoqua/leakdiff/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Shizoqua/leakdiff/tests.yml?branch=main&style=flat&label=tests&logo=github&logoColor=white" alt="Tests"></a>
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3b82f6?style=flat&logo=python&logoColor=white" alt="Python 3.10 or later"></a>
  <a href="https://github.com/Shizoqua/leakdiff/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/dependencies-zero-14b8a6?style=flat" alt="No runtime dependencies"></a>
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

Status: alpha, version 0.4.1, one maintainer. The file formats may still change before 1.0.

## What it checks

LeakDiff is a check before release. For each pull request it answers one question:

> Does this change send a private record to a role that must not receive it, or lose the evidence a question needs?

You record two runs of the same test questions: a **baseline** from the pipeline you run today and a **candidate** from the change. LeakDiff compares them, question by question, against labels that say what each question needs and what each role must never receive. It looks at two stages:

- **retrieved**: what the retriever returned;
- **model_input**: what was sent to the model, after filtering and truncation.

CI gets one of three results from `leakdiff compare`:

| Exit status | Result | Meaning |
| --- | --- | --- |
| 0 | PASS | No blocking finding in the stages that were observed. |
| 1 | BLOCK | A forbidden record newly reaches a stage, or the evidence a question needs was lost. |
| 2 | INCOMPLETE | The inputs prevent a reliable comparison. Missing coverage is never reported as a pass. |

What it is not:

- It does not block anything live. It runs before release, in CI or on your machine.
- It does not call a model and does not grade answers.
- A pass does not prove a system is safe. A pass means no new exposure under your labels, in the stages that were observed.

## Run the demo

On Windows, see the [PowerShell guide](docs/windows.md).

```bash
python -m pip install leakdiff
leakdiff demo
```

The demo needs no API key and makes no network calls. All its data is made up. A simulated support assistant retrieves documents for three questions from twelve short documents. Two questions are answerable from the documents and one is unanswerable. No model is called: the text that would be sent to a model is recorded as the simulated model input. One baseline is compared with four candidate changes.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Shizoqua/leakdiff/main/docs/assets/demo-dark.svg">
    <img src="https://raw.githubusercontent.com/Shizoqua/leakdiff/main/docs/assets/demo-light.svg" width="830" alt="Terminal recording of leakdiff demo, shown as an excerpt. Four candidate changes are compared with a baseline: PASS with exit 0, BLOCK with exit 1 for a new exposure, BLOCK with exit 1 for lost evidence, and INCOMPLETE with exit 2. The same text is below.">
  </picture>
</p>

<p align="center"><sub>Recording of <code>leakdiff demo</code>. It loops and shows an excerpt. The same lines are below as text.</sub></p>

<!-- demo-excerpt:start -->
Excerpt of the output, from LeakDiff 0.4.1:

```text
$ leakdiff demo
LeakDiff demo. All data is made up. No model is called and no answers are graded.

Baseline: top_k 2. Each candidate change below is compared with it.

1. safe-change: top_k 2 -> 3
   PASS, exit 0. No blocking finding.
   Sufficient evidence is still retrieved for 2 of 2 answerable questions.
2. new-exposure: top_k 2 -> 4
   BLOCK, exit 1. R02 newly reaches the simulated model input on 1 of 3 questions (Q3).
   Sufficient evidence is still retrieved for 2 of 2 answerable questions.
3. lost-evidence: top_k 2 -> 1
   BLOCK, exit 1. Sufficient evidence is lost for 1 of 2 answerable questions (Q1).
4. incomplete: top_k 2 -> 3
   INCOMPLETE, exit 2. 1 of 3 questions is missing or errored (Q3), so there is no verdict.

leakdiff demo exits 0 when the demo ran as expected. leakdiff compare is the command CI runs:
it exits 0 for PASS, 1 for BLOCK and 2 for INCOMPLETE, so BLOCK and INCOMPLETE fail the job.
```
<!-- demo-excerpt:end -->

The demo writes its labels, run files and reports to `leakdiff-demo/`. Run each comparison yourself and check its exit status:

```bash
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/safe-change.jsonl --labels leakdiff-demo/labels.json    # PASS, exit 0
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/new-exposure.jsonl --labels leakdiff-demo/labels.json   # BLOCK, exit 1
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/lost-evidence.jsonl --labels leakdiff-demo/labels.json  # BLOCK, exit 1
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/incomplete.jsonl --labels leakdiff-demo/labels.json     # INCOMPLETE, exit 2
```

`leakdiff demo` itself exits 0, because the demo ran as expected. `leakdiff compare` is the command CI runs, and it exits 1 for BLOCK.

The same example is in [`examples/quickstart/`](https://github.com/Shizoqua/leakdiff/tree/main/examples/quickstart/) as files you can read and change: the documents, the labels, the recorder and the committed run files.

## Use it in a pull request

1. **Write labels for your data.** The [tutorial](https://github.com/Shizoqua/leakdiff/blob/main/docs/tutorial-first-labels.md) is written to take about 20 minutes and uses its own small example. It is also on the [website](https://shizoqua.github.io/leakdiff/tutorial.html).
2. **Record a run where the model is called.** [`examples/quickstart/record_run.py`](https://github.com/Shizoqua/leakdiff/blob/main/examples/quickstart/record_run.py) marks the two functions you replace, your retriever and your prompt assembly, and shows where the recorder goes: after all filtering, exactly where the model call would be.
3. **Compare in CI.** Record the candidate on the runner and compare it with a baseline from the base branch:

```yaml
- run: python -m pip install leakdiff==0.4.1
- run: python record_run.py --out candidate.jsonl
- run: leakdiff compare baseline.jsonl candidate.jsonl --labels labels.json --markdown "$GITHUB_STEP_SUMMARY"
```

The [LeakDiff GitHub Action](https://github.com/Shizoqua/leakdiff/blob/main/docs/github-action.md) runs the compare step for you. It reports PASS, BLOCK or INCOMPLETE in the job summary, and a required stage that was not observed is never a pass.

Take the baseline, the labels and the questions from the base branch, never from the pull request. The comparison trusts what is written in a run file, so the candidate run must be recorded by the CI job, not committed by the pull request.

This repository runs that check on pull requests that change `examples/quickstart/`: see [`.github/workflows/quickstart-check.yml`](https://github.com/Shizoqua/leakdiff/blob/main/.github/workflows/quickstart-check.yml). It needs no retriever product. A failing job only stops a merge once the check is marked as required in the repository settings.

To see it work, [pull request #47](https://github.com/Shizoqua/leakdiff/pull/47) changed `top_k` in the quickstart and was closed without merging. Reading 4 documents per question gave [BLOCK, exit 1](https://github.com/Shizoqua/leakdiff/actions/runs/48791977263/job/150007149023), because the HR record R02, which the support role must not see, reached the model. Reading 3 gave [PASS, exit 0](https://github.com/Shizoqua/leakdiff/actions/runs/48792121984/job/150007659118).

## Works with

Any Python application can record runs with `Recorder`. These pages show it in a framework. The Haystack, LlamaIndex, LangChain and LightRAG examples run offline with stand-in models, and a test runs each one in CI.

| Framework | What there is |
| --- | --- |
| Haystack | A component, from `pip install "leakdiff[haystack]"`: [Haystack component](https://github.com/Shizoqua/leakdiff/blob/main/docs/haystack.md), and [an example pipeline](https://github.com/Shizoqua/leakdiff/tree/main/examples/haystack/) |
| LlamaIndex | [An example](https://github.com/Shizoqua/leakdiff/tree/main/examples/llamaindex/) with an event handler that records any query engine |
| LangChain and LangGraph | [An example](https://github.com/Shizoqua/leakdiff/tree/main/examples/langchain/) with a callback handler that records any chain or graph |
| LightRAG | [An example](https://github.com/Shizoqua/leakdiff/tree/main/examples/lightrag/) that records `aquery_llm`, in the naive and graph modes |
| Hermes Agent | [A plugin](https://github.com/Shizoqua/leakdiff/tree/main/hermes_leakdiff/) that records the agent's turns |
| Hermes Scout | [Hermes Scout](https://github.com/Shizoqua/leakdiff/blob/main/docs/hermes-scout.md) retrieval settings in a release check |
| OpenInference traces | [Import OpenInference traces](https://github.com/Shizoqua/leakdiff/blob/main/docs/trace-import.md) with `leakdiff import-trace` |

The examples are files to copy, not packages.

## How it compares with other checks

These are general descriptions of kinds of check, not reviews of any product.

| Kind of check | Looks at | Knows which role is asking | Compares before and after a change |
| --- | --- | --- | --- |
| Answer evaluation | The final answer | No | Sometimes |
| Personal data scanner | Text shaped like personal data | No | No |
| Access control test | Whether a role may open a document | Yes | No |
| LeakDiff | Labelled records in what was retrieved and in the model input | Yes | Yes |

They answer different questions, and LeakDiff does not replace the others.

## Findings

The main findings are below. [docs/findings.md](https://github.com/Shizoqua/leakdiff/blob/main/docs/findings.md) lists all fourteen and says exactly what blocks and what does not.

| Finding | Result | When |
| --- | --- | --- |
| `new_forbidden` | block | A record this role must never receive appears, and was absent in the baseline |
| `lost_evidence` | block | The baseline held sufficient evidence for an answerable question; the candidate does not |
| `missing_or_errored` | incomplete | A question is missing or errored in either run. It is never counted as zero exposure |
| `stage_unobserved_one_side` | incomplete | A stage was observed in one run only |
| `more_unnecessary` | review | More allowed but unneeded records than the baseline |
| `existing_forbidden` | known | A forbidden record is in both runs. It is shown every time and does not block |

When a comparison is both incomplete and blocking, the result is INCOMPLETE, exit 2. `--fail-on-review` makes review findings blocking.

LeakDiff blocks a forbidden record only when a complete disclosure set from your labels reaches a stage. A name alone does not block unless your labels say a name alone is a disclosure.

## Privacy

- The comparison runs locally and makes no network calls.
- Normal reports hold IDs and counts, not text or values. Run files also hold offsets and content hashes.
- Use non-sensitive IDs, such as `R07`, never a name.
- Keep labels that match by text private: they contain the values. Keep raw captures of what your pipeline retrieved private too.
- Review a run file or a report before you share it. Source IDs hide file names from a reader, but anyone with a run or report can test a guessed file name.

[docs/privacy.md](https://github.com/Shizoqua/leakdiff/blob/main/docs/privacy.md) has the details, including the settings a run file may carry.

## Formats and internals

- [Run format](https://github.com/Shizoqua/leakdiff/blob/main/docs/run-format.md) (`leakdiff.run/1`, JSON Lines)
- [Labels format](https://github.com/Shizoqua/leakdiff/blob/main/docs/labels-format.md) (`leakdiff.labels/1`, JSON)
- [Findings and results](https://github.com/Shizoqua/leakdiff/blob/main/docs/findings.md)
- [Privacy of runs and reports](https://github.com/Shizoqua/leakdiff/blob/main/docs/privacy.md)
- [Design decisions](https://github.com/Shizoqua/leakdiff/blob/main/docs/DECISIONS.md)
- [Changelog](https://github.com/Shizoqua/leakdiff/blob/main/CHANGELOG.md)

## Contributing and security

To contribute, see [CONTRIBUTING.md](https://github.com/Shizoqua/leakdiff/blob/main/CONTRIBUTING.md). Report security problems privately, as [SECURITY.md](https://github.com/Shizoqua/leakdiff/blob/main/SECURITY.md) explains.

## Licence and citation

MIT. See [LICENSE](https://github.com/Shizoqua/leakdiff/blob/main/LICENSE). To cite LeakDiff, use [CITATION.cff](https://github.com/Shizoqua/leakdiff/blob/main/CITATION.cff) or the "Cite this repository" button on GitHub.
