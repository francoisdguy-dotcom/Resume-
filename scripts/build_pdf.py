r"""Compile a CV to PDF and prove it is exactly one page.

    python3 scripts/build_pdf.py resume.tex
    python3 scripts/build_pdf.py applications/acme-analyst/cv.tex --out applications/acme-analyst/cv.pdf

This is the real check that scripts/fit_check.py can only estimate. It needs
pdflatex and pdfinfo; where they are missing it says how to get them and exits
with code 3, so a caller can tell "could not check" from "checked and failed".

Exit codes
    0  compiled, exactly one page, nothing sticking out of the margins
    1  compiled but NOT one page, or text overflows a margin - do not send it
    2  did not compile
    3  no LaTeX engine here - nothing was checked

A CV that is over a page is fixed by cutting the weakest bullet, never by
touching margins, font size or spacing (CLAUDE.md, rule 1).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

INSTALL_HINT = (
    "apt-get update && apt-get install -y --no-install-recommends "
    "texlive-latex-base texlive-latex-recommended texlive-fonts-recommended "
    "texlive-latex-extra lmodern poppler-utils"
)
# Anything wider than this past the margin is visible on paper.
OVERFULL_LIMIT_PT = 2.0


def have_engine() -> bool:
    return bool(shutil.which("pdflatex")) and bool(shutil.which("pdfinfo"))


def page_count(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    match = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not match:
        raise RuntimeError("pdfinfo did not report a page count")
    return int(match.group(1))


def overfull_boxes(log_text: str) -> list[float]:
    """Widths, in points, of every horizontal overflow the engine reported."""
    return [float(m) for m in re.findall(r"Overfull \\hbox \(([\d.]+)pt too wide\)", log_text)]


def build(tex: Path, out: Path | None = None) -> tuple[int, str]:
    """Compile `tex`. Returns (exit code, one-line message)."""
    if not tex.exists():
        return 2, f"{tex} does not exist"
    if not have_engine():
        return 3, f"No LaTeX engine here, so nothing was checked. To install: {INSTALL_HINT}"
    with tempfile.TemporaryDirectory(prefix="cvbuild-") as tmp:
        work = Path(tmp)
        # Copy to a neutral name: a path with spaces or odd characters must not
        # be able to break the engine's command line.
        source = work / "cv.tex"
        source.write_bytes(tex.read_bytes())
        log_text = ""
        for _ in range(2):  # twice, so anything that needs a second pass settles
            proc = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "cv.tex"],
                cwd=work, capture_output=True, text=True, errors="replace", timeout=180,
            )
            log_path = work / "cv.log"
            log_text = log_path.read_text(errors="replace") if log_path.exists() else proc.stdout
            if proc.returncode != 0:
                errors = [line for line in log_text.splitlines() if line.startswith("!")]
                return 2, "Did not compile: " + (errors[0] if errors else "see the LaTeX log")
        pdf = work / "cv.pdf"
        if not pdf.exists():
            return 2, "Did not compile: no PDF was produced"
        pages = page_count(pdf)
        wide = [w for w in overfull_boxes(log_text) if w > OVERFULL_LIMIT_PT]
        if out is not None:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pdf, out)
        if pages != 1:
            return 1, f"{pages} pages - a CV is one page. Cut the weakest bullet and build again."
        if wide:
            return 1, f"One page, but text runs {max(wide):.1f}pt past the margin. Reword that line."
        return 0, "One page. Compiled clean."


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Compile a CV and prove it is one page.")
    ap.add_argument("tex", type=Path)
    ap.add_argument("--out", type=Path, default=None, help="where to save the PDF")
    args = ap.parse_args(argv[1:])
    code, message = build(args.tex, args.out)
    print(message)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
