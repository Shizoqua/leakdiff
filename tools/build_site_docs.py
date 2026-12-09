"""Build the website's documentation pages from the Markdown in docs/.

    python tools/build_site_docs.py

Standard library only. It understands the small part of Markdown the docs use: headings, paragraphs,
bold, inline code, links, bullet lists, tables and fenced code blocks. Links to other files in the
repository become links to them on GitHub. A test rebuilds each page and fails if the committed
copy differs, so the website and docs/ can't drift apart.
"""
from __future__ import annotations

import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Shizoqua/leakdiff"
PAGES = {  # Markdown source -> page under site/
    "docs/tutorial-first-labels.md": "tutorial.html",
}

STYLE = """
@font-face{font-family:"Inter";font-weight:400;font-display:swap;src:url("assets/fonts/inter-latin-400-normal.woff2") format("woff2")}
@font-face{font-family:"Inter";font-weight:600;font-display:swap;src:url("assets/fonts/inter-latin-600-normal.woff2") format("woff2")}
@font-face{font-family:"Space Grotesk";font-weight:700;font-display:swap;src:url("assets/fonts/space-grotesk-latin-700-normal.woff2") format("woff2")}
@font-face{font-family:"JetBrains Mono";font-weight:400;font-display:swap;src:url("assets/fonts/jetbrains-mono-latin-400-normal.woff2") format("woff2")}
:root{--ground:#0f1722;--panel:#141d2a;--panel-2:#19243a;--line:#243245;--ink:#e8edf3;--ink-2:#c9d3df;--ink-3:#9fb0c3;--accent:#ff6b5e}
*{box-sizing:border-box}
body{margin:0;background:var(--ground);color:var(--ink);font-family:"Inter",system-ui,sans-serif;font-size:17px;line-height:1.65;-webkit-font-smoothing:antialiased}
a{color:#8cc2ff}a:hover{color:#fff}
a:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:4px}
nav{display:flex;flex-wrap:wrap;gap:16px;justify-content:space-between;align-items:center;padding:22px 24px;max-width:1120px;margin:0 auto}
nav a{color:var(--ink-2);text-decoration:none}nav a:hover{color:#fff}
.mark{font-family:"Space Grotesk",sans-serif;font-weight:700;font-size:24px;color:var(--ink)}
.mark span{color:var(--accent)}
.links{display:flex;flex-wrap:wrap;gap:8px 28px;font-size:15px}
main{max-width:820px;margin:0 auto;padding:24px 24px 80px}
h1,h2{font-family:"Space Grotesk",sans-serif;font-weight:700;letter-spacing:-.5px;line-height:1.15}
h1{font-size:clamp(32px,4.4vw,46px);margin:24px 0 16px}
h2{font-size:clamp(24px,2.8vw,30px);margin:56px 0 12px;padding-top:24px;border-top:1px solid var(--line)}
p,li{color:var(--ink-2)}
strong{color:var(--ink)}
code{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.88em;color:var(--ink)}
:not(pre)>code{background:var(--panel-2);border:1px solid var(--line);border-radius:5px;padding:1px 6px}
pre{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px 20px;overflow-x:auto;line-height:1.6}
pre code{font-size:14px;color:var(--ink-2)}
.table{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin:16px 0}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:15px}
th,td{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--panel-2);color:var(--ink-2);font-weight:600}
tbody tr:last-child td{border-bottom:0}
td{color:var(--ink-2)}
footer{border-top:1px solid #1c2738;padding:28px 24px;font-size:14px;color:var(--ink-3)}
footer div{max-width:1120px;margin:0 auto;display:flex;flex-wrap:wrap;gap:12px 28px;justify-content:space-between}
footer a{color:var(--ink-3);text-decoration:none}footer a:hover{color:#fff}
""".strip()


