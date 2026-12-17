"""A tiny document model rendered to Markdown and to self-contained HTML.

The report has to exist in both formats with identical numbers, so it is built
once as data and rendered twice rather than written as two templates.
"""

import html
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Table:
    caption: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Bullets:
    items: tuple[str, ...]


@dataclass(frozen=True)
class Code:
    text: str


@dataclass(frozen=True)
class Figure:
    """Inline SVG; Markdown output shows only the caption."""

    caption: str
    svg: str


type Block = str | Table | Bullets | Code | Figure


@dataclass
class Section:
    title: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Document:
    title: str
    lead: str
    sections: list[Section] = field(default_factory=list)


def to_markdown(document: Document) -> str:
    lines = [f"# {document.title}", "", document.lead, ""]
    for section in document.sections:
        lines += [f"## {section.title}", ""]
        for block in section.blocks:
            if isinstance(block, str):
                lines += [block, ""]
            elif isinstance(block, Table):
                lines += [f"*{block.caption}*", ""]
                lines.append("| " + " | ".join(block.headers) + " |")
                lines.append("| " + " | ".join("---" for _ in block.headers) + " |")
                lines += ["| " + " | ".join(row) + " |" for row in block.rows]
                lines.append("")
            elif isinstance(block, Bullets):
                lines += [f"- {item}" for item in block.items]
                lines.append("")
            elif isinstance(block, Code):
                lines += ["```bash", block.text, "```", ""]
            else:
                lines += [f"*Figure (HTML report only): {block.caption}*", ""]
    return "\n".join(lines).rstrip() + "\n"


_CSS = """
:root { color-scheme: light dark; --fg: #1c1e21; --muted: #5c6370; --bg: #ffffff;
  --line: #d9dce1; --band: #f5f6f8; --accent: #2456a6; }
@media (prefers-color-scheme: dark) { :root { --fg: #e6e8eb; --muted: #9aa2af;
  --bg: #15171a; --line: #33383f; --band: #1d2024; --accent: #8fb4f0; } }
body { font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--fg);
  background: var(--bg); max-width: 1080px; margin: 2rem auto; padding: 0 1.25rem; }
h1 { font-size: 1.6rem; margin-bottom: .25rem; }
h2 { font-size: 1.2rem; margin-top: 2.2rem; border-bottom: 1px solid var(--line);
  padding-bottom: .3rem; }
p.lead { color: var(--muted); }
table { border-collapse: collapse; width: 100%; margin: .5rem 0 1.25rem;
  font-variant-numeric: tabular-nums; font-size: .9rem; }
caption { text-align: left; color: var(--muted); padding-bottom: .4rem; font-style: italic; }
th, td { border-bottom: 1px solid var(--line); padding: .35rem .55rem; text-align: left;
  vertical-align: top; }
th { background: var(--band); font-weight: 600; }
.scroll { overflow-x: auto; }
pre { background: var(--band); padding: .75rem 1rem; overflow-x: auto; border-radius: 6px; }
figure { margin: 1rem 0; }
figcaption { color: var(--muted); font-style: italic; font-size: .9rem; }
svg text { fill: var(--fg); font: 11px system-ui, sans-serif; }
svg .axis { stroke: var(--muted); stroke-width: 1; }
svg .grid { stroke: var(--line); stroke-width: 1; }
svg .dot { fill: var(--accent); }
"""


def to_html(document: Document) -> str:
    esc = html.escape
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(document.title)}</title>",
        f"<style>{_CSS}</style></head><body>",
        f"<h1>{esc(document.title)}</h1>",
        f'<p class="lead">{esc(document.lead)}</p>',
    ]
    for section in document.sections:
        parts.append(f"<h2>{esc(section.title)}</h2>")
        for block in section.blocks:
            if isinstance(block, str):
                parts.append(f"<p>{esc(block)}</p>")
            elif isinstance(block, Table):
                head = "".join(f'<th scope="col">{esc(h)}</th>' for h in block.headers)
                body = "".join(
                    "<tr>" + "".join(f"<td>{esc(cell)}</td>" for cell in row) + "</tr>"
                    for row in block.rows
                )
                parts.append(
                    f'<div class="scroll"><table><caption>{esc(block.caption)}</caption>'
                    f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
                )
            elif isinstance(block, Bullets):
                parts.append("<ul>" + "".join(f"<li>{esc(i)}</li>" for i in block.items) + "</ul>")
            elif isinstance(block, Code):
                parts.append(f"<pre><code>{esc(block.text)}</code></pre>")
            else:
                parts.append(
                    f"<figure>{block.svg}<figcaption>{esc(block.caption)}</figcaption></figure>"
                )
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"
