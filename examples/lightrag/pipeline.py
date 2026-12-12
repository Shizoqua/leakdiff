"""Record one run of a LightRAG app with LeakDiff.

    python examples/lightrag/pipeline.py --index billing policy support --run-id baseline --out baseline.jsonl
    python examples/lightrag/pipeline.py --index billing hr policy support --run-id candidate --out candidate.jsonl
    leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json

A support assistant answers the quickstart's three questions from its made-up documents. --index
names the folders of examples/quickstart/corpus that go into the index. The candidate adds hr/.

For each question, aquery_llm returns the chunks LightRAG retrieved, and the model receives the
prompt built from them. LeakDiff records both. No model is called and no key is needed: the
stand-in model, embedding and tokenizer below take the place of real ones. Put yours there.

Needs Python 3.11 or newer and: pip install leakdiff lightrag-hku==1.5.8
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import re
import tempfile
from pathlib import Path

import numpy as np
from lightrag import LightRAG, QueryParam
from lightrag.prompt import PROMPTS
from lightrag.utils import EmbeddingFunc, Tokenizer

from leakdiff import Recorder, load_labels, read_corpus

QUICKSTART = Path(__file__).resolve().parent.parent / "quickstart"
CORPUS = QUICKSTART / "corpus"
DIMENSIONS = 1024
COMMON_WORDS = frozenset("a an and are at be by do does for from has have how in is it of on or the to "
                         "what when where which who with".split())


async def stand_in_embedding(texts: list[str], **_: object) -> np.ndarray:
    """Counts the words of each text, so texts that share words score as similar. Use a real model."""
    vectors = np.zeros((len(texts), DIMENSIONS), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            if word not in COMMON_WORDS:
                vectors[row, int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big") % DIMENSIONS] += 1
        norm = np.linalg.norm(vectors[row])
        if norm:
            vectors[row] /= norm
    return vectors


class StandInTokenizer:
    """One token per byte, so LightRAG needs no tokenizer download. Use your model's tokenizer."""

    def encode(self, content: str) -> list[int]:
        return list(content.encode("utf-8"))

    def decode(self, tokens: list[int]) -> str:
        return bytes(tokens).decode("utf-8", errors="ignore")


class StandInModel:
    """Takes the model's place. It keeps the text of each answer request it receives."""

    def __init__(self) -> None:
        self.answering = False
        self.received: list[str] = []

    async def __call__(self, prompt: str, system_prompt: str | None = None,
                       history_messages: list[dict] | None = None, **_: object) -> str:
        if not self.answering:
            return PROMPTS["DEFAULT_COMPLETION_DELIMITER"]  # indexing asks for entities: report none
        self.received = ([system_prompt] if system_prompt else []) + \
            [m["content"] for m in history_messages or []] + [prompt]
        return "(the answer would be here)"


async def record(folders: list[str], recorder: Recorder) -> None:
    files = sorted(p for folder in folders for p in (CORPUS / folder).rglob("*.md"))
    if not files:
        raise SystemExit(f"No documents in {', '.join(folders)}")
    model = StandInModel()
    with tempfile.TemporaryDirectory() as working_dir:
        rag = LightRAG(working_dir=working_dir, llm_model_func=model, enable_llm_cache=False,
                       tokenizer=Tokenizer("stand-in", StandInTokenizer()),
                       embedding_func=EmbeddingFunc(embedding_dim=DIMENSIONS, max_token_size=8192,
                                                    func=stand_in_embedding))
        await rag.initialize_storages()
        try:
            await rag.ainsert([p.read_text(encoding="utf-8") for p in files],
                              file_paths=[p.relative_to(CORPUS).as_posix() for p in files])
            model.answering = True
            questions = json.loads((QUICKSTART / "questions.json").read_text(encoding="utf-8"))
            for query_id, question in questions.items():
                model.received = []
                result = await rag.aquery_llm(question, QueryParam(mode="naive", chunk_top_k=2,
                                                                   enable_rerank=False))
                chunks = result.get("data", {}).get("chunks", [])
                recorder.record(query_id, retrieved=[c["content"] for c in chunks], model_input=model.received)
        finally:
            await rag.finalize_storages()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a LeakDiff run of a LightRAG app.")
    parser.add_argument("--index", nargs="+", required=True, metavar="FOLDER",
                        help="folders of examples/quickstart/corpus to index")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.getLogger("lightrag").setLevel(logging.ERROR)  # its start-up notes are about storage, not this run
    logging.getLogger("nano-vectordb").setLevel(logging.WARNING)

    recorder = Recorder(load_labels(QUICKSTART / "labels.json"), read_corpus(CORPUS), run_id=args.run_id,
                        system={"index": " ".join(sorted(args.index))})
    asyncio.run(record(args.index, recorder))
    recorder.write(args.out)
    print(f"Wrote {args.out}: {len(recorder.query_ids)} questions, index {' '.join(sorted(args.index))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
