# First labels example

The files for the tutorial, [Write your first labels](../../docs/tutorial-first-labels.md). Follow the tutorial: it explains each file and each command.

This is a different example from `leakdiff demo` and [`../quickstart/`](../quickstart/). It is a lettings agency with a contractor role, and it is here to teach how labels are written.

All data is made up. No model is called: the model input is the text the example would send.

| File | What it is |
| --- | --- |
| `corpus/` | Three short documents: a repairs policy, a tenant record and a shared inbox. |
| `labels.json` | Labels that match by text. They hold the values, so a real file like this stays private. |
| `labels-positions.json` | The same labels, matching by position. They hold no values. |
| `questions.json` | The three questions, by query ID. |
| `record_runs.py` | Records a baseline run and a candidate run. It stands in for your own pipeline. |

```bash
python examples/first-labels/record_runs.py first-labels-runs
leakdiff compare first-labels-runs/baseline.jsonl first-labels-runs/candidate.jsonl --labels examples/first-labels/labels.json
```

The result is BLOCK, exit 1. The tutorial explains why, and why the position labels give a different result.
