"""Build the animated README recording from the real output of `leakdiff demo`.

Usage:
    leakdiff demo > demo.txt
    python tools/make_demo_svg.py demo.txt docs/assets

Writes demo-dark.svg and demo-light.svg. Standard library only.

The picture is an excerpt. It shows lines taken from the demo output, never retyped by hand:
the first line, the baseline line, the lines for each of the four scenarios, and the two closing
lines about exit codes. If any of those is missing the script stops, so the picture cannot drift
from what the command prints.
"""

from __future__ import annotations

import re
import sys
from html import escape
from pathlib import Path

COLS = 94            # characters per line
CELL = 8.8           # width of one character, px
LINE = 23            # line height, px
PAD_X = 26
PAD_TOP = 62         # below the title bar
PAD_BOTTOM = 26
FONT = 14.6
LOOP = 17.0          # seconds for one loop
COMMAND = "leakdiff demo"
FONT_STACK = 'ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono","DejaVu Sans Mono",monospace'

THEMES = {
    "dark": {
        "bg": "#070919", "bar": "#0b0e24", "edge": "#2a3058", "text": "#c9cee2",
        "dim": "#a3a9c2", "strong": "#f1f3fa", "block": "#ff86a6", "pass": "#5fe3b8",
        "incomplete": "#ffc766", "dot": "#2a3058",
    },
    "light": {
        "bg": "#ffffff", "bar": "#f3f5f8", "edge": "#d0d7de", "text": "#3b4552",
        "dim": "#5b6675", "strong": "#0b0e24", "block": "#c2185b", "pass": "#0a7f5a",
        "incomplete": "#8f5d00", "dot": "#c5ccd6",
    },
}


RESULTS = ("PASS", "BLOCK", "INCOMPLETE")
SCENARIO = re.compile(r"^\d\. [a-z-]+: ")


def pick_lines(raw: str) -> list[tuple[str, str]]:
    """Return (kind, text) pairs. kind is one of: text, head, result, detail, note, blank."""
    lines = [line.rstrip() for line in raw.splitlines()]

    def first(prefix: str) -> int:
        for number, line in enumerate(lines):
            if line.startswith(prefix):
                return number
        raise SystemExit(f"demo output has no line starting with {prefix!r}")

    out: list[tuple[str, str]] = [("text", lines[first("LeakDiff demo.")]), ("blank", ""),
                                  ("text", lines[first("Baseline:")]), ("blank", "")]
    heads = [number for number, line in enumerate(lines) if SCENARIO.match(line)]
    if len(heads) != 4:
        raise SystemExit(f"expected four scenarios in the demo output, found {len(heads)}")
    for number in heads:
        out.append(("head", lines[number]))
        details = []
        for line in lines[number + 1:]:
            if not line.startswith("   "):
                break
            details.append(line)
        if not details or not details[0].strip().startswith(RESULTS):
            raise SystemExit(f"no result line under {lines[number]!r}")
        out.append(("result", details[0]))
        out.extend(("detail", line) for line in details[1:])
    closing = first("leakdiff demo exits 0")
    if closing + 1 >= len(lines) or not lines[closing + 1].startswith("it exits 0 for PASS"):
        raise SystemExit("demo output has no closing lines about exit codes")
    out.append(("blank", ""))
    out.extend([("note", lines[closing]), ("note", lines[closing + 1])])
    for _kind, text in out:
        if len(text) > COLS:
            raise SystemExit(f"line is longer than {COLS} characters: {text[:40]}...")
    return out


def describe(lines: list[tuple[str, str]]) -> str:
    """The text equivalent of the picture, built from the same lines."""
    parts = []
    for (kind, text), (_next_kind, following) in zip(lines, lines[1:], strict=False):
        if kind == "head":
            name = text.split(". ", 1)[1].split(":", 1)[0]
            word, _, rest = following.strip().partition(", ")
            parts.append(f"{name} gives {word} with {rest.split('.', 1)[0]}")
    return ("Terminal recording of the command leakdiff demo, shown as an excerpt. All data is made up and no model "
            "is called. Four candidate changes are compared with a baseline: " + "; ".join(parts) + ".")


