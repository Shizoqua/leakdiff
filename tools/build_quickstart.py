"""Write the data files in examples/quickstart/ from the demo in the package.

    python tools/build_quickstart.py

Writes the corpus, labels.json, questions.json, settings.json and the five run files. A test does
the same and fails if a committed file differs, so the example and `leakdiff demo` cannot drift apart.
record_run.py and README.md in that folder are written by hand and are not touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

from leakdiff import demo

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "examples" / "quickstart"


def build(target: Path) -> list[Path]:
    """Write every generated file under target and return their paths."""
    written = []
    for source, text in demo.CORPUS.items():
        path = target / "corpus" / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    demo.write_files(target)
    names = ["labels.json", "questions.json", "settings.json", "baseline.jsonl"]
    names += [f"{scenario.name}.jsonl" for scenario in demo.SCENARIOS]
    return written + [target / name for name in names]


def main(argv: list[str]) -> int:
    for path in build(Path(argv[1]) if len(argv) > 1 else TARGET):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
