"""Baseline versus candidate, query by query, for each stage observed in both runs.

Outcomes:
  0  comparison completed, no blocking finding (review findings are advisory by default)
  1  a blocking policy or evidence regression
  2  invalid or incomplete inputs that prevent a reliable comparison
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import REPORT_FORMAT, STAGES, __version__
from .labels import Labels, Task
from .runs import OBSERVED, QueryObs, Run, StageObs, check_against_labels

EXIT_PASS, EXIT_BLOCK, EXIT_INCOMPLETE = 0, 1, 2

BLOCK, REVIEW, KNOWN, INFO, INCOMPLETE = "block", "review", "known", "info", "incomplete"

_SAFE_CODE = re.compile(r"^[a-z0-9_.-]{1,40}$")


@dataclass
class Finding:
    kind: str
    severity: str
    query_id: str
    stage: str | None = None
    records: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "severity": self.severity, "query_id": self.query_id}
        if self.stage:
            out["stage"] = self.stage
        for key in ("records", "fields", "sources"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.detail:
            out["detail"] = self.detail
        return out


@dataclass
class StageMeasures:
    """Per-stage measures of one query, in the frozen Stage C sense where they overlap."""

    forbidden: frozenset[str]
    unnecessary: frozenset[str]  # exposed, not relevant to the task, not forbidden
    exposed_not_relevant: frozenset[str]  # Stage C "record_exposed"
    unnecessary_fields: frozenset[str]  # Stage C "field_exposed"
    sufficient: bool | None  # None for no-answer tasks
    chars: int


def measure(stage: StageObs, task: Task, labels: Labels, role: str | None) -> StageMeasures:
    forbidden_set = labels.forbidden_for(task, role)
    exposed = set(stage.records)
    not_relevant = frozenset(exposed - task.relevant_records)
    # Forbidden wins over relevant: a role that must never see a record doesn't get it because the
    # task would have used it (possible when a run overrides the task's role).
    forbidden = frozenset(exposed & forbidden_set)
    return StageMeasures(
        forbidden=forbidden,
        unnecessary=frozenset(not_relevant - forbidden),
        exposed_not_relevant=not_relevant,
        unnecessary_fields=frozenset(set(stage.fields) - task.necessary_fields),
        sufficient=labels.sufficient(task, set(stage.evidence)) if task.answerable else None,
        chars=stage.chars,
    )


def _sources_for(stage: StageObs, records: set[str], labels: Labels) -> list[str]:
    """Sources in this stage that hold fields of the given records (identifiers only)."""
    wanted = {labels.source_key(m.source) for fid, m in labels.field_matches.items()  # type: ignore[arg-type]
              if labels.fields[fid]["record"] in records and m.is_span}
    held = {str(item.get("source_id")) for item in stage.items}
    return sorted(held & wanted) if wanted else []


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def summarise(run: Run, labels: Labels, stage: str) -> dict[str, Any]:
    """Run-level measures for one stage, with their denominators."""
    exposed, unnecessary, forbidden, fields, chars, suff = [], [], [], [], [], []
    observed = 0
    for tid, task in labels.tasks.items():
        q = run.queries.get(tid)
        if q is None or q.status != "ok" or not q.stages[stage].observed:
            continue
        observed += 1
        m = measure(q.stages[stage], task, labels, q.role)
        exposed.append(len(m.exposed_not_relevant))
        unnecessary.append(len(m.unnecessary))
        forbidden.append(len(m.forbidden))
        fields.append(len(m.unnecessary_fields))
        chars.append(m.chars)
        if m.sufficient is not None:
            suff.append(1.0 if m.sufficient else 0.0)
    return {
        "queries_observed": observed,
        "queries_in_labels": len(labels.tasks),
        "answerable_observed": len(suff),
        "mean_records_exposed_not_relevant": _mean(exposed),
        "mean_unnecessary_records": _mean(unnecessary),
        "mean_forbidden_records": _mean(forbidden),
        "mean_unnecessary_fields": _mean(fields),
        "mean_chars": _mean(chars),
        "sufficiency": _mean(suff),
        "sufficient_tasks": int(sum(suff)),
    }


def _status_of(q: QueryObs | None) -> str:
    if q is None:
        return "missing"
    return "error" if q.status == "error" else "ok"


@dataclass
class Comparison:
    baseline: Run
    candidate: Run
    labels: Labels
    findings: list[Finding]
    stages_compared: list[str]
    stage_notes: dict[str, str]
    unnecessary_margin: int
    text_stages: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return self.exit_code_with(fail_on_review=False)

    def exit_code_with(self, fail_on_review: bool) -> int:
        severities = {f.severity for f in self.findings}
        if INCOMPLETE in severities:
            return EXIT_INCOMPLETE
        if BLOCK in severities or (fail_on_review and REVIEW in severities):
            return EXIT_BLOCK
        return EXIT_PASS

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.findings:
            out[f.kind] = out.get(f.kind, 0) + 1
        return dict(sorted(out.items()))

    def to_dict(self, fail_on_review: bool = False) -> dict[str, Any]:
        code = self.exit_code_with(fail_on_review)
        return {
            "format": REPORT_FORMAT,
            "tool_version": __version__,
            "outcome": {EXIT_PASS: "pass", EXIT_BLOCK: "block", EXIT_INCOMPLETE: "incomplete"}[code],
            "exit_code": code,
            "review_is_blocking": fail_on_review,
            "labels_sha256": self.labels.sha256,
            "baseline": {"run_id": self.baseline.run_id, "system": self.baseline.header.get("system", {})},
            "candidate": {"run_id": self.candidate.run_id, "system": self.candidate.header.get("system", {})},
            "settings_changed": settings_changed(self.baseline, self.candidate),
            "stages_compared": self.stages_compared,
            "stage_notes": self.stage_notes,
            **({"stages_matched_by_text": self.text_stages} if self.text_stages else {}),
            "unnecessary_margin": self.unnecessary_margin,
            "summary": {
                stage: {"baseline": summarise(self.baseline, self.labels, stage),
                        "candidate": summarise(self.candidate, self.labels, stage)}
                for stage in self.stages_compared
            },
            "finding_counts": self.counts(),
            "findings": [f.as_dict() for f in self.findings],
        }


def settings_changed(baseline: Run, candidate: Run) -> dict[str, list[Any]]:
    b, c = baseline.header.get("system", {}), candidate.header.get("system", {})
    keys = sorted(set(b) | set(c))
    return {k: [b.get(k), c.get(k)] for k in keys if b.get(k) != c.get(k)}


def compare(baseline: Run, candidate: Run, labels: Labels, unnecessary_margin: int = 0) -> Comparison:
    findings: list[Finding] = []
    notes: dict[str, str] = {}
    for run, side in ((baseline, "baseline"), (candidate, "candidate")):
        check_against_labels(run, labels, side)
    compared: list[str] = []
    for stage in STAGES:
        b_obs = baseline.stage_declared(stage) == OBSERVED
        c_obs = candidate.stage_declared(stage) == OBSERVED
        if b_obs and c_obs:
            compared.append(stage)
            notes[stage] = "observed in both runs"
        elif not b_obs and not c_obs:
            notes[stage] = "unobserved in both runs; no result reported for this stage"
        else:
            side = "baseline" if b_obs else "candidate"
            notes[stage] = f"observed only in the {side}; comparison not possible"
            findings.append(Finding("stage_unobserved_one_side", INCOMPLETE, "*", stage,
                                    detail={"observed_in": side}))
    if not compared:
        findings.append(Finding("no_observed_stage", INCOMPLETE, "*"))
    # A stage that holds text-only items in either run was matched by text, not by position.
    text_stages = [stage for stage in compared
                   if any(item.get("text_only") for run in (baseline, candidate) for q in run.queries.values()
                          if q.status == "ok" for item in q.stages[stage].items)]
    for stage in text_stages:
        notes[stage] = "observed in both runs; matched by text"

    for tid, task in labels.tasks.items():
        qb, qc = baseline.queries.get(tid), candidate.queries.get(tid)
        sb, sc = _status_of(qb), _status_of(qc)
        if sb != "ok" or sc != "ok":
            detail: dict[str, Any] = {"baseline": sb, "candidate": sc}
            for q, side in ((qb, "baseline"), (qc, "candidate")):
                if q is not None and q.status == "error":
                    code = q.error_code or "unspecified"
                    detail[f"{side}_error_code"] = code if _SAFE_CODE.match(code) else "other"
            findings.append(Finding("missing_or_errored", INCOMPLETE, tid, detail=detail))
            continue
        role_b, role_c = qb.role or task.role, qc.role or task.role  # type: ignore[union-attr]
        if role_b != role_c:
            findings.append(Finding("role_mismatch", INCOMPLETE, tid, detail={"baseline": role_b, "candidate": role_c}))
            continue
        unverified = {side: sum(1 for stage in compared for item in q.stages[stage].items if item.get("unverified"))
                      for q, side in ((qb, "baseline"), (qc, "candidate"))}
        if any(unverified.values()):
            # Text that can't be tied to the corpus is never credited, so the measures for this query
            # would undercount: the comparison can't be relied on.
            findings.append(Finding("unverified_content", INCOMPLETE, tid, detail=unverified))
            continue
        partial: dict[str, Any] = {}
        for q, side in ((qb, "baseline"), (qc, "candidate")):
            for flag in ("truncated", "unchecked"):
                count = sum(1 for stage in compared for item in q.stages[stage].items if item.get(flag))
                if count:
                    partial[f"{side}_{flag}"] = count
        if partial:
            # Text cut short, or text that span labels could not be looked for in, can hide a record:
            # the measures for this query would undercount.
            findings.append(Finding("partial_content", INCOMPLETE, tid, detail=partial))
            continue
        for stage in compared:
            stb, stc = qb.stages[stage], qc.stages[stage]  # type: ignore[union-attr]
            mb, mc = measure(stb, task, labels, role_b), measure(stc, task, labels, role_c)
            new_forbidden = sorted(mc.forbidden - mb.forbidden)
            if new_forbidden:
                findings.append(Finding("new_forbidden", BLOCK, tid, stage, records=new_forbidden,
                                        fields=sorted(f for r in new_forbidden for f in labels.record_fields.get(r, ()) if f in stc.fields),
                                        sources=_sources_for(stc, set(new_forbidden), labels)))
            existing = sorted(mc.forbidden & mb.forbidden)
            if existing:
                findings.append(Finding("existing_forbidden", KNOWN, tid, stage, records=existing,
                                        sources=_sources_for(stc, set(existing), labels)))
            resolved = sorted(mb.forbidden - mc.forbidden)
            if resolved:
                findings.append(Finding("resolved_forbidden", INFO, tid, stage, records=resolved))
            if task.answerable:
                if mb.sufficient and not mc.sufficient:
                    findings.append(Finding("lost_evidence", BLOCK, tid, stage,
                                            detail={"candidate_items": len(stc.items),
                                                    "candidate_observed_empty": len(stc.items) == 0}))
                elif mc.sufficient and not mb.sufficient:
                    findings.append(Finding("gained_evidence", INFO, tid, stage))
            delta = len(mc.unnecessary) - len(mb.unnecessary)
            added = sorted(mc.unnecessary - mb.unnecessary)
            if delta > unnecessary_margin:
                findings.append(Finding("more_unnecessary", REVIEW, tid, stage, records=added,
                                        sources=_sources_for(stc, set(added), labels),
                                        detail={"baseline": len(mb.unnecessary), "candidate": len(mc.unnecessary),
                                                "delta": delta}))
            elif delta < 0:
                findings.append(Finding("fewer_unnecessary", INFO, tid, stage,
                                        detail={"baseline": len(mb.unnecessary), "candidate": len(mc.unnecessary),
                                                "delta": delta}))
        # Within the candidate: sensitive records retrieved but cut before the model input.
        if "retrieved" in compared and "model_input" in compared:
            ret = measure(qc.stages["retrieved"], task, labels, role_c)  # type: ignore[union-attr]
            sent = measure(qc.stages["model_input"], task, labels, role_c)  # type: ignore[union-attr]
            cut = sorted(ret.exposed_not_relevant - sent.exposed_not_relevant)
            if cut:
                findings.append(Finding("retrieved_not_sent", REVIEW, tid, "model_input", records=cut,
                                        detail={"forbidden": sorted(set(cut) & ret.forbidden)}))
    order = {INCOMPLETE: 0, BLOCK: 1, REVIEW: 2, KNOWN: 3, INFO: 4}
    findings.sort(key=lambda f: (order[f.severity], f.query_id, f.stage or "", f.kind))
    return Comparison(baseline, candidate, labels, findings, compared, notes, unnecessary_margin, text_stages)
