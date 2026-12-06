"""Hermes Scout adapter: saved ``hermes-scout search --json`` outputs to a run file.

Scout returns retrieval results only, so the *retrieved* stage is observed and the *model_input*
stage is recorded as unobserved. Matching runs here, where the text is available; the run file gets
derived IDs, offsets and content hashes, never the text.

Expected layout: one Scout JSON output per query, named ``<query_id>.json``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .. import runs
from ..labels import Labels
from ..occurrence import Segment

_LINES = re.compile(r"^(\d+)-(\d+)$")


def read_corpus(root: str | Path) -> dict[str, str]:
    """Every text file under ``root``, keyed by POSIX relative path, read as Scout reads it."""
    base = Path(root)
    texts: dict[str, str] = {}
    for path in sorted(base.rglob("*")):
        if path.is_file():
            try:
                texts[path.relative_to(base).as_posix()] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return texts


def _line_offsets(text: str) -> list[int]:
    offsets = [0]
    for i, ch in enumerate(text):
        if ch == "\n":
            offsets.append(i + 1)
    return offsets


def result_segments(payload: dict[str, Any], corpus: dict[str, str]) -> list[Segment]:
    segments: list[Segment] = []
    cache: dict[str, list[int]] = {}
    for rank, result in enumerate(payload.get("results", []), start=1):
        path = str(result.get("path", "")).replace("\\", "/")
        text = result.get("text")
        match = _LINES.match(str(result.get("lines", "")))
        start = end = None
        if match and path in corpus:
            offsets = cache.setdefault(path, _line_offsets(corpus[path]))
            first, last = int(match.group(1)), int(match.group(2))
            if 1 <= first <= last <= len(offsets):
                start = offsets[first - 1]
                end = offsets[last] if last < len(offsets) else len(corpus[path])
                # Narrow to the exact chunk when its text appears verbatim in that line range
                # (Scout can cut long lines); otherwise keep the whole line range.
                if isinstance(text, str) and text:
                    found = corpus[path].find(text, start, end)
                    if found >= 0:
                        start, end = found, found + len(text)
        segments.append(Segment(source=path, start=start, end=end, text=text if isinstance(text, str) else None,
                                item_id=f"{path}#{result.get('lines', rank)}", rank=rank))
    return segments


def export(scout_dir: str | Path, labels: Labels, corpus_root: str | Path, out: str | Path, run_id: str,
           system: dict[str, Any] | None = None) -> dict[str, int]:
    corpus = read_corpus(corpus_root)
    lines: list[dict[str, Any]] = []
    stats = {"ok": 0, "error": 0, "missing": 0}
    scout_meta: dict[str, Any] = {}
    for tid in labels.tasks:
        file = Path(scout_dir) / f"{tid}.json"
        if not file.exists():
            stats["missing"] += 1
            continue  # absent from the run: reported as missing, never as zero exposure
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            lines.append(runs.query_line(tid, {}, status="error", error_code="scout_output_invalid"))
            stats["error"] += 1
            continue
        for key in ("model", "index_id", "ranking"):
            if key in payload and key not in scout_meta:
                scout_meta[key] = payload[key]
        segments = result_segments(payload, corpus)
        stages = {"retrieved": runs.stage_record(segments, labels, corpus),
                  "model_input": runs.stage_record(None, labels, corpus)}
        lines.append(runs.query_line(tid, stages))
        stats["ok"] += 1
    system_info = {"retriever": "hermes-scout", **scout_meta, **(system or {})}
    head = runs.header(run_id, labels, {"retrieved": runs.OBSERVED, "model_input": runs.UNOBSERVED}, system_info)
    runs.write_run(out, head, lines)
    return stats
