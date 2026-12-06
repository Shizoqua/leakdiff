from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import fixturegen  # noqa: E402
from need2know import runs  # noqa: E402
from need2know.boundary import ContextPolicy, build_context  # noqa: E402
from need2know.labels import parse_labels  # noqa: E402
from need2know.occurrence import Segment  # noqa: E402

ALL = list(fixturegen.QUESTIONS)

# A sensible baseline: each query retrieves what it needs and a little extra.
BASELINE = {
    "T1": ["policy/refunds.txt", "notes/team-lunch.txt"],
    "T2": ["billing/acme-contact.txt"],
    "T3": ["notes/team-lunch.txt"],
    "T4": ["hr/alys-varrow.txt"],
    "T5": ["support/ticket-0001.txt", "policy/refunds.txt"],
}


class Fixture:
    def __init__(self, tmp: Path):
        self.dir = fixturegen.write(tmp / "fx")
        self.corpus = dict(fixturegen.CORPUS)
        self.labels = parse_labels(fixturegen.labels())
        self.labels_path = self.dir / "labels.json"
        self.tmp = tmp

    def seg(self, path: str, rank: int = 1, start: int | None = None, end: int | None = None) -> Segment:
        text = self.corpus[path]
        s = 0 if start is None else start
        e = len(text) if end is None else end
        return Segment(source=path, start=s, end=e, item_id=f"{path}#{s}-{e}", rank=rank)

    def segs(self, paths: list[str]) -> list[Segment]:
        return [self.seg(p, i) for i, p in enumerate(paths, start=1)]

    def run(self, name: str, retrieved: dict[str, Any], model_input: dict[str, Any] | None = None,
            policy: ContextPolicy | None = None, observe_model_input: bool = False,
            system: dict[str, Any] | None = None) -> Path:
        """Write a run. Values per query: list of paths, [] for observed-empty, 'missing', 'error'.

        With ``policy`` the model input is built by the mock model boundary from the retrieved items.
        """
        observe_mi = observe_model_input or policy is not None or model_input is not None
        lines = []
        for tid in ALL:
            value = retrieved.get(tid, "missing")
            if value == "missing":
                continue
            if value == "error":
                lines.append(runs.query_line(tid, {}, status="error", error_code="timeout"))
                continue
            ret = self.segs(value)
            if not observe_mi:
                mi = None
            elif model_input is not None and tid in model_input:
                mi = self.segs(model_input[tid])
            else:
                mi = build_context(ret, policy or ContextPolicy())
            stages = {"retrieved": runs.stage_record(ret, self.labels, self.corpus),
                      "model_input": runs.stage_record(mi, self.labels, self.corpus)}
            lines.append(runs.query_line(tid, stages))
        head = runs.header(name, self.labels, {"retrieved": runs.OBSERVED,
                                               "model_input": runs.OBSERVED if observe_mi else runs.UNOBSERVED},
                           system or {"retriever": "fixture"})
        path = self.tmp / f"{name}.jsonl"
        runs.write_run(path, head, lines)
        return path


@pytest.fixture
def fx(tmp_path: Path) -> Fixture:
    return Fixture(tmp_path)


@pytest.fixture
def baseline() -> dict[str, list[str]]:
    return {k: list(v) for k, v in BASELINE.items()}
