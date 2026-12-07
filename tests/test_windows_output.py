"""Output on consoles that can't encode every character, as Windows pipes and redirects often can't."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from leakdiff.cli import main
from leakdiff.report import to_markdown


def _leakdiff(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    """Run the CLI with stdout and stderr piped as cp1252, as a Windows pipe or redirect often is."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    return subprocess.run([sys.executable, "-m", "leakdiff", *args], cwd=cwd, env=env,
                          capture_output=True, timeout=120)


def test_demo_through_a_cp1252_pipe_blocks_without_crashing(tmp_path):
    done = _leakdiff(["demo", "--out", "demo"], tmp_path)
    assert b"Traceback" not in done.stderr, done.stderr.decode("cp1252", "replace")
    assert done.returncode == 0
    text = done.stdout.decode("cp1252")
    assert "## LeakDiff: BLOCK" in text and "Result: BLOCK" in text
    assert "`top_k` 2 -> 3" in text


def test_compare_through_a_cp1252_pipe_exits_1_for_block_not_for_a_crash(tmp_path):
    assert _leakdiff(["demo", "--out", "demo"], tmp_path).returncode == 0
    done = _leakdiff(["compare", "demo/baseline.jsonl", "demo/candidate.jsonl", "--labels", "demo/labels.json"],
                     tmp_path)
    assert b"Traceback" not in done.stderr, done.stderr.decode("cp1252", "replace")
    assert done.returncode == 1
    assert "## LeakDiff: BLOCK" in done.stdout.decode("cp1252")


def test_characters_the_console_cannot_encode_are_replaced(tmp_path):
    out = "demo-→-中"  # neither character exists in cp1252
    done = _leakdiff(["demo", "--out", out], tmp_path)
    assert b"Traceback" not in done.stderr, done.stderr.decode("cp1252", "replace")
    assert done.returncode == 0
    assert "Files written to demo-?-?" in done.stdout.decode("cp1252")


def test_markdown_report_encodes_in_cp1252(tmp_path, capsys):
    out = tmp_path / "demo"
    main(["demo", "--out", str(out)])
    capsys.readouterr()
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    to_markdown(report).encode("cp1252")

