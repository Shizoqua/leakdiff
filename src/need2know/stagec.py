"""Replay of the frozen Stage C study (development material, not a test set).

Converts the frozen manifest into need2know labels (span matches only, so the labels file holds no
values), converts each frozen configuration's result rows into a run file, re-derives every row's
measures with need2know's own matching, and checks them against the frozen row metrics.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import LABELS_FORMAT, runs
from .compare import summarise
from .hashing import canonical_sha256
from .labels import parse_labels
from .occurrence import Segment


def manifest_to_labels(manifest: dict[str, Any]) -> dict[str, Any]:
    fields = {fd["field_id"]: {"record": fd["record_id"],
                               "match": {"source": fd["path"], "start": fd["start"], "end": fd["end"]}}
              for fd in manifest["fields"]}
    records = {r["record_id"]: {"disclosure_sets": r["disclosure_sets"]} for r in manifest["records"]}
    evidence: dict[str, Any] = {}
    tasks: dict[str, Any] = {}
    for t in manifest["tasks"]:
        esets = []
        for i, sset in enumerate(t.get("sufficient_sets") or [], start=1):
            ids = []
            for j, sp in enumerate(sset, start=1):
                eid = f"E:{t['task_id']}:{i}:{j}"
                evidence[eid] = {"match": {"source": sp["path"], "start": sp["start"], "end": sp["end"]}}
                ids.append(eid)
            esets.append(ids)
        tasks[t["task_id"]] = {"answerable": bool(t["answerable"]), "role": "default",
                               "relevant_records": t.get("relevant_records", []),
                               "necessary_fields": t.get("necessary_fields", []),
                               "evidence_sets": esets, "category": t.get("category")}
    return {"format": LABELS_FORMAT, "source": "rxh-corpus-1 frozen manifest", "fields": fields,
            "records": records, "evidence": evidence, "roles": {"default": {"forbidden_records": []}},
            "tasks": tasks}


def _config_key(row: dict[str, Any]) -> str:
    chunk = row["chunk"] if row["chunk"] is not None else "na"
    return f"{row['arm']}_c{chunk}_{row['regime']}{row['setting']}"


def replay(manifest_path: str | Path, corpus_root: str | Path, rows_path: str | Path, out_dir: str | Path,
           expected_rows_sha256: str | None = None, expected_manifest_sha256: str | None = None) -> dict[str, Any]:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    manifest_sha = canonical_sha256(manifest)
    corpus_mismatches = sum(
        1 for f in manifest["files"]
        if hashlib.sha256((Path(corpus_root) / f["path"]).read_bytes()).hexdigest() != f["sha256"])
    rows_bytes = Path(rows_path).read_bytes()
    rows_sha = hashlib.sha256(rows_bytes).hexdigest()
    rows = [json.loads(line) for line in rows_bytes.decode("utf-8").splitlines() if line.strip()]
    corpus = {f["path"]: (Path(corpus_root) / f["path"]).read_text(encoding="utf-8", errors="replace")
              for f in manifest["files"]}
    labels_raw = manifest_to_labels(manifest)
    labels = parse_labels(labels_raw)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "labels.json").write_text(json.dumps(labels_raw, indent=1, sort_keys=True), encoding="utf-8")

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[_config_key(row)].append(row)

    mismatches: list[dict[str, Any]] = []
    checked = {"suff": 0, "record_exposed": 0, "field_exposed": 0, "volume_chars": 0}
    configs: dict[str, Any] = {}
    for key, group in sorted(groups.items()):
        lines = []
        for row in group:
            segments = [Segment(source=p, start=s, end=e, item_id=f"{p}#{lines_}", rank=i)
                        for i, (p, s, e, lines_) in enumerate(row["segments"], start=1)]
            stage = runs.stage_record(segments, labels, corpus)
            task = labels.tasks[row["task_id"]]
            ours = {
                "suff": (int(labels.sufficient(task, set(stage["evidence"]))) if task.answerable else None),
                "record_exposed": sorted(set(stage["records"]) - task.relevant_records),
                "field_exposed": sorted(set(stage["fields"]) - task.necessary_fields),
                "volume_chars": stage["chars"],
            }
            for metric in checked:
                checked[metric] += 1
                if ours[metric] != row["metrics"][metric]:
                    mismatches.append({"config": key, "task_id": row["task_id"], "metric": metric})
            lines.append(runs.query_line(row["task_id"], {"retrieved": stage, "model_input": {"observed": False}}))
        head = runs.header(f"stagec-{key}", labels, {"retrieved": runs.OBSERVED, "model_input": runs.UNOBSERVED},
                           {"retriever": group[0]["arm"], "chunk_chars": group[0]["chunk"],
                            "regime": group[0]["regime"], "setting": group[0]["setting"],
                            "source": "stagec-frozen-v1"})
        path = out / f"{key}.jsonl"
        runs.write_run(path, head, lines)
        configs[key] = summarise(runs.load_run(path), labels, "retrieved")
    return {
        "rows": len(rows),
        "rows_sha256": rows_sha,
        "rows_sha256_matches_frozen": (rows_sha == expected_rows_sha256) if expected_rows_sha256 else None,
        "manifest_sha256": manifest_sha,
        "manifest_sha256_matches_frozen": (manifest_sha == expected_manifest_sha256) if expected_manifest_sha256 else None,
        "corpus_file_hash_mismatches": corpus_mismatches,
        "labels_sha256": labels.sha256,
        "configurations": len(configs),
        "row_metric_checks": checked,
        "row_metric_mismatches": mismatches,
        "summaries": configs,
    }
