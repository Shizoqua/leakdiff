# Quickstart example

This folder is the example that `leakdiff demo` runs, as files you can read and change. The demo and this folder are kept equal by a test.

All data is made up. No model is called and no answers are graded. A simulated support assistant retrieves documents for three questions. Two questions are answerable from the documents and one is unanswerable. The text that would be sent to a model is recorded as the simulated model input.

The tutorial uses a different example, in [`examples/first-labels/`](../first-labels/).

## What is here

| File | What it is |
| --- | --- |
| `corpus/` | Twelve short documents. One is an employee HR record. |
| `labels.json` | What is private, what each question needs, and the rule: the `support` role must never receive record `R02`. |
| `questions.json` | The three questions, by query ID. Questions are kept apart from run files and reports. |
| `settings.json` | The settings the baseline is recorded with: `top_k` 2. |
| `record_run.py` | The pipeline and the recorder. Two functions are marked for you to replace. |
| `ci_check.py` | The check that the pull request workflow runs. See the last section. |
| `baseline.jsonl` | The baseline run, recorded with `settings.json`. |
| `safe-change.jsonl`, `new-exposure.jsonl`, `lost-evidence.jsonl`, `incomplete.jsonl` | Four candidate runs. |

## Record the runs

Run these from the root of the repository. `record_run.py` needs LeakDiff and nothing else.

```bash
python -m pip install leakdiff
python examples/quickstart/record_run.py --out runs/baseline.jsonl
python examples/quickstart/record_run.py --out runs/safe-change.jsonl --top-k 3
python examples/quickstart/record_run.py --out runs/new-exposure.jsonl --top-k 4
python examples/quickstart/record_run.py --out runs/lost-evidence.jsonl --top-k 1
python examples/quickstart/record_run.py --out runs/incomplete.jsonl --top-k 3 --skip Q3
```

Each file you get is the same as the committed one with that name.

## Compare each candidate with the baseline

```bash
leakdiff compare runs/baseline.jsonl runs/safe-change.jsonl --labels examples/quickstart/labels.json    # PASS, exit 0
leakdiff compare runs/baseline.jsonl runs/new-exposure.jsonl --labels examples/quickstart/labels.json   # BLOCK, exit 1
leakdiff compare runs/baseline.jsonl runs/lost-evidence.jsonl --labels examples/quickstart/labels.json  # BLOCK, exit 1
leakdiff compare runs/baseline.jsonl runs/incomplete.jsonl --labels examples/quickstart/labels.json     # INCOMPLETE, exit 2
```

| Candidate | Change | Result | Why |
| --- | --- | --- | --- |
| `safe-change` | `top_k` 2 to 3 | PASS, exit 0 | No blocking finding. Sufficient evidence is still retrieved for both answerable questions. |
| `new-exposure` | `top_k` 2 to 4 | BLOCK, exit 1 | Record `R02` newly reaches the simulated model input on one question. |
| `lost-evidence` | `top_k` 2 to 1 | BLOCK, exit 1 | Sufficient evidence is lost for one answerable question. |
| `incomplete` | `top_k` 2 to 3, with `Q3` left out | INCOMPLETE, exit 2 | A question is missing from the run, so there is no verdict. |

A pass means no new exposure under these labels, in the stages that were observed. It does not prove a system is safe.

## Use it on your own pipeline

Open `record_run.py`. Two functions are marked:

- `retrieve()` is the retriever. Replace it with yours.
- `build_prompt()` is the prompt assembly. Replace it with yours, including every filter and limit.

Leave the line marked `RECORD HERE` where it is. The recorder must stand exactly where the model call would be, after all filtering. If it is placed earlier, the run shows text that a later filter would have removed. If it is placed later, there is nothing to record.

Then write labels for your own data. The [tutorial](../../docs/tutorial-first-labels.md) shows how.

## The check on pull requests

[`.github/workflows/quickstart-check.yml`](../../.github/workflows/quickstart-check.yml) runs this comparison on pull requests that change this folder. It needs no retriever product, no key and no network access beyond installing Python.

What it trusts, and where each part comes from:

| Part | Comes from |
| --- | --- |
| `baseline.jsonl`, `labels.json`, `questions.json`, `corpus/` | The base branch |
| `ci_check.py`, which holds the policy: both stages are required | The base branch |
| LeakDiff itself | The base branch here. In your own repository, the pinned release |
| `record_run.py` and `settings.json`, the pipeline under test | The pull request |

It always reports one of these, in the job summary and in the log:

| Result | Job | When |
| --- | --- | --- |
| PASS | succeeds | No blocking finding, and both stages were observed in both runs. |
| BLOCK | fails | A forbidden record is newly exposed, or evidence is lost. |
| INCOMPLETE | fails | There is no verdict. The summary says why: the pull request changes the corpus, the labels or the questions; the base branch has no baseline; the candidate run was not recorded; a question or a stage is missing. |
| NOT RUN | succeeds | Only with bootstrap switched on, and only when the base branch has no baseline yet. It is said in words and is not a pass. Bootstrap is off by default. |

The summary records the exit status of `leakdiff compare` and the conclusion of the GitHub job. The full report is added only if you set `LEAKDIFF_PUBLISH_REPORT` to `"true"` in the workflow. Nothing is uploaded and no comment is posted.

To see it block, open a pull request that changes `top_k` in `settings.json` from 2 to 4.

Three limits, so that nobody reads more into it:

- **A failing job is not a required check.** The job stops a merge only if the repository lists it as a required check. GitHub also runs a pull request's own copy of the workflow file, so the file needs that protection too.
- **It catches mistakes.** The candidate run is recorded by the pull request's own code. A reviewer still has to read that code.
- **Its scope is one pipeline change.** A change to the corpus, the labels or the questions is reported as INCOMPLETE, because the baseline no longer describes the same test.

To use it in your own repository, copy this folder and the workflow file, then change one line of the workflow: the install line, which is marked. It becomes `python -m pip install leakdiff==0.3.0`.

Raw captures of what a real pipeline retrieved are private. Review a run file or a report before you share it.
