"""The script behind action.yml: compare a baseline run with a candidate run and report one result.

The action installs LeakDiff from its own copy of this repository, then runs this file with that
Python. The inputs arrive as environment variables, never as text pasted into a shell command:

    LEAKDIFF_BASELINE, LEAKDIFF_CANDIDATE, LEAKDIFF_LABELS     paths to the run files and the labels
    LEAKDIFF_REQUIRE_STAGES     comma-separated stages that both runs must observe, or "none"
    LEAKDIFF_FAIL_ON_REVIEW     "true" treats review findings as blocking
    LEAKDIFF_UNNECESSARY_MARGIN allowed rise in unnecessary records per question
    LEAKDIFF_PUBLISH_REPORT     "true" adds the full report to the job summary
    LEAKDIFF_WORK               the folder for report.json and report.md. Empty means a new folder
                                in RUNNER_TEMP, so two uses in one job do not share reports

The result is one of:
    PASS        exit 0   no blocking finding in the required stages
    BLOCK       exit 1   a policy or evidence regression
    INCOMPLETE  exit 2   no verdict. The reason is printed.

It always reports a result. Missing coverage, a missing file or an input it cannot read is never a
pass. It reads no secrets, makes no network calls and uploads nothing.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

RESULTS = {0: "PASS", 1: "BLOCK", 2: "INCOMPLETE"}
STAGES = ("retrieved", "model_input")
STAGE_NAMES = {"retrieved": "retrieved", "model_input": "model input"}
TIMEOUT_SECONDS = 300


class InputProblem(ValueError):
    """An action input that cannot be used."""


@dataclass
class Settings:
    baseline: Path
    candidate: Path
    labels: Path
    require_stages: tuple[str, ...]
    fail_on_review: bool
    unnecessary_margin: int
    publish_report: bool


def _flag(env: dict[str, str], name: str) -> bool:
    value = env.get(name, "").strip().lower()
    if value in ("", "false", "no", "off", "0"):
        return False
    if value in ("true", "yes", "on", "1"):
        return True
    raise InputProblem(f"`{name}` must be true or false, not `{value}`.")


def read_settings(env: dict[str, str]) -> Settings:
    paths = {}
    for key in ("baseline", "candidate", "labels"):
        value = env.get(f"LEAKDIFF_{key.upper()}", "").strip()
        if not value:
            raise InputProblem(f"The `{key}` input is required.")
        paths[key] = Path(value)
    raw = env.get("LEAKDIFF_REQUIRE_STAGES", "retrieved,model_input").strip().lower().replace(" ", "")
    stages = () if raw == "none" else tuple(s for s in raw.split(",") if s)
    unknown = [s for s in stages if s not in STAGES]
    if unknown or (raw != "none" and not stages):
        raise InputProblem("`require-stages` must name retrieved, model_input or both, separated by commas, "
                           "or be none.")
    try:
        margin = int(env.get("LEAKDIFF_UNNECESSARY_MARGIN", "0").strip() or "0")
    except ValueError:
        raise InputProblem("`unnecessary-margin` must be a whole number.") from None
    if margin < 0:
        raise InputProblem("`unnecessary-margin` must be 0 or more.")
    return Settings(paths["baseline"], paths["candidate"], paths["labels"], stages,
                    _flag(env, "LEAKDIFF_FAIL_ON_REVIEW"), margin, _flag(env, "LEAKDIFF_PUBLISH_REPORT"))


def check(settings: Settings, work: Path) -> tuple[str, int | None, list[str], dict | None]:
    """Return the result, the exit status of `leakdiff compare` if it ran, the reasons and the report."""
    for name in ("baseline", "candidate", "labels"):
        path = getattr(settings, name)
        if not path.is_file():
            return "INCOMPLETE", None, [f"The `{name}` input names `{path.as_posix()}`, which is not a file."], None

    work.mkdir(parents=True, exist_ok=True)
    report_json, report_md = work / "report.json", work / "report.md"
    for path in (report_json, report_md):
        path.unlink(missing_ok=True)
    command = [sys.executable, "-m", "leakdiff", "compare", str(settings.baseline), str(settings.candidate),
               "--labels", str(settings.labels), "--json", str(report_json), "--markdown", str(report_md),
               "--unnecessary-margin", str(settings.unnecessary_margin), "--quiet"]
    if settings.fail_on_review:
        command.append("--fail-on-review")
    try:
        compared = subprocess.run(command, timeout=TIMEOUT_SECONDS, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return "INCOMPLETE", None, ["`leakdiff compare` could not run or did not finish."], None
    status = compared.returncode
    if status not in RESULTS:
        return "INCOMPLETE", status, [f"`leakdiff compare` stopped with exit status {status}, which is not a result."], None
    if not report_json.is_file():
        # An input was refused before a report could be written. The message names a kind of
        # problem, never a value.
        message = (compared.stderr.strip().splitlines() or ["no message"])[-1]
        return "INCOMPLETE", status, [f"`leakdiff compare` refused an input: {message}"], None

    report = json.loads(report_json.read_text(encoding="utf-8"))
    result = RESULTS[status]
    severities = [finding.get("severity") for finding in report.get("findings", [])]
    reasons = []
    if result == "BLOCK":
        reasons.append(f"Blocking findings: {severities.count('block')}. The candidate newly exposes a forbidden "
                       "record, or loses evidence that an answerable question needs.")
    elif result == "INCOMPLETE":
        reasons.append(f"Findings that leave no verdict: {severities.count('incomplete')}. For example, a "
                       "question is missing from the candidate run.")
    unobserved = [s for s in settings.require_stages if s not in report.get("stages_compared", [])]
    if unobserved and result != "INCOMPLETE":
        names = ", ".join(STAGE_NAMES[s] for s in unobserved)
        found = "BLOCK" if result == "BLOCK" else "no blocking finding"
        return "INCOMPLETE", status, [
            f"Required coverage is missing: the {names} stage was not observed in both runs.",
            f"In the stages that were compared, the result was {found}. That is not a result for the whole check.",
        ], report
    if result == "PASS":
        reasons.append("No blocking finding in the stages that were compared.")
    return result, status, reasons, report


def summary(result: str, status: int | None, reasons: list[str], report: dict | None, exit_code: int,
            settings: Settings | None) -> str:
    """The job summary: the result and the reasons. The full report only when it is asked for."""
    from leakdiff import headline

    compared = ", ".join(STAGE_NAMES[s] for s in (report or {}).get("stages_compared", [])) or "none"
    required = ", ".join(STAGE_NAMES[s] for s in settings.require_stages) if settings else "not read"
    lines = [
        f"## LeakDiff: {result}",
        "",
        "| | |",
        "| --- | --- |",
        f"| Result | **{result}** |",
        f"| `leakdiff compare` said | {headline(report) if report is not None else 'no report'} |",
        f"| `leakdiff compare` exit status | {status if status is not None else 'not run'} |",
        f"| This step's exit status | {exit_code} |",
        f"| Stages compared | {compared} |",
        f"| Stages required | {required or 'none'} |",
        "",
    ]
    lines += [f"- {reason}" for reason in reasons]
    lines += ["", "A pass means no new exposure under the labels, in the stages that were observed. "
              "It does not prove a system is safe.", "", ""]
    return "\n".join(lines)


def main(env: dict[str, str] | None = None) -> int:
    env = dict(os.environ if env is None else env)
    if env.get("LEAKDIFF_WORK"):
        work = Path(env["LEAKDIFF_WORK"])
    else:
        work = Path(tempfile.mkdtemp(prefix="leakdiff-", dir=env.get("RUNNER_TEMP") or None))
    settings = None
    try:
        settings = read_settings(env)
        result, status, reasons, report = check(settings, work)
    except InputProblem as err:
        result, status, reasons, report = "INCOMPLETE", None, [str(err)], None
    exit_code = {"PASS": 0, "BLOCK": 1, "INCOMPLETE": 2}[result]
    text = summary(result, status, reasons, report, exit_code, settings)
    report_md = work / "report.md"
    if settings and settings.publish_report and report is not None and report_md.is_file():
        text += "\n### Full report\n\n" + report_md.read_text(encoding="utf-8") + "\n"
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8", newline="\n") as out:
            out.write(text)
    if env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8", newline="\n") as out:
            out.write(f"result={result}\nexit-code={exit_code}\n")
            out.write(f"compare-exit-code={status if status is not None else ''}\n")
            if report is not None:
                out.write(f"report-json={(work / 'report.json').as_posix()}\n")
                out.write(f"report-markdown={report_md.as_posix()}\n")
    print(f"LeakDiff: {result}")
    print(f"leakdiff compare exit status: {status if status is not None else 'not run'}")
    for reason in reasons:
        print(f"  {reason}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
