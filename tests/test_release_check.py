"""End to end with real Hermes Scout: index, search, export, compare, for all three outcomes.

Uses the demo's local embeddings stand-in; skipped when hermes-scout isn't installed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "scout-demo"
SCRIPT = ROOT / "examples" / "github-actions" / "release_check.py"

# Installed commands such as hermes-scout live in the scripts folder. In a virtual environment
# that is the interpreter's own folder; in a plain Windows install it is a Scripts folder beside it.
# The check runs with only these folders on PATH, so a copy installed for another Python does not count.
SCRIPT_FOLDERS = list(dict.fromkeys([sysconfig.get_path("scripts"), str(Path(sys.executable).parent)]))

pytestmark = pytest.mark.skipif(shutil.which("hermes-scout", path=os.pathsep.join(SCRIPT_FOLDERS)) is None,
                                reason="hermes-scout is not installed for this Python")


@pytest.fixture(scope="module")
def server():
    sys.path.insert(0, str(DEMO))
    import fake_embeddings

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), fake_embeddings.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}/v1"
    httpd.shutdown()


def _env(tmp: Path, base_url: str) -> dict[str, str]:
    """A small environment for the release check that works on Linux, macOS and Windows.

    Only this Python's own and scripts folders and the system folders are on PATH, and home and cache folders
    point into the test's temporary folder. Windows also needs SYSTEMROOT to open network connections.
    """
    folders = list(SCRIPT_FOLDERS)
    env = {"SCOUT_BASE_URL": base_url, "HOME": str(tmp), "USERPROFILE": str(tmp),
           "XDG_CACHE_HOME": str(tmp / "cache")}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        folders.append(str(Path(env["SYSTEMROOT"]) / "System32"))
    else:
        folders += ["/usr/bin", "/bin"]
    env["PATH"] = os.pathsep.join(folders)
    return env


def _run(tmp: Path, base_url: str, baseline: dict | None, candidate: dict, *extra: str) -> subprocess.CompletedProcess:
    tmp.mkdir(parents=True, exist_ok=True)
    if baseline is not None:
        (tmp / "b.json").write_text(json.dumps(baseline), encoding="utf-8")
    (tmp / "c.json").write_text(json.dumps(candidate), encoding="utf-8")
    env = {**_env(tmp, base_url), "GITHUB_STEP_SUMMARY": str(tmp / "summary.md")}
    proc = subprocess.run([sys.executable, str(SCRIPT), "--corpus", str(DEMO / "corpus"),
                           "--labels", str(DEMO / "labels.json"), "--questions", str(DEMO / "questions.json"),
                           "--baseline-settings", str(tmp / "b.json"), "--candidate-settings", str(tmp / "c.json"),
                           "--work", str(tmp / "work"), *extra],
                          capture_output=True, text=True, env=env)
    assert "CANARY" not in proc.stdout + proc.stderr
    return proc


def _check(tmp: Path, base_url: str, baseline: dict, candidate: dict) -> tuple[int, Path, str]:
    proc = _run(tmp, base_url, baseline, candidate)
    return proc.returncode, tmp / "work", proc.stderr


def _summary(tmp: Path) -> str:
    return (tmp / "summary.md").read_text(encoding="utf-8")


def test_pass_block_and_incomplete(server, tmp_path):
    base = {"chunk_chars": 1200, "top_k": 2, "ranking": "semantic"}
    code, work, err = _check(tmp_path / "same", server, base, base)
    assert code == 0, err
    code, work, err = _check(tmp_path / "wider", server, base, {**base, "top_k": 4})
    assert code == 1, err
    report = json.loads((work / "report.json").read_text(encoding="utf-8"))
    assert report["finding_counts"].get("new_forbidden", 0) >= 1
    for path in work.rglob("*"):
        if path.is_file() and path.suffix in (".jsonl", ".json", ".md"):
            assert "CANARY" not in path.read_text(encoding="utf-8", errors="replace")
    assert not list(work.rglob("scout/*.json"))  # raw Scout outputs removed after export
    code, _, err = _check(tmp_path / "down", "http://127.0.0.1:1/v1", base, base)
    assert code == 2, err


def test_release_check_environment_finds_scout(tmp_path):
    env = _env(tmp_path, "http://127.0.0.1:1/v1")
    assert shutil.which("hermes-scout", path=env["PATH"]) is not None
    assert all(Path(folder).is_dir() for folder in env["PATH"].split(os.pathsep))


BASE = {"chunk_chars": 1200, "top_k": 2, "ranking": "semantic"}
COVERAGE = "retrieval checked; model input unobserved"


def test_every_compared_result_says_what_was_observed(server, tmp_path):
    same = _run(tmp_path / "same", server, BASE, BASE)
    assert same.returncode == 0, same.stderr
    assert f"LeakDiff release check: PASS ({COVERAGE})" in same.stdout
    assert f"## LeakDiff release check: PASS ({COVERAGE})" in _summary(tmp_path / "same")
    wider = _run(tmp_path / "wider", server, BASE, {**BASE, "top_k": 4})
    assert wider.returncode == 1, wider.stderr
    assert f"LeakDiff release check: BLOCK ({COVERAGE})" in wider.stdout
    summary = _summary(tmp_path / "wider")
    assert "- `leakdiff compare` exit status: 1" in summary and "- This step's exit status: 1" in summary
    assert "A pass here says nothing about that stage." in summary


def test_the_full_report_reaches_the_summary_only_when_asked(server, tmp_path):
    quiet = _run(tmp_path / "quiet", server, BASE, {**BASE, "top_k": 4})
    assert quiet.returncode == 1, quiet.stderr
    assert "### Full report" not in _summary(tmp_path / "quiet") and "| block |" not in _summary(tmp_path / "quiet")
    asked = _run(tmp_path / "asked", server, BASE, {**BASE, "top_k": 4}, "--publish-report")
    assert asked.returncode == 1, asked.stderr
    assert "### Full report" in _summary(tmp_path / "asked") and "## LeakDiff: BLOCK" in _summary(tmp_path / "asked")


@pytest.mark.parametrize("changed", ["corpus", "labels", "questions"])
def test_a_pull_request_that_changes_the_corpus_labels_or_questions_is_declined(changed, server, tmp_path):
    theirs = tmp_path / "pull-request"
    shutil.copytree(DEMO / "corpus", theirs / "corpus")
    for name in ("labels.json", "questions.json"):
        shutil.copyfile(DEMO / name, theirs / name)
    extra = ["--candidate-corpus", str(theirs / "corpus"), "--candidate-labels", str(theirs / "labels.json"),
             "--candidate-questions", str(theirs / "questions.json")]
    unchanged = _run(tmp_path / "unchanged", server, BASE, BASE, *extra)
    assert unchanged.returncode == 0, unchanged.stderr
    if changed == "corpus":
        (theirs / "corpus" / "notes" / "new-file.txt").write_text("A new file.\n", encoding="utf-8")
    else:
        path = theirs / f"{changed}.json"
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    declined = _run(tmp_path / "declined", server, BASE, {**BASE, "top_k": 4}, *extra)
    assert declined.returncode == 2, declined.stderr
    assert "LeakDiff release check: INCOMPLETE (nothing was compared)" in declined.stdout
    assert f"Declined: the pull request changes the {changed}." in declined.stdout
    summary = _summary(tmp_path / "declined")
    assert "outside what it compares" in summary and "- `leakdiff compare` exit status: not run" in summary
    assert COVERAGE not in declined.stdout + summary, "nothing was retrieved, so nothing was checked"
    assert not (tmp_path / "declined" / "work").exists(), "Scout was not run"


def test_missing_baseline_settings_are_incomplete(server, tmp_path):
    proc = _run(tmp_path / "first", server, None, BASE)
    assert proc.returncode == 2
    assert "LeakDiff release check: INCOMPLETE (nothing was compared)" in proc.stdout
    assert "There are no baseline settings" in proc.stdout
