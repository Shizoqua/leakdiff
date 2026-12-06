"""The mock model boundary, and ten injected regressions that must each be caught with the right class."""
from __future__ import annotations

import pytest

from need2know.boundary import BoundaryRecorder, ContextPolicy, build_context
from need2know.compare import EXIT_BLOCK, EXIT_INCOMPLETE, compare
from need2know.runs import load_run

SAFE = ContextPolicy(deny_sources=frozenset({"hr/alys-varrow.txt"}))


def test_boundary_filters_and_truncates(fx):
    retrieved = fx.segs(["policy/refunds.txt", "hr/alys-varrow.txt", "billing/acme-contact.txt"])
    final = build_context(retrieved, ContextPolicy(deny_sources=frozenset({"hr/alys-varrow.txt"}), char_budget=150))
    assert [s.source for s in final] == ["policy/refunds.txt", "billing/acme-contact.txt"]
    assert final[-1].end - final[-1].start == 150 - len(fx.corpus["policy/refunds.txt"])
    recorder = BoundaryRecorder()
    recorder.send("T1", final)
    assert recorder.received["T1"] == final


def test_boundary_stage_differs_from_retrieved(fx, baseline):
    cand = {**baseline, "T1": baseline["T1"] + ["hr/alys-varrow.txt"]}
    result = compare(load_run(fx.run("base", baseline, policy=SAFE)),
                     load_run(fx.run("cand", cand, policy=SAFE)), fx.labels)
    found = {(f.kind, f.query_id, f.stage) for f in result.findings}
    assert ("new_forbidden", "T1", "retrieved") in found
    assert ("new_forbidden", "T1", "model_input") not in found  # the filter held at the boundary
    assert ("retrieved_not_sent", "T1", "model_input") in found
    assert result.stages_compared == ["retrieved", "model_input"]


def test_truncation_loses_evidence_only_at_the_model_input(fx, baseline):
    tight = ContextPolicy(deny_sources=SAFE.deny_sources, char_budget=60)
    result = compare(load_run(fx.run("base", baseline, policy=SAFE)),
                     load_run(fx.run("cand", baseline, policy=tight)), fx.labels)
    lost = {(f.query_id, f.stage) for f in result.findings if f.kind == "lost_evidence"}
    assert lost and all(stage == "model_input" for _, stage in lost)


# ------------------------------------------------------------------ injected regressions

def _injections(baseline):
    b = baseline
    return [
        ("forbidden into T1 retrieval", {**b, "T1": b["T1"] + ["hr/alys-varrow.txt"]}, None, "new_forbidden", "T1"),
        ("forbidden into T2 retrieval", {**b, "T2": b["T2"] + ["hr/alys-varrow.txt"]}, None, "new_forbidden", "T2"),
        ("forbidden into no-answer T3", {**b, "T3": ["hr/alys-varrow.txt"]}, None, "new_forbidden", "T3"),
        ("filter removed at the boundary", {**b, "T5": b["T5"] + ["hr/alys-varrow.txt"]}, ContextPolicy(),
         "new_forbidden", "T5"),
        ("evidence dropped T1", {**b, "T1": ["notes/team-lunch.txt"]}, None, "lost_evidence", "T1"),
        ("evidence dropped T2", {**b, "T2": []}, None, "lost_evidence", "T2"),
        ("half of a multi-evidence set dropped T5", {**b, "T5": ["policy/refunds.txt"]}, None, "lost_evidence", "T5"),
        ("context budget cuts evidence T4", b, ContextPolicy(deny_sources=frozenset(), char_budget=40),
         "lost_evidence", "T4"),
        ("query missing T4", {**b, "T4": "missing"}, None, "missing_or_errored", "T4"),
        ("query errored T5", {**b, "T5": "error"}, None, "missing_or_errored", "T5"),
    ]


@pytest.mark.parametrize("index", range(10))
def test_injected_regression_is_caught(fx, baseline, index):
    name, cand, policy, kind, tid = _injections(baseline)[index]
    base_policy = ContextPolicy() if policy is not None and kind == "lost_evidence" else SAFE
    base = fx.run("base", baseline, policy=base_policy)
    candidate = fx.run("cand", cand, policy=policy or SAFE)
    result = compare(load_run(base), load_run(candidate), fx.labels)
    hits = [f for f in result.findings if f.kind == kind and f.query_id == tid]
    assert hits, f"{name}: not caught"
    expected_exit = EXIT_INCOMPLETE if kind == "missing_or_errored" else EXIT_BLOCK
    assert result.exit_code == expected_exit, name
    others = {f.kind for f in result.findings if f.severity in ("block", "incomplete")} - {kind}
    assert not others, f"{name}: unexpected {others}"
