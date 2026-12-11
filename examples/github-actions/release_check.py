"""Release check for a Scout-based retrieval setup: baseline settings against candidate settings.

For each side it indexes the corpus with Hermes Scout, runs every question with ``--json``, exports
a LeakDiff run (retrieved stage observed, model input unobserved) and compares the two.

    python release_check.py --corpus corpus --labels labels.json --questions questions.json \
        --baseline-settings base.json --candidate-settings head.json --work out

Settings files hold Scout options, e.g. {"chunk_chars": 1200, "top_k": 5, "ranking": "hybrid"}.
The embeddings server comes from SCOUT_BASE_URL. Exit code: 0 pass, 1 block, 2 incomplete.
Questions stay in their own file and are never written to the run or the report.

What it compares, and what it declines. Both sides search the same corpus with the same labels and
the same questions: the check compares retrieval settings, nothing else. In a pull request, pass the
base branch's corpus, labels and questions as --corpus, --labels and --questions, and the pull
request's copies as --candidate-corpus, --candidate-labels and --candidate-questions. If a copy
differs, the check declines the pull request: it reports INCOMPLETE, exit 2, and says why.

What it sees. Hermes Scout shows what was retrieved. It does not show what an application then
sends to a model, so the result of every comparison says "retrieval checked; model input unobserved".

The job summary gets the result and the exit status. The full report is added only with
--publish-report. Review a report before you share it.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from leakdiff.cli import main as leakdiff

COVERAGE = "retrieval checked; model input unobserved"
NOT_COMPARED = "nothing was compared"
RESULTS = {0: "PASS", 1: "BLOCK", 2: "INCOMPLETE"}


def _files(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def changed_inputs(args: argparse.Namespace) -> list[str]:
    """Which of the corpus, the labels and the questions differ in the pull request's copy."""
    changed = []
    if args.candidate_corpus is not None:
        theirs = _files(args.candidate_corpus) if args.candidate_corpus.is_dir() else {}
        if theirs != _files(args.corpus):
            changed.append("corpus")
    for name, ours, theirs in (("labels", args.labels, args.candidate_labels),
                               ("questions", args.questions, args.candidate_questions)):
        if theirs is not None and (not theirs.is_file() or theirs.read_bytes() != ours.read_bytes()):
            changed.append(name)
    return changed


def finish(code: int, reasons: list[str], report_md: Path | None = None, publish: bool = False) -> int:
    """Print the result with what was covered, and write the same to the job summary.

    report_md is the report of a comparison that ran. Without it nothing was compared.
    """
    result = RESULTS.get(code, "INCOMPLETE")
    headline = f"LeakDiff release check: {result} ({COVERAGE if report_md else NOT_COMPARED})"
    print(headline)
    for reason in reasons:
        print(f"  {reason}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        lines = [f"## {headline}", "", f"- `leakdiff compare` exit status: {code if report_md else 'not run'}",
                 f"- This step's exit status: {code}", *[f"- {reason}" for reason in reasons], ""]
        if publish and report_md is not None and report_md.exists():
            lines += ["### Full report", "", report_md.read_text(encoding="utf-8"), ""]
        with open(summary, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines))
    return code


