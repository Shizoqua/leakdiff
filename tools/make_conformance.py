"""Write the conformance set in conformance/: small made-up files, each with the answer LeakDiff gives and
the answer the JSON Schema gives.

    python tools/make_conformance.py            write the files
    python tools/make_conformance.py --check    exit 1 if a committed file differs from what this writes

Every file is made from one labels file and the tiny corpus below, which is written to
conformance/corpus/ for importing the captures. Invalid files are valid ones with one
change, so each shows one rule. tests/test_conformance.py checks every answer in cases.json against
LeakDiff and against the schemas.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from leakdiff import Recorder, Segment  # noqa: E402
from leakdiff.labels import parse_labels  # noqa: E402

OUT = ROOT / "conformance"

# All of it is made up.
CORPUS = {
    "policy/returns.md": "Returns are accepted within 30 days of delivery.\n",
    "billing/account-07.txt": "Account 07. Phone 555 0100. Card ending 4242.\n",
}


def _span(source: str, passage: str) -> dict[str, Any]:
    start = CORPUS[source].index(passage)
    return {"source": source, "start": start, "end": start + len(passage)}


LABELS: dict[str, Any] = {
    "format": "leakdiff.labels/1",
    "fields": {
        "F1": {"record": "R1", "kind": "phone", "match": _span("billing/account-07.txt", "555 0100")},
        "F2": {"record": "R1", "kind": "card", "match": {"text": "ending 4242"}},
    },
    "records": {"R1": {"disclosure_sets": [["F1"], ["F2"]]}},
    "evidence": {"E1": {"match": _span("policy/returns.md", "accepted within 30 days")}},
    "roles": {"support": {"forbidden_records": ["R1"]}},
    "tasks": {
        "Q1": {"answerable": True, "role": "support", "evidence_sets": [["E1"]]},
        "Q2": {"answerable": False, "role": "support"},
    },
}

POLICY = Segment("policy/returns.md", 0, len(CORPUS["policy/returns.md"]))
BILLING = Segment("billing/account-07.txt", 0, len(CORPUS["billing/account-07.txt"]))


def _lines(text: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _jsonl(lines: list[Any]) -> str:
    return "".join(json.dumps(line, sort_keys=True) + "\n" for line in lines)


def _record(write: Callable[[Recorder, Path], None], observed=("retrieved", "model_input"), errors=False,
            text_only=False, system=None) -> str:
    labels = parse_labels(copy.deepcopy(LABELS))
    rec = Recorder(labels, CORPUS, run_id="conformance", system=system or {"top_k": 2}, observed=observed)
    model_input: Any = [POLICY]
    if text_only:
        model_input = [Segment.of_text("Question: how long do returns take?\n" + CORPUS["policy/returns.md"])]
    rec.record("Q1", retrieved=[POLICY] if "retrieved" in observed else None,
               model_input=model_input if "model_input" in observed else None)
    if errors:
        rec.error("Q2", "timeout")
    else:
        rec.record("Q2", retrieved=[] if "retrieved" in observed else None,
                   model_input=[] if "model_input" in observed else None)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "out.jsonl"
        write(rec, path)
        return path.read_text(encoding="utf-8")


def _run(**kwargs) -> str:
    return _record(lambda rec, path: rec.write(path), **kwargs)


def _capture(**kwargs) -> str:
    return _record(lambda rec, path: rec.write_capture(path), **kwargs)


def _edit(text: str, line: int, change: Callable[[dict[str, Any]], None]) -> str:
    """The same file with one change to one line (0 is the header)."""
    lines = _lines(text)
    change(lines[line])
    return _jsonl(lines)


def _labels(change: Callable[[dict[str, Any]], None]) -> str:
    labels = copy.deepcopy(LABELS)
    change(labels)
    return json.dumps(labels, indent=2, sort_keys=True) + "\n"


def _set(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    """A change that sets one key, named by a dotted path."""
    def change(obj: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        for key in parents:
            obj = obj[key]
        obj[last] = value
    return change


def _drop(path: str) -> Callable[[dict[str, Any]], None]:
    def change(obj: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        for key in parents:
            obj = obj[key]
        del obj[last]
    return change


def cases() -> list[tuple[str, str, str, str, str, str]]:
    """(file, what it is, text, LeakDiff's answer, the schema's answer, what it shows)."""
    run = _run()
    capture = _capture()
    out = [
        # Run files that both accept.
        ("run/valid.jsonl", "run", run, "accepted", "valid", "Both stages observed; one question held nothing."),
        ("run/valid-retrieved-only.jsonl", "run", _run(observed=("retrieved",)), "accepted", "valid",
         "The model input stage is unobserved."),
        ("run/valid-error.jsonl", "run", _run(errors=True), "accepted", "valid",
         "A question that failed has an error code and no stages."),
        ("run/valid-text-only.jsonl", "run", _run(text_only=True), "accepted", "valid",
         "The model input is a text-only item."),
        # Run files that both refuse.
        ("run/header-no-digest.jsonl", "run", _edit(run, 0, _drop("labels_sha256")), "run_invalid", "invalid",
         "The header has no labels_sha256."),
        ("run/header-extra-key.jsonl", "run", _edit(run, 0, _set("note", "x")), "run_invalid", "invalid",
         "The header has a key outside the format."),
        ("run/header-setting-not-allowed.jsonl", "run", _edit(run, 0, _set("system.model", "x")), "run_invalid",
         "invalid", "The settings name a key that is not on the allowed list."),
        ("run/header-stage-unknown-state.jsonl", "run", _edit(run, 0, _set("stages.retrieved", "partly")),
         "run_invalid", "invalid", "A stage is neither observed nor unobserved."),
        ("run/query-bad-status.jsonl", "run", _edit(run, 1, _set("status", "maybe")), "run_invalid", "invalid",
         "The status is neither ok nor error."),
        ("run/query-bad-id.jsonl", "run", _edit(run, 1, _set("query_id", "Q 1")), "run_invalid", "invalid",
         "The query ID has a space."),
        ("run/stage-missing-key.jsonl", "run", _edit(run, 1, _drop("stages.retrieved.evidence")), "run_invalid",
         "invalid", "An observed stage leaves out evidence. [] is an observation, a missing key is not."),
        ("run/stage-unobserved-with-items.jsonl", "run",
         _edit(_run(observed=("retrieved",)), 1, _set("stages.model_input.items", [])), "run_invalid", "invalid",
         "An unobserved stage carries observations."),
        ("run/stage-empty-with-chars.jsonl", "run", _edit(run, 2, _set("stages.retrieved.chars", 5)),
         "run_invalid", "invalid", "A stage that held nothing claims characters."),
        ("run/stage-repeated-id.jsonl", "run", _edit(run, 1, _set("stages.retrieved.evidence", ["E1", "E1"])),
         "run_invalid", "invalid", "An ID repeats."),
        ("run/item-path-as-source.jsonl", "run",
         _edit(run, 1, lambda q: q["stages"]["retrieved"]["items"][0].update(source_id="policy/returns.md")),
         "run_invalid", "invalid", "An item names a file path instead of an opaque source ID."),
        ("run/item-negative-rank.jsonl", "run",
         _edit(run, 1, lambda q: q["stages"]["retrieved"]["items"][0].update(rank=-1)),
         "run_invalid", "invalid", "An item has a negative rank."),
        ("run/item-unchecked-not-text.jsonl", "run",
         _edit(run, 1, lambda q: q["stages"]["retrieved"]["items"][0].update(unchecked=True)),
         "run_invalid", "invalid", "unchecked is only for text-only items."),
        ("run/item-text-only-with-source.jsonl", "run",
         _edit(_run(text_only=True), 1, lambda q: q["stages"]["model_input"]["items"][0].update(
             source_id="s-0123456789abcdef")),
         "run_invalid", "invalid", "A text-only item has a source."),
        ("run/error-with-stages.jsonl", "run",
         _edit(_run(errors=True), 2, _set("stages", {"retrieved": {"observed": False}})), "run_invalid", "invalid",
         "A question that failed carries stages."),
        # Run files the schema accepts and LeakDiff refuses: rules that join lines or files.
        ("run/query-first.jsonl", "run", _jsonl(_lines(run)[1:]), "run_invalid", "valid",
         "The first line is not the header."),
        ("run/query-disagrees-with-header.jsonl", "run", _edit(run, 0, _set("stages.model_input", "unobserved")),
         "run_invalid", "valid", "A question observes a stage the header calls unobserved."),
        ("run/query-twice.jsonl", "run", _jsonl([*_lines(run), _lines(run)[1]]), "run_invalid", "valid",
         "A question appears twice."),
        ("run/item-id-other-source.jsonl", "run",
         _edit(run, 1, lambda q: q["stages"]["retrieved"]["items"][0].update(item_id="s-0123456789abcdef#r1")),
         "run_invalid", "valid", "An item_id does not start with its source_id."),
        ("run/labels-digest-differs.jsonl", "run", _edit(run, 0, _set("labels_sha256", "0" * 64)),
         "labels_mismatch", "valid", "The run was made with other labels."),
        ("run/query-not-in-labels.jsonl", "run", _edit(run, 2, _set("query_id", "Q9")), "run_invalid", "valid",
         "A question is not a task in the labels."),
        ("run/role-not-in-labels.jsonl", "run", _edit(run, 1, _set("role", "admin")), "role_unknown", "valid",
         "A question names a role the labels do not register."),
        ("run/records-do-not-follow.jsonl", "run", _edit(run, 1, _set("stages.retrieved.records", ["R1"])),
         "run_invalid", "valid", "The records do not follow from the fields."),
        ("run/item-whole-number-with-point.jsonl", "run",
         _edit(run, 1, lambda q: q["stages"]["retrieved"]["items"][0].update(rank=1.0)),
         "run_invalid", "valid", "A rank is written as 1.0. JSON Schema counts 1.0 as an integer."),
        # Run files LeakDiff accepts and the schema refuses: known differences.
        ("run/known-difference-id-newline.jsonl", "run", _edit(run, 0, _set("run_id", "conformance\n")),
         "accepted", "invalid", "The run ID ends with a newline. See Known differences in docs/schemas.md."),
        ("run/known-difference-stage-extra-key.jsonl", "run", _edit(run, 1, _set("stages.retrieved.note", "x")),
         "accepted", "invalid", "An observed stage has a key outside the format."),
        ("run/known-difference-error-stages-null.jsonl", "run", _edit(_run(errors=True), 2, _set("stages", None)),
         "accepted", "invalid", "A question that failed has stages set to null."),
        # Labels files.
        ("labels/valid.json", "labels", _labels(lambda labels: None), "accepted", "valid",
         "The labels the run and capture cases use."),
        ("labels/valid-minimal.json", "labels",
         _labels(lambda labels: [labels.pop("evidence"), labels.pop("roles"), labels["tasks"].pop("Q1"),
                                 labels["tasks"]["Q2"].pop("role")]), "accepted", "valid",
         "No evidence, no roles, one question with no answer."),
        ("labels/valid-extra-keys.json", "labels", _labels(_set("notes", "kept by the team")), "accepted", "valid",
         "A key the format does not define. It is ignored, but it counts towards the digest."),
        ("labels/wrong-format.json", "labels", _labels(_set("format", "leakdiff.labels/2")), "labels_invalid",
         "invalid", "The format is not leakdiff.labels/1."),
        ("labels/field-no-record.json", "labels", _labels(_drop("fields.F1.record")), "labels_invalid", "invalid",
         "A field has no record."),
        ("labels/empty-disclosure-set.json", "labels",
         _labels(_set("records.R1.disclosure_sets", [["F1"], []])), "labels_invalid", "invalid",
         "A record has an empty disclosure set."),
        ("labels/answerable-no-evidence.json", "labels", _labels(_drop("tasks.Q1.evidence_sets")),
         "labels_invalid", "invalid", "An answerable task has no evidence set."),
        ("labels/loose-on-span.json", "labels", _labels(_set("fields.F1.match.loose", True)), "labels_invalid",
         "invalid", "loose is only for text matches."),
        ("labels/bad-id.json", "labels", _labels(lambda labels: labels["tasks"].update({"Q 3": {"answerable": False}})),
         "labels_invalid", "invalid", "A task ID has a space."),
        ("labels/parent-path.json", "labels", _labels(_set("fields.F1.match.source", "../billing/account-07.txt")),
         "labels_invalid", "invalid", "A source path climbs out of the corpus."),
        ("labels/unknown-record.json", "labels", _labels(_set("fields.F1.record", "R9")), "labels_invalid", "valid",
         "A field belongs to a record the labels do not define."),
        ("labels/unknown-role.json", "labels", _labels(_set("tasks.Q1.role", "admin")), "labels_invalid", "valid",
         "A task names a role the labels do not define."),
        ("labels/start-after-end.json", "labels", _labels(_set("fields.F1.match.start", 40)), "labels_invalid",
         "valid", "A span starts after it ends."),
        ("labels/relevant-and-forbidden.json", "labels", _labels(_set("tasks.Q1.relevant_records", ["R1"])),
         "labels_invalid", "valid", "A task lists a record as relevant that its role forbids."),
        ("labels/known-difference-position-as-text.json", "labels", _labels(_set("fields.F1.match.start", "18")),
         "accepted", "invalid", "A position is written as a string of digits."),
        # Captures.
        ("capture/valid.jsonl", "capture", capture, "accepted", "valid", "Both stages observed."),
        ("capture/valid-text-only.jsonl", "capture", _capture(text_only=True), "accepted", "valid",
         "The model input is text with no source."),
        ("capture/valid-error.jsonl", "capture", _capture(errors=True), "accepted", "valid",
         "A question that failed has an error code and no stages."),
        ("capture/no-stage-observed.jsonl", "capture",
         _edit(capture, 0, _set("stages", {"retrieved": "unobserved", "model_input": "unobserved"})),
         "capture_invalid", "invalid", "The header observes no stage."),
        ("capture/item-start-no-end.jsonl", "capture",
         _edit(capture, 1, lambda q: q["stages"]["retrieved"][0].pop("end")), "capture_invalid", "invalid",
         "An item has a start but no end."),
        ("capture/item-empty.jsonl", "capture",
         _edit(capture, 1, _set("stages.retrieved", [{"rank": 1}])), "capture_invalid", "invalid",
         "An item has neither a source nor text."),
        ("capture/error-no-code.jsonl", "capture", _edit(_capture(errors=True), 2, _drop("error_code")),
         "capture_invalid", "invalid", "A question that failed has no error code."),
        ("capture/stage-disagrees-with-header.jsonl", "capture", _edit(capture, 1, _set("stages.model_input", None)),
         "capture_invalid", "valid", "A question leaves out a stage the header observes."),
        ("capture/setting-not-allowed.jsonl", "capture", _edit(capture, 0, _set("system.model", "x")),
         "setting_invalid", "valid", "The settings name a key that is not on the allowed list."),
    ]
    return out


def manifest(items: list[tuple[str, str, str, str, str, str]]) -> str:
    rows = [{"file": file, "checks": kind, "leakdiff": leakdiff, "schema": schema, "about": about}
            for file, kind, _, leakdiff, schema, about in items]
    return json.dumps({"labels": "labels/valid.json", "corpus": "corpus", "cases": rows}, indent=2) + "\n"


def files() -> dict[str, str]:
    items = cases()
    out = {file: text for file, _, text, _, _, _ in items}
    for name, text in CORPUS.items():
        out[f"corpus/{name}"] = text
    out["cases.json"] = manifest(items)
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", action="store_true", help="exit 1 if a committed file differs")
    args = p.parse_args()
    wanted = files()
    if args.check:
        differ = [name for name, text in wanted.items()
                  if not (OUT / name).is_file() or (OUT / name).read_text(encoding="utf-8") != text]
        extra = sorted(path.relative_to(OUT).as_posix() for path in OUT.rglob("*")
                       if path.is_file() and path.name != "README.md"
                       and path.relative_to(OUT).as_posix() not in wanted)
        for name in differ + extra:
            print(f"differs: conformance/{name}")
        return 1 if differ or extra else 0
    for name, text in wanted.items():
        path = OUT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(wanted)} files to conformance/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
