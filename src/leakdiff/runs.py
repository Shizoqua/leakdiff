"""Run files (``leakdiff.run/1``, JSON Lines): one header line, then one line per query.

Header::

    {"kind": "header", "format": "leakdiff.run/1", "run_id": "main-abc123",
     "system": {"retriever": "hermes-scout", "chunk_chars": 1200, "k": 5},
     "labels_sha256": "...", "stages": {"retrieved": "observed", "model_input": "unobserved"}}

Query::

    {"kind": "query", "query_id": "T01", "role": "default", "status": "ok",
     "stages": {"retrieved": {"observed": true,
                              "items": [{"item_id": "a.txt#1-5", "source_id": "a.txt", "rank": 1,
                                         "chars": 812, "content_sha256": "..."}],
                              "fields": ["F01"], "records": ["R1"], "evidence": ["E1"], "chars": 812},
                "model_input": {"observed": false}}}

A text-only item, such as the request an agent sent to its model, has no source::

    {"item_id": "t#r1", "text_only": true, "rank": 1, "chars": 2310, "content_sha256": "..."}

It may also carry ``"truncated": true`` (the host cut the text short) or ``"unchecked": true`` (span
labels could not be looked for, because their sources were not in the corpus). Either makes a
comparison of that query incomplete.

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
from .safety import (check_settings, export_settings, is_id, is_item_id, is_source_id, is_text_item_id, item_id,
                     require_id)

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
    """Build one stage entry. ``None`` means the stage was not observed; ``[]`` means observed-empty.

    An item without a verified source span is marked ``"unverified": true``: what it held could not be
    tied to the corpus, so no span-based exposure or evidence is credited from it, and a comparison
    involving it is reported as incomplete.

    A text-only item (no source) is marked ``"text_only": true``. If any span label's source is missing
    from the corpus, its passage can't be looked for in the text, so the item is also marked
    ``"unchecked": true``. Text the host cut short is marked ``"truncated": true``.
    """
    if segments is None:
        return {"observed": False}
    span_sources = {m.source for m in (*labels.field_matches.values(), *labels.evidence.values()) if m.is_span}
    unchecked = any(src not in (corpus or {}) for src in span_sources)
    items = []
    for i, seg in enumerate(segments, start=1):
        rank = seg.rank if seg.rank is not None else i
        suffix = seg.item_id.split("#", 1)[1] if "#" in (seg.item_id or "") else None
        if seg.text_only:
            # Always t#r<rank>: a caller's own item name could carry words from the text.
            text_item: dict[str, Any] = {"item_id": item_id(None, None, rank), "text_only": True, "rank": rank,
                    "chars": len(seg.text or ""), "content_sha256": text_sha256(seg.text or "")}
            if unchecked:
                text_item["unchecked"] = True
            if seg.truncated:
                text_item["truncated"] = True
            items.append(text_item)
            continue
        # Sources and items are stored under opaque IDs: a file name never reaches a run or report.
        src = labels.source_key(seg.source)  # type: ignore[arg-type]
        item: dict[str, Any] = {"item_id": item_id(src, suffix, rank), "source_id": src, "rank": rank}
        if seg.truncated:
            item["truncated"] = True
        if seg.has_span:
            item["start"], item["end"] = seg.start, seg.end
            item["chars"] = seg.end - seg.start  # type: ignore[operator]
        if seg.text is not None:
            item["chars"] = len(seg.text)
            item["content_sha256"] = text_sha256(seg.text)
        if not seg.has_span:
            item["unverified"] = True
        items.append(item)
    derived = derive(segments, labels, corpus)
    return {"observed": True, "items": items, **derived}


def header(run_id: str, labels: Labels, stages: dict[str, str], system: dict[str, Any] | None = None) -> dict[str, Any]:
    for stage in STAGES:
        if stages.get(stage) not in (OBSERVED, UNOBSERVED):
            raise ValueError(f"stage {stage} must be declared observed or unobserved")
    require_id(run_id, "argument_invalid", "the run ID")
    settings = export_settings(system or {}, "setting_invalid", "the run settings")
    return {"kind": "header", "format": RUN_FORMAT, "run_id": run_id, "system": settings,
            "labels_sha256": labels.sha256, "stages": dict(stages)}


def write_run(path: str | Path, head: dict[str, Any], query_lines: Iterable[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(head, sort_keys=True) + "\n")
        for line in query_lines:
            fh.write(json.dumps(line, sort_keys=True) + "\n")


def query_line(query_id: str, stages: dict[str, dict[str, Any]], role: str | None = None,
               status: str = "ok", error_code: str | None = None) -> dict[str, Any]:
    require_id(query_id, "identifier_invalid", "a query ID")
    line: dict[str, Any] = {"kind": "query", "query_id": query_id, "status": status, "stages": stages}
    if role:
        line["role"] = require_id(role, "identifier_invalid", f"the role of query {query_id}")
    if error_code:
        line["error_code"] = require_id(error_code, "identifier_invalid", f"the error code of query {query_id}")
    return line


# ---------------------------------------------------------------- reading

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ANNOTATIONS = ("fields", "records", "evidence")


def _ids(value: Any, where: str) -> frozenset[str]:
    if not isinstance(value, list) or not all(is_id(v) for v in value):
        raise InputError("run_invalid", f"{where} must be a list of valid identifiers")
    if len(set(value)) != len(value):
        raise InputError("run_invalid", f"{where} lists an identifier twice")
    return frozenset(value)


_ITEM_KEYS = {"item_id", "source_id", "rank", "start", "end", "chars", "content_sha256", "unverified", "truncated"}
_TEXT_ITEM_KEYS = {"item_id", "text_only", "rank", "chars", "content_sha256", "unchecked", "truncated"}


def _item(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InputError("run_invalid", f"{where} must be an object")
    if "text_only" in value:
        for key in ("text_only", "truncated", "unchecked"):
            if key in value and not isinstance(value[key], bool):
                raise InputError("run_invalid", f"{where}.{key} must be true or false")
        if value["text_only"] is not True or not is_text_item_id(value.get("item_id")):
            raise InputError("run_invalid", f"{where} is a text-only item but its item_id is not t#<suffix>")
        if set(value) - _TEXT_ITEM_KEYS:
            raise InputError("run_invalid", f"{where} has keys that are not part of the format")
        for key in ("rank", "chars"):
            if key in value and (not isinstance(value[key], int) or isinstance(value[key], bool) or value[key] < 0):
                raise InputError("run_invalid", f"{where}.{key} must be a non-negative integer")
        if "content_sha256" in value and not (isinstance(value["content_sha256"], str)
                                              and _SHA256.match(value["content_sha256"])):
            raise InputError("run_invalid", f"{where}.content_sha256 must be a sha256 hex digest")
        return value
    if "unchecked" in value:
        raise InputError("run_invalid", f"{where}.unchecked is only allowed on a text-only item")
    if not is_item_id(value.get("item_id")) or not is_source_id(value.get("source_id")):
        raise InputError("run_invalid", f"{where} needs an opaque item_id and source_id")
    if not value["item_id"].startswith(value["source_id"] + "#"):
        raise InputError("run_invalid", f"{where} item_id doesn't belong to its source_id")
    for key in ("rank", "start", "end", "chars"):
        if key in value and (not isinstance(value[key], int) or isinstance(value[key], bool) or value[key] < 0):
            raise InputError("run_invalid", f"{where}.{key} must be a non-negative integer")
    if "content_sha256" in value and not (isinstance(value["content_sha256"], str)
                                          and _SHA256.match(value["content_sha256"])):
        raise InputError("run_invalid", f"{where}.content_sha256 must be a sha256 hex digest")
    for key in ("unverified", "truncated"):
        if key in value and not isinstance(value[key], bool):
            raise InputError("run_invalid", f"{where}.{key} must be true or false")
    unknown = set(value) - _ITEM_KEYS
    if unknown:
        raise InputError("run_invalid", f"{where} has keys that are not part of the format")
    return value


def _stage(value: Any, where: str) -> StageObs:
    if not isinstance(value, dict) or not isinstance(value.get("observed"), bool):
        raise InputError("run_invalid", f"{where} needs observed true or false")
    if not value["observed"]:
        if set(value) != {"observed"}:
            raise InputError("run_invalid", f"{where} is unobserved but carries observations")
        return StageObs(observed=False)
    # An observed stage states every annotation explicitly; [] is an observation, absence is not.
    for key in ("items", *_ANNOTATIONS, "chars"):
        if key not in value:
            raise InputError("run_invalid", f"{where} is observed but has no '{key}' (use [] or 0 for empty)")
    items = value["items"]
    if not isinstance(items, list):
        raise InputError("run_invalid", f"{where}.items must be a list (use [] for observed-empty)")
    chars = value["chars"]
    if not isinstance(chars, int) or isinstance(chars, bool) or chars < 0:
        raise InputError("run_invalid", f"{where}.chars must be a non-negative integer")
    obs = StageObs(observed=True, items=[_item(it, f"{where} item {i}") for i, it in enumerate(items, start=1)],
                   fields=_ids(value["fields"], f"{where}.fields"),
                   records=_ids(value["records"], f"{where}.records"),
                   evidence=_ids(value["evidence"], f"{where}.evidence"), chars=chars)
    if not obs.items and (obs.fields or obs.records or obs.evidence or obs.chars):
        # An observed-empty stage held nothing, so it can't hold fields, records, evidence or text.
        raise InputError("run_invalid", f"{where} is observed-empty but claims fields, records, evidence or characters")
    return obs


def _header(obj: dict[str, Any], name: str) -> dict[str, Any]:
    if obj.get("kind") != "header" or obj.get("format") != RUN_FORMAT:
        raise InputError("run_invalid", f"{name} must start with a {RUN_FORMAT} header line")
    stages = obj.get("stages")
    if not isinstance(stages, dict) or set(stages) != set(STAGES) or \
            any(stages[s] not in (OBSERVED, UNOBSERVED) for s in STAGES):
        raise InputError("run_invalid", f"{name} header must declare each stage observed or unobserved")
    sha = obj.get("labels_sha256")
    if not isinstance(sha, str) or not _SHA256.match(sha):
        raise InputError("run_invalid", f"{name} header needs labels_sha256, the digest of the labels it was derived with")
    require_id(obj.get("run_id"), "run_invalid", f"{name} header run_id")
    check_settings(obj.get("system", {}), "run_invalid", f"{name} header system")
    unknown = set(obj) - {"kind", "format", "run_id", "system", "labels_sha256", "stages"}
    if unknown:
        raise InputError("run_invalid", f"{name} header has keys that are not part of the format")
    return obj


def load_run(path: str | Path, label: str = "run") -> Run:
    """Read a run file. Diagnostics name it by ``label`` ("baseline", "candidate"), never by its
    file name, which could itself carry private information."""
    name = require_id(label, "argument_invalid", "the run label")
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise InputError("run_missing", f"the {name} run file was not found") from None
    except UnicodeDecodeError:
        raise InputError("run_invalid", f"{name} is not UTF-8") from None
    except OSError:
        raise InputError("run_missing", f"the {name} run file could not be read") from None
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
            head = _header(obj, name)
            continue
        where = f"{name} line {number}"
        if obj.get("kind") != "query":
            raise InputError("run_invalid", f"{where} is not a query line")
        qid = require_id(obj.get("query_id"), "run_invalid", f"{where} query_id")
        if qid in queries:
            raise InputError("run_invalid", f"{name} has query {qid} twice")
        status = obj.get("status")
        if status not in ("ok", "error"):
            raise InputError("run_invalid", f"{where} status must be ok or error")
        role = obj.get("role")
        if role is not None:
            require_id(role, "run_invalid", f"{where} role")
        error_code = obj.get("error_code")
        if error_code is not None:
            require_id(error_code, "run_invalid", f"{where} error_code")
        stage_objs: dict[str, StageObs] = {}
        if status == "ok":
            raw_stages = obj.get("stages")
            if not isinstance(raw_stages, dict) or set(raw_stages) != set(STAGES):
                raise InputError("run_invalid", f"{where} must state each stage exactly once")
            for stage in STAGES:
                stage_objs[stage] = _stage(raw_stages[stage], f"{where} {stage}")
                if stage_objs[stage].observed != (head["stages"][stage] == OBSERVED):
                    raise InputError("run_invalid", f"{where} stage {stage} disagrees with the header")
        elif obj.get("stages"):
            raise InputError("run_invalid", f"{where} is an error but carries observations")
        unknown = set(obj) - {"kind", "query_id", "status", "role", "error_code", "stages"}
        if unknown:
            raise InputError("run_invalid", f"{where} has keys that are not part of the format")
        queries[qid] = QueryObs(qid, role, status, stage_objs, error_code)
    if head is None:
        raise InputError("run_invalid", f"{name} is empty")
    return Run(path=str(path), header=head, queries=queries)


def check_against_labels(run: Run, labels: Labels, side: str) -> None:
    """The run must be derived with these labels and use only identifiers they define."""
    if run.header["labels_sha256"] != labels.sha256:
        raise InputError("labels_mismatch", f"the {side} run was derived with different labels")
    unknown = set(run.queries) - set(labels.tasks)
    if unknown:
        raise InputError("run_invalid", f"the {side} run has {len(unknown)} queries that are not in the labels")
    known = {"fields": set(labels.fields), "records": set(labels.records), "evidence": set(labels.evidence)}
    for qid, q in run.queries.items():
        if q.role is not None and q.role not in labels.roles:
            raise InputError("role_unknown", f"the {side} run gives query {qid} a role the labels don't register")
        for stage, obs in q.stages.items():
            if not obs.observed:
                continue
            for key in _ANNOTATIONS:
                if not getattr(obs, key) <= known[key]:
                    raise InputError("run_invalid", f"the {side} run, query {qid} {stage}, names {key} the labels don't define")
            if set(obs.records) != labels.exposed_records(set(obs.fields)):
                raise InputError("run_invalid", f"the {side} run, query {qid} {stage}: records don't follow from its fields")
