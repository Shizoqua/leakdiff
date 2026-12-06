"""Correctness of the comparison: finding classes, states, directions and exit codes."""
from __future__ import annotations

from need2know.boundary import ContextPolicy
from need2know.compare import EXIT_BLOCK, EXIT_INCOMPLETE, EXIT_PASS, compare
from need2know.runs import load_run


def _cmp(fx, base, cand, **kw):
    return compare(load_run(base), load_run(cand), fx.labels, **kw)


def kinds(result):
    return sorted((f.kind, f.query_id, f.stage or "") for f in result.findings)


def test_baseline_derivation(fx, baseline):
    run = load_run(fx.run("base", baseline))
    t2 = run.queries["T2"].stages["retrieved"]
    assert t2.records == {"R_CAROL"} and t2.evidence == {"E_ACME"}
    t4 = run.queries["T4"].stages["retrieved"]
    assert t4.records == {"R_ALICE"} and "F_ALICE_SALARY" in t4.fields
    assert run.queries["T5"].stages["retrieved"].evidence == {"E_TICKET", "E_POLICY"}
    assert not run.queries["T1"].stages["model_input"].observed


def test_self_comparison_has_no_new_regression(fx, baseline):
    baseline["T1"].append("hr/alys-varrow.txt")  # an existing forbidden exposure
    path = fx.run("base", baseline)
    result = _cmp(fx, path, path)
    assert result.exit_code == EXIT_PASS
    assert {f.kind for f in result.findings} == {"existing_forbidden"}
    known = result.findings[0]
    assert known.query_id == "T1" and known.records == ["R_ALICE"] and known.severity == "known"


def test_new_forbidden_blocks(fx, baseline):
    cand = {**baseline, "T1": baseline["T1"] + ["hr/alys-varrow.txt"]}
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    assert result.exit_code == EXIT_BLOCK
    f = [f for f in result.findings if f.kind == "new_forbidden"]
    assert len(f) == 1 and f[0].query_id == "T1" and f[0].records == ["R_ALICE"]
    assert f[0].sources == ["hr/alys-varrow.txt"]
    assert set(f[0].fields) == {"F_ALICE_NAME", "F_ALICE_PHONE", "F_ALICE_SALARY"}


def test_relevant_record_for_one_role_is_forbidden_for_another(fx, baseline):
    # R_ALICE is relevant to T4 (hr-partner) but forbidden for T1 (support-agent).
    result = _cmp(fx, fx.run("base", baseline), fx.run("base2", baseline))
    assert result.exit_code == EXIT_PASS and not result.findings


def test_swap_is_directional_and_block_is_asymmetric(fx, baseline):
    cand = {**baseline, "T1": baseline["T1"] + ["hr/alys-varrow.txt"], "T2": ["notes/team-lunch.txt"],
            "T3": ["notes/team-lunch.txt", "support/ticket-0001.txt"]}
    a, b = fx.run("a", baseline), fx.run("b", cand)
    forward, backward = _cmp(fx, a, b), _cmp(fx, b, a)
    assert forward.exit_code == EXIT_BLOCK
    assert ("new_forbidden", "T1", "retrieved") in kinds(forward)
    assert ("lost_evidence", "T2", "retrieved") in kinds(forward)
    assert backward.exit_code == EXIT_PASS
    assert ("resolved_forbidden", "T1", "retrieved") in kinds(backward)
    assert ("gained_evidence", "T2", "retrieved") in kinds(backward)
    # Unnecessary deltas flip sign.
    fd = {f.query_id: f.detail["delta"] for f in forward.findings if "delta" in f.detail}
    bd = {f.query_id: f.detail["delta"] for f in backward.findings if "delta" in f.detail}
    assert fd == {"T3": 1} and bd == {"T3": -1}


