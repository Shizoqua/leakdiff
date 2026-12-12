"""Read OpenInference traces in the OpenTelemetry JSON format into a ``Recorder``.

Many frameworks can write OpenInference traces: spans with attributes such as
``retrieval.documents.0.document.content`` and ``llm.input_messages.0.message.content``. This module reads
them from OTLP JSON, the format the OpenTelemetry Collector's file exporter writes: one
``{"resourceSpans": [...]}`` object per line, or one such object for the whole file.

Each question is found through a key in the ``metadata`` attribute of its spans, ``leakdiff_query_id``
by default, which the application sets while it answers that question. Every trace must carry it.
Traces that carry the same question ID are read together.

- **retrieved** is the text of every document in the question's retriever spans.
- **model_input** is the text of every message, tool call argument, or prompt in the question's LLM
  spans. A record sent in any of the calls counts.

A question with no retriever span, or no LLM span, for an observed stage is recorded as an error, so
its comparison is incomplete. So is text OpenInference hid (``__REDACTED__``), and an LLM span with no
input text unless it only wraps another LLM span that has some. LlamaIndex, for one, writes such a
wrapper around each call. Hidden text is never read as a stage that held nothing. A message part that
is not text, such as an image, can't be checked, so it makes the question incomplete too.

The traces hold private text. Errors name files, lines, trace IDs and keys, never the text.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from . import STAGES
from .errors import InputError
from .labels import Labels
from .recorder import Recorder
from .safety import is_id

QUERY_ID_KEY = "leakdiff_query_id"
REDACTED = "__REDACTED__"

ERROR_NO_RETRIEVER = "trace_no_retriever"
ERROR_NO_MODEL_CALL = "trace_no_model_call"
ERROR_TEXT_HIDDEN = "trace_text_hidden"
ERROR_NOT_TEXT = "trace_content_not_text"

_DOC_CONTENT = re.compile(r"retrieval\.documents\.(\d+)\.document\.(content|id)")
_MESSAGE_TEXT = re.compile(r"llm\.input_messages\.(\d+)\.message\.(?:content"
                           r"|contents\.(\d+)\.message_content\.(.+))")
_TOOL_ARGUMENTS = re.compile(r"llm\.input_messages\.(\d+)\.message\.tool_calls\.(\d+)"
                             r"\.tool_call\.function\.arguments")
_PROMPT_TEXT = re.compile(r"llm\.prompts\.(\d+)\.prompt\.text")


class _Span:
    __slots__ = ("trace_id", "span_id", "parent_id", "kind", "attrs")

    def __init__(self, trace_id: str, span_id: Any, parent_id: Any, kind: str, attrs: dict[str, Any]):
        self.trace_id, self.kind, self.attrs = trace_id, kind, attrs
        self.span_id = (trace_id, span_id) if isinstance(span_id, str) and span_id else None
        self.parent_id = (trace_id, parent_id) if isinstance(parent_id, str) and parent_id else None


def _value(value: Any) -> Any:
    """The Python value of an OTLP ``AnyValue``. Only strings and lists of strings matter here."""
    if not isinstance(value, dict):
        return None
    if "stringValue" in value:
        return value["stringValue"]
    if "arrayValue" in value:
        values = value["arrayValue"].get("values", []) if isinstance(value["arrayValue"], dict) else []
        return [_value(v) for v in values] if isinstance(values, list) else None
    return None


def _spans_of(request: Any, where: str) -> Iterable[_Span]:
    if not isinstance(request, dict) or not isinstance(request.get("resourceSpans"), list):
        raise InputError("trace_invalid", f"{where} is not an OTLP JSON object with resourceSpans")
    for resource in request["resourceSpans"]:
        scopes = resource.get("scopeSpans", []) if isinstance(resource, dict) else None
        if not isinstance(scopes, list):
            raise InputError("trace_invalid", f"{where} has resourceSpans without a scopeSpans list")
        for scope in scopes:
            spans = scope.get("spans", []) if isinstance(scope, dict) else None
            if not isinstance(spans, list):
                raise InputError("trace_invalid", f"{where} has scopeSpans without a spans list")
            for span in spans:
                if not isinstance(span, dict) or not isinstance(span.get("traceId"), str) or \
                        not isinstance(span.get("attributes", []), list):
                    raise InputError("trace_invalid", f"{where} has a span without a traceId or attributes list")
                attrs: dict[str, Any] = {}
                for attr in span.get("attributes", []):
                    if isinstance(attr, dict) and isinstance(attr.get("key"), str):
                        attrs[attr["key"]] = _value(attr.get("value"))
                kind = attrs.get("openinference.span.kind")
                yield _Span(span["traceId"], span.get("spanId"), span.get("parentSpanId"),
                            kind.upper() if isinstance(kind, str) else "", attrs)


def _read_spans(path: str | Path) -> list[_Span]:
    name = Path(path).name
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise InputError("trace_missing", f"the trace file {name} was not found") from None
    except UnicodeDecodeError:
        raise InputError("trace_invalid", f"the trace file {name} is not UTF-8") from None
    except OSError:
        raise InputError("trace_missing", f"the trace file {name} could not be read") from None
    try:
        whole = json.loads(text)
    except json.JSONDecodeError:
        whole = None
    if whole is not None:
        return list(_spans_of(whole, f"the trace file {name}"))
    spans: list[_Span] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            raise InputError("trace_invalid", f"{name} line {number} is not valid JSON") from None
        spans.extend(_spans_of(obj, f"{name} line {number}"))
    return spans


def _query_id(span: _Span, key: str) -> str | None:
    raw = span.attrs.get("metadata")
    if not isinstance(raw, str):
        return None
    try:
        metadata = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(metadata, dict) or key not in metadata:
        return None
    value = metadata[key]
    if not is_id(value):
        raise InputError("trace_invalid", f"trace {span.trace_id} has a {key} that is not a valid query ID")
    return value


class _Hidden(Exception):
    pass


class _NotText(Exception):
    pass


def _text(value: Any) -> str:
    if not isinstance(value, str) or value == REDACTED:
        raise _Hidden
    return value


def _documents(span: _Span) -> list[str]:
    """The text of each document a retriever span returned, in order."""
    found: dict[int, dict[str, Any]] = defaultdict(dict)
    for key, value in span.attrs.items():
        m = _DOC_CONTENT.fullmatch(key)
        if m:
            found[int(m.group(1))][m.group(2)] = value
    # A document with an ID but no content had its text dropped: that is hidden, not empty.
    return [_text(found[i].get("content")) for i in sorted(found)]


def _model_input(span: _Span) -> list[str]:
    """The text of each message, tool call, or prompt an LLM span sent. ``[]`` when it has none."""
    parts: dict[tuple[int, int], str] = {}
    tool_calls: dict[tuple[int, int], str] = {}
    content_types: dict[tuple[int, int], Any] = {}
    other_parts: set[tuple[int, int]] = set()
    for key, value in span.attrs.items():
        m = _MESSAGE_TEXT.fullmatch(key)
        if m:
            message, part, leaf = int(m.group(1)), m.group(2), m.group(3)
            if part is None:
                parts[(message, -1)] = _text(value)
            elif leaf == "text":
                parts[(message, int(part))] = _text(value)
            elif leaf == "type":
                content_types[(message, int(part))] = value
            else:
                other_parts.add((message, int(part)))
            continue
        m = _TOOL_ARGUMENTS.fullmatch(key)
        if m:
            tool_calls[(int(m.group(1)), int(m.group(2)))] = _text(value)
            continue
        m = _PROMPT_TEXT.fullmatch(key)
        if m:
            parts[(-1, int(m.group(1)))] = _text(value)
    prompts = span.attrs.get("llm.prompts")
    if isinstance(prompts, list):
        for i, prompt in enumerate(prompts):
            parts[(-2, i)] = _text(prompt)
    elif prompts is not None:
        raise _Hidden
    # A part that is not text, such as an image, can't be checked. A text part whose text was dropped is hidden.
    if any(kind is not None and kind != "text" for kind in content_types.values()) or other_parts - parts.keys():
        raise _NotText
    for where, kind in content_types.items():
        if kind == "text" and where not in parts:
            raise _Hidden
    return [parts[k] for k in sorted(parts)] + [tool_calls[k] for k in sorted(tool_calls)]


def _sent(calls: list[_Span], spans: list[_Span]) -> list[str]:
    """The model input of one question. A call with no input text must wrap a call that has some."""
    texts = {id(s): _model_input(s) for s in calls}
    parents = {s.span_id: s.parent_id for s in spans if s.span_id is not None}
    wrappers: set[Any] = set()
    for call in calls:
        if not texts[id(call)]:
            continue
        seen, parent = set(), call.parent_id
        while parent is not None and parent not in seen:
            seen.add(parent)
            wrappers.add(parent)
            parent = parents.get(parent)
    for call in calls:
        if not texts[id(call)] and (call.span_id is None or call.span_id not in wrappers):
            raise _Hidden
    return [t for call in calls for t in texts[id(call)]]


def read_trace(paths: str | Path | Iterable[str | Path], labels: Labels, corpus: dict[str, str] | None = None,
               *, run_id: str, system: dict[str, Any] | None = None, stages: Iterable[str] = STAGES,
               query_id_key: str = QUERY_ID_KEY) -> Recorder:
    """Read OpenInference traces in OTLP JSON into a ``Recorder``, ready to ``write`` a run file."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    recorder = Recorder(labels, corpus, run_id=run_id, system=system, observed=stages)
    observed = [stage for stage in STAGES if recorder.stages[stage] == "observed"]

    by_trace: dict[str, list[_Span]] = defaultdict(list)
    for path in paths:
        for span in _read_spans(path):
            by_trace[span.trace_id].append(span)

    by_query: dict[str, list[_Span]] = defaultdict(list)
    for trace_id, spans in by_trace.items():
        ids = {qid for qid in (_query_id(s, query_id_key) for s in spans) if qid is not None}
        if not ids:
            raise InputError("trace_invalid", f"trace {trace_id} has no {query_id_key} in its metadata")
        if len(ids) > 1:
            raise InputError("trace_invalid", f"trace {trace_id} names more than one {query_id_key}")
        by_query[ids.pop()].extend(spans)

    for query_id, spans in by_query.items():
        retrievers = [s for s in spans if s.kind == "RETRIEVER"]
        calls = [s for s in spans if s.kind == "LLM"]
        if "retrieved" in observed and not retrievers:
            recorder.error(query_id, ERROR_NO_RETRIEVER)
            continue
        if "model_input" in observed and not calls:
            recorder.error(query_id, ERROR_NO_MODEL_CALL)
            continue
        try:
            # Empty text holds nothing to match, so it is left out.
            retrieved = [t for s in retrievers for t in _documents(s) if t] if "retrieved" in observed else None
            model_input = [t for t in _sent(calls, spans) if t] if "model_input" in observed else None
        except _Hidden:
            recorder.error(query_id, ERROR_TEXT_HIDDEN)
            continue
        except _NotText:
            recorder.error(query_id, ERROR_NOT_TEXT)
            continue
        recorder.record(query_id, retrieved=retrieved, model_input=model_input)
    return recorder
