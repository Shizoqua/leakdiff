"""Build the animated README demo from the real output of `leakdiff demo`.

Usage:
    leakdiff demo > demo.txt
    python tools/make_demo_svg.py demo.txt docs/assets

Writes demo-dark.svg and demo-light.svg. Standard library only.

The picture shows lines taken from the demo output, never retyped by hand:
the three intro lines, the report heading, the exit-code line, the settings
line, the findings table cut down to the model_input rows and five columns,
and the result line. If any of those is missing the script stops, so the
picture cannot drift from what the command prints.
"""

from __future__ import annotations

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
LOOP = 14.0          # seconds for one loop
COMMAND = "leakdiff demo"
FONT_STACK = 'ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono","DejaVu Sans Mono",monospace'

THEMES = {
    "dark": {
        "bg": "#070919", "bar": "#0b0e24", "edge": "#2a3058", "text": "#c9cee2",
        "dim": "#a3a9c2", "strong": "#f1f3fa", "block": "#ff86a6", "dot": "#2a3058",
    },
    "light": {
        "bg": "#ffffff", "bar": "#f3f5f8", "edge": "#d0d7de", "text": "#3b4552",
        "dim": "#5b6675", "strong": "#0b0e24", "block": "#c2185b", "dot": "#c5ccd6",
    },
}


def clean(text: str) -> str:
    return text.replace("**", "").replace("`", "").rstrip()


def pick_lines(raw: str) -> list[tuple[str, str]]:
    """Return (kind, text) pairs. kind is one of: text, head, row, rowhead, result, blank."""
    lines = raw.splitlines()

    def first(prefix: str) -> str:
        for line in lines:
            if line.startswith(prefix):
                return line
        raise SystemExit(f"demo output has no line starting with {prefix!r}")

    intro_start = lines.index(first("LeakDiff demo:"))
    intro = lines[intro_start:intro_start + 3]
    if any(not line.strip() for line in intro):
        raise SystemExit("expected three intro lines in the demo output")

    table = [line for line in lines if line.startswith("| ")]
    header = next((line for line in table if line.startswith("| Severity")), None)
    if header is None:
        raise SystemExit("demo output has no findings table")
    names = [cell.strip() for cell in header.strip("|").split("|")]
    keep = ["Severity", "Query", "Stage", "Finding", "Records"]
    index = [names.index(name) for name in keep]
    rows = []
    for line in table:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) == len(names) and cells[names.index("Stage")] == "model_input":
            rows.append([cells[i] for i in index])
    if not rows:
        raise SystemExit("demo output has no model_input finding")
    widths = [max(len(keep[i]), *(len(row[i]) for row in rows)) for i in range(len(keep))]

    def fmt(cells: list[str]) -> str:
        return "| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)) + " |"

    out: list[tuple[str, str]] = [("text", clean(line)) for line in intro]
    out.append(("blank", ""))
    out.append(("head", clean(first("## LeakDiff:")).removeprefix("## ")))
    out.append(("text", clean(first("Exit code"))))
    out.append(("text", clean(first("**Settings changed:"))))
    out.append(("blank", ""))
    out.append(("rowhead", fmt(keep)))
    out.extend(("row", fmt(row)) for row in rows)
    out.append(("blank", ""))
    out.append(("result", clean(first("Result:"))))
    for _kind, text in out:
        if len(text) > COLS:
            raise SystemExit(f"line is longer than {COLS} characters: {text[:40]}...")
    return out


def line_markup(kind: str, text: str, colours: dict[str, str]) -> str:
    safe = escape(text)
    if kind == "head":
        return f'<tspan fill="{colours["block"]}" font-weight="700">{safe}</tspan>'
    if kind == "rowhead":
        return f'<tspan fill="{colours["dim"]}">{safe}</tspan>'
    if kind == "row":
        # colour the severity word and the record code; the padding stays intact
        safe = safe.replace("| block", f'| <tspan fill="{colours["block"]}" font-weight="700">block</tspan>', 1)
        head, sep, tail = safe.rpartition("| R")
        if sep:
            code, rest = (tail.split(" ", 1) + [""])[:2]
            safe = f'{head}| <tspan fill="{colours["block"]}" font-weight="700">R{code}</tspan> {rest}'
        return safe
    if kind == "result":
        return f'<tspan fill="{colours["strong"]}" font-weight="700">{safe}</tspan>'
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
            at += {"text": 0.25, "head": 0.7, "rowhead": 0.5, "row": 0.4, "result": 0.9}.get(kind, 0.3)
        else:
            at += 0.35
        y += LINE

    label = (
        "Terminal recording of the command leakdiff demo. Raising top_k from 2 to 3 sends HR record R02 "
        "to the support role on three queries, and LeakDiff reports BLOCK with exit code 1."
    )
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
