"""The quickstart release check: its script, and the workflow step that calls it."""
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

import leakdiff

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "quickstart"
WORKFLOW = ROOT / ".github" / "workflows" / "quickstart-check.yml"

pytestmark = pytest.mark.skipif(not WORKFLOW.is_file() or not EXAMPLE.is_dir(),
                                reason="the workflow and the example are only in a repository checkout")


def _copy(target: Path) -> Path:
    shutil.copytree(EXAMPLE, target, ignore=shutil.ignore_patterns("__pycache__"))
    return target


def _folders(tmp_path: Path, top_k: int | None = None) -> tuple[Path, Path]:
    base, candidate = _copy(tmp_path / "base"), _copy(tmp_path / "candidate")
    if top_k is not None:
        (candidate / "settings.json").write_text(json.dumps({"top_k": top_k}) + "\n", encoding="utf-8")
    return base, candidate


def _check(base: Path, candidate: Path, tmp_path: Path, *extra: str) -> tuple[int, str, str]:
    summary = tmp_path / "summary.md"
    done = subprocess.run(
        [sys.executable, str(base / "ci_check.py"), "--base", str(base), "--candidate", str(candidate),
         "--work", str(tmp_path / "work"), "--summary", str(summary), *extra],
        capture_output=True, text=True, encoding="utf-8", timeout=300)
    return done.returncode, done.stdout, summary.read_text(encoding="utf-8") if summary.is_file() else ""


