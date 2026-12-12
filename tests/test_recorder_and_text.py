"""The Recorder, text-only items, captures, compare_files and `compare --json -`.

One test per row of the table in docs/run-format.md ("Text-only items: defined behaviour"), plus the
Recorder's own contract. Everything here is made up.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from leakdiff import InputError, Recorder, Segment, compare_files, headline, load_labels, read_capture, read_corpus
from leakdiff.cli import main
from leakdiff.runs import load_run

ROOT = Path(__file__).resolve().parents[1]
QS = ROOT / "examples" / "quickstart"
FIRST = ROOT / "examples" / "first-labels"

pytestmark = pytest.mark.skipif(not QS.is_dir(), reason="examples/ is only in a repository checkout")

QUESTIONS = ("Q1", "Q2", "Q3")


@pytest.fixture()
def qs():
    return load_labels(QS / "labels.json"), read_corpus(QS / "corpus")


def _prompt(corpus: dict[str, str], *sources: str, wrap=lambda s: s) -> str:
    return "You are a support assistant.\n\n" + "\n\n".join(wrap(corpus[s]) for s in sources)


def _run(path: Path, labels, corpus, run_id: str, sent: dict[str, object]) -> Path:
    rec = Recorder(labels, corpus, run_id=run_id, observed=["model_input"])
    for qid in QUESTIONS:
        rec.record(qid, model_input=sent[qid])
    rec.write(path)
    return path


def _pair(tmp_path: Path, labels, corpus, candidate_sent: dict[str, object], candidate_corpus="same") -> dict:
    base_sent = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md") for q in QUESTIONS}
    b = _run(tmp_path / "b.jsonl", labels, corpus, "base", base_sent)
    c = _run(tmp_path / "c.jsonl", labels, corpus if candidate_corpus == "same" else candidate_corpus, "cand",
             candidate_sent)
    return compare_files(b, c, labels)


# ---------------------------------------------------------------- the behaviour table


def test_row1_span_labels_match_inside_text_when_the_corpus_is_given(tmp_path, qs):
    labels, corpus = qs
    leaked = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md", "hr/employee-e17.md")
              for q in QUESTIONS}
    report = _pair(tmp_path, labels, corpus, leaked)
    assert report["outcome"] == "block" and report["exit_code"] == 1
    assert {f["query_id"] for f in report["findings"] if f["kind"] == "new_forbidden"} == set(QUESTIONS)
    assert report["stages_matched_by_text"] == ["model_input"]
    assert headline(report) == ("BLOCK (model input only, matched by text; retrieved unobserved): "
                                "a policy or evidence regression")


def test_row2_text_reformatted_only_in_case_and_spacing_still_matches(tmp_path, qs):
    labels, corpus = qs
    shouty = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md", "hr/employee-e17.md",
                         wrap=lambda s: "  ".join(s.upper().split())) for q in QUESTIONS}
    assert _pair(tmp_path, labels, corpus, shouty)["outcome"] == "block"


def test_row3_rewritten_text_is_not_matched_which_is_the_documented_limit(tmp_path, qs):
    labels, corpus = qs
    rewritten = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md")
                 + "\n\nE-17 is in salary band six and has a disciplinary note." for q in QUESTIONS}
    assert _pair(tmp_path, labels, corpus, rewritten)["outcome"] == "pass"


def test_row4_text_with_span_labels_and_no_corpus_is_incomplete(tmp_path, qs):
    labels, corpus = qs
    same = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md") for q in QUESTIONS}
    report = _pair(tmp_path, labels, corpus, same, candidate_corpus=None)
    assert report["outcome"] == "incomplete" and report["exit_code"] == 2
    partial = [f for f in report["findings"] if f["kind"] == "partial_content"]
    assert len(partial) == 3 and all(f["detail"] == {"candidate_unchecked": 1} for f in partial)


def test_row5_text_the_host_cut_short_is_incomplete(tmp_path, qs):
    labels, corpus = qs
    sent: dict[str, object] = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md") for q in QUESTIONS}
    sent["Q2"] = Segment.of_text(sent["Q2"], truncated=True)  # type: ignore[arg-type]
    report = _pair(tmp_path, labels, corpus, sent)
    assert report["exit_code"] == 2
    assert [(f["query_id"], f["detail"]) for f in report["findings"] if f["kind"] == "partial_content"] == \
        [("Q2", {"candidate_truncated": 1})]


def test_row6_text_labels_match_text_items_without_a_corpus(tmp_path):
    labels = load_labels(FIRST / "labels.json")  # text labels only
    corpus = read_corpus(FIRST / "corpus")
    qids = sorted(labels.tasks)
    texts = {q: "Context:\n" + "\n".join(corpus.values()) for q in qids}
    for name in ("b", "c"):
        rec = Recorder(labels, None, run_id=name, observed=["model_input"])
        for q in qids:
            rec.record(q, model_input=texts[q])
        rec.write(tmp_path / f"{name}.jsonl")
    item = load_run(tmp_path / "c.jsonl").queries[qids[0]].stages["model_input"].items[0]
    assert item["text_only"] is True and "unchecked" not in item
    report = compare_files(tmp_path / "b.jsonl", tmp_path / "c.jsonl", labels)
    assert report["exit_code"] == 0
    assert load_run(tmp_path / "c.jsonl").queries[qids[0]].stages["model_input"].records


def test_row7_unchanged_text_passes_and_says_it_was_matched_by_text(tmp_path, qs):
    labels, corpus = qs
    same = {q: _prompt(corpus, "policy/refunds.md", "billing/customer-c104.md") for q in QUESTIONS}
    report = _pair(tmp_path, labels, corpus, same)
    assert report["exit_code"] == 0
    assert headline(report) == "PASS (model input only, matched by text; retrieved unobserved): no blocking finding"
    assert report["stage_notes"]["model_input"] == "observed in both runs; matched by text"


def test_row8_runs_without_text_items_report_exactly_as_before():
    report = compare_files(QS / "baseline.jsonl", QS / "new-exposure.jsonl", QS / "labels.json")
    assert "stages_matched_by_text" not in report
    assert headline(report) == "BLOCK: a policy or evidence regression"


# ---------------------------------------------------------------- the Recorder contract


def test_recorder_writes_the_quickstart_baseline_byte_for_byte(tmp_path, qs, monkeypatch, capsys):
    labels, corpus = qs
    import importlib.util
    spec = importlib.util.spec_from_file_location("record_run", QS / "record_run.py")
    record_run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(record_run)  # type: ignore[union-attr]
    questions = json.loads((QS / "questions.json").read_text(encoding="utf-8"))
    rec = Recorder(labels, corpus, run_id="baseline", system={"top_k": 2})
    for qid, question in questions.items():
        retrieved = record_run.retrieve(question, corpus, 2)
        rec.record(qid, retrieved=retrieved, model_input=record_run.build_prompt(retrieved))
    rec.write(tmp_path / "baseline.jsonl")
    monkeypatch.setattr("sys.argv", ["record_run.py", "--out", str(tmp_path / "script.jsonl"), "--top-k", "2",
                                     "--run-id", "baseline"])
    assert record_run.main() == 0
    capsys.readouterr()
    written = (tmp_path / "baseline.jsonl").read_bytes()
    assert written == (tmp_path / "script.jsonl").read_bytes()
    # A Windows checkout may turn the committed file's line endings into CRLF.
    assert written == (QS / "baseline.jsonl").read_bytes().replace(b"\r\n", b"\n")


def test_the_run_file_holds_no_text(tmp_path, qs):
    labels, corpus = qs
    secret = corpus["hr/employee-e17.md"]
    rec = Recorder(labels, corpus, run_id="r", observed=["model_input"])
    rec.record("Q3", model_input="Context: " + secret)
    rec.write(tmp_path / "r.jsonl")
    written = (tmp_path / "r.jsonl").read_text(encoding="utf-8")
    assert "Salary band" not in written and "Disciplinary" not in written


@pytest.mark.parametrize("call, code", [
    (lambda r: r.record("Q9", model_input="x"), "run_invalid"),
    (lambda r: (r.record("Q1", model_input="x"), r.record("Q1", model_input="x")), "run_invalid"),
    (lambda r: r.record("Q1", role="nobody", model_input="x"), "role_unknown"),
    (lambda r: r.error("Q1", "has spaces"), "identifier_invalid"),
])
def test_recorder_refuses_unknown_or_repeated_questions(qs, call, code):
    labels, corpus = qs
    rec = Recorder(labels, corpus, run_id="r", observed=["model_input"])
    with pytest.raises(InputError) as err:
        call(rec)
    assert err.value.code == code


def test_recorder_needs_every_observed_stage_and_no_other(qs):
    labels, corpus = qs
    rec = Recorder(labels, corpus, run_id="r")
    with pytest.raises(ValueError, match="pass \\[\\] if it held nothing"):
        rec.record("Q1", retrieved=[])
    only_input = Recorder(labels, corpus, run_id="r", observed=["model_input"])
    with pytest.raises(ValueError, match="unobserved"):
        only_input.record("Q1", retrieved=[], model_input="x")


def test_an_error_keeps_a_code_and_no_message(tmp_path, qs):
    labels, corpus = qs
    rec = Recorder(labels, corpus, run_id="r", observed=["model_input"])
    rec.error("Q1", "timeout")
    rec.write(tmp_path / "r.jsonl")
    assert load_run(tmp_path / "r.jsonl").queries["Q1"].error_code == "timeout"


# ---------------------------------------------------------------- captures


def test_a_capture_gives_the_same_run_as_recording_directly(tmp_path, qs):
    labels, corpus = qs
    rec = Recorder(labels, corpus, run_id="cand", system={"top_k": 3})
    rec.record("Q1", retrieved=[Segment("policy/refunds.md", 0, 40, rank=1)],
               model_input=["Refunds: " + corpus["policy/refunds.md"], Segment.of_text("cut", truncated=True)])
    rec.record("Q2", role="support", retrieved=[], model_input=[])
    rec.error("Q3", "timeout")
    rec.write(tmp_path / "direct.jsonl")
    rec.write_capture(tmp_path / "capture.jsonl")
    assert main(["import-capture", str(tmp_path / "capture.jsonl"), "--labels", str(QS / "labels.json"),
                 "--corpus", str(QS / "corpus"), "--out", str(tmp_path / "imported.jsonl")]) == 0
    assert (tmp_path / "imported.jsonl").read_bytes() == (tmp_path / "direct.jsonl").read_bytes()
    assert read_capture(tmp_path / "capture.jsonl", labels, corpus).query_ids == ["Q1", "Q2", "Q3"]


@pytest.mark.parametrize("line", [
    {"kind": "query", "query_id": "Q1", "status": "ok", "stages": {"retrieved": None, "model_input": "text"}},
    {"kind": "query", "query_id": "Q1", "status": "ok", "stages": {"retrieved": None, "model_input": [{}]}},
    {"kind": "query", "query_id": "Q1", "status": "ok", "stages": {"retrieved": [], "model_input": []}},
    {"kind": "query", "query_id": "Q1", "status": "ok",
     "stages": {"retrieved": None, "model_input": [{"text": "Salary band 6", "extra": 1}]}},
    {"kind": "query", "query_id": "Q1", "status": "ok",
     "stages": {"retrieved": None, "model_input": [{"source": "../etc/x", "text": "Salary band 6"}]}},
])
def test_a_bad_capture_is_refused_without_printing_its_text(tmp_path, capsys, line):
    head = {"kind": "header", "format": "leakdiff.capture/1", "run_id": "r", "system": {},
            "stages": {"retrieved": "unobserved", "model_input": "observed"}}
    path = tmp_path / "capture.jsonl"
    path.write_text(json.dumps(head) + "\n" + json.dumps(line) + "\n", encoding="utf-8")
    code = main(["import-capture", str(path), "--labels", str(QS / "labels.json"), "--out", str(tmp_path / "r.jsonl")])
    err = capsys.readouterr().err
    assert code == 2 and err.startswith("leakdiff: ") and "Salary" not in err and "etc" not in err


# ---------------------------------------------------------------- compare_files and --json -


def test_compare_json_dash_prints_the_json_report_only(capsys):
    code = main(["compare", str(QS / "baseline.jsonl"), str(QS / "new-exposure.jsonl"),
                 "--labels", str(QS / "labels.json"), "--json", "-"])
    out = capsys.readouterr().out
    assert code == 1
    printed = json.loads(out)
    assert printed == compare_files(QS / "baseline.jsonl", QS / "new-exposure.jsonl", QS / "labels.json")
    assert "## LeakDiff" not in out


def test_compare_files_raises_where_the_command_line_exits_2(tmp_path):
    with pytest.raises(InputError) as err:
        compare_files(tmp_path / "missing.jsonl", QS / "baseline.jsonl", QS / "labels.json")
    assert err.value.code == "run_missing"


# ---------------------------------------------------------------- the loader


@pytest.mark.parametrize("item, ok", [
    ({"item_id": "t#r1", "text_only": True, "rank": 1, "chars": 3}, True),
    ({"item_id": "t#r1", "text_only": True, "truncated": True, "unchecked": True}, True),
    ({"item_id": "t#r1", "text_only": False}, False),
    ({"item_id": "s-0123456789abcdef#r1", "text_only": True}, False),
    ({"item_id": "t#r1", "text_only": True, "unverified": True}, False),
    ({"item_id": "t#r1", "text_only": True, "source_id": "s-0123456789abcdef"}, False),
    ({"item_id": "s-0123456789abcdef#r1", "source_id": "s-0123456789abcdef", "unchecked": True}, False),
    ({"item_id": "s-0123456789abcdef#r1", "source_id": "s-0123456789abcdef", "truncated": True}, True),
    ({"item_id": "t#r1", "text_only": True, "truncated": "yes"}, False),
])
def test_the_loader_accepts_only_well_formed_text_items(tmp_path, item, ok):
    head = json.loads((QS / "baseline.jsonl").read_text(encoding="utf-8").splitlines()[0])
    stage = {"observed": True, "items": [item], "fields": [], "records": [], "evidence": [], "chars": 3}
    line = {"kind": "query", "query_id": "Q1", "status": "ok", "stages": {"retrieved": stage, "model_input": stage}}
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(head) + "\n" + json.dumps(line) + "\n", encoding="utf-8")
    if ok:
        load_run(path)
    else:
        with pytest.raises(InputError) as err:
            load_run(path)
        assert err.value.code == "run_invalid"


def test_the_python_api_page_example_runs_and_prints_what_the_page_says(tmp_path, monkeypatch, capsys):
    import re
    import shutil
    page = (ROOT / "docs" / "python-api.md").read_text(encoding="utf-8")
    code = re.findall(r"```python\n(.*?)```", page, re.S)
    assert len(code) == 1
    shutil.copy(QS / "labels.json", tmp_path / "labels.json")
    shutil.copytree(QS / "corpus", tmp_path / "corpus")
    monkeypatch.chdir(tmp_path)
    exec(code[0], {})  # noqa: S102 - the page's own example, run on a copy of the quickstart
    printed = capsys.readouterr().out.strip()
    claimed = re.search(r"It prints `(.*?)`", page).group(1)  # type: ignore[union-attr]
    assert printed == claimed


def test_a_text_item_id_never_carries_the_callers_own_name(tmp_path, qs):
    labels, corpus = qs
    rec = Recorder(labels, corpus, run_id="r", observed=["model_input"])
    rec.record("Q1", model_input=[Segment.of_text("hello", item_id="Salary-band-6", rank=4)])
    rec.write(tmp_path / "r.jsonl")
    assert "Salary" not in (tmp_path / "r.jsonl").read_text(encoding="utf-8")
    assert load_run(tmp_path / "r.jsonl").queries["Q1"].stages["model_input"].items[0]["item_id"] == "t#r4"


@pytest.mark.parametrize("margin", [-1, -2])
@pytest.mark.parametrize("fail_on_review", [False, True])
def test_compare_files_refuses_a_negative_margin(margin, fail_on_review):
    # Decision 19: the same rule as `leakdiff compare --unnecessary-margin`.
    with pytest.raises(InputError) as err:
        compare_files(QS / "baseline.jsonl", QS / "baseline.jsonl", QS / "labels.json",
                      unnecessary_margin=margin, fail_on_review=fail_on_review)
    assert err.value.code == "argument_invalid"


@pytest.mark.parametrize("margin", [0, 1, 2])
def test_compare_files_keeps_results_for_a_margin_of_zero_or_more(margin):
    for candidate, outcome in (("baseline", "pass"), ("new-exposure", "block"), ("incomplete", "incomplete")):
        report = compare_files(QS / "baseline.jsonl", QS / f"{candidate}.jsonl", QS / "labels.json",
                               unnecessary_margin=margin, fail_on_review=True)
        assert report["outcome"] == outcome
        assert report["unnecessary_margin"] == margin
