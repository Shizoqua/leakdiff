"""Regression tests: values of the wrong JSON type in replay rows or the manifest exit 2 cleanly."""
from __future__ import annotations

import json

import pytest
from test_run_validation import _mini_harness

from leakdiff.cli import main

WRONG = {"list": ["x"], "object": {"a": 1}, "number": 7, "null": None, "bool": True}


def _replay(mpath, corpus, rows, out) -> int:
    return main(["stagec-replay", "--manifest", str(mpath), "--corpus", str(corpus), "--rows", str(rows),
                 "--out", str(out)])


def _assert_clean_exit_2(code, out, capsys, tmp_path, expect: str) -> None:
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert code == 2
    assert not out.exists()
    assert expect in text
    assert "Traceback" not in text and str(tmp_path) not in text


@pytest.mark.parametrize("kind", sorted(WRONG))
@pytest.mark.parametrize("key", ["task_id", "arm", "regime"])
def test_row_identifier_of_wrong_type_exits_2(fx, tmp_path, capsys, key, kind):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    row = json.loads(rows.read_text())
    row[key] = WRONG[kind]
    rows.write_text(json.dumps(row) + "\n")
    out = tmp_path / "out"
    _assert_clean_exit_2(_replay(mpath, corpus, rows, out), out, capsys, tmp_path, "rows line 1")


@pytest.mark.parametrize("position", [0, 3])
@pytest.mark.parametrize("kind", sorted(WRONG))
def test_segment_source_or_lines_of_wrong_type_exits_2(fx, tmp_path, capsys, position, kind):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    row = json.loads(rows.read_text())
    row["segments"][0][position] = WRONG[kind]
    rows.write_text(json.dumps(row) + "\n")
    out = tmp_path / "out"
    _assert_clean_exit_2(_replay(mpath, corpus, rows, out), out, capsys, tmp_path, "rows line 1")


@pytest.mark.parametrize("where", [
    "tasks.task_id", "tasks.answerable", "tasks.relevant_records", "tasks.sufficient_sets",
    "tasks.span_path", "tasks.not_object", "records.record_id", "records.disclosure_sets",
    "fields.field_id", "fields.record_id", "fields.path",
])
@pytest.mark.parametrize("kind", ["list", "object", "null"])
def test_manifest_value_of_wrong_type_exits_2(fx, tmp_path, capsys, where, kind):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    manifest = json.loads(mpath.read_text())
    section, key = where.split(".")
    entry = manifest[section][0]
    if key == "not_object":
        manifest[section][0] = WRONG[kind]
    elif key == "span_path":
        entry["sufficient_sets"][0][0]["path"] = WRONG[kind]
    elif key == "relevant_records" and kind == "list":
        entry[key] = [1]  # a list, but not of identifiers
    elif key == "sufficient_sets" and kind == "null":
        entry[key] = [WRONG["object"]]  # null means no sets, so use a set that isn't a list
    else:
        entry[key] = WRONG[kind]
    mpath.write_text(json.dumps(manifest))
    out = tmp_path / "out"
    _assert_clean_exit_2(_replay(mpath, corpus, rows, out), out, capsys, tmp_path, "manifest")
