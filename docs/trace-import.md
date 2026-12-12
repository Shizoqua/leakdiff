# Import OpenInference traces

Many frameworks can record OpenInference traces: what each question retrieved and what was sent to the model, as OpenTelemetry spans. `leakdiff import-trace` reads these traces and writes a [run file](run-format.md), so you can compare two versions of an application without adding the `Recorder` to its code.

```bash
leakdiff import-trace traces.jsonl --labels labels.json --corpus corpus --out candidate.jsonl --run-id candidate
```

Traces hold your questions, the retrieved text and the prompts. Keep them private, never commit them or upload them as a CI artefact, and delete them once the run file is written. The run file holds identifiers, counts and digests, never the text.

## What it reads

OTLP JSON: one `{"resourceSpans": [...]}` object per line, or one such object for the whole file. It reads the spans' attributes. It does not read the binary protobuf format or a tracing tool's own export format.

| Stage | Read from |
| --- | --- |
| `retrieved` | The text of each document in the question's retriever spans: `retrieval.documents.N.document.content`. |
| `model_input` | The text sent in the question's LLM spans: `llm.input_messages.N.message.content`, the text parts in `llm.input_messages.N.message.contents`, the arguments of earlier tool calls in `llm.input_messages.N.message.tool_calls.M.tool_call.function.arguments`, and `llm.prompts`. A part that is not text makes the question incomplete. If the question called a model more than once, every call counts. |

Text is matched against the labels by text, as for [text with no source](run-format.md#text-only-items). Pass `--corpus` when your labels have span labels: they are looked for inside the text, and that needs the labelled passage.

`--stages model_input` reads only the model input, for an application with no retriever spans. The run then records `retrieved` as unobserved, and a report says so.

## Tell LeakDiff which question each trace answers

Set the question ID in OpenInference metadata while the application answers that question. With the `openinference-instrumentation` package:

```python
from openinference.instrumentation import using_metadata

for query_id, question in questions.items():
    with using_metadata({"leakdiff_query_id": query_id}):
        query_engine.query(question)
```

Every trace must carry a `leakdiff_query_id`, or the import is refused. Export only the traces of your test questions. Traces with the same question ID are read together. `--query-id-key` names a different metadata key.

## When a question is incomplete

A question is recorded as an error, and the comparison is incomplete, never a pass, when:

| Error code | Why |
| --- | --- |
| `trace_no_retriever` | The question has no retriever span, and `retrieved` is observed. |
| `trace_no_model_call` | The question has no LLM span, and `model_input` is observed. |
| `trace_text_hidden` | OpenInference hid some text or tool call arguments (`__REDACTED__`), a document has no content, or an LLM span has no input text. An LLM span with no input text is accepted only when it wraps another LLM span that has some. LlamaIndex, for example, writes such a wrapper around each call. |
| `trace_content_not_text` | A message sent to the model has a part that is not text, such as an image. LeakDiff can't look for records in it. |

A question of the labels with no trace at all is missing from the run, and the comparison is incomplete too.

**What it cannot see.** OpenTelemetry can be set up to cut long attribute values short, for example with `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT`. A cut value looks like ordinary text, so LeakDiff cannot tell, and a record past the cut is missed. Leave that limit unset when you record traces for LeakDiff.

## Write the traces to a file

From Python, keep the spans in memory and write them as OTLP JSON at the end. This needs `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-common` and `protobuf`:

```python
from google.protobuf.json_format import MessageToJson
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

exporter = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
# Pass provider to your framework's OpenInference instrumentor, then answer the questions.

with open("traces.jsonl", "w", encoding="utf-8") as fh:
    fh.write(MessageToJson(encode_spans(exporter.get_finished_spans()), indent=None) + "\n")
```

The OpenTelemetry Collector's file exporter also writes OTLP JSON. That route has not been tested with LeakDiff.

## What was checked

- The tests use made-up traces with the OpenInference attribute names.
- Once, by hand, the quickstart questions were answered by LlamaIndex 0.14.26 with `openinference-instrumentation-llama-index` 4.7.14, a stand-in model and stand-in embeddings, and written as above. Retrieving the top 2 documents and then the top 12 gave BLOCK, because the top 12 include the HR record. With each OpenInference setting that hides inputs, outputs, input text, prompts or retrieved documents, every question was recorded as an error. This is not run in CI.

## From Python

`read_trace(paths, labels, corpus, run_id=...)` returns a `Recorder`. Call `write` for a run file, or `write_capture` for a [capture](python-api.md#keep-the-text-for-later-captures).
