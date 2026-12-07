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
from .errors import InputError
from .labels import parse_labels
from .safety import SETTINGS, is_path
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


def _fail(code: str, message: str) -> InputError:
    return InputError(code, message)


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


_ROW_KEYS = ("task_id", "arm", "chunk", "regime", "setting", "segments", "metrics")
_METRIC_KEYS = ("suff", "record_exposed", "field_exposed", "volume_chars")


def _row_problem(row: Any, task_ids: set[Any]) -> str | None:
    """What is wrong with one rows line, named by field only, or ``None``. Every value a run header
    will record is checked against the settings allowlist here, before any output exists."""
    if not isinstance(row, dict):
        return "not an object"
    missing = [k for k in _ROW_KEYS if k not in row]
    if missing:
        return "missing required field(s) " + ", ".join(missing)
    for key in ("task_id", "arm", "regime"):
        if not isinstance(row[key], str):
            return f"{key} must be a string"
    if row["task_id"] not in task_ids:
        return "task_id is not a task in the manifest"
    if row["arm"] not in SETTINGS["retriever"][1]:
        return "arm is not a known retriever"
    if row["regime"] not in SETTINGS["regime"][1]:
        return "regime must be k or budget"
    chunk = row["chunk"]
    if chunk is not None and not (_int(chunk) and 1 <= chunk <= SETTINGS["chunk_chars"][1][1]):
        return "chunk must be a positive integer or null"
    if not (_int(row["setting"]) and 0 <= row["setting"] <= SETTINGS["setting"][1][1]):
        return "setting must be a non-negative integer"
    if not isinstance(row["segments"], list):
        return "segments must be a list"
    metrics = row["metrics"]
    if not isinstance(metrics, dict) or any(k not in metrics for k in _METRIC_KEYS):
        return "metrics is missing required field(s)"
    if not (metrics["suff"] is None or metrics["suff"] in (0, 1)) or isinstance(metrics["suff"], bool):
        return "metrics.suff must be 0, 1 or null"
    for key in ("record_exposed", "field_exposed"):
        if not isinstance(metrics[key], list) or not all(isinstance(v, str) for v in metrics[key]):
            return f"metrics.{key} must be a list of identifiers"
    if not (_int(metrics["volume_chars"]) and metrics["volume_chars"] >= 0):
        return "metrics.volume_chars must be a non-negative integer"
    return None


def _span_ok(sp: Any, corpus: dict[str, str]) -> bool:
    return (isinstance(sp, dict) and isinstance(sp.get("path"), str) and sp["path"] in corpus
            and _int(sp.get("start")) and _int(sp.get("end")) and 0 <= sp["start"] < sp["end"] <= len(corpus[sp["path"]]))


def _str_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _check_manifest_entries(manifest: dict[str, Any], corpus: dict[str, str]) -> None:
    """Check the kind of every manifest value the replay reads, so a malformed manifest exits 2."""
    for fd in manifest["fields"]:
        if not (_span_ok(fd, corpus) and isinstance(fd.get("field_id"), str) and isinstance(fd.get("record_id"), str)):
            raise _fail("replay_input_invalid", "a manifest field has a bad identifier, source or offsets")
    for rd in manifest["records"]:
        if not (isinstance(rd, dict) and isinstance(rd.get("record_id"), str)
                and isinstance(rd.get("disclosure_sets"), list) and rd["disclosure_sets"]
                and all(_str_list(d) and d for d in rd["disclosure_sets"])):
            raise _fail("replay_input_invalid", "a manifest record has a bad identifier or disclosure sets")
    for td in manifest["tasks"]:
        ok = isinstance(td, dict) and isinstance(td.get("task_id"), str) and isinstance(td.get("answerable"), bool)
        ok = ok and all(_str_list(td.get(k, [])) for k in ("relevant_records", "necessary_fields"))
        if not ok:
            raise _fail("replay_input_invalid", "a manifest task has a bad identifier, flag or record list")
        # Omitted or null means no sufficient sets. Otherwise a list of non-empty span lists: an empty set
        # would be satisfied by any retrieval, including none, and false is not a list.
        ssets = td.get("sufficient_sets")
        ssets = [] if ssets is None else ssets
        if not (isinstance(ssets, list) and all(isinstance(s, list) and s and all(_span_ok(sp, corpus) for sp in s)
                                                for s in ssets)):
            raise _fail("replay_input_invalid",
                        "a manifest task's sufficient_sets must be null or a list of non-empty lists of corpus spans")


