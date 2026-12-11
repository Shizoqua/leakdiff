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


def _tool(name: str):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, SITE.parent / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_excerpt_on_the_readme_and_the_home_page_is_rebuilt_from_the_demo():
    for name, text in _tool("sync_demo_text").build().items():
        committed = (SITE.parent / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        assert committed == text, f"run tools/sync_demo_text.py and commit {name}"


def test_readme_and_home_page_show_the_same_excerpt_and_say_it_is_one():
    import leakdiff

    sync = _tool("sync_demo_text")
    lines = [text for _kind, text in sync.excerpt(sync.demo_output())]
    readme = (SITE.parent / "README.md").read_text(encoding="utf-8")
    page = re.sub(r"<[^>]+>", "", _page()).replace("&gt;", ">")
    for line in lines:
        assert line in readme and line in page
    caption = f"Excerpt of the output, from LeakDiff {leakdiff.__version__}"
    assert caption in readme and caption in page


def test_illustration_shows_what_the_demo_retrieves(tmp_path, capsys):
    import json

    from leakdiff import demo
    from leakdiff.cli import main

    page = _page()
    ranked = demo.rank(demo.QUESTIONS["Q3"])

    def chips(name: str) -> list[str]:
        block = re.search(rf'<div class="chips" id="{name}">(.*?)</div>', page, re.S).group(1)
        return re.findall(r'data-src="([^"]+)"', block)

    new_exposure = next(scenario for scenario in demo.SCENARIOS if scenario.name == "new-exposure")
    assert chips("chips-before") == ranked[:demo.SETTINGS["top_k"]]
    assert chips("chips-after") == ranked[:new_exposure.top_k]
    assert main(["demo", "--out", str(tmp_path / "demo")]) == 0
    capsys.readouterr()
    report = json.loads((tmp_path / "demo" / "reports" / "new-exposure.json").read_text(encoding="utf-8"))
    said = demo.describe(report)[0]
    assert said.startswith("BLOCK, exit 1. R02 newly reaches the simulated model input on 1 of 3 questions")
    result = re.search(r'<em id="panel-result">(.*?)</em>', page, re.S).group(1)
    assert result.startswith("R02 newly reaches the simulated model input on 1 of 3 questions.")
    assert "sufficient for both answerable questions" in page


def test_drawings_are_labelled_as_illustrations():
    page = _page()
    assert "Illustration · the demo's new-exposure change" in page
    assert "Illustration: records on their way to the model input" in page
    assert "The CI check blocks the candidate change" in page
    assert 'aria-label="Illustration of one change from the demo, on made-up data.' in page


def test_install_steps_are_the_same_everywhere():
    import leakdiff

    root = SITE.parent
    for name in ("README.md", "site/index.html", "site/tutorial.html", "docs/tutorial-first-labels.md",
                 "examples/quickstart/README.md"):
        text = (root / name).read_text(encoding="utf-8")
        assert "python -m pip install leakdiff" in text, name
        assert not re.search(r"(?<!-m )pip install (?:\.|leakdiff)", text), f"{name} installs another way"
    for name in ("README.md", "site/index.html"):
        text = (root / name).read_text(encoding="utf-8")
        assert "pip install ." not in text and "git clone" not in text, name
        assert set(re.findall(r"leakdiff==([0-9.]+)", text)) == {leakdiff.__version__}, name


def test_both_pages_have_the_same_menu():
    def menu(page: str) -> list[str]:
        nav = re.search(r'<nav[^>]*aria-label="Main".*?</nav>', page, re.S).group(0)
        nav = re.sub(r"<details.*?</details>", "", nav, flags=re.S)
        return [label for label in re.findall(r"<a [^>]*>([^<]+)</a>", nav) if label != "GitHub"]

    home = menu(_page())
    assert home == ["What it checks", "Run the demo", "Use it in CI", "Tutorial"]
    assert menu((SITE / "tutorial.html").read_text(encoding="utf-8")) == home


def test_both_pages_say_they_use_different_examples():
    assert "not the demo above" in _page()
    tutorial = (SITE / "tutorial.html").read_text(encoding="utf-8")
    assert "leakdiff demo" in tutorial and "different example" in tutorial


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
