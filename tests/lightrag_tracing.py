"""Checks of the LightRAG example's source tracing, which run LightRAG inside Python.

test_lightrag_example.py runs each check here in a separate Python process. LightRAG then holds no
memory in the test process, where test_stagec_and_scale.py measures the peak.

    python tests/lightrag_tracing.py tracing|incomplete WORK_FOLDER
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "lightrag"))

import pipeline  # noqa: E402

from leakdiff import Recorder, compare_files, load_labels, read_corpus  # noqa: E402

LABELS = ROOT / "examples" / "quickstart" / "labels.json"
SUPPORT = ["billing", "policy", "support"]


async def indexed(folders: list[str], check) -> None:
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


def tracing(_: Path) -> None:
    """An entity or relation in the prompt counts the chunks it was written from."""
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

    asyncio.run(indexed(SUPPORT + ["hr"], check))


def incomplete(work: Path) -> None:
    """A source chunk that can't be found makes the comparison incomplete."""
    def recorder(run_id: str, folders: list[str]) -> Recorder:
        return Recorder(load_labels(LABELS), read_corpus(pipeline.CORPUS), run_id=run_id,
                        system={"index": " ".join(sorted(folders))})

    baseline = recorder("baseline", SUPPORT)
    asyncio.run(pipeline.record(SUPPORT, "mix", baseline))
    baseline.write(work / "baseline.jsonl")

    async def not_found(rag, data):
        return None

    pipeline.graph_sources = not_found
    candidate = recorder("candidate", SUPPORT + ["hr"])
    asyncio.run(pipeline.record(SUPPORT + ["hr"], "mix", candidate))
    candidate.write(work / "candidate.jsonl")
    lines = [json.loads(line) for line in (work / "candidate.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(q["status"], q["error_code"]) for q in lines[1:]] == [("error", "lightrag_source_not_found")] * 3
    report = compare_files(work / "baseline.jsonl", work / "candidate.jsonl", LABELS)
    assert report["outcome"] == "incomplete" and report["exit_code"] == 2


if __name__ == "__main__":
    {"tracing": tracing, "incomplete": incomplete}[sys.argv[1]](Path(sys.argv[2]))
    print("ok")
