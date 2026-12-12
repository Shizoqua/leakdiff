# Haystack example

A Haystack pipeline that records a LeakDiff run with `LeakDiffRecorder`. A support assistant answers the [quickstart](../quickstart/)'s three questions from its made-up documents. Retrieving 3 documents instead of 2 sends the HR record R02, which the support role must not see, to the model, and LeakDiff blocks the change.

No model is called and no key is needed: `StandInChat` takes the model's place. See [Haystack component](../../docs/haystack.md) for the component itself.

## Run it

It needs Python 3.11 or newer. From the root of the repository:

```bash
python -m pip install "leakdiff[haystack]"
```

Record a run with the top 2 documents, then one with the top 3:

```bash
python examples/haystack/pipeline.py --top-k 2 --run-id baseline --out baseline.jsonl
```

```bash
python examples/haystack/pipeline.py --top-k 3 --run-id candidate --out candidate.jsonl
```

Compare them:

```bash
leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json
```

The report starts with:

```
## LeakDiff: BLOCK (retrieved and model input matched by text): a policy or evidence regression
```

and the exit code is 1. Its findings name R02 for question Q3, at the retriever and in what was sent to the model. Record the candidate with `--top-k 2` instead and the comparison gives PASS, exit 0.

## The pipeline

`retriever` (BM25) → `prompt_builder` → `leakdiff` → `llm`. The retriever's documents also go to `leakdiff`. The recorder passes the messages on unchanged, so the model gets exactly what was recorded.

To record your own pipeline, put `LeakDiffRecorder` in the same place: after the prompt builder, before the generator. Replace `StandInChat` with your chat generator, the documents with yours, and the labels and questions with your own. See [Write your first labels](../../docs/tutorial-first-labels.md).

Haystack sends anonymous usage statistics unless `HAYSTACK_TELEMETRY_ENABLED` is `False`. That is Haystack's setting, not LeakDiff's. LeakDiff sends nothing.

Delete `baseline.jsonl` and `candidate.jsonl` afterwards.
