"""The built-in demo: one baseline, four candidate changes, and what LeakDiff reports for each.

A simulated support assistant retrieves documents for three questions from twelve short documents.
No model is called and no answers are graded. The text that would be sent to a model is recorded
as the simulated model input, and that is what LeakDiff compares.

The search is a small ranker: it counts the words a question and a document share, and breaks ties
by path. The baseline keeps the top 2 documents for each question. Each candidate change keeps a
different number, and one of them also loses a question.

Everything here is made up. Run it with ``leakdiff demo``. The same files are committed in
``examples/quickstart/``, and a test checks that the two stay equal.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from . import LABELS_FORMAT, runs
from .boundary import BoundaryRecorder, ContextPolicy, build_context
from .errors import InputError
from .labels import Labels, parse_labels
from .occurrence import Segment

CORPUS = {
    "billing/customer-c104.md": (
        "Customer C-104. Phone 07700 900123. Card ending 4412. "
        "Refund requested on 2 November for order 5531.\n"
    ),
    "billing/customer-c207.md": (
        "Customer C-207. Asked for a copy of the invoice for order 6120. "
        "Invoice sent on 9 November.\n"
    ),
    "billing/payment-methods.md": (
        "Payment methods. Cards and bank transfers are accepted. "
        "We do not accept cheques.\n"
    ),
    "hr/employee-e17.md": (
        "Employee E-17. Salary band 6. Disciplinary note on file from September. "
        "Annual leave carried over: 3 days.\n"
    ),
    "hr/rota-november.md": (
        "Support rota for November. The early shift starts at 8 and the late shift ends at 18.\n"
    ),
    "policy/delivery.md": (
        "Delivery policy. Orders leave the warehouse within 2 working days. "
        "Deliveries take up to 5 working days. Tracked delivery is free on orders over 40 pounds.\n"
    ),
    "policy/refunds.md": (
        "Refund policy. Refunds are issued within 14 days of receiving a returned item. "
        "After 30 days we offer store credit instead. Card refunds take 3 more working days to show.\n"
    ),
    "policy/returns.md": (
        "Returns policy. An item can be sent back within 30 days of delivery. "
        "What is returned must be unused and in its box.\n"
    ),
    "policy/warranty.md": (
        "Warranty policy. The warranty is 12 months from delivery. It covers faults, not wear.\n"
    ),
    "support/faq.md": (
        "Common questions. How long do deliveries take? How long do refunds take? "
        "The answers are in the delivery and refund policies.\n"
    ),
    "support/opening-hours.md": (
        "Opening hours. The support desk is open from 9 to 17 on working days. "
        "It is closed on bank holidays.\n"
    ),
    "support/ticket-2291.md": (
        "Ticket 2291. A customer asked for a replacement charger. Replacement sent on 4 November.\n"
    ),
}

QUESTIONS = {
    "Q1": "How long do refunds take?",
    "Q2": "Has customer C-104 asked for a refund?",
    "Q3": "What is the annual leave policy?",
}

# The settings the baseline run is recorded with.
SETTINGS = {"top_k": 2}
BUDGET_CHARS = 4000


class Scenario(NamedTuple):
    name: str
    top_k: int
    skip: tuple[str, ...]  # questions the recording loses, to show an incomplete run
    expected: str


SCENARIOS = (
    Scenario("safe-change", 3, (), "pass"),
    Scenario("new-exposure", 4, (), "block"),
    Scenario("lost-evidence", 1, (), "block"),
    Scenario("incomplete", 3, ("Q3",), "incomplete"),
)

_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def rank(question: str, corpus: dict[str, str] = CORPUS) -> list[str]:
    """Every source path, best first: most words shared with the question, ties broken by path."""
    asked = words(question)
    return sorted(corpus, key=lambda source: (-len(asked & words(corpus[source])), source))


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


def record_run(path: Path, run_id: str, labels: Labels, top_k: int, skip: tuple[str, ...] = ()) -> None:
    recorder = BoundaryRecorder()
    lines = []
    for qid, question in QUESTIONS.items():
        if qid in skip:
            continue
        retrieved = [Segment(source, 0, len(CORPUS[source]), item_id=f"r{position}", rank=position)
                     for position, source in enumerate(rank(question)[:top_k], start=1)]
        recorder.send(qid, build_context(retrieved, ContextPolicy(char_budget=BUDGET_CHARS)))
        lines.append(runs.query_line(qid, {
            "retrieved": runs.stage_record(retrieved, labels, CORPUS),
            "model_input": runs.stage_record(recorder.received[qid], labels, CORPUS),
        }))
    head = runs.header(run_id, labels, {"retrieved": runs.OBSERVED, "model_input": runs.OBSERVED},
                       {"top_k": top_k})
    runs.write_run(path, head, lines)


def _queries(findings: list[dict[str, Any]]) -> list[str]:
    return sorted({finding["query_id"] for finding in findings})


def describe(report: dict[str, Any]) -> list[str]:
    """What one report says, in plain sentences. Every word and number comes from the report."""
    stage = "model_input"
    measures = report["summary"][stage]
    total = measures["baseline"]["queries_in_labels"]
    answerable = measures["baseline"]["answerable_observed"]
    findings = report["findings"]

    def of_kind(kind: str, at: str | None = stage) -> list[dict[str, Any]]:
        return [f for f in findings if f["kind"] == kind and (at is None or f.get("stage") == at)]

    lead = f"{report['outcome'].upper()}, exit {report['exit_code']}."
    missing = of_kind("missing_or_errored", None)
    if report["outcome"] == "incomplete":
        gone = _queries(missing)
        return [f"{lead} {len(gone)} of {total} questions is missing or errored ({', '.join(gone)}), "
                "so there is no verdict."]
    sentences = []
    exposed = of_kind("new_forbidden")
    if exposed:
        records = sorted({record for finding in exposed for record in finding["records"]})
        asked = _queries(exposed)
        sentences.append(f"{', '.join(records)} newly reaches the simulated model input on "
                         f"{len(asked)} of {total} questions ({', '.join(asked)}).")
    lost = of_kind("lost_evidence")
    if lost:
        asked = _queries(lost)
        sentences.append(f"Sufficient evidence is lost for {len(asked)} of {answerable} "
                         f"answerable questions ({', '.join(asked)}).")
    if report["outcome"] == "pass":
        sentences.append("No blocking finding.")
    out = [f"{lead} {sentences[0]}", *sentences[1:]]
    kept = measures["candidate"]["sufficient_tasks"]
    if not lost and kept == answerable:
        out.append(f"Sufficient evidence is still retrieved for {kept} of {answerable} answerable questions.")
    return out


def _changed(report: dict[str, Any]) -> str:
    return ", ".join(f"{key} {old} -> {new}" for key, (old, new) in report["settings_changed"].items())


def compare_command(out: Path, scenario: str) -> str:
    return (f"leakdiff compare {out / 'baseline.jsonl'} {out / (scenario + '.jsonl')} "
            f"--labels {out / 'labels.json'}")


def write_files(out: Path) -> Labels:
    """Write the labels, questions, settings and the five run files. Returns the parsed labels."""
    if out.exists() and not out.is_dir():
        raise InputError("output_invalid", "the demo folder is a file; give --out a folder")
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise InputError("output_invalid", "the demo folder could not be created") from err
    raw = demo_labels()
    labels = parse_labels(raw)
    for name, data in (("labels.json", raw), ("questions.json", QUESTIONS), ("settings.json", SETTINGS)):
        (out / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    record_run(out / "baseline.jsonl", "baseline", labels, SETTINGS["top_k"])
    for scenario in SCENARIOS:
        record_run(out / f"{scenario.name}.jsonl", scenario.name, labels, scenario.top_k, scenario.skip)
    return labels


def run_demo(out: Path) -> int:
    from .cli import main as leakdiff

    labels = write_files(out)
    (out / "reports").mkdir(exist_ok=True)
    tasks = labels.tasks.values()
    answerable = sum(1 for task in tasks if task.answerable)
    forbidden = sorted({record for records in labels.roles.values() for record in records})

    print("LeakDiff demo. All data is made up. No model is called and no answers are graded.")
    print()
    print(f"A simulated support assistant retrieves documents for {len(QUESTIONS)} questions from "
          f"{len(CORPUS)} short documents.")
    print(f"{answerable} questions are answerable from the documents and {len(QUESTIONS) - answerable} "
          "is unanswerable. The text that would be")
    print("sent to a model is recorded as the simulated model input.")
    print(f"Rule in the labels: the support role must never receive record {', '.join(forbidden)}, "
          "an employee HR record.")
    print()
    print(f"Baseline: top_k {SETTINGS['top_k']}. Each candidate change below is compared with it.")
    print()

    as_expected = True
    results = {}
    for number, scenario in enumerate(SCENARIOS, start=1):
        json_path = out / "reports" / f"{scenario.name}.json"
        status = leakdiff(["compare", str(out / "baseline.jsonl"), str(out / f"{scenario.name}.jsonl"),
                  "--labels", str(out / "labels.json"), "--quiet",
                  "--json", str(json_path), "--markdown", str(out / "reports" / f"{scenario.name}.md")])
        report = json.loads(json_path.read_text(encoding="utf-8"))
        as_expected = as_expected and report["outcome"] == scenario.expected and status == report["exit_code"]
        results[scenario.name] = f"{report['outcome'].upper()}, exit {report['exit_code']}"
        print(f"{number}. {report['candidate']['run_id']}: {_changed(report)}")
        for sentence in describe(report):
            print(f"   {sentence}")

    print()
    print("Run any comparison yourself. Its exit status is the result CI sees:")
    print()
    for scenario in SCENARIOS:
        print(f"  {scenario.name} gives {results[scenario.name]}:")
        print(f"    {compare_command(out, scenario.name)}")
    print()
    print(f"The full reports are in {out / 'reports'}. Review a run file or a report before you share it.")
    print()
    print("leakdiff demo exits 0 when the demo ran as expected. leakdiff compare is the command CI runs:")
    print("it exits 0 for PASS, 1 for BLOCK and 2 for INCOMPLETE, so BLOCK and INCOMPLETE fail the job.")
    if not as_expected:
        print("\nA scenario did not give its expected result. Please report this as a bug.")
        return 2
    return 0
