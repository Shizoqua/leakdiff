"""Draw the README banner as an animated SVG.

Usage:
    pip install fonttools brotli uharfbuzz
    python tools/make_banner_svg.py

Writes docs/assets/brand/leakdiff-banner.svg. The three packages are only needed to run this
script; LeakDiff itself still has no runtime dependencies.

The banner is an illustration of the CI check, not of anything that happens at run time. Record
codes travel along three lanes towards the point where the check sits. Four forbidden records (R02,
R05, R06 and R08) reach it in turn, and each time the check blocks the candidate change that
carries the record, with a ring and a "BLOCKED IN CI" label naming it. All text is drawn as outlines
from the fonts in site/assets/fonts, so the file looks the same on every machine and holds no text
that needs a font. People who have asked for less motion see one still picture.
"""

from __future__ import annotations

import io
import random
import re
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "site" / "assets" / "fonts"
OUT = ROOT / "docs" / "assets" / "brand" / "leakdiff-banner.svg"

W, H = 1600, 620
C = {"blue": "#3B7BFF", "violet": "#7C5CFF", "amber": "#F5A524", "green": "#22D39A", "teal": "#19C2B0", "red": "#D16262"}
LANES = [420, 474.5, 529]
GATE = 895          # x of the line where the CI check sits
STOP = 850          # a forbidden record is shown held with its centre here
PERIOD = 26.0       # seconds for a record to cross the banner
FROM, TO = -120, 1720
SPEED = (TO - FROM) / PERIOD

# (code, colour, x in the still picture, seconds into its run when the banner loads)
# The lanes are out of step, so no record crosses the line while a forbidden one is being held.
PLAN = [
    [("R01", "blue", 160, 5.23), ("R05", "red", 600, 24.73), ("R11", "amber", 1487, 11.73), ("F12", "violet", 1215, 18.23)],
    [("R02", "red", 840, 7.4), ("R04", "blue", 1087, 13.9), ("R06", "red", 400, 20.4), ("R11", "amber", 1375, 0.9)],
    [("R08", "red", 470, 16.07), ("R07", "violet", 200, 22.57), ("F08", "green", 655, 3.07), ("R09", "teal", 1119, 9.57)],
]
STILL_BLOCKED = "R02"  # the one shown blocked in the still picture


