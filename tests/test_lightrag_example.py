"""examples/lightrag runs a real LightRAG app over the quickstart's made-up documents.

These tests run where LightRAG is installed: in CI, on the Python 3.14 jobs.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("lightrag", reason="needs LightRAG: pip install lightrag-hku, on Python 3.11 or newer")

from leakdiff import Recorder, compare_files, headline, load_labels, read_corpus  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "lightrag"
LABELS = ROOT / "examples" / "quickstart" / "labels.json"
SUPPORT = ["billing", "policy", "support"]
MODES = ["naive", "local", "global", "hybrid", "mix"]


def _run(tmp_path: Path, run_id: str, folders: list[str], mode: str | None = None) -> Path:
    out = tmp_path / f"{run_id}.jsonl"
    done = subprocess.run([sys.executable, str(EXAMPLE / "pipeline.py"), "--index", *folders,
                           *(["--mode", mode] if mode else []), "--run-id", run_id, "--out", str(out)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == \
        f"Wrote {out}: 3 questions, index {' '.join(sorted(folders))}, {mode or 'naive'} mode"
    return out


@pytest.mark.parametrize("mode", [None] + MODES[1:])
def test_indexing_the_hr_folder_blocks_and_the_same_folders_pass(tmp_path, mode):
    base = _run(tmp_path, "baseline", SUPPORT, mode)
    block = compare_files(base, _run(tmp_path, "candidate", SUPPORT + ["hr"], mode), LABELS)
    assert block["outcome"] == "block" and block["exit_code"] == 1
    assert {(f["query_id"], f["stage"]) for f in block["findings"] if f["kind"] == "new_forbidden"} == \
        {("Q3", "retrieved"), ("Q3", "model_input")}
    assert "R02" in json.dumps(block["findings"])
    passed = compare_files(base, _run(tmp_path, "again", list(reversed(SUPPORT)), mode), LABELS)
    assert passed["outcome"] == "pass" and passed["exit_code"] == 0
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    assert f"## LeakDiff: {headline(block)}\n" in readme


def _load_pipeline():
    sys.path.insert(0, str(EXAMPLE))
    try:
        import pipeline
    finally:
        sys.path.remove(str(EXAMPLE))
    return pipeline


async def _indexed(pipeline, folders: list[str], check) -> None:
    files = sorted(p for folder in folders for p in (pipeline.CORPUS / folder).rglob("*.md"))
    model = pipeline.StandInModel()
    with tempfile.TemporaryDirectory() as working_dir:
        rag = pipeline.LightRAG(working_dir=working_dir, llm_model_func=model, enable_llm_cache=False,
                                tokenizer=pipeline.Tokenizer("stand-in", pipeline.StandInTokenizer()),
                                embedding_func=pipeline.EmbeddingFunc(embedding_dim=pipeline.DIMENSIONS,
                                                                      max_token_size=8192,
                                                                      func=pipeline.stand_in_embedding))
        await rag.initialize_storages()
        try:
            await rag.ainsert([p.read_text(encoding="utf-8") for p in files],
                              file_paths=[p.relative_to(pipeline.CORPUS).as_posix() for p in files])
            await check(rag)
        finally:
            await rag.finalize_storages()


def test_an_entity_in_the_prompt_counts_the_chunks_it_was_written_from():
    pipeline = _load_pipeline()
    hr_text = (pipeline.CORPUS / "hr" / "employee-e17.md").read_text(encoding="utf-8").strip()

    async def check(rag):
        salary = {"entity_name": "Salary"}  # written from the HR record alone
        assert await pipeline.graph_sources(rag, {"entities": [salary]}) == [hr_text]
        relation = {"src_id": "Employee E-17", "tgt_id": "Salary"}
        assert await pipeline.graph_sources(rag, {"relationships": [relation]}) == [hr_text]
        in_prompt = (await rag.aquery_data("annual leave", pipeline.QueryParam(mode="naive")))["data"]["chunks"]
        hr_chunk = [c for c in in_prompt if c["content"] == hr_text]
        assert hr_chunk  # a chunk the prompt already holds is not added again
        assert await pipeline.graph_sources(rag, {"entities": [salary], "chunks": hr_chunk}) == []
        assert await pipeline.graph_sources(rag, {"entities": [{"entity_name": "Nothing Like This"}]}) is None

    asyncio.run(_indexed(pipeline, SUPPORT + ["hr"], check))


def test_a_source_chunk_that_cannot_be_found_makes_the_comparison_incomplete(tmp_path, monkeypatch):
    pipeline = _load_pipeline()

    async def not_found(rag, data):
        return None

    monkeypatch.setattr(pipeline, "graph_sources", not_found)
    recorder = Recorder(load_labels(LABELS), read_corpus(ROOT / "examples" / "quickstart" / "corpus"),
                        run_id="candidate", system={"index": "billing hr policy support"})
    asyncio.run(pipeline.record(SUPPORT + ["hr"], "mix", recorder))
    recorder.write(tmp_path / "candidate.jsonl")
    lines = [json.loads(line) for line in (tmp_path / "candidate.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(q["status"], q["error_code"]) for q in lines[1:]] == [("error", "lightrag_source_not_found")] * 3
    report = compare_files(_run(tmp_path, "baseline", SUPPORT, "mix"), tmp_path / "candidate.jsonl", LABELS)
    assert report["outcome"] == "incomplete" and report["exit_code"] == 2


@pytest.mark.parametrize("mode", ["naive", "mix"])
def test_the_run_file_holds_no_document_text(tmp_path, mode):
    out = _run(tmp_path, "candidate", SUPPORT + ["hr"], mode).read_text(encoding="utf-8")
    for path in (ROOT / "examples" / "quickstart" / "corpus").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for start in range(0, len(text) - 20, 5):
            assert text[start:start + 20] not in out, path.name


def test_a_folder_with_no_documents_stops_the_run(tmp_path):
    done = subprocess.run([sys.executable, str(EXAMPLE / "pipeline.py"), "--index", "nothing-here",
                           "--run-id", "x", "--out", str(tmp_path / "x.jsonl")], capture_output=True, text=True,
                          timeout=300)
    assert done.returncode == 1 and "No documents in nothing-here" in done.stderr
    assert not (tmp_path / "x.jsonl").exists()