def _module():
    spec = importlib.util.spec_from_file_location("ci_check", EXAMPLE / "ci_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("top_k, result, code", [(3, "PASS", 0), (4, "BLOCK", 1), (1, "BLOCK", 1)])
def test_a_settings_change_gets_the_result_leakdiff_gives(top_k, result, code, tmp_path):
    base, candidate = _folders(tmp_path, top_k)
    status, printed, summary = _check(base, candidate, tmp_path)
    assert status == code
    assert f"LeakDiff quickstart check: {result}" in printed
    assert f"## LeakDiff quickstart check: {result}" in summary
    assert f"| `leakdiff compare` exit status | {code} |" in summary
    assert f"| This step's exit status | {code} |" in summary
    assert "| Stages compared | retrieved, model input |" in summary


def test_an_unchanged_pull_request_passes(tmp_path):
    base, candidate = _folders(tmp_path)
    assert _check(base, candidate, tmp_path)[0] == 0


@pytest.mark.parametrize("name", ["corpus", "labels.json", "questions.json"])
def test_a_change_to_trusted_inputs_is_incomplete_and_says_why(name, tmp_path):
    base, candidate = _folders(tmp_path, 4)
    if name == "corpus":
        (candidate / "corpus" / "policy" / "extra.md").write_text("Extra policy text.\n", encoding="utf-8")
    else:
        path = candidate / name
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    status, _printed, summary = _check(base, candidate, tmp_path)
    assert status == 2
    assert "## LeakDiff quickstart check: INCOMPLETE" in summary
    assert f"The pull request changes `{name}`." in summary
    assert "outside what it compares" in summary
    assert "| `leakdiff compare` exit status | not run |" in summary
    assert not (tmp_path / "work").exists(), "nothing from the pull request ran"


def test_a_removed_corpus_file_is_a_corpus_change(tmp_path):
    base, candidate = _folders(tmp_path)
    (candidate / "corpus" / "hr" / "employee-e17.md").unlink()
    status, _printed, summary = _check(base, candidate, tmp_path)
    assert status == 2 and "The pull request changes `corpus`." in summary


def test_the_baseline_and_labels_are_read_from_the_base_not_the_pull_request(tmp_path):
    base, candidate = _folders(tmp_path, 4)
    # A pull request that swaps in a baseline which already holds the exposure gains nothing.
    shutil.copyfile(EXAMPLE / "new-exposure.jsonl", candidate / "baseline.jsonl")
    assert _check(base, candidate, tmp_path)[0] == 1


@pytest.mark.parametrize("problem", ["no recorder", "no settings", "recorder fails", "recorder writes nothing"])
def test_a_candidate_run_that_is_not_recorded_is_incomplete(problem, tmp_path):
    base, candidate = _folders(tmp_path, 3)
    if problem == "no recorder":
        (candidate / "record_run.py").unlink()
    elif problem == "no settings":
        (candidate / "settings.json").unlink()
    elif problem == "recorder fails":
        (candidate / "record_run.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
    else:
        (candidate / "record_run.py").write_text("print('nothing recorded')\n", encoding="utf-8")
    status, _printed, summary = _check(base, candidate, tmp_path)
    assert status == 2 and "## LeakDiff quickstart check: INCOMPLETE" in summary


def test_a_question_missing_from_the_candidate_run_is_incomplete(tmp_path):
    base, candidate = _folders(tmp_path, 4)
    script = candidate / "record_run.py"
    script.write_text(script.read_text(encoding="utf-8").replace(
        "if query_id in args.skip:", 'if query_id in args.skip or query_id == "Q3":'), encoding="utf-8")
    status, _printed, summary = _check(base, candidate, tmp_path)
    assert status == 2
    assert "| `leakdiff compare` exit status | 2 |" in summary


def test_a_required_stage_that_neither_run_observed_is_incomplete_not_a_pass(tmp_path):
    base, candidate = _folders(tmp_path, 3)
    for folder in (base, candidate):
        script = folder / "record_run.py"
        text = script.read_text(encoding="utf-8")
        assert text.count("runs.stage_record(recorder.received[query_id], labels, corpus)") == 1
        assert text.count('"model_input": runs.OBSERVED') == 1
        script.write_text(text.replace("runs.stage_record(recorder.received[query_id], labels, corpus)",
                                       "runs.stage_record(None, labels, corpus)")
                          .replace('"model_input": runs.OBSERVED', '"model_input": runs.UNOBSERVED'), encoding="utf-8")
    recorded = subprocess.run([sys.executable, str(base / "record_run.py"), "--out", str(base / "baseline.jsonl")],
                              capture_output=True, text=True, timeout=120)
    assert recorded.returncode == 0, recorded.stderr
    status, _printed, summary = _check(base, candidate, tmp_path)
    assert status == 2
    assert "## LeakDiff quickstart check: INCOMPLETE" in summary
    assert "Required coverage is missing: the model input stage was not observed in both runs." in summary
    assert "| `leakdiff compare` exit status | 0 |" in summary, "leakdiff itself passed on the stage it saw"
    assert "| Stages compared | retrieved |" in summary


def test_the_full_report_is_published_only_when_asked(tmp_path):
    base, candidate = _folders(tmp_path, 4)
    _status, _printed, summary = _check(base, candidate, tmp_path)
    assert "### Full report" not in summary and "R02" not in summary and "s-" not in summary
    (tmp_path / "summary.md").unlink()
    _status, _printed, summary = _check(base, candidate, tmp_path, "--publish-report")
    assert "### Full report" in summary and "## LeakDiff: BLOCK" in summary


def test_policy_names_both_stages_and_the_trusted_inputs():
    module = _module()
    assert module.REQUIRED_STAGES == ("retrieved", "model_input")
    assert module.TRUSTED == ("corpus", "labels.json", "questions.json")
    assert module.missing_stages({"stages_compared": ["retrieved"]}) == ["model_input"]
    assert module.missing_stages({"stages_compared": ["retrieved", "model_input"]}) == []


# --- the workflow file -------------------------------------------------------------------------

def _workflow() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _run_block(name: str) -> str:
    """The shell text of one step of the workflow, with the YAML indentation removed."""
    match = re.search(rf"- name: {re.escape(name)}\n(?:.*\n)*?        run: \|\n((?:          .*\n|\n)+)", _workflow())
    assert match, f"the workflow has no step named {name!r} with a run block"
    return "".join(line[10:] if line.strip() else "\n" for line in match.group(1).splitlines(keepends=True))


def test_workflow_runs_on_pull_requests_to_the_quickstart_with_read_only_permissions():
    text = _workflow()
    assert re.search(r'^on:\n  pull_request:\n    paths:\n      - "examples/quickstart/\*\*"\n', text, re.M)
    assert "pull_request_target" not in text, "candidate code must never run with the base repository's token"
    assert re.search(r"^permissions:\n  contents: read\n\n", text, re.M)
    assert text.count("permissions:") == 1
    assert "${{ secrets" not in text and "secrets[" not in text
    assert text.count("persist-credentials: false") == text.count("actions/checkout@") == 2
    assert "ref: ${{ github.event.pull_request.base.sha }}" in text


def test_workflow_uploads_and_posts_nothing_by_default():
    text = _workflow()
    assert "upload-artifact" not in text and "github-script" not in text and "gh pr comment" not in text
    assert 'LEAKDIFF_PUBLISH_REPORT: "false"' in text
    assert "LEAKDIFF_BOOTSTRAP: ${{ vars.LEAKDIFF_QUICKSTART_BOOTSTRAP == 'true' && 'true' || 'false' }}" in text


def test_workflow_names_the_one_line_to_change_and_the_released_version():
    text = _workflow()
    assert text.count("THE ONE LINE TO CHANGE") == 1
    assert f"#   run: python -m pip install leakdiff=={leakdiff.__version__}\n" in text
    assert "        run: python -m pip install ./base\n" in text
    assert "A failing job is not the same as a required check." in text


def test_workflow_records_the_job_conclusion_even_when_the_check_fails():
    text = _workflow()
    step = text[text.index("- name: Record the job conclusion"):]
    assert "if: always()" in step and "JOB_STATUS: ${{ job.status }}" in step
    assert "GitHub job conclusion" in _run_block("Record the job conclusion")


needs_bash = pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                                reason="the workflow step is a bash script; GitHub runs it on Linux")


def _run_step(tmp_path: Path, bootstrap: str = "false", publish: str = "false") -> tuple[int, str, str]:
    """Run the workflow's compare step as GitHub would: bash -e, in a folder holding base/ and candidate/."""
    script = tmp_path / "step.sh"
    script.write_text(_run_block("Compare the candidate with the baseline"), encoding="utf-8")
    summary = tmp_path / "summary.md"
    env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
           "RUNNER_TEMP": str(tmp_path / "runner-temp"), "GITHUB_STEP_SUMMARY": str(summary),
           "LEAKDIFF_BOOTSTRAP": bootstrap, "LEAKDIFF_PUBLISH_REPORT": publish}
    done = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", str(script)], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=300)
    return done.returncode, done.stdout + done.stderr, summary.read_text(encoding="utf-8") if summary.is_file() else ""


