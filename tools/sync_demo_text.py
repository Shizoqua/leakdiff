"""Copy the demo excerpt into README.md and site/index.html, between their markers.

    python tools/sync_demo_text.py

The excerpt is the same set of lines the terminal recording shows, picked from the real output of
`leakdiff demo` by tools/make_demo_svg.py. A test rebuilds both blocks and fails if a committed
page differs, so the pages, the recording and the command cannot drift apart.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

import leakdiff

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- demo-excerpt:start -->", "<!-- demo-excerpt:end -->"
TARGETS = ("README.md", "site/index.html")


def _recording():
    spec = importlib.util.spec_from_file_location("make_demo_svg", ROOT / "tools" / "make_demo_svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def demo_output() -> str:
    """What `leakdiff demo` prints when run in an empty folder with its default output folder."""
    with tempfile.TemporaryDirectory() as folder:
        done = subprocess.run([sys.executable, "-m", "leakdiff", "demo"], cwd=folder, capture_output=True,
                              text=True, encoding="utf-8", timeout=120)
    if done.returncode != 0:
        raise SystemExit(f"leakdiff demo exited {done.returncode}")
    return done.stdout.replace("\\", "/")


def excerpt(printed: str) -> list[tuple[str, str]]:
    return _recording().pick_lines(printed)


def readme_block(lines: list[tuple[str, str]]) -> str:
    body = "\n".join(text for _kind, text in lines)
    return (f"Excerpt of the output, from LeakDiff {leakdiff.__version__}:\n\n"
            f"```text\n$ leakdiff demo\n{body}\n```")


def site_block(lines: list[tuple[str, str]]) -> str:
    rows = []
    for kind, text in lines:
        safe = escape(text)
        if kind == "head":
            safe = f"<b>{safe}</b>"
        elif kind == "result":
            indent = safe[:len(safe) - len(safe.lstrip())]
            word, comma, rest = safe.strip().partition(",")
            safe = f'{indent}<b class="r-{word.lower()}">{word}</b>{comma}{rest}'
        elif kind == "note":
            safe = f"<i>{safe}</i>"
        rows.append(safe)
    return (f'<p class="cap">Excerpt of the output, from LeakDiff {leakdiff.__version__}. All data is made up.</p>\n'
            '<pre id="demo-excerpt" tabindex="0" aria-label="Excerpt of the output of leakdiff demo">'
            '<s>$ </s>leakdiff demo\n' + "\n".join(rows) + "</pre>")


def replace_block(page: str, block: str, name: str) -> str:
    if page.count(START) != 1 or page.count(END) != 1:
        raise SystemExit(f"{name} needs exactly one {START} and one {END}")
    head, rest = page.split(START)
    _old, tail = rest.split(END)
    return f"{head}{START}\n{block}\n{END}{tail}"


def build() -> dict[str, str]:
    lines = excerpt(demo_output())
    blocks = {"README.md": readme_block(lines), "site/index.html": site_block(lines)}
    return {name: replace_block((ROOT / name).read_text(encoding="utf-8").replace("\r\n", "\n"), blocks[name], name)
            for name in TARGETS}


def main() -> int:
    for name, text in build().items():
        (ROOT / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
