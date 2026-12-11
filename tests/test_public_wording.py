"""No public file claims more than the tool does, and no unsourced figure comes back."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from wording import FIGURES, NOT_CLAIMED

ROOT = Path(__file__).resolve().parents[1]
TEXT = {".md", ".py", ".html", ".yml", ".yaml", ".json", ".jsonl", ".toml", ".cff", ".txt", ".svg", ".css", ".js"}
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "dist", "build", "fonts",
             "leakdiff-demo", "runs", "node_modules"}
# The list itself has to spell the phrases out.
SKIP_FILES = {Path("tests/wording.py")}

pytestmark = pytest.mark.skipif(not (ROOT / "README.md").is_file() or not (ROOT / "site").is_dir(),
                                reason="public files are only in a repository checkout")


def _public_files() -> list[Path]:
    found = []
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info"))
        for name in sorted(files):
            path = Path(folder, name)
            if path.suffix in TEXT and path.relative_to(ROOT) not in SKIP_FILES:
                found.append(path)
    return found


def _hits(words: list[str]) -> list[str]:
    hits = []
    for path in _public_files():
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        hits += [f"{path.relative_to(ROOT).as_posix()}: {word!r}" for word in words if word in text]
    return hits


def test_the_search_covers_the_public_pages():
    names = {path.relative_to(ROOT).as_posix() for path in _public_files()}
    for name in ("README.md", "CHANGELOG.md", "SECURITY.md", "site/index.html", "site/tutorial.html",
                 "docs/tutorial-first-labels.md", "docs/DECISIONS.md", "src/leakdiff/demo.py",
                 "tools/make_demo_svg.py", "tools/make_banner_svg.py", "docs/assets/demo-dark.svg",
                 "docs/assets/brand/README.md", "examples/quickstart/README.md"):
        assert name in names, f"{name} is not searched"


def test_no_public_file_claims_what_the_tool_does_not_do():
    assert _hits(NOT_CLAIMED) == []


def test_no_unsourced_figure_is_published():
    assert _hits(FIGURES) == []


def test_no_public_file_uses_an_em_dash():
    hits = [path.relative_to(ROOT).as_posix() for path in _public_files()
            if chr(0x2014) in path.read_text(encoding="utf-8", errors="replace")]
    assert hits == []