def verify_inputs(manifest_path: str | Path, corpus_root: str | Path, rows_path: str | Path,
                  expected_rows_sha256: str | None = None,
                  expected_manifest_sha256: str | None = None) -> tuple[dict[str, Any], dict[str, str], list[dict[str, Any]], str, str]:
    """Check every replay input before anything is scored or written.

    Missing, unreadable or malformed inputs and digest mismatches raise ``InputError`` (exit 2).
    Diagnostics name the input and count problems; they don't print paths or content.
    """
    manifest_path, corpus_root, rows_path = Path(manifest_path), Path(corpus_root), Path(rows_path)
    if not manifest_path.is_file():
        raise _fail("replay_input_missing", "the manifest file was not found")
    if not corpus_root.is_dir():
        raise _fail("replay_input_missing", "the corpus folder was not found")
    if not rows_path.is_file():
        raise _fail("replay_input_missing", "the rows file was not found")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise _fail("replay_input_invalid", "the manifest is not readable JSON") from None
    if not isinstance(manifest, dict) or manifest.get("schema") != "rxh-corpus-1" or \
            not all(isinstance(manifest.get(k), list) for k in ("files", "fields", "records", "tasks")):
        raise _fail("replay_input_invalid", "the manifest is not an rxh-corpus-1 manifest")
    manifest_sha = canonical_sha256(manifest)
    if expected_manifest_sha256 and manifest_sha != expected_manifest_sha256:
        raise _fail("replay_digest_mismatch", "the manifest differs from the supplied frozen digest")
    files = manifest["files"]
    if not all(isinstance(f, dict) and is_path(f.get("path")) and isinstance(f.get("sha256"), str) for f in files):
        raise _fail("replay_input_invalid", "the manifest's file list is malformed")
    missing = [f for f in files if not (corpus_root / f["path"]).is_file()]
    if missing:
        raise _fail("replay_input_missing", f"{len(missing)} corpus file(s) listed in the manifest are missing")
    changed = sum(1 for f in files if hashlib.sha256((corpus_root / f["path"]).read_bytes()).hexdigest() != f["sha256"])
    if changed:
        raise _fail("replay_digest_mismatch", f"{changed} corpus file(s) differ from the manifest's digests")
    corpus = {f["path"]: (corpus_root / f["path"]).read_text(encoding="utf-8", errors="replace") for f in files}
    _check_manifest_entries(manifest, corpus)
    task_ids = {t["task_id"] for t in manifest["tasks"]}
    rows_bytes = rows_path.read_bytes()
    rows_sha = hashlib.sha256(rows_bytes).hexdigest()
    if expected_rows_sha256 and rows_sha != expected_rows_sha256:
        raise _fail("replay_digest_mismatch", "the rows file differs from the supplied frozen digest")
    try:
        text = rows_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise _fail("replay_input_invalid", "the rows file is not UTF-8") from None
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise _fail("replay_input_invalid", f"rows line {number} is not valid JSON") from None
        problem = _row_problem(row, task_ids)
        if problem:
            raise _fail("replay_input_invalid", f"rows line {number}: {problem}")
        for seg in row["segments"]:
            if not (isinstance(seg, list) and len(seg) == 4 and isinstance(seg[0], str) and seg[0] in corpus
                    and _int(seg[1]) and _int(seg[2]) and isinstance(seg[3], str)
                    and 0 <= seg[1] <= seg[2] <= len(corpus[seg[0]])):
                raise _fail("replay_input_invalid", f"rows line {number} has a segment outside the corpus")
        rows.append(row)
    if not rows:
        raise _fail("replay_input_invalid", "the rows file holds no rows")
    return manifest, corpus, rows, rows_sha, manifest_sha


def replay(manifest_path: str | Path, corpus_root: str | Path, rows_path: str | Path, out_dir: str | Path,
           expected_rows_sha256: str | None = None, expected_manifest_sha256: str | None = None) -> dict[str, Any]:
    manifest, corpus, rows, rows_sha, manifest_sha = verify_inputs(
        manifest_path, corpus_root, rows_path, expected_rows_sha256, expected_manifest_sha256)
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
        "corpus_file_hash_mismatches": 0,
        "labels_sha256": labels.sha256,
        "configurations": len(configs),
        "row_metric_checks": checked,
        "row_metric_mismatches": mismatches,
        "summaries": configs,
    }
