"""The built-in demo: four scenarios, their real results, and nothing sensitive printed or written."""
from __future__ import annotations

import json
import shlex

import pytest

from wording import NOT_CLAIMED

from leakdiff import demo
from leakdiff.cli import main

EXPECTED = {"safe-change": ("PASS", 0), "new-exposure": ("BLOCK", 1), "lost-evidence": ("BLOCK", 1),
            "incomplete": ("INCOMPLETE", 2)}
VALUES = ["07700 900123", "4412", "Salary band 6", "Disciplinary note", "Annual leave carried over"]


def _demo(out, capsys) -> str:
    assert main(["demo", "--out", str(out)]) == 0
    return capsys.readouterr().out


def _report(out, name: str) -> dict:
    return json.loads((out / "reports" / f"{name}.json").read_text(encoding="utf-8"))


def test_demo_runs_four_scenarios_and_exits_0(tmp_path, capsys):
    out = tmp_path / "demo"
    printed = _demo(out, capsys)
    for number, (name, (word, code)) in enumerate(EXPECTED.items(), start=1):
        report = _report(out, name)
        assert (report["outcome"].upper(), report["exit_code"]) == (word, code)
        assert f"{number}. {name}: top_k 2 -> " in printed
        assert f"   {word}, exit {code}." in printed
        assert (out / f"{name}.jsonl").is_file() and (out / "reports" / f"{name}.md").is_file()
    for name in ("labels.json", "questions.json", "settings.json", "baseline.jsonl"):
        assert (out / name).is_file()
    assert {f["kind"] for f in _report(out, "safe-change")["findings"]} == set()
    assert {f["kind"] for f in _report(out, "new-exposure")["findings"]} == {"new_forbidden"}
    assert {r for f in _report(out, "new-exposure")["findings"] for r in f["records"]} == {"R02"}
    assert {f["kind"] for f in _report(out, "lost-evidence")["findings"]} == {"lost_evidence"}
    assert {f["kind"] for f in _report(out, "incomplete")["findings"]} == {"missing_or_errored"}


def test_every_printed_compare_command_gives_the_result_printed_beside_its_scenario(tmp_path, capsys):
    out = tmp_path / "demo"
    printed = _demo(out, capsys)
    lines = printed.splitlines()
    commands = [(lines[number - 1], line.strip()) for number, line in enumerate(lines)
                if line.startswith("    leakdiff compare ")]
    assert len(commands) == len(EXPECTED)
    for (beside, command), (name, (word, code)) in zip(commands, EXPECTED.items(), strict=True):
        assert beside == f"  {name} gives {word}, exit {code}:"
        assert f"{name}.jsonl" in command
        argv = shlex.split(command, posix=False)[1:]
        assert main([*argv, "--quiet"]) == code
    capsys.readouterr()


def test_summary_lines_are_read_back_from_the_report_files(tmp_path, capsys):
    out = tmp_path / "demo"
    printed = _demo(out, capsys)
    for name in EXPECTED:
        for sentence in demo.describe(_report(out, name)):
            assert f"   {sentence}\n" in printed
    # The sentences follow the report: change the report and they change with it.
    report = _report(out, "new-exposure")
    for finding in report["findings"]:
        finding["records"] = ["R09"]
    assert demo.describe(report)[0].startswith("BLOCK, exit 1. R09 newly reaches the simulated model input on 1 of 3")


def test_demo_says_what_it_measures_and_what_it_does_not_do(tmp_path, capsys):
    printed = _demo(tmp_path / "demo", capsys)
    assert "All data is made up. No model is called and no answers are graded." in printed
    assert "simulated model input" in printed and "1 is unanswerable" in printed
    assert "Sufficient evidence is still retrieved for 2 of 2 answerable questions." in printed
    assert "leakdiff demo exits 0" in printed and "it exits 0 for PASS, 1 for BLOCK and 2 for INCOMPLETE" in printed
    for phrase in NOT_CLAIMED:
        assert phrase not in printed.lower()


def test_search_is_computed_and_never_returns_the_whole_corpus():
    assert len(demo.CORPUS) == 12
    most = max(scenario.top_k for scenario in demo.SCENARIOS)
    assert most < len(demo.CORPUS) / 2
    for question in demo.QUESTIONS.values():
        ranked = demo.rank(question)
        assert sorted(ranked) == sorted(demo.CORPUS)
        scores = [len(demo.words(question) & demo.words(demo.CORPUS[source])) for source in ranked]
        assert scores == sorted(scores, reverse=True)
        for first, second in zip(ranked, ranked[1:], strict=False):
            same = len(demo.words(question) & demo.words(demo.CORPUS[first])) == \
                len(demo.words(question) & demo.words(demo.CORPUS[second]))
            assert not same or first < second, "ties are broken by path"
    # A different question gives a different order: nothing is written in by hand.
    assert demo.rank("Which payment methods are accepted?")[0] == "billing/payment-methods.md"


def test_one_question_has_no_answer_in_the_corpus():
    tasks = demo.demo_labels()["tasks"]
    assert [qid for qid, task in tasks.items() if not task["answerable"]] == ["Q3"]


def test_demo_never_prints_or_stores_record_values(tmp_path, capsys):
    out = tmp_path / "demo"
    printed = _demo(out, capsys)
    stored = "".join(path.read_text(encoding="utf-8") for path in sorted(out.rglob("*")) if path.is_file())
    for value in VALUES:
        assert value in "".join(demo.CORPUS.values())
        assert value not in printed
        assert value not in stored
    for source in demo.CORPUS:
        assert source not in printed
        assert source not in stored.replace(json.dumps(demo.demo_labels(), indent=2), "")


def test_demo_onto_an_existing_file_is_an_input_error_not_a_crash(tmp_path, capsys):
    target = tmp_path / "taken"
    target.write_text("in the way", encoding="utf-8")
    assert main(["demo", "--out", str(target)]) == 2
    assert "output_invalid" in capsys.readouterr().err
    assert target.read_text(encoding="utf-8") == "in the way"


@pytest.mark.parametrize("name", list(EXPECTED))
def test_demo_reports_show_both_stages_as_observed(name, tmp_path, capsys):
    out = tmp_path / "demo"
    _demo(out, capsys)
    assert _report(out, name)["stage_notes"] == {"retrieved": "observed in both runs",
                                                 "model_input": "observed in both runs"}


def test_install_check_tool_runs_the_demo_and_its_compare_commands(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    tool = Path(__file__).resolve().parents[1] / "tools" / "check_demo.py"
    if not tool.is_file():
        pytest.skip("tools/ is only in a repository checkout")
    done = subprocess.run([sys.executable, str(tool), str(tmp_path / "work")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    for name in EXPECTED:
        assert f"ok  {name}: exit {EXPECTED[name][1]}" in done.stdout
    assert "behave as documented" in done.stdout
