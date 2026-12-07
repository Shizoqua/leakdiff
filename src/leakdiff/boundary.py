"""A mock model boundary: records the final context a model would receive.

Real applications build the model input from retrieved items: they drop some (a role filter, a
deny list) and truncate to a budget. ``ContextBuilder`` imitates that step and ``BoundaryRecorder``
stands where the model call would be, keeping exactly what crossed it. Together they give a run a
real *model_input* stage instead of an assumed one.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .occurrence import Segment


@dataclass(frozen=True)
class ContextPolicy:
    deny_sources: frozenset[str] = frozenset()
    char_budget: int | None = None


def build_context(retrieved: list[Segment], policy: ContextPolicy) -> list[Segment]:
    """Filter, then truncate in rank order. A partly kept item is cut at the budget."""
    final: list[Segment] = []
    used = 0
    ordered = sorted(retrieved, key=lambda s: (s.rank if s.rank is not None else 0))
    for seg in ordered:
        if seg.source in policy.deny_sources:
            continue
        length = (seg.end - seg.start) if seg.has_span else len(seg.text or "")  # type: ignore[operator]
        if policy.char_budget is not None and used + length > policy.char_budget:
            keep = policy.char_budget - used
            if keep > 0:
                final.append(replace(
                    seg,
                    end=(seg.start + keep) if seg.has_span else None,  # type: ignore[operator]
                    text=seg.text[:keep] if seg.text is not None else None,
                    item_id=f"{seg.item_id}~cut{keep}",
                ))
            break
        final.append(seg)
        used += length
    return final


@dataclass
class BoundaryRecorder:
    """Stands in for the model call and keeps what it was given, per query."""

    received: dict[str, list[Segment]] = field(default_factory=dict)

    def send(self, query_id: str, context: list[Segment]) -> str:
        self.received[query_id] = list(context)
        return ""  # no model is called; generation is out of scope for this release
