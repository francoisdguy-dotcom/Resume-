#!/usr/bin/env python3
"""Turn a job's pack into what the browser filler needs.

    python3 scripts/formfill/build_fill.py FOLDER [--country uk|us]

Reads profile/fill-answers.json (standing answers), FOLDER/answers.json (the
pack's answers for this job) and FOLDER/letter.txt if present. Writes:

    FOLDER/fill.json       the answers object fill.js takes
    FOLDER/fill-inject.js  fill.js plus one call; paste it whole into the page
                           (javascript tool). It fills, never submits, and
                           returns the report as plain lines.

The pack's written answers (why this firm, why this role, ...) become `custom`
entries, matched to the form's question by wording. Anything the filler does not
place is listed in its report for the session to fill by hand.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILL_JS = ROOT / "scripts" / "formfill" / "fill.js"
STANDING = ROOT / "profile" / "fill-answers.json"

# Never carried into a fill, whatever the pack says. The filler refuses these too.
NEVER = re.compile(r"referee|reference contact|declar|confirm .*true|criminal|convict|date of birth|\bdob\b|"
                   r"passport|national insurance|\bni number|visa number|licence|license number|bank|sort code|"
                   r"password|signature", re.I)

# Written questions: how the form is likely to word them.
WRITTEN = [
    (re.compile(r"why .*(firm|company|us\b|join|organisation|organization)", re.I),
     r"/why (do you want to |would you like to |are you )?(join|work (for|at|with)|apply (to|for)|choose|interested in) (us|our|the (firm|company|bank|fund|team|group))|why us\b|why (this|our) (firm|company|organisation|organization)/i"),
    (re.compile(r"why .*(role|position|programme|program|scheme|internship|graduate)", re.I),
     r"/why (this|the|our) (role|position|programme|program|scheme|internship)|why (are you|do you want to) appl(y|ying) for (this|the) (role|position|programme|scheme)/i"),
    (re.compile(r"why .*(property|real estate)", re.I),
     r"/why (a career in |are you interested in |)(property|real estate)/i"),
]


def written_match(q, company):
    short = company.lower().split(" (")[0].strip() if company else ""
    for i, (test, pattern) in enumerate(WRITTEN):
        # "Why <Company>?" is the why-this-firm question.
        if test.search(q) or (i == 0 and short and re.search(r"\bwhy\b", q, re.I) and short in q.lower()):
            if company and "firm" in pattern:
                # also catch "Why do you want to join <Company>?"
                name = re.escape(company.lower().split(" (")[0])
                pattern = pattern[:-2] + "|why .*" + name + "/i"
            return pattern
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--country", choices=["uk", "us"], default="uk")
    ap.add_argument("--company", default="", help="company name, to match 'Why <company>?'")
    args = ap.parse_args()

    folder = Path(args.folder)
    pack = json.loads((folder / "answers.json").read_text())
    fill = {k: v for k, v in json.loads(STANDING.read_text()).items() if not k.startswith("_")}

    custom, skipped = [], []
    for item in pack.get("answers", []):
        q, a = str(item.get("q", "")), item.get("a")
        if not q or a is None:
            continue
        if NEVER.search(q):
            skipped.append(q)
            continue
        pattern = written_match(q, args.company)
        if pattern:
            custom.append({"match": pattern, "answer": a})
        elif len(str(a)) >= 80:
            custom.append({"match": q, "answer": a})
    # Rules for this job only (answers.json "custom", e.g. his own instruction for one form) go first.
    job_rules = [{k: v for k, v in c.items() if not k.startswith("_")} for c in pack.get("custom", [])
                 if isinstance(c, dict) and c.get("match") and c.get("answer") not in (None, "")]
    custom = job_rules + custom
    # The pack's own answers come first; standing dropdown answers (profile) after.
    standing_custom = [{k: v for k, v in c.items() if not k.startswith("_")} for c in fill.get("custom", [])]
    if custom or standing_custom:
        fill["custom"] = custom + standing_custom

    letter = folder / "letter.txt"
    if letter.exists():
        fill["cover_letter"] = letter.read_text().strip()

    (folder / "fill.json").write_text(json.dumps(fill, indent=1, ensure_ascii=False) + "\n")
    options = {"country": args.country, "waitMs": 1500}
    inject = (FILL_JS.read_text()
              + "\n;(async () => { const r = await window.__formfill.fillForm(document, "
              + json.dumps(fill, ensure_ascii=False) + ", " + json.dumps(options)
              + "); return window.__formfill.formatReport(r); })();\n")
    (folder / "fill-inject.js").write_text(inject)

    print(f"Wrote {folder/'fill.json'} and {folder/'fill-inject.js'} ({len(custom)} written answers).")
    for q in skipped:
        print(f"Left for him: {q}")
    for f in pack.get("flags", []):
        print(f"Flag: {f}")


if __name__ == "__main__":
    sys.exit(main())