class Face:
    def __init__(self, name: str) -> None:
        font = TTFont(FONTS / name)
        font.flavor = None
        buf = io.BytesIO()
        font.save(buf)
        data = buf.getvalue()
        self.tt = TTFont(io.BytesIO(data))
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.hb = hb.Font(hb.Face(data))
        self.upem = self.tt["head"].unitsPerEm

    def _shape(self, text: str):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": True})
        return list(zip(buf.glyph_infos, buf.glyph_positions, strict=True))

    def width(self, text: str, size: float, track: float = 0.0) -> float:
        shaped = self._shape(text)
        return sum(p.x_advance for _, p in shaped) * size / self.upem + track * size * len(shaped)

    def path(self, text: str, size: float, x: float, y: float, track: float = 0.0) -> str:
        scale, pen_x, out = size / self.upem, 0.0, []
        for info, pos in self._shape(text):
            pen = SVGPathPen(self.glyphs, lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
            origin = (x + (pen_x + pos.x_offset) * scale, y - pos.y_offset * scale)
            self.glyphs[self.order[info.codepoint]].draw(TransformPen(pen, (scale, 0, 0, -scale, *origin)))
            out.append(pen.getCommands())
            pen_x += pos.x_advance + track * size / scale
        return "".join(out)


def build() -> str:
    display = Face("bricolage-grotesque-latin-800-normal.woff2")
    body = Face("inter-latin-400-normal.woff2")
    mono = Face("jetbrains-mono-latin-700-normal.woff2")

    # the title and the line under it, as wide as on the still banner
    t1, t2, track = "Catch the record ", "before it leaks.", -0.035
    size = 100 * 1230 / display.width(t1 + t2, 100, track)
    x0 = W / 2 - display.width(t1 + t2, size, track) / 2
    w1 = display.width(t1, size, track)
    title1 = display.path(t1, size, x0, 239, track)
    title2 = display.path(t2, size, x0 + w1, 239, track)
    prism = (x0 + w1, x0 + display.width(t1 + t2, size, track))
    sub = "A release check for retrieval pipelines. Compares two runs, blocks the one that exposes a private record."
    ssize = 100 * 1245 / body.width(sub, 100)
    subline = body.path(sub, ssize, W / 2 - body.width(sub, ssize) / 2, 310)

    logo = (ROOT / "docs" / "assets" / "brand" / "leakdiff-logo-on-dark.svg").read_text(encoding="utf-8")
    logo = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", logo.strip())
    logo = re.sub(r'id="([a-z])"', r'id="logo-\1"', logo)
    logo = re.sub(r"url\(#([a-z])\)", r"url(#logo-\1)", logo)

    rnd = random.Random(7)
    stars = []
    for i in range(150):
        x, y, r, o = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(.4, 1.3), rnd.uniform(.25, .8)
        twinkle = (f' class="tw" style="animation-duration:{rnd.uniform(3, 7):.1f}s;animation-delay:-{rnd.uniform(0, 7):.1f}s"'
                   if i % 3 == 0 else "")
        stars.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" fill="#d6dcff" opacity="{o:.2f}"{twinkle}/>')

    codes: dict[str, str] = {}
    lanes, blocks = [], []
    for y, row in zip(LANES, PLAN, strict=True):
        parts = []
        for code, col, still_x, d in row:
            if code not in codes:
                codes[code] = mono.path(code, 18, -mono.width(code, 18) / 2, 6.4)
            red = col == "red"
            c = C[col]
            parts.append(
                f'<g class="{"red" if red else "mv"}" style="animation-delay:-{d}s" transform="translate({still_x} 0)">'
                f'<rect x="-200" y="-1" width="161" height="2" fill="url(#tail-{col})"/>'
                f'<g filter="url(#glow)"><rect x="-39" y="-18" width="78" height="36" rx="8" fill="{c}" '
                f'fill-opacity="{".5" if red else ".33"}" stroke="{c}" stroke-width="1.6"/></g>'
                f'<use href="#t-{code}" fill="#fff"/></g>')
            if red:
                said = f"BLOCKED IN CI · {code}"
                sx = GATE - mono.width(said, 15, .12) / 2 + 15 * .12 / 2
                hidden = "" if code == STILL_BLOCKED else ' opacity="0"'
                blocks.append(
                    f'<circle class="ring" style="animation-delay:-{d}s" cx="{GATE}" cy="{y}" r="40" fill="none" '
                    f'stroke="#e08a8a" stroke-width="3" opacity="0"/>'
                    f'<rect class="flash" style="animation-delay:-{d}s" x="{GATE - 1}" y="398" width="2.4" height="154" '
                    f'fill="url(#gate)" opacity=".35"/>'
                    f'<path class="said" style="animation-delay:-{d}s" fill="#e08a8a" d="{mono.path(said, 15, sx, 354, .12)}"{hidden}/>')
        lanes.append(f'<g transform="translate(0 {y})">' + "".join(parts) + "</g>")

    ev = (STOP - FROM) / SPEED / PERIOD * 100  # percent of the run at which a forbidden record reaches the line
    css = (
        f".mv{{animation:mv {PERIOD}s linear infinite}}"
        f"@keyframes mv{{from{{transform:translateX({FROM}px)}}to{{transform:translateX({TO}px)}}}}"
        f".red{{animation:red {PERIOD}s linear infinite}}"
        f"@keyframes red{{0%{{transform:translateX({FROM}px);opacity:1}}{ev:.1f}%{{transform:translateX({STOP}px);opacity:1}}"
        f"{ev + 4:.1f}%{{transform:translateX({STOP}px);opacity:1}}{ev + 7:.1f}%,100%{{transform:translateX({STOP}px);opacity:0}}}}"
        f".ring{{transform-box:fill-box;transform-origin:center;animation:ring {PERIOD}s ease-out infinite}}"
        f"@keyframes ring{{0%,{ev - .1:.1f}%{{transform:scale(.3);opacity:0}}{ev:.1f}%{{transform:scale(.3);opacity:1}}"
        f"{ev + 6:.1f}%,100%{{transform:scale(1.9);opacity:0}}}}"
        f".flash{{animation:flash {PERIOD}s ease-out infinite}}"
        f"@keyframes flash{{0%,{ev - .1:.1f}%{{opacity:.35}}{ev:.1f}%{{opacity:1}}{ev + 8:.1f}%,100%{{opacity:.35}}}}"
        f".said{{animation:said {PERIOD}s ease-out infinite}}"
        f"@keyframes said{{0%,{ev - .1:.1f}%{{opacity:0}}{ev + 1:.1f}%,{ev + 11:.1f}%{{opacity:1}}{ev + 15:.1f}%,100%{{opacity:0}}}}"
        ".tw{animation:tw 5s ease-in-out infinite}@keyframes tw{50%{opacity:.15}}"
        "@media (prefers-reduced-motion:reduce){.mv,.red,.ring,.flash,.said,.tw{animation:none}.ring{opacity:0}}"
    )
    defs = "".join(f'<path id="t-{k}" d="{v}"/>' for k, v in codes.items())
    defs += "".join(f'<linearGradient id="tail-{k}"><stop offset="0" stop-color="{v}" stop-opacity="0"/>'
                    f'<stop offset="1" stop-color="{v}" stop-opacity=".55"/></linearGradient>' for k, v in C.items())
    lines = "".join(f'<line x1="0" x2="{W}" y1="{y}" y2="{y}"/>' for y in LANES)
    glows = "".join([
        _radial("n1", 1420, 0, 560, "#7c5cff", ".34"),
        _radial("n2", 0, 180, 420, "#3b7bff", ".2"),
        _radial("n3", 800, 720, 520, "#ff4d7e", ".24", ' gradientTransform="translate(800 720) scale(1.6 1) translate(-800 -720)"'),
        _radial("n4", 300, 700, 360, "#f5a524", ".12"),
    ])
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in [("0", "#3b7bff"), (".34", "#7c5cff"), (".7", "#ff4d7e"), ("1", "#ffbf46")])
    prism_grad = f'<linearGradient id="prism" gradientUnits="userSpaceOnUse" x1="{prism[0]:.0f}" y1="0" x2="{prism[1]:.0f}" y2="0">{stops}</linearGradient>'
    gate_grad = ('<linearGradient id="gate" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d16262" stop-opacity="0"/>'
                 '<stop offset=".5" stop-color="#d16262"/><stop offset="1" stop-color="#d16262" stop-opacity="0"/></linearGradient>')
    glow = ('<filter id="glow" x="-50%" y="-80%" width="200%" height="260%"><feGaussianBlur in="SourceGraphic" stdDeviation="5" result="b"/>'
            '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>')
    ground = f'<rect width="{W}" height="{H}" fill="#070919"/>' + "".join(f'<rect width="{W}" height="{H}" fill="url(#n{i})"/>' for i in range(1, 5))
    label = "LeakDiff. Catch the record before it leaks. A release check for retrieval pipelines."
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{label}">
<style>{css}</style>
<defs>
<clipPath id="card"><rect width="{W}" height="{H}" rx="26"/></clipPath>
{glows}
{prism_grad}
{gate_grad}
{glow}
{defs}
</defs>
<g clip-path="url(#card)">
{ground}
{"".join(stars)}
<svg x="677" y="60" width="258" height="56" viewBox="0 0 590 128">{logo}</svg>
<path fill="#f1f3fa" d="{title1}"/><path fill="url(#prism)" d="{title2}"/>
<path fill="#c9cee2" d="{subline}"/>
<g stroke="#ead9c6" stroke-opacity=".09" stroke-dasharray="3 7">{lines}</g>
<rect x="{GATE - 1}" y="398" width="2.4" height="154" fill="url(#gate)" opacity=".35"/>
<circle cx="{GATE}" cy="{LANES[1]}" r="37" fill="none" stroke="#d16262" stroke-opacity=".75" stroke-width="2"/>
<circle cx="{GATE}" cy="{LANES[1]}" r="61" fill="none" stroke="#d16262" stroke-opacity=".3" stroke-width="2"/>
{"".join(lanes)}
{"".join(blocks)}
</g>
</svg>
"""


def _radial(name: str, cx: float, cy: float, r: float, colour: str, opacity: str, extra: str = "") -> str:
    return (f'<radialGradient id="{name}" cx="{cx}" cy="{cy}" r="{r}" gradientUnits="userSpaceOnUse"{extra}>'
            f'<stop offset="0" stop-color="{colour}" stop-opacity="{opacity}"/>'
            f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></radialGradient>')


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else OUT
    out.write_text(build(), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
