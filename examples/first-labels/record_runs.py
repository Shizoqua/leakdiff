"""Record a baseline run and a candidate run for the first-labels tutorial.

This stands in for your own retrieval pipeline. A contractor asks three questions. The pipeline
retrieves the top 2 documents, then a role filter drops any document the contractor may not open,
and what is left is sent to the model.

The baseline index holds the repairs policy and the tenant records. The candidate change adds the
shared inbox to the index, so more questions can be answered. The role filter still works: the
contractor may open the shared inbox. But one email in it repeats a tenant's name and phone number.

    python examples/first-labels/record_runs.py OUT_DIR [LABELS]

Everything here is made up.
"""
from __future__ import annotations

import sys
from pathlib import Path

from leakdiff import runs
from leakdiff.boundary import BoundaryRecorder, ContextPolicy, build_context
from leakdiff.labels import load_labels
from leakdiff.occurrence import Segment

HERE = Path(__file__).resolve().parent
CORPUS_DIR = HERE / "corpus"

# Which folders each role may open. This is the document-level access control a real system has.
ACCESS = {"contractor": ("policy/", "shared/")}

# What the retriever ranks for each question over the full index, best first.
RANKED = {
    "Q1": ["policy/repairs.md", "shared/inbox-november.md", "tenants/t08.md"],
    "Q2": ["shared/inbox-november.md", "tenants/t08.md", "policy/repairs.md"],
    "Q3": ["policy/repairs.md", "tenants/t08.md", "shared/inbox-november.md"],
}
ROLE = "contractor"
TOP_K = 2


def load_corpus() -> dict[str, str]:
    return {p.relative_to(CORPUS_DIR).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(CORPUS_DIR.rglob("*")) if p.is_file()}


def record(path: Path, run_id: str, index_name: str, indexed: tuple[str, ...], labels, corpus) -> None:
    recorder = BoundaryRecorder()
    lines = []
    for qid, ranked in RANKED.items():
        in_index = [src for src in ranked if src.startswith(indexed)][:TOP_K]
        # Give each item its position AND its text: span labels use the position, text labels the text.
        retrieved = [Segment(src, 0, len(corpus[src]), text=corpus[src], item_id=f"r{rank}", rank=rank)
                     for rank, src in enumerate(in_index, start=1)]
        denied = frozenset(src for src in in_index if not src.startswith(ACCESS[ROLE]))
        recorder.send(qid, build_context(retrieved, ContextPolicy(deny_sources=denied)))
        lines.append(runs.query_line(qid, {
            "retrieved": runs.stage_record(retrieved, labels, corpus),
            "model_input": runs.stage_record(recorder.received[qid], labels, corpus),
        }))
    head = runs.header(run_id, labels, {"retrieved": runs.OBSERVED, "model_input": runs.OBSERVED},
                       {"retriever": "other", "top_k": TOP_K, "role_filter": True, "index": index_name})
    runs.write_run(path, head, lines)


def main(argv: list[str]) -> int:
    out = Path(argv[1] if len(argv) > 1 else "first-labels-runs")
    labels_path = Path(argv[2]) if len(argv) > 2 else HERE / "labels.json"
    out.mkdir(parents=True, exist_ok=True)
    labels = load_labels(labels_path)
    corpus = load_corpus()
    record(out / "baseline.jsonl", "without-inbox", "index-v1", ("policy/", "tenants/"), labels, corpus)
    record(out / "candidate.jsonl", "with-inbox", "index-v2", ("policy/", "tenants/", "shared/"), labels, corpus)
    print(f"Wrote {out / 'baseline.jsonl'} and {out / 'candidate.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
