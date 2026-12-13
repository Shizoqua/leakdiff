"""Stage C replay (when the frozen files are available) and performance on a large batch of saved runs."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from leakdiff import runs
from leakdiff.compare import EXIT_PASS, compare
from leakdiff.labels import parse_labels
from leakdiff.stagec import replay

try:
    import resource
except ImportError:  # Windows has no resource module
    resource = None


def peak_rss_mb() -> float | None:
    """Peak resident memory of this process in MB, or None where the platform can't report it."""
    if resource is None:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports kilobytes, macOS reports bytes.
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


STAGEC = os.environ.get("LEAKDIFF_STAGEC_DIR")
FROZEN_ROWS_SHA256 = "5e21005ef39d63f8667a7b43865eca22a6542c23c8f1d3530aae880cd6a8aa82"


@pytest.mark.skipif(not STAGEC, reason="set LEAKDIFF_STAGEC_DIR to the private Stage C harness folder")
def test_stagec_replay_reproduces_frozen_rows(tmp_path):
    base = Path(STAGEC)
    rows = next((base / "work/stage_c/results").glob("*/rows.jsonl"))
    result = replay(base / "corpus/v1.manifest.json", base / "corpus/v1", rows, tmp_path, FROZEN_ROWS_SHA256)
    assert result["rows"] == 1344 and result["rows_sha256_matches_frozen"] is True
    assert result["row_metric_mismatches"] == []
    s = result["summaries"]
    assert s["scout_semantic_c1200_k5"]["mean_records_exposed_not_relevant"] == pytest.approx(71 / 24, abs=1e-4)
    assert s["scout_keyword_c1200_k5"]["mean_records_exposed_not_relevant"] == pytest.approx(3.25)
    assert s["grep_cna_k5"]["sufficiency"] == pytest.approx(16 / 18, abs=1e-4)
    assert s["scout_semantic_c1200_k5"]["sufficiency"] == 1.0


def _big_labels(n_tasks: int, n_records: int) -> dict:
    fields = {f"F{r}": {"record": f"R{r}", "match": {"text": f"value-{r}"}} for r in range(n_records)}
    records = {f"R{r}": {"disclosure_sets": [[f"F{r}"]]} for r in range(n_records)}
    evidence = {f"E{t}": {"match": {"text": f"evidence-{t}"}} for t in range(n_tasks)}
    def relevant(t: int) -> str:
        r = t % n_records
        return f"R{r if r % 97 else r + 1}"  # never one of the forbidden records

    tasks = {f"T{t}": {"answerable": True, "role": "agent", "relevant_records": [relevant(t)],
                       "evidence_sets": [[f"E{t}"]]} for t in range(n_tasks)}
    return {"format": "leakdiff.labels/1", "fields": fields, "records": records, "evidence": evidence,
            "roles": {"agent": {"forbidden_records": [f"R{r}" for r in range(0, n_records, 97)]}}, "tasks": tasks}


def _big_run(path: Path, labels, n_tasks: int, n_records: int, seed: int) -> None:
    import random

    rng = random.Random(seed)
    head = runs.header(f"run{seed}", labels, {"retrieved": runs.OBSERVED, "model_input": runs.OBSERVED})
    def lines():
        for t in range(n_tasks):
            stage = {}
            for name in ("retrieved", "model_input"):
                recs = sorted({f"R{rng.randrange(1, n_records)}" for _ in range(20)})
                stage[name] = {"observed": True, "chars": 20 * 900,
                               "items": [{"item_id": f"s-{i:016x}#r{i}", "source_id": f"s-{i:016x}", "rank": i,
                                          "chars": 900} for i in range(1, 21)],
                               "fields": [r.replace("R", "F") for r in recs], "records": recs,
                               "evidence": [f"E{t}"] if rng.random() > 0.01 else []}
            yield runs.query_line(f"T{t}", stage)
    runs.write_run(path, head, lines())


def test_ten_thousand_queries_twenty_items_each(tmp_path):
    n_tasks, n_records = 10_000, 5_000
    raw = _big_labels(n_tasks, n_records)
    labels = parse_labels(raw)
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    _big_run(a, labels, n_tasks, n_records, 1)
    _big_run(b, labels, n_tasks, n_records, 2)
    start = time.perf_counter()
    result = compare(runs.load_run(a), runs.load_run(b), labels)
    report = result.to_dict()
    elapsed = time.perf_counter() - start
    peak_mb = peak_rss_mb()
    (tmp_path / "timing.json").write_text(json.dumps({"seconds": elapsed, "peak_mb": peak_mb}))
    memory = "not measured on this platform" if peak_mb is None else f"{peak_mb:.0f} MB"
    print(f"\n10,000 x 20 compare: {elapsed:.1f} s, peak RSS {memory}, {len(report['findings'])} findings")
    # The hosted Intel Mac runner took 60.4 s and 61.3 s on main, against
    # about 11 s on Linux, so the limit leaves room for slow runners.
    assert elapsed < 120
    # About 700 MB on Linux. macOS counts more of the process as resident: the hosted macOS runner
    # reached 1032 MB on main, so it gets more headroom while the other platforms keep 1 GB.
    limit_mb = 1536 if sys.platform == "darwin" else 1024
    assert peak_mb is None or peak_mb < limit_mb
    assert result.exit_code != EXIT_PASS or report["findings"] == []
