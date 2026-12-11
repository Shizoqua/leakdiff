"""Build the website's documentation pages from the Markdown in docs/.

    python tools/build_site_docs.py

Standard library only. It understands the small part of Markdown the docs use: headings, paragraphs,
bold, inline code, links, bullet lists, tables and fenced code blocks. Wide tables and code blocks
scroll sideways inside their own box, with a shadow at the edge where more is hidden, and each code
block gets a Copy button when JavaScript is on. Links to other files in the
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
@font-face{font-family:"Bricolage Grotesque";font-weight:800;font-display:swap;
  src:url("assets/fonts/bricolage-grotesque-latin-800-normal.woff2") format("woff2")}
@font-face{font-family:"Inter";font-weight:400;font-display:swap;src:url("assets/fonts/inter-latin-400-normal.woff2") format("woff2")}
@font-face{font-family:"Inter";font-weight:600;font-display:swap;src:url("assets/fonts/inter-latin-600-normal.woff2") format("woff2")}
@font-face{font-family:"JetBrains Mono";font-weight:400;font-display:swap;src:url("assets/fonts/jetbrains-mono-latin-400-normal.woff2") format("woff2")}
:root{--ground:#070919;--panel:#0b0e24;--panel-2:#131838;--line:#1e2340;--line-2:#2a3058;--ink:#f1f3fa;--ink-2:#c9cee2;--ink-3:#8087a6;--blue:#8db1ff;--violet:#7c5cff;--rose:#ff4d7e;--gold:#ffbf46}
*{box-sizing:border-box}
html{background:var(--ground)}
body{margin:0;background:radial-gradient(60% 520px at 85% -80px,rgba(124,92,255,.22),transparent 70%),
  radial-gradient(50% 460px at 0% 120px,rgba(59,123,255,.12),transparent 70%),var(--ground);
  background-repeat:no-repeat;color:var(--ink);font-family:"Inter",system-ui,sans-serif;font-size:17px;line-height:1.65;-webkit-font-smoothing:antialiased}
a{color:var(--blue)}a:hover{color:#fff}
a:focus-visible{outline:2px solid var(--gold);outline-offset:3px;border-radius:4px}
nav{display:flex;flex-wrap:wrap;gap:16px;justify-content:space-between;align-items:center;padding:18px 24px;max-width:1200px;margin:0 auto}
nav a{color:var(--ink-2);text-decoration:none}nav a:hover{color:#fff}
.mark{display:flex;align-items:center;gap:11px;color:var(--ink);
  font-family:"Bricolage Grotesque",sans-serif;font-weight:800;letter-spacing:-.03em;font-size:24px}
.mark svg{width:34px;height:34px}
.links{display:flex;flex-wrap:wrap;gap:8px 28px;font-size:15px}
.links a[aria-current]{color:var(--ink)}
main{max-width:820px;margin:0 auto;padding:24px 24px 80px}
h1,h2{font-family:"Bricolage Grotesque",sans-serif;font-weight:800;letter-spacing:-.03em;line-height:1.08}
h1{font-size:clamp(34px,5vw,52px);margin:28px 0 18px;
  background:linear-gradient(95deg,#f1f3fa 30%,#b0a0ff 70%,#ff86a6);-webkit-background-clip:text;background-clip:text;color:transparent}
h2{font-size:clamp(24px,3vw,32px);margin:56px 0 12px;padding-top:26px;border-top:1px solid var(--line)}
p,li{color:var(--ink-2)}
strong{color:var(--ink)}
code{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.88em;color:var(--ink)}
:not(pre)>code{background:var(--panel-2);border:1px solid var(--line-2);border-radius:6px;padding:1px 6px}
pre,.table{--edge:#060816;background:
  linear-gradient(to right,var(--edge) 40%,transparent) left/36px 100% no-repeat local,
  linear-gradient(to left,var(--edge) 40%,transparent) right/36px 100% no-repeat local,
  linear-gradient(to right,rgba(141,177,255,.42),transparent) left/16px 100% no-repeat scroll,
  linear-gradient(to left,rgba(141,177,255,.42),transparent) right/16px 100% no-repeat scroll,var(--edge)}
pre{border:1px solid var(--line-2);border-radius:14px;padding:18px 20px;overflow-x:auto;line-height:1.6;
  box-shadow:0 0 40px rgba(124,92,255,.10)}
pre:focus-visible,.table:focus-visible{outline:2px solid var(--gold);outline-offset:3px}
.code{position:relative}
.code pre{padding-right:92px}
.copy{position:absolute;top:8px;right:8px;min-width:64px;min-height:44px;padding:6px 14px;cursor:pointer;
  font:500 13px "JetBrains Mono",ui-monospace,monospace;color:var(--ink-2);background:var(--panel-2);
  border:1px solid var(--line-2);border-radius:9px}
.copy:hover{color:#fff;border-color:var(--violet)}
pre code{font-size:14px;color:var(--ink-2)}
.table{--edge:#0b0e24;overflow-x:auto;border:1px solid var(--line-2);border-radius:14px;margin:16px 0}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:15px}
th,td{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:rgba(124,92,255,.10);color:var(--ink-2);font-weight:600}
td code{white-space:nowrap}
tbody tr:last-child td{border-bottom:0}
td{color:var(--ink-2)}
footer{border-top:1px solid var(--line);padding:28px 24px;font-size:14px;color:var(--ink-3)}
footer div{max-width:1200px;margin:0 auto;display:flex;flex-wrap:wrap;gap:12px 28px;justify-content:space-between}
footer span{display:flex;flex-wrap:wrap;gap:4px 24px}
footer a{color:var(--ink-3);text-decoration:none;padding:6px 0}footer a:hover{color:#fff}
""".strip()

