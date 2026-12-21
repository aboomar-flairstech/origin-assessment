"""Build a client-version Word document (.docx) from a plain-English client Markdown file.

Needs only Python itself (3.10 or newer); word_writer.py writes the file.

Usage:
    python -I build_client_docx.py <client.md> <out.docx> [--browser <path-to-edge-or-chrome>]

The client Markdown starts with a front-matter block:

    ---
    number: 08
    title: Deployment Topology Diagram
    client: Example Client
    product: Example Product
    applications: web application, REST API, desktop tools
    date: December 2026
    ---

then uses a small Markdown subset: `#`/`##`/`###` headings, paragraphs, `- ` bullets, `1. `
numbered items, pipe tables, `> ` call-outs, **bold**, *italic*, `code`, and ```mermaid fences.
Mermaid diagrams are rendered to PNG with headless Edge or Chrome and the pinned Mermaid library
in assets/vendor, downloaded the first time a diagram needs it; when rendering fails the
diagram source is shown as a note and a warning is printed, so REVIEW.md can record it.

Table cells that are exactly a severity word (Critical / High / Medium / Low) are coloured, with
the word kept, so the document still reads in black and white.
"""

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
# "python -I" leaves the script's own folder off the import path.
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from word_writer import WordFile, crop_png, paragraph, run, table  # noqa: E402

MERMAID_JS = SKILL_DIR / "assets" / "vendor" / "mermaid-11.4.1.min.js"
# The first one found draws the diagrams. Edge and Chrome share one engine, so the pictures look the same.
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
)

ACCENT = "4F46E5"
MUTED = "6B7280"
SEVERITY_FILL = {
    "critical": ("8B1A1A", "FFFFFF"),
    "high": ("E06C1B", "FFFFFF"),
    "medium": ("F2B705", "1F2333"),
    "low": ("2F6FD6", "FFFFFF"),
}
HEADER_FILL = "E8E7F8"
BAND_FILL = "F6F6FB"
QUOTE_FILL = "EEF0FF"

warnings: list[str] = []


# ---------------------------------------------------------------- front matter and blocks
def split_front_matter(text: str) -> tuple[dict, str]:
    meta: dict = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip().lower()] = value.strip()
            text = text[end + 4 :]
    return meta, text.lstrip("\n")


def parse_blocks(text: str) -> list[tuple]:
    lines = text.splitlines()
    blocks: list[tuple] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            lang = line[3:].strip().lower()
            body = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            blocks.append(("code", lang, "\n".join(body)))
            i += 1
            continue
        heading = re.match(r"^(#{1,3})\s+(.*)$", line)
        if heading:
            blocks.append(("h", len(heading.group(1)), heading.group(2).strip()))
            i += 1
            continue
        if line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            blocks.append(("table", rows))
            continue
        if line.startswith("> "):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i][1:].strip())
                i += 1
            blocks.append(("quote", " ".join(quote)))
            continue
        bullet = re.match(r"^\s*[-*]\s+(.*)$", line)
        numbered = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if bullet or numbered:
            kind = "ul" if bullet else "ol"
            items = []
            pattern = r"^\s*[-*]\s+(.*)$" if bullet else r"^\s*\d+[.)]\s+(.*)$"
            while i < len(lines) and re.match(pattern, lines[i]):
                items.append(re.match(pattern, lines[i]).group(1))
                i += 1
            blocks.append((kind, items))
            continue
        para = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
            r"^(#{1,3}\s|```|\s*\||> |\s*[-*]\s|\s*\d+[.)]\s)", lines[i]
        ):
            para.append(lines[i].strip())
            i += 1
        blocks.append(("p", " ".join(para)))
    return blocks


# ---------------------------------------------------------------- inline formatting
INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*|\[[^\]]+\]\([^)]+\))")


def inline(text: str, size: float = 0, color: str = "", bold: bool = False) -> str:
    """The text as Word runs, with **bold**, *italic* and `code` applied; links keep their words only."""
    runs = ""
    for part in INLINE.split(text):
        if not part:
            continue
        run_bold, italic, mono = bold, False, False
        if part.startswith("**") and part.endswith("**"):
            part, run_bold = part[2:-2], True
        elif part.startswith("`") and part.endswith("`"):
            part, mono = part[1:-1], True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            part, italic = part[1:-1], True
        elif part.startswith("[") and "](" in part:
            part = part[1 : part.index("](")]
        runs += run(part, bold=run_bold, italic=italic, color=color, mono=mono,
                    size=(size or 11) - 1 if mono else size)
    return runs


# ---------------------------------------------------------------- blocks to Word
def write_cover(document: WordFile, meta: dict) -> None:
    for _ in range(6):
        document.add(paragraph())
    eyebrow = f"{meta.get('client', '')} · {meta.get('product', '')}".strip(" ·")
    document.add(paragraph(inline(eyebrow, size=12, color=ACCENT, bold=True)))
    number = meta.get("number", "")
    title = f"{number + '. ' if number else ''}{meta.get('title', '')}"
    document.add(paragraph(inline(title, size=28, bold=True), line_below=ACCENT))
    if meta.get("applications"):
        document.add(paragraph(inline(f"Applications in scope: {meta['applications']}", size=11.5, color=MUTED)))
    for _ in range(10):
        document.add(paragraph())
    foot = f"Assessment · Prepared by FlairsTech · {meta.get('date', '')} · CONFIDENTIAL"
    page_break = '<w:r><w:br w:type="page"/></w:r>'
    document.add(paragraph(inline(foot, size=10, color=MUTED, bold=True) + page_break))