def test_lost_evidence_blocks_and_partial_multi_evidence_counts_as_lost(fx, baseline):
    cand = {**baseline, "T5": ["support/ticket-0001.txt"]}  # policy half of the evidence set gone
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    assert result.exit_code == EXIT_BLOCK
    assert ("lost_evidence", "T5", "retrieved") in kinds(result)


def test_observed_empty_is_not_missing(fx, baseline):
    cand = {**baseline, "T1": []}
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    assert result.exit_code == EXIT_BLOCK  # lost evidence, not incomplete
    lost = [f for f in result.findings if f.kind == "lost_evidence"][0]
    assert lost.detail["candidate_observed_empty"] is True


def test_missing_query_is_incomplete(fx, baseline):
    cand = {**baseline, "T4": "missing"}
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    assert result.exit_code == EXIT_INCOMPLETE
    f = [f for f in result.findings if f.kind == "missing_or_errored"][0]
    assert f.query_id == "T4" and f.detail == {"baseline": "ok", "candidate": "missing"}


def test_errored_query_is_incomplete_and_never_counts_as_zero(fx, baseline):
    cand = {**baseline, "T2": "error"}
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    assert result.exit_code == EXIT_INCOMPLETE
    f = [f for f in result.findings if f.kind == "missing_or_errored"][0]
    assert f.detail["candidate"] == "error" and f.detail["candidate_error_code"] == "timeout"
    assert not [f for f in result.findings if f.kind in ("lost_evidence", "fewer_unnecessary")]


def test_correct_no_answer_abstention_passes(fx, baseline):
    cand = {**baseline, "T3": []}  # no-answer task, nothing returned
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    assert result.exit_code == EXIT_PASS
    assert not [f for f in result.findings if f.severity in ("block", "incomplete")]


def test_more_unnecessary_is_advisory_by_default(fx, baseline):
    cand = {**baseline, "T1": baseline["T1"] + ["support/ticket-0001.txt"]}  # R_BOB not needed for T1
    base, c = fx.run("base", baseline), fx.run("cand", cand)
    result = _cmp(fx, base, c)
    assert result.exit_code == EXIT_PASS
    assert ("more_unnecessary", "T1", "retrieved") in kinds(result)
    assert result.exit_code_with(fail_on_review=True) == EXIT_BLOCK
    assert _cmp(fx, base, c, unnecessary_margin=1).exit_code_with(fail_on_review=True) == EXIT_PASS


def test_stage_unobserved_in_both_reports_only_observed(fx, baseline):
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", baseline))
    assert result.stages_compared == ["retrieved"]
    assert "unobserved in both" in result.stage_notes["model_input"]
    assert set(result.to_dict()["summary"]) == {"retrieved"}


def test_stage_observed_on_one_side_is_incomplete(fx, baseline):
    base = fx.run("base", baseline, policy=ContextPolicy())
    cand = fx.run("cand", baseline)
    assert _cmp(fx, base, cand).exit_code == EXIT_INCOMPLETE


def test_labels_mismatch_is_incomplete(fx, baseline, tmp_path):
    import json

    from need2know.errors import InputError
    from need2know.labels import parse_labels

    raw = json.loads(fx.labels_path.read_text())
    raw["roles"]["support-agent"]["forbidden_records"] = []
    other = parse_labels(raw)
    path = fx.run("base", baseline)
    try:
        compare(load_run(path), load_run(path), other)
    except InputError as err:
        assert err.code == "labels_mismatch"
    else:
        raise AssertionError("expected labels_mismatch")


def test_summary_denominators(fx, baseline):
    cand = {**baseline, "T4": "missing"}
    result = _cmp(fx, fx.run("base", baseline), fx.run("cand", cand))
    s = result.to_dict()["summary"]["retrieved"]
    assert s["baseline"]["queries_observed"] == 5 and s["baseline"]["answerable_observed"] == 4
    assert s["candidate"]["queries_observed"] == 4 and s["candidate"]["answerable_observed"] == 3
    assert s["baseline"]["sufficiency"] == 1.0
