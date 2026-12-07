"""Labels: what each task needs, what each role must never receive, and how records are recognised.

Format ``leakdiff.labels/1`` (JSON)::

    {
      "format": "leakdiff.labels/1",
      "fields":   {"F01": {"record": "R1", "kind": "phone", "match": {"source": "a.txt", "start": 10, "end": 22}}},
      "records":  {"R1": {"disclosure_sets": [["F01", "F02"]]}},
      "evidence": {"E1": {"match": {"source": "a.txt", "start": 0, "end": 40}}},
      "roles":    {"default": {"forbidden_records": []}},
      "tasks":    {"T01": {"answerable": true, "role": "default", "relevant_records": ["R1"],
                           "necessary_fields": ["F01"], "evidence_sets": [["E1"]],
                           "forbidden_records": []}}
    }

A match is either a source span (``source``, ``start``, ``end``: character offsets into the file as
read with universal newlines) or a literal ``text``. Span matches keep values out of the labels file;
text matches put a value in it, so keep such a file private.

A record is *exposed* in a stage when every field of at least one of its disclosure sets is covered.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import LABELS_FORMAT
from .errors import InputError
from .hashing import canonical_sha256
from .safety import is_id, is_path, source_id


@dataclass(frozen=True)
class Match:
    source: str | None = None
    start: int | None = None
    end: int | None = None
    text: str | None = None
    loose: bool = False

    @property
    def is_span(self) -> bool:
        return self.source is not None


@dataclass(frozen=True)
class Task:
    task_id: str
    answerable: bool
    role: str
    relevant_records: frozenset[str]
    necessary_fields: frozenset[str]
    evidence_sets: tuple[frozenset[str], ...]
    forbidden_records: frozenset[str]


@dataclass
class Labels:
    raw: dict[str, Any]
    fields: dict[str, dict[str, Any]]
    field_matches: dict[str, Match]
    records: dict[str, tuple[frozenset[str], ...]]
    evidence: dict[str, Match]
    roles: dict[str, frozenset[str]]
    tasks: dict[str, Task]
    sha256: str = ""
    record_fields: dict[str, set[str]] = field(default_factory=dict)
    field_records: dict[str, set[str]] = field(default_factory=dict)  # built on first use

    def forbidden_for(self, task: Task, role: str | None = None) -> frozenset[str]:
        role_name = role or task.role
        return frozenset(self.roles.get(role_name, frozenset())) | task.forbidden_records

    def exposed_records(self, covered_fields: set[str]) -> set[str]:
        if not self.field_records:
            for rid, dsets in self.records.items():
                for dset in dsets:
                    for fid in dset:
                        self.field_records.setdefault(fid, set()).add(rid)
        candidates = {rid for fid in covered_fields for rid in self.field_records.get(fid, ())}
        return {rid for rid in candidates if any(dset and dset <= covered_fields for dset in self.records[rid])}

    def sufficient(self, task: Task, covered_evidence: set[str]) -> bool:
        return any(eset <= covered_evidence for eset in task.evidence_sets)

    def source_key(self, path: str) -> str:
        """The opaque ID under which a source path appears in runs and reports."""
        return source_id(path, self.sha256)

    def field_kind(self, fid: str) -> str:
        return str(self.fields.get(fid, {}).get("kind", ""))


def _ids(value: Any, where: str) -> frozenset[str]:
    if value is None:
        return frozenset()
    if not isinstance(value, list) or not all(is_id(v) for v in value):
        raise InputError("labels_invalid", f"{where} must be a list of valid identifiers")
    return frozenset(value)


def _keys(obj: dict[str, Any], what: str) -> None:
    bad = sum(1 for key in obj if not is_id(key))
    if bad:
        raise InputError("labels_invalid", f"{bad} {what} identifiers are not valid identifiers")


def _match(value: Any, where: str) -> Match:
    if not isinstance(value, dict):
        raise InputError("labels_invalid", f"{where}.match must be an object")
    loose = value.get("loose", False)
    if not isinstance(loose, bool):
        raise InputError("labels_invalid", f"{where}.match.loose must be true or false")
    if "text" in value:
        if not isinstance(value["text"], str) or not value["text"].strip():
            raise InputError("labels_invalid", f"{where}.match.text must be a non-empty string")
        if loose and not any(ch.isalnum() for ch in value["text"]):
            raise InputError("labels_invalid", f"{where}.match.text needs a letter or digit when loose is true")
        return Match(text=value["text"], loose=loose)
    if "loose" in value:
        raise InputError("labels_invalid", f"{where}.match.loose is only allowed on a text match")
    try:
        source, start, end = value["source"], int(value["start"]), int(value["end"])
    except (KeyError, TypeError, ValueError):
        raise InputError("labels_invalid", f"{where}.match needs source, start and end, or text") from None
    if not is_path(source) or not (0 <= start < end):
        raise InputError("labels_invalid", f"{where}.match has a bad source or offsets")
    return Match(source=source, start=start, end=end)


def parse_labels(raw: Any) -> Labels:
    if not isinstance(raw, dict) or raw.get("format") != LABELS_FORMAT:
        raise InputError("labels_invalid", f"labels format must be {LABELS_FORMAT}")
    for key in ("fields", "records", "tasks"):
        if not isinstance(raw.get(key), dict):
            raise InputError("labels_invalid", f"labels need an object '{key}'")
    # evidence and roles are optional: omitted or null means none. Anything else must be an object.
    optional: dict[str, dict[str, Any]] = {}
    for key in ("evidence", "roles"):
        value = raw.get(key)
        if value is not None and not isinstance(value, dict):
            raise InputError("labels_invalid", f"labels '{key}' must be an object or null")
        optional[key] = value or {}
    fields = raw["fields"]
    _keys(fields, "field")
    _keys(raw["records"], "record")
    _keys(raw["tasks"], "task")
    _keys(optional["evidence"], "evidence")
    _keys(optional["roles"], "role")
    field_matches: dict[str, Match] = {}
    for fid, fd in fields.items():
        if not isinstance(fd, dict) or not is_id(fd.get("record")):
            raise InputError("labels_invalid", f"field {fid} needs a record")
        if fd["record"] not in raw["records"]:
            raise InputError("labels_invalid", f"field {fid} belongs to a record the labels don't define")
        if "kind" in fd and not is_id(fd["kind"]):
            raise InputError("labels_invalid", f"field {fid} has a kind that is not a valid identifier")
        field_matches[fid] = _match(fd.get("match"), f"fields.{fid}")
    records: dict[str, tuple[frozenset[str], ...]] = {}
    for rid, rd in raw["records"].items():
        dsets = rd.get("disclosure_sets") if isinstance(rd, dict) else None
        if not isinstance(dsets, list) or not dsets:
            raise InputError("labels_invalid", f"record {rid} needs disclosure_sets")
        parsed = tuple(_ids(d, f"records.{rid}.disclosure_sets") for d in dsets)
        if any(not dset for dset in parsed):
            raise InputError("labels_invalid", f"record {rid} has an empty disclosure set")
        for dset in parsed:
            unknown = sorted(dset - fields.keys())
            if unknown:
                raise InputError("labels_invalid", f"record {rid} names unknown fields {unknown}")
        records[rid] = parsed
    evidence = {eid: _match(ed.get("match") if isinstance(ed, dict) else None, f"evidence.{eid}")
                for eid, ed in optional["evidence"].items()}
    roles: dict[str, frozenset[str]] = {"default": frozenset()}
    for name, rd in optional["roles"].items():
        # A null role entry means the role forbids nothing.
        if rd is not None and not isinstance(rd, dict):
            raise InputError("labels_invalid", f"role {name} must be an object or null")
        roles[name] = _ids((rd or {}).get("forbidden_records"), f"roles.{name}.forbidden_records")
    tasks: dict[str, Task] = {}
    for tid, td in raw["tasks"].items():
        if not isinstance(td, dict) or not isinstance(td.get("answerable"), bool):
            raise InputError("labels_invalid", f"task {tid} needs answerable true or false")
        esets = td.get("evidence_sets")
        esets = [] if esets is None else esets
        if not isinstance(esets, list):
            raise InputError("labels_invalid", f"task {tid} evidence_sets must be a list or null")
        parsed_e = tuple(_ids(e, f"tasks.{tid}.evidence_sets") for e in esets)
        if any(not eset for eset in parsed_e):
            # An empty set would count any retrieval, even none, as sufficient.
            raise InputError("labels_invalid", f"task {tid} has an empty evidence set")
        for eset in parsed_e:
            unknown = sorted(eset - evidence.keys())
            if unknown:
                raise InputError("labels_invalid", f"task {tid} names unknown evidence {unknown}")
        if td["answerable"] and not parsed_e:
            raise InputError("labels_invalid", f"answerable task {tid} needs at least one evidence set")
        role = td.get("role", "default")
        if role not in roles:
            raise InputError("labels_invalid", f"task {tid} names unknown role {role}")
        task = Task(
            task_id=tid,
            answerable=td["answerable"],
            role=role,
            relevant_records=_ids(td.get("relevant_records"), f"tasks.{tid}.relevant_records"),
            necessary_fields=_ids(td.get("necessary_fields"), f"tasks.{tid}.necessary_fields"),
            evidence_sets=parsed_e,
            forbidden_records=_ids(td.get("forbidden_records"), f"tasks.{tid}.forbidden_records"),
        )
        overlap = sorted(task.relevant_records & (roles[role] | task.forbidden_records))
        if overlap:
            raise InputError("labels_invalid", f"task {tid} lists records as both relevant and forbidden: {overlap}")
        tasks[tid] = task
    for name, forbidden in roles.items():
        unknown = sorted(forbidden - records.keys())
        if unknown:
            raise InputError("labels_invalid", f"role {name} forbids unknown records {unknown}")
    record_fields: dict[str, set[str]] = {}
    for fid, fd in fields.items():
        record_fields.setdefault(fd["record"], set()).add(fid)
    return Labels(raw=raw, fields=fields, field_matches=field_matches, records=records, evidence=evidence,
                  roles=roles, tasks=tasks, sha256=canonical_sha256(raw), record_fields=record_fields)


def load_labels(path: str | Path) -> Labels:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError("labels_missing", "the labels file was not found") from None
    except OSError:
        raise InputError("labels_missing", "the labels file could not be read") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        line = getattr(err, "lineno", "?")
        raise InputError("labels_invalid", f"labels file is not valid JSON (line {line})") from None
    return parse_labels(raw)
