"""The website is one static page that loads nothing from anywhere else."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
PAGE = SITE / "index.html"

pytestmark = pytest.mark.skipif(not PAGE.is_file(), reason="site/ is only in a repository checkout")


def _page() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_page_loads_nothing_from_another_site():
    page = _page()
    loaded = re.findall(r"""(?:src|srcset)\s*=\s*["']([^"']+)["']""", page)
    loaded += re.findall(r"""<link[^>]+href\s*=\s*["']([^"']+)["']""", page)
    loaded += re.findall(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", page)
    assert loaded, "expected the page to reference its own fonts and icon"
    for address in loaded:
        assert not re.match(r"^(?:[a-z][a-z0-9+.-]*:)?//", address, re.I), f"the page loads {address}"
        assert not address.startswith("data:"), "keep assets as files"


def test_every_file_the_page_loads_exists():
    page = _page()
    local = re.findall(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", page)
    local += re.findall(r"""<link[^>]+href\s*=\s*["']([^"']+)["']""", page)
    for address in local:
        if address.startswith("#"):  # a reference to something inside the page, such as an arrowhead
            continue
        assert (SITE / address).is_file(), f"{address} is missing from site/"


def test_fonts_ship_with_their_licences():
    fonts = SITE / "assets" / "fonts"
    assert sorted(p.name for p in fonts.glob("LICENSE-*.txt")) == [
        "LICENSE-Inter.txt", "LICENSE-JetBrainsMono.txt", "LICENSE-SpaceGrotesk.txt"]


def test_benchmark_numbers_are_labelled_as_development():
    page = _page()
    assert "development benchmark" in page.lower()
    assert "not a held-out study" in page


def test_page_states_the_description_and_the_demo_command():
    page = _page()
    assert ("LeakDiff compares baseline and candidate retrieval runs and blocks a release if the candidate "
            "exposes private records to a role that was not authorised to see them.") in page
    assert "leakdiff demo" in page
