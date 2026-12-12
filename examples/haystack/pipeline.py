"""Record one run of a Haystack pipeline with LeakDiffRecorder.

    python examples/haystack/pipeline.py --top-k 2 --run-id baseline --out baseline.jsonl
    python examples/haystack/pipeline.py --top-k 3 --run-id candidate --out candidate.jsonl
    leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json

A support assistant answers the quickstart's three questions from its made-up documents: a BM25
retriever, a chat prompt builder, the recorder, then the model. No model is called: StandInChat
takes the model's place. Put your own chat generator there, such as OpenAIChatGenerator.

Needs Python 3.11 or newer and: pip install "leakdiff[haystack]"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from haystack import Document, Pipeline, component
from haystack.components.builders import ChatPromptBuilder
from haystack.components.retrievers.in_memory import InMemoryBM25Retriever
from haystack.dataclasses import ChatMessage
from haystack.document_stores.in_memory import InMemoryDocumentStore

from leakdiff.haystack import LeakDiffRecorder

QUICKSTART = Path(__file__).resolve().parent.parent / "quickstart"

TEMPLATE = [
    ChatMessage.from_system("You are a support assistant. Answer from these documents only."),
    ChatMessage.from_user("{% for d in documents %}{{ d.content }}\n{% endfor %}Question: {{ question }}"),
]


@component
class StandInChat:
    """Takes the model's place, so the example needs no key. Replace it with your chat generator."""

    @component.output_types(replies=list[ChatMessage])
    def run(self, messages: list[ChatMessage]):
        return {"replies": [ChatMessage.from_assistant("(the answer would be here)")]}


def build(recorder: LeakDiffRecorder, top_k: int) -> Pipeline:
    store = InMemoryDocumentStore()
    corpus = QUICKSTART / "corpus"
    store.write_documents([Document(content=p.read_text(encoding="utf-8"),
                                    meta={"file_path": p.relative_to(corpus).as_posix()})
                           for p in sorted(corpus.rglob("*.md"))])
    pipe = Pipeline()
    pipe.add_component("retriever", InMemoryBM25Retriever(store, top_k=top_k))
    pipe.add_component("prompt_builder", ChatPromptBuilder(template=TEMPLATE, required_variables=["question", "documents"]))
    pipe.add_component("leakdiff", recorder)
    pipe.add_component("llm", StandInChat())
    pipe.connect("retriever.documents", "prompt_builder.documents")
    pipe.connect("retriever.documents", "leakdiff.documents")
    pipe.connect("prompt_builder.prompt", "leakdiff.messages")
    pipe.connect("leakdiff.messages", "llm.messages")
    return pipe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a LeakDiff run of a Haystack pipeline.")
    parser.add_argument("--top-k", type=int, default=2, help="documents the retriever returns (default 2)")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    recorder = LeakDiffRecorder(labels=str(QUICKSTART / "labels.json"), corpus=str(QUICKSTART / "corpus"),
                                run_id=args.run_id, system={"top_k": args.top_k})
    pipe = build(recorder, args.top_k)
    questions = json.loads((QUICKSTART / "questions.json").read_text(encoding="utf-8"))
    for query_id, question in questions.items():
        pipe.run({"retriever": {"query": question}, "prompt_builder": {"question": question},
                  "leakdiff": {"query_id": query_id}})
    recorder.write(args.out)
    print(f"Wrote {args.out}: {len(recorder.query_ids)} questions, top_k {args.top_k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
