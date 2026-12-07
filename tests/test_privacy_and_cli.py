"""Privacy of artefacts (canary test) and the command line's three outcomes."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import fixturegen
from need2know.cli import main

CANARY_TOKENS = ["CANARY"] + list(fixturegen.CANARIES.values())


def _scout_outputs(fx, folder: Path, plan: dict) -> Path:
    """Fake saved `hermes-scout search --json` outputs, with the text Scout returns."""
    folder.mkdir(parents=True, exist_ok=True)
    for tid, paths in plan.items():
        if paths == "missing":
            continue
        if paths == "garbage":
            (folder / f"{tid}.json").write_text("{not json " + fixturegen.CANARIES["alice_phone"], encoding="utf-8")
            continue
        results = []
        for p in paths:
            text = fx.corpus[p]
            results.append({"path": p, "lines": f"1-{text.count(chr(10))}", "score": 0.5, "text": text})
        payload = {"query": fixturegen.QUESTIONS[tid], "root": "/home/someone/private", "model": "toy",
                   "index_id": "abc123", "results": results}
        (folder / f"{tid}.json").write_text(json.dumps(payload), encoding="utf-8")
    return folder


def _all_text(paths) -> str:
    chunks = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            chunks += [f.read_text(encoding="utf-8", errors="replace") for f in p.rglob("*") if f.is_file()]
        elif p.exists():
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(chunks)


def _no_canary(text: str) -> None:
    for token in CANARY_TOKENS:
        assert token not in text, f"canary leaked: {token[:6]}..."


def test_canaries_never_reach_runs_reports_or_logs(fx, baseline, tmp_path, capsys):
    plan_b = baseline
    plan_c = {**baseline, "T1": baseline["T1"] + ["hr/alys-varrow.txt"], "T4": "missing", "T5": "garbage"}
    sb, sc = _scout_outputs(fx, tmp_path / "sb", plan_b), _scout_outputs(fx, tmp_path / "sc", plan_c)
    rb, rc = tmp_path / "b.jsonl", tmp_path / "c.jsonl"
    out = tmp_path / "out"
    out.mkdir()
    codes = []
    # A setting carrying login details is refused outright; nothing is written.
    refused = tmp_path / "refused.jsonl"
    assert main(["export-scout", "--scout-dir", str(sb), "--corpus", str(fx.dir / "corpus"), "--labels",
                 str(fx.labels_path), "--out", str(refused), "--run-id", "main",
                 "--system", "base_url=http://user:CANARYPASS@host/v1"]) == 2
    assert not refused.exists()
    for args in (
        ["export-scout", "--scout-dir", str(sb), "--corpus", str(fx.dir / "corpus"), "--labels", str(fx.labels_path),
         "--out", str(rb), "--run-id", "main", "--system", "chunk_chars=1200",
         "--system", "embedding_model=nomic-embed-text:latest"],
        ["export-scout", "--scout-dir", str(sc), "--corpus", str(fx.dir / "corpus"), "--labels", str(fx.labels_path),
         "--out", str(rc), "--run-id", "pr-7", "--system", "chunk_chars=400"],
        ["compare", str(rb), str(rc), "--labels", str(fx.labels_path), "--json", str(out / "r.json"),
         "--markdown", str(out / "r.md")],
        ["compare", str(rb), str(rb), "--labels", str(fx.labels_path)],
        ["validate", str(rb), str(rc), "--labels", str(fx.labels_path)],
    ):
        codes.append(main(args))
    captured = capsys.readouterr()
    assert codes[2] == 2  # missing and errored queries make the comparison incomplete
    assert codes[3] == 0
    _no_canary(captured.out + captured.err)
    _no_canary(_all_text([rb, rc, out]))
    report = json.loads((out / "r.json").read_text())
    assert report["baseline"]["system"]["embedding_model"].startswith("fp-")  # names stored as fingerprints
    assert "/home/someone" not in _all_text([rb, rc, out])
    # The questions themselves never reach the run or report either.
    for q in fixturegen.QUESTIONS.values():
        assert q not in _all_text([rb, rc, out])


def test_unsafe_header_values_written_by_other_tools_are_refused(fx, baseline, tmp_path, capsys):
    path = fx.run("b", baseline)
    lines = path.read_text().splitlines()
    head = json.loads(lines[0])
    head["system"] = {"base_url": "https://u:" + fixturegen.CANARIES["alice_phone"] + "@h/v1",
                      "note": "free text " + fixturegen.CANARIES["bob_name"] + " (with brackets)"}
    hand = tmp_path / "hand.jsonl"
    hand.write_text("\n".join([json.dumps(head)] + lines[1:]) + "\n")
    assert main(["compare", str(hand), str(hand), "--labels", str(fx.labels_path),
                 "--json", str(tmp_path / "r.json")]) == 2  # refused on reading, not silently withheld
    captured = capsys.readouterr()
    _no_canary(captured.out + captured.err)
    assert "has a setting the run format doesn't record" in captured.err
    assert not (tmp_path / "r.json").exists()


def test_malformed_input_errors_do_not_echo_content(fx, tmp_path, capsys):
    bad = tmp_path / "bad.jsonl"
    head = fx.run("ok", {"T1": ["policy/refunds.txt"]}).read_text().splitlines()[0]
    bad.write_text(head + '\n{"kind": "query", "query_id": "T1", "secret": "'
                   + fixturegen.CANARIES["carol_phone"] + '" BROKEN\n', encoding="utf-8")
    assert main(["compare", str(bad), str(bad), "--labels", str(fx.labels_path)]) == 2
    err = capsys.readouterr().err
    assert "line 2 is not valid JSON" in err
    _no_canary(err)


def test_no_network(fx, baseline, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network use attempted")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    rb = fx.run("b", baseline)
    assert main(["compare", str(rb), str(rb), "--labels", str(fx.labels_path), "--quiet"]) == 0


def test_three_outcomes_via_subprocess(fx, baseline, tmp_path):
    def run(base, cand):
        proc = subprocess.run([sys.executable, "-m", "need2know", "compare", str(base), str(cand),
                               "--labels", str(fx.labels_path), "--quiet"],
                              capture_output=True, text=True, env={**os.environ})
        return proc.returncode

    rb = fx.run("b", baseline)
    assert run(rb, rb) == 0
    assert run(rb, fx.run("c1", {**baseline, "T2": baseline["T2"] + ["hr/alys-varrow.txt"]})) == 1
    assert run(rb, fx.run("c2", {**baseline, "T3": "missing"})) == 2
    assert run(rb, tmp_path / "does-not-exist.jsonl") == 2


def test_scout_export_derives_ids_and_keeps_states(fx, baseline, tmp_path):
    from need2know.runs import load_run

    plan = {**baseline, "T3": [], "T4": "missing", "T5": "garbage"}
    folder = _scout_outputs(fx, tmp_path / "s", plan)
    out = tmp_path / "r.jsonl"
    assert main(["export-scout", "--scout-dir", str(folder), "--corpus", str(fx.dir / "corpus"),
                 "--labels", str(fx.labels_path), "--out", str(out), "--run-id", "x"]) == 0
    run = load_run(out)
    assert run.header["stages"] == {"retrieved": "observed", "model_input": "unobserved"}
    assert run.queries["T2"].stages["retrieved"].records == {"R03"}
    assert run.queries["T3"].stages["retrieved"].observed and run.queries["T3"].stages["retrieved"].items == []
    assert "T4" not in run.queries
    assert run.queries["T5"].status == "error" and run.queries["T5"].error_code == "scout_output_invalid"
    item = run.queries["T2"].stages["retrieved"].items[0]
    assert len(item["content_sha256"]) == 64 and "text" not in item
