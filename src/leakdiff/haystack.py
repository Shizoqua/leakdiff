"""``LeakDiffRecorder``: a Haystack component that records a LeakDiff run.

Install it with ``pip install "leakdiff[haystack]"``. It needs Python 3.11 or newer and Haystack 3.6
or newer. The rest of LeakDiff does not use Haystack, and ``import leakdiff`` never loads this module.

Put it between the retriever and the model. It receives the documents the retriever returned and the
prompt or chat messages the model is about to get, passes them on unchanged, and keeps them for the
question named by ``query_id``. ``write`` then matches everything against the labels, in memory, and
writes a ``leakdiff.run/1`` file: identifiers, counts and digests, never the text.

Content LeakDiff cannot read, such as a document with no text or an image in a message, makes that
question an error. Its comparison is then incomplete, never a pass.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from haystack import component, default_from_dict, default_to_dict
    from haystack.dataclasses import ChatMessage, Document
except ModuleNotFoundError as err:  # pragma: no cover - depends on what is installed
    raise ModuleNotFoundError('leakdiff.haystack needs Haystack: pip install "leakdiff[haystack]", '
                              "on Python 3.11 or newer") from err

from . import Recorder, load_labels, read_corpus

STAGES = ("retrieved", "model_input")
ERROR_NOT_TEXT = "haystack_content_not_text"


class _NotText(Exception):
    pass


def _document_texts(documents: list[Document]) -> list[str]:
    texts = []
    for doc in documents:
        if not isinstance(doc.content, str):
            raise _NotText
        texts.append(doc.content)
    return texts


def _message_texts(messages: list[ChatMessage]) -> list[str]:
    """Every piece of text in the messages: text, reasoning, tool call arguments and tool results."""
    texts: list[str] = []
    for message in messages:
        if message.images or message.files:
            raise _NotText
        texts.extend(message.texts)
        texts.extend(r.reasoning_text for r in message.reasonings)
        texts.extend(json.dumps(call.arguments, ensure_ascii=False, sort_keys=True) for call in message.tool_calls)
        for result in message.tool_call_results:
            if isinstance(result.result, str):
                texts.append(result.result)
                continue
            for part in result.result:
                text = getattr(part, "text", None)
                if not isinstance(text, str):
                    raise _NotText
                texts.append(text)
    return texts


@component
class LeakDiffRecorder:
    """Records what a pipeline retrieved and sent to the model, one question at a time.

    ```python
    recorder = LeakDiffRecorder(labels="labels.json", corpus="corpus", run_id="candidate")
    pipe.add_component("leakdiff", recorder)
    pipe.connect("retriever.documents", "leakdiff.documents")
    pipe.connect("prompt_builder.prompt", "leakdiff.messages")
    pipe.connect("leakdiff.messages", "llm.messages")

    for query_id, question in questions.items():
        pipe.run({"retriever": {"query": question}, "prompt_builder": {"question": question},
                  "leakdiff": {"query_id": query_id}})
    recorder.write("candidate.jsonl")
    ```
    """

    def __init__(self, labels: str, run_id: str, corpus: str | None = None,
                 system: dict[str, Any] | None = None, stages: list[str] | None = None):
        """
        :param labels: Path to the LeakDiff labels file.
        :param run_id: The ID written in the run file, such as ``baseline`` or ``candidate``.
        :param corpus: Path to the folder the labels point into. Needed for span labels.
        :param system: Settings to record in the run file, such as ``{"top_k": 5}``.
        :param stages: The stages to record: ``retrieved``, ``model_input`` or both (the default).
        """
        self.labels = labels
        self.run_id = run_id
        self.corpus = corpus
        self.system = dict(system or {})
        self.stages = list(STAGES) if stages is None else list(stages)
        if not self.stages or set(self.stages) - set(STAGES) or len(set(self.stages)) != len(self.stages):
            raise ValueError("stages must name retrieved, model_input or both")
        self._recorder = Recorder(load_labels(labels), read_corpus(corpus) if corpus else None, run_id=run_id,
                                  system=self.system, observed=self.stages)

    def to_dict(self) -> dict[str, Any]:
        return default_to_dict(self, labels=self.labels, run_id=self.run_id, corpus=self.corpus,
                               system=self.system, stages=self.stages)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LeakDiffRecorder:
        return default_from_dict(cls, data)

    @component.output_types(documents=list[Document], prompt=str, messages=list[ChatMessage])
    def run(self, query_id: str, documents: list[Document] | None = None, prompt: str | None = None,
            messages: list[ChatMessage] | None = None) -> dict[str, Any]:
        """Record one question and pass the inputs on unchanged.

        :param query_id: The question's ID in the labels.
        :param documents: What the retriever returned. Needed when ``retrieved`` is recorded.
        :param prompt: The prompt for a generator that takes text.
        :param messages: The messages for a chat generator. Give ``prompt`` or ``messages`` when
            ``model_input`` is recorded.
        """
        if "retrieved" in self.stages and documents is None:
            raise ValueError("LeakDiffRecorder records retrieved, but received no documents: connect the "
                             "retriever's documents to it")
        if "model_input" in self.stages and prompt is None and messages is None:
            raise ValueError("LeakDiffRecorder records model_input, but received no prompt or messages: connect "
                             "the prompt builder to it")
        try:
            retrieved = _document_texts(documents) if "retrieved" in self.stages else None
            sent = None
            if "model_input" in self.stages:
                sent = ([prompt] if prompt is not None else []) + _message_texts(messages or [])
        except _NotText:
            self._recorder.error(query_id, ERROR_NOT_TEXT)
        else:
            # Empty text holds nothing to match, so it is left out.
            self._recorder.record(query_id, retrieved=None if retrieved is None else [t for t in retrieved if t],
                                  model_input=None if sent is None else [t for t in sent if t])
        out: dict[str, Any] = {}
        if documents is not None:
            out["documents"] = documents
        if prompt is not None:
            out["prompt"] = prompt
        if messages is not None:
            out["messages"] = messages
        return out

    @property
    def query_ids(self) -> list[str]:
        """The questions recorded so far."""
        return self._recorder.query_ids

    def write(self, path: str | Path) -> None:
        """Write the run file: identifiers, counts and digests, never text."""
        self._recorder.write(path)

    def write_capture(self, path: str | Path) -> None:
        """Write a capture instead. It holds the raw text: keep it private."""
        self._recorder.write_capture(path)

    def clear(self) -> None:
        """Forget every recorded question, and the text held for it."""
        self._recorder.clear()