_D = "M20 14H56a50 50 0 0 1 0 100H20ZM41 35V93H56a29 29 0 0 0 0-58Z"
MARK = (
    '<svg viewBox="0 0 128 128" aria-hidden="true"><defs>'
    '<linearGradient id="slip" gradientUnits="userSpaceOnUse" x1="80" y1="50" x2="108" y2="78">'
    '<stop offset="0" stop-color="#ff4d7e"/><stop offset="1" stop-color="#ffbf46"/></linearGradient>'
    '<clipPath id="band-a"><rect width="140" height="43"/></clipPath><clipPath id="band-b"><rect y="50" width="52" height="28"/></clipPath>'
    '<clipPath id="band-c"><rect x="52" y="50" width="88" height="28"/></clipPath>'
    '<clipPath id="band-d"><rect y="85" width="140" height="43"/></clipPath></defs>'
    f'<g fill="#f1f3fa" fill-rule="evenodd"><path clip-path="url(#band-a)" d="{_D}"/>'
    f'<path clip-path="url(#band-b)" d="{_D}"/><path clip-path="url(#band-d)" d="{_D}"/></g>'
    f'<g transform="translate(17 0)"><path clip-path="url(#band-c)" fill="url(#slip)" fill-rule="evenodd" d="{_D}"/></g></svg>'
)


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
            out.append(f'<pre tabindex="0"><code{cls}>{escape(chr(10).join(block))}</code></pre>')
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
<meta name="description" content="A step-by-step guide to writing LeakDiff labels, recording two runs and reading the report. All data in it is made up.">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#070919">
<link rel="icon" href="assets/favicon.svg" type="image/svg+xml">
<style>
{STYLE}
</style>
</head>
<body>
<nav aria-label="Main">
  <a class="mark" href="index.html" aria-label="LeakDiff home">{MARK}LeakDiff</a>
  <div class="links">
    <a href="index.html#checks">What it checks</a>
    <a href="index.html#demo">Run the demo</a>
    <a href="index.html#ci">Use it in CI</a>
    <a href="tutorial.html" aria-current="page">Tutorial</a>
    <a href="{REPO}">GitHub</a>
  </div>
</nav>
<main>
<!-- Built by tools/build_site_docs.py from {escape(source)}. Edit the Markdown, then rebuild. -->
{body}
</main>
<footer><div><span>LeakDiff · MIT licence · by Lanre Shittu</span><span>
<a href="{REPO}/blob/main/docs/run-format.md">Run format</a>
<a href="{REPO}/blob/main/docs/labels-format.md">Labels format</a>
<a href="{REPO}/blob/main/docs/findings.md">Findings</a>
<a href="{REPO}/blob/main/docs/privacy.md">Privacy</a>
<a href="{REPO}/blob/main/docs/DECISIONS.md">Design decisions</a>
<a href="{REPO}/blob/main/CHANGELOG.md">Changelog</a>
<a href="{REPO}/blob/main/SECURITY.md">Security</a>
<a href="{REPO}/edit/main/{escape(source)}">Suggest a change to this page</a></span></div></footer>
<script>
// Each code block gets a Copy button. Without JavaScript there is no button, and the text can still be selected.
document.querySelectorAll('pre').forEach(pre => {{
  const box = document.createElement('div'), button = document.createElement('button');
  box.className = 'code'; button.type = 'button'; button.className = 'copy'; button.textContent = 'Copy';
  button.addEventListener('click', async () => {{
    try {{ await navigator.clipboard.writeText(pre.textContent); button.textContent = 'Copied'; }} catch {{ button.textContent = 'Select and copy'; }}
    setTimeout(() => {{ button.textContent = 'Copy'; }}, 1800);
  }});
  pre.replaceWith(box); box.append(button, pre);
}});
</script>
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
