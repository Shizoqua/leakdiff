"""Every comparison of the 0.2.0 regression set gives the same report as LeakDiff 0.2.0 gave."""
from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path

import pytest

from leakdiff.compare import compare
from leakdiff.errors import InputError
from leakdiff.labels import load_labels
from leakdiff.report import build, to_markdown
from leakdiff.runs import load_run

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "tests" / "regression_0_2_0"
SETS = {"quickstart": (["examples/quickstart"], "examples/quickstart/labels.json"),
        "first-labels": ([], "examples/first-labels/labels.json"),
        "first-labels-positions": ([], "examples/first-labels/labels-positions.json")}

pytestmark = pytest.mark.skipif(not (ROOT / "examples").is_dir(), reason="examples/ is only in a repository checkout")


def _digest(baseline: Path, candidate: Path, labels, margin: int, fail_on_review: bool) -> str:
    try:
        report = build(compare(load_run(baseline, "baseline"), load_run(candidate, "candidate"), labels, margin),
                       fail_on_review=fail_on_review)
        report.pop("tool_version")
        blob = json.dumps(report, sort_keys=True) + "\n" + to_markdown(report)
    except InputError as err:
        blob = f"error {err.code}: {err}"
    return hashlib.sha256(blob.encode()).hexdigest()


def test_every_comparison_matches_0_2_0():
    expected = json.loads((REG / "expected.json").read_text(encoding="utf-8"))
    seen = {}
    for name, (extra, labels_path) in SETS.items():
        files = sorted([*(REG / name).glob("*.jsonl"), *(p for d in extra for p in (ROOT / d).glob("*.jsonl"))],
                       key=lambda p: p.name)
        labels = load_labels(ROOT / labels_path)
        for b, c in itertools.product(files, files):
            for margin, fail_on_review in ((0, False), (1, True)):
                seen[f"{name}:{b.name}:{c.name}:{margin}:{int(fail_on_review)}"] = _digest(b, c, labels, margin,
                                                                                         fail_on_review)
    assert len(expected) == 354
    assert set(seen) == set(expected)
    changed = sorted(key for key in expected if seen[key] != expected[key])
    assert not changed, f"{len(changed)} results differ from 0.2.0, for example {changed[0]}"
