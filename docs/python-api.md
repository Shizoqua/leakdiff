# Record from Python

Use this when your application is written in Python and you want to record a run where the model is called. The `Recorder` matches what each question retrieved and what was sent to the model against your labels, in memory, and writes a [run file](run-format.md). The run file holds identifiers, counts and digests. It never holds the text.

These names are new and not yet released. They will be in LeakDiff 0.3.0. LeakDiff 0.2.0 on PyPI does not have them.

## Record a run

This example records the quickstart's three questions as the support assistant would send them to its model. Run it from `examples/quickstart/`.

```python
from leakdiff import Recorder, compare_files, headline, load_labels, read_corpus

labels = load_labels("labels.json")
corpus = read_corpus("corpus")

rec = Recorder(labels, corpus, run_id="candidate", system={"top_k": 3}, observed=["model_input"])
for query_id in ("Q1", "Q2", "Q3"):
    sent = "Answer from these documents.\n\n" + corpus["policy/refunds.md"] + corpus["hr/employee-e17.md"]
    rec.record(query_id, model_input=sent)
rec.write("candidate-by-text.jsonl")
rec.clear()

baseline = Recorder(labels, corpus, run_id="baseline", observed=["model_input"])
for query_id in ("Q1", "Q2", "Q3"):
    baseline.record(query_id, model_input="Answer from these documents.\n\n" + corpus["policy/refunds.md"])
baseline.write("baseline-by-text.jsonl")

report = compare_files("baseline-by-text.jsonl", "candidate-by-text.jsonl", labels)
print(headline(report), "exit", report["exit_code"])
```

It prints `BLOCK (model input only, matched by text; retrieved unobserved): a policy or evidence regression exit 1`, because the candidate sends the HR record R02 to the support role.

- `observed` names the stages you record. Leave it out to record both, `retrieved` and `model_input`.
- A stage takes a list of `Segment` objects, a string or a list of strings. A `Segment` has a source path and a position in it. A string is text with no source. [Run format](run-format.md#text-only-items) says how labels are looked for in it.
- Use `Segment.of_text(text, truncated=True)` for text your host cut short. The comparison of that question is then incomplete, never a pass.
- `rec.error("Q2", "timeout")` records a question that failed. Only the code is kept.
- Recording a question twice, a question the labels do not define, or a role they do not register raises `InputError`.
- `rec.clear()` forgets everything recorded, including the text held in memory.

## Keep the text for later: captures

`rec.write_capture("capture.jsonl")` writes a `leakdiff.capture/1` file instead. It keeps the text, so you can match it against new labels later:

```bash
leakdiff import-capture capture.jsonl --labels labels.json --corpus corpus --out candidate.jsonl
```

A capture holds private text. Keep it on your own machine, never commit it or upload it as a CI artefact, and delete it once the run file is written.

## Compare from Python

`compare_files(baseline, candidate, labels)` returns the same report as `leakdiff compare --json`. Where the command line exits 2 for bad input, it raises `InputError`. `headline(report)` gives the first line of the Markdown report, and `to_markdown(report)` the whole report.

From another language, `leakdiff compare baseline.jsonl candidate.jsonl --labels labels.json --json -` prints the JSON report instead of the Markdown one.
