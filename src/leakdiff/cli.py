"""Command line: ``leakdiff compare | validate | export-scout | import-capture | import-trace | source-id | demo``.

Exit codes for ``compare`` and ``validate``: 0 pass, 1 block, 2 invalid or incomplete input.
A report that cannot be written is exit 2 as well: a crash would exit 1, which CI reads as a block.
Errors print a code and a short message that names files, keys or identifiers, never content.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .compare import EXIT_INCOMPLETE, compare
from .errors import InputError
from .labels import load_labels
from .report import build, to_json, to_markdown
from .adapters.scout import read_corpus
from .recorder import read_capture
from .runs import check_against_labels, load_run, write_run


def _system_pairs(pairs: list[str]) -> dict[str, object]:
    out: dict[str, object] = {}
    for pair in pairs or []:
        key, _, value = pair.partition("=")
        if not key or not _:
            raise InputError("argument_invalid", "--system takes key=value")
        out[key] = int(value) if value.isdigit() else value
    return out


def _write_report(path: str, text: str, option: str) -> None:
    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError as err:
        raise InputError("output_invalid", f"the report could not be written to the {option} path; "
                                           "check that its folder exists and that it is not a folder") from err


def cmd_compare(args: argparse.Namespace) -> int:
    if args.unnecessary_margin < 0:
        raise InputError("argument_invalid", "--unnecessary-margin must be a non-negative integer")
    labels = load_labels(args.labels)
    result = compare(load_run(args.baseline, "baseline"), load_run(args.candidate, "candidate"), labels,
                     args.unnecessary_margin)
    report = build(result, fail_on_review=args.fail_on_review)
    # "--json -" prints the JSON report instead of the Markdown one, so a program can read it.
    if args.json == "-":
        sys.stdout.write(to_json(report))
    elif args.json:
        _write_report(args.json, to_json(report), "--json")
    markdown = to_markdown(report)
    if args.markdown:
        _write_report(args.markdown, markdown, "--markdown")
    if not args.quiet and args.json != "-":
        sys.stdout.write(markdown)
    return int(report["exit_code"])


def cmd_validate(args: argparse.Namespace) -> int:
    labels = load_labels(args.labels)
    for number, path in enumerate(args.runs, start=1):
        label = f"run{number}"
        run = load_run(path, label)
        check_against_labels(run, labels, label)
        missing = sorted(set(labels.tasks) - set(run.queries))
        errored = sorted(q for q, obs in run.queries.items() if obs.status == "error")
        print(f"{label}: {len(run.queries)} queries, {len(missing)} missing, {len(errored)} errored; "
              f"stages {json.dumps(run.header['stages'], sort_keys=True)}")
        if missing or errored:
            return EXIT_INCOMPLETE
    print(f"labels: {len(labels.tasks)} tasks, {len(labels.records)} records, sha256 {labels.sha256[:12]}")
    return 0


def cmd_export_scout(args: argparse.Namespace) -> int:
    from .adapters import scout

    labels = load_labels(args.labels)
    stats = scout.export(args.scout_dir, labels, args.corpus, args.out, args.run_id, _system_pairs(args.system))
    print(f"wrote the run file: {stats['ok']} ok, {stats['error']} errored, {stats['missing']} missing")
    return 0


def cmd_import_capture(args: argparse.Namespace) -> int:
    labels = load_labels(args.labels)
    corpus = read_corpus(args.corpus) if args.corpus else None
    recorder = read_capture(args.capture, labels, corpus)
    recorder.write(args.out)
    print(f"wrote a run of {len(recorder.query_ids)} queries; delete the capture once you no longer need it")
    return 0


def cmd_import_trace(args: argparse.Namespace) -> int:
    from .traces import read_trace

    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    if not stages or set(stages) - {"retrieved", "model_input"}:
        raise InputError("argument_invalid", "--stages takes retrieved, model_input or both, separated by a comma")
    labels = load_labels(args.labels)
    corpus = read_corpus(args.corpus) if args.corpus else None
    recorder = read_trace(args.traces, labels, corpus, run_id=args.run_id, system=_system_pairs(args.system),
                          stages=stages, query_id_key=args.query_id_key)
    lines = recorder.query_lines()
    write_run(args.out, recorder.header(), lines)
    errored = sum(1 for line in lines if line.get("status") == "error")
    print(f"wrote a run of {len(lines)} queries, {errored} errored; the traces hold private text, so keep them private")
    return 0


def cmd_stagec_replay(args: argparse.Namespace) -> int:
    from .stagec import replay

    result = replay(args.manifest, args.corpus, args.rows, args.out, args.expected_rows_sha256,
                    args.expected_manifest_sha256)
    Path(args.out, "replay.json").write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    checks = result["row_metric_checks"]
    print(f"rows {result['rows']}, configurations {result['configurations']}, "
          f"rows sha256 matches frozen: {result['rows_sha256_matches_frozen']}, "
          f"manifest sha256 matches frozen: {result['manifest_sha256_matches_frozen']}, "
          f"corpus file hash mismatches: {result['corpus_file_hash_mismatches']}")
    print("row metric checks: " + ", ".join(f"{k} {v}" for k, v in checks.items())
          + f"; mismatches {len(result['row_metric_mismatches'])}")
    # Inputs were verified before scoring (exit 2 on any problem), so 1 here means a metric mismatch.
    return 0 if not result["row_metric_mismatches"] else 1


def cmd_demo(args: argparse.Namespace) -> int:
    from .demo import run_demo

    return run_demo(Path(args.out))


def cmd_source_id(args: argparse.Namespace) -> int:
    """Map source paths to the opaque IDs that runs and reports use. Run it locally, not in CI logs."""
    labels = load_labels(args.labels)
    for path in args.paths:
        print(f"{labels.source_key(path)}\t{path}")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="leakdiff",
        description="Compare baseline and candidate retrieval runs and block a release that exposes "
                    "private records to a role that was not authorised to see them.")
    p.add_argument("--version", action="version", version=f"leakdiff {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    c = sub.add_parser("compare", help="compare a baseline run with a candidate run")
    c.add_argument("baseline")
    c.add_argument("candidate")
    c.add_argument("--labels", required=True)
    c.add_argument("--json", help="write the JSON report here; - prints it instead of the Markdown report")
    c.add_argument("--markdown", help="write the Markdown report here")
    c.add_argument("--unnecessary-margin", type=int, default=0,
                   help="allowed non-negative rise in unnecessary records per query before a review finding (default 0)")
    c.add_argument("--fail-on-review", action="store_true", help="treat review findings as blocking")
    c.add_argument("--quiet", action="store_true", help="don't print the Markdown report")
    c.set_defaults(func=cmd_compare)

    v = sub.add_parser("validate", help="check run files against the labels")
    v.add_argument("runs", nargs="+")
    v.add_argument("--labels", required=True)
    v.set_defaults(func=cmd_validate)

    e = sub.add_parser("export-scout", help="turn saved hermes-scout --json outputs into a run file")
    e.add_argument("--scout-dir", required=True, help="folder with one <query_id>.json per query")
    e.add_argument("--corpus", required=True, help="the folder Scout searched")
    e.add_argument("--labels", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--run-id", required=True)
    e.add_argument("--system", action="append", default=[], help="setting to record, key=value (repeatable)")
    e.set_defaults(func=cmd_export_scout)

    i = sub.add_parser("import-capture", help="turn a private leakdiff.capture/1 file into a run file")
    i.add_argument("capture")
    i.add_argument("--labels", required=True)
    i.add_argument("--corpus", help="the folder the labels point into; needed for span labels and source items")
    i.add_argument("--out", required=True)
    i.set_defaults(func=cmd_import_capture)

    t = sub.add_parser("import-trace", help="turn OpenInference traces in OTLP JSON into a run file")
    t.add_argument("traces", nargs="+", help="OTLP JSON files, such as the OpenTelemetry Collector's file exporter writes")
    t.add_argument("--labels", required=True)
    t.add_argument("--corpus", help="the folder the labels point into; needed for span labels")
    t.add_argument("--out", required=True)
    t.add_argument("--run-id", required=True)
    t.add_argument("--system", action="append", default=[], help="setting to record, key=value (repeatable)")
    t.add_argument("--stages", default="retrieved,model_input",
                   help="stages the traces observe (default retrieved,model_input)")
    t.add_argument("--query-id-key", default="leakdiff_query_id",
                   help="the metadata key that holds the question ID (default leakdiff_query_id)")
    t.set_defaults(func=cmd_import_trace)

    d = sub.add_parser("demo", help="run a small made-up example: one baseline and four candidate changes")
    d.add_argument("--out", default="leakdiff-demo", help="folder for the demo files (default leakdiff-demo)")
    d.set_defaults(func=cmd_demo)

    s = sub.add_parser("source-id", help="show the opaque IDs for source paths (run locally)")
    s.add_argument("paths", nargs="+")
    s.add_argument("--labels", required=True)
    s.set_defaults(func=cmd_source_id)

    # Not listed in the help: it needs study files that are not public.
    r = sub.add_parser("stagec-replay")
    r.add_argument("--manifest", required=True)
    r.add_argument("--corpus", required=True)
    r.add_argument("--rows", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--expected-rows-sha256")
    r.add_argument("--expected-manifest-sha256")
    r.set_defaults(func=cmd_stagec_replay)
    return p


def _tolerate_console_encoding() -> None:
    """Replace characters the console can't encode instead of crashing.

    A Windows pipe or redirect often uses cp1252, and a crash there would exit 1, which reads as BLOCK.
    """
    for stream in (sys.stdout, sys.stderr):
        if getattr(stream, "errors", None) == "strict" and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _tolerate_console_encoding()
    args = parser().parse_args(argv)
    try:
        return int(args.func(args))
    except InputError as err:
        print(f"leakdiff: {err}", file=sys.stderr)
        return EXIT_INCOMPLETE


if __name__ == "__main__":
    raise SystemExit(main())
