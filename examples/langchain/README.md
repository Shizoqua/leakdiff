# LangChain example

A [LangChain](https://github.com/langchain-ai/langchain) retrieval chain that records a LeakDiff run. A support assistant answers the [quickstart](../quickstart/)'s three questions from its made-up documents. The baseline's retriever uses a filter to keep the HR documents out. The candidate drops the filter, which sends the HR record R02 to the model. The support role must not see R02, so LeakDiff blocks the change.

No model is called and no key is needed. A stand-in chat model and embedding take the place of real ones, so the example runs offline.

## Run it

It needs Python 3.11 or newer. From the root of the repository:

```bash
python -m pip install leakdiff langchain-core==1.9.4 numpy
```

The in-memory vector store needs `numpy`.

Record a run with the filter:

```bash
python examples/langchain/pipeline.py --filter --run-id baseline --out baseline.jsonl
```

Then one without it:

```bash
python examples/langchain/pipeline.py --run-id candidate --out candidate.jsonl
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

`LeakDiffCallback` in `pipeline.py` is a LangChain callback handler. Pass a new one for each question in the `callbacks` of `invoke`. It does not change the chain. It reads:

- **retrieved**: the content of the documents in `on_retriever_end`;
- **model input**: the text of the messages in `on_chat_model_start`, with the arguments of earlier tool calls in them, and the prompts in `on_llm_start`.

A content block that is not text, such as an image, can't be checked, so the question is recorded as an error, `langchain_content_not_text`. A comparison with it is then INCOMPLETE.

`Recorder` writes identifiers and counts only. No document text goes into the run file.

To record your own chain, pass `LeakDiffCallback` when you invoke it, and keep your chat model, embedding and retriever. Replace the documents, the labels and the questions with your own. See [Write your first labels](../../docs/tutorial-first-labels.md) and [Record from Python](../../docs/python-api.md).

The stand-in embedding counts shared words, so its ranking is only good enough for these documents. Use real ones for anything else.

Delete `baseline.jsonl` and `candidate.jsonl` afterwards.
