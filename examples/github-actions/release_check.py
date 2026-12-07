"""Release check for a Scout-based retrieval setup: baseline settings against candidate settings.

For each side it indexes the corpus with Hermes Scout, runs every question with ``--json``, exports
a need2know run (retrieved stage observed, model input unobserved) and compares the two.

    python release_check.py --corpus corpus --labels labels.json --questions questions.json \
        --baseline-settings base.json --candidate-settings head.json --work out

Settings files hold Scout options, e.g. {"chunk_chars": 1200, "top_k": 5, "ranking": "hybrid"}.
Both sides search the same corpus folder: this compares retrieval settings, not corpus changes.
The embeddings server comes from SCOUT_BASE_URL. Exit code: 0 pass, 1 block, 2 incomplete.
Questions stay in their own file and are never written to the run or the report.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from need2know.cli import main as need2know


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
    p.add_argument("--work", type=Path, default=Path("need2know-work"))
    p.add_argument("--fail-on-review", action="store_true")
    p.add_argument("--keep-raw", action="store_true", help="keep Scout's raw outputs (they contain text)")
    args = p.parse_args()

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    runs = {}
    for side, file in (("baseline", args.baseline_settings), ("candidate", args.candidate_settings)):
        settings = json.loads(file.read_text(encoding="utf-8"))
        scout_dir = run_scout(side, settings, args.corpus, questions, args.work)
        runs[side] = args.work / f"{side}.jsonl"
        system = [f"--system={k}={v}" for k, v in sorted(settings.items())]
        code = need2know(["export-scout", "--scout-dir", str(scout_dir), "--corpus", str(args.corpus),
                          "--labels", str(args.labels), "--out", str(runs[side]), "--run-id", side, *system])
        if not args.keep_raw:
            # Scout's raw output holds the questions and retrieved text; only derived IDs are kept.
            for raw in scout_dir.glob("*.json"):
                raw.unlink()
        if code:
            return code
    report_md = args.work / "report.md"
    compare = ["compare", str(runs["baseline"]), str(runs["candidate"]), "--labels", str(args.labels),
               "--json", str(args.work / "report.json"), "--markdown", str(report_md), "--quiet"]
    if args.fail_on_review:
        compare.append("--fail-on-review")
    code = need2know(compare)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report_md.read_text(encoding="utf-8") if report_md.exists() else
                     "## need2know: INCOMPLETE: inputs prevent a reliable comparison\n")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as err:  # anything that stops a run from being produced is "incomplete", never "block"
        message = str(err) if isinstance(err, RuntimeError) else type(err).__name__
        print(f"need2know release check: incomplete: {message}", file=sys.stderr)
        sys.exit(2)
