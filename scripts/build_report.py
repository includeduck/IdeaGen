"""Build the report PDF from docs/report/report.md (brief: at most 10 pages without screenshots).

    python -m pip install markdown==3.7 pypdf==5.4.0
    python scripts/build_report.py              # -> docs/report/report.pdf, prints the page count

Markdown -> HTML (tables, figure inlined) -> PDF with headless Chrome or Edge (A4, print CSS).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "report" / "report.md"
OUT = ROOT / "docs" / "report" / "report.pdf"

CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
body { font: 10pt/1.38 "Segoe UI", Arial, sans-serif; color: #111; }
h1 { font-size: 17pt; margin: 0 0 2pt; }
h2 { font-size: 12.5pt; margin: 13pt 0 4pt; border-bottom: 1px solid #ccc; padding-bottom: 2pt;
     break-after: avoid; }
p, li { margin: 3pt 0; }
ul { margin: 3pt 0; padding-left: 16pt; }
table { border-collapse: collapse; margin: 5pt 0; font-size: 9pt; break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 2pt 5pt; text-align: left; vertical-align: top; }
th { background: #f1f1f1; }
code { font: 8.8pt Consolas, monospace; background: #f4f4f4; padding: 0 2px; }
img { width: 100%; max-height: 105mm; object-fit: contain; display: block; margin: 6pt 0 2pt; }
em { color: #333; }
h2#appendix-a-screenshots { break-before: page; }
.shot { break-inside: avoid; margin: 0 0 8pt; }
.shot img { max-height: 118mm; border: 1px solid #ccc; }
.shot p { margin: 2pt 0 0; font-size: 9pt; }
"""


def browser() -> str:
    candidates = [
        os.environ.get("CHROME", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "google-chrome",
        "chromium",
        "msedge",
    ]
    for c in candidates:
        if c and (Path(c).exists() or shutil.which(c)):
            return c
    sys.exit("no Chrome/Edge found; set CHROME=<path>")


def main() -> int:
    md = SRC.read_text(encoding="utf-8")
    svg = (SRC.parent / "architecture.svg").read_text(encoding="utf-8")
    body = markdown.markdown(md, extensions=["tables", "toc", "sane_lists"])
    # inline the figure so the PDF never depends on a file path
    body = body.replace('<img alt="Architecture" src="architecture.svg" />', svg)
    # screenshots: the page is rendered from a temp folder, so point images at the real files
    body = re.sub(
        r'src="(screenshots/[^"]+)"',
        lambda m: f'src="{(SRC.parent / m.group(1)).resolve().as_uri()}"',
        body,
    )
    html = f"<!doctype html><meta charset=utf-8><style>{CSS}</style><body>{body}</body>"
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "report.html"
        page.write_text(html, encoding="utf-8")
        subprocess.run(
            [
                browser(),
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--user-data-dir={tmp}",
                f"--print-to-pdf={OUT}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    pages = len(PdfReader(OUT).pages)
    print(f"{OUT.relative_to(ROOT)}: {pages} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
