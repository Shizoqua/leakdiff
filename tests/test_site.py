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


def _pages() -> list[Path]:
    return sorted(SITE.glob("*.html"))


@pytest.mark.parametrize("name", ["index.html", "tutorial.html"])
def test_page_loads_nothing_from_another_site(name):
    page = (SITE / name).read_text(encoding="utf-8")
    loaded = re.findall(r"""(?:src|srcset)\s*=\s*["']([^"']+)["']""", page)
    loaded += re.findall(r"""<link[^>]+href\s*=\s*["']([^"']+)["']""", page)
    loaded += re.findall(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", page)
    assert loaded, "expected the page to reference its own fonts and icon"
    for address in loaded:
        assert not re.match(r"^(?:[a-z][a-z0-9+.-]*:)?//", address, re.I), f"the page loads {address}"
        assert not address.startswith("data:"), "keep assets as files"


@pytest.mark.parametrize("name", ["index.html", "tutorial.html"])
def test_every_file_the_page_loads_exists(name):
    page = (SITE / name).read_text(encoding="utf-8")
    local = re.findall(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", page)
    local += re.findall(r"""<link[^>]+href\s*=\s*["']([^"']+)["']""", page)
    for address in local:
        if address.startswith("#"):  # a reference to something inside the page, such as an arrowhead
            continue
        assert (SITE / address).is_file(), f"{address} is missing from site/"


def test_fonts_ship_with_their_licences():
    fonts = SITE / "assets" / "fonts"
    assert sorted(p.name for p in fonts.glob("LICENSE-*.txt")) == [
        "LICENSE-BricolageGrotesque.txt", "LICENSE-Inter.txt", "LICENSE-JetBrainsMono.txt"]


def test_benchmark_numbers_are_labelled_as_development():
    page = _page()
    assert "development benchmark" in page.lower()
    assert "not a held-out study" in page


def test_page_states_the_description_and_the_demo_command():
    page = _page()
    assert ("LeakDiff compares baseline and candidate retrieval runs and blocks a release if the candidate "
            "exposes private records to a role that was not authorised to see them.") in page
    assert "leakdiff demo" in page


def test_every_page_is_checked():
    assert [p.name for p in _pages()] == ["index.html", "tutorial.html"]


def test_docs_pages_match_the_markdown():
    import importlib.util

    script = SITE.parent / "tools" / "build_site_docs.py"
    spec = importlib.util.spec_from_file_location("build_site_docs", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for target, html in module.build().items():
        committed = (SITE / target).read_text(encoding="utf-8").replace("\r\n", "\n")
        assert committed == html, f"run tools/build_site_docs.py and commit site/{target}"


def test_internal_links_between_pages_resolve():
    for page in _pages():
        for target in re.findall(r'href="([a-z-]+\.html)"', page.read_text(encoding="utf-8")):
            assert (SITE / target).is_file(), f"{page.name} links to missing {target}"


def test_home_page_fits_a_phone_and_respects_reduced_motion():
    page = _page()
    assert 'name="viewport"' in page
    assert "prefers-reduced-motion" in page, "the moving background needs a still version"
    assert "@media (max-width:720px)" in page


def test_readme_images_and_brand_files_exist():
    root = SITE.parent
    readme = (root / "README.md").read_text(encoding="utf-8")
    raw = "https://raw.githubusercontent.com/Shizoqua/leakdiff/main/"
    for address in re.findall(r'(?:src|srcset)="([^"]+)"', readme):
        if address.startswith(raw):
            address = address[len(raw):]
        if not address.startswith("https://"):
            assert (root / address).is_file(), f"README shows missing {address}"
    blob = "https://github.com/Shizoqua/leakdiff/blob/main/"
    for address in re.findall(re.escape(blob) + r'([^")\s#]+)', readme):
        assert (root / address).exists(), f"README links to missing {address}"
    brand = root / "docs" / "assets" / "brand"
    for name in ["leakdiff-banner.png", "leakdiff-banner.svg", "leakdiff-icon.svg", "leakdiff-logo-on-dark.svg", "leakdiff-logo-on-light.svg",
                 "leakdiff-mark-on-dark.svg", "leakdiff-mark-on-light.svg"]:
        assert (brand / name).is_file(), f"{name} is missing from docs/assets/brand/"
    for svg in brand.glob("*.svg"):
        assert "<text" not in svg.read_text(encoding="utf-8"), f"{svg.name} must not depend on an installed font"


def test_readme_banner_moves_and_has_a_still_version():
    banner = (SITE.parent / "docs" / "assets" / "brand" / "leakdiff-banner.svg").read_text(encoding="utf-8")
    assert "@keyframes" in banner
    assert "prefers-reduced-motion" in banner, "the moving banner needs a still version"
    readme = (SITE.parent / "README.md").read_text(encoding="utf-8")
    assert "docs/assets/brand/leakdiff-banner.svg" in readme
