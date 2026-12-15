#!/usr/bin/env python3
"""Stop anything untrue or private from leaving in an application.

    python3 scripts/fact_guard.py cv <file.tex>
    python3 scripts/fact_guard.py text <file.txt> [--source jd.md ...]
    python3 scripts/fact_guard.py answers <answers.json> [--source jd.md ...]

Three checks, all mechanical, none a substitute for reading the thing:

1. Banned claims. Tools and qualifications Francois does not hold must not
   appear at all: Argus, CoStar, Yardi, Bloomberg, CFA, ACA, ACCA, CIMA, MRICS
   and the retired figures and titles.
2. Figures. Every number in a CV must already be in the fact bank or one of
   the two baseline CVs. In a letter or an answer, a number may also come from
   a named source (the posting, research notes); anything else is listed.
3. Private numbers. Nothing shaped like a passport, National Insurance,
   Social Security or bank number, or a date of birth.

Exit 0 clean, 1 something to fix, 2 could not read the input.
"""
from __future__ import annotations

import argparse
import json
import re
from typing import Any
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FACT_SOURCES = [
    REPO_ROOT / "profile" / "master.md",
    REPO_ROOT / "profile" / "application-answers.md",
    REPO_ROOT / "resume.tex",
    REPO_ROOT / "resume-research.tex",
]

# (pattern, what to say). Acronyms are case-sensitive on purpose: "aca" inside
# "academic" is not a claim; "ACA" is.
BANNED: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bargus\b", re.I), "Argus - not a tool he has"),
    (re.compile(r"\bco-?star\b", re.I), "CoStar - not a tool he has"),
    (re.compile(r"\byardi\b", re.I), "Yardi - not a tool he has"),
    (re.compile(r"\bbloomberg\b", re.I), "Bloomberg - not a tool he has"),
    (re.compile(r"\bCFA\b"), "CFA - not held, not a candidate"),
    (re.compile(r"\bchartered financial analyst\b", re.I), "CFA - not held, not a candidate"),
    (re.compile(r"\bACA\b"), "ACA - not held"),
    (re.compile(r"\bACCA\b"), "ACCA - not held"),
    (re.compile(r"\bCIMA\b"), "CIMA - not held"),
    (re.compile(r"\b[AF]?MRICS\b"), "MRICS - he is a Student Member only"),
    (re.compile(r"\bchartered surveyor\b", re.I), "Chartered surveyor - he is a RICS Student Member only"),
    (re.compile(r"\$\s?38\s?(m|mn|million)\b", re.I), "$38m - retired figure; the development is c.$50m"),
    (re.compile(r"credit risk analyst\s*\(summer placement\)", re.I), "retired Meridian title"),
]

# Every one of these needs the value itself, not just the word. A line that says
# "the form asks for your sort code" is a note; "sort code 12-34-56" is a leak.
PRIVATE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-CEGHJ-PR-TW-Z]{2}[\s-]?\d{2}[\s-]?\d{2}[\s-]?\d{2}[\s-]?[A-D]\b", re.I), "looks like a National Insurance number"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "looks like a US Social Security number"),
    (re.compile(r"\b(?:ssn|social security)\b[^.\n]{0,30}?\b\d{9}\b", re.I), "looks like a US Social Security number"),
    (re.compile(r"\bpassport\b(?:\s*(?:no\.?|number|num\.?|#))?[^.\n]{0,30}?\b[A-Z]{0,2}\d{7,9}\b", re.I), "looks like a passport number"),
    (re.compile(r"\b\d{2}-\d{2}-\d{2}\b"), "looks like a bank sort code"),
    (re.compile(r"\bsort code\b[^.\n]{0,12}?\d{2}\s?\d{2}\s?\d{2}\b", re.I), "looks like a bank sort code"),
    (re.compile(r"\b(?:account|acct)\b\s*(?:no\.?|number|num\.?|#)?[^.\n\d]{0,12}\d{8}\b", re.I), "looks like a bank account number"),
    (re.compile(r"\bIBAN\b[^.\n]{0,12}[A-Z]{2}\s?\d{2}", re.I), "looks like an IBAN"),
    (re.compile(r"(?:\bdate of birth\b|\bd\.?o\.?b\b\.?|\bborn\b)[^.\n]{0,20}?"
                r"(?:\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9},?\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\b(?:19|20)\d{2}\b)", re.I),
     "date of birth"),
]

# A question that asks for one of these is never answered with a value. It is flagged for him.
PRIVATE_QUESTION = re.compile(
    r"date of birth|\bd\.?o\.?b\b|\bbirth ?date\b|passport (?:no\b|num|#)|national insurance|\bNI (?:no\b|num)|\bNINO\b|"
    r"social security|\bSSN\b|sort code|account (?:no\b|num)|\bIBAN\b|bank detail|routing number|"
    r"licen[cs]e (?:no\b|num)|visa (?:no\b|num)|share code|\bBRP\b", re.I)

NUMBER = re.compile(r"[$£€]?\d[\d,]*(?:\.\d+)?\+?\s?(?:%|bn|billion|mn|million|m\b|k\b|x\b)?", re.I)


def detex(text: str) -> str:
    """Enough LaTeX removed that words and figures read as they print."""
    if "\\begin{document}" in text:
        text = text.split("\\begin{document}", 1)[1]
    text = re.sub(r"(?<!\\)%.*", "", text)                      # comments
    text = re.sub(r"\\(vspace|hspace)\*?\{[^}]*\}", " ", text)   # layout lengths are not claims
    text = re.sub(r"\\\\\[[^\]]*\]", " ", text)
    text = re.sub(r"\\href\{[^}]*\}", " ", text)
    text = text.replace("\\$", "$").replace("\\%", "%").replace("\\&", "&").replace("\\#", "#").replace("\\_", "_")
    text = text.replace("---", " - ").replace("--", "-").replace("~", " ")
    text = re.sub(r"\\[a-zA-Z]+\*?", " ", text)
    return text.replace("{", " ").replace("}", " ")


