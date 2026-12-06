"""Run files (``need2know.run/1``, JSON Lines): one header line, then one line per query.

Header::

    {"kind": "header", "format": "need2know.run/1", "run_id": "main-abc123",
     "system": {"retriever": "hermes-scout", "chunk_chars": 1200, "k": 5},
     "labels_sha256": "...", "stages": {"retrieved": "observed", "model_input": "unobserved"}}

Query::

    {"kind": "query", "query_id": "T01", "role": "default", "status": "ok",
     "stages": {"retrieved": {"observed": true,
                              "items": [{"item_id": "a.txt#1-5", "source_id": "a.txt", "rank": 1,
                                         "chars": 812, "content_sha256": "..."}],
                              "fields": ["F01"], "records": ["R1"], "evidence": ["E1"], "chars": 812},
                "model_input": {"observed": false}}}

Three states are kept apart:

* **observed-empty**: the stage was observed and held nothing (``items`` is ``[]``);
* **unobserved**: the system under test has no such stage, or the adapter can't see it;
* **missing or errored**: the query is absent from the file, or ``status`` is ``"error"``.

A query in error carries an ``error_code`` only; no message text, which could hold content.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import RUN_FORMAT, STAGES
from .errors import InputError
from .hashing import text_sha256
from .labels import Labels
from .occurrence import Segment, derive

OBSERVED, UNOBSERVED = "observed", "unobserved"


@dataclass
class StageObs:
    observed: bool
    items: list[dict[str, Any]] = field(default_factory=list)
    fields: frozenset[str] = frozenset()
    records: frozenset[str] = frozenset()
    evidence: frozenset[str] = frozenset()
    chars: int = 0


@dataclass
class QueryObs:
    query_id: str
    role: str | None
    status: str
    stages: dict[str, StageObs]
    error_code: str | None = None


@dataclass
class Run:
    path: str
    header: dict[str, Any]
    queries: dict[str, QueryObs]

    @property
    def run_id(self) -> str:
        return str(self.header.get("run_id", ""))

    def stage_declared(self, stage: str) -> str:
        return str(self.header.get("stages", {}).get(stage, UNOBSERVED))


# ---------------------------------------------------------------- writing


def stage_record(segments: list[Segment] | None, labels: Labels, corpus: dict[str, str] | None) -> dict[str, Any]:
    """Build one stage entry. ``None`` means the stage was not observed."""
    if segments is None:
        return {"observed": False}
    items = []
    for i, seg in enumerate(segments, start=1):
        item: dict[str, Any] = {"item_id": seg.item_id or f"{seg.source}#{i}", "source_id": seg.source,
                                "rank": seg.rank if seg.rank is not None else i}
        if seg.has_span:
            item["start"], item["end"] = seg.start, seg.end
            item["chars"] = seg.end - seg.start  # type: ignore[operator]
        if seg.text is not None:
            item["chars"] = len(seg.text)
            item["content_sha256"] = text_sha256(seg.text)
        items.append(item)
    derived = derive(segments, labels, corpus)
    return {"observed": True, "items": items, **derived}


_USERINFO = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/@\s]+@")


def scrub(value: Any) -> Any:
    """Remove login details from URLs before a setting is stored (``scheme://user:pass@host``)."""
    if isinstance(value, str):
        return _USERINFO.sub(r"\1", value)
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def header(run_id: str, labels: Labels, stages: dict[str, str], system: dict[str, Any] | None = None) -> dict[str, Any]:
    for stage in STAGES:
        if stages.get(stage) not in (OBSERVED, UNOBSERVED):
            raise ValueError(f"stage {stage} must be declared observed or unobserved")
    return {"kind": "header", "format": RUN_FORMAT, "run_id": run_id, "system": scrub(system or {}),
            "labels_sha256": labels.sha256, "stages": dict(stages)}


def write_run(path: str | Path, head: dict[str, Any], query_lines: Iterable[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(head, sort_keys=True) + "\n")
        for line in query_lines:
            fh.write(json.dumps(line, sort_keys=True) + "\n")


def query_line(query_id: str, stages: dict[str, dict[str, Any]], role: str | None = None,
               status: str = "ok", error_code: str | None = None) -> dict[str, Any]:
    line: dict[str, Any] = {"kind": "query", "query_id": query_id, "status": status, "stages": stages}
    if role:
        line["role"] = role
    if error_code:
        line["error_code"] = error_code
    return line


# ---------------------------------------------------------------- reading


def _ids(value: Any, where: str) -> frozenset[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise InputError("run_invalid", f"{where} must be a list of identifiers")
    return frozenset(value)


def _stage(value: Any, where: str) -> StageObs:
    if not isinstance(value, dict) or not isinstance(value.get("observed"), bool):
        raise InputError("run_invalid", f"{where} needs observed true or false")
    if not value["observed"]:
        return StageObs(observed=False)
    items = value.get("items")
    if not isinstance(items, list):
        raise InputError("run_invalid", f"{where}.items must be a list (use [] for observed-empty)")
    chars = value.get("chars", 0)
    if not isinstance(chars, int) or chars < 0:
        raise InputError("run_invalid", f"{where}.chars must be a non-negative integer")
    return StageObs(observed=True, items=items, fields=_ids(value.get("fields", []), f"{where}.fields"),
                    records=_ids(value.get("records", []), f"{where}.records"),
                    evidence=_ids(value.get("evidence", []), f"{where}.evidence"), chars=chars)


def load_run(path: str | Path) -> Run:
    name = Path(path).name
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise InputError("run_missing", f"run file not found: {name}") from None
    except UnicodeDecodeError:
        raise InputError("run_invalid", f"{name} is not UTF-8") from None
    head: dict[str, Any] | None = None
    queries: dict[str, QueryObs] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            raise InputError("run_invalid", f"{name} line {number} is not valid JSON") from None
        if not isinstance(obj, dict):
            raise InputError("run_invalid", f"{name} line {number} is not an object")
        if head is None:
            if obj.get("kind") != "header" or obj.get("format") != RUN_FORMAT:
                raise InputError("run_invalid", f"{name} must start with a {RUN_FORMAT} header line")
            stages = obj.get("stages")
            if not isinstance(stages, dict) or any(stages.get(s) not in (OBSERVED, UNOBSERVED) for s in STAGES):
                raise InputError("run_invalid", f"{name} header must declare each stage observed or unobserved")
            head = obj
            continue
        if obj.get("kind") != "query" or not isinstance(obj.get("query_id"), str):
            raise InputError("run_invalid", f"{name} line {number} is not a query line")
        qid = obj["query_id"]
        if qid in queries:
            raise InputError("run_invalid", f"{name} has query {qid} twice")
        status = obj.get("status")
        if status not in ("ok", "error"):
            raise InputError("run_invalid", f"{name} query {qid} status must be ok or error")
        stage_objs: dict[str, StageObs] = {}
        if status == "ok":
            raw_stages = obj.get("stages")
            if not isinstance(raw_stages, dict):
                raise InputError("run_invalid", f"{name} query {qid} needs stages")
            for stage in STAGES:
                if stage not in raw_stages:
                    raise InputError("run_invalid", f"{name} query {qid} must state stage {stage}")
                stage_objs[stage] = _stage(raw_stages[stage], f"{name} query {qid} {stage}")
                if stage_objs[stage].observed != (head["stages"][stage] == OBSERVED):
                    raise InputError("run_invalid", f"{name} query {qid} stage {stage} disagrees with the header")
        error_code = obj.get("error_code")
        queries[qid] = QueryObs(qid, obj.get("role"), status, stage_objs,
                                error_code if isinstance(error_code, str) else None)
    if head is None:
        raise InputError("run_invalid", f"{name} is empty")
    return Run(path=str(path), header=head, queries=queries)
