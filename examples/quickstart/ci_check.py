"""The release check that .github/workflows/quickstart-check.yml runs on a pull request.

    python BASE/examples/quickstart/ci_check.py --base BASE/examples/quickstart \
        --candidate PR/examples/quickstart --work WORK --summary SUMMARY.md

BASE is a checkout of the base branch and PR is a checkout of the pull request. This file is run
from BASE, so a pull request cannot change the check that judges it.

Taken from the base branch, never from the pull request:
    baseline.jsonl, labels.json, questions.json, corpus/ and this file, which holds the policy.
Taken from the pull request:
    record_run.py and settings.json. They are the pipeline under test.

The result is one of:
    PASS        exit 0   no blocking finding in the required stages
    BLOCK       exit 1   a policy or evidence regression
    INCOMPLETE  exit 2   no verdict. The reason is printed.

The check always reports a result. It never turns missing coverage, a missing file or a change it
cannot judge into a pass. It reads no secrets, makes no network calls and uploads nothing.

The candidate run is recorded by the pull request's own code. So this check catches a mistake. It
does not stop an author who sets out to hide one. That is what code review is for.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

# The policy. A pull request cannot change it, because this file is read from the base branch.
REQUIRED_STAGES = ("retrieved", "model_input")
TRUSTED = ("corpus", "labels.json", "questions.json")
CANDIDATE_FILES = ("record_run.py", "settings.json")
COMPARE_FLAGS: tuple[str, ...] = ()
TIMEOUT_SECONDS = 300

RESULTS = {0: "PASS", 1: "BLOCK", 2: "INCOMPLETE"}
STAGE_NAMES = {"retrieved": "retrieved", "model_input": "model input"}


def _files(folder: Path) -> dict[str, bytes]:
    if not folder.is_dir():
        return {}
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def changed_trusted_inputs(base: Path, candidate: Path) -> list[str]:
    """Names of the corpus, labels and questions that differ between the base and the pull request."""
    changed = []
    for name in TRUSTED:
        if (base / name).is_dir() or (candidate / name).is_dir():
            if _files(base / name) != _files(candidate / name):
                changed.append(name)
        else:
            ours = (base / name).read_bytes() if (base / name).is_file() else None
            theirs = (candidate / name).read_bytes() if (candidate / name).is_file() else None
            if ours != theirs:
                changed.append(name)
    return changed


def missing_stages(report: dict) -> list[str]:
    """Required stages that were not compared, in the order the policy lists them."""
    return [stage for stage in REQUIRED_STAGES if stage not in report.get("stages_compared", [])]


def check(base: Path, candidate: Path, work: Path) -> tuple[str, int | None, list[str], Path | None]:
    """Return the result, the exit status of `leakdiff compare` if it ran, the reasons and the report."""
    for name in ("baseline.jsonl", *TRUSTED):
        if not (base / name).exists():
            return "INCOMPLETE", None, [f"The base branch has no `{name}`, so there is nothing trusted to compare with."], None

    changed = changed_trusted_inputs(base, candidate)
    if changed:
        names = ", ".join(f"`{name}`" for name in changed)
        return "INCOMPLETE", None, [
            f"The pull request changes {names}.",
            "This check compares one pipeline change against a fixed corpus, fixed labels and fixed questions. "
            "A change to those is outside what it compares, so there is no verdict.",
            "Review such a change by hand, then record a new baseline on the base branch.",
        ], None

    for name in CANDIDATE_FILES:
        if not (candidate / name).is_file():
            return "INCOMPLETE", None, [f"The pull request has no `{name}`, so no candidate run could be recorded."], None

    work.mkdir(parents=True, exist_ok=True)
    run = work / "candidate.jsonl"
    run.unlink(missing_ok=True)
    try:
        recorded = subprocess.run(
            [sys.executable, str(candidate / "record_run.py"), "--out", str(run), "--run-id", "candidate",
             "--data", str(base), "--settings", str(candidate / "settings.json")],
            cwd=work, timeout=TIMEOUT_SECONDS, stdout=subprocess.DEVNULL)
        failed = recorded.returncode != 0
    except (OSError, subprocess.TimeoutExpired):
        failed = True
    if failed or not run.is_file():
        return "INCOMPLETE", None, [
            "The pull request's `record_run.py` did not record a candidate run. "
            "A run that was not recorded is never counted as a clean one."], None

    report_json, report_md = work / "report.json", work / "report.md"
    for path in (report_json, report_md):
        path.unlink(missing_ok=True)
    compared = subprocess.run(
        [sys.executable, "-m", "leakdiff", "compare", str(base / "baseline.jsonl"), str(run),
         "--labels", str(base / "labels.json"), "--json", str(report_json), "--markdown", str(report_md),
         "--quiet", *COMPARE_FLAGS],
        cwd=work, timeout=TIMEOUT_SECONDS, capture_output=True, text=True)
    status = compared.returncode
    if status not in RESULTS:
        return "INCOMPLETE", status, [f"`leakdiff compare` stopped with exit status {status}, which is not a result."], None
    if not report_json.is_file():
        # An input was refused before a report could be written. The message names a kind of
        # problem, never a value or a path.
        message = (compared.stderr.strip().splitlines() or ["no message"])[-1]
        return "INCOMPLETE", status, [f"`leakdiff compare` refused an input: {message}"], None

    report = json.loads(report_json.read_text(encoding="utf-8"))
    result = RESULTS[status]
    reasons = []
    severities = [finding.get("severity") for finding in report.get("findings", [])]
    if result == "BLOCK":
        reasons.append(f"Blocking findings: {severities.count('block')}. The change newly exposes a forbidden "
                       "record, or loses evidence that an answerable question needs.")
    elif result == "INCOMPLETE":
        reasons.append(f"Findings that leave no verdict: {severities.count('incomplete')}. For example, a "
                       "question is missing from the candidate run.")
    unobserved = missing_stages(report)
    if unobserved and result != "INCOMPLETE":
        names = ", ".join(STAGE_NAMES[stage] for stage in unobserved)
        found = "BLOCK" if result == "BLOCK" else "no blocking finding"
        reasons = [f"Required coverage is missing: the {names} stage was not observed in both runs.",
                   f"In the stages that were compared, the result was {found}. That is not a result for the whole check."]
        return "INCOMPLETE", status, reasons, report_md
    if result == "PASS":
        reasons.append("No blocking finding in the stages that were compared.")
    return result, status, reasons, report_md


def summary(result: str, status: int | None, reasons: list[str], report: dict | None, exit_code: int) -> str:
    """The job summary. It holds the result and the reasons, never a report unless that is asked for."""
    compared = ", ".join(STAGE_NAMES[stage] for stage in (report or {}).get("stages_compared", [])) or "none"
    lines = [
        f"## LeakDiff quickstart check: {result}",
        "",
        "| | |",
        "| --- | --- |",
        f"| Result | **{result}** |",
        f"| `leakdiff compare` exit status | {status if status is not None else 'not run'} |",
        f"| This step's exit status | {exit_code} |",
        f"| Stages compared | {compared} |",
        "",
    ]
    lines += [f"- {reason}" for reason in reasons]
    lines += ["",
              "The baseline, labels, questions and corpus come from the base branch. The candidate run is recorded "
              "on this runner by the pull request's `record_run.py` and `settings.json`.",
              "",
              "All data in this example is made up. A pass means no new exposure under the labels, "
              "in the stages that were observed. It does not prove a system is safe.", ""]
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Compare a pull request's quickstart run with the base branch's baseline.")
    p.add_argument("--base", required=True, type=Path, help="examples/quickstart in a checkout of the base branch")
    p.add_argument("--candidate", required=True, type=Path, help="examples/quickstart in a checkout of the pull request")
    p.add_argument("--work", required=True, type=Path, help="an empty folder for the candidate run and the report")
    p.add_argument("--summary", type=Path, help="append the result to this file, for example $GITHUB_STEP_SUMMARY")
    p.add_argument("--publish-report", action="store_true",
                   help="also append the full report to the summary. Off by default: review a report before sharing it")
    args = p.parse_args()

    result, status, reasons, report_md = check(args.base.resolve(), args.candidate.resolve(), args.work.resolve())
    exit_code = {"PASS": 0, "BLOCK": 1, "INCOMPLETE": 2}[result]
    report_json = args.work / "report.json"
    report = json.loads(report_json.read_text(encoding="utf-8")) if report_md and report_json.is_file() else None
    text = summary(result, status, reasons, report, exit_code)
    if args.publish_report and report_md and report_md.is_file():
        text += "\n### Full report\n\n" + report_md.read_text(encoding="utf-8") + "\n"
    if args.summary:
        with args.summary.open("a", encoding="utf-8", newline="\n") as out:
            out.write(text)
    print(f"LeakDiff quickstart check: {result}")
    print(f"leakdiff compare exit status: {status if status is not None else 'not run'}")
    for reason in reasons:
        print(f"  {reason}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
