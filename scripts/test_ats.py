#!/usr/bin/env python3
"""Tests for the employer-board adapters. No network: every response is made up.

    python3 scripts/test_ats.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jobsources import ats  # noqa: E402
from jobsources.fetch import FetchError  # noqa: E402

failures: list[str] = []
count = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    global count
    count += 1
    if not cond:
        failures.append(f"{name}  [{str(detail)[:300]}]" if detail != "" else name)


class Fake:
    """Stands in for the fetcher: canned JSON by URL, and a log of what was asked."""

    def __init__(self, pages: dict[str, object]):
        self.pages = pages
        self.asked: list[str] = []

    def post_json(self, url: str, payload):
        key = f"POST {url} {payload.get('searchText')} {payload.get('offset')}"
        self.asked.append(key)
        if key not in self.pages:
            raise FetchError(url, 404, "HTTP 404 Not Found")
        page = self.pages[key]
        if isinstance(page, Exception):
            raise page
        return page

    def get_json(self, url: str, headers: dict | None = None):
        self.asked.append(url)
        if url not in self.pages:
            raise FetchError(url, 404, "HTTP 404 Not Found")
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        return page


WANT = {"united kingdom", "united states"}


def main() -> int:
    # ---------------------------------------------------------------- places
    for text, code, want in [
        ("London, United Kingdom", None, ("London", "United Kingdom")),
        ("London", None, ("London", "United Kingdom")),
        ("Manchester, England", None, ("Manchester", "United Kingdom")),
        ("New York, NY", None, ("New York", "United States")),
        ("Dallas, TX", None, ("Dallas", "United States")),
        ("Springfield, IL", None, ("Springfield", "United States")),
        ("Paris, France", None, ("Paris", "France")),
        ("Singapore, Singapore", None, ("Singapore", "Singapore")),
        ("Remote", None, ("Remote", None)),
        ("", None, (None, None)),
        (None, None, (None, None)),
        ("Leeds", "gb", ("Leeds", "United Kingdom")),
        ("Austin", "us", ("Austin", "United States")),
        ("Berlin", "de", ("Berlin", "DE")),
        ("Frankfurt", None, ("Frankfurt", "Frankfurt")),
        ("Zurich", None, ("Zurich", "Zurich")),
        ("Gurugram", None, ("Gurugram", "Gurugram")),
        ("La Jolla", None, ("La Jolla", "United States")),
        ("Boise, Idaho", None, ("Boise", "United States")),
        ("Springfield", None, ("Springfield", None)),
    ]:
        check(f"place: {text!r} {code!r}", ats.place(text, code) == want, ats.place(text, code))

    # ------------------------------------------------------------ greenhouse
    gh = "https://boards-api.greenhouse.io/v1/boards/fixtureco/jobs?content=true"
    f = Fake({gh: {"jobs": [
        {"id": 1, "title": " Analyst, Real Estate Debt ", "absolute_url": "https://example.invalid/1", "company_name": "Fixture Co (test only)",
         "location": {"name": "London, United Kingdom"}, "content": "&lt;p&gt;Underwrite &lt;b&gt;loans&lt;/b&gt;.&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;", "updated_at": "2026-12-10T09:00:00Z"},
        {"id": 2, "title": "Analyst", "location": {"name": "Paris, France"}, "content": "x"},
        {"id": 3, "title": "Associate", "location": {"name": "Remote"}, "content": "y"},
        {"id": 4, "title": "", "location": {"name": "London"}},
        {"title": "No id", "location": {"name": "London"}},
        "junk", None,
    ]}})
    got, warns = ats.greenhouse(f, "fixtureco", WANT)
    check("greenhouse: wanted countries kept, others dropped, unknown kept", [p.source_id for p in got] == ["fixtureco:1", "fixtureco:3"], [p.source_id for p in got])
    check("greenhouse: fields", got[0].title == "Analyst, Real Estate Debt" and got[0].city == "London" and got[0].country == "United Kingdom" and got[0].company == "Fixture Co (test only)" and got[0].url == "https://example.invalid/1")
    check("greenhouse: description is plain text, no markup or script", "Underwrite" in got[0].description and "<" not in got[0].description and "alert" not in got[0].description, got[0].description)
    check("greenhouse: one request for the whole board", f.asked == [gh] and warns == [])
    got, warns = ats.greenhouse(Fake({}), "nobody", WANT)
    check("greenhouse: a missing board is a warning, not a crash", got == [] and len(warns) == 1 and "nobody" in warns[0])
    for bad in [[], "text", {"jobs": "x"}, {"jobs": None}, {}]:
        got, warns = ats.greenhouse(Fake({gh: bad}), "fixtureco", WANT)
        check(f"greenhouse: odd payload {str(bad)[:14]} gives nothing", got == [])

    # ----------------------------------------------------------------- lever
    lv = "https://api.lever.co/v0/postings/fixtureco?mode=json"
    f = Fake({lv: [
        {"id": "a1", "text": "Graduate Analyst", "hostedUrl": "https://example.invalid/a1", "categories": {"location": "New York, NY", "commitment": "Full-time", "team": "Real Estate"},
         "descriptionPlain": "Join the acquisitions team.", "lists": [{"text": "Requirements", "content": "<li>Excel</li><li>Modelling</li>"}], "additionalPlain": "Equal opportunity.", "createdAt": 1797206400000},
        {"id": "a2", "text": "Analyst", "categories": {"location": "Toronto"}, "country": "CA"},
        {"id": "a3", "text": "Analyst", "categories": {"location": "Leeds"}, "country": "GB"},
        {"id": "a4", "categories": {"location": "London"}},
        7,
    ]})
    got, warns = ats.lever(f, "fixtureco", WANT)
    check("lever: country code decides", [p.source_id for p in got] == ["fixtureco:a1", "fixtureco:a3"], [p.source_id for p in got])
    check("lever: description joins every part", all(x in got[0].description for x in ("acquisitions", "Requirements", "Excel", "Equal opportunity")) and "<li>" not in got[0].description, got[0].description)
    check("lever: date and place", got[0].posted and re.fullmatch(r"\d{4}-\d{2}-\d{2}", got[0].posted) is not None and got[0].country == "United States" and got[1].country == "United Kingdom")
    got, warns = ats.lever(Fake({lv: {"ok": False}}), "fixtureco", WANT)
    check("lever: an error body gives nothing", got == [])

    # ----------------------------------------------------------------- ashby
    ab = "https://api.ashbyhq.com/posting-api/job-board/fixtureco"
    f = Fake({ab: {"jobs": [
        {"id": "x1", "title": "Investment Analyst", "location": "London", "jobUrl": "https://example.invalid/x1", "descriptionPlain": "Real estate private equity.", "isListed": True, "publishedAt": "2026-12-01"},
        {"id": "x2", "title": "Hidden", "location": "London", "isListed": False},
        {"id": "x3", "title": "Analyst", "location": "Office", "address": {"postalAddress": {"addressCountry": "United Kingdom"}}, "descriptionHtml": "<p>Lending</p>"},
        {"id": "x4", "title": "Analyst", "location": "Berlin, Germany"},
    ]}})
    got, warns = ats.ashby(f, "fixtureco", WANT)
    check("ashby: unlisted and foreign roles dropped, address country used", [p.source_id for p in got] == ["fixtureco:x1", "fixtureco:x3"] and got[1].country == "United Kingdom", [(p.source_id, p.country) for p in got])
    check("ashby: html description made plain", got[1].description == "Lending")

    # ------------------------------------------------------- smartrecruiters
    base = "https://api.smartrecruiters.com/v1/companies/FixtureCo/postings"
    rows = [
        {"id": "s1", "name": "Graduate Surveyor", "location": {"city": "London", "country": "gb"}, "company": {"name": "Fixture Co (test only)"}, "releasedDate": "2026-12-02"},
        {"id": "s2", "name": "Software Engineer", "location": {"city": "London", "country": "gb"}},
        {"id": "s3", "name": "Real Estate Analyst", "location": {"city": "Munich", "country": "de"}},
        {"id": "s4", "name": "Property Analyst", "location": {"city": "Somewhere"}},
        {"id": "s5", "name": "Valuation Analyst", "location": {"city": "Boston", "country": "us"}},
    ]
    detail = {"postingUrl": "https://example.invalid/s1", "jobAd": {"sections": {"jobDescription": {"text": "<p>Valuations for lenders.</p>"}, "qualifications": {"text": "<ul><li>RICS accredited degree</li></ul>"}}}}
    f = Fake({base + "?limit=100&offset=0": {"content": rows, "totalFound": 5}, base + "/s1": detail, base + "/s5": FetchError("u", 500, "HTTP 500")})
    filt = re.compile(r"survey|real estate|property|valuation|analyst", re.I)
    got, warns = ats.smartrecruiters(f, "FixtureCo", WANT, filt)
    check("smartrecruiters: only wanted countries and matching titles are read in full", [p.source_id for p in got] == ["FixtureCo:s1", "FixtureCo:s5"], [p.source_id for p in got])
    check("smartrecruiters: full text fetched once per kept posting only", sorted(u for u in f.asked if "/s" in u) == [base + "/s1", base + "/s5"], f.asked)
    check("smartrecruiters: description from the detail", "Valuations for lenders" in got[0].description and "RICS accredited degree" in got[0].description and got[0].url == "https://example.invalid/s1")
    check("smartrecruiters: a failed detail keeps the posting and warns", got[1].description == "" and any("500" in w for w in warns) and got[1].url.startswith("https://jobs.smartrecruiters.com/"))
    many = [{"id": f"m{i}", "name": "Property Analyst", "location": {"city": "London", "country": "gb"}} for i in range(100)]
    f = Fake({base + "?limit=100&offset=0": {"content": many}, base + "?limit=100&offset=100": {"content": []}})
    got, warns = ats.smartrecruiters(f, "FixtureCo", WANT, filt, max_details=5)
    check("smartrecruiters: a cap on full-text requests, and it says so", len(got) == 5 and any("not read" in w for w in warns), (len(got), warns))
    got, warns = ats.smartrecruiters(Fake({}), "FixtureCo", WANT, filt)
    check("smartrecruiters: an unreachable board is a warning", got == [] and len(warns) == 1)

    # ---------------------------------------------------------------- workday
    wd = "https://fixture.invalid/wday/cxs/fixtureco/careers"
    cfg = {"host": "fixture.invalid", "tenant": "fixtureco", "site": "careers", "company": "Fixture Co", "searches": ["graduate", "real estate"], "max_pages": 2}
    rows1 = [
        {"title": "Graduate Surveyor 2027", "externalPath": "/job/London/Graduate-Surveyor_R1", "locationsText": "London"},
        {"title": "Graduate Analyst", "externalPath": "/job/Paris/Graduate-Analyst_R2", "locationsText": "Paris, France"},
        {"title": "Chef", "externalPath": "/job/London/Chef_R3", "locationsText": "London"},
        {"title": "Real Estate Analyst", "externalPath": "/job/x/Analyst_R4", "locationsText": "2 Locations"},
        {"externalPath": "/job/x/untitled"}, "junk", {"title": "No path"},
    ]
    f = Fake({
        f"POST {wd}/jobs graduate 0": {"total": 5, "jobPostings": rows1},
        f"POST {wd}/jobs real estate 0": {"jobPostings": [rows1[0], {"title": "Real Estate Intern", "externalPath": "/job/NY/Intern_R5", "locationsText": "New York, NY"}]},
        wd + "/job/London/Graduate-Surveyor_R1": {"jobPostingInfo": {"title": "Graduate Surveyor 2027", "jobDescription": "<p>Join the <b>valuation</b> team.</p>", "location": "London", "country": {"descriptor": "United Kingdom"}, "jobReqId": "R1", "externalUrl": "https://fixture.invalid/careers/job/R1", "startDate": "2026-12-01", "timeType": "Full time"}},
        wd + "/job/x/Analyst_R4": {"jobPostingInfo": {"title": "Real Estate Analyst", "jobDescription": "x", "location": "Singapore", "country": {"descriptor": "Singapore"}, "jobReqId": "R4"}},
        wd + "/job/NY/Intern_R5": FetchError("u", 500, "HTTP 500"),
    })
    filt = re.compile(r"survey|real estate|analyst|intern", re.I)
    got, warns = ats.workday(f, cfg, WANT, filt)
    check("workday: keeps the wanted posting with its full text", [p.id for p in got] == ["workday:fixtureco:careers:R1"] and "valuation team" in got[0].description and got[0].country == "United Kingdom" and got[0].company == "Fixture Co" and got[0].url == "https://fixture.invalid/careers/job/R1", [(p.id, p.country) for p in got])
    check("workday: a listing place that names another country is never opened", not any("Graduate-Analyst_R2" in u for u in f.asked), f.asked)
    check("workday: a title that does not look relevant is never opened", not any("Chef_R3" in u for u in f.asked))
    check("workday: the full record's country overrides a vague listing", not any(p.source_id.endswith("R4") for p in got))
    check("workday: a failed detail is a warning, not a crash", any("500" in w for w in warns), warns)
    check("workday: the same posting from two searches is opened once", sum(1 for u in f.asked if u.endswith("Graduate-Surveyor_R1")) == 1)
    f = Fake({f"POST {wd}/jobs graduate 0": FetchError("u", 429, "HTTP 429 Too Many Requests"), f"POST {wd}/jobs real estate 0": {"jobPostings": rows1}})
    got, warns = ats.workday(f, cfg, WANT, filt)
    check("workday: one refusal ends that employer for the run", got == [] and len(f.asked) == 1 and any("429" in w for w in warns), (f.asked, warns))
    got, warns = ats.workday(Fake({}), {"host": "", "tenant": "x", "site": ""}, WANT, filt)
    check("workday: an incomplete entry is a warning", got == [] and len(warns) == 1)
    many = [{"title": "Analyst", "externalPath": f"/job/London/A_{i}", "locationsText": "London"} for i in range(20)]
    pages = {f"POST {wd}/jobs graduate 0": {"jobPostings": many}, f"POST {wd}/jobs graduate 20": {"jobPostings": []}}
    pages.update({wd + f"/job/London/A_{i}": {"jobPostingInfo": {"title": "Analyst", "jobReqId": f"A{i}", "location": "London"}} for i in range(20)})
    got, warns = ats.workday(Fake(pages), dict(cfg, searches=["graduate"], max_details=3), WANT, filt)
    check("workday: a cap on full-text requests, and it says so", len(got) == 3 and any("not read" in w for w in warns), (len(got), warns))

    # ids never collide across employers or systems
    a = ats.greenhouse(Fake({gh: {"jobs": [{"id": 1, "title": "A", "location": {"name": "London"}}]}}), "fixtureco", WANT)[0][0]
    b = ats.lever(Fake({lv: [{"id": "1", "text": "A", "categories": {"location": "London"}}]}), "fixtureco", WANT)[0][0]
    check("ids are unique per system and employer", a.id == "greenhouse:fixtureco:1" and b.id == "lever:fixtureco:1")

    if failures:
        print(f"\nFAILED ({len(failures)} of {count}):")
        for x in failures:
            print("  -", x)
        return 1
    print(f"{count} checks. All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
