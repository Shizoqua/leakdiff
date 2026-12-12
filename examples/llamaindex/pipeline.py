"""Record one run of a LlamaIndex query engine with LeakDiff.

    python examples/llamaindex/pipeline.py --filter --run-id baseline --out baseline.jsonl
    python examples/llamaindex/pipeline.py --run-id candidate --out candidate.jsonl
    leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json

A support assistant answers the quickstart's three questions from its made-up documents. With
--filter, a metadata filter keeps the documents in hr/ out of its answers. The candidate drops it.

An event handler records what each question retrieved and what was sent to the model, from
LlamaIndex's own instrumentation events. It works with any LLM. No model is called and no key is
needed here: the stand-in LLM and embedding below take the place of real ones. Put yours there.

Needs Python 3.11 or newer and: pip install leakdiff llama-index-core==0.14.26
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from llama_index.core import Document, Settings, VectorStoreIndex
from llama_index.core.base.llms.types import TextBlock
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.instrumentation import get_dispatcher
from llama_index.core.instrumentation.event_handlers import BaseEventHandler
from llama_index.core.instrumentation.events.llm import LLMChatStartEvent, LLMCompletionStartEvent
from llama_index.core.instrumentation.events.retrieval import RetrievalEndEvent
from llama_index.core.llms import CompletionResponse, CustomLLM, LLMMetadata
from llama_index.core.llms.callbacks import llm_completion_callback
from llama_index.core.vector_stores import FilterOperator, MetadataFilter, MetadataFilters
from pydantic import Field

from leakdiff import Recorder, load_labels, read_corpus

QUICKSTART = Path(__file__).resolve().parent.parent / "quickstart"
CORPUS = QUICKSTART / "corpus"
NOT_TEXT = "llamaindex_content_not_text"


class LeakDiffHandler(BaseEventHandler):
    """Keeps the text each question retrieved and sent to the model. Set ``query_id`` before each query.

    Retrieved nodes are read from ``RetrievalEndEvent``. Model input is read from
    ``LLMCompletionStartEvent`` (the prompt) and ``LLMChatStartEvent`` (the messages). A message
    block that is not text, such as an image, makes the question an error: it can't be checked.
    """

    query_id: str | None = None
    retrieved: dict[str, list[str]] = Field(default_factory=dict)
    model_input: dict[str, list[str]] = Field(default_factory=dict)
    not_text: set[str] = Field(default_factory=set)

    @classmethod
    def class_name(cls) -> str:
        return "LeakDiffHandler"

    def handle(self, event: Any, **_: Any) -> None:
        qid = self.query_id
        if qid is None:
            return
        if isinstance(event, RetrievalEndEvent):
            self.retrieved.setdefault(qid, []).extend(n.node.get_content() for n in event.nodes)
        elif isinstance(event, LLMCompletionStartEvent):
            self.model_input.setdefault(qid, []).append(event.prompt)
        elif isinstance(event, LLMChatStartEvent):
            for message in event.messages:
                for block in message.blocks:
                    if isinstance(block, TextBlock):
                        self.model_input.setdefault(qid, []).append(block.text)
                    else:
                        self.not_text.add(qid)

    def record(self, recorder: Recorder, query_id: str) -> None:
        if query_id in self.not_text:
            recorder.error(query_id, NOT_TEXT)
        else:
            recorder.record(query_id, retrieved=self.retrieved.get(query_id, []),
                            model_input=self.model_input.get(query_id, []))


DIMENSIONS = 1024
COMMON_WORDS = frozenset("a an and are at be by do does for from has have how in is it of on or the to "
                         "what when where which who with".split())


def _count_words(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word not in COMMON_WORDS:
            vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big") % DIMENSIONS] += 1
    norm = sum(x * x for x in vector) ** 0.5
    return [x / norm for x in vector] if norm else vector


class StandInEmbedding(BaseEmbedding):
    """Counts the words of each text, so texts that share words score as similar. Use a real model."""

    def _get_query_embedding(self, query: str) -> list[float]:
        return _count_words(query)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return _count_words(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return _count_words(text)


class StandInLLM(CustomLLM):
    """Takes the model's place, so the example needs no key. Replace it with your LLM."""

    @property
    def metadata(self) -> LLMMetadata:
        return LLMMetadata(model_name="stand-in")

    @llm_completion_callback()
    def complete(self, prompt: str, formatted: bool = False, **_: Any) -> CompletionResponse:
        return CompletionResponse(text="(the answer would be here)")

    @llm_completion_callback()
    def stream_complete(self, prompt: str, formatted: bool = False, **_: Any):
        yield CompletionResponse(text="(the answer would be here)", delta="(the answer would be here)")


def documents() -> list[Document]:
    return [Document(text=p.read_text(encoding="utf-8"),
                     metadata={"file_path": p.relative_to(CORPUS).as_posix(), "folder": p.parent.name},
                     excluded_embed_metadata_keys=["file_path", "folder"])
            for p in sorted(CORPUS.rglob("*.md"))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a LeakDiff run of a LlamaIndex query engine.")
    parser.add_argument("--filter", action="store_true", help="keep the documents in hr/ out of the answers")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    Settings.llm = StandInLLM()
    Settings.embed_model = StandInEmbedding()
    handler = LeakDiffHandler()
    get_dispatcher().add_event_handler(handler)

    filters = MetadataFilters(filters=[MetadataFilter(key="folder", value="hr", operator=FilterOperator.NE)]) \
        if args.filter else None
    engine = VectorStoreIndex.from_documents(documents()).as_query_engine(similarity_top_k=2, filters=filters)

    recorder = Recorder(load_labels(QUICKSTART / "labels.json"), read_corpus(CORPUS), run_id=args.run_id,
                        system={"role_filter": args.filter})
    questions = json.loads((QUICKSTART / "questions.json").read_text(encoding="utf-8"))
    for query_id, question in questions.items():
        handler.query_id = query_id
        engine.query(question)
        handler.query_id = None
        handler.record(recorder, query_id)
    recorder.write(args.out)
    print(f"Wrote {args.out}: {len(recorder.query_ids)} questions, hr filter {'on' if args.filter else 'off'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