def write_table(document: WordFile, rows: list[str]) -> None:
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in rows]
    cells = [r for r in cells if not all(re.fullmatch(r":?-{2,}:?", c or "--") for c in r)]
    if not cells:
        return
    width = max(len(r) for r in cells)
    out = []
    for index, row in enumerate(cells):
        out.append([table_cell(index, text) for text in row + [""] * (width - len(row))])
    document.add(table(out, grid=True))
    document.add(paragraph())


def table_cell(row: int, text: str) -> tuple[str, str]:
    """One cell: its paragraph and its background (heading, severity colour, or every other row banded)."""
    severity = SEVERITY_FILL.get(text.lower().strip("* "))
    if row == 0:
        runs, fill = inline(text, size=9.5, bold=True), HEADER_FILL
    elif severity:
        runs, fill = inline(text.strip("* "), size=9.5, bold=True, color=severity[1]), severity[0]
    else:
        runs, fill = inline(text, size=9.5), BAND_FILL if row % 2 == 0 else ""
    return paragraph(runs, after=0), fill


def find_browser() -> str:
    """The first installed browser that can draw diagrams, or an empty string when there is none."""
    return next((path for path in BROWSERS if Path(path).is_file()), "")


def ensure_mermaid() -> None:
    """Fetch the pinned, checksum-checked diagram library through build_viewer.py, which owns that download."""
    if MERMAID_JS.is_file():
        return
    try:
        spec = importlib.util.spec_from_file_location("build_viewer", SKILL_DIR / "scripts" / "build_viewer.py")
        viewer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(viewer)
        viewer.mermaid_bytes()
    except (OSError, SystemExit) as error:
        warnings.append(f"diagram library not available: {error}")


def render_mermaid(source: str, workdir: Path, index: int, browser: str) -> tuple[bytes, int, int] | None:
    if not MERMAID_JS.is_file() or not Path(browser).is_file():
        return None
    html = workdir / f"diagram-{index}.html"
    png = workdir / f"diagram-{index}.png"
    escaped = source.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><style>body{margin:0;background:#fff}"
        "#c{display:inline-block;padding:12px}</style></head><body><div id='c'>"
        f"<pre class='mermaid'>{escaped}</pre></div><script src='mermaid.min.js'></script>"
        "<script>mermaid.initialize({startOnLoad:true,securityLevel:'strict',theme:'neutral',"
        "fontFamily:'Calibri, Arial, sans-serif'});</script></body></html>",
        encoding="utf-8",
    )
    (workdir / "mermaid.min.js").write_bytes(MERMAID_JS.read_bytes())
    try:
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--force-device-scale-factor=2", "--virtual-time-budget=8000",
             "--window-size=1600,1400", f"--screenshot={png}", html.as_uri()],
            check=False, capture_output=True, timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not png.is_file():
        return None
    try:
        return crop_png(png.read_bytes())
    except ValueError as error:
        warnings.append(f"diagram {index}: {error}")
        return None


def write_diagram(document: WordFile, source: str, workdir: Path, index: int, browser: str) -> None:
    drawn = render_mermaid(source, workdir, index, browser)
    if drawn:
        png, width, height = drawn
        # Mermaid draws small text; never shrink a diagram below 4.8" (it is a 2x render at 96 dpi).
        document.add_picture(png, (width, height), f"diagram-{index}.png", min(6.3, max(4.8, width / 2 / 96)))
        return
    warnings.append(f"diagram {index} could not be rendered; its source is shown")
    document.add(paragraph(inline("Diagram (shown as text — rendering was not available):", size=9.5, color=MUTED)))
    document.add(paragraph(inline(source.replace("\n", " · "), size=9)))


def write_blocks(document: WordFile, blocks: list[tuple], workdir: Path, browser: str) -> None:
    diagrams = 0
    for block in blocks:
        kind = block[0]
        if kind == "h":
            document.add(paragraph(run(block[2]), style=f"Heading{block[1]}"))
        elif kind == "p":
            document.add(paragraph(inline(block[1])))
        elif kind in ("ul", "ol"):
            style = "ListBullet" if kind == "ul" else "ListNumber"
            for item in block[1]:
                document.add(paragraph(inline(item), style=style, after=3))
        elif kind == "quote":
            document.add(table([[(paragraph(inline(block[1], size=10.5)), QUOTE_FILL)]], grid=False))
            document.add(paragraph())
        elif kind == "table":
            write_table(document, block[1])
        elif kind == "code" and block[1] == "mermaid":
            diagrams += 1
            write_diagram(document, block[2], workdir, diagrams, browser)
        elif kind == "code":
            document.add(paragraph(inline(f"`{block[2]}`")))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("out")
    parser.add_argument("--browser", "--edge", default=find_browser())
    args = parser.parse_args()

    meta, body = split_front_matter(Path(args.source).read_text(encoding="utf-8"))
    title = meta.get("title", "")
    document = WordFile(title, footer=f"{meta.get('client', '')} · {title} · Confidential")
    write_cover(document, meta)
    if "```mermaid" in body:
        ensure_mermaid()
    with tempfile.TemporaryDirectory() as tmp:
        write_blocks(document, parse_blocks(body), Path(tmp), args.browser)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    document.save(out)
    print(f"wrote {out}")
    for warning in warnings:
        print(f"warning: {warning}")
    sys.exit(0)


if __name__ == "__main__":
    main()
