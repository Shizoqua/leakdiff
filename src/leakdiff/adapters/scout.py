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
from ..safety import SETTINGS, fingerprint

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


_TOKEN = re.compile(r"\S+")


def verify_span(source_text: str, lo: int, hi: int, captured: str) -> tuple[int, int] | None:
    """Exact offsets of ``captured`` inside ``source_text[lo:hi]``, or ``None`` if it isn't there.

    Verbatim first. Otherwise the passage must have the same tokens (runs of non-whitespace) in the
    same order: line endings and the amount or kind of whitespace may differ, token boundaries may
    not, so "a refund" never matches "arefund". Only the first and last tokens may be partial, where
    a chunk boundary cut through a word. Anything else gets no span and no span-based credit.
    """
    if not captured.strip():
        return None
    found = source_text.find(captured, lo, hi)
    if found >= 0:
        return found, found + len(captured)
    needle = captured.split()
    tokens = [(m.group(), m.start() + lo, m.end() + lo) for m in _TOKEN.finditer(source_text[lo:hi])]
    n = len(needle)
    for i in range(len(tokens) - n + 1):
        window = tokens[i:i + n]
        if n == 1:
            text, s, _ = window[0]
            at = text.find(needle[0])
            if at >= 0:
                return s + at, s + at + len(needle[0])
            continue
        first, last = window[0], window[-1]
        if not first[0].endswith(needle[0]) or not last[0].startswith(needle[-1]):
            continue
        if any(window[j][0] != needle[j] for j in range(1, n - 1)):
            continue
        return first[2] - len(needle[0]), last[1] + len(needle[-1])
    return None


def result_segments(payload: dict[str, Any], corpus: dict[str, str]) -> list[Segment]:
    """One segment per Scout result. A source span is kept only when the returned text is verified
    against the corpus inside the reported line range; otherwise the segment carries the text alone
    and is recorded as unverified."""
    segments: list[Segment] = []
    cache: dict[str, list[int]] = {}
    for rank, result in enumerate(payload.get("results", []), start=1):
        path = str(result.get("path", "")).replace("\\", "/")
        text = result.get("text")
        text = text if isinstance(text, str) else None
        match = _LINES.match(str(result.get("lines", "")))
        start = end = None
        if match and path in corpus and text is not None:
            offsets = cache.setdefault(path, _line_offsets(corpus[path]))
            first, last = int(match.group(1)), int(match.group(2))
            if 1 <= first <= last <= len(offsets):
                lo = offsets[first - 1]
                hi = offsets[last] if last < len(offsets) else len(corpus[path])
                span = verify_span(corpus[path], lo, hi, text)
                if span is not None:
                    start, end = span
        segments.append(Segment(source=path, start=start, end=end, text=text,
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
        # Scout's own metadata, mapped onto the allowlisted settings. Names become fingerprints;
        # a ranking outside the known values is left out.
        if isinstance(payload.get("model"), str):
            scout_meta.setdefault("embedding_model", fingerprint(payload["model"]))
        if isinstance(payload.get("index_id"), str):
            scout_meta.setdefault("index", fingerprint(payload["index_id"]))
        if payload.get("ranking") in SETTINGS["ranking"][1]:
            scout_meta.setdefault("ranking", payload["ranking"])
        segments = result_segments(payload, corpus)
        stages = {"retrieved": runs.stage_record(segments, labels, corpus),
                  "model_input": runs.stage_record(None, labels, corpus)}
        lines.append(runs.query_line(tid, stages))
        stats["ok"] += 1
    system_info = {"retriever": "hermes-scout", **scout_meta, **(system or {})}
    head = runs.header(run_id, labels, {"retrieved": runs.OBSERVED, "model_input": runs.UNOBSERVED}, system_info)
    runs.write_run(out, head, lines)
    return stats
