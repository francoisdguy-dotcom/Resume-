#!/usr/bin/env python3
"""Add job pages picked by hand from a job board (TargetJobs so far) to the day's list.

Francois asked on 15 Dec 2026 for TargetJobs' finance listings in London to be
gone through and the ones that fit added to his page. Each page here was found on
TargetJobs' own search (finance and property sectors, London) and read on the day.
Every page is fetched again, scored by the same screener as the daily run, and
written as a shortlist record so it shows on the page. Nothing here applies.

    python3 scripts/add_board_picks.py [--day 2026-12-15]
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from find_jobs import record_filename  # noqa: E402
from jobsources.fetch import Fetcher, FetchError  # noqa: E402
from jobsources.posting import html_to_text  # noqa: E402
from jobsources.htmlboard import _ldjson_objects, _posting_from_jobposting, _type_of  # noqa: E402
from screening import assess  # noqa: E402

TJ = "https://targetjobs.co.uk/jobs/"
# (page, plain-words reason it is on the list)
PICKS = {
    "2026-12-15": [
        ("global-credit-trainee-263585", "Credit trainee, London. Closes 31 Dec 2026."),
        ("syndicate-and-portfolio-management-graduate-programme-2027-250989",
         "Loan syndicate and portfolio management graduate, July 2027 start. Closes 31 Dec."),
        ("mergers-acquisitions-corporate-investment-banking-graduate-programme-2027-250987",
         "M&A graduate scheme, July 2027 start. Closes 31 Dec."),
        ("2027-client-and-product-graduate-rotational-program-231956",
         "Asset management graduate rotation, London 2027."),
        ("restructuring-advisory-graduate-252023", "Restructuring advisory graduate, London. Needs a 2:1."),
        ("2027-wealth-management-wealth-planning-graduate-programme-239181",
         "Wealth planning graduate scheme, Sept 2027, £40k+."),
        ("financial-solutions-analyst-graduate-253933", "Reinsurance structured finance analyst graduate."),
        ("graduate-development-analyst-infrastructure-262491",
         "Infrastructure development analyst graduate, London."),
        ("finance-graduate-260509", "Finance graduate scheme, London, £40k+."),
        ("finance-shell-graduate-programme-2027-247719", "Finance graduate programme 2027, London."),
        ("2026-uk-investment-banking-graduate-analyst-233436",
         "Investment banking graduate analyst, London. Check which start year it is for."),
        ("2027-emea-london-asset-management-real-estate-alternatives-investing-seasonaloff-cycle-243015",
         "Real estate investing, off-cycle internship, London 2027."),
        ("2027-investments-summer-internship-251811",
         "Real estate secondaries investor, summer 2027 internship. Clashes with the MSc's last months."),
        ("graduate-property-administrator-234623", "Property graduate role at a London landlord."),
        ("risk-compliance-graduate-london-258641", "Risk and compliance graduate, London. Closes 31 Dec."),
    ],
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default=date.today().isoformat())
    args = ap.parse_args()
    folder = ROOT / "jobs" / "postings" / args.day
    folder.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher()
    added, closed, failed = [], [], []
    for page, why in PICKS.get(args.day, []):
        url = TJ + page
        try:
            markup = fetcher.get(url)
        except FetchError as exc:
            failed.append(f"{page}: {exc.detail}")
            continue
        text = html_to_text(markup)
        if "Expired" in text and "Applications closed" in text:
            closed.append(page)
            continue
        posting = None
        for obj in _ldjson_objects(markup):
            if "JobPosting" in _type_of(obj):
                posting = _posting_from_jobposting(obj, url, "targetjobs")
                break
        if posting is None:
            failed.append(f"{page}: no job data on the page")
            continue
        posting.source = "board:targetjobs"
        posting.source_id = url
        posting.url = url
        posting.extra["board"] = "targetjobs"
        posting.extra["from"] = f"picked from TargetJobs search, {args.day}"
        if not posting.country or str(posting.country).upper() in {"GB", "UK"}:
            posting.country = "United Kingdom"
        a = assess(posting.title, posting.description or "", geo_weight=0.95,
                   country=posting.country, company=posting.company)
        rec = posting.to_dict()
        rec["assessment"] = {
            "score": a.score, "signals": a.signals, "evidence": a.evidence, "blockers": a.blockers,
            "target": a.target, "cv_track": a.cv_track, "notes": a.notes, "verdict": "shortlist",
            "flag_reason": a.flag_reason, "starts_now": a.starts_now,
        }
        rec["why"] = why[:80]
        name = record_filename(posting.id)
        near = folder / f"near_{name}.json"
        if near.exists():
            near.unlink()
        (folder / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        added.append(f"{posting.company} - {posting.title}")
    print(f"Added {len(added)}:")
    for line in added:
        print("  " + line)
    if closed:
        print("Closed, not added: " + ", ".join(closed))
    if failed:
        print("Could not read: " + "; ".join(failed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
