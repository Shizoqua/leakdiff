# Model boundary example

The same retrieval, recorded twice: once with a role filter in the prompt assembly, and once without it. The `retrieved` stage is identical in both runs. Only what would be sent to a model changes.

It shows why LeakDiff keeps two stages apart. A record can be retrieved and then filtered out before the model call. Removing that filter changes nothing in the retrieved stage and still exposes the record.

All data is made up, from [`../scout-demo/`](../scout-demo/). No model is called: the model input is the text the example would send.

```bash
python examples/boundary/demo.py boundary-demo
```

It writes `baseline.jsonl`, `candidate.jsonl` and `report.json` to the folder you name, prints the report and exits 1, because the result is BLOCK: a forbidden record newly reaches the model input stage. The report also lists the record as present in the retrieved stage of both runs, as a known finding.

`leakdiff.boundary` has the pieces used here: `build_context` assembles the text, and `BoundaryRecorder` records what was sent. For a recorder with the places to replace marked, see [`../quickstart/record_run.py`](../quickstart/record_run.py).
