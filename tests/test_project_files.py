"""Project metadata stays consistent with the package."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import leakdiff

ROOT = Path(__file__).resolve().parents[1]
CITATION = ROOT / "CITATION.cff"

pytestmark = pytest.mark.skipif(not CITATION.is_file(), reason="project files are only in a repository checkout")


def test_citation_version_matches_the_package():
    text = CITATION.read_text(encoding="utf-8")
    match = re.search(r'^version:\s*"([^"]+)"', text, re.M)
    assert match, "CITATION.cff has no version"
    assert match.group(1) == leakdiff.__version__, "update CITATION.cff when the version changes"


def test_workflow_actions_are_pinned_to_a_commit():
    for workflow in (ROOT / ".github" / "workflows").glob("*.yml"):
        for line in workflow.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(("- uses:", "uses:")):
                assert re.search(r"@[0-9a-f]{40}\b", line), f"{workflow.name}: pin {line.strip()} to a commit"
