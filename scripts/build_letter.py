#!/usr/bin/env python3
"""Set a cover letter as a one-page PDF that matches the CV.

    python3 scripts/build_letter.py <letter.txt> --company "Name" --out <letter.pdf> [--date "15 December 2026"]

`letter.txt` is plain text: the greeting, the paragraphs and the sign-off,
with a blank line between paragraphs. The header (his name and contact line,
taken from the CV so the two always agree) and the date are added here.

Every character of the letter is escaped before it reaches LaTeX. Text that
came from a job posting can therefore not run a command, and a stray `&` or
`%` cannot break or silently truncate the letter.

Exit 0 one page; 1 not one page, or too long or short to be a good letter;
2 did not compile or bad input; 3 no LaTeX engine here.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pdf  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
CV = REPO_ROOT / "resume.tex"

MIN_WORDS, MAX_WORDS = 180, 420

ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#",
    "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "<": r"\textless{}", ">": r"\textgreater{}", "|": r"\textbar{}", '"': "''",
    "\u2018": "`", "\u2019": "'", "\u201c": "``", "\u201d": "''",
    "\u2013": "--", "\u2014": "---", "\u2026": "...", "\u00a0": "~", "\u00a3": r"\pounds{}",
    "\u20ac": r"\texteuro{}",
}
# Characters that print as something plain. Unusual hyphens and spaces come in
# with pasted text and must not vanish: "long-term" is not "longterm".
ESCAPES.update({ch: "-" for ch in "\u2010\u2011\u2012\u2212"})
ESCAPES.update({ch: " " for ch in "\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000"})
ESCAPES.update({"\u00d7": "x", "\u2022": r"\textbullet{}", "\u00b7": r"\textperiodcentered{}",
                "\u00ab": "``", "\u00bb": "''", "\u2032": "'", "\u00b0": r"\textdegree{}"})
# Marks with no width, which carry nothing a reader would miss.
INVISIBLE = set("\u200b\u200c\u200d\u2060\ufeff\u00ad\u200e\u200f\u202a\u202b\u202c\u202d\u202e")


def printable_letter(ch: str) -> bool:
    """Accented Latin letters the T1 fonts carry (Søndergaard, São Paulo, Škoda)."""
    code = ord(ch)
    return ch.isalpha() and (0x00C0 <= code <= 0x017F)


def escape(text: str) -> str:
    """The text made safe for LaTeX.

    Raises ValueError for a visible character it cannot print. A letter that
    silently loses a character from someone's name is worse than no letter.
    """
    out: list[str] = []
    lost: list[str] = []
    for ch in text:
        if ch in ESCAPES:
            out.append(ESCAPES[ch])
        elif ch == "\t":
            out.append(" ")
        elif 32 <= ord(ch) < 127 or printable_letter(ch):
            out.append(ch)
        elif ord(ch) < 32 or 127 <= ord(ch) < 160 or ch in INVISIBLE:
            continue                      # control characters: nothing to print
        elif ch not in lost:
            lost.append(ch)
    if lost:
        named = ", ".join(f"{c!r} (U+{ord(c):04X})" for c in lost[:8])
        raise ValueError(f"the letter has characters that cannot be printed: {named}. Reword or replace them.")
    return "".join(out)


def paragraphs(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    paras = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    return [p for p in paras if p]


def header_from_cv() -> str:
    """The CV's own header block, so the letter can never disagree with it."""
    tex = CV.read_text(encoding="utf-8")
    m = re.search(r"\\begin\{center\}(.*?)\\end\{center\}", tex, re.S)
    if not m:
        raise ValueError("could not find the header block in resume.tex")
    lines = m.group(1).strip().splitlines()
    # Name and contact line only. The right-to-work line belongs on the CV.
    keep = [ln for ln in lines if "right to work" not in ln]
    block = "\n".join(keep).rstrip()
    return re.sub(r"\\\\\[2pt\]\s*$", "", block)


def letter_tex(body: str, company: str, on: str) -> str:
    paras = paragraphs(body)
    if not paras:
        raise ValueError("the letter is empty")
    body_tex = "\n\n".join(escape(p) for p in paras)
    return "\n".join([
        r"\documentclass[11pt, a4paper]{article}",
        r"\usepackage[top=2.2cm, bottom=2.2cm, left=2.4cm, right=2.4cm]{geometry}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage{lmodern}",
        r"\usepackage{textcomp}",
        r"\usepackage{microtype}",
        r"\usepackage{hyperref}",
        r"\hypersetup{colorlinks=false, pdfborder={0 0 0}}",
        r"\pagestyle{empty}",
        r"\setlength{\parindent}{0pt}",
        r"\setlength{\parskip}{9pt}",
        r"\begin{document}",
        r"\begin{center}",
        header_from_cv(),
        r"\end{center}",
        r"\vspace{10pt}",
        escape(on),
        "",
        escape(company),
        r"\vspace{4pt}",
        "",
        body_tex,
        r"\end{document}",
        "",
    ])


def word_count(body: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", body))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Set a cover letter as a one-page PDF.")
    ap.add_argument("letter", type=Path)
    ap.add_argument("--company", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--date", default=None, help='as it should print, e.g. "15 December 2026"')
    args = ap.parse_args(argv[1:])

    try:
        body = args.letter.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Cannot read {args.letter}: {exc}")
        return 2
    if not args.company.strip():
        print("A letter needs the company's name.")
        return 2
    on = args.date or date.today().strftime("%-d %B %Y")
    try:
        tex = letter_tex(body, args.company.strip()[:120], on[:40])
    except ValueError as exc:
        print(str(exc))
        return 2

    with tempfile.TemporaryDirectory(prefix="letter-") as tmp:
        src = Path(tmp) / "letter.tex"
        src.write_text(tex, encoding="utf-8")
        code, message = build_pdf.build(src, args.out)
    if code == 1 and "pages" in message:
        print(message.replace("a CV is one page. Cut the weakest bullet", "a letter is one page. Cut a paragraph"))
        return 1
    if code != 0:
        print(message)
        return code
    words = word_count(body)
    if words > MAX_WORDS:
        print(f"One page, but {words} words. Over {MAX_WORDS} reads as padding - cut it down.")
        return 1
    if words < MIN_WORDS:
        print(f"One page, but only {words} words. Under {MIN_WORDS} reads as a form letter - say something specific.")
        return 1
    print(f"One page, {words} words. Compiled clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
