"""The compare commands in the README give the results written beside them."""
from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from leakdiff.cli import main

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
RESULT = re.compile(r"^(leakdiff compare .+?)\s+# (PASS|BLOCK|INCOMPLETE), exit ([012])$", re.M)

pytestmark = pytest.mark.skipif(not (ROOT / "site").is_dir(), reason="the README is checked in a repository checkout")


def test_readme_compare_commands_give_the_result_written_beside_them(tmp_path, monkeypatch, capsys):
    advertised = RESULT.findall(README.read_text(encoding="utf-8"))
    assert [(word, code) for _command, word, code in advertised] == [
        ("PASS", "0"), ("BLOCK", "1"), ("BLOCK", "1"), ("INCOMPLETE", "2")]
    monkeypatch.chdir(tmp_path)
    assert main(["demo"]) == 0
    # The demo prints paths in the form of the platform it runs on. The README shows them with "/".
    printed = capsys.readouterr().out.replace("\\", "/")
    for command, word, code in advertised:
        assert f"    {command}\n" in printed, "the README shows a command the demo does not print"
        assert main(shlex.split(command)[1:]) == int(code)
        assert f"## LeakDiff: {word}" in capsys.readouterr().out
