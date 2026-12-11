"""Record one run of a small retrieval pipeline, at the point where the model would be called.

    python examples/quickstart/record_run.py --out baseline.jsonl
    python examples/quickstart/record_run.py --out new-exposure.jsonl --top-k 4

A simulated support assistant retrieves documents for the questions in questions.json. No model is
called and no answers are graded. The text that would be sent to a model is recorded as the
simulated model input.

To record your own pipeline, replace two functions:

    retrieve()      your retriever
    build_prompt()  your prompt assembly, with its filters and limits

Leave the recorder call where it is: after all filtering, exactly where the model call would be.

Everything here is made up. This file needs LeakDiff and the Python standard library, nothing else.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from leakdiff import runs
from leakdiff.boundary import BoundaryRecorder, ContextPolicy, build_context
from leakdiff.labels import load_labels
from leakdiff.occurrence import Segment

HERE = Path(__file__).resolve().parent
BUDGET_CHARS = 4000
WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> set[str]:
    return set(WORD.findall(text.lower()))


def retrieve(question: str, corpus: dict[str, str], top_k: int) -> list[Segment]:
    """REPLACE 1 of 2: your retriever.

    This one counts the words a question and a document share, breaks ties by path, and keeps the
    top_k documents. Return one Segment for each item your retriever returns, with its source path
    and its position in that source.
    """
    asked = words(question)
    ranked = sorted(corpus, key=lambda source: (-len(asked & words(corpus[source])), source))
    return [Segment(source, 0, len(corpus[source]), item_id=f"r{position}", rank=position)
            for position, source in enumerate(ranked[:top_k], start=1)]


def build_prompt(retrieved: list[Segment]) -> list[Segment]:
    """REPLACE 2 of 2: your prompt assembly.

    This one keeps the retrieved text in rank order up to a character limit. Yours may also drop
    documents a role may not open, remove duplicates or reorder. Return what is left.
    """
    return build_context(retrieved, ContextPolicy(char_budget=BUDGET_CHARS))


def load_corpus(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(folder.rglob("*")) if path.is_file()}


def main() -> int:
    p = argparse.ArgumentParser(description="Record one run of the quickstart pipeline.")
    p.add_argument("--out", required=True, type=Path, help="the run file to write")
    p.add_argument("--run-id", help="a name for the run (default: the file name without .jsonl)")
    p.add_argument("--top-k", type=int, help="documents to keep for each question (default: from the settings file)")
    p.add_argument("--skip", action="append", default=[], metavar="QUERY_ID",
                   help="leave a question out, to see what an incomplete run looks like (repeatable)")
    p.add_argument("--data", type=Path, default=HERE,
                   help="folder holding corpus/, labels.json and questions.json (default: this folder)")
    p.add_argument("--settings", type=Path, help="settings file (default: settings.json in the data folder)")
    args = p.parse_args()

    labels = load_labels(args.data / "labels.json")
    corpus = load_corpus(args.data / "corpus")
    questions = json.loads((args.data / "questions.json").read_text(encoding="utf-8"))
    settings = json.loads((args.settings or args.data / "settings.json").read_text(encoding="utf-8"))
    top_k = args.top_k if args.top_k is not None else settings["top_k"]

    recorder = BoundaryRecorder()
    lines = []
    for query_id, question in questions.items():
        if query_id in args.skip:
            continue
        retrieved = retrieve(question, corpus, top_k)
        prompt = build_prompt(retrieved)
        # RECORD HERE: the last step before the model call, after every filter and limit.
        recorder.send(query_id, prompt)
        # A real application would now call its model with the question and the prompt.
        lines.append(runs.query_line(query_id, {
            "retrieved": runs.stage_record(retrieved, labels, corpus),
            "model_input": runs.stage_record(recorder.received[query_id], labels, corpus),
        }))

    head = runs.header(args.run_id or args.out.stem, labels,
                       {"retrieved": runs.OBSERVED, "model_input": runs.OBSERVED}, {"top_k": top_k})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    runs.write_run(args.out, head, lines)
    print(f"Wrote {args.out}: {len(lines)} of {len(questions)} questions, top_k {top_k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