def _link(target: str, source: str) -> str:
    """Point repository-relative links at GitHub; keep web and in-page links as they are."""
    if re.match(r"^(?:[a-z]+:|#)", target):
        return target
    base = (Path(source).parent / target).as_posix()
    parts: list[str] = []
    for part in base.split("/"):
        if part == "..":
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    path = "/".join(parts)
    kind = "tree" if target.endswith("/") else "blob"
    return f"{REPO}/{kind}/main/{path}" + ("/" if target.endswith("/") else "")


def _inline(text: str, source: str) -> str:
    pieces = re.split(r"(`[^`]+`)", text)
    out = []
    for piece in pieces:
        if piece.startswith("`") and piece.endswith("`") and len(piece) > 1:
            out.append(f"<code>{escape(piece[1:-1])}</code>")
            continue
        out.append(escape(piece, quote=False))
    # Bold after code, so a bold word that is also code (**`fields`**) works.
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", "".join(out))

    def link(match: re.Match[str]) -> str:
        return f'<a href="{escape(_link(match.group(2), source))}">{match.group(1)}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, html)


def _table(rows: list[str], source: str) -> str:
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in rows]
    head, body = cells[0], cells[2:]
    lines = ['<div class="table" tabindex="0" role="region"><table>', "<thead><tr>"]
    lines += [f'<th scope="col">{_inline(c, source)}</th>' for c in head]
    lines.append("</tr></thead><tbody>")
    for row in body:
        lines.append("<tr>" + "".join(f"<td>{_inline(c, source)}</td>" for c in row) + "</tr>")
    lines.append("</tbody></table></div>")
    return "\n".join(lines)


def to_html(markdown: str, source: str) -> tuple[str, str]:
    """Return (title, body html)."""
    lines = markdown.splitlines()
    out: list[str] = []
    title = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            lang = line[3:].strip()
            block = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            cls = f' class="language-{escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{escape(chr(10).join(block))}</code></pre>")
            i += 1
            continue
        if line.startswith("# "):
            title = line[2:].strip()
            out.append(f"<h1>{_inline(title, source)}</h1>")
        elif line.startswith("## "):
            text = line[3:].strip()
            slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
            out.append(f'<h2 id="{slug}">{_inline(text, source)}</h2>')
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(_table(rows, source))
            continue
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{_inline(lines[i][2:].strip(), source)}</li>")
                i += 1
            out.append("<ul>\n" + "\n".join(items) + "\n</ul>")
            continue
        elif line.strip():
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#|```|\||- )", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{_inline(' '.join(para), source)}</p>")
            continue
        i += 1
    return title, "\n".join(out)


def page(markdown: str, source: str) -> str:
    title, body = to_html(markdown, source)
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · LeakDiff</title>
<meta name="description" content="A step-by-step guide to writing LeakDiff labels, recording two runs and reading the report.">
<meta name="color-scheme" content="dark">
<link rel="icon" href="assets/favicon.svg" type="image/svg+xml">
<style>
{STYLE}
</style>
</head>
<body>
<nav aria-label="Main">
  <a class="mark" href="index.html" aria-label="LeakDiff home">Leak<span>Diff</span></a>
  <div class="links">
    <a href="index.html">Home</a>
    <a href="tutorial.html" aria-current="page">Tutorial</a>
    <a href="{REPO}/blob/main/docs/labels-format.md">Labels format</a>
    <a href="{REPO}">GitHub</a>
  </div>
</nav>
<main>
<!-- Built by tools/build_site_docs.py from {escape(source)}. Edit the Markdown, then rebuild. -->
{body}
</main>
<footer><div><span>LeakDiff · MIT licence · by Lanre Shittu</span><a href="{REPO}/edit/main/{escape(source)}">Suggest a change to this page</a></div></footer>
</body>
</html>
"""


def build() -> dict[str, str]:
    return {target: page((ROOT / source).read_text(encoding="utf-8"), source) for source, target in PAGES.items()}


def main() -> int:
    for target, html in build().items():
        path = ROOT / "site" / target
        path.write_text(html, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
