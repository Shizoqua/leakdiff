"""examples/lightrag runs a real LightRAG app over the quickstart's made-up documents.

These tests run where LightRAG is installed: in CI, on the Python 3.14 jobs.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("lightrag", reason="needs LightRAG: pip install lightrag-hku, on Python 3.11 or newer")

from leakdiff import compare_files, headline  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "lightrag"
LABELS = ROOT / "examples" / "quickstart" / "labels.json"
SUPPORT = ["billing", "policy", "support"]
MODES = ["naive", "local", "global", "hybrid", "mix"]


def _run(tmp_path: Path, run_id: str, folders: list[str], mode: str | None = None) -> Path:
    out = tmp_path / f"{run_id}.jsonl"
    done = subprocess.run([sys.executable, str(EXAMPLE / "pipeline.py"), "--index", *folders,
                           *(["--mode", mode] if mode else []), "--run-id", run_id, "--out", str(out)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == \
        f"Wrote {out}: 3 questions, index {' '.join(sorted(folders))}, {mode or 'naive'} mode"
    return out


@pytest.mark.parametrize("mode", [None] + MODES[1:])
def test_indexing_the_hr_folder_blocks_and_the_same_folders_pass(tmp_path, mode):
    base = _run(tmp_path, "baseline", SUPPORT, mode)
    block = compare_files(base, _run(tmp_path, "candidate", SUPPORT + ["hr"], mode), LABELS)
    assert block["outcome"] == "block" and block["exit_code"] == 1
    assert {(f["query_id"], f["stage"]) for f in block["findings"] if f["kind"] == "new_forbidden"} == \
        {("Q3", "retrieved"), ("Q3", "model_input")}
    assert "R02" in json.dumps(block["findings"])
    passed = compare_files(base, _run(tmp_path, "again", list(reversed(SUPPORT)), mode), LABELS)
    assert passed["outcome"] == "pass" and passed["exit_code"] == 0
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    assert f"## LeakDiff: {headline(block)}\n" in readme


def _check(name: str, tmp_path: Path) -> None:
    """Run a check of tests/lightrag_tracing.py in its own Python process, so LightRAG's memory
    does not count towards the peak that test_stagec_and_scale.py measures in this one."""
    done = subprocess.run([sys.executable, str(ROOT / "tests" / "lightrag_tracing.py"), name, str(tmp_path)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stdout + done.stderr


def test_an_entity_in_the_prompt_counts_the_chunks_it_was_written_from(tmp_path):
    _check("tracing", tmp_path)


def test_a_source_chunk_that_cannot_be_found_makes_the_comparison_incomplete(tmp_path):
    _check("incomplete", tmp_path)


@pytest.mark.parametrize("mode", ["naive", "mix"])
def test_the_run_file_holds_no_document_text(tmp_path, mode):
    out = _run(tmp_path, "candidate", SUPPORT + ["hr"], mode).read_text(encoding="utf-8")
    for path in (ROOT / "examples" / "quickstart" / "corpus").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for start in range(0, len(text) - 20, 5):
            assert text[start:start + 20] not in out, path.name


def test_a_folder_with_no_documents_stops_the_run(tmp_path):
    done = subprocess.run([sys.executable, str(EXAMPLE / "pipeline.py"), "--index", "nothing-here",
                           "--run-id", "x", "--out", str(tmp_path / "x.jsonl")], capture_output=True, text=True,
                          timeout=300)
    assert done.returncode == 1 and "No documents in nothing-here" in done.stderr
    assert not (tmp_path / "x.jsonl").exists()
