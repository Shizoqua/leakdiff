"""The GitHub Action: action.yml and the script it runs, on the quickstart run files."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "quickstart"
SCRIPT = ROOT / "action" / "run.py"
ACTION = ROOT / "action.yml"

pytestmark = pytest.mark.skipif(not SCRIPT.is_file() or not EXAMPLE.is_dir(),
                                reason="the action and the example are only in a repository checkout")


def _env(tmp_path: Path, candidate: Path | str, **inputs: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith(("LEAKDIFF_", "GITHUB_"))}
    env.update({
        "LEAKDIFF_BASELINE": str(EXAMPLE / "baseline.jsonl"),
        "LEAKDIFF_CANDIDATE": str(candidate),
        "LEAKDIFF_LABELS": str(EXAMPLE / "labels.json"),
        "LEAKDIFF_WORK": str(tmp_path / "work"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "GITHUB_OUTPUT": str(tmp_path / "output.txt"),
    })
    env.update({f"LEAKDIFF_{key.upper()}": value for key, value in inputs.items()})
    return env


def _run(tmp_path: Path, candidate: Path | str, **inputs: str) -> tuple[int, str, str, dict[str, str]]:
    done = subprocess.run([sys.executable, str(SCRIPT)], env=_env(tmp_path, candidate, **inputs),
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    summary = tmp_path / "summary.md"
    output = tmp_path / "output.txt"
    outputs = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines()) \
        if output.is_file() else {}
    return done.returncode, done.stdout, summary.read_text(encoding="utf-8") if summary.is_file() else "", outputs


def _unobserve(run: Path, stage: str, out: Path) -> Path:
    """A copy of a run file in which one stage was not observed."""
    lines = []
    for line in run.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["kind"] == "header":
            row["stages"][stage] = "unobserved"
        else:
            row["stages"][stage] = {"observed": False}
        lines.append(json.dumps(row, sort_keys=True))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


@pytest.mark.parametrize("name, result, code", [
    ("baseline", "PASS", 0), ("safe-change", "PASS", 0), ("new-exposure", "BLOCK", 1),
    ("lost-evidence", "BLOCK", 1), ("incomplete", "INCOMPLETE", 2)])
def test_each_quickstart_run_gets_the_result_leakdiff_gives(name, result, code, tmp_path):
    status, printed, summary, outputs = _run(tmp_path, EXAMPLE / f"{name}.jsonl")
    assert status == code
    assert f"LeakDiff: {result}" in printed
    assert f"## LeakDiff: {result}" in summary
    assert f"| `leakdiff compare` exit status | {code} |" in summary
    assert f"| This step's exit status | {code} |" in summary
    assert "| Stages compared | retrieved, model input |" in summary
    assert outputs["result"] == result
    assert outputs["exit-code"] == str(code)
    assert outputs["compare-exit-code"] == str(code)
    assert Path(outputs["report-json"]).is_file()
    assert Path(outputs["report-markdown"]).is_file()


def test_the_report_is_not_in_the_summary_unless_asked_for(tmp_path):
    _, _, summary, _ = _run(tmp_path, EXAMPLE / "new-exposure.jsonl")
    assert "### Full report" not in summary
    report = (tmp_path / "work" / "report.md").read_text(encoding="utf-8")
    assert report.strip() and report.strip() not in summary


def test_the_report_is_in_the_summary_when_asked_for(tmp_path):
    _, _, summary, _ = _run(tmp_path, EXAMPLE / "new-exposure.jsonl", publish_report="true")
    assert "### Full report" in summary
    assert (tmp_path / "work" / "report.md").read_text(encoding="utf-8").strip() in summary


def test_a_stage_only_the_candidate_dropped_is_incomplete(tmp_path):
    candidate = _unobserve(EXAMPLE / "safe-change.jsonl", "model_input", tmp_path / "candidate.jsonl")
    status, _, _, outputs = _run(tmp_path, candidate, require_stages="none")
    assert status == 2
    assert outputs["result"] == "INCOMPLETE"
    assert outputs["compare-exit-code"] == "2"


@pytest.mark.parametrize("stage", ["retrieved", "model_input"])
def test_a_required_stage_that_was_not_observed_is_never_a_pass(stage, tmp_path):
    baseline = _unobserve(EXAMPLE / "baseline.jsonl", stage, tmp_path / "baseline.jsonl")
    candidate = _unobserve(EXAMPLE / "safe-change.jsonl", stage, tmp_path / "candidate.jsonl")
    status, _, summary, outputs = _run(tmp_path, candidate, baseline=str(baseline))
    assert status == 2
    assert outputs["result"] == "INCOMPLETE"
    assert outputs["compare-exit-code"] == "0"
    assert "Required coverage is missing" in summary
    assert "That is not a result for the whole check." in summary
    assert "**PASS**" not in summary


def test_a_block_in_the_observed_stages_is_still_incomplete_when_coverage_is_missing(tmp_path):
    baseline = _unobserve(EXAMPLE / "baseline.jsonl", "model_input", tmp_path / "baseline.jsonl")
    candidate = _unobserve(EXAMPLE / "new-exposure.jsonl", "model_input", tmp_path / "candidate.jsonl")
    status, _, summary, _ = _run(tmp_path, candidate, baseline=str(baseline))
    assert status == 2
    assert "the result was BLOCK" in summary


def test_require_stages_can_name_one_stage(tmp_path):
    baseline = _unobserve(EXAMPLE / "baseline.jsonl", "model_input", tmp_path / "baseline.jsonl")
    candidate = _unobserve(EXAMPLE / "safe-change.jsonl", "model_input", tmp_path / "candidate.jsonl")
    status, _, summary, outputs = _run(tmp_path, candidate, baseline=str(baseline), require_stages="retrieved")
    assert status == 0
    assert outputs["result"] == "PASS"
    assert "| Stages compared | retrieved |" in summary
    assert "| Stages required | retrieved |" in summary


def test_require_stages_none_still_reports_a_block(tmp_path):
    status, _, _, outputs = _run(tmp_path, EXAMPLE / "new-exposure.jsonl", require_stages="none")
    assert status == 1
    assert outputs["result"] == "BLOCK"


@pytest.mark.parametrize("inputs", [
    {"require_stages": "retrieved,answer"}, {"require_stages": ""}, {"fail_on_review": "maybe"},
    {"unnecessary_margin": "two"}, {"unnecessary_margin": "-1"}, {"labels": ""}])
def test_an_input_that_cannot_be_used_is_incomplete(inputs, tmp_path):
    status, printed, summary, outputs = _run(tmp_path, EXAMPLE / "safe-change.jsonl", **inputs)
    assert status == 2
    assert outputs["result"] == "INCOMPLETE"
    assert outputs["compare-exit-code"] == ""
    assert "report-json" not in outputs
    assert "| `leakdiff compare` exit status | not run |" in summary
    assert "`" in printed


def test_a_missing_file_is_incomplete_and_named(tmp_path):
    status, _, summary, outputs = _run(tmp_path, tmp_path / "nothing-here.jsonl")
    assert status == 2
    assert outputs["result"] == "INCOMPLETE"
    assert "The `candidate` input names" in summary
    assert "which is not a file" in summary


def test_a_refused_run_file_is_incomplete_with_a_kind_of_problem(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"secret value\n', encoding="utf-8")
    status, _, summary, outputs = _run(tmp_path, bad)
    assert status == 2
    assert outputs["result"] == "INCOMPLETE"
    assert "refused an input: leakdiff: run_invalid" in summary
    assert "secret value" not in summary


def test_two_uses_in_one_job_get_their_own_report_folders(tmp_path):
    env = _env(tmp_path, EXAMPLE / "safe-change.jsonl")
    del env["LEAKDIFF_WORK"]
    env["RUNNER_TEMP"] = str(tmp_path)
    folders = []
    for _ in range(2):
        subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, timeout=300, check=True)
    for line in (tmp_path / "output.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("report-json="):
            folders.append(Path(line.split("=", 1)[1]).parent)
    assert len(folders) == 2 and folders[0] != folders[1]
    assert all(folder.parent == tmp_path for folder in folders)


def _module():
    spec = importlib.util.spec_from_file_location("leakdiff_action_run", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("inputs, flags", [
    ({}, ["--unnecessary-margin", "0", "--quiet"]),
    ({"LEAKDIFF_FAIL_ON_REVIEW": "true", "LEAKDIFF_UNNECESSARY_MARGIN": "2"},
     ["--unnecessary-margin", "2", "--quiet", "--fail-on-review"])])
def test_the_settings_reach_leakdiff_compare(inputs, flags, tmp_path, monkeypatch):
    run = _module()
    seen = []

    def fake_run(command, **kwargs):
        seen.append(command)
        return subprocess.CompletedProcess(command, 2, "", "leakdiff: stopped for the test")

    monkeypatch.setattr(run.subprocess, "run", fake_run)
    settings = run.read_settings({"LEAKDIFF_BASELINE": str(EXAMPLE / "baseline.jsonl"),
                                  "LEAKDIFF_CANDIDATE": str(EXAMPLE / "safe-change.jsonl"),
                                  "LEAKDIFF_LABELS": str(EXAMPLE / "labels.json"), **inputs})
    result, status, reasons, report = run.check(settings, tmp_path)
    assert seen[0][1:4] == ["-m", "leakdiff", "compare"]
    assert seen[0][-len(flags):] == flags
    assert (result, status, report) == ("INCOMPLETE", 2, None)
    assert reasons == ["`leakdiff compare` refused an input: leakdiff: stopped for the test"]


def test_action_yml_passes_inputs_through_the_environment():
    text = ACTION.read_text(encoding="utf-8")
    assert "using: composite" in text
    run_blocks = re.findall(r"run: \|\n((?:        .*\n|\n)+)", text)
    assert len(run_blocks) == 2
    for block in run_blocks:
        assert "${{" not in block, "inputs must reach a shell as environment variables, not as pasted text"
    for name in ("baseline", "candidate", "labels", "require-stages", "fail-on-review", "unnecessary-margin",
                 "publish-report", "python", "fail"):
        assert f"  {name}:\n" in text
    assert "default: retrieved,model_input" in text
    assert 'publish-report:\n    description: >-' in text
    assert re.search(r"publish-report:(?:\n    .*)*\n    default: \"false\"", text)
    assert '"${GITHUB_ACTION_PATH}"' in text, "the action installs LeakDiff from its own copy"
    for output in ("result", "exit-code", "compare-exit-code", "report-json", "report-markdown"):
        assert f"  {output}:\n" in text


def _compare_step() -> str:
    text = ACTION.read_text(encoding="utf-8")
    block = re.findall(r"run: \|\n((?:        .*\n|\n)+)", text)[1]
    return "\n".join(line[8:] for line in block.splitlines()) + "\n"


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32",
                    reason="runs the step as GitHub does, with bash -e")
@pytest.mark.parametrize("name, fail, code", [
    ("safe-change", "true", 0), ("new-exposure", "true", 1), ("incomplete", "true", 2),
    ("new-exposure", "false", 0), ("incomplete", "false", 0)])
def test_the_compare_step_under_bash_e_reads_the_fail_input(name, fail, code, tmp_path):
    step = tmp_path / "step.sh"
    step.write_text(_compare_step(), encoding="utf-8")
    env = _env(tmp_path, EXAMPLE / f"{name}.jsonl", fail=fail)
    env.update({"LEAKDIFF_ACTION_PYTHON": sys.executable, "GITHUB_ACTION_PATH": str(ROOT)})
    done = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", str(step)], env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == code
    outputs = (tmp_path / "output.txt").read_text(encoding="utf-8")
    assert "result=" + {"safe-change": "PASS", "new-exposure": "BLOCK", "incomplete": "INCOMPLETE"}[name] in outputs
