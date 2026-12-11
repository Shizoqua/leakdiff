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

Raw captures of what a real pipeline retrieved are private. Review a run file or a report before you share it.
