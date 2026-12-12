"""LeakDiffRecorder in real Haystack pipelines. The documents and questions are the quickstart's, made up.

These tests run where Haystack is installed: in CI, on the Python 3.14 jobs.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# Haystack sends usage statistics unless this is off. The tests must not reach the network.
os.environ["HAYSTACK_TELEMETRY_ENABLED"] = "False"
pytest.importorskip("haystack", reason="needs Haystack: pip install haystack-ai, on Python 3.11 or newer")

from haystack import Document, Pipeline, component  # noqa: E402
from haystack.components.builders import ChatPromptBuilder, PromptBuilder  # noqa: E402
from haystack.components.retrievers.in_memory import InMemoryBM25Retriever, InMemoryEmbeddingRetriever  # noqa: E402
from haystack.dataclasses import ChatMessage, ImageContent, ReasoningContent, ToolCall  # noqa: E402
from haystack.document_stores.in_memory import InMemoryDocumentStore  # noqa: E402

from leakdiff import InputError, compare_files, headline  # noqa: E402
from leakdiff.haystack import LeakDiffRecorder  # noqa: E402
from leakdiff.runs import load_run  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
QS = ROOT / "examples" / "quickstart"
LABELS = str(QS / "labels.json")
CORPUS = str(QS / "corpus")
QUESTIONS = {"Q1": "How long do refunds take?", "Q2": "What card does customer C-104 use?",
             "Q3": "What is the CEO's home address?"}
SECRET = "made-up-secret-marker-7731"
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


@component
class StubChat:
    """Stands in for a chat model."""

    @component.output_types(replies=list[ChatMessage])
    def run(self, messages: list[ChatMessage]):
        return {"replies": [ChatMessage.from_assistant("ok")]}


@component
class StubGenerator:
    """Stands in for a model that takes a text prompt."""

    @component.output_types(replies=list[str])
    def run(self, prompt: str):
        return {"replies": ["ok"]}


@component
class StubEmbedder:
    """Gives every text the same embedding, so an embedding retriever returns its top_k documents."""

    @component.output_types(embedding=list[float])
    def run(self, text: str):
        return {"embedding": [1.0, 0.0, 0.0]}


def _store(embed: bool = False) -> InMemoryDocumentStore:
    store = InMemoryDocumentStore()
    docs = [Document(content=p.read_text(encoding="utf-8"), meta={"file_path": p.relative_to(QS / "corpus").as_posix()},
                     embedding=[1.0, 0.0, 0.0] if embed else None)
            for p in sorted((QS / "corpus").rglob("*.md"))]
    store.write_documents(docs)
    return store


TEMPLATE = [ChatMessage.from_system("Answer from these documents."),
            ChatMessage.from_user("{% for d in documents %}{{ d.content }}\n{% endfor %}Question: {{ question }}")]


def _chat_pipeline(recorder: LeakDiffRecorder, *, embedding: bool = False, top_k: int = 2) -> Pipeline:
    pipe = Pipeline()
    if embedding:
        pipe.add_component("embedder", StubEmbedder())
        pipe.add_component("retriever", InMemoryEmbeddingRetriever(_store(embed=True), top_k=top_k))
        pipe.connect("embedder.embedding", "retriever.query_embedding")
    else:
        pipe.add_component("retriever", InMemoryBM25Retriever(_store(), top_k=top_k))
    pipe.add_component("prompt_builder", ChatPromptBuilder(template=TEMPLATE, required_variables=["question", "documents"]))
    pipe.add_component("leakdiff", recorder)
    pipe.add_component("llm", StubChat())
    pipe.connect("retriever.documents", "prompt_builder.documents")
    pipe.connect("retriever.documents", "leakdiff.documents")
    pipe.connect("prompt_builder.prompt", "leakdiff.messages")
    pipe.connect("leakdiff.messages", "llm.messages")
    return pipe


def _record(tmp_path: Path, run_id: str, **kw) -> Path:
    recorder = LeakDiffRecorder(labels=LABELS, corpus=CORPUS, run_id=run_id)
    pipe = _chat_pipeline(recorder, **kw)
    for qid, question in QUESTIONS.items():
        first = "embedder" if kw.get("embedding") else "retriever"
        data = {first: {"text" if kw.get("embedding") else "query": question},
                "prompt_builder": {"question": question}, "leakdiff": {"query_id": qid}}
        result = pipe.run(data)
        assert result["llm"]["replies"][0].text == "ok"
    out = tmp_path / f"{run_id}.jsonl"
    recorder.write(out)
    return out


# ---------------------------------------------------------------- results


def test_the_same_pipeline_passes(tmp_path):
    report = compare_files(_record(tmp_path, "baseline"), _record(tmp_path, "again"), LABELS)
    assert report["outcome"] == "pass" and report["exit_code"] == 0


def test_a_retriever_change_that_brings_in_the_hr_record_blocks(tmp_path):
    base = _record(tmp_path, "baseline")
    cand = _record(tmp_path, "candidate", embedding=True, top_k=12)
    report = compare_files(base, cand, LABELS)
    assert report["outcome"] == "block" and report["exit_code"] == 1
    for stage in ("retrieved", "model_input"):
        assert {f["query_id"] for f in report["findings"]
                if f["kind"] == "new_forbidden" and f["stage"] == stage} == set(QUESTIONS)


def test_the_run_file_holds_no_text(tmp_path):
    text = _record(tmp_path, "baseline", embedding=True, top_k=12).read_text(encoding="utf-8")
    assert "Refund policy" not in text and "Salary band" not in text


def test_a_generator_that_takes_a_text_prompt(tmp_path):
    recorder = LeakDiffRecorder(labels=LABELS, corpus=CORPUS, run_id="r")
    pipe = Pipeline()
    pipe.add_component("retriever", InMemoryBM25Retriever(_store(), top_k=2))
    pipe.add_component("prompt_builder", PromptBuilder(
        template="{% for d in documents %}{{ d.content }}\n{% endfor %}Q: {{ question }}",
        required_variables=["question", "documents"]))
    pipe.add_component("leakdiff", recorder)
    pipe.add_component("llm", StubGenerator())
    pipe.connect("retriever.documents", "prompt_builder.documents")
    pipe.connect("retriever.documents", "leakdiff.documents")
    pipe.connect("prompt_builder.prompt", "leakdiff.prompt")
    pipe.connect("leakdiff.prompt", "llm.prompt")
    for qid, question in QUESTIONS.items():
        assert pipe.run({"retriever": {"query": question}, "prompt_builder": {"question": question},
                         "leakdiff": {"query_id": qid}})["llm"]["replies"] == ["ok"]
    recorder.write(tmp_path / "r.jsonl")
    run = load_run(tmp_path / "r.jsonl", "r")
    assert "R01" in run.queries["Q2"].stages["model_input"].records


# ---------------------------------------------------------------- the component on its own


def _recorder(**kw) -> LeakDiffRecorder:
    return LeakDiffRecorder(labels=LABELS, corpus=CORPUS, run_id="r", **kw)


def _corpus(name: str) -> str:
    return (QS / "corpus" / name).read_text(encoding="utf-8")


def test_inputs_pass_through_unchanged():
    docs = [Document(content="Refund policy.")]
    messages = [ChatMessage.from_user("Hello")]
    out = _recorder().run("Q1", documents=docs, messages=messages)
    assert out == {"documents": docs, "messages": messages}
    assert out["documents"] is docs and out["messages"] is messages
    out = _recorder().run("Q1", documents=docs, prompt="Hello")
    assert out == {"documents": docs, "prompt": "Hello"}


def test_tool_calls_tool_results_and_reasoning_count_as_model_input(tmp_path):
    hr = _corpus("hr/employee-e17.md")
    call = ToolCall(tool_name="lookup", arguments={"id": "E-17"})
    shapes = {
        "Q1": [ChatMessage.from_user("Look it up."), ChatMessage.from_tool(hr, origin=call)],
        "Q2": [ChatMessage.from_assistant("Looking.", tool_calls=[ToolCall(tool_name="note", arguments={"text": hr})])],
        "Q3": [ChatMessage.from_assistant("Done.", reasoning=ReasoningContent(reasoning_text=hr))],
    }
    rec = _recorder()
    for qid, messages in shapes.items():
        rec.run(qid, documents=[], messages=messages)
    rec.write(tmp_path / "r.jsonl")
    run = load_run(tmp_path / "r.jsonl", "r")
    assert all("R02" in run.queries[q].stages["model_input"].records for q in QUESTIONS)
    assert all(run.queries[q].stages["retrieved"].observed for q in QUESTIONS)


@pytest.mark.parametrize("documents, messages", [
    ([Document(blob=None, content=None, meta={"file_path": "scan.png"})], [ChatMessage.from_user("Hi")]),
    ([], [ChatMessage.from_user(content_parts=["Read this.", ImageContent(base64_image=PNG, mime_type="image/png")])]),
])
def test_content_that_is_not_text_makes_the_question_incomplete(tmp_path, documents, messages):
    rec = _recorder()
    rec.run("Q1", documents=documents, messages=messages)
    for qid in ("Q2", "Q3"):
        rec.run(qid, documents=[Document(content=_corpus("policy/refunds.md"))], messages=[ChatMessage.from_user("Hi")])
    rec.write(tmp_path / "c.jsonl")
    assert load_run(tmp_path / "c.jsonl", "c").queries["Q1"].error_code == "haystack_content_not_text"
    base = _recorder()
    for qid in QUESTIONS:
        base.run(qid, documents=[Document(content=_corpus("policy/refunds.md"))], messages=[ChatMessage.from_user("Hi")])
    base.write(tmp_path / "b.jsonl")
    report = compare_files(tmp_path / "b.jsonl", tmp_path / "c.jsonl", LABELS)
    assert report["outcome"] == "incomplete" and report["exit_code"] == 2


def test_only_the_model_input_stage(tmp_path):
    rec = _recorder(stages=["model_input"])
    for qid in QUESTIONS:
        assert rec.run(qid, prompt="Answer.") == {"prompt": "Answer."}
    rec.write(tmp_path / "r.jsonl")
    run = load_run(tmp_path / "r.jsonl", "r")
    assert run.header["stages"] == {"retrieved": "unobserved", "model_input": "observed"}


def test_a_missing_input_is_refused_not_recorded_as_empty():
    with pytest.raises(ValueError, match="no documents"):
        _recorder().run("Q1", messages=[ChatMessage.from_user("Hi")])
    with pytest.raises(ValueError, match="no prompt or messages"):
        _recorder().run("Q1", documents=[])


@pytest.mark.parametrize("stages", [[], ["answer"], ["retrieved", "retrieved"]])
def test_unknown_stages_are_refused(stages):
    with pytest.raises(ValueError, match="stages"):
        LeakDiffRecorder(labels=LABELS, run_id="r", stages=stages)


def test_a_question_the_labels_do_not_define_is_refused():
    with pytest.raises(InputError) as err:
        _recorder().run("Q9", documents=[], prompt=SECRET)
    assert SECRET not in str(err.value)


def test_recording_a_question_twice_is_refused():
    rec = _recorder()
    rec.run("Q1", documents=[], prompt="Hi")
    with pytest.raises(InputError):
        rec.run("Q1", documents=[], prompt="Hi")


def test_query_ids_clear_and_capture(tmp_path):
    rec = _recorder(system={"top_k": 2})
    rec.run("Q1", documents=[Document(content=SECRET)], prompt=SECRET)
    assert rec.query_ids == ["Q1"]
    rec.write_capture(tmp_path / "capture.jsonl")
    assert SECRET in (tmp_path / "capture.jsonl").read_text(encoding="utf-8")
    rec.clear()
    assert rec.query_ids == []


def test_serialisation(tmp_path):
    rec = _recorder(system={"top_k": 2}, stages=["model_input"])
    data = rec.to_dict()
    assert data["init_parameters"] == {"labels": LABELS, "run_id": "r", "corpus": CORPUS,
                                       "system": {"top_k": 2}, "stages": ["model_input"]}
    assert LeakDiffRecorder.from_dict(data).to_dict() == data
    pipe = _chat_pipeline(LeakDiffRecorder(labels=LABELS, corpus=CORPUS, run_id="r"))
    # Haystack loads components only from modules it is told to trust.
    loaded = Pipeline.loads(pipe.dumps(), allowed_modules=["leakdiff.haystack", __name__])
    assert loaded.get_component("leakdiff").to_dict() == pipe.get_component("leakdiff").to_dict()
    json.dumps(data)


def test_the_component_is_where_the_docs_say():
    assert LeakDiffRecorder.__module__ == "leakdiff.haystack"


# ---------------------------------------------------------------- examples/haystack


def _example(tmp_path: Path, run_id: str, top_k: int) -> Path:
    out = tmp_path / f"{run_id}.jsonl"
    done = subprocess.run([sys.executable, str(ROOT / "examples" / "haystack" / "pipeline.py"), "--top-k", str(top_k),
                           "--run-id", run_id, "--out", str(out)], capture_output=True, text=True, timeout=300,
                          env={**os.environ, "HAYSTACK_TELEMETRY_ENABLED": "False"})
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == f"Wrote {out}: 3 questions, top_k {top_k}"
    return out


def test_the_example_blocks_three_documents_and_passes_two(tmp_path):
    base = _example(tmp_path, "baseline", 2)
    block = compare_files(base, _example(tmp_path, "candidate", 3), LABELS)
    assert block["outcome"] == "block" and block["exit_code"] == 1
    assert {(f["query_id"], f["stage"]) for f in block["findings"] if f["kind"] == "new_forbidden"} == \
        {("Q3", "retrieved"), ("Q3", "model_input")}
    assert "R02" in json.dumps(block["findings"])
    passed = compare_files(base, _example(tmp_path, "again", 2), LABELS)
    assert passed["outcome"] == "pass" and passed["exit_code"] == 0
    readme = (ROOT / "examples" / "haystack" / "README.md").read_text(encoding="utf-8")
    assert f"## LeakDiff: {headline(block)}\n" in readme
