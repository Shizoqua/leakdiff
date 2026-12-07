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

pytestmark = pytest.mark.skipif(shutil.which("hermes-scout") is None, reason="hermes-scout not installed")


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
    # Installed commands such as hermes-scout live in the scripts folder. In a virtual environment
    # that is the interpreter's own folder; in a plain Windows install it is a Scripts folder beside it.
    folders = list(dict.fromkeys([sysconfig.get_path("scripts"), str(Path(sys.executable).parent)]))
    env = {"SCOUT_BASE_URL": base_url, "HOME": str(tmp), "USERPROFILE": str(tmp),
           "XDG_CACHE_HOME": str(tmp / "cache")}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        folders.append(str(Path(env["SYSTEMROOT"]) / "System32"))
    else:
        folders += ["/usr/bin", "/bin"]
    env["PATH"] = os.pathsep.join(folders)
    return env


def _check(tmp: Path, base_url: str, baseline: dict, candidate: dict) -> tuple[int, Path, str]:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "b.json").write_text(json.dumps(baseline), encoding="utf-8")
    (tmp / "c.json").write_text(json.dumps(candidate), encoding="utf-8")
    work = tmp / "work"
    proc = subprocess.run([sys.executable, str(SCRIPT), "--corpus", str(DEMO / "corpus"),
                           "--labels", str(DEMO / "labels.json"), "--questions", str(DEMO / "questions.json"),
                           "--baseline-settings", str(tmp / "b.json"), "--candidate-settings", str(tmp / "c.json"),
                           "--work", str(work)],
                          capture_output=True, text=True, env=_env(tmp, base_url))
    assert "CANARY" not in proc.stdout + proc.stderr
    return proc.returncode, work, proc.stderr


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
