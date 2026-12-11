"""Regression tests: sufficient and evidence sets must be real, non-empty sets.

An empty set is a subset of anything, so ``[[]]`` would mark an answer sufficient even when nothing
was retrieved, and ``false`` was silently read as "no sets". Omitted or null still means no sets.
"""
from __future__ import annotations

import json

import fixturegen
import pytest
from test_run_validation import _mini_harness

from leakdiff.cli import main


def _replay(mpath, corpus, rows, out) -> int:
    return main(["stagec-replay", "--manifest", str(mpath), "--corpus", str(corpus), "--rows", str(rows),
                 "--out", str(out)])


def _text(capsys) -> str:
    captured = capsys.readouterr()
    return captured.out + captured.err


@pytest.mark.parametrize("value", [False, True, 0, "x", [[]], [[], "keep"], [False], [{}]],
                         ids=["false", "true", "zero", "string", "empty-inner", "empty-beside-valid",
                              "false-inner", "object-inner"])
def test_bad_sufficient_sets_exit_2_before_output(fx, tmp_path, capsys, value):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    manifest = json.loads(mpath.read_text())
    task = manifest["tasks"][0]
    if isinstance(value, list) and "keep" in value:
        value = [[], task["sufficient_sets"][0]]
    task["sufficient_sets"] = value
    mpath.write_text(json.dumps(manifest))
    out = tmp_path / "out"
    code = _replay(mpath, corpus, rows, out)
    text = _text(capsys)
    assert code == 2
    assert not out.exists()
    assert "sufficient_sets" in text
    assert "Traceback" not in text and str(tmp_path) not in text


@pytest.mark.parametrize("form", ["omitted", "null", "empty-list"])
def test_omitted_null_or_empty_sufficient_sets_still_mean_no_sets(fx, tmp_path, capsys, form):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    manifest = json.loads(mpath.read_text())
    task = manifest["tasks"][0]
    task["answerable"] = False
    if form == "omitted":
        del task["sufficient_sets"]
    else:
        task["sufficient_sets"] = None if form == "null" else []
    mpath.write_text(json.dumps(manifest))
    row = json.loads(rows.read_text())
    row["metrics"]["suff"] = None
    rows.write_text(json.dumps(row) + "\n")
    out = tmp_path / "out"
    assert _replay(mpath, corpus, rows, out) == 0, _text(capsys)
    assert (out / "replay.json").exists()


def test_empty_sufficient_set_can_no_longer_pass_an_empty_retrieval(fx, tmp_path, capsys):
    """The failure the blocker described: nothing retrieved, yet sufficient through an empty set."""
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    manifest = json.loads(mpath.read_text())
    manifest["tasks"][0]["sufficient_sets"] = [[]]
    mpath.write_text(json.dumps(manifest))
    row = json.loads(rows.read_text())
    row["segments"] = []
    row["metrics"].update({"suff": 1, "record_exposed": [], "field_exposed": [], "volume_chars": 0})
    rows.write_text(json.dumps(row) + "\n")
    out = tmp_path / "out"
    assert _replay(mpath, corpus, rows, out) == 2
    assert not out.exists()
    assert "Traceback" not in _text(capsys)


@pytest.mark.parametrize("change", ["evidence-empty-inner", "evidence-false", "disclosure-empty-inner"])
def test_labels_reject_empty_or_boolean_sets(tmp_path, capsys, change):
    labels = fixturegen.labels()
    task = next(iter(labels["tasks"].values()))
    if change == "evidence-empty-inner":
        task["evidence_sets"] = [[]]
    elif change == "evidence-false":
        task["evidence_sets"] = False
    else:
        next(iter(labels["records"].values()))["disclosure_sets"] = [[]]
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(labels))
    assert main(["validate", str(tmp_path / "run.jsonl"), "--labels", str(path)]) == 2
    text = _text(capsys)
    assert "labels_invalid" in text and "Traceback" not in text and str(tmp_path) not in text


def test_labels_still_accept_null_evidence_sets_for_no_answer_tasks(tmp_path, capsys):
    labels = fixturegen.labels()
    tid, task = next((k, v) for k, v in labels["tasks"].items() if not v["answerable"])
    task["evidence_sets"] = None
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(labels))
    main(["validate", str(tmp_path / "missing.jsonl"), "--labels", str(path)])
    assert "labels_invalid" not in _text(capsys)
