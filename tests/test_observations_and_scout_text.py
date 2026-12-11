"""Empty observations, word boundaries in Scout text, replay inputs and the example workflow's wording."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_run_validation import _compare_code, _lines, _mini_harness, _write

from leakdiff import runs
from leakdiff.adapters.scout import result_segments, verify_span
from leakdiff.cli import main
from leakdiff.compare import EXIT_BLOCK, EXIT_INCOMPLETE, EXIT_PASS

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------- 2. inconsistent empty observations

@pytest.mark.parametrize("claim", [{"evidence": ["E_POLICY"]}, {"records": ["R03"], "fields": ["F05", "F06"]},
                                   {"fields": ["F05"]}, {"chars": 120}])
def test_observed_empty_stage_cannot_claim_anything(fx, baseline, tmp_path, capsys, claim):
    base = fx.run("b", baseline)
    objs = _lines(fx.run("c", {**baseline, "T1": []}))
    t1 = next(o for o in objs if o.get("query_id") == "T1")
    t1["stages"]["retrieved"].update(claim)
    code, text = _compare_code(fx, base, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE and "observed-empty but claims" in text


def test_genuine_observed_empty_results_stay_valid(fx, baseline, capsys):
    # No-answer task returning nothing in both runs: a correct, valid pass.
    both = {**baseline, "T3": []}
    code, _ = _compare_code(fx, fx.run("b", both), fx.run("c", both), capsys)
    assert code == EXIT_PASS
    # Answerable task returning nothing: still valid input, judged as lost evidence.
    code, text = _compare_code(fx, fx.run("b2", baseline), fx.run("c2", {**baseline, "T1": []}), capsys)
    assert code == EXIT_BLOCK and "Complete evidence set lost" in text


# ------------------------------------------------- 3. word boundaries in Scout verification

SOURCE = "Refund policy.\r\nCustomers may request a refund\nwithin 30 days of purchase.\n".replace("\r\n", "\n")


@pytest.mark.parametrize("captured", [
    "Customers may request a refund\nwithin 30 days",          # verbatim
    "Customers  may request a refund within 30 days",           # whitespace amount differs
    "Customers may request a refund\r\nwithin 30 days",         # line ending differs
    "tomers may request a refund within 30 da",                 # chunk cut through the first and last words
])
def test_whitespace_and_line_endings_may_differ(captured):
    span = verify_span(SOURCE, 0, len(SOURCE), captured)
    assert span is not None
    assert SOURCE[span[0]:span[1]].split() == captured.split() or SOURCE[span[0]:span[1]].endswith(captured.split()[-1])


@pytest.mark.parametrize("captured", [
    "Customers may request arefund within 30 days",             # two words merged
    "Customers may request a re fund within 30 days",           # one word split
    "Customersmay request a refund",                            # merged at the start
    "a refund within 30days",                                   # merged at the end
    "Customers may request a refund within 60 days",            # different text
])
def test_token_boundary_changes_are_rejected(captured):
    assert verify_span(SOURCE, 0, len(SOURCE), captured) is None


def test_unverifiable_passage_gets_no_credit_and_makes_the_comparison_incomplete(fx, baseline, tmp_path, capsys):
    from test_privacy_and_cli import _scout_outputs

    good = _scout_outputs(fx, tmp_path / "good", baseline)
    bad = _scout_outputs(fx, tmp_path / "bad", baseline)
    payload = json.loads((bad / "T2.json").read_text())
    payload["results"][0]["text"] = payload["results"][0]["text"].replace("Acme Lantern", "AcmeLantern")
    (bad / "T2.json").write_text(json.dumps(payload))
    segs = result_segments(payload, fx.corpus)
    stage = runs.stage_record(segs, fx.labels, fx.corpus)
    assert segs[0].start is None and stage["items"][0]["unverified"] is True and stage["evidence"] == []
    rb, rc = tmp_path / "b.jsonl", tmp_path / "c.jsonl"
    for folder, out in ((good, rb), (bad, rc)):
        assert main(["export-scout", "--scout-dir", str(folder), "--corpus", str(fx.dir / "corpus"),
                     "--labels", str(fx.labels_path), "--out", str(out), "--run-id", "r"]) == 0
    code, text = _compare_code(fx, rb, rc, capsys)
    assert code == EXIT_INCOMPLETE and "doesn't match the corpus" in text


# ------------------------------------------------- 4. replay inputs verified first

def _replay(paths, tmp_path, rows_sha=None, manifest_sha=None) -> int:
    mpath, corpus, rows = paths
    args = ["stagec-replay", "--manifest", str(mpath), "--corpus", str(corpus), "--rows", str(rows),
            "--out", str(tmp_path / "out")]
    if rows_sha:
        args += ["--expected-rows-sha256", rows_sha]
    if manifest_sha:
        args += ["--expected-manifest-sha256", manifest_sha]
    return main(args)


@pytest.mark.parametrize("damage", ["missing_corpus_file", "missing_manifest", "missing_rows", "missing_corpus_dir",
                                    "manifest_not_json", "manifest_wrong_schema", "rows_not_json",
                                    "rows_missing_fields", "segment_outside_corpus", "rows_digest", "manifest_digest"])
def test_bad_replay_inputs_exit_2_before_any_output(fx, tmp_path, capsys, damage):
    mpath, corpus, rows, rows_sha, manifest_sha = _mini_harness(tmp_path, fx)
    if damage == "missing_corpus_file":
        (corpus / "notes/team-lunch.txt").unlink()
    elif damage == "missing_manifest":
        mpath.unlink()
    elif damage == "missing_rows":
        rows.unlink()
    elif damage == "missing_corpus_dir":
        corpus = tmp_path / "nowhere"
    elif damage == "manifest_not_json":
        mpath.write_text("{not json")
    elif damage == "manifest_wrong_schema":
        mpath.write_text(json.dumps({"schema": "other", "files": []}))
    elif damage == "rows_not_json":
        rows.write_text("{broken\n")
    elif damage == "rows_missing_fields":
        rows.write_text(json.dumps({"task_id": "T2"}) + "\n")
    elif damage == "segment_outside_corpus":
        row = json.loads(rows.read_text())
        row["segments"][0][2] = 10**6
        rows.write_text(json.dumps(row) + "\n")
    expected_rows = "0" * 64 if damage == "rows_digest" else None
    expected_manifest = "0" * 64 if damage == "manifest_digest" else None
    code = _replay((mpath, corpus, rows), tmp_path, expected_rows, expected_manifest)
    captured = capsys.readouterr()
    assert code == 2
    assert not (tmp_path / "out").exists()  # nothing scored or written
    assert "Traceback" not in captured.err and "team-lunch" not in captured.err and str(tmp_path) not in captured.err


def test_metric_mismatch_after_verified_inputs_exits_1(fx, tmp_path, capsys):
    mpath, corpus, rows, _, _ = _mini_harness(tmp_path, fx)
    row = json.loads(rows.read_text())
    row["metrics"]["volume_chars"] += 1
    rows.write_text(json.dumps(row) + "\n")
    assert _replay((mpath, corpus, rows), tmp_path) == 1
    assert (tmp_path / "out" / "replay.json").exists()
    capsys.readouterr()


# ------------------------------------------------- 5. stage-neutral workflow message

def test_workflow_block_message_is_stage_neutral_and_scope_is_documented():
    text = (ROOT / "examples" / "github-actions" / "leakdiff.yml").read_text(encoding="utf-8")
    block_line = next(line for line in text.splitlines() if line.startswith("#   1 BLOCK"))
    assert "model" not in block_line.lower() and "newly retrieved" in block_line
    assert "retrieval checked; model input unobserved" in text
    assert "Both runs search that one corpus." in text
    assert "A pull request that changes the corpus, the labels or the questions is outside" in text
