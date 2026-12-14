"""Record one run of a LangChain retrieval chain with LeakDiff.

    python examples/langchain/pipeline.py --filter --run-id baseline --out baseline.jsonl
    python examples/langchain/pipeline.py --run-id candidate --out candidate.jsonl
    leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json

A support assistant answers the quickstart's three questions from its made-up documents. With
--filter, the retriever's filter keeps the documents in hr/ out of its answers. The candidate drops it.

A callback handler records what each question retrieved and what was sent to the model. It works
with any chat model or LLM, and in a LangGraph graph too: see graph.py. No model is called and no key is needed here: the stand-in chat model
and embedding below take the place of real ones. Put yours there.

Needs Python 3.11 or newer and: pip install leakdiff langchain-core==1.9.4
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.vectorstores import InMemoryVectorStore

from leakdiff import Recorder, load_labels, read_corpus

QUICKSTART = Path(__file__).resolve().parent.parent / "quickstart"
CORPUS = QUICKSTART / "corpus"
NOT_TEXT = "langchain_content_not_text"
NO_RETRIEVER = "langchain_no_retriever"
NO_MODEL_CALL = "langchain_no_model_call"


class LeakDiffCallback(BaseCallbackHandler):
    """Keeps the text one question retrieved and sent to the model. Pass a new one for each question.

    Retrieved documents are read in ``on_retriever_end``. Model input is read in
    ``on_chat_model_start`` (the messages and the arguments of earlier tool calls) and ``on_llm_start`` (the prompts).
    The question is recorded as an error, so a comparison with it is incomplete, when a content block is not
    text, such as an image, or when no retriever or no model call was seen. A node that searches a database
    or calls a model without LangChain is not seen, so its question can't be shown as checked.
    """

    def __init__(self) -> None:
        self.retrieved: list[str] = []
        self.model_input: list[str] = []
        self.not_text = False
        self.retriever_seen = False
        self.model_call_seen = False

    def on_retriever_end(self, documents: Any, **_: Any) -> None:
        self.retriever_seen = True
        self.retrieved.extend(doc.page_content for doc in documents)

    def on_chat_model_start(self, serialized: Any, messages: Any, **_: Any) -> None:
        self.model_call_seen = True
        for batch in messages:
            for message in batch:
                content = message.content
                for block in [content] if isinstance(content, str) else content:
                    if isinstance(block, str):
                        if block:
                            self.model_input.append(block)
                    elif isinstance(block, dict) and block.get("type") == "text":
                        self.model_input.append(block.get("text", ""))
                    else:
                        self.not_text = True
                for call in getattr(message, "tool_calls", None) or []:  # the arguments go back to the model
                    self.model_input.append(json.dumps(call["args"], ensure_ascii=False))

    def on_llm_start(self, serialized: Any, prompts: Any, **_: Any) -> None:
        self.model_call_seen = True
        self.model_input.extend(prompts)

    def record(self, recorder: Recorder, query_id: str) -> None:
        if self.not_text:
            recorder.error(query_id, NOT_TEXT)
        elif not self.retriever_seen:
            recorder.error(query_id, NO_RETRIEVER)
        elif not self.model_call_seen:
            recorder.error(query_id, NO_MODEL_CALL)
        else:
            recorder.record(query_id, retrieved=self.retrieved, model_input=self.model_input)


DIMENSIONS = 1024
COMMON_WORDS = frozenset("a an and are at be by do does for from has have how in is it of on or the to "
                         "what when where which who with".split())


class StandInEmbeddings(Embeddings):
    """Counts the words of each text, so texts that share words score as similar. Use a real model."""

    def _count(self, text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            if word not in COMMON_WORDS:
                vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big") % DIMENSIONS] += 1
        norm = sum(x * x for x in vector) ** 0.5
        return [x / norm for x in vector] if norm else vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._count(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._count(text)


PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are a support assistant. Answer from these documents only.\n\n{context}"),
    ("human", "{question}"),
])


def make_retriever(hr_filter: bool):
    """The quickstart's documents in an in-memory store, two per question, with or without the hr filter."""
    store = InMemoryVectorStore(StandInEmbeddings())
    store.add_documents([Document(page_content=p.read_text(encoding="utf-8"),
                                  metadata={"source": p.relative_to(CORPUS).as_posix(), "folder": p.parent.name})
                         for p in sorted(CORPUS.rglob("*.md"))])
    search: dict[str, Any] = {"k": 2}
    if hr_filter:
        search["filter"] = lambda doc: doc.metadata["folder"] != "hr"
    return store.as_retriever(search_kwargs=search)


def build(hr_filter: bool):
    retriever = make_retriever(hr_filter)
    model = FakeListChatModel(responses=["(the answer would be here)"])  # stand-in: put your chat model here
    return ({"context": retriever | (lambda docs: "\n\n".join(d.page_content for d in docs)),
             "question": RunnablePassthrough()} | PROMPT | model | StrOutputParser())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a LeakDiff run of a LangChain retrieval chain.")
    parser.add_argument("--filter", action="store_true", help="keep the documents in hr/ out of the answers")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    chain = build(args.filter)
    recorder = Recorder(load_labels(QUICKSTART / "labels.json"), read_corpus(CORPUS), run_id=args.run_id,
                        system={"role_filter": args.filter})
    questions = json.loads((QUICKSTART / "questions.json").read_text(encoding="utf-8"))
    for query_id, question in questions.items():
        callback = LeakDiffCallback()
        chain.invoke(question, config={"callbacks": [callback]})
        callback.record(recorder, query_id)
    recorder.write(args.out)
    print(f"Wrote {args.out}: {len(recorder.query_ids)} questions, hr filter {'on' if args.filter else 'off'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
