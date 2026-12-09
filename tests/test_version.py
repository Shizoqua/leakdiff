"""The version is set in one place and shown by `leakdiff --version` (issue #19)."""
from __future__ import annotations

from importlib import metadata

import pytest

from leakdiff import __version__
from leakdiff.cli import main


def test_version_is_0_1_1():
    assert __version__ == "0.1.1"


def test_cli_prints_the_version(capsys):
    with pytest.raises(SystemExit) as done:
        main(["--version"])
    assert done.value.code == 0
    assert capsys.readouterr().out.strip() == "leakdiff 0.1.1"


def test_installed_metadata_matches():
    try:
        installed = metadata.version("leakdiff")
    except metadata.PackageNotFoundError:
        pytest.skip("leakdiff is not installed")
    assert installed == __version__
