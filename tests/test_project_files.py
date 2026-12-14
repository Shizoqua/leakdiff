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


def _workflows() -> list[Path]:
    """The repository's own workflows and the example workflows people copy."""
    return sorted((ROOT / ".github" / "workflows").glob("*.yml")) + sorted((ROOT / "examples").rglob("*.yml"))


def test_workflow_actions_are_pinned_to_a_commit():
    names = {workflow.name for workflow in _workflows()}
    assert {"tests.yml", "publish.yml", "pages.yml", "quickstart-check.yml", "leakdiff.yml", "action-check.yml"} <= names
    for workflow in _workflows():
        for line in workflow.read_text(encoding="utf-8").splitlines():
            if line.strip() in ("uses: ./", "- uses: ./"):
                continue  # this repository's own action, at the commit under test
            if line.strip().startswith(("- uses:", "uses:")):
                assert re.search(r"@[0-9a-f]{40} # v\d+\.\d+\.\d+$", line), \
                    f"{workflow.name}: pin {line.strip()} to a commit and name its release"


def test_leakdiff_pins_name_this_version():
    files = _workflows() + [ROOT / "README.md", ROOT / "site" / "index.html", ROOT / "examples" / "quickstart" / "README.md"]
    found = 0
    for path in files:
        for version in re.findall(r"leakdiff==([0-9][0-9a-z.]*)", path.read_text(encoding="utf-8")):
            found += 1
            assert version == leakdiff.__version__, f"{path.relative_to(ROOT)} pins leakdiff=={version}"
    assert found >= 5


def test_no_workflow_runs_pull_request_code_with_a_write_token_or_secrets():
    for workflow in _workflows():
        text = workflow.read_text(encoding="utf-8")
        if "pull_request" not in text:
            continue
        assert "pull_request_target" not in text, workflow.name
        assert re.search(r"^permissions:\n  contents: read$", text, re.M), workflow.name
        assert "${{ secrets" not in text, workflow.name


def test_scout_example_workflow_uploads_nothing_unless_switched_on():
    text = (ROOT / "examples" / "github-actions" / "leakdiff.yml").read_text(encoding="utf-8")
    assert 'LEAKDIFF_UPLOAD_REPORT: "false"' in text
    upload = text[text.index("- name: Upload the reports"):]
    assert "if: always() && env.LEAKDIFF_UPLOAD_REPORT == 'true'" in upload
    assert text.count("persist-credentials: false") == text.count("actions/checkout@") == 2
    assert "ref: ${{ github.event.pull_request.base.sha }}" in text
    assert "python base/.leakdiff/release_check.py" in text, "the check itself is read from the base branch"
    assert "this workflow has not run on GitHub" in text


def test_every_example_folder_has_a_readme():
    examples = ROOT / "examples"
    assert (examples / "README.md").is_file()
    for folder in sorted(path for path in examples.iterdir() if path.is_dir() and path.name != "__pycache__"):
        assert (folder / "README.md").is_file(), f"examples/{folder.name}/ has no README.md"
        assert f"{folder.name}/" in (examples / "README.md").read_text(encoding="utf-8")


def test_readme_status_line_names_this_version():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Status: alpha, version {leakdiff.__version__}, one maintainer." in readme


def test_the_core_install_has_no_dependencies_and_haystack_is_an_extra():
    tomllib = pytest.importorskip("tomllib", reason="tomllib needs Python 3.11 or newer")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == []
    assert project["optional-dependencies"] == {"haystack": ["haystack-ai>=3.6,<4; python_version >= '3.11'"]}


def test_the_publish_workflow_installs_the_test_dependencies_the_tests_workflow_does():
    # 0.4.0 failed to publish: the Publish workflow lacked jsonschema, which the conformance tests need.
    def pins(name: str) -> set[str]:
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        return set(re.findall(r"\b(pytest|ruff|jsonschema|haystack-ai|lightrag-hku|llama-index-core|langchain-core|langgraph)==([0-9.]+)", text))

    assert pins("tests.yml") == pins("publish.yml")
    assert {name for name, _ in pins("publish.yml")} == {"pytest", "ruff", "jsonschema", "haystack-ai",
                                                       "lightrag-hku", "llama-index-core", "langchain-core",
                                                       "langgraph"}
