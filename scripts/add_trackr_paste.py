#!/usr/bin/env python3
"""Add the open, relevant graduate programmes from the Trackr list Francois pasted on 15 Dec 2026.

He copied the list himself; nothing here reads Trackr. Each role becomes a job
record for today's page. There is no posting link in his paste, so "View job"
searches for the employer's own page, and the Apply run finds the real form
(runbook "Apply queue", step 1).

    python3 scripts/add_trackr_paste.py [--day 2026-12-15]
"""
import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "scripts"))
from find_jobs import record_filename  # noqa: E402

# (company, programme, area, closes YYYY-MM-DD or "", city, country, note)
# Kept: open on 15 Dec 2026 (opened this cycle, closing date absent or still ahead),
# in his fields. Left out: closed, not yet open, quant/PhD, language-only,
# women-only, insight/spring weeks, strategy consulting, insurance/actuarial.
ROLES = [
    # (company, programme, area, closes, city, country, note, official url) - links checked 15 Dec 2026.
    ("Jefferies", "2027 Private Credit Investment Analyst Programme", "credit", "", "London", "United Kingdom", "",
     "https://jefferies.tal.net/vx/lang-en-GB/mobile-0/appcentre-ext/brand-4/xf-016c915b0a67/candidate/jobboard/vacancy/2/adv/"),
    ("Tristan Capital Partners", "2027 Analyst Programme", "real_estate", "", "London", "United Kingdom",
     "Opens in December 2026; the form appears on their analyst site.", "https://www.tristananalysts.com/copy-of-analyst-programme"),
    ("Capula Investment Management", "Capula Analyst Programme", "investing", "", "London", "United Kingdom", "",
     "https://apply.workable.com/capula-investment-management-ltd/j/7603F96755/"),
    ("Revolut", "Graduate Programme 2027", "banking", "", "London", "United Kingdom", "Recruiting closes around end of December 2026.",
     "https://www.revolut.com/graduate-programme/"),
    ("London Stock Exchange Group", "Business Graduate Programme 2027", "banking", "", "London", "United Kingdom", "",
     "https://lseg.wd3.myworkdayjobs.com/Graduate_Careers"),
    ("PwC", "Deals Graduate 2027", "advisory", "", "London", "United Kingdom", "",
     "https://www.pwc.co.uk/careers/early-careers/our-programmes/graduate-opportunities/deals.html"),
    ("Alvarez & Marsal", "2027 Graduate - Restructuring", "advisory", "", "London", "United Kingdom", "",
     "https://careers.alvarezandmarsal.com/search/job-requisition-type/campus-recruiting/jobs?ns_category=undergraduates"),
    ("Menzies", "Graduate Programme 2027 - ACA Deal Advisory", "advisory", "", "Manchester", "United Kingdom", "",
     "https://menzies.pinpointhq.com/en/postings/8b69f299-fba9-4163-956f-c9f0be4694a8"),
    ("Vodafone", "Graduate Finance Programme - Core Finance", "corporate_finance", "2026-12-31", "Newbury", "United Kingdom", "",
     "https://jobs.vodafone.com/careers/job/563018698278837"),
    ("Severn Trent", "Graduate Finance Programme", "corporate_finance", "2027-01-03", "Coventry", "United Kingdom", "",
     "https://www.careers.severntrent.com/job/Coventry-Graduate-Finance-Programme-Engl/1378088357/"),
]

AREA_WHY = {
    "banking": "Banking internship, from your Trackr list.",
    "real_estate": "Real estate internship, from your Trackr list.",
    "investing": "Investment firm internship, from your Trackr list.",
    "credit": "Credit analyst internship, from your Trackr list.",
    "asset_management": "Asset management internship, from your Trackr list.",
    "advisory": "Financial advisory internship, from your Trackr list.",
    "economics": "Economics internship, from your Trackr list.",
    "corporate_finance": "Corporate finance internship, from your Trackr list.",
}
AREA_SCORE = {"real_estate": 6.4, "credit": 6.2, "investing": 5.8, "banking": 5.8, "asset_management": 5.6,
              "advisory": 5.2, "economics": 5.2, "corporate_finance": 5.0}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default=date.today().isoformat())
    args = ap.parse_args()
    folder = ROOT / "jobs" / "postings" / args.day
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for company, role, area, closes, city, country, note, link in ROLES:
        sid = slug(company) + ":" + slug(role)
        why = AREA_WHY[area].split(",")[0].replace("internship", "graduate programme") + ", from your Trackr list."
        rec = {
            "source": "trackr_paste",
            "source_id": sid,
            "title": role,
            "company": company,
            "url": link,
            "description": f"{company} - {role}. From the Trackr list he pasted on 15 Dec 2026. {note}".strip(),
            "city": city,
            "region": None,
            "country": country,
            "posted": None,
            "closes": closes or None,
            "employment_type": "Graduate programme",
            "workplace": None,
            "fetched_at": now,
            "query": None,
            "extra": {"from": "his Trackr paste, 15 Dec 2026"},
            "assessment": {
                "score": AREA_SCORE[area], "signals": [area], "evidence": [], "blockers": [],
                "target": "graduate-2027", "cv_track": "research" if area == "economics" else "lending",
                "notes": [note] if note else [], "verdict": "shortlist", "flag_reason": "", "starts_now": False,
            },
            "why": why[:80],
        }
        (folder / (record_filename(f"trackr_paste:{sid}") + ".json")).write_text(json.dumps(rec, indent=1) + "\n")
    print(f"Added {len(ROLES)} roles from his Trackr list to {folder}.")


if __name__ == "__main__":
    main()
