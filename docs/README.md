# LeakDiff docs

Start with the [README](../README.md), then run `leakdiff demo`.

| Page | What it covers |
| --- | --- |
| [Windows PowerShell guide](windows.md) | Install LeakDiff, run the demo and check exit statuses in PowerShell. |
| [Write your first labels](tutorial-first-labels.md) | A worked example, from a corpus to a blocked change. |
| [Findings and results](findings.md) | The three results, the two stages and all fourteen findings. |
| [Labels format](labels-format.md) | `leakdiff.labels/1`: fields, records, disclosure sets, evidence, tasks and roles. |
| [Run format](run-format.md) | `leakdiff.run/1`: what a run file holds and how to write one from any language. |
| [Schemas and conformance](schemas.md) | A JSON Schema for each format, the conformance set, and what a schema cannot check. |
| [Record from Python](python-api.md) | The `Recorder`, text with no source, captures and `compare_files`. |
| [Import OpenInference traces](trace-import.md) | Turning the traces many frameworks record into a run file, and when a question is incomplete. |
| [Privacy of runs and reports](privacy.md) | What each file holds, what to check before sharing, and the allowed settings. |
| [GitHub Action](github-action.md) | Comparing two runs in a workflow, with the result in the job summary. |
| [Hermes Scout](hermes-scout.md) | Turning saved Hermes Scout searches into a run file. |
| [Haystack component](../integrations/haystack/README.md) | `leakdiff-haystack`: recording runs inside a Haystack pipeline with `LeakDiffRecorder`. Not published on PyPI yet. |
| [Hermes Agent plugin](../hermes_leakdiff/README.md) | Recording runs inside Hermes Agent with `/leakdiff record`, and comparing them. |
| [Design decisions](DECISIONS.md) | The main choices, why each was made and what it costs. |

Runnable examples are in [`examples/`](../examples/).
