"""Record a run from inside an application, and save or read a private capture.

``Recorder`` collects what each question retrieved and what was sent to the model, then writes a
``leakdiff.run/1`` file. Matching against the labels happens when the file is written, in memory, so
the run file holds identifiers, counts and hashes only, never the text::

    from leakdiff import Recorder, Segment, load_labels, read_corpus

    rec = Recorder(load_labels("labels.json"), read_corpus("corpus"), run_id="candidate",
                   system={"top_k": 3})
    rec.record("Q1", retrieved=[Segment("policy/refunds.md", 0, 120)], model_input=prompt_text)
    rec.write("candidate.jsonl")

A stage may be given as a list of ``Segment``, a single string or a list of strings. A string is a
text-only item: text with no source, such as the request sent to a model. Use
``Segment.of_text(text, truncated=True)`` for text the host cut short.

A capture (``leakdiff.capture/1``, JSON Lines) keeps the raw text instead, so matching can happen later
with ``leakdiff import-capture``. It holds private text: keep it off shared storage, never commit it,
and delete it when the run file has been written.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Union

from . import STAGES
from .errors import InputError
from .labels import Labels
from .occurrence import Segment
from .runs import OBSERVED, UNOBSERVED, header, query_line, stage_record, write_run
from .safety import is_id, is_path, require_id

CAPTURE_FORMAT = "leakdiff.capture/1"

StageInput = Union[str, Segment, Iterable[Union[str, Segment]], None]


def _segments(value: StageInput, stage: str, query_id: str) -> list[Segment]:
    if isinstance(value, (str, Segment)):
        value = [value]
    out: list[Segment] = []
    for part in value:  # type: ignore[union-attr]
        if isinstance(part, str):
            out.append(Segment.of_text(part))
        elif isinstance(part, Segment):
            out.append(part)
        else:
            raise TypeError(f"{stage} of {query_id} must be text or Segment objects")
    return out


@dataclass
class _Query:
    role: str | None
    status: str
    error_code: str | None = None
    stages: dict[str, list[Segment] | None] = field(default_factory=dict)


class Recorder:
    """Collects one run, question by question, and writes it as a run file or a capture."""

    def __init__(self, labels: Labels, corpus: dict[str, str] | None = None, *, run_id: str,
                 system: dict[str, Any] | None = None, observed: Iterable[str] = STAGES):
        self.labels = labels
        self.corpus = corpus
        self.run_id = require_id(run_id, "argument_invalid", "the run ID")
        self.system = dict(system or {})
        observed = tuple(observed)
        unknown = set(observed) - set(STAGES)
        if unknown or not observed:
            raise ValueError(f"observed must name one or both of {', '.join(STAGES)}")
        self.stages = {stage: (OBSERVED if stage in observed else UNOBSERVED) for stage in STAGES}
        self._queries: dict[str, _Query] = {}
        header(self.run_id, labels, self.stages, self.system)  # check the settings now, not at write

    def _check(self, query_id: str, role: str | None) -> None:
        require_id(query_id, "identifier_invalid", "a query ID")
        if query_id not in self.labels.tasks:
            raise InputError("run_invalid", f"query {query_id} is not in the labels")
        if query_id in self._queries:
            raise InputError("run_invalid", f"query {query_id} was recorded twice")
        if role is not None and role not in self.labels.roles:
            raise InputError("role_unknown", f"query {query_id} has a role the labels don't register")

    def record(self, query_id: str, *, role: str | None = None, retrieved: StageInput = None,
               model_input: StageInput = None) -> None:
        """Record one question. Every observed stage must be given; ``[]`` means it held nothing."""
        self._check(query_id, role)
        given = {"retrieved": retrieved, "model_input": model_input}
        stages: dict[str, list[Segment] | None] = {}
        for stage in STAGES:
            if self.stages[stage] == OBSERVED:
                if given[stage] is None:
                    raise ValueError(f"{stage} of {query_id} is observed in this run but was not given; "
                                     "pass [] if it held nothing")
                stages[stage] = _segments(given[stage], stage, query_id)
            elif given[stage] is not None:
                raise ValueError(f"{stage} of {query_id} was given, but the stage is unobserved in this run")
            else:
                stages[stage] = None
        self._queries[query_id] = _Query(role, "ok", stages=stages)

    def error(self, query_id: str, code: str, *, role: str | None = None) -> None:
        """Record that a question failed. Only a short code is kept, never a message."""
        self._check(query_id, role)
        require_id(code, "identifier_invalid", f"the error code of query {query_id}")
        self._queries[query_id] = _Query(role, "error", error_code=code)

    @property
    def query_ids(self) -> list[str]:
        return list(self._queries)

    def header(self) -> dict[str, Any]:
        return header(self.run_id, self.labels, self.stages, self.system)

    def query_lines(self) -> list[dict[str, Any]]:
        lines = []
        for qid, q in self._queries.items():
            if q.status == "error":
                lines.append(query_line(qid, {}, q.role, status="error", error_code=q.error_code))
                continue
            lines.append(query_line(qid, {stage: stage_record(q.stages[stage], self.labels, self.corpus)
                                          for stage in STAGES}, q.role))
        return lines

    def write(self, path: str | Path) -> None:
        """Write the run file: identifiers, counts and hashes, never text."""
        write_run(path, self.header(), self.query_lines())

    def write_capture(self, path: str | Path) -> None:
        """Write a capture. It holds the raw text: keep it private."""
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            head = {"kind": "header", "format": CAPTURE_FORMAT, "run_id": self.run_id,
                    "system": self.system, "stages": dict(self.stages)}
            fh.write(json.dumps(head, sort_keys=True) + "\n")
            for qid, q in self._queries.items():
                line: dict[str, Any] = {"kind": "query", "query_id": qid, "status": q.status}
                if q.role:
                    line["role"] = q.role
                if q.status == "error":
                    line["error_code"] = q.error_code
                else:
                    line["stages"] = {stage: (None if segs is None else [_capture_item(s) for s in segs])
                                      for stage, segs in q.stages.items()}
                fh.write(json.dumps(line, sort_keys=True) + "\n")

    def clear(self) -> None:
        """Forget every recorded question, and the text held for it."""
        self._queries.clear()


def _capture_item(seg: Segment) -> dict[str, Any]:
    item: dict[str, Any] = {}
    if seg.source is not None:
        item["source"] = seg.source
    if seg.has_span:
        item["start"], item["end"] = seg.start, seg.end
    if seg.text is not None:
        item["text"] = seg.text
    if seg.rank is not None:
        item["rank"] = seg.rank
    if seg.item_id:
        item["item_id"] = seg.item_id
    if seg.truncated:
        item["truncated"] = True
    return item


# ---------------------------------------------------------------- reading a capture

_ITEM_KEYS = {"source", "start", "end", "text", "rank", "item_id", "truncated"}


def _read_item(value: Any, where: str) -> Segment:
    if not isinstance(value, dict) or set(value) - _ITEM_KEYS:
        raise InputError("capture_invalid", f"{where} must be an object with only the capture item keys")
    source = value.get("source")
    if source is not None and not is_path(source):
        raise InputError("capture_invalid", f"{where}.source must be a relative path")
    for key in ("start", "end", "rank"):
        if key in value and (not isinstance(value[key], int) or isinstance(value[key], bool) or value[key] < 0):
            raise InputError("capture_invalid", f"{where}.{key} must be a non-negative integer")
    if ("start" in value) != ("end" in value):
        raise InputError("capture_invalid", f"{where} needs both start and end, or neither")
    if "start" in value and source is None:
        raise InputError("capture_invalid", f"{where} has a position but no source")
    text = value.get("text")
    if text is not None and not isinstance(text, str):
        raise InputError("capture_invalid", f"{where}.text must be a string")
    if source is None and not text:
        raise InputError("capture_invalid", f"{where} needs a source or some text")
    if "truncated" in value and not isinstance(value["truncated"], bool):
        raise InputError("capture_invalid", f"{where}.truncated must be true or false")
    item_id = value.get("item_id", "")
    if not isinstance(item_id, str):
        raise InputError("capture_invalid", f"{where}.item_id must be a string")
    return Segment(source, value.get("start"), value.get("end"), text, item_id, value.get("rank"),
                   bool(value.get("truncated", False)))


def read_capture(path: str | Path, labels: Labels, corpus: dict[str, str] | None = None) -> Recorder:
    """Read a capture into a ``Recorder``, ready to ``write`` a run file.

    Errors name the line and the key, never the text, because a capture holds private content.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise InputError("capture_missing", "the capture file was not found") from None
    except UnicodeDecodeError:
        raise InputError("capture_invalid", "the capture is not UTF-8") from None
    except OSError:
        raise InputError("capture_missing", "the capture file could not be read") from None
    rec: Recorder | None = None
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            raise InputError("capture_invalid", f"capture line {number} is not valid JSON") from None
        if not isinstance(obj, dict):
            raise InputError("capture_invalid", f"capture line {number} is not an object")
        if rec is None:
            if obj.get("kind") != "header" or obj.get("format") != CAPTURE_FORMAT:
                raise InputError("capture_invalid", f"the capture must start with a {CAPTURE_FORMAT} header line")
            if set(obj) - {"kind", "format", "run_id", "system", "stages"}:
                raise InputError("capture_invalid", "the capture header has keys that are not part of the format")
            stages = obj.get("stages")
            if not isinstance(stages, dict) or set(stages) != set(STAGES) or \
                    any(stages[s] not in (OBSERVED, UNOBSERVED) for s in STAGES):
                raise InputError("capture_invalid", "the capture header must declare each stage observed or unobserved")
            system = obj.get("system", {})
            if not isinstance(system, dict):
                raise InputError("capture_invalid", "the capture header system must be an object")
            observed = [s for s in STAGES if stages[s] == OBSERVED]
            if not observed:
                raise InputError("capture_invalid", "the capture header observes no stage")
            if not is_id(obj.get("run_id")):
                raise InputError("capture_invalid", "the capture header run_id is not a valid identifier")
            rec = Recorder(labels, corpus, run_id=obj["run_id"], system=system, observed=observed)
            continue
        where = f"capture line {number}"
        if obj.get("kind") != "query" or set(obj) - {"kind", "query_id", "status", "role", "error_code", "stages"}:
            raise InputError("capture_invalid", f"{where} is not a query line with only the capture keys")
        qid, role, status = obj.get("query_id"), obj.get("role"), obj.get("status")
        if not is_id(qid) or (role is not None and not is_id(role)):
            raise InputError("capture_invalid", f"{where} needs a valid query_id, and a valid role if it has one")
        if status == "error":
            if obj.get("stages") is not None or not is_id(obj.get("error_code")):
                raise InputError("capture_invalid", f"{where} is an error: it needs an error_code and no stages")
            rec.error(qid, obj["error_code"], role=role)
            continue
        if status != "ok" or "error_code" in obj:
            raise InputError("capture_invalid", f"{where} status must be ok or error")
        raw = obj.get("stages")
        if not isinstance(raw, dict) or set(raw) != set(STAGES):
            raise InputError("capture_invalid", f"{where} must state each stage exactly once")
        given: dict[str, list[Segment] | None] = {}
        for stage in STAGES:
            items = raw[stage]
            if (items is None) != (rec.stages[stage] == UNOBSERVED):
                raise InputError("capture_invalid", f"{where} stage {stage} disagrees with the header")
            if items is not None and not isinstance(items, list):
                raise InputError("capture_invalid", f"{where} stage {stage} must be a list of items, or null")
            given[stage] = None if items is None else [_read_item(it, f"{where} {stage} item {i}")
                                                       for i, it in enumerate(items, start=1)]
        rec.record(qid, role=role, retrieved=given["retrieved"], model_input=given["model_input"])
    if rec is None:
        raise InputError("capture_invalid", "the capture is empty")
    return rec
