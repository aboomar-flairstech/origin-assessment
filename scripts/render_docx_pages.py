"""Render a .docx to page images so its layout can be checked by eye (Windows + Word).

Usage:
    python -I render_docx_pages.py <file.docx> <out-dir> [--dpi 70] [--pages 1-3]

Word (via PowerShell COM) exports the document to PDF; PyMuPDF turns the chosen pages into PNGs
named page-01.png, page-02.png, ... Use it on every client .docx before hand-over. When Word is
not installed, LibreOffice (`soffice --headless --convert-to pdf`) is the fallback.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def export_pdf(docx: Path, pdf: Path) -> None:
    script = (
        "$w = New-Object -ComObject Word.Application; $w.Visible = $false; "
        f"$d = $w.Documents.Open('{docx}', $false, $true); "
        f"$d.ExportAsFixedFormat('{pdf}', 17); $d.Close($false); $w.Quit()"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                            capture_output=True, text=True, timeout=180)
    if pdf.is_file():
        return
    soffice = shutil.which("soffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir",
                        str(pdf.parent), str(docx)], check=False, timeout=180)
    if not pdf.is_file():
        sys.exit(f"Could not export {docx} to PDF: {result.stderr.strip()[:300]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("docx")
    parser.add_argument("out_dir")
    parser.add_argument("--dpi", type=int, default=70)
    parser.add_argument("--pages", default="")
    args = parser.parse_args()

    try:
        import fitz  # PyMuPDF, the one optional add-on
    except ImportError:
        sys.exit("No page pictures without PyMuPDF. Open the Word file and look at it instead.")

    docx = Path(args.docx).resolve()
    out = Path(args.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    pdf = out / (docx.stem + ".pdf")
    export_pdf(docx, pdf)
    document = fitz.open(pdf)
    first, last = 1, document.page_count
    if args.pages:
        bounds = args.pages.split("-")
        first = int(bounds[0])
        last = min(int(bounds[-1]), document.page_count)
    for number in range(first, last + 1):
        page = document.load_page(number - 1)
        page.get_pixmap(dpi=args.dpi).save(out / f"page-{number:02d}.png")
    print(f"{document.page_count} pages; rendered {first}-{last} to {out}")


if __name__ == "__main__":
    main()
