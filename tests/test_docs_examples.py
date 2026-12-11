"""Every example in the format pages is taken from a fixture and is accepted by the real parser."""
from __future__ import annotations

import json
import re
from html import unescape
from pathlib import Path

import pytest

from leakdiff import runs, safety
from leakdiff.cli import main
from leakdiff.labels import load_labels, parse_labels

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
QUICKSTART = ROOT / "examples" / "quickstart"
FIRST_LABELS = ROOT / "examples" / "first-labels"

pytestmark = pytest.mark.skipif(not DOCS.is_dir() or not QUICKSTART.is_dir(),
                                reason="docs/ and examples/ are only in a repository checkout")


def _blocks(page: str, lang: str) -> list[str]:
    return re.findall(rf"```{lang}\n(.*?)```", (DOCS / page).read_text(encoding="utf-8"), re.S)


def _fixture_lines(name: str) -> list[dict]:
    return [json.loads(line) for line in (QUICKSTART / name).read_text(encoding="utf-8").splitlines()]


def test_run_format_example_is_the_quickstart_baseline():
    header, query = (json.loads(block) for block in _blocks("run-format.md", "json"))
    lines = _fixture_lines("baseline.jsonl")
    assert header == lines[0]
    assert query == next(line for line in lines if line.get("query_id") == "Q2")


def test_run_format_example_is_accepted_by_the_real_loader(tmp_path):
    header, query = (json.loads(block) for block in _blocks("run-format.md", "json"))
    others = [line for line in _fixture_lines("baseline.jsonl")[1:] if line["query_id"] != "Q2"]
    path = tmp_path / "from-the-docs.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in [header, query, *others]) + "\n", encoding="utf-8")
    labels = load_labels(QUICKSTART / "labels.json")
    run = runs.load_run(path)
    runs.check_against_labels(run, labels, "baseline")
    assert main(["validate", str(path), "--labels", str(QUICKSTART / "labels.json")]) == 0
    assert main(["compare", str(path), str(QUICKSTART / "baseline.jsonl"),
                 "--labels", str(QUICKSTART / "labels.json"), "--quiet"]) == 0


def test_run_format_snippets_compute_the_digest_and_a_source_id(monkeypatch):
    digest_code, source_code = _blocks("run-format.md", "python")
    monkeypatch.chdir(QUICKSTART)
    scope: dict = {}
    exec(digest_code, scope)  # noqa: S102 - the page's own example, run on the fixture
    labels = load_labels(QUICKSTART / "labels.json")
    assert scope["digest"] == labels.sha256 == _fixture_lines("baseline.jsonl")[0]["labels_sha256"]
    scope["path"] = "billing/customer-c104.md"
    exec(source_code, scope)  # noqa: S102
    assert scope["source_id"] == safety.source_id("billing/customer-c104.md", scope["digest"])
    query = json.loads(_blocks("run-format.md", "json")[1])
    assert scope["source_id"] in {item["source_id"] for item in query["stages"]["retrieved"]["items"]}


def test_labels_format_example_is_the_quickstart_labels():
    shown = json.loads(_blocks("labels-format.md", "json")[0])
    assert shown == json.loads((QUICKSTART / "labels.json").read_text(encoding="utf-8"))
    labels = parse_labels(shown)
    assert labels.roles["support"] == frozenset({"R02"})
    assert set(labels.records) == {"R01", "R02"}, "every record a role forbids is defined"


def test_labels_format_text_match_is_from_the_tutorial_labels():
    fragment = json.loads(_blocks("labels-format.md", "json")[1])
    tutorial = json.loads((FIRST_LABELS / "labels.json").read_text(encoding="utf-8"))
    assert list(fragment) == ["F02"] and fragment["F02"] == tutorial["fields"]["F02"]
    parse_labels(tutorial)


def test_json_in_the_tutorial_page_is_from_the_tutorial_fixtures():
    page = (ROOT / "site" / "tutorial.html").read_text(encoding="utf-8")
    blocks = [unescape(block) for block in re.findall(r'<code class="language-json">(.*?)</code>', page, re.S)]
    assert len(blocks) == 2
    whole = json.loads(blocks[0])
    assert whole == json.loads((FIRST_LABELS / "labels.json").read_text(encoding="utf-8"))
    parse_labels(whole)
    positions = json.loads((FIRST_LABELS / "labels-positions.json").read_text(encoding="utf-8"))
    fragment = json.loads("{" + blocks[1] + "}")
    assert list(fragment) == ["F02"] and fragment["F02"] == positions["fields"]["F02"]
    parse_labels(positions)
