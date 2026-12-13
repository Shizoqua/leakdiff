"""Record one run of a LightRAG app with LeakDiff.

    python examples/lightrag/pipeline.py --index billing policy support --run-id baseline --out baseline.jsonl
    python examples/lightrag/pipeline.py --index billing hr policy support --run-id candidate --out candidate.jsonl
    leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json

A support assistant answers the quickstart's three questions from its made-up documents. --index
names the folders of examples/quickstart/corpus that go into the index. The candidate adds hr/.
--mode picks LightRAG's query mode: naive (the default), local, global, hybrid or mix.

For each question, aquery_llm returns what LightRAG retrieved, and the model receives the prompt
built from it. LeakDiff records both. In the graph modes the prompt also holds entities and
relations, whose descriptions were written from document chunks. Each one is traced back to those
chunks, and the chunks count as retrieved and as sent to the model. No model is called and no key
is needed: the stand-in model, embedding and tokenizer below take the place of real ones. Put
yours there.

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
from lightrag.utils import EmbeddingFunc, Tokenizer, make_relation_chunk_key

from leakdiff import Recorder, load_labels, read_corpus

QUICKSTART = Path(__file__).resolve().parent.parent / "quickstart"
CORPUS = QUICKSTART / "corpus"
DIMENSIONS = 1024
COMMON_WORDS = frozenset("a an and are at be by do does for from has have how in is it of on or the to "
                         "what when where which who with".split())
MODES = ("naive", "local", "global", "hybrid", "mix")
TUPLE = PROMPTS["DEFAULT_TUPLE_DELIMITER"]
COMPLETE = PROMPTS["DEFAULT_COMPLETION_DELIMITER"]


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


def key_words(text: str) -> list[str]:
    return list(dict.fromkeys(word for word in re.findall(r"[a-z]+", text.lower())
                              if word not in COMMON_WORDS and len(word) > 3))


class StandInModel:
    """Takes the model's place. While LightRAG indexes, it names each chunk's title and words as
    entities and links them. While it answers, it keeps the text of every request it receives."""

    def __init__(self) -> None:
        self.answering = False
        self.received: list[str] = []

    async def __call__(self, prompt: str, system_prompt: str | None = None,
                       history_messages: list[dict] | None = None, **_: object) -> str:
        if not self.answering:
            if "---Input Text---" not in prompt:
                return "A summary of the descriptions."  # LightRAG asks for one when an entity has many
            text = prompt.split("---Input Text---")[-1].split("```")[1]
            title = text.split(".")[0].strip().title()
            rows = [f"entity{TUPLE}{title}{TUPLE}Document{TUPLE}A document that mentions "
                    f"{', '.join(key_words(text))}."]
            for word in key_words(text):
                rows += [f"entity{TUPLE}{word.title()}{TUPLE}Concept{TUPLE}The word {word}.",
                         f"relation{TUPLE}{title}{TUPLE}{word.title()}{TUPLE}{word}{TUPLE}{title} mentions {word}."]
            return "\n".join(rows + [COMPLETE])
        self.received += ([system_prompt] if system_prompt else []) + \
            [m["content"] for m in history_messages or []] + [prompt]
        if "User Query:" in prompt:  # the graph modes ask for the question's keywords first
            words = key_words(prompt.split("User Query:")[-1])
            return json.dumps({"high_level_keywords": words, "low_level_keywords": [w.title() for w in words]})
        return "(the answer would be here)"


async def graph_sources(rag: LightRAG, data: dict) -> list[str] | None:
    """The text of the chunks the prompt's entities and relations were written from, leaving out
    chunks the prompt already holds. None if one of them can't be found."""
    keys = [(rag.entity_chunks, e["entity_name"]) for e in data.get("entities", [])] + \
        [(rag.relation_chunks, make_relation_chunk_key(r["src_id"], r["tgt_id"]))
         for r in data.get("relationships", [])]
    in_prompt = {c["chunk_id"] for c in data.get("chunks", [])}
    chunk_ids: list[str] = []
    for storage, key in keys:
        tracking = await storage.get_by_id(key)
        if not tracking or not tracking.get("chunk_ids"):
            return None
        chunk_ids += [i for i in tracking["chunk_ids"] if i not in in_prompt and i not in chunk_ids]
    chunks = await rag.text_chunks.get_by_ids(chunk_ids)
    if any(not chunk or not chunk.get("content") for chunk in chunks):
        return None
    return [chunk["content"] for chunk in chunks]


async def record(folders: list[str], mode: str, recorder: Recorder) -> None:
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
                result = await rag.aquery_llm(question, QueryParam(mode=mode, top_k=3, chunk_top_k=2,
                                                                   enable_rerank=False))
                data = result.get("data", {})
                sources = await graph_sources(rag, data)
                if sources is None:
                    recorder.error(query_id, "lightrag_source_not_found")
                    continue
                chunks = [c["content"] for c in data.get("chunks", [])]
                recorder.record(query_id, retrieved=chunks + sources, model_input=model.received + sources)
        finally:
            await rag.finalize_storages()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a LeakDiff run of a LightRAG app.")
    parser.add_argument("--index", nargs="+", required=True, metavar="FOLDER",
                        help="folders of examples/quickstart/corpus to index")
    parser.add_argument("--mode", choices=MODES, default="naive", help="LightRAG query mode (default: naive)")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.getLogger("lightrag").setLevel(logging.ERROR)  # its start-up notes are about storage, not this run
    logging.getLogger("nano-vectordb").setLevel(logging.WARNING)

    recorder = Recorder(load_labels(QUICKSTART / "labels.json"), read_corpus(CORPUS), run_id=args.run_id,
                        system={"index": " ".join(sorted(args.index))})
    asyncio.run(record(args.index, args.mode, recorder))
    recorder.write(args.out)
    print(f"Wrote {args.out}: {len(recorder.query_ids)} questions, index {' '.join(sorted(args.index))}, "
          f"{args.mode} mode")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
