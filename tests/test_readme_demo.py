"""The README demo animation is built from the real demo output, so it can't drift from the tool."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from leakdiff.cli import main

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "make_demo_svg.py"
ASSETS = ROOT / "docs" / "assets"

pytestmark = pytest.mark.skipif(not SCRIPT.is_file(), reason="tools/make_demo_svg.py is only in a repository checkout")


def _script():
    spec = importlib.util.spec_from_file_location("make_demo_svg", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _demo_output(tmp_path, capsys) -> str:
    assert main(["demo", "--out", str(tmp_path / "demo")]) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_committed_animation_matches_the_demo_output(theme, tmp_path, capsys):
    script = _script()
    built = script.build(script.pick_lines(_demo_output(tmp_path, capsys)), theme)
    committed = (ASSETS / f"demo-{theme}.svg").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert built == committed, "run tools/make_demo_svg.py again and commit the result"


def test_animation_shows_only_lines_the_demo_printed(tmp_path, capsys):
    script = _script()
    printed = _demo_output(tmp_path, capsys).splitlines()
    picked = script.pick_lines("\n".join(printed))
    for kind, text in picked:
        assert kind == "blank" or text in printed, f"the recording shows a line the demo did not print: {text}"
    shown = [text.strip().split(",")[0] for kind, text in picked if kind == "result"]
    assert shown == ["PASS", "BLOCK", "BLOCK", "INCOMPLETE"]
    assert [text.split(". ", 1)[1].split(":")[0] for kind, text in picked if kind == "head"] == [
        "safe-change", "new-exposure", "lost-evidence", "incomplete"]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_recording_has_a_text_equivalent_built_from_the_same_lines(theme, tmp_path, capsys):
    script = _script()
    lines = script.pick_lines(_demo_output(tmp_path, capsys))
    label = script.describe(lines)
    assert "shown as an excerpt" in label and "no model is called" in label
    for word in ("safe-change gives PASS", "new-exposure gives BLOCK", "lost-evidence gives BLOCK",
                 "incomplete gives INCOMPLETE"):
        assert word in label
    from html import escape
    assert escape(label) in (ASSETS / f"demo-{theme}.svg").read_text(encoding="utf-8")


def test_script_stops_when_the_demo_output_changes_shape():
    script = _script()
    with pytest.raises(SystemExit):
        script.pick_lines("something else entirely\n")
    with pytest.raises(SystemExit):
        script.pick_lines("LeakDiff demo. one\n\nBaseline: top_k 2.\n\n1. safe-change: top_k 2 -> 3\n   PASS, exit 0.\n")
