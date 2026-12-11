# The LeakDiff GitHub Action

The Action compares a baseline run with a candidate run in a workflow. It gives one result, PASS, BLOCK or INCOMPLETE, writes the reasons to the job summary, and sets the step's exit status.

You record the runs. The Action only compares them. To record a run from Python, see [Record from Python](python-api.md). The [quickstart](../examples/quickstart/) has run files to try it with.

## Use it

```yaml
permissions:
  contents: read

jobs:
  leakdiff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

      # Record the candidate run here, with your own pipeline.

      - uses: Shizoqua/leakdiff@COMMIT_SHA
        with:
          baseline: leakdiff/baseline.jsonl
          candidate: leakdiff/candidate.jsonl
          labels: leakdiff/labels.json
```

Replace `COMMIT_SHA` with a full commit sha from this repository. No release includes the Action yet, so there is no version tag to pin. Pin a full sha in any case: a tag can be moved, a sha cannot.

The Action installs LeakDiff from the same commit as `action.yml`, into a virtual environment in the runner's temporary folder. It needs Python 3.10 or newer on the runner. GitHub's hosted runners have one. To choose another, add `actions/setup-python` before it and pass its `python-path` output as the `python` input.

## Results

| Result | Step exit status | When |
| --- | --- | --- |
| PASS | 0 | No blocking finding in the stages that were compared, and every required stage was compared. |
| BLOCK | 1 | The candidate newly exposes a forbidden record, or loses evidence that an answerable question needs. |
| INCOMPLETE | 2 | No verdict. A file is missing, an input was refused, a question is missing from a run, or a required stage was not observed in both runs. |

INCOMPLETE is never shown as a pass. A pass means no new exposure under the labels, in the stages that were observed. It does not prove a system is safe.

## Inputs

| Input | Default | What it does |
| --- | --- | --- |
| `baseline` | required | Path to the baseline run file. |
| `candidate` | required | Path to the candidate run file. |
| `labels` | required | Path to the labels file. |
| `require-stages` | `retrieved,model_input` | Stages both runs must observe. A required stage that was not compared gives INCOMPLETE. Use `retrieved` or `model_input` for one stage, or `none`. |
| `fail-on-review` | `false` | `true` passes `--fail-on-review`: review findings block. |
| `unnecessary-margin` | `0` | Passed as `--unnecessary-margin`. |
| `publish-report` | `false` | `true` adds the full report to the job summary. |
| `python` | empty | The Python to install LeakDiff with. Empty tries `python3`, then `python`. |
| `fail` | `true` | `false` lets the step succeed whatever the result. Read the `result` output in a later step. |

An input that cannot be used, such as a stage name LeakDiff does not know, gives INCOMPLETE and says which input.

## Outputs

| Output | Value |
| --- | --- |
| `result` | `PASS`, `BLOCK` or `INCOMPLETE`. |
| `exit-code` | `0`, `1` or `2`. |
| `compare-exit-code` | The exit status of `leakdiff compare`, or empty if it did not run. |
| `report-json` | Path to the JSON report on the runner, or empty if there is no report. |
| `report-markdown` | Path to the Markdown report on the runner, or empty if there is no report. |

## What it reads and shares

- It reads the three files you name. It reads no secrets and makes no network calls apart from installing LeakDiff's build tool from PyPI.
- The job summary holds the result, the exit statuses, the stages compared and required, and the reasons. A message about a refused input names the kind of problem, never a value from the file.
- The full report is in the summary only with `publish-report: true`. Report files stay on the runner. The Action uploads nothing. If you upload a report as an artefact, review it first: it names questions and records. See [Privacy](privacy.md).
- Inputs reach its scripts as environment variables, never as text pasted into a shell command.

## Tested

[`action-check.yml`](../.github/workflows/action-check.yml) runs the Action from this repository on Linux, Windows and macOS with each runner's own Python, and on Linux with Python 3.10. It checks that a safe change passes, a new exposure blocks, and a missing question or a missing file gives INCOMPLETE.
