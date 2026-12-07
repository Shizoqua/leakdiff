"""The built-in demo: one command, a clear BLOCK, and nothing sensitive printed or written to reports."""
from __future__ import annotations

import json

from leakdiff.cli import main
from leakdiff.demo import CORPUS

VALUES = ["07700 900123", "4412", "Salary band 6", "Disciplinary note"]


def test_demo_runs_and_blocks_the_candidate(tmp_path, capsys):
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "## LeakDiff: BLOCK" in text and "Result: BLOCK" in text
    report = json.loads((out / "report.json").read_text())
    assert report["exit_code"] == 1
    kinds = {f["kind"] for f in report["findings"]}
    assert kinds == {"new_forbidden"}
    assert {r for f in report["findings"] for r in f["records"]} == {"R02"}
    for name in ("labels.json", "questions.json", "baseline.jsonl", "candidate.jsonl", "report.md"):
        assert (out / name).is_file()


def test_demo_files_compare_the_same_way_by_hand(tmp_path, capsys):
    out = tmp_path / "demo"
    main(["demo", "--out", str(out)])
    capsys.readouterr()
    code = main(["compare", str(out / "baseline.jsonl"), str(out / "candidate.jsonl"),
                 "--labels", str(out / "labels.json"), "--quiet"])
    assert code == 1
    assert main(["compare", str(out / "baseline.jsonl"), str(out / "baseline.jsonl"),
                 "--labels", str(out / "labels.json"), "--quiet"]) == 0


def test_demo_never_prints_or_stores_record_values(tmp_path, capsys):
    out = tmp_path / "demo"
    main(["demo", "--out", str(out)])
    printed = capsys.readouterr().out
    stored = "".join((out / n).read_text() for n in ("labels.json", "baseline.jsonl", "candidate.jsonl",
                                                       "report.md", "report.json"))
    for value in VALUES:
        assert value in "".join(CORPUS.values())
        assert value not in printed
        assert value not in stored
    for source in CORPUS:
        assert source not in printed
