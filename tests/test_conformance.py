"""The schemas in schemas/ and the conformance set in conformance/.

Each case in conformance/cases.json gives two answers: what LeakDiff does with the file, and whether
the schema accepts it. Both are checked here. The schema checks need jsonschema, a test-only
dependency. They are skipped without it, except in CI, where a skip would hide a failure.
"""
from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from leakdiff import read_corpus
from leakdiff.compare import compare
from leakdiff.errors import InputError
from leakdiff.labels import load_labels
from leakdiff.recorder import read_capture
from leakdiff.report import build
from leakdiff.runs import check_against_labels, load_run

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
SET = ROOT / "conformance"

pytestmark = pytest.mark.skipif(not SET.is_dir(), reason="the conformance set is only in a repository checkout")

try:
    import jsonschema
except ImportError:
    if os.environ.get("CI"):
        raise  # in CI a missing jsonschema is a failure, not a skip
    jsonschema = None

needs_jsonschema = pytest.mark.skipif(jsonschema is None, reason="jsonschema is a test-only dependency")


def _cases() -> list[dict[str, str]]:
    if not SET.is_dir():
        return []
    return json.loads((SET / "cases.json").read_text(encoding="utf-8"))["cases"]


def _validator(name: str):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def _schema_answer(kind: str, path: Path) -> str:
    validator = _validator(kind)
    text = path.read_text(encoding="utf-8")
    if kind == "labels":
        docs = [json.loads(text)]
    else:
        docs = [json.loads(line) for line in text.splitlines() if line.strip()]
    return "valid" if all(validator.is_valid(doc) for doc in docs) else "invalid"


def _leakdiff_answer(kind: str, path: Path) -> str:
    """What LeakDiff does with the file, as `leakdiff validate` and `leakdiff import-capture` would."""
    try:
        if kind == "labels":
            load_labels(path)
        elif kind == "run":
            labels = load_labels(SET / "labels" / "valid.json")
            check_against_labels(load_run(path, "run"), labels, "run")
        else:
            labels = load_labels(SET / "labels" / "valid.json")
            with tempfile.TemporaryDirectory() as folder:
                read_capture(path, labels, read_corpus(SET / "corpus")).write(Path(folder) / "run.jsonl")
    except InputError as err:
        return err.code
    return "accepted"


@needs_jsonschema
def test_the_schemas_are_valid_json_schema():
    for path in sorted(SCHEMAS.glob("*.schema.json")):
        jsonschema.Draft202012Validator.check_schema(json.loads(path.read_text(encoding="utf-8")))
    assert sorted(p.name for p in SCHEMAS.glob("*.schema.json")) == [
        "capture.schema.json", "labels.schema.json", "report.schema.json", "run.schema.json"]


def test_the_committed_set_is_what_the_script_writes():
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "make_conformance.py"), "--check"],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout


def test_every_case_file_is_listed_once():
    listed = [case["file"] for case in _cases()]
    on_disk = sorted(p.relative_to(SET).as_posix() for p in SET.rglob("*") if p.suffix in (".json", ".jsonl")
                     and p.name != "cases.json" and "corpus" not in p.relative_to(SET).parts)
    assert len(listed) == len(set(listed))
    assert sorted(listed) == on_disk


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case["file"])
def test_leakdiff_gives_the_listed_answer(case):
    assert _leakdiff_answer(case["checks"], SET / case["file"]) == case["leakdiff"]


@needs_jsonschema
@pytest.mark.parametrize("case", _cases(), ids=lambda case: case["file"])
def test_the_schema_gives_the_listed_answer(case):
    assert _schema_answer(case["checks"], SET / case["file"]) == case["schema"]


def test_the_set_covers_each_kind_of_answer():
    pairs = {(case["checks"], case["leakdiff"] == "accepted", case["schema"] == "valid") for case in _cases()}
    for kind in ("run", "labels", "capture"):
        assert (kind, True, True) in pairs, f"{kind}: no file both accept"
        assert (kind, False, False) in pairs, f"{kind}: no file both refuse"
        assert (kind, False, True) in pairs, f"{kind}: no file only LeakDiff refuses"
    for kind in ("run", "labels"):
        assert (kind, True, False) in pairs, f"{kind}: no known difference"


def test_known_differences_are_named_so():
    for case in _cases():
        known = case["leakdiff"] == "accepted" and case["schema"] == "invalid"
        assert known == Path(case["file"]).name.startswith("known-difference-"), case["file"]


def test_every_known_difference_is_in_the_docs():
    docs = (ROOT / "docs" / "schemas.md").read_text(encoding="utf-8")
    for case in _cases():
        if Path(case["file"]).name.startswith("known-difference-"):
            assert case["file"] in docs, f"docs/schemas.md does not list {case['file']}"


def _example_runs():
    for path in sorted([*ROOT.glob("examples/**/*.jsonl"), *ROOT.glob("tests/regression_0_2_0/**/*.jsonl")]):
        yield path


@needs_jsonschema
def test_every_committed_run_and_labels_file_is_valid():
    run, labels = _validator("run"), _validator("labels")
    runs = list(_example_runs())
    assert len(runs) >= 15
    for path in runs:
        for line in path.read_text(encoding="utf-8").splitlines():
            assert run.is_valid(json.loads(line)), path
    names = sorted(ROOT.glob("examples/**/labels*.json"))
    assert len(names) >= 4
    for path in names:
        assert labels.is_valid(json.loads(path.read_text(encoding="utf-8"))), path


def _reports():
    """Every report from the 0.2.0 regression set, and from each pair of valid conformance runs."""
    groups = {"examples/quickstart/labels.json": ["examples/quickstart/*.jsonl", "tests/regression_0_2_0/quickstart/*.jsonl"],
              "examples/first-labels/labels.json": ["tests/regression_0_2_0/first-labels/*.jsonl"],
              "examples/first-labels/labels-positions.json": ["tests/regression_0_2_0/first-labels-positions/*.jsonl"],
              "conformance/labels/valid.json": ["conformance/run/valid*.jsonl",
                                                 "conformance/run/known-difference-*.jsonl"]}
    for labels_path, patterns in groups.items():
        labels = load_labels(ROOT / labels_path)
        runs = sorted(p for pattern in patterns for p in ROOT.glob(pattern))
        for baseline, candidate in itertools.product(runs, runs):
            for margin, fail_on_review in ((0, False), (1, True)):
                try:
                    yield build(compare(load_run(baseline, "baseline"), load_run(candidate, "candidate"), labels,
                                        margin), fail_on_review=fail_on_review)
                except InputError:
                    continue


@needs_jsonschema
def test_every_report_is_valid():
    validator = _validator("report")
    reports = [json.loads(json.dumps(report)) for report in _reports()]
    assert len(reports) >= 354
    for report in reports:
        errors = sorted(validator.iter_errors(report), key=str)
        assert not errors, errors[0].message
    kinds = {finding["kind"] for report in reports for finding in report["findings"]}
    outcomes = {report["outcome"] for report in reports}
    assert outcomes == {"pass", "block", "incomplete"}
    assert {"new_forbidden", "lost_evidence", "missing_or_errored", "stage_unobserved_one_side"} <= kinds
    assert any("stages_matched_by_text" in report for report in reports)


@needs_jsonschema
def test_a_report_with_an_unknown_key_is_invalid():
    report = json.loads(json.dumps(next(_reports())))
    report["extra"] = 1
    assert not _validator("report").is_valid(report)