def norm_number(tok: str) -> str:
    t = tok.lower().replace(",", "").replace(" ", "")
    t = t.replace("million", "m").replace("mn", "m").replace("billion", "bn")
    return t.rstrip(".")


def numbers_in(text: str) -> set[str]:
    out: set[str] = set()
    for m in NUMBER.finditer(text):
        tok = norm_number(m.group(0))
        if tok:
            out.add(tok)
            bare = re.sub(r"^[$£€]", "", tok)
            out.add(bare)                      # "$400k" also vouches for "400k"
            out.add(re.sub(r"[^\d.]", "", bare) or bare)
    return out


def allowed_numbers(extra: list[Path]) -> set[str]:
    allowed: set[str] = set()
    for src in FACT_SOURCES + extra:
        try:
            raw = src.read_text(encoding="utf-8")
        except OSError:
            continue
        allowed |= numbers_in(detex(raw) if src.suffix == ".tex" else raw)
        # A phone number is the same number with or without its spaces.
        for m in re.finditer(r"\+?\d[\d ]{8,}\d", raw):
            digits = re.sub(r"\D", "", m.group(0))
            allowed |= {digits, digits[2:] if digits.startswith("44") else digits, "0" + digits[2:] if digits.startswith("44") else digits}
    return allowed


def unknown_numbers(text: str, allowed: set[str]) -> list[str]:
    found: list[str] = []
    for m in NUMBER.finditer(text):
        raw = m.group(0).strip()
        tok = norm_number(raw)
        if not tok or tok in allowed:
            continue
        digits = re.sub(r"[^\d.]", "", tok)
        if digits in ("", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"):
            continue                           # small counts and list numbers
        if raw not in found:
            found.append(raw)
    return found


def private_in(text: str) -> list[str]:
    """Private values found in a piece of text."""
    out: list[str] = []
    for pat, why in PRIVATE:
        line = f"private: {why} - this never goes in a file"
        if pat.search(text) and line not in out:
            out.append(line)
    return out


def answers_private(rows: list[Any]) -> list[str]:
    """Private values in an answer sheet, read with the question beside the answer.

    "Date of birth" / "14/03/2001" is only recognisable as a pair, so each
    answer is read together with its question. And a question that asks for a
    private number gets no value at all: that one is his to type.
    """
    out: list[str] = []
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            continue
        q, a = str(row.get("q") or ""), str(row.get("a") or "")
        found = private_in(a) or private_in(f"{q}: {a}")
        if not found and PRIVATE_QUESTION.search(q) and re.search(r"\d", a):
            found = [f"private: \"{q[:60]}\" asks for a private detail - leave the answer out and flag it for him"]
        for line in found:
            line = f"answer {n}: {line}"
            if line not in out:
                out.append(line)
    return out


def scan(text: str, allowed: set[str], *, strict_numbers: bool) -> tuple[list[str], list[str]]:
    """(problems, things to check)."""
    problems: list[str] = []
    checks: list[str] = []
    for pat, why in BANNED:
        m = pat.search(text)
        if m:
            problems.append(f"banned: {why}  (\"{text[max(0, m.start() - 30):m.end() + 30].strip()}\")")
    problems += private_in(text)
    extra = unknown_numbers(text, allowed)
    if extra:
        line = "figures not in the fact bank or a named source: " + ", ".join(extra[:20])
        (problems if strict_numbers else checks).append(line)
    return problems, checks


def answers_rows(path: Path) -> list[Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("answers") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError("answers file has no list of answers")
    return rows


def answers_text(path: Path) -> str:
    rows = answers_rows(path)
    # Only what he would be *saying*: the answers, not the questions. A form may
    # ask about Argus; the answer is what must not claim it.
    return "\n".join(str(r.get("a") or "") for r in rows if isinstance(r, dict))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Check a CV, letter or answer sheet says nothing untrue or private.")
    ap.add_argument("kind", choices=["cv", "text", "answers"])
    ap.add_argument("file")
    ap.add_argument("--source", action="append", default=[], help="a file whose figures may be quoted (posting, research notes)")
    ap.add_argument("--strict", action="store_true", help="treat unknown figures as failures for text and answers too")
    args = ap.parse_args(argv[1:])

    path = Path(args.file)
    paired: list[str] = []
    try:
        if args.kind == "answers":
            paired = answers_private(answers_rows(path))
        if args.kind == "cv":
            text = detex(path.read_text(encoding="utf-8"))
        elif args.kind == "answers":
            text = answers_text(path)
        else:
            text = path.read_text(encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Cannot read {path}: {exc}")
        return 2

    sources = [Path(s) for s in args.source]
    missing = [s for s in sources if not s.exists()]
    if missing:
        print("Cannot read source: " + ", ".join(str(m) for m in missing))
        return 2
    allowed = allowed_numbers([] if args.kind == "cv" else sources)
    problems, checks = scan(text, allowed, strict_numbers=(args.kind == "cv" or args.strict))
    if paired:
        problems = [p for p in problems if not p.startswith("private:")] + paired

    for p in problems:
        print("FIX  ", p)
    for c in checks:
        print("CHECK", c)
    if problems:
        return 1
    print("Clean." if not checks else "No banned or private content. Confirm the figures above against their source.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
