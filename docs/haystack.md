# Haystack component

`leakdiff.haystack` holds one Haystack component, `LeakDiffRecorder`. It records what each question retrieved and what was sent to the model, as a LeakDiff run. Record a run before a change and a run after it, and `leakdiff compare` blocks the change if it sends a private record to a role that must not see it.

The run file holds identifiers, counts and digests, never the text.

## Install

```bash
pip install "leakdiff[haystack]"
```

It needs Python 3.11 or newer and Haystack 3.6 or newer. The rest of LeakDiff does not use Haystack: `pip install leakdiff` installs no dependencies, and `import leakdiff` never loads the component.

## Record a run

[`examples/haystack/`](../examples/haystack/) is a pipeline you can run as it is, over made-up documents and with no model.

Put the recorder between the prompt builder and the model, and connect the retriever's documents to it as well. It passes the documents and messages on unchanged.

```python
from haystack import Pipeline
from leakdiff.haystack import LeakDiffRecorder

recorder = LeakDiffRecorder(labels="labels.json", corpus="corpus", run_id="candidate", system={"top_k": 5})

pipe = Pipeline()
pipe.add_component("retriever", retriever)
pipe.add_component("prompt_builder", prompt_builder)
pipe.add_component("leakdiff", recorder)
pipe.add_component("llm", chat_generator)
pipe.connect("retriever.documents", "prompt_builder.documents")
pipe.connect("retriever.documents", "leakdiff.documents")
pipe.connect("prompt_builder.prompt", "leakdiff.messages")
pipe.connect("leakdiff.messages", "llm.messages")

for query_id, question in questions.items():
    pipe.run({"retriever": {"query": question}, "prompt_builder": {"question": question},
              "leakdiff": {"query_id": query_id}})

recorder.write("candidate.jsonl")
```

Then compare it with a run recorded before the change:

```bash
leakdiff compare baseline.jsonl candidate.jsonl --labels labels.json
```

Exit 0 is PASS, 1 is BLOCK and 2 is INCOMPLETE. The labels say which records are private, which questions you ask and which role asks them. See [Write your first labels](tutorial-first-labels.md).

- For a generator that takes a text prompt, connect `prompt_builder.prompt` to `leakdiff.prompt`, and `leakdiff.prompt` to `llm.prompt`.
- `stages=["model_input"]` records only what was sent to the model. Then no documents are needed.
- `recorder.write_capture("capture.jsonl")` keeps the text instead, for matching against new labels later. A capture holds private text: keep it on your own machine.

## What it records

| Stage | Read from |
| --- | --- |
| `retrieved` | The `content` of each document the retriever returned. |
| `model_input` | The prompt, or every piece of text in the messages: text, reasoning, tool call arguments and tool results. |

Text is matched against the labels by text. Pass `corpus` when your labels have span labels: they are looked for inside the text, and that needs the labelled passage.

**When a question is incomplete.** A document with no text, or an image or file in a message, cannot be checked. That question is recorded as an error, `haystack_content_not_text`, and the comparison is incomplete, never a pass. A recorder that receives no documents, or no prompt or messages, for a stage it records raises `ValueError` instead of recording the stage as empty.

## Saved pipelines

Haystack loads a saved pipeline only from modules you trust. Allow this one when you load a pipeline that has the recorder:

```python
pipe = Pipeline.loads(text, allowed_modules=["leakdiff.haystack"])
```

## What was checked

The tests in `tests/test_haystack.py` run real Haystack 3.6.0 pipelines over LeakDiff's made-up quickstart documents, with stand-in models. A BM25 retriever with the top 2 documents, compared with an embedding retriever that returns all 12, gives BLOCK, because the second sends the HR record to the support role. They run in CI on the Python 3.14 jobs. The component has not been used in a production pipeline yet.

Haystack is made by deepset. LeakDiff is not made by or affiliated with deepset.
