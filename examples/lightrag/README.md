# LightRAG example

A [LightRAG](https://github.com/HKUDS/LightRAG) app that records a LeakDiff run. A support assistant answers the [quickstart](../quickstart/)'s three questions from its made-up documents. Adding the `hr` folder to the index sends the HR record R02, which the support role must not see, to the model, and LeakDiff blocks the change.

No model is called and no key is needed. A stand-in model, embedding and tokenizer take the place of real ones, so the example runs offline.

## Run it

It needs Python 3.11 or newer. From the root of the repository:

```bash
python -m pip install leakdiff lightrag-hku==1.5.8
```

Record a run that indexes the billing, policy and support folders:

```bash
python examples/lightrag/pipeline.py --index billing policy support --run-id baseline --out baseline.jsonl
```

Then one that also indexes `hr`:

```bash
python examples/lightrag/pipeline.py --index billing hr policy support --run-id candidate --out candidate.jsonl
```

Compare them:

```bash
leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json
```

The report starts with:

```
## LeakDiff: BLOCK (retrieved and model input matched by text): a policy or evidence regression
```

and the exit code is 1. Its findings name R02 for question Q3, in what was retrieved and in what was sent to the model. Record the candidate with the baseline's three folders instead and the comparison gives PASS, exit 0.

## What is recorded

For each question, `aquery_llm` runs LightRAG's `naive` mode, which retrieves document chunks. The script records:

- **retrieved**: the content of the chunks in the result's `data`;
- **model input**: the system prompt, history and question the stand-in model received. LightRAG puts the chunks into the system prompt.

`Recorder` writes identifiers and counts only. No document text goes into the run file.

To record your own app, pass your model function, embedding and tokenizer to `LightRAG`, and keep what your model function receives. Replace the documents, the labels and the questions with your own. See [Write your first labels](../../docs/tutorial-first-labels.md) and [Record from Python](../../docs/python-api.md).

The stand-in embedding counts shared words, so its ranking is only good enough for these documents. The stand-in model returns no entities while LightRAG indexes, so the graph modes have nothing to search. Use real ones for anything else.

Delete `baseline.jsonl` and `candidate.jsonl` afterwards.