def line_markup(kind: str, text: str, colours: dict[str, str]) -> str:
    safe = escape(text)
    if kind == "head":
        return f'<tspan fill="{colours["strong"]}" font-weight="700">{safe}</tspan>'
    if kind == "result":
        indent = safe[:len(safe) - len(safe.lstrip())]
        word, comma, rest = safe.strip().partition(",")
        return f'{indent}<tspan fill="{colours[word.lower()]}" font-weight="700">{word}</tspan>{comma}{rest}'
    if kind == "note":
        return f'<tspan fill="{colours["dim"]}">{safe}</tspan>'
    return safe


def build(lines: list[tuple[str, str]], theme: str) -> str:
    c = THEMES[theme]
    width = round(PAD_X * 2 + COLS * CELL)
    height = PAD_TOP + (len(lines) + 2) * LINE + PAD_BOTTOM
    css: list[str] = []
    body: list[str] = []

    def pct(seconds: float) -> str:
        return f"{100 * seconds / LOOP:.2f}%"

    def appear(name: str, at: float) -> None:
        css.append(
            f"@keyframes {name}{{0%,{pct(at)}{{opacity:0}}{pct(at + 0.25)},{pct(LOOP - 0.9)}{{opacity:1}}100%{{opacity:0}}}}"
            f".{name}{{opacity:0;animation:{name} {LOOP}s linear infinite}}"
        )

    y = PAD_TOP + LINE
    # prompt and typed command, one character at a time
    appear("p0", 0.2)
    body.append(f'<text class="p0" x="{PAD_X}" y="{y}" fill="{c["dim"]}">$</text>')
    for i, ch in enumerate(COMMAND):
        if ch == " ":
            continue
        name = f"c{i}"
        appear(name, 0.6 + i * 0.07)
        x = PAD_X + (2 + i) * CELL
        body.append(f'<text class="{name}" x="{x:.1f}" y="{y}" fill="{c["strong"]}">{escape(ch)}</text>')

    at = 2.0
    y += LINE * 2
    for n, (kind, text) in enumerate(lines):
        if kind != "blank":
            name = f"l{n}"
            appear(name, at)
            length = len(text) * CELL
            body.append(
                f'<text class="{name}" x="{PAD_X}" y="{y}" textLength="{length:.1f}" '
                f'lengthAdjust="spacingAndGlyphs">{line_markup(kind, text, c)}</text>'
            )
            at += {"text": 0.4, "head": 0.6, "result": 0.9, "detail": 0.5, "note": 0.4}.get(kind, 0.3)
        else:
            at += 0.35
        y += LINE

    label = describe(lines)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{escape(label)}">
<title>leakdiff demo</title>
<style>
text{{font-family:{FONT_STACK};font-size:{FONT}px;fill:{c["text"]};white-space:pre}}
{"".join(css)}
@media (prefers-reduced-motion:reduce){{[class]{{animation:none!important;opacity:1!important}}}}
</style>
<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="{c["bg"]}" stroke="{c["edge"]}"/>
<path d="M0.5 38.5V12.5a12 12 0 0 1 12-12h{width - 25}a12 12 0 0 1 12 12v26z" fill="{c["bar"]}"/>
<path d="M0.5 38.5h{width - 1}" stroke="{c["edge"]}"/>
<circle cx="22" cy="19.5" r="5" fill="{c["dot"]}"/><circle cx="40" cy="19.5" r="5" fill="{c["dot"]}"/><circle cx="58" cy="19.5" r="5" fill="{c["dot"]}"/>
<text x="{width / 2}" y="24" text-anchor="middle" style="fill:{c["dim"]};font-size:13px">leakdiff demo</text>
<g xml:space="preserve">
{chr(10).join(body)}
</g>
</svg>
"""


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    raw = Path(argv[1]).read_text(encoding="utf-8")
    out_dir = Path(argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = pick_lines(raw)
    for theme in THEMES:
        target = out_dir / f"demo-{theme}.svg"
        target.write_text(build(lines, theme), encoding="utf-8", newline="\n")
        print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
