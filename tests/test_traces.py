"""`leakdiff import-trace` and `read_trace`: OpenInference traces in OTLP JSON.

The traces here are made up. They use the attribute names of the OpenInference semantic conventions
and the OTLP JSON layout the OpenTelemetry Collector's file exporter writes.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from leakdiff import InputError, compare_files, load_labels, read_corpus, read_trace
from leakdiff.cli import main
from leakdiff.runs import load_run

ROOT = Path(__file__).resolve().parents[1]
QS = ROOT / "examples" / "quickstart"

pytestmark = pytest.mark.skipif(not QS.is_dir(), reason="examples/ is only in a repository checkout")

QUESTIONS = ("Q1", "Q2", "Q3")
SECRET = "made-up-secret-marker-5521"


@pytest.fixture()
def qs():
    return load_labels(QS / "labels.json"), read_corpus(QS / "corpus")


def _attr(key: str, value) -> dict:
    if isinstance(value, list):
        return {"key": key, "value": {"arrayValue": {"values": [{"stringValue": v} for v in value]}}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    return {"key": key, "value": {"stringValue": value}}


def _span(trace_id: str, n: int, kind: str | None, attrs: dict, query_id: str | None = None,
          metadata: dict | None = None, parent: int | None = None) -> dict:
    attrs = dict(attrs)
    if kind is not None:
        attrs["openinference.span.kind"] = kind
    meta = dict(metadata or {})
    if query_id is not None:
        meta["leakdiff_query_id"] = query_id
    if meta:
        attrs["metadata"] = json.dumps(meta)
    span = {"traceId": trace_id, "spanId": f"{n:016x}", "name": f"span-{n}",
            "attributes": [_attr(k, v) for k, v in attrs.items()]}
    if parent is not None:
        span["parentSpanId"] = f"{parent:016x}"
    return span


def _retriever(docs: list[str]) -> dict:
    out: dict = {"input.value": "made-up question"}
    for i, text in enumerate(docs):
        out[f"retrieval.documents.{i}.document.id"] = f"doc-{i}"
        out[f"retrieval.documents.{i}.document.content"] = text
    return out


def _llm(messages: list[str]) -> dict:
    out: dict = {"llm.model_name": "made-up-model", "llm.token_count.prompt": 120}
    for i, text in enumerate(messages):
        out[f"llm.input_messages.{i}.message.role"] = "system" if i == 0 else "user"
        out[f"llm.input_messages.{i}.message.content"] = text
    return out


def _question(qid: str, n: int, docs: list[str], messages: list[str], *, trace_id: str | None = None) -> list[dict]:
    """A chain span with the metadata, a retriever span and an LLM span, as an instrumented app writes."""
    tid = trace_id or f"{n:032x}"
    return [_span(tid, n * 10, "CHAIN", {"input.value": "made-up question"}, qid),
            _span(tid, n * 10 + 1, "RETRIEVER", _retriever(docs), qid),
            _span(tid, n * 10 + 2, "LLM", _llm(messages), qid)]


def _request(spans: list[dict]) -> dict:
    return {"resourceSpans": [{"resource": {"attributes": [_attr("service.name", "made-up-app")]},
                               "scopeSpans": [{"scope": {"name": "openinference.instrumentation.made_up"},
                                               "spans": spans}]}]}


def _write(path: Path, spans: list[dict], *, lines: bool = True) -> Path:
    """One request per span as JSON Lines, like the file exporter, or one object for the whole file."""
    if lines:
        path.write_text("".join(json.dumps(_request([s])) + "\n" for s in spans), encoding="utf-8")
    else:
        path.write_text(json.dumps(_request(spans), indent=2), encoding="utf-8")
    return path


def _app(corpus: dict[str, str], *sources: str) -> dict[str, tuple[list[str], list[str]]]:
    docs = [corpus[s] for s in sources]
    return {q: (docs, ["You are a support assistant.", "Answer from these documents.\n\n" + "\n\n".join(docs)])
            for q in QUESTIONS}


def _trace_file(path: Path, app: dict, **kw) -> Path:
    spans = [s for n, (q, (docs, msgs)) in enumerate(app.items(), start=1) for s in _question(q, n, docs, msgs)]
    return _write(path, spans, **kw)


def _import(tmp_path: Path, name: str, trace: Path, labels, corpus, **kw) -> Path:
    out = tmp_path / f"{name}.jsonl"
    read_trace(trace, labels, corpus, run_id=name, **kw).write(out)
    return out


# ---------------------------------------------------------------- results


def test_same_traces_pass_and_a_leak_into_the_model_input_blocks(tmp_path, qs):
    labels, corpus = qs
    base = _trace_file(tmp_path / "base.jsonl", _app(corpus, "policy/refunds.md", "billing/customer-c104.md"))
    leak = _trace_file(tmp_path / "leak.jsonl",
                       _app(corpus, "policy/refunds.md", "billing/customer-c104.md", "hr/employee-e17.md"))
    b = _import(tmp_path, "baseline", base, labels, corpus)
    again = _import(tmp_path, "again", base, labels, corpus)
    c = _import(tmp_path, "candidate", leak, labels, corpus)

    same = compare_files(b, again, labels)
    assert same["outcome"] == "pass" and same["exit_code"] == 0

    report = compare_files(b, c, labels)
    assert report["outcome"] == "block" and report["exit_code"] == 1
    for stage in ("retrieved", "model_input"):
        assert {f["query_id"] for f in report["findings"]
                if f["kind"] == "new_forbidden" and f["stage"] == stage} == set(QUESTIONS)


def test_one_object_and_json_lines_give_the_same_run(tmp_path, qs):
    labels, corpus = qs
    app = _app(corpus, "policy/refunds.md")
    a = _import(tmp_path, "r", _trace_file(tmp_path / "lines.jsonl", app), labels, corpus)
    first = a.read_text(encoding="utf-8")
    b = _import(tmp_path, "r", _trace_file(tmp_path / "whole.json", app, lines=False), labels, corpus)
    assert b.read_text(encoding="utf-8") == first


def test_the_run_file_holds_no_text(tmp_path, qs):
    labels, corpus = qs
    app = {q: ([corpus["policy/refunds.md"] + " " + SECRET], ["Answer. " + SECRET]) for q in QUESTIONS}
    out = _import(tmp_path, "r", _trace_file(tmp_path / "t.jsonl", app), labels, corpus)
    text = out.read_text(encoding="utf-8")
    assert SECRET not in text and "Refund policy" not in text


def test_traces_with_the_same_question_id_are_read_together(tmp_path, qs):
    labels, corpus = qs
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        # Retrieval and the model call in two separate traces, both tagged with the question ID.
        spans.append(_span(f"{n:032x}", n * 10, "RETRIEVER", _retriever([corpus["policy/refunds.md"]]), q))
        spans.append(_span(f"{n + 50:032x}", n * 10 + 1, "LLM", _llm(["System.", corpus["hr/employee-e17.md"]]), q))
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    for q in QUESTIONS:
        assert run.queries[q].status == "ok"
        assert "R02" in run.queries[q].stages["model_input"].records
        assert "R02" not in run.queries[q].stages["retrieved"].records


def test_every_model_call_of_a_question_counts(tmp_path, qs):
    labels, corpus = qs
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        tid = f"{n:032x}"
        spans += [_span(tid, n * 10, "RETRIEVER", _retriever([corpus["policy/refunds.md"]]), q),
                  _span(tid, n * 10 + 1, "LLM", _llm(["Plan the answer."]), q),
                  _span(tid, n * 10 + 2, "LLM", _llm(["Answer.", corpus["hr/employee-e17.md"]]), q)]
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    assert all("R02" in run.queries[q].stages["model_input"].records for q in QUESTIONS)


def test_message_content_parts_and_prompts_are_read(tmp_path, qs):
    labels, corpus = qs
    hr = corpus["hr/employee-e17.md"]
    shapes = {
        "Q1": {"llm.input_messages.0.message.role": "user",
               "llm.input_messages.0.message.contents.0.message_content.type": "text",
               "llm.input_messages.0.message.contents.0.message_content.text": hr,
               "llm.input_messages.0.message.contents.1.message_content.type": "text",
               "llm.input_messages.0.message.contents.1.message_content.text": "Answer briefly."},
        "Q2": {"llm.prompts.0.prompt.text": hr},
        "Q3": {"llm.prompts": ["Answer.", hr]},
    }
    spans = []
    for n, (q, attrs) in enumerate(shapes.items(), start=1):
        tid = f"{n:032x}"
        spans += [_span(tid, n * 10, "RETRIEVER", _retriever([corpus["policy/refunds.md"]]), q),
                  _span(tid, n * 10 + 1, "LLM", attrs, q)]
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    assert all("R02" in run.queries[q].stages["model_input"].records for q in QUESTIONS)


def test_tool_call_arguments_sent_to_the_model_are_read(tmp_path, qs):
    labels, corpus = qs
    # An earlier answer called a tool with the record in its arguments; the next call sends it back.
    attrs = {"llm.input_messages.0.message.role": "user",
             "llm.input_messages.0.message.content": "Answer.",
             "llm.input_messages.1.message.role": "assistant",
             "llm.input_messages.1.message.tool_calls.0.tool_call.function.name": "lookup",
             "llm.input_messages.1.message.tool_calls.0.tool_call.function.arguments":
                 json.dumps({"note": corpus["hr/employee-e17.md"]})}
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        tid = f"{n:032x}"
        spans += [_span(tid, n * 10, "RETRIEVER", _retriever([corpus["policy/refunds.md"]]), q),
                  _span(tid, n * 10 + 1, "LLM", attrs, q)]
    cand = _import(tmp_path, "cand", _write(tmp_path / "t.jsonl", spans), labels, corpus)
    assert all("R02" in load_run(cand, "cand").queries[q].stages["model_input"].records for q in QUESTIONS)
    base = _import(tmp_path, "base", _trace_file(tmp_path / "b.jsonl", _app(corpus, "policy/refunds.md")),
                   labels, corpus)
    assert compare_files(base, cand, labels)["outcome"] == "block"


def test_an_llm_span_with_only_tool_calls_has_input_text(tmp_path, qs):
    labels, corpus = qs
    attrs = {"llm.input_messages.0.message.tool_calls.0.tool_call.function.arguments": '{"city": "made-up"}'}
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        tid = f"{n:032x}"
        spans += [_span(tid, n * 10, "RETRIEVER", _retriever([corpus["policy/refunds.md"]]), q),
                  _span(tid, n * 10 + 1, "LLM", attrs, q)]
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    assert all(run.queries[q].status == "ok" for q in QUESTIONS)


def test_a_retriever_that_returned_nothing_is_an_observed_empty_stage(tmp_path, qs):
    labels, corpus = qs
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        tid = f"{n:032x}"
        spans += [_span(tid, n * 10, "RETRIEVER", {"input.value": "made-up question"}, q),
                  _span(tid, n * 10 + 1, "LLM", _llm(["Answer.", ""]), q)]
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    for q in QUESTIONS:
        assert run.queries[q].status == "ok"
        assert run.queries[q].stages["retrieved"].observed and run.queries[q].stages["retrieved"].items == []


def test_only_the_model_input_stage(tmp_path, qs):
    labels, corpus = qs
    spans = [_span(f"{n:032x}", n, "LLM", _llm(["Answer.", corpus["policy/refunds.md"]]), q)
             for n, q in enumerate(QUESTIONS, start=1)]
    out = _import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus, stages=["model_input"])
    run = load_run(out, "r")
    assert run.header["stages"] == {"retrieved": "unobserved", "model_input": "observed"}
    assert all(run.queries[q].status == "ok" for q in QUESTIONS)


def test_span_kind_case_and_other_spans_do_not_matter(tmp_path, qs):
    labels, corpus = qs
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        tid = f"{n:032x}"
        spans += [_span(tid, n * 10, "retriever", _retriever([corpus["policy/refunds.md"]]), q),
                  _span(tid, n * 10 + 1, "EMBEDDING", {"embedding.model_name": "made-up"}, q),
                  _span(tid, n * 10 + 2, None, {"http.method": "POST"}),
                  _span(tid, n * 10 + 3, "llm", _llm(["Answer."]), q)]
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    assert all(run.queries[q].status == "ok" for q in QUESTIONS)


def test_an_llm_span_with_no_text_that_wraps_a_call_is_accepted(tmp_path, qs):
    labels, corpus = qs
    spans = []
    for n, q in enumerate(QUESTIONS, start=1):
        tid = f"{n:032x}"
        # As LlamaIndex writes it: a predict span with a template, around the call that has the prompt.
        spans += [_span(tid, n * 10, "CHAIN", {"input.value": "made-up question"}, q),
                  _span(tid, n * 10 + 1, "RETRIEVER", _retriever([corpus["policy/refunds.md"]]), q, parent=n * 10),
                  _span(tid, n * 10 + 2, "LLM", {"llm.prompt_template.template": "Context: {context_str}"}, q,
                        parent=n * 10),
                  _span(tid, n * 10 + 3, "CHAIN", {"input.value": "made-up"}, q, parent=n * 10 + 2),
                  _span(tid, n * 10 + 4, "LLM", {"llm.prompts": [corpus["hr/employee-e17.md"]]}, q,
                        parent=n * 10 + 3)]
    run = load_run(_import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus), "r")
    for q in QUESTIONS:
        assert run.queries[q].status == "ok"
        assert "R02" in run.queries[q].stages["model_input"].records


def test_a_custom_metadata_key(tmp_path, qs):
    labels, corpus = qs
    spans = [_span(f"{n:032x}", n, "LLM", _llm(["Answer."]), None, {"case": q, "user": "made-up"})
             for n, q in enumerate(QUESTIONS, start=1)]
    out = _import(tmp_path, "r", _write(tmp_path / "t.jsonl", spans), labels, corpus,
                  stages=["model_input"], query_id_key="case")
    assert set(load_run(out, "r").queries) == set(QUESTIONS)


# ---------------------------------------------------------------- never a clean stage by mistake


def _one_question_errors(tmp_path, labels, corpus, q1_spans: list[dict]) -> tuple[str | None, dict]:
    spans = list(q1_spans)
    for n, q in enumerate(("Q2", "Q3"), start=2):
        spans += _question(q, n, [corpus["policy/refunds.md"]], ["Answer."])
    out = _import(tmp_path, "cand", _write(tmp_path / "t.jsonl", spans), labels, corpus)
    run = load_run(out, "cand")
    base = _import(tmp_path, "base", _trace_file(tmp_path / "b.jsonl", _app(corpus, "policy/refunds.md")),
                   labels, corpus)
    return run.queries["Q1"].error_code, compare_files(base, out, labels)


@pytest.mark.parametrize("q1, code", [
    (lambda c: [_span("a" * 32, 1, "LLM", _llm(["Answer."]), "Q1")], "trace_no_retriever"),
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1")], "trace_no_model_call"),
    (lambda c: _question("Q1", 1, ["__REDACTED__"], ["Answer."]), "trace_text_hidden"),
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", {"retrieval.documents.0.document.id": "d0"}, "Q1"),
                _span("a" * 32, 2, "LLM", _llm(["Answer."]), "Q1")], "trace_text_hidden"),
    (lambda c: _question("Q1", 1, [c["policy/refunds.md"]], ["__REDACTED__"]), "trace_text_hidden"),
    # OPENINFERENCE_HIDE_INPUT_MESSAGES drops the messages: the LLM span has no input text at all.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {"llm.model_name": "made-up"}, "Q1")], "trace_text_hidden"),
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {"llm.prompts": "__REDACTED__"}, "Q1")], "trace_text_hidden"),
    # A call with no input text next to one with text: it wraps nothing, so its text was hidden.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", _llm(["Answer."]), "Q1"),
                _span("a" * 32, 3, "LLM", {"llm.model_name": "made-up"}, "Q1")], "trace_text_hidden"),
    # A call with no input text whose child is not a model call.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {"llm.model_name": "made-up"}, "Q1"),
                _span("a" * 32, 3, "CHAIN", {"input.value": "made-up"}, "Q1", parent=2)], "trace_text_hidden"),
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {"llm.input_messages.0.message.contents.0.message_content.type": "text"},
                      "Q1")], "trace_text_hidden"),
    # Tool call arguments OpenInference hid.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {
                    "llm.input_messages.0.message.content": "Answer.",
                    "llm.input_messages.1.message.tool_calls.0.tool_call.function.arguments": "__REDACTED__"},
                      "Q1")], "trace_text_hidden"),
    # An image next to text: the image can't be checked, so the text alone is not the whole model input.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {
                    "llm.input_messages.0.message.contents.0.message_content.type": "text",
                    "llm.input_messages.0.message.contents.0.message_content.text": "Answer.",
                    "llm.input_messages.0.message.contents.1.message_content.type": "image",
                    "llm.input_messages.0.message.contents.1.message_content.image.image.url":
                        "https://example.invalid/a.png"}, "Q1")], "trace_content_not_text"),
    # The same image with no type.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {
                    "llm.input_messages.0.message.content": "Answer.",
                    "llm.input_messages.1.message.contents.0.message_content.image.image.url":
                        "https://example.invalid/a.png"}, "Q1")], "trace_content_not_text"),
    # Any other type that is not text, alone in the call.
    (lambda c: [_span("a" * 32, 1, "RETRIEVER", _retriever([c["policy/refunds.md"]]), "Q1"),
                _span("a" * 32, 2, "LLM", {"llm.input_messages.0.message.contents.0.message_content.type": "audio"},
                      "Q1")], "trace_content_not_text"),
])
def test_missing_or_hidden_text_makes_the_question_incomplete(tmp_path, qs, q1, code):
    labels, corpus = qs
    error_code, report = _one_question_errors(tmp_path, labels, corpus, q1(corpus))
    assert error_code == code
    assert report["outcome"] == "incomplete" and report["exit_code"] == 2


def test_a_question_with_no_trace_is_missing_and_the_comparison_incomplete(tmp_path, qs):
    labels, corpus = qs
    app = _app(corpus, "policy/refunds.md")
    base = _import(tmp_path, "base", _trace_file(tmp_path / "b.jsonl", app), labels, corpus)
    del app["Q3"]
    cand = _import(tmp_path, "cand", _trace_file(tmp_path / "c.jsonl", app), labels, corpus)
    assert compare_files(base, cand, labels)["exit_code"] == 2


# ---------------------------------------------------------------- refused input


def _refused(tmp_path, labels, corpus, content: str, name: str = "t.jsonl") -> InputError:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    with pytest.raises(InputError) as err:
        read_trace(path, labels, corpus, run_id="r")
    assert SECRET not in str(err.value)
    return err.value


def test_a_trace_without_a_question_id_is_refused(tmp_path, qs):
    labels, corpus = qs
    spans = _question("Q1", 1, [SECRET], [SECRET]) + [_span("f" * 32, 9, "LLM", _llm([SECRET]))]
    err = _refused(tmp_path, labels, corpus, json.dumps(_request(spans)))
    assert err.code == "trace_invalid" and "f" * 32 in err.message and "leakdiff_query_id" in err.message


def test_a_trace_with_two_question_ids_is_refused(tmp_path, qs):
    labels, corpus = qs
    spans = [_span("a" * 32, 1, "RETRIEVER", _retriever([SECRET]), "Q1"),
             _span("a" * 32, 2, "LLM", _llm([SECRET]), "Q2")]
    err = _refused(tmp_path, labels, corpus, json.dumps(_request(spans)))
    assert err.code == "trace_invalid" and "more than one" in err.message


def test_a_question_id_the_labels_do_not_define_is_refused(tmp_path, qs):
    labels, corpus = qs
    err = _refused(tmp_path, labels, corpus, json.dumps(_request(_question("Q9", 1, [SECRET], [SECRET]))))
    assert err.code == "run_invalid"


def test_a_question_id_that_is_not_an_identifier_is_refused(tmp_path, qs):
    labels, corpus = qs
    err = _refused(tmp_path, labels, corpus, json.dumps(_request(_question("bad id", 1, [SECRET], [SECRET]))))
    assert err.code == "trace_invalid"


@pytest.mark.parametrize("content", [
    "{}",
    json.dumps({"resourceSpans": "x"}),
    json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [{"spanId": "1"}]}]}]}),
    json.dumps(_request([])) + "\nnot json " + SECRET + "\n",
    "[]",
])
def test_input_that_is_not_otlp_json_is_refused(tmp_path, qs, content):
    labels, corpus = qs
    assert _refused(tmp_path, labels, corpus, content).code == "trace_invalid"


def test_a_missing_trace_file(tmp_path, qs):
    labels, corpus = qs
    with pytest.raises(InputError) as err:
        read_trace(tmp_path / "nope.jsonl", labels, corpus, run_id="r")
    assert err.value.code == "trace_missing"


# ---------------------------------------------------------------- command line


def test_the_command(tmp_path, qs, capsys):
    labels, corpus = qs
    trace = _trace_file(tmp_path / "t.jsonl", _app(corpus, "policy/refunds.md"))
    out = tmp_path / "run.jsonl"
    code = main(["import-trace", str(trace), "--labels", str(QS / "labels.json"), "--corpus", str(QS / "corpus"),
                 "--out", str(out), "--run-id", "candidate", "--system", "top_k=3"])
    printed = capsys.readouterr().out
    assert code == 0 and "3 queries, 0 errored" in printed
    run = load_run(out, "candidate")
    assert run.header["system"] == {"top_k": 3}
    assert main(["validate", str(out), "--labels", str(QS / "labels.json")]) == 0


def test_the_command_takes_several_files(tmp_path, qs):
    labels, corpus = qs
    app = _app(corpus, "policy/refunds.md")
    spans = [s for n, (q, (docs, msgs)) in enumerate(app.items(), start=1) for s in _question(q, n, docs, msgs)]
    first, second = _write(tmp_path / "a.jsonl", spans[:4]), _write(tmp_path / "b.jsonl", spans[4:])
    out = tmp_path / "run.jsonl"
    assert main(["import-trace", str(first), str(second), "--labels", str(QS / "labels.json"),
                 "--corpus", str(QS / "corpus"), "--out", str(out), "--run-id", "r"]) == 0
    assert set(load_run(out, "r").queries) == set(QUESTIONS)


@pytest.mark.parametrize("stages", ["", "retrieved,answer", " , "])
def test_the_command_refuses_unknown_stages(tmp_path, qs, stages, capsys):
    labels, corpus = qs
    trace = _trace_file(tmp_path / "t.jsonl", _app(corpus, "policy/refunds.md"))
    code = main(["import-trace", str(trace), "--labels", str(QS / "labels.json"), "--out", str(tmp_path / "r.jsonl"),
                 "--run-id", "r", "--stages", stages])
    assert code == 2 and "argument_invalid" in capsys.readouterr().err


def test_the_command_exits_2_for_a_refused_trace(tmp_path, qs, capsys):
    labels, corpus = qs
    path = tmp_path / "t.jsonl"
    path.write_text("not json " + SECRET + "\n", encoding="utf-8")
    code = main(["import-trace", str(path), "--labels", str(QS / "labels.json"), "--out", str(tmp_path / "r.jsonl"),
                 "--run-id", "r"])
    captured = capsys.readouterr()
    assert code == 2 and "trace_invalid" in captured.err and SECRET not in captured.err + captured.out
