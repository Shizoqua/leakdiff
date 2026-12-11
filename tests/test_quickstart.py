"""examples/quickstart/ holds the files `leakdiff demo` writes, and its recorder reproduces them."""
from __future__ import annotations

import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from leakdiff import demo
from leakdiff.cli import main
from leakdiff.labels import load_labels
from leakdiff.runs import check_against_labels, load_run

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "quickstart"
BUILDER = ROOT / "tools" / "build_quickstart.py"
RUNS = ["baseline", *(scenario.name for scenario in demo.SCENARIOS)]
BY_HAND = {"README.md", "record_run.py", "ci_check.py"}

pytestmark = pytest.mark.skipif(not EXAMPLE.is_dir(), reason="examples/ is only in a repository checkout")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _builder():
    spec = importlib.util.spec_from_file_location("build_quickstart", BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _record(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(EXAMPLE / "record_run.py"), *args], cwd=cwd,
                          capture_output=True, text=True, timeout=120)


def test_committed_files_are_what_the_demo_writes(tmp_path):
    built = _builder().build(tmp_path / "built")
    for path in built:
        relative = path.relative_to(tmp_path / "built")
        assert _text(EXAMPLE / relative) == _text(path), f"run tools/build_quickstart.py and commit {relative}"
    committed = {p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts}
    expected = {p.relative_to(tmp_path / "built").as_posix() for p in built} | BY_HAND
    assert committed == expected


def test_demo_command_writes_the_committed_run_files(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path / "demo")]) == 0
    capsys.readouterr()
    for name in ["labels.json", "questions.json", "settings.json", *(f"{run}.jsonl" for run in RUNS)]:
        assert _text(tmp_path / "demo" / name) == _text(EXAMPLE / name)


@pytest.mark.parametrize("run, extra", [
    ("baseline", []), ("safe-change", ["--top-k", "3"]), ("new-exposure", ["--top-k", "4"]),
    ("lost-evidence", ["--top-k", "1"]), ("incomplete", ["--top-k", "3", "--skip", "Q3"])])
def test_record_run_reproduces_each_committed_run_file(run, extra, tmp_path):
    done = _record(["--out", str(tmp_path / f"{run}.jsonl"), *extra], tmp_path)
    assert done.returncode == 0, done.stderr
    assert _text(tmp_path / f"{run}.jsonl") == _text(EXAMPLE / f"{run}.jsonl")


def test_committed_run_files_load_with_the_real_parser():
    labels = load_labels(EXAMPLE / "labels.json")
    for run in RUNS:
        check_against_labels(load_run(EXAMPLE / f"{run}.jsonl", run), labels, run)


@pytest.mark.parametrize("run, code", [("safe-change", 0), ("new-exposure", 1), ("lost-evidence", 1), ("incomplete", 2)])
def test_committed_run_files_compare_as_advertised(run, code, capsys):
    assert main(["compare", str(EXAMPLE / "baseline.jsonl"), str(EXAMPLE / f"{run}.jsonl"),
                 "--labels", str(EXAMPLE / "labels.json"), "--quiet"]) == code
    capsys.readouterr()


def test_recorder_is_placed_after_prompt_assembly_and_marks_what_to_replace():
    script = _text(EXAMPLE / "record_run.py")
    assert "REPLACE 1 of 2: your retriever" in script and "REPLACE 2 of 2: your prompt assembly" in script
    body = script[script.index("def main()"):]
    assert body.index("retrieve(") < body.index("build_prompt(") < body.index("RECORD HERE") < body.index("recorder.record(")
    assert "leakdiff.demo" not in script, "the recorder must stand on its own"


def test_recorder_takes_trusted_data_and_candidate_settings_from_different_folders(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"top_k": 4}), encoding="utf-8")
    done = _record(["--out", str(tmp_path / "new-exposure.jsonl"), "--data", str(EXAMPLE),
                    "--settings", str(tmp_path / "settings.json")], tmp_path)
    assert done.returncode == 0, done.stderr
    assert _text(tmp_path / "new-exposure.jsonl") == _text(EXAMPLE / "new-exposure.jsonl")


def test_commands_in_the_example_readme_give_the_results_written_beside_them(tmp_path, capsys):
    """Each command line in the README is run in a copy of the repository layout."""
    work = tmp_path / "repo"
    shutil.copytree(EXAMPLE, work / "examples" / "quickstart", ignore=shutil.ignore_patterns("__pycache__"))
    readme = _text(EXAMPLE / "README.md")
    lines = [line for block in re.findall(r"```bash\n(.*?)```", readme, re.S) for line in block.splitlines() if line.strip()]
    compared = 0
    for line in lines:
        command, _, note = line.partition("#")
        argv = shlex.split(command)
        if argv[:2] == ["python", "examples/quickstart/record_run.py"]:
            done = subprocess.run([sys.executable, *argv[1:]], cwd=work, capture_output=True, text=True, timeout=120)
            assert done.returncode == 0, done.stderr
        elif argv[:2] == ["leakdiff", "compare"]:
            done = subprocess.run([sys.executable, "-m", "leakdiff", *argv[1:], "--quiet"], cwd=work,
                                  capture_output=True, text=True, timeout=120)
            expected = re.search(r"(PASS|BLOCK|INCOMPLETE), exit (\d)", note)
            assert expected, f"the README gives no result beside: {command}"
            assert done.returncode == int(expected.group(2)), command
            assert {"PASS": 0, "BLOCK": 1, "INCOMPLETE": 2}[expected.group(1)] == done.returncode
            compared += 1
        else:
            assert argv[:2] in (["python", "-m"], ["leakdiff", "demo"]), f"untested command in the README: {command}"
    assert compared == 4
    for run in RUNS:
        assert _text(work / "runs" / f"{run}.jsonl") == _text(EXAMPLE / f"{run}.jsonl")
