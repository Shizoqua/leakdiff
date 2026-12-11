"""Local matching: turn what a stage held (source spans and, where available, text) into derived IDs.

This runs where the raw content is available (the team's machine or CI runner). Only the derived
identifiers, counts and identity hashes are written to the saved run.

Coverage rule (same as the frozen Stage C definition): a span counts as covered when every
non-whitespace character in it was returned, after merging the returned intervals of each file.
Text matches are normalised (case-folded, whitespace collapsed) and searched within each item.
A loose text match is case-folded and keeps only letters and digits, in the value and in each item.

A text-only item is text with no source at all, such as the request an agent sent to its model. Text
labels match it as above. A span label matches it when the labelled passage, read from the corpus and
normalised the same way, appears inside it. That needs the corpus: without the labelled source, the
item is marked unchecked and the comparison is incomplete.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from .errors import InputError
from .labels import Labels, Match


@dataclass(frozen=True)
class Segment:
    """One unit of a stage: a source span, with its text when the adapter has it.

    ``source`` is ``None`` for a text-only item: text with no source, such as a model request.
    ``truncated`` marks text the host cut short before the recorder saw it.
    """

    source: str | None
    start: int | None = None
    end: int | None = None
    text: str | None = None
    item_id: str = ""
    rank: int | None = None
    truncated: bool = False

    @classmethod
    def of_text(cls, text: str, *, truncated: bool = False, rank: int | None = None, item_id: str = "") -> Segment:
        """A text-only item."""
        return cls(None, text=text, truncated=truncated, rank=rank, item_id=item_id)

    @property
    def has_span(self) -> bool:
        return self.start is not None and self.end is not None

    @property
    def text_only(self) -> bool:
        return self.source is None


def merge_intervals(intervals: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


_WS = re.compile(r"\s+")


def normalise(text: str) -> str:
    return _WS.sub(" ", text).strip().casefold()


def loosen(text: str) -> str:
    """Case-folded, with everything but letters and digits removed."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


class StageContent:
    """Everything one stage held for one query, with the matching helpers."""

    def __init__(self, segments: list[Segment], corpus: dict[str, str] | None):
        self.segments = segments
        self.corpus = corpus or {}
        spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for seg in segments:
            if seg.text_only:
                if seg.has_span or seg.text is None:
                    raise InputError("segment_invalid", "a text-only item needs text and no position")
                continue
            if seg.has_span:
                if seg.source not in self.corpus:
                    raise InputError("corpus_missing", "a returned source is not in the corpus available for matching")
                if not (0 <= seg.start <= seg.end <= len(self.corpus[seg.source])):  # type: ignore[operator]
                    raise InputError("segment_invalid", "a returned segment lies outside its source")
                spans[seg.source].append((seg.start, seg.end))  # type: ignore[arg-type]
        self.merged = {src: merge_intervals(iv) for src, iv in spans.items()}
        self.norm_texts = [normalise(seg.text) for seg in segments if seg.text]
        self._loose_texts: list[str] | None = None
        self.text_only = [normalise(seg.text) for seg in segments if seg.text_only and seg.text]

    def chars(self) -> int:
        span_chars = sum(e - s for iv in self.merged.values() for s, e in iv)
        text_only = sum(len(seg.text or "") for seg in self.segments if not seg.has_span)
        return span_chars + text_only

    def span_covered(self, source: str, start: int, end: int) -> bool:
        text = self.corpus.get(source)
        if text is None or source not in self.merged:
            return False
        if not (0 <= start < end <= len(text)) or not text[start:end].strip():
            return False
        position = start
        for s, e in self.merged[source]:
            if e <= position:
                continue
            if s > position and text[position:min(s, end)].strip():
                return False
            position = max(position, e)
            if position >= end:
                return True
        return not text[position:end].strip()

    def span_in_text(self, source: str, start: int, end: int) -> bool:
        """The labelled passage appears, normalised, inside a text-only item."""
        text = self.corpus.get(source)
        if not self.text_only or text is None or not (0 <= start < end <= len(text)):
            return False
        needle = normalise(text[start:end])
        return bool(needle) and any(needle in hay for hay in self.text_only)

    def covers(self, match: Match) -> bool:
        if match.is_span:
            return (self.span_covered(match.source, match.start, match.end)  # type: ignore[arg-type]
                    or self.span_in_text(match.source, match.start, match.end))  # type: ignore[arg-type]
        if match.loose:
            if self._loose_texts is None:
                self._loose_texts = [loosen(seg.text) for seg in self.segments if seg.text]
            needle = loosen(match.text or "")
            return bool(needle) and any(needle in hay for hay in self._loose_texts)
        needle = normalise(match.text or "")
        return bool(needle) and any(needle in hay for hay in self.norm_texts)


def derive(segments: list[Segment], labels: Labels, corpus: dict[str, str] | None) -> dict[str, object]:
    """Derived IDs for one stage of one query. No values or text in the result."""
    content = StageContent(segments, corpus)
    fields = sorted(fid for fid, m in labels.field_matches.items() if content.covers(m))
    evidence = sorted(eid for eid, m in labels.evidence.items() if content.covers(m))
    records = sorted(labels.exposed_records(set(fields)))
    return {"fields": fields, "records": records, "evidence": evidence, "chars": content.chars()}
