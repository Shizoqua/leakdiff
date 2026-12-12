"""The Python interface: compare two run files and get the same report the command line prints.

    from leakdiff import compare_files, headline

    report = compare_files("baseline.jsonl", "candidate.jsonl", "labels.json")
    print(headline(report), report["exit_code"])

The report is the ``leakdiff.report/1`` dictionary that ``leakdiff compare --json`` writes. It holds
identifiers, counts and settings, never record values or retrieved text.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .compare import compare
from .errors import InputError
from .labels import Labels, load_labels
from .report import build
from .runs import load_run


def compare_files(baseline: str | Path, candidate: str | Path, labels: str | Path | Labels, *,
                  unnecessary_margin: int = 0, fail_on_review: bool = False) -> dict[str, Any]:
    """Compare a baseline run with a candidate run. Raises ``InputError`` where the command line exits 2."""
    if unnecessary_margin < 0:
        raise InputError("argument_invalid", "unnecessary_margin must be a non-negative integer")
    lab = labels if isinstance(labels, Labels) else load_labels(labels)
    result = compare(load_run(baseline, "baseline"), load_run(candidate, "candidate"), lab, unnecessary_margin)
    return build(result, fail_on_review=fail_on_review)
