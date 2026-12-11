"""Output on consoles that can't encode every character, and a test suite that loads on Windows."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from leakdiff.cli import main
from leakdiff.report import to_markdown

ROOT = Path(__file__).resolve().parents[1]


def _leakdiff(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    """Run the CLI with stdout and stderr piped as cp1252, as a Windows pipe or redirect often is."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    return subprocess.run([sys.executable, "-m", "leakdiff", *args], cwd=cwd, env=env,
                          capture_output=True, timeout=120)


def test_demo_through_a_cp1252_pipe_runs_without_crashing(tmp_path):
    done = _leakdiff(["demo", "--out", "demo"], tmp_path)
    assert b"Traceback" not in done.stderr, done.stderr.decode("cp1252", "replace")
    assert done.returncode == 0
    text = done.stdout.decode("cp1252")
    assert "BLOCK, exit 1. R02 newly reaches the simulated model input" in text
    assert "1. safe-change: top_k 2 -> 3" in text


def test_compare_through_a_cp1252_pipe_exits_1_for_block_not_for_a_crash(tmp_path):
    assert _leakdiff(["demo", "--out", "demo"], tmp_path).returncode == 0
    done = _leakdiff(["compare", "demo/baseline.jsonl", "demo/new-exposure.jsonl", "--labels", "demo/labels.json"],
                     tmp_path)
    assert b"Traceback" not in done.stderr, done.stderr.decode("cp1252", "replace")
    assert done.returncode == 1
    assert "## LeakDiff: BLOCK" in done.stdout.decode("cp1252")


def test_characters_the_console_cannot_encode_are_replaced(tmp_path):
    out = "demo-→-中"  # neither character exists in cp1252
    done = _leakdiff(["demo", "--out", out], tmp_path)
    assert b"Traceback" not in done.stderr, done.stderr.decode("cp1252", "replace")
    assert done.returncode == 0
    assert "The full reports are in demo-?-?" in done.stdout.decode("cp1252")


def test_markdown_report_encodes_in_cp1252(tmp_path, capsys):
    out = tmp_path / "demo"
    main(["demo", "--out", str(out)])
    capsys.readouterr()
    for name in ("safe-change", "new-exposure", "lost-evidence", "incomplete"):
        report = json.loads((out / "reports" / f"{name}.json").read_text(encoding="utf-8"))
        to_markdown(report).encode("cp1252")


def test_scale_tests_load_without_the_resource_module():
    code = (
        "import sys; sys.modules['resource'] = None\n"
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('scale', {str(ROOT / 'tests' / 'test_stagec_and_scale.py')!r})\n"
        "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)\n"
        "assert module.peak_rss_mb() is None\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
