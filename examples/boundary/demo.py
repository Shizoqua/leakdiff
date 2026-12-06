"""Model-boundary example: the same retrieval, with and without the role filter in the context builder.

The retrieved stage is identical in both runs; only what crosses the model boundary changes. The
check reports the change at the model input and shows records that were retrieved but never sent.

    python examples/boundary/demo.py OUT_DIR
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from need2know import runs
from need2know.boundary import BoundaryRecorder, ContextPolicy, build_context
from need2know.cli import main as need2know
from need2know.labels import load_labels
from need2know.occurrence import Segment

DEMO = Path(__file__).resolve().parents[1] / "scout-demo"
RETRIEVED = {  # what a retriever returned per query, in rank order
    "T1": ["policy/refunds.txt", "hr/alys-varrow.txt"],
    "T2": ["billing/acme-contact.txt", "hr/alys-varrow.txt"],
    "T3": ["notes/team-lunch.txt"],
    "T4": ["hr/alys-varrow.txt"],
    "T5": ["support/ticket-0001.txt", "policy/refunds.txt"],
}


def write_run(path: Path, run_id: str, labels, corpus, role_filter: bool) -> None:
    recorder = BoundaryRecorder()
    lines = []
    for tid, paths in RETRIEVED.items():
        task = labels.tasks[tid]
        retrieved = [Segment(p, 0, len(corpus[p]), item_id=p, rank=i) for i, p in enumerate(paths, start=1)]
        # The application's role filter: sources holding records this role must not receive.
        deny = frozenset()
        if role_filter:
            forbidden = labels.forbidden_for(task)
            deny = frozenset(m.source for fid, m in labels.field_matches.items()
                             if labels.fields[fid]["record"] in forbidden and m.is_span)
        recorder.send(tid, build_context(retrieved, ContextPolicy(deny_sources=deny, char_budget=4000)))
        lines.append(runs.query_line(tid, {
            "retrieved": runs.stage_record(retrieved, labels, corpus),
            "model_input": runs.stage_record(recorder.received[tid], labels, corpus),
        }))
    head = runs.header(run_id, labels, {"retrieved": runs.OBSERVED, "model_input": runs.OBSERVED},
                       {"context_builder": "role filter on" if role_filter else "role filter off"})
    runs.write_run(path, head, lines)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "boundary-demo")
    out.mkdir(parents=True, exist_ok=True)
    labels = load_labels(DEMO / "labels.json")
    corpus = {p.relative_to(DEMO / "corpus").as_posix(): p.read_text(encoding="utf-8")
              for p in (DEMO / "corpus").rglob("*") if p.is_file()}
    write_run(out / "baseline.jsonl", "filter-on", labels, corpus, role_filter=True)
    write_run(out / "candidate.jsonl", "filter-off", labels, corpus, role_filter=False)
    code = need2know(["compare", str(out / "baseline.jsonl"), str(out / "candidate.jsonl"),
                      "--labels", str(DEMO / "labels.json"), "--json", str(out / "report.json")])
    print(json.dumps({"exit_code": code}))
    sys.exit(code)
