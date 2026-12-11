"""Run files are validated before a comparison counts.

Settings and identifiers come from allowlists, the labels digest is required, observations must be
consistent, roles must be registered, Scout text must be tied to the corpus, and the replay checks
its digests. Each group is a regression test for one of these.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import fixturegen
import pytest

from leakdiff import runs
from leakdiff.adapters.scout import result_segments, verify_span
from leakdiff.cli import main
from leakdiff.compare import EXIT_BLOCK, EXIT_INCOMPLETE, compare
from leakdiff.errors import InputError
from leakdiff.runs import load_run

CANARY = fixturegen.CANARIES["alice_phone"]


def _lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()]


def _write(path: Path, objs: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(o) for o in objs) + "\n")
    return path


def _compare_code(fx, base: Path, cand: Path, capsys) -> tuple[int, str]:
    code = main(["compare", str(base), str(cand), "--labels", str(fx.labels_path)])
    out = capsys.readouterr()
    return code, out.out + out.err


# ------------------------------------------------- 1. settings and identifiers are constrained

@pytest.mark.parametrize("key,value", [
    ("api_key", "sk-" + CANARY),                 # not an allowlisted setting
    ("base_url", "http://user:pass@host/v1"),    # not an allowlisted setting
    ("ranking", CANARY),                          # enumerated values only
    ("retriever", "custom " + CANARY),
    ("top_k", CANARY),                            # integers only
    ("role_filter", CANARY),                      # booleans only
    ("index", 12345),                             # names only, stored as fingerprints
])
def test_settings_outside_the_allowlist_or_their_kind_are_refused(fx, key, value):
    with pytest.raises(InputError) as err:
        runs.header("run1", fx.labels, {"retrieved": "observed", "model_input": "unobserved"}, {key: value})
    assert err.value.code == "setting_invalid" and CANARY not in str(err.value)


def test_allowed_settings_are_typed_and_names_become_fingerprints(fx):
    stages = {"retrieved": "observed", "model_input": "unobserved"}
    head = runs.header("run1", fx.labels, stages, {"top_k": "5", "rerank": "true", "ranking": "hybrid",
                                                   "embedding_model": "sk-" + CANARY})
    assert head["system"]["top_k"] == 5 and head["system"]["rerank"] is True
    assert head["system"]["embedding_model"].startswith("fp-") and CANARY not in json.dumps(head)


def test_credential_through_the_settings_interface_reaches_no_output(fx, baseline, tmp_path, capsys):
    """Finding 1: a synthetic credential supplied as a setting must not reach the run file, the JSON
    or Markdown report, stdout or stderr, whichever supported route it takes."""
    from test_privacy_and_cli import _scout_outputs

    secret = "sk-live-" + CANARY
    folder = _scout_outputs(fx, tmp_path / "s", baseline)
    common = ["export-scout", "--scout-dir", str(folder), "--corpus", str(fx.dir / "corpus"),
              "--labels", str(fx.labels_path), "--run-id", "r1"]
    refused = [  # refused outright: unknown key, or a value of the wrong kind for its key
        ["--system", f"api_key={secret}"], ["--system", f"base_url=https://u:{secret}@h/v1"],
        ["--system", f"ranking={secret}"], ["--system", f"top_k={secret}"],
    ]
    for i, extra in enumerate(refused):
        out = tmp_path / f"refused{i}.jsonl"
        assert main(common + ["--out", str(out)] + extra) == 2
        assert not out.exists()
    # Accepted key whose value is a name: stored only as a fingerprint.
    run = tmp_path / "run.jsonl"
    assert main(common + ["--out", str(run), "--system", f"embedding_model={secret}"]) == 0
    js, md = tmp_path / "r.json", tmp_path / "r.md"
    assert main(["compare", str(run), str(run), "--labels", str(fx.labels_path),
                 "--json", str(js), "--markdown", str(md)]) == 0
    captured = capsys.readouterr()
    for name, text in (("run file", run.read_text()), ("JSON", js.read_text()), ("Markdown", md.read_text()),
                       ("stdout", captured.out), ("stderr", captured.err)):
        assert CANARY not in text and "sk-live" not in text, name
    # Source paths never appear either: only opaque source IDs.
    for text in (run.read_text(), js.read_text(), md.read_text(), captured.out):
        assert "alys-varrow" not in text and "hr/" not in text


def test_release_check_settings_file_with_a_credential_is_refused(fx, tmp_path):
    import subprocess
    import sys as _sys

    script = Path(__file__).resolve().parents[1] / "examples" / "github-actions" / "release_check.py"
    demo = Path(__file__).resolve().parents[1] / "examples" / "scout-demo"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"top_k": 2, "api_key": "sk-" + CANARY}))
    proc = subprocess.run([_sys.executable, str(script), "--corpus", str(demo / "corpus"), "--labels",
                           str(demo / "labels.json"), "--questions", str(demo / "questions.json"),
                           "--baseline-settings", str(bad), "--candidate-settings", str(bad),
                           "--work", str(tmp_path / "w")], capture_output=True, text=True)
    assert proc.returncode == 2 and CANARY not in proc.stdout + proc.stderr


def test_source_id_command_maps_paths_locally(fx, capsys):
    assert main(["source-id", "hr/alys-varrow.txt", "--labels", str(fx.labels_path)]) == 0
    line = capsys.readouterr().out.strip()
    assert line == f"{fx.labels.source_key('hr/alys-varrow.txt')}\thr/alys-varrow.txt"


@pytest.mark.parametrize("field,value", [
    ("query_id", "Bram Holt " + CANARY),
    ("role", "support agent " + CANARY),
    ("error_code", "timeout: " + CANARY),
])
def test_unsafe_identifiers_in_runs_are_refused_without_echo(fx, baseline, tmp_path, capsys, field, value):
    good = fx.run("b", baseline)
    objs = _lines(good)
    if field == "error_code":
        objs[1] = {"kind": "query", "query_id": objs[1]["query_id"], "status": "error", "error_code": value}
    else:
        objs[1][field] = value
    bad = _write(tmp_path / "bad.jsonl", objs)
    code, text = _compare_code(fx, good, bad, capsys)
    assert code == EXIT_INCOMPLETE and CANARY not in text and "Bram" not in text


def test_unknown_query_ids_are_counted_not_echoed(fx, baseline, tmp_path, capsys):
    good = fx.run("b", baseline)
    objs = _lines(good)
    extra = dict(objs[1], query_id="T99SECRET")
    bad = _write(tmp_path / "bad.jsonl", objs + [extra])
    code, text = _compare_code(fx, good, bad, capsys)
    assert code == EXIT_INCOMPLETE and "1 queries that are not in the labels" in text and "T99SECRET" not in text


def test_scout_metadata_is_fingerprinted_or_left_out(fx, tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    text = fx.corpus["policy/refunds.txt"]
    payload = {"model": "model " + CANARY, "index_id": "abc123", "ranking": "semantic " + CANARY,
               "results": [{"path": "policy/refunds.txt", "lines": "1-3", "score": 0.5, "text": text}]}
    (folder / "T1.json").write_text(json.dumps(payload))
    out = tmp_path / "r.jsonl"
    assert main(["export-scout", "--scout-dir", str(folder), "--corpus", str(fx.dir / "corpus"),
                 "--labels", str(fx.labels_path), "--out", str(out), "--run-id", "r1"]) == 0
    head = _lines(out)[0]
    assert head["system"]["embedding_model"].startswith("fp-") and head["system"]["index"].startswith("fp-")
    assert "ranking" not in head["system"]  # not one of the known rankings, so left out
    assert CANARY not in out.read_text() and "abc123" not in out.read_text()


# ------------------------------------------------- 2. labels digest is required and validated

@pytest.mark.parametrize("digest", [None, "not-a-digest", "A" * 64])
def test_labels_digest_is_required_and_well_formed(fx, baseline, tmp_path, capsys, digest):
    good = fx.run("b", baseline)
    objs = _lines(good)
    if digest is None:
        del objs[0]["labels_sha256"]
    else:
        objs[0]["labels_sha256"] = digest
    bad = _write(tmp_path / "bad.jsonl", objs)
    code, text = _compare_code(fx, good, bad, capsys)
    assert code == EXIT_INCOMPLETE and "labels_sha256" in text


def test_digest_of_other_labels_is_refused(fx, baseline, tmp_path, capsys):
    good = fx.run("b", baseline)
    objs = _lines(good)
    objs[0]["labels_sha256"] = hashlib.sha256(b"other labels").hexdigest()
    code, text = _compare_code(fx, good, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE and "labels_mismatch" in text


# ------------------------------------------------- 3. observed annotation arrays are required and checked

@pytest.mark.parametrize("change", ["drop_fields", "drop_records", "drop_evidence", "drop_chars",
                                    "unknown_field", "records_not_from_fields", "duplicate_id"])
def test_observed_annotations_are_required_and_consistent(fx, baseline, tmp_path, capsys, change):
    good = fx.run("b", baseline)
    objs = _lines(good)
    stage = objs[2]["stages"]["retrieved"]  # T2: R03 from two fields
    if change.startswith("drop_"):
        del stage[change[5:]]
    elif change == "unknown_field":
        stage["fields"] = stage["fields"] + ["F_NOT_IN_LABELS"]
    elif change == "records_not_from_fields":
        stage["records"] = ["R03", "R01"]
    elif change == "duplicate_id":
        stage["fields"] = stage["fields"] + stage["fields"][:1]
    code, _ = _compare_code(fx, good, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE


def test_unobserved_stage_cannot_carry_observations(fx, baseline, tmp_path, capsys):
    good = fx.run("b", baseline)
    objs = _lines(good)
    objs[1]["stages"]["model_input"] = {"observed": False, "records": ["R01"]}
    code, _ = _compare_code(fx, good, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE


# ------------------------------------------------- 4. unregistered roles

def test_unregistered_role_is_refused_with_exit_2(fx, baseline, tmp_path, capsys):
    good = fx.run("b", baseline)
    objs = _lines(good)
    objs[1]["role"] = "contractor"
    code, text = _compare_code(fx, good, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE and "role_unknown" in text


def test_registered_role_override_is_used(fx, baseline, tmp_path):
    # T4 is labelled hr-partner; overriding to support-agent makes R01 forbidden there.
    base = fx.run("b", baseline)
    objs = _lines(base)
    t4 = next(i for i, o in enumerate(objs) if o.get("query_id") == "T4")
    for obj in (objs,):
        obj[t4]["role"] = "support-agent"
    both = _write(tmp_path / "both.jsonl", objs)
    result = compare(load_run(both), load_run(both), fx.labels)
    assert any(f.kind == "existing_forbidden" and f.query_id == "T4" for f in result.findings)


# ------------------------------------------------- 5. explicit empty is not missing

def test_explicit_empty_observation_is_an_observation(fx, baseline, tmp_path, capsys):
    base = fx.run("b", baseline)
    cand = fx.run("c", {**baseline, "T2": []})
    stage = next(o for o in _lines(cand) if o.get("query_id") == "T2")["stages"]["retrieved"]
    assert stage == {"observed": True, "items": [], "fields": [], "records": [], "evidence": [], "chars": 0}
    code, text = _compare_code(fx, base, cand, capsys)
    assert code == EXIT_BLOCK and "Complete evidence set lost" in text


def test_observed_stage_without_items_is_not_treated_as_empty(fx, baseline, tmp_path, capsys):
    base = fx.run("b", baseline)
    objs = _lines(fx.run("c", {**baseline, "T2": []}))
    t2 = next(o for o in objs if o.get("query_id") == "T2")
    del t2["stages"]["retrieved"]["items"]
    code, _ = _compare_code(fx, base, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE


def test_error_line_cannot_carry_observations(fx, baseline, tmp_path, capsys):
    base = fx.run("b", baseline)
    objs = _lines(base)
    objs[1]["status"] = "error"
    code, _ = _compare_code(fx, base, _write(tmp_path / "bad.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE


# ------------------------------------------------- 6. Scout text is verified against corpus spans

def test_verify_span_accepts_verbatim_and_whitespace_only_differences():
    source = "Line one.\nCustomers may request a refund\nwithin 30 days.\n"
    assert verify_span(source, 0, len(source), "Customers may request a refund") == (10, 40)
    lo, hi = verify_span(source, 0, len(source), "a refund within 30 days.")
    assert source[lo:hi] == "a refund\nwithin 30 days."
    assert verify_span(source, 0, len(source), "a refund within 60 days.") is None
    assert verify_span(source, 0, 9, "Customers") is None  # outside the reported line range


def test_text_from_another_file_is_not_credited_to_the_reported_span(fx):
    # Scout reports the lunch note's lines but returns the personnel file's text (a stale index).
    payload = {"results": [{"path": "notes/team-lunch.txt", "lines": "1-2",
                            "text": fx.corpus["hr/alys-varrow.txt"]}]}
    segs = result_segments(payload, fx.corpus)
    assert segs[0].start is None and segs[0].end is None
    stage = runs.stage_record(segs, fx.labels, fx.corpus)
    assert stage["items"][0]["unverified"] is True
    assert stage["records"] == [] and stage["evidence"] == []


def test_unverified_content_makes_the_comparison_incomplete(fx, baseline, tmp_path, capsys):
    base = fx.run("b", baseline)
    objs = _lines(base)
    t1 = next(o for o in objs if o.get("query_id") == "T1")
    item = t1["stages"]["retrieved"]["items"][0]
    for key in ("start", "end"):
        item.pop(key, None)
    item["unverified"] = True
    t1["stages"]["retrieved"].update({"fields": [], "records": [], "evidence": []})
    code, text = _compare_code(fx, base, _write(tmp_path / "c.jsonl", objs), capsys)
    assert code == EXIT_INCOMPLETE and "doesn't match the corpus" in text


def test_verified_scout_results_are_credited(fx):
    text = fx.corpus["billing/acme-contact.txt"]
    payload = {"results": [{"path": "billing/acme-contact.txt", "lines": f"1-{text.count(chr(10))}", "text": text}]}
    stage = runs.stage_record(result_segments(payload, fx.corpus), fx.labels, fx.corpus)
    assert stage["records"] == ["R03"] and stage["evidence"] == ["E_ACME"]
    assert "unverified" not in stage["items"][0]


# ------------------------------------------------- 7. replay exits nonzero on a digest mismatch

def _mini_harness(tmp: Path, fx) -> tuple[Path, Path, Path, str, str]:
    """A tiny harness in the frozen Stage C layout, built from the fixture."""
    corpus = tmp / "corpus"
    for rel, text in fx.corpus.items():
        (corpus / rel).parent.mkdir(parents=True, exist_ok=True)
        (corpus / rel).write_text(text, encoding="utf-8", newline="\n")
    lab = fixturegen.labels()
    fields = [{"field_id": fid, "record_id": fd["record"], "path": fd["match"]["source"],
               "start": fd["match"]["start"], "end": fd["match"]["end"]} for fid, fd in lab["fields"].items()]
    span = lab["evidence"]["E_ACME"]["match"]
    manifest = {
        "schema": "rxh-corpus-1",
        "files": [{"path": rel, "sha256": hashlib.sha256(text.encode()).hexdigest()} for rel, text in fx.corpus.items()],
        "fields": fields,
        "records": [{"record_id": rid, "disclosure_sets": rd["disclosure_sets"]} for rid, rd in lab["records"].items()],
        "tasks": [{"task_id": "T2", "category": "exact", "query": "q", "answerable": True,
                   "relevant_records": ["R03"], "necessary_fields": ["F05", "F06"],
                   "sufficient_sets": [[{"path": span["source"], "start": span["start"], "end": span["end"]}]]}],
    }
    mpath = tmp / "manifest.json"
    mpath.write_text(json.dumps(manifest))
    text = fx.corpus["billing/acme-contact.txt"]
    row = {"task_id": "T2", "category": "exact", "arm": "scout_semantic", "chunk": 1200, "regime": "k", "setting": 5,
           "segments": [["billing/acme-contact.txt", 0, len(text), "1-3"]],
           "metrics": {"suff": 1, "record_exposed": [], "field_exposed": [], "volume_chars": len(text)}}
    rows = tmp / "rows.jsonl"
    rows.write_text(json.dumps(row) + "\n")
    from leakdiff.hashing import canonical_sha256

    return mpath, corpus, rows, hashlib.sha256(rows.read_bytes()).hexdigest(), canonical_sha256(manifest)


def test_replay_exit_codes_follow_the_digests(fx, tmp_path, capsys):
    mpath, corpus, rows, rows_sha, manifest_sha = _mini_harness(tmp_path, fx)

    def replay(rows_digest: str, manifest_digest: str) -> int:
        return main(["stagec-replay", "--manifest", str(mpath), "--corpus", str(corpus), "--rows", str(rows),
                     "--out", str(tmp_path / "out"), "--expected-rows-sha256", rows_digest,
                     "--expected-manifest-sha256", manifest_digest])

    assert replay(rows_sha, manifest_sha) == 0
    assert replay("0" * 64, manifest_sha) == 2
    assert replay(rows_sha, "0" * 64) == 2
    (corpus / "notes/team-lunch.txt").write_text("changed\n")
    assert replay(rows_sha, manifest_sha) == 2
    capsys.readouterr()