def _checkouts(tmp_path: Path, top_k: int | None = None, baseline_on_base: bool = True) -> None:
    candidate = _copy(tmp_path / "candidate" / "examples" / "quickstart")
    if top_k is not None:
        (candidate / "settings.json").write_text(json.dumps({"top_k": top_k}) + "\n", encoding="utf-8")
    if baseline_on_base:
        _copy(tmp_path / "base" / "examples" / "quickstart")
    else:
        (tmp_path / "base").mkdir()


@needs_bash
@pytest.mark.parametrize("top_k, result, code", [(3, "PASS", 0), (4, "BLOCK", 1)])
def test_workflow_step_passes_and_blocks(top_k, result, code, tmp_path):
    _checkouts(tmp_path, top_k)
    status, printed, summary = _run_step(tmp_path)
    assert status == code, printed
    assert f"## LeakDiff quickstart check: {result}" in summary and "### Full report" not in summary


@needs_bash
def test_workflow_step_publishes_the_report_when_switched_on(tmp_path):
    _checkouts(tmp_path, 4)
    status, _printed, summary = _run_step(tmp_path, publish="true")
    assert status == 1 and "### Full report" in summary


@needs_bash
def test_workflow_step_reports_a_corpus_change_as_incomplete(tmp_path):
    _checkouts(tmp_path, 3)
    (tmp_path / "candidate" / "examples" / "quickstart" / "corpus" / "policy" / "returns.md").write_text(
        "Changed.\n", encoding="utf-8")
    status, _printed, summary = _run_step(tmp_path)
    assert status == 2 and "The pull request changes `corpus`." in summary


@needs_bash
def test_missing_baseline_is_incomplete_and_fails_with_bootstrap_off(tmp_path):
    _checkouts(tmp_path, baseline_on_base=False)
    status, printed, summary = _run_step(tmp_path)
    assert status == 2
    assert "## LeakDiff quickstart check: INCOMPLETE" in summary and "never counted as a pass" in summary
    assert "LeakDiff quickstart check: INCOMPLETE" in printed


@needs_bash
def test_missing_baseline_is_not_run_in_words_with_bootstrap_on(tmp_path):
    _checkouts(tmp_path, baseline_on_base=False)
    status, printed, summary = _run_step(tmp_path, bootstrap="true")
    assert status == 0
    assert "## LeakDiff quickstart check: NOT RUN" in summary
    assert "NOT RUN." in summary and "This is not a pass." in summary and "PASS" not in summary
    assert "LeakDiff quickstart check: NOT RUN" in printed


@needs_bash
def test_bootstrap_changes_nothing_once_the_base_has_a_baseline(tmp_path):
    _checkouts(tmp_path, 4)
    status, _printed, summary = _run_step(tmp_path, bootstrap="true")
    assert status == 1 and "## LeakDiff quickstart check: BLOCK" in summary


@needs_bash
def test_a_base_with_the_script_but_no_baseline_counts_as_a_missing_baseline(tmp_path):
    _checkouts(tmp_path, 3)
    (tmp_path / "base" / "examples" / "quickstart" / "baseline.jsonl").unlink()
    status, _printed, summary = _run_step(tmp_path)
    assert status == 2 and "## LeakDiff quickstart check: INCOMPLETE" in summary
