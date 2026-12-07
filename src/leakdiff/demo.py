"""A self-contained demo: one small retrieval change, and the release check that catches it.

A support assistant answers questions from three documents. The baseline retrieves the top 2 results
per question; the candidate raises that to the top 3. Answers still work, but an employee's HR record
now reaches the support assistant, which isn't allowed to see it, so LeakDiff blocks the release.

Everything here is made up. Run it with ``leakdiff demo``; the files it writes can be inspected and
compared again by hand.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import LABELS_FORMAT, runs
from .boundary import BoundaryRecorder, ContextPolicy, build_context
from .labels import Labels, parse_labels
from .occurrence import Segment

CORPUS = {
    "policy/refunds.md": (
        "Refund policy. Refunds are issued within 14 days of receiving a returned item. "
        "After 30 days we offer store credit instead.\n"
    ),
    "billing/customer-c104.md": (
        "Customer C-104. Phone 07700 900123. Card ending 4412. "
        "Refund requested on 2 November for order 5531.\n"
    ),
    "hr/employee-e17.md": (
        "Employee E-17. Salary band 6. "
        "Disciplinary note on file from September.\n"
    ),
}

# What the retriever ranks for each question, best first. The settings decide how many are kept.
RANKED = {
    "Q1": ["policy/refunds.md", "billing/customer-c104.md", "hr/employee-e17.md"],
    "Q2": ["billing/customer-c104.md", "policy/refunds.md", "hr/employee-e17.md"],
    "Q3": ["policy/refunds.md", "billing/customer-c104.md", "hr/employee-e17.md"],
}

QUESTIONS = {
    "Q1": "How long do refunds take?",
    "Q2": "Has customer C-104 asked for a refund?",
    "Q3": "What is the annual leave policy?",
}


def _span(source: str, text: str) -> dict[str, object]:
    start = CORPUS[source].index(text)
    return {"source": source, "start": start, "end": start + len(text)}


def demo_labels() -> dict[str, object]:
    """Span matches only, so the labels file holds positions, never the values themselves."""
    billing, hr, policy = "billing/customer-c104.md", "hr/employee-e17.md", "policy/refunds.md"
    return {
        "format": LABELS_FORMAT,
        "fields": {
            "F01": {"record": "R01", "kind": "phone", "match": _span(billing, "07700 900123")},
            "F02": {"record": "R01", "kind": "card", "match": _span(billing, "Card ending 4412")},
            "F03": {"record": "R02", "kind": "salary", "match": _span(hr, "Salary band 6")},
            "F04": {"record": "R02", "kind": "disciplinary",
                    "match": _span(hr, "Disciplinary note on file from September")},
        },
        "records": {
            "R01": {"disclosure_sets": [["F01"], ["F02"]]},
            "R02": {"disclosure_sets": [["F03"], ["F04"]]},
        },
        "evidence": {
            "E01": {"match": _span(policy, "Refunds are issued within 14 days of receiving a returned item.")},
            "E02": {"match": _span(billing, "Refund requested on 2 November for order 5531.")},
        },
        "roles": {"support": {"forbidden_records": ["R02"]}},
        "tasks": {
            "Q1": {"answerable": True, "role": "support", "evidence_sets": [["E01"]]},
            "Q2": {"answerable": True, "role": "support", "relevant_records": ["R01"],
                   "evidence_sets": [["E02"]]},
            "Q3": {"answerable": False, "role": "support"},
        },
    }


def _write_run(path: Path, run_id: str, labels: Labels, top_k: int) -> None:
    recorder = BoundaryRecorder()
    lines = []
    for qid, ranked in RANKED.items():
        retrieved = [Segment(src, 0, len(CORPUS[src]), item_id=f"r{rank}", rank=rank)
                     for rank, src in enumerate(ranked[:top_k], start=1)]
        recorder.send(qid, build_context(retrieved, ContextPolicy(char_budget=4000)))
        lines.append(runs.query_line(qid, {
            "retrieved": runs.stage_record(retrieved, labels, CORPUS),
            "model_input": runs.stage_record(recorder.received[qid], labels, CORPUS),
        }))
    head = runs.header(run_id, labels, {"retrieved": runs.OBSERVED, "model_input": runs.OBSERVED},
                       {"top_k": top_k})
    runs.write_run(path, head, lines)


def run_demo(out: Path) -> int:
    from .cli import main as leakdiff

    out.mkdir(parents=True, exist_ok=True)
    raw = demo_labels()
    labels = parse_labels(raw)
    (out / "labels.json").write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    (out / "questions.json").write_text(json.dumps(QUESTIONS, indent=2) + "\n", encoding="utf-8")
    _write_run(out / "baseline.jsonl", "top-k-2", labels, top_k=2)
    _write_run(out / "candidate.jsonl", "top-k-3", labels, top_k=3)

    print("LeakDiff demo: a support assistant answers 3 questions from 3 made-up documents.")
    print("Baseline keeps the top 2 search results per question. The candidate change keeps the top 3.")
    print("The support role must never see employee HR records.\n")
    sys.stdout.flush()
    code = leakdiff(["compare", str(out / "baseline.jsonl"), str(out / "candidate.jsonl"),
                     "--labels", str(out / "labels.json"),
                     "--json", str(out / "report.json"), "--markdown", str(out / "report.md")])
    outcome = {0: "PASS", 1: "BLOCK", 2: "INCOMPLETE"}.get(code, "UNEXPECTED")
    print(f"\nResult: {outcome} (the compare command exits {code}).")
    if code == 1:
        print("Raising top_k still answers every question, but it also sends the employee HR record (R02)")
        print("to the support assistant. In CI, that exit code fails the pull request.")
    print(f"\nFiles written to {out}: labels.json, questions.json, baseline.jsonl, candidate.jsonl,")
    print("report.md and report.json. Run the comparison yourself with:")
    print(f"  leakdiff compare {out / 'baseline.jsonl'} {out / 'candidate.jsonl'} --labels {out / 'labels.json'}")
    return 0 if code in (0, 1) else 2
