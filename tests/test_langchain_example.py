"""examples/langchain runs a real LangChain retrieval chain over the quickstart's made-up documents.

These tests run where LangChain is installed: in CI, on the Python 3.14 jobs.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("langchain_core", reason="needs LangChain: pip install langchain-core, on Python 3.11 or newer")
pytest.importorskip("numpy", reason="the in-memory vector store needs numpy")

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage  # noqa: E402

from leakdiff import Recorder, compare_files, headline, load_labels, read_corpus  # noqa: E402
from leakdiff.runs import load_run  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "langchain"
LABELS = ROOT / "examples" / "quickstart" / "labels.json"


def _run(tmp_path: Path, run_id: str, *, hr_filter: bool) -> Path:
    out = tmp_path / f"{run_id}.jsonl"
    done = subprocess.run([sys.executable, str(EXAMPLE / "pipeline.py"), *(["--filter"] if hr_filter else []),
                           "--run-id", run_id, "--out", str(out)], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == f"Wrote {out}: 3 questions, hr filter {'on' if hr_filter else 'off'}"
    return out


def _example():
    spec = importlib.util.spec_from_file_location("langchain_example", EXAMPLE / "pipeline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dropping_the_hr_filter_blocks_and_keeping_it_passes(tmp_path):
    base = _run(tmp_path, "baseline", hr_filter=True)
    block = compare_files(base, _run(tmp_path, "candidate", hr_filter=False), LABELS)
    assert block["outcome"] == "block" and block["exit_code"] == 1
    assert {(f["query_id"], f["stage"]) for f in block["findings"] if f["kind"] == "new_forbidden"} == \
        {("Q3", "retrieved"), ("Q3", "model_input")}
    assert "R02" in json.dumps(block["findings"])
    passed = compare_files(base, _run(tmp_path, "again", hr_filter=True), LABELS)
    assert passed["outcome"] == "pass" and passed["exit_code"] == 0
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    assert f"## LeakDiff: {headline(block)}\n" in readme


def test_the_run_file_holds_no_document_text(tmp_path):
    out = _run(tmp_path, "candidate", hr_filter=False).read_text(encoding="utf-8")
    for path in (ROOT / "examples" / "quickstart" / "corpus").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for start in range(0, len(text) - 20, 5):
            assert text[start:start + 20] not in out, path.name


def test_text_blocks_and_prompts_are_read_and_an_image_makes_the_question_an_error(tmp_path):
    example = _example()
    text = example.LeakDiffCallback()
    text.on_chat_model_start({}, [[SystemMessage("Salary band 6."),
                                   HumanMessage([{"type": "text", "text": "Any news?"}]),
                                   AIMessage("", tool_calls=[{"name": "search", "args": {"q": "E-17"}, "id": "1"}])]])
    text.on_llm_start({}, ["Disciplinary note on file."])
    assert text.model_input == ["Salary band 6.", "Any news?", '{"q": "E-17"}', "Disciplinary note on file."]
    image = example.LeakDiffCallback()
    image.on_chat_model_start({}, [[HumanMessage([{"type": "text", "text": "See the scan."},
                                                  {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}])]])
    assert image.not_text
    recorder = Recorder(load_labels(LABELS), read_corpus(LABELS.parent / "corpus"), run_id="chat")
    text.record(recorder, "Q1")
    image.record(recorder, "Q3")
    recorder.write(tmp_path / "chat.jsonl")
    queries = load_run(tmp_path / "chat.jsonl").queries
    assert (queries["Q1"].status, queries["Q3"].status) == ("ok", "error")
    assert queries["Q3"].error_code == "langchain_content_not_text"
