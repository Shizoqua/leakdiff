"""What the command line shows: report paths that fail, coverage in the headline, and the help text."""
from __future__ import annotations

import json

import pytest

from leakdiff.cli import main, parser
from leakdiff.report import headline, to_markdown


def _compare(fx, base, cand, *extra) -> int:
    return main(["compare", str(base), str(cand), "--labels", str(fx.labels_path), "--quiet", *extra])


@pytest.mark.parametrize("option", ["--json", "--markdown"])
def test_report_into_a_missing_folder_is_exit_2_not_a_crash(fx, baseline, capsys, option):
    base, cand = fx.run("base", baseline), fx.run("cand", baseline)
    assert _compare(fx, base, cand, option, str(fx.tmp / "no-such-folder" / "report.out")) == 2
    err = capsys.readouterr().err
    assert "output_invalid" in err and option in err
    assert "no-such-folder" not in err, "error messages never name private paths"


@pytest.mark.parametrize("option", ["--json", "--markdown"])
def test_report_onto_a_folder_is_exit_2_not_a_crash(fx, baseline, capsys, option):
    base, cand = fx.run("base", baseline), fx.run("cand", baseline)
    (fx.tmp / "a-folder").mkdir()
    assert _compare(fx, base, cand, option, str(fx.tmp / "a-folder")) == 2
    assert "output_invalid" in capsys.readouterr().err


def test_headline_names_the_stage_that_was_not_observed(fx, baseline, capsys):
    base, cand = fx.run("base", baseline), fx.run("cand", baseline)
    assert _compare(fx, base, cand, "--json", str(fx.tmp / "r.json")) == 0
    report = json.loads((fx.tmp / "r.json").read_text(encoding="utf-8"))
    assert report["stages_compared"] == ["retrieved"]
    assert headline(report) == "PASS (retrieved only; model input unobserved): no blocking finding"
    assert to_markdown(report).startswith("## LeakDiff: PASS (retrieved only; model input unobserved): ")


def test_headline_of_a_block_names_the_stage_that_was_not_observed(fx, baseline, capsys):
    wider = {**baseline, "T1": [*baseline["T1"], "hr/alys-varrow.txt"]}
    base, cand = fx.run("base", baseline), fx.run("cand", wider)
    assert _compare(fx, base, cand, "--json", str(fx.tmp / "r.json")) == 1
    report = json.loads((fx.tmp / "r.json").read_text(encoding="utf-8"))
    assert headline(report) == "BLOCK (retrieved only; model input unobserved): a policy or evidence regression"


def test_headline_is_unchanged_when_both_stages_are_observed(fx, baseline, capsys):
    base = fx.run("base", baseline, observe_model_input=True)
    cand = fx.run("cand", baseline, observe_model_input=True)
    assert _compare(fx, base, cand, "--json", str(fx.tmp / "r.json")) == 0
    report = json.loads((fx.tmp / "r.json").read_text(encoding="utf-8"))
    assert headline(report) == "PASS: no blocking finding"


def test_headline_of_an_incomplete_comparison_is_unchanged(fx, baseline, capsys):
    short = {k: v for k, v in baseline.items() if k != "T1"}
    base, cand = fx.run("base", baseline), fx.run("cand", short)
    assert _compare(fx, base, cand, "--json", str(fx.tmp / "r.json")) == 2
    report = json.loads((fx.tmp / "r.json").read_text(encoding="utf-8"))
    assert headline(report) == "INCOMPLETE: inputs prevent a reliable comparison"


def test_incomplete_outranks_block_when_both_occur(fx, baseline, capsys):
    both = {k: v for k, v in baseline.items() if k != "T3"}
    both["T1"] = [*baseline["T1"], "hr/alys-varrow.txt"]
    base, cand = fx.run("base", baseline), fx.run("cand", both)
    assert _compare(fx, base, cand, "--json", str(fx.tmp / "r.json")) == 2
    report = json.loads((fx.tmp / "r.json").read_text(encoding="utf-8"))
    assert {"missing_or_errored", "new_forbidden"} <= set(report["finding_counts"])


def test_help_lists_the_public_commands_only(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    shown = capsys.readouterr().out
    for command in ("compare", "validate", "export-scout", "demo", "source-id"):
        assert command in shown
    assert "stagec" not in shown.lower()


def test_hidden_replay_command_still_parses():
    args = parser().parse_args(["stagec-replay", "--manifest", "m", "--corpus", "c", "--rows", "r", "--out", "o"])
    assert args.command == "stagec-replay"


@pytest.mark.parametrize("margin", ["-1", "-2"])
@pytest.mark.parametrize("extra", [[], ["--fail-on-review"]])
def test_negative_margin_is_refused(fx, baseline, capsys, margin, extra):
    base = fx.run("base", baseline)
    report = fx.tmp / "report.json"
    assert _compare(fx, base, base, "--unnecessary-margin", margin, "--json", str(report), *extra) == 2
    err = capsys.readouterr().err
    assert "argument_invalid" in err
    assert "--unnecessary-margin must be a non-negative integer" in err
    assert not report.exists()


@pytest.mark.parametrize("margin,expected", [("0", 1), ("1", 0), ("2", 0)])
def test_non_negative_margin_keeps_existing_results(fx, baseline, margin, expected):
    base = fx.run("base", baseline)
    wider = {**baseline, "T1": [*baseline["T1"], "support/ticket-0001.txt"]}
    cand = fx.run("cand", wider)
    assert _compare(fx, base, cand, "--unnecessary-margin", margin, "--fail-on-review") == expected
    assert _compare(fx, base, base, "--unnecessary-margin", margin, "--fail-on-review") == 0


@pytest.mark.parametrize("margin", ["abc", "1.5"])
def test_non_integer_margin_is_still_refused(fx, baseline, capsys, margin):
    base = fx.run("base", baseline)
    with pytest.raises(SystemExit) as exc:
        _compare(fx, base, base, "--unnecessary-margin", margin)
    assert exc.value.code == 2
    assert "--unnecessary-margin" in capsys.readouterr().err
