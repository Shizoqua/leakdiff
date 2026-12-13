# LightRAG example

A [LightRAG](https://github.com/HKUDS/LightRAG) app that records a LeakDiff run. A support assistant answers the [quickstart](../quickstart/)'s three questions from its made-up documents. Adding the `hr` folder to the index sends the HR record R02, which the support role must not see, to the model, and LeakDiff blocks the change.

No model is called and no key is needed. A stand-in model, embedding and tokenizer take the place of real ones, so the example runs offline.

It works in all five of LightRAG's query modes: `naive`, and the graph modes `local`, `global`, `hybrid` and `mix`.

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

These runs use `naive` mode. To use a graph mode, add `--mode` with the same mode to both runs, for example `--mode mix`. The result is the same in every mode: BLOCK when `hr` is added, PASS when it is not.

## What is recorded

For each question, `aquery_llm` runs the chosen mode. The script records:

- **retrieved**: the content of the chunks in the result's `data`;
- **model input**: every request the stand-in model received for the question: the system prompt, history and question. LightRAG puts what it retrieved into the system prompt. In the graph modes the model is first asked for the question's keywords, and that request is recorded too.

In the graph modes the prompt also holds entities and relations. Their descriptions were written by the model from document chunks while LightRAG indexed, so a description can repeat a record's details in other words, which LeakDiff's text matching would not find. The script therefore traces each entity and relation in the result back to its source chunks, through LightRAG's `entity_chunks` and `relation_chunks` storage. It adds those chunks to what was retrieved and to what was sent to the model, so a record that a description was written from counts as reaching the model. This can count a record that the description left out. If a source chunk can't be found, the question is recorded as an error, `lightrag_source_not_found`, and a comparison with the run is INCOMPLETE.

`Recorder` writes identifiers and counts only. No document text goes into the run file.

To record your own app, pass your model function, embedding and tokenizer to `LightRAG`, and keep what your model function receives. Replace the documents, the labels and the questions with your own. See [Write your first labels](../../docs/tutorial-first-labels.md) and [Record from Python](../../docs/python-api.md).

The stand-in embedding counts shared words, so its ranking is only good enough for these documents. While LightRAG indexes, the stand-in model makes an entity of each chunk's title and of each longer word in it, and links them. It finds keywords by the same rule. Use real ones for anything else.

Delete `baseline.jsonl` and `candidate.jsonl` afterwards.
