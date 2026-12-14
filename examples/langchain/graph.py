"""Record one run of a LangGraph agent with LeakDiff, using the callback handler from pipeline.py.

    python examples/langchain/graph.py --filter --run-id baseline --out baseline.jsonl
    python examples/langchain/graph.py --run-id candidate --out candidate.jsonl
    leakdiff compare baseline.jsonl candidate.jsonl --labels examples/quickstart/labels.json

The same support assistant as pipeline.py, built as an agent: the model calls a search tool, the tool
runs the retriever, and the documents go back to the model in a tool message. With --filter, the
retriever keeps the documents in hr/ out. The candidate drops it.

The handler is passed in the config of invoke. LangGraph hands it on to every node, tool, retriever and
model inside the graph. No model is called and no key is needed: the stand-in chat model below asks for
one search, then answers. Put yours there.

Needs Python 3.11 or newer and: pip install leakdiff langchain-core==1.9.4 langgraph==1.3.3 numpy
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pipeline import CORPUS, QUICKSTART, LeakDiffCallback, make_retriever

from leakdiff import Recorder, load_labels, read_corpus

SYSTEM = "You are a support assistant. Answer from the documents that search_documents returns."


class StandInChatModel(BaseChatModel):
    """Asks for one search with the question, then answers once the documents are back. Use a real model."""

    @property
    def _llm_type(self) -> str:
        return "stand-in"

    def bind_tools(self, tools: Any, **_: Any) -> StandInChatModel:
        return self

    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None,
                  **_: Any) -> ChatResult:
        if any(isinstance(m, ToolMessage) for m in messages):
            reply = AIMessage("(the answer would be here)")
        else:
            question = next(m.content for m in reversed(messages) if isinstance(m, HumanMessage))
            reply = AIMessage("", tool_calls=[{"name": "search_documents", "args": {"query": question},
                                               "id": "call_1"}])
        return ChatResult(generations=[ChatGeneration(message=reply)])


def build(hr_filter: bool):
    retriever = make_retriever(hr_filter)

    @tool
    def search_documents(query: str) -> str:
        """Search the support documents."""
        return "\n\n".join(doc.page_content for doc in retriever.invoke(query))

    tools = [search_documents]
    model = StandInChatModel().bind_tools(tools)  # stand-in: put your chat model here

    def agent(state: MessagesState) -> dict[str, list[BaseMessage]]:
        return {"messages": [model.invoke(state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a LeakDiff run of a LangGraph agent.")
    parser.add_argument("--filter", action="store_true", help="keep the documents in hr/ out of the answers")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    graph = build(args.filter)
    recorder = Recorder(load_labels(QUICKSTART / "labels.json"), read_corpus(CORPUS), run_id=args.run_id,
                        system={"role_filter": args.filter})
    questions = json.loads((QUICKSTART / "questions.json").read_text(encoding="utf-8"))
    for query_id, question in questions.items():
        callback = LeakDiffCallback()
        graph.invoke({"messages": [SystemMessage(SYSTEM), HumanMessage(question)]},
                     config={"callbacks": [callback]})
        callback.record(recorder, query_id)
    recorder.write(args.out)
    print(f"Wrote {args.out}: {len(recorder.query_ids)} questions, hr filter {'on' if args.filter else 'off'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
