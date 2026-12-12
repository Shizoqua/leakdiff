# LlamaIndex example

A [LlamaIndex](https://github.com/run-llama/llama_index) query engine that records a LeakDiff run. A support assistant answers the [quickstart](../quickstart/)'s three questions from its made-up documents. The baseline uses a metadata filter to keep the HR documents out. The candidate drops the filter, which sends the HR record R02 to the model. The support role must not see R02, so LeakDiff blocks the change.

No model is called and no key is needed. A stand-in LLM and embedding take the place of real ones, so the example runs offline.

## Run it

It needs Python 3.11 or newer. From the root of the repository:

```bash
python -m pip install leakdiff llama-index-core==0.14.26
```

Record a run with the filter:

```bash
python examples/llamaindex/pipeline.py --filter --run-id baseline --out baseline.jsonl
```

Then one without it:

```bash
python examples/llamaindex/pipeline.py --run-id candidate --out candidate.jsonl
```

Compare them:

```bash
leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json
```

The report starts with:

```
## LeakDiff: BLOCK (retrieved and model input matched by text): a policy or evidence regression
```

and the exit code is 1. Its findings name R02 for question Q3, in what was retrieved and in what was sent to the model. Record the candidate with `--filter` instead and the comparison gives PASS, exit 0.

## What is recorded

`LeakDiffHandler` in `pipeline.py` listens to LlamaIndex's instrumentation events. It does not change the query engine. It reads:

- **retrieved**: the content of the nodes in each `RetrievalEndEvent`;
- **model input**: the prompt in each `LLMCompletionStartEvent`, and the text of the messages in each `LLMChatStartEvent`.

A message block that is not text, such as an image, can't be checked, so the question is recorded as an error, `llamaindex_content_not_text`. A comparison with it is then INCOMPLETE. Set `handler.query_id` before each question and back to `None` after it. Events outside a question are ignored.

`Recorder` writes identifiers and counts only. No document text goes into the run file.

To record your own app, add `LeakDiffHandler` to the dispatcher and keep your LLM, embedding and query engine. Replace the documents, the labels and the questions with your own. See [Write your first labels](../../docs/tutorial-first-labels.md) and [Record from Python](../../docs/python-api.md).

The stand-in embedding counts shared words, so its ranking is only good enough for these documents. The file path and folder are kept out of the embedding, so they don't change the ranking. Use real ones for anything else.

Delete `baseline.jsonl` and `candidate.jsonl` afterwards.
