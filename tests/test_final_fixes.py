"""Regression tests for the third review: private file names in diagnostics, and replay row fields."""
from __future__ import annotations

import json

import fixturegen
import pytest
from test_review_fixes import _mini_harness

from need2know.cli import main

PRIVATE = "patient-" + fixturegen.CANARIES["alice_name"].replace(" ", "-")


def _err(capsys) -> str:
    captured = capsys.readouterr()
    return captured.out + captured.err


@pytest.mark.parametrize("which", ["baseline", "candidate"])
def test_missing_run_file_is_named_by_role_not_filename(fx, baseline, tmp_path, capsys, which):
    good = fx.run("good", baseline)
    private = tmp_path / f"{PRIVATE}.jsonl"
    args = [str(private), str(good)] if which == "baseline" else [str(good), str(private)]
    assert main(["compare", *args, "--labels", str(fx.labels_path)]) == 2
    text = _err(capsys)
    assert f"the {which} run file was not found" in text
    assert PRIVATE not in text and "CANARY" not in text and str(tmp_path) not in text


def test_unreadable_or_invalid_private_files_are_never_named(fx, baseline, tmp_path, capsys):
    good = fx.run("good", baseline)
    private = tmp_path / f"{PRIVATE}.jsonl"
    private.write_text("{not json\n")
    assert main(["compare", str(good), str(private), "--labels", str(fx.labels_path)]) == 2
    assert main(["validate", str(private), "--labels", str(fx.labels_path)]) == 2
    folder = tmp_path / f"{PRIVATE}-dir.jsonl"
    folder.mkdir()
    assert main(["compare", str(good), str(folder), "--labels", str(fx.labels_path)]) == 2
    missing_labels = tmp_path / f"{PRIVATE}-labels.json"
    assert main(["compare", str(good), str(good), "--labels", str(missing_labels)]) == 2
    text = _err(capsys)
    assert "candidate line 1 is not valid JSON" in text and "run1 line 1 is not valid JSON" in text
    assert "the labels file was not found" in text
    assert PRIVATE not in text and "CANARY" not in text and str(tmp_path) not in text


@pytest.mark.parametrize("change", [
    "drop:chunk", "drop:setting", "drop:arm", "drop:regime", "drop:task_id", "drop:segments", "drop:metrics",
    "set:chunk=big", "set:chunk=0", "set:setting=-1", "set:setting=x", "set:arm=custom thing", "set:regime=x",
    "metric:drop:volume_chars", "metric:set:suff=2", "metric:set:record_exposed=R1", "row:not-an-object",
])
def test_bad_replay_row_fields_exit_2_before_any_output(fx, tmp_path, capsys, change):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    row = json.loads(rows.read_text())
    parts = change.split(":")
    if parts[0] == "drop":
        del row[parts[1]]
    elif parts[0] == "set":
        key, value = parts[1].split("=", 1)
        row[key] = int(value) if value.lstrip("-").isdigit() else value
    elif parts[0] == "metric" and parts[1] == "drop":
        del row["metrics"][parts[2]]
    elif parts[0] == "metric":
        key, value = parts[2].split("=", 1)
        row["metrics"][key] = int(value) if value.isdigit() else value
    else:
        row = ["not", "an", "object"]
    rows.write_text(json.dumps(row) + "\n")
    out = tmp_path / "out"
    code = main(["stagec-replay", "--manifest", str(mpath), "--corpus", str(corpus), "--rows", str(rows),
                 "--out", str(out)])
    text = _err(capsys)
    assert code == 2
    assert not out.exists()
    assert "rows line 1" in text and "Traceback" not in text and str(tmp_path) not in text
