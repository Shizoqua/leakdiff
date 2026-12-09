"""The first-labels tutorial runs as written: same files, same commands, same results."""
from __future__ import annotations

import json
import re
import runpy
import sys
from pathlib import Path

import pytest

from leakdiff.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "first-labels"
TUTORIAL = ROOT / "docs" / "tutorial-first-labels.md"
VALUES = ["Priya Okafor", "07700 900461", "07700900461", "1,250", "Plumber visit", "flat 3"]

pytestmark = pytest.mark.skipif(not TUTORIAL.is_file(), reason="the tutorial is only in a repository checkout")


def _blocks(lang: str) -> list[str]:
    return re.findall(rf"```{lang}\n(.*?)```", TUTORIAL.read_text(encoding="utf-8"), re.S)


def _record(out: Path, labels: Path | None = None) -> None:
    argv = [str(EXAMPLE / "record_runs.py"), str(out)] + ([str(labels)] if labels else [])
    old = sys.argv
    sys.argv = argv
    try:
        with pytest.raises(SystemExit) as stop:
            runpy.run_path(str(EXAMPLE / "record_runs.py"), run_name="__main__")
        assert stop.value.code == 0
    finally:
        sys.argv = old


def _compare(out: Path, labels: Path, capsys) -> tuple[int, str, dict]:
    capsys.readouterr()
    code = main(["compare", str(out / "baseline.jsonl"), str(out / "candidate.jsonl"),
                 "--labels", str(labels), "--json", str(out / "report.json")])
    printed = capsys.readouterr().out
    return code, printed, json.loads((out / "report.json").read_text(encoding="utf-8"))


def test_labels_in_the_tutorial_are_the_labels_file():
    shown = json.loads(_blocks("json")[0])
    assert shown == json.loads((EXAMPLE / "labels.json").read_text(encoding="utf-8"))


def test_text_labels_block_the_change_as_the_tutorial_says(tmp_path, capsys):
    out = tmp_path / "first-labels-runs"
    _record(out)
    code, printed, report = _compare(out, EXAMPLE / "labels.json", capsys)
    assert code == 1
    blocks = {(f["query_id"], f["stage"]) for f in report["findings"] if f["kind"] == "new_forbidden"}
    assert blocks == {("Q1", "model_input"), ("Q2", "model_input")}
    assert {r for f in report["findings"] if f["kind"] == "new_forbidden" for r in f["records"]} == {"R01"}
    assert any(f["kind"] == "gained_evidence" and f["query_id"] == "Q2" for f in report["findings"])
    for block in _blocks("text"):
        for line in block.strip().splitlines():
            assert line in printed, f"the tutorial shows a line the command no longer prints: {line}"


def test_position_labels_miss_the_copy_as_the_tutorial_says(tmp_path, capsys):
    out = tmp_path / "first-labels-positions"
    _record(out, EXAMPLE / "labels-positions.json")
    code, _, report = _compare(out, EXAMPLE / "labels-positions.json", capsys)
    assert code == 0
    assert not any(f["kind"] == "new_forbidden" for f in report["findings"])


def test_position_example_in_the_tutorial_matches_the_file():
    text = TUTORIAL.read_text(encoding="utf-8")
    shown = re.search(r'"F02": (\{"record"[^\n]*?"source".*?\}\})', text)
    assert shown, "the tutorial no longer shows the F02 position label"
    positions = json.loads((EXAMPLE / "labels-positions.json").read_text(encoding="utf-8"))
    assert json.loads(shown.group(1)) == positions["fields"]["F02"]
    corpus = (EXAMPLE / "corpus" / "tenants" / "t08.md").read_text(encoding="utf-8")
    match = positions["fields"]["F02"]["match"]
    assert corpus[match["start"]:match["end"]] == "07700 900461"


def test_runs_and_reports_hold_no_values(tmp_path, capsys):
    out = tmp_path / "runs"
    _record(out)
    _, printed, _ = _compare(out, EXAMPLE / "labels.json", capsys)
    saved = "".join((out / name).read_text(encoding="utf-8")
                    for name in ("baseline.jsonl", "candidate.jsonl", "report.json"))
    for value in VALUES:
        assert value not in saved
        assert value not in printed


def test_recorder_snippets_in_the_tutorial_are_in_the_script():
    script = (EXAMPLE / "record_runs.py").read_text(encoding="utf-8")
    flat = re.sub(r"\s+", " ", script)
    for block in _blocks("python"):
        assert re.sub(r"\s+", " ", block).strip() in flat
