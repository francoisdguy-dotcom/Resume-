#!/usr/bin/env python3
"""Tests for the job-board reader and the page's closing dates. No network:
every page is made up, and every company is fictional.

    python3 scripts/test_boards.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import find_jobs as FJ  # noqa: E402
import render_page as RP  # noqa: E402
from jobsources import htmlboard  # noqa: E402
from jobsources.fetch import FetchError  # noqa: E402

failures: list[str] = []
count = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    global count
    count += 1
    if not cond:
        failures.append(f"{name}  [{str(detail)[:300]}]" if detail != "" else name)


class Fake:
    def __init__(self, pages: dict[str, object]):
        self.pages = pages
        self.asked: list[str] = []

    def get(self, url: str, headers: dict | None = None, body: bytes | None = None) -> str:
        self.asked.append(url)
        page = self.pages.get(url)
        if page is None:
            raise FetchError(url, 404, "HTTP 404 Not Found")
        if isinstance(page, Exception):
            raise page
        return str(page)


def job_page(title: str, company: str, city: str, *, country: str | None = None, head: str = "",
             script_type: str = "application/ld+json", posted: str = "2026-12-01") -> str:
    address: dict[str, object] = {"@type": "PostalAddress", "addressLocality": city}
    if country is not None:
        address["addressCountry"] = country
    data = {"@context": "http://schema.org/", "@type": "JobPosting", "title": title,
            "description": "<p>Work on <b>valuations</b> for lenders.</p>",
            "hiringOrganization": {"@type": "Organization", "name": company}, "datePosted": posted,
            "jobLocation": {"@type": "Place", "address": address}}
    return (f"<html><head><title>{title}</title><script type=\"{script_type}\">{json.dumps(data)}</script></head>"
            f"<body><h1>{title}</h1><p>{head}</p></body></html>")


SITE = "https://board.invalid"


def sitemap(urls: list[str]) -> str:
    return "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"


def main() -> int:
    base_cfg = {
        "name": "fixtureboard", "company": "Fixture Board", "strategy": "sitemap",
        "sitemap_url": f"{SITE}/sitemap-index.xml", "url_pattern": r"/jobs/[a-z0-9-]+-\d{5,}$",
        "order": "newest", "country": "United Kingdom", "max_detail_fetches": 10,
        "title_include": ["surveyor", "real estate", "property"], "title_exclude": ["quantity"],
        "closed_pattern": r"\bExpired\b\s*Applications closed",
        "closes_pattern": r"Apply by:\s*([0-9/]+)", "starts_pattern": r"Start date:\s*([0-9/]+)",
        "company_names": {"Fixture Lettings Fixturecareers": "Fixture Lettings"},
    }
    u = {
        "old": f"{SITE}/jobs/graduate-surveyor-100001",
        "open": f"{SITE}/jobs/graduate-surveyor-london-300003",
        "nodate": f"{SITE}/jobs/real-estate-analyst-200002",
        "closed": f"{SITE}/jobs/property-graduate-250000",
        "qs": f"{SITE}/jobs/graduate-quantity-surveyor-400004",
        "chef": f"{SITE}/jobs/graduate-chef-500005",
        "broken": f"{SITE}/jobs/property-intern-150000",
        "advice": f"{SITE}/careers-advice/property",
    }
    pages: dict[str, object] = {
        f"{SITE}/sitemap-index.xml": f"<sitemapindex><sitemap><loc>{SITE}/sitemap-0.xml</loc></sitemap></sitemapindex>",
        f"{SITE}/sitemap-0.xml": sitemap(list(u.values())),
        u["old"]: job_page("Graduate Surveyor", "Fixture Estates", "Leeds", head="12 days to apply Apply by: 04/01/2027"),
        u["open"]: job_page("Graduate Surveyor - London", "Fixture Lettings Fixturecareers", "London",
                            head="9 days to apply Apply by: 24/12/2026 Start date: 05/07/2027",
                            script_type="application/ld&#x2B;json"),
        u["nodate"]: job_page("Real Estate Analyst", "Fixture Capital", "London"),
        u["closed"]: job_page("Property Graduate", "Fixture Homes", "London", head="Expired Applications closed: 08/10/2026"),
        u["broken"]: FetchError(u["broken"], 500, "HTTP 500"),
    }

    f = Fake(pages)
    unwanted: set[str] = set()
    got, warns = htmlboard.board(f, dict(base_cfg), skip=set(), unwanted=unwanted)
    by_url = {p.url: p for p in got}
    opened = [x for x in f.asked if "/jobs/" in x]
    check("board: newest job pages are opened first", opened == [u["open"], u["closed"], u["nodate"], u["broken"], u["old"]], opened)
    check("board: titles that do not match are never opened", u["qs"] not in f.asked and u["chef"] not in f.asked and u["advice"] not in f.asked)
    check("board: a closed job is not reported", u["closed"] not in by_url, list(by_url))
    check("board: a closed job is remembered so it is not opened again", unwanted == {u["closed"]}, unwanted)
    check("board: open jobs are reported", set(by_url) == {u["open"], u["nodate"], u["old"]}, list(by_url))
    check("board: the closing date is read", by_url[u["open"]].closes == "2026-12-24" and by_url[u["old"]].closes == "2027-01-04", (by_url[u["open"]].closes, by_url[u["old"]].closes))
    check("board: no closing date stays empty", by_url[u["nodate"]].closes is None)
    check("board: the start date is kept with the description", by_url[u["open"]].description.startswith("Start date: 05/07/2027.") and "valuations for lenders" in by_url[u["open"]].description, by_url[u["open"]].description[:80])
    check("board: no start date adds nothing", by_url[u["nodate"]].description.startswith("Work on"), by_url[u["nodate"]].description[:40])
    check("board: structured data is read when the plus sign is written as an entity", by_url[u["open"]].title == "Graduate Surveyor - London")
    check("board: a clumsy employer name is replaced by the configured one", by_url[u["open"]].company == "Fixture Lettings")
    check("board: other employer names are left alone", by_url[u["old"]].company == "Fixture Estates")
    check("board: the board's country fills a missing one", all(p.country == "United Kingdom" for p in got))
    check("board: a failed page is a warning, not a crash", any("500" in w for w in warns), warns)
    check("board: ids carry the board's name", by_url[u["open"]].id == f"board:fixtureboard:{u['open']}")

    # Pages already dealt with are not opened at all.
    f = Fake(pages)
    got, _ = htmlboard.board(f, dict(base_cfg), skip={u["open"], u["closed"]}, unwanted=set())
    check("board: skipped pages are not opened", u["open"] not in f.asked and u["closed"] not in f.asked and {p.url for p in got} == {u["nodate"], u["old"]}, f.asked)

    # The cap counts pages opened, newest first, and it says what was left.
    f = Fake(pages)
    got, warns = htmlboard.board(f, dict(base_cfg, max_detail_fetches=2), skip=set(), unwanted=set())
    check("board: the cap stops after that many pages", [x for x in f.asked if "/jobs/" in x] == [u["open"], u["closed"]] and any("fetched the first 2" in w for w in warns), (f.asked, warns))

    # Country filter, using what the page itself says.
    pages2 = dict(pages)
    pages2[u["open"]] = job_page("Graduate Surveyor - London", "Fixture Estates", "London", country="UK")
    pages2[u["nodate"]] = job_page("Real Estate Analyst", "Fixture Capital", "Toronto", country="Canada")
    pages2[u["old"]] = job_page("Graduate Surveyor", "Fixture Estates", "Chicago", country="US")
    f = Fake(pages2)
    unwanted = set()
    cfg = dict(base_cfg, countries=["United Kingdom", "United States"])
    cfg.pop("country")
    got, _ = htmlboard.board(f, cfg, skip=set(), unwanted=unwanted)
    where = {p.url: p.country for p in got}
    check("board: short country names are spelled out", where.get(u["open"]) == "United Kingdom" and where.get(u["old"]) == "United States", where)
    check("board: a job in another country is dropped and remembered", u["nodate"] not in where and u["nodate"] in unwanted, (where, unwanted))

    # A pattern that does not compile must not stop the board.
    f = Fake(pages)
    got, warns = htmlboard.board(f, dict(base_cfg, closed_pattern="(", closes_pattern="[", starts_pattern="(?P<"), skip=set(), unwanted=set())
    check("board: a broken pattern is ignored, the jobs still come through", len(got) == 4 and all(p.closes is None for p in got), [(p.url, p.closes) for p in got])

    # An impossible date is not a date.
    check("dates: 31/02/2027 is refused", htmlboard._iso_from_dmy("31/02/2027") is None)
    check("dates: 4/1/2027 is read day first", htmlboard._iso_from_dmy("Apply by 4/1/2027") == "2027-01-04")
    check("dates: no date gives nothing", htmlboard._iso_from_dmy("soon") is None and htmlboard._iso_from_dmy("") is None)

    # A page with no structured data falls back to its text and the slug title.
    f = Fake({**pages, u["nodate"]: "<html><head><title>Real Estate Analyst | Board</title></head><body>Analyse <b>property</b> deals.</body></html>"})
    got, _ = htmlboard.board(f, dict(base_cfg), skip={u["open"], u["closed"], u["old"], u["broken"]}, unwanted=set())
    check("board: a page with no structured data is still read", len(got) == 1 and "property deals" in got[0].description and got[0].company == "Fixture Board", [(p.title, p.company) for p in got])

    plain = ("<html><head><title>Night Desk Graduate - The Fixture Hotel</title></head><body><nav>Property Finance Law</nav>"
             "<p>F</p><p>The Fixture Hotel</p><p>Follow</p><p>Apply Add to 'My Jobs'</p><p>Night Desk Graduate Not verified</p>"
             "<p>Welcome guests at night.</p><p>Similar jobs</p><p>Graduate Surveyor at Fixture Estates</p></body></html>")
    f = Fake({**pages, u["nodate"]: plain})
    cfg = dict(base_cfg, prefer_page_title=True, company_pattern=r"\n([^\n]{2,80})\n+(?:Follow\n+)?Apply Add to 'My Jobs'",
               body_pattern=r"Add to 'My Jobs'\n(.*?)(?:\nSimilar jobs|$)")
    got, _ = htmlboard.board(f, cfg, skip={u["open"], u["closed"], u["old"], u["broken"]}, unwanted=set())
    check("board: with patterns, the employer and title come from the page", len(got) == 1 and got[0].company == "The Fixture Hotel" and got[0].title == "Night Desk Graduate - The Fixture Hotel", [(p.title, p.company) for p in got])
    check("board: with patterns, menus and other jobs are left out of the text", len(got) == 1 and "Welcome guests" in got[0].description and "Property Finance" not in got[0].description and "Fixture Estates" not in got[0].description, got[0].description if got else "")

    # ------------------------------------------------ the skip file
    with tempfile.TemporaryDirectory() as tmp:
        old_skip, old_seen = FJ.SKIP_PATH, FJ.SEEN_PATH
        FJ.SKIP_PATH, FJ.SEEN_PATH = Path(tmp) / "skip_urls.txt", Path(tmp) / "seen.jsonl"
        try:
            check("skip: nothing saved yet reads as empty", FJ.load_board_skip() == set())
            FJ.remember_unwanted({"https://board.invalid/jobs/a-10001", "https://board.invalid/jobs/b-10002"})
            FJ.remember_unwanted({"https://board.invalid/jobs/b-10002", "https://board.invalid/jobs/c-10003", "", "bad\nline"})
            lines = FJ.SKIP_PATH.read_text(encoding="utf-8").splitlines()
            check("skip: each page is written once, odd values are refused", sorted(lines) == ["https://board.invalid/jobs/a-10001", "https://board.invalid/jobs/b-10002", "https://board.invalid/jobs/c-10003"], lines)
            FJ.SEEN_PATH.write_text(
                json.dumps({"id": "board:fixtureboard:https://board.invalid/jobs/d-10004", "fingerprint": "f1", "url": "https://board.invalid/jobs/d-10004", "first_seen": "2026-12-01T00:00:00+00:00"}) + "\n"
                + json.dumps({"id": "workable:zzz", "fingerprint": "f2", "url": "https://elsewhere.invalid/j/1", "first_seen": "2026-12-01T00:00:00+00:00"}) + "\n", encoding="utf-8")
            skip = FJ.load_board_skip()
            check("skip: board pages already reported are skipped too", "https://board.invalid/jobs/d-10004" in skip and "https://board.invalid/jobs/a-10001" in skip, skip)
            check("skip: other sources' pages are not in the board skip list", "https://elsewhere.invalid/j/1" not in skip)
        finally:
            FJ.SKIP_PATH, FJ.SEEN_PATH = old_skip, old_seen

    # ------------------------------------------------ closing dates on the page
    today = date(2026, 12, 15)
    check("deadline: a date ahead reads 'Apply by'", RP.deadline_label("2026-12-24", today) == "Apply by 24 Dec")
    check("deadline: next month, no year needed", RP.deadline_label("2027-01-04", today) == "Apply by 4 Jan")
    check("deadline: today reads 'Closes today'", RP.deadline_label("2026-12-15", today) == "Closes today")
    check("deadline: a past date gives no label", RP.deadline_label("2026-12-14", today) == "")
    check("deadline: far ahead carries the year", RP.deadline_label("2027-11-30T00:00:00Z", today) == "Apply by 30 Nov 2027")
    check("deadline: junk gives no label", all(RP.deadline_label(x, today) == "" for x in ("garbage", None, "", 7, "2026-02-30")))
    check("deadline: labels fit the page's chip", all(len(RP.deadline_label(x, today)) <= 24 for x in ("2026-12-24", "2027-11-30", "2026-12-15")))

    with tempfile.TemporaryDirectory() as tmp:
        old_dir = RP.POSTINGS_DIR
        RP.POSTINGS_DIR = Path(tmp)
        try:
            day_dir = Path(tmp) / "2026-12-15"
            day_dir.mkdir()

            def record(n: int, closes: object, verdict: str = "shortlist") -> None:
                (day_dir / f"job{n}.json").write_text(json.dumps({
                    "source": "board:fixtureboard", "source_id": f"https://board.invalid/jobs/x-{n}", "title": f"Graduate Surveyor {n}",
                    "company": "Fixture Estates", "url": f"https://board.invalid/jobs/x-{n}", "city": "London", "country": "United Kingdom",
                    "posted": "2026-12-10", "closes": closes,
                    "assessment": {"score": 7.0, "verdict": verdict, "flag_reason": ""}}), encoding="utf-8")

            record(1, "2026-12-24")
            record(2, "2026-12-14")            # closed yesterday
            record(3, None)
            record(4, "2026-12-01")            # closed, but he has already started on it
            record(5, "2026-12-15")
            record(6, "not a date")

            class Entry:
                def __init__(self, status: str):
                    self.status, self.events, self.applied_on, self.note = status, [], "", ""
                    self.role, self.company, self.location, self.url = "Graduate Surveyor 4", "Fixture Estates", "London", ""

            entries = {"board:fixtureboard:https://board.invalid/jobs/x-4": Entry("tailored"),
                       "board:fixtureboard:https://board.invalid/jobs/x-2": Entry("shortlisted")}
            data = RP.build_data("2026-12-15", entries=entries, today=today, settings={})
            roles = {j["role"]: j for j in data["jobs"]}
            check("page: a job that closed yesterday is not shown", "Graduate Surveyor 2" not in roles, list(roles))
            check("page: a closed job he has started on stays", "Graduate Surveyor 4" in roles and roles["Graduate Surveyor 4"]["status"] == "tailored", list(roles))
            check("page: open and undated jobs are shown", {"Graduate Surveyor 1", "Graduate Surveyor 3", "Graduate Surveyor 5", "Graduate Surveyor 6"} <= set(roles), list(roles))
            check("page: the deadline is on the card", roles["Graduate Surveyor 1"]["fresh"] == "Apply by 24 Dec" and roles["Graduate Surveyor 5"]["fresh"] == "Closes today", roles["Graduate Surveyor 1"]["fresh"])
            check("page: with no deadline the card shows when it was posted", roles["Graduate Surveyor 3"]["fresh"].startswith("Posted") and roles["Graduate Surveyor 6"]["fresh"].startswith("Posted"), roles["Graduate Surveyor 3"]["fresh"])
        finally:
            RP.POSTINGS_DIR = old_dir

    if failures:
        print(f"\nFAILED ({len(failures)} of {count}):")
        for x in failures:
            print("  -", x)
        return 1
    print(f"{count} checks. All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