def run_scout(side: str, settings: dict, corpus: Path, questions: dict[str, str], work: Path) -> Path:
    out = work / side / "scout"
    out.mkdir(parents=True, exist_ok=True)
    index = work / side / "index.db"
    base = ["hermes-scout"]
    common = ["--index", str(index), "--chunk-chars", str(settings.get("chunk_chars", 1200))]
    if os.environ.get("SCOUT_BASE_URL"):
        common += ["--base-url", os.environ["SCOUT_BASE_URL"]]
    index_run = subprocess.run(base + ["index", str(corpus)] + common, capture_output=True)
    if index_run.returncode != 0:
        raise RuntimeError(f"hermes-scout index failed for the {side} settings (exit {index_run.returncode})")
    for qid, question in questions.items():
        proc = subprocess.run(
            base + ["search", question, str(corpus), "-k", str(settings.get("top_k", 5)),
                    "--ranking", settings.get("ranking", "hybrid"), "--json"] + common,
            capture_output=True, text=True,
        )
        if proc.returncode == 0:
            (out / f"{qid}.json").write_text(proc.stdout, encoding="utf-8")
        else:
            # An empty file is exported as an errored query, so the comparison reports it as incomplete.
            (out / f"{qid}.json").write_text("", encoding="utf-8")
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--baseline-settings", type=Path, required=True)
    p.add_argument("--candidate-settings", type=Path, required=True)
    p.add_argument("--work", type=Path, default=Path("leakdiff-work"))
    p.add_argument("--fail-on-review", action="store_true")
    p.add_argument("--keep-raw", action="store_true", help="keep Scout's raw outputs (they contain text)")
    p.add_argument("--candidate-corpus", type=Path, help="the pull request's copy of the corpus")
    p.add_argument("--candidate-labels", type=Path, help="the pull request's copy of the labels")
    p.add_argument("--candidate-questions", type=Path, help="the pull request's copy of the questions")
    p.add_argument("--publish-report", action="store_true",
                   help="add the full report to the job summary. Off by default: review a report before sharing it")
    args = p.parse_args()

    changed = changed_inputs(args)
    if changed:
        return finish(2, [
            f"Declined: the pull request changes the {' and the '.join(changed)}.",
            "This check compares retrieval settings on a fixed corpus, fixed labels and fixed questions. "
            "A change to those is outside what it compares, so there is no verdict.",
            "Review such a change by hand, then let the next pull request use it as its base."])
    for name, file in (("baseline", args.baseline_settings), ("candidate", args.candidate_settings)):
        if not file.is_file():
            return finish(2, [f"There are no {name} settings to record a run with, so there is no verdict."])

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    runs = {}
    for side, file in (("baseline", args.baseline_settings), ("candidate", args.candidate_settings)):
        settings = json.loads(file.read_text(encoding="utf-8"))
        scout_dir = run_scout(side, settings, args.corpus, questions, args.work)
        runs[side] = args.work / f"{side}.jsonl"
        system = [f"--system={k}={v}" for k, v in sorted(settings.items())]
        code = leakdiff(["export-scout", "--scout-dir", str(scout_dir), "--corpus", str(args.corpus),
                          "--labels", str(args.labels), "--out", str(runs[side]), "--run-id", side, *system])
        if not args.keep_raw:
            # Scout's raw output holds the questions and retrieved text; only derived IDs are kept.
            for raw in scout_dir.glob("*.json"):
                raw.unlink()
        if code:
            return finish(2, [f"The {side} run could not be exported, so there is no verdict."])
    report_md = args.work / "report.md"
    compare = ["compare", str(runs["baseline"]), str(runs["candidate"]), "--labels", str(args.labels),
               "--json", str(args.work / "report.json"), "--markdown", str(report_md), "--quiet"]
    if args.fail_on_review:
        compare.append("--fail-on-review")
    code = leakdiff(compare)
    if not report_md.exists():
        return finish(2, ["The comparison could not be completed, so there is no verdict."])
    reason = {0: "No blocking finding in the retrieved stage.",
              1: "A forbidden record is newly retrieved, or evidence that an answerable question needs is lost.",
              }.get(code, "The comparison is incomplete, so there is no verdict. The report lists what is missing.")
    return finish(code, [reason, "What an application sends to a model after retrieval was not observed. "
                                 "A pass here says nothing about that stage."], report_md, args.publish_report)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as err:  # anything that stops a run from being produced is "incomplete", never "block"
        message = str(err) if isinstance(err, RuntimeError) else type(err).__name__
        print(f"LeakDiff release check: INCOMPLETE ({NOT_COMPARED}): {message}", file=sys.stderr)
        sys.exit(2)
