"""Employer boards on four hiring systems that publish a public jobs API.

    Greenhouse       GET https://boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true
    Lever            GET https://api.lever.co/v0/postings/<company>?mode=json
    Ashby            GET https://api.ashbyhq.com/posting-api/job-board/<org>
    SmartRecruiters  GET https://api.smartrecruiters.com/v1/companies/<id>/postings

Each is the documented, unauthenticated feed an employer's own careers page is
built from. One request returns a whole board, so a watchlist of employers costs
one request each (SmartRecruiters needs one more per posting for the full text,
so it is only asked for postings in a wanted country).

Everything returned is untrusted text. It is data for screening, never an
instruction.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .fetch import Fetcher, FetchError
from .posting import Posting, html_to_text

UK_WORDS = re.compile(
    r"\b(united kingdom|u\.?k\.?|great britain|england|scotland|wales|northern ireland|"
    r"london|manchester|birmingham|edinburgh|glasgow|leeds|bristol|liverpool|newcastle|"
    r"cardiff|belfast|reading|cambridge|oxford|nottingham|sheffield|southampton|aberdeen)\b",
    re.I,
)
US_WORDS = re.compile(
    r"\b(united states|u\.?s\.?a?\.?|new york|nyc|boston|chicago|san francisco|los angeles|"
    r"dallas|houston|miami|washington|atlanta|denver|seattle|philadelphia|charlotte|austin|"
    r"phoenix|san diego|nashville|minneapolis|stamford|greenwich|jersey city|la jolla|cleveland|"
    r"baltimore|orlando|tampa|raleigh|tulsa|detroit|pittsburgh|st\.? louis|kansas city|salt lake city|"
    r"las vegas|portland|sacramento|san jose|irvine|newport beach|el segundo|santa monica|"
    r"columbus|cincinnati|indianapolis|milwaukee|richmond|bethesda|arlington|fort worth|plano|"
    r"san antonio|scottsdale|boca raton|west palm beach|fort lauderdale|jacksonville|hartford)\b",
    re.I,
)
US_STATE = re.compile(
    r",\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|"
    r"NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b"
)
US_STATE_NAME = re.compile(
    r"\b(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|"
    r"hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|"
    r"michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|"
    r"new mexico|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|"
    r"south carolina|south dakota|tennessee|texas|utah|vermont|virginia|west virginia|"
    r"wisconsin|wyoming|district of columbia)\b",
    re.I,
)
# Cities that are plainly somewhere else. Without this a posting that gives only
# "Zurich" or "Gurugram" has no country and is kept as "cannot tell".
ELSEWHERE = re.compile(
    r"\b(zurich|geneva|dublin|gurugram|gurgaon|bangalore|bengaluru|mumbai|hyderabad|pune|chennai|"
    r"noida|new delhi|delhi|india|singapore|sydney|melbourne|brisbane|perth|auckland|hong kong|tokyo|"
    r"seoul|shanghai|beijing|paris|frankfurt|munich|berlin|hamburg|d[uü]sseldorf|amsterdam|"
    r"luxembourg|madrid|barcelona|lisbon|milan|rome|vienna|brussels|copenhagen|stockholm|oslo|"
    r"helsinki|warsaw|prague|budapest|toronto|vancouver|montreal|calgary|dubai|abu dhabi|riyadh|"
    r"doha|tel aviv|mexico city|s[aã]o paulo|bogot[aá]|manila|kuala lumpur|bangkok|jakarta|"
    r"ho chi minh|hanoi|johannesburg|cape town|lagos|nairobi)\b",
    re.I,
)
# Country codes the APIs use.
CODES = {"gb": "United Kingdom", "uk": "United Kingdom", "us": "United States", "usa": "United States"}


def place(text: str | None, country_code: str | None = None) -> tuple[str | None, str | None]:
    """(city, country) from a free-text location.

    Country is "United Kingdom" or "United States" when the text says so; the
    text's own last part when it names somewhere else (so the posting is
    filtered out as outside the target countries); None when it cannot be told.
    """
    raw = (text or "").strip()
    code = (country_code or "").strip().lower()
    city = raw.split(",")[0].strip() or None if raw else None
    if code in CODES:
        return city, CODES[code]
    if code and len(code) <= 3:
        return city, code.upper()          # a real country code that is not one of ours
    if not raw:
        return None, None
    if UK_WORDS.search(raw):
        return city, "United Kingdom"
    if US_STATE.search(raw) or US_WORDS.search(raw):
        return city, "United States"
    if US_STATE_NAME.search(raw):
        return city, "United States"
    if re.search(r"\bremote\b|\bhybrid\b|\bmultiple\b|\bvarious\b|\bglobal\b", raw, re.I):
        return city, None
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) >= 2:
        return city, parts[-1]             # "Paris, France" - named, and not ours
    elsewhere = ELSEWHERE.search(raw)
    if elsewhere:
        return city, elsewhere.group(1).title()   # a city that is plainly not ours
    return city, None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _wanted(country: str | None, countries: set[str]) -> bool:
    return country is None or country.lower() in countries


def greenhouse(fetcher: Fetcher, token: str, countries: set[str]) -> tuple[list[Posting], list[str]]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    try:
        data = fetcher.get_json(url)
    except FetchError as exc:
        return [], [f"greenhouse[{token}]: {exc.detail}"]
    out: list[Posting] = []
    now = _now()
    for job in (data.get("jobs") if isinstance(data, dict) else None) or []:
        if not isinstance(job, dict) or not job.get("id") or not job.get("title"):
            continue
        loc = (job.get("location") or {}).get("name") if isinstance(job.get("location"), dict) else None
        city, country = place(loc)
        if not _wanted(country, countries):
            continue
        out.append(Posting(
            source="greenhouse", source_id=f"{token}:{job['id']}", title=str(job["title"]).strip(),
            company=str(job.get("company_name") or token).strip(), url=str(job.get("absolute_url") or ""),
            description=html_to_text(html_to_text(job.get("content") or "")),   # content arrives entity-escaped
            city=city, country=country, posted=job.get("updated_at") or job.get("first_published"),
            fetched_at=now, extra={"tenant": token, "location": loc},
        ))
    return out, []


def lever(fetcher: Fetcher, company: str, countries: set[str]) -> tuple[list[Posting], list[str]]:
    url = f"https://api.lever.co/v0/postings/{company}?mode=json"
    try:
        data = fetcher.get_json(url)
    except FetchError as exc:
        return [], [f"lever[{company}]: {exc.detail}"]
    out: list[Posting] = []
    now = _now()
    for job in data if isinstance(data, list) else []:
        if not isinstance(job, dict) or not job.get("id") or not job.get("text"):
            continue
        cats = job.get("categories") if isinstance(job.get("categories"), dict) else {}
        loc = cats.get("location")
        city, country = place(loc, job.get("country"))
        if not _wanted(country, countries):
            continue
        parts = [job.get("descriptionPlain") or html_to_text(job.get("description") or "")]
        for block in job.get("lists") or []:
            if isinstance(block, dict):
                parts.append(str(block.get("text") or ""))
                parts.append(html_to_text(block.get("content") or ""))
        parts.append(job.get("additionalPlain") or "")
        posted = job.get("createdAt")
        if isinstance(posted, (int, float)):
            posted = datetime.fromtimestamp(posted / 1000, timezone.utc).date().isoformat()
        out.append(Posting(
            source="lever", source_id=f"{company}:{job['id']}", title=str(job["text"]).strip(),
            company=company, url=str(job.get("hostedUrl") or ""),
            description="\n\n".join(p for p in parts if p), city=city, country=country,
            posted=posted if isinstance(posted, str) else None,
            employment_type=cats.get("commitment"), workplace=job.get("workplaceType"),
            fetched_at=now, extra={"tenant": company, "location": loc, "team": cats.get("team")},
        ))
    return out, []


def ashby(fetcher: Fetcher, org: str, countries: set[str]) -> tuple[list[Posting], list[str]]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{org}"
    try:
        data = fetcher.get_json(url)
    except FetchError as exc:
        return [], [f"ashby[{org}]: {exc.detail}"]
    out: list[Posting] = []
    now = _now()
    for job in (data.get("jobs") if isinstance(data, dict) else None) or []:
        if not isinstance(job, dict) or not job.get("id") or not job.get("title"):
            continue
        if job.get("isListed") is False:
            continue
        loc = job.get("location")
        address = (job.get("address") or {}).get("postalAddress") if isinstance(job.get("address"), dict) else None
        code = (address or {}).get("addressCountry") if isinstance(address, dict) else None
        city, country = place(loc if isinstance(loc, str) else None)
        if country is None and isinstance(code, str):
            _, country = place(code)
        if not _wanted(country, countries):
            continue
        out.append(Posting(
            source="ashby", source_id=f"{org}:{job['id']}", title=str(job["title"]).strip(),
            company=org, url=str(job.get("jobUrl") or ""),
            description=job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml") or ""),
            city=city, country=country, posted=job.get("publishedAt"),
            employment_type=job.get("employmentType"), fetched_at=now,
            extra={"tenant": org, "location": loc, "team": job.get("team") or job.get("department")},
        ))
    return out, []


def smartrecruiters(fetcher: Fetcher, company: str, countries: set[str], title_filter: re.Pattern[str] | None = None,
                    max_details: int = 40) -> tuple[list[Posting], list[str]]:
    base = f"https://api.smartrecruiters.com/v1/companies/{company}/postings"
    warnings: list[str] = []
    rows: list[dict[str, Any]] = []
    offset = 0
    while offset < 500:
        try:
            data = fetcher.get_json(f"{base}?limit=100&offset={offset}")
        except FetchError as exc:
            warnings.append(f"smartrecruiters[{company}]: {exc.detail}")
            break
        page = (data.get("content") if isinstance(data, dict) else None) or []
        rows.extend(r for r in page if isinstance(r, dict))
        offset += 100
        if len(page) < 100:
            break
    out: list[Posting] = []
    now = _now()
    details = 0
    for row in rows:
        if not row.get("id") or not row.get("name"):
            continue
        loc = row.get("location") if isinstance(row.get("location"), dict) else {}
        city, country = place(loc.get("city"), loc.get("country"))
        if country is None or country.lower() not in countries:
            continue                         # the listing always names a country; no country, no detail request
        title = str(row["name"]).strip()
        if title_filter is not None and not title_filter.search(title):
            continue
        if details >= max_details:
            warnings.append(f"smartrecruiters[{company}]: more than {max_details} matching postings; the rest were not read")
            break
        details += 1
        description = ""
        try:
            full = fetcher.get_json(f"{base}/{row['id']}")
            sections = ((full.get("jobAd") or {}).get("sections") or {}) if isinstance(full, dict) else {}
            description = "\n\n".join(
                html_to_text((sections.get(k) or {}).get("text") or "")
                for k in ("companyDescription", "jobDescription", "qualifications", "additionalInformation")
                if isinstance(sections.get(k), dict)
            )
            url = str(full.get("postingUrl") or "")
        except FetchError as exc:
            warnings.append(f"smartrecruiters[{company}]: {exc.detail}")
            url = ""
        out.append(Posting(
            source="smartrecruiters", source_id=f"{company}:{row['id']}", title=title,
            company=str((row.get("company") or {}).get("name") or company), url=url or f"https://jobs.smartrecruiters.com/{company}/{row['id']}",
            description=description, city=city, country=country, posted=row.get("releasedDate"),
            fetched_at=now, extra={"tenant": company},
        ))
    return out, warnings


def workday(fetcher: Fetcher, cfg: dict[str, Any], countries: set[str], title_filter: re.Pattern[str] | None = None,
            ) -> tuple[list[Posting], list[str]]:
    """An employer's Workday careers site, through the search its own page uses.

    cfg: {host, tenant, site, company, searches: [...], max_pages, max_details}
    The search is asked a few plain words; each answer lists titles and places.
    Only postings in a wanted country whose title looks relevant are opened for
    their full text, up to max_details.
    """
    host, tenant, site = str(cfg.get("host") or ""), str(cfg.get("tenant") or ""), str(cfg.get("site") or "")
    label = f"workday[{tenant}/{site}]"
    if not (host and tenant and site):
        return [], [f"{label}: host, tenant and site are all needed"]
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    company = str(cfg.get("company") or tenant)
    warnings: list[str] = []
    found: dict[str, dict[str, Any]] = {}
    refused = False
    for text in cfg.get("searches") or [""]:
        if refused:
            break
        for page in range(int(cfg.get("max_pages", 3))):
            try:
                data = fetcher.post_json(f"{base}/jobs", {"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": str(text)})
            except FetchError as exc:
                # One refusal ends this employer for the run: asking again with
                # other words would only be pushing at a site that said no.
                warnings.append(f"{label}: {exc.detail}")
                refused = True
                break
            rows = (data.get("jobPostings") if isinstance(data, dict) else None) or []
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("externalPath"), str) and row.get("title"):
                    found.setdefault(row["externalPath"], row)
            if len(rows) < 20:
                break
    out: list[Posting] = []
    now = _now()
    details = 0
    max_details = int(cfg.get("max_details", 30))
    for path, row in found.items():
        title = str(row["title"]).strip()
        loc = row.get("locationsText") if isinstance(row.get("locationsText"), str) else ""
        city, country = place(loc)
        if country is not None and country.lower() not in countries:
            continue
        if title_filter is not None and not title_filter.search(title):
            continue
        if details >= max_details:
            warnings.append(f"{label}: more than {max_details} matching postings; the rest were not read")
            break
        details += 1
        try:
            full = fetcher.get_json(f"{base}{path}", headers={"Accept": "application/json"})
        except FetchError as exc:
            warnings.append(f"{label}: {exc.detail}")
            continue
        info = (full.get("jobPostingInfo") if isinstance(full, dict) else None) or {}
        where = info.get("location") if isinstance(info.get("location"), str) else loc
        ctry = (info.get("country") or {}).get("descriptor") if isinstance(info.get("country"), dict) else None
        c2, k2 = place(where)
        if isinstance(ctry, str) and ctry.strip():
            _, named = place(ctry)
            k2 = named or ctry.strip()
        if k2 is not None and k2.lower() not in countries:
            continue                          # the full record names a country that is not wanted
        out.append(Posting(
            source="workday", source_id=f"{tenant}:{site}:{info.get('jobReqId') or path}", title=str(info.get("title") or title).strip(),
            company=company, url=str(info.get("externalUrl") or f"https://{host}/{site}{path}"),
            description=html_to_text(info.get("jobDescription") or ""), city=c2 or city, country=k2,
            posted=info.get("startDate") if isinstance(info.get("startDate"), str) else None,
            employment_type=info.get("timeType") if isinstance(info.get("timeType"), str) else None,
            fetched_at=now, extra={"tenant": tenant, "site": site, "location": where},
        ))
    return out, warnings


ADAPTERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters}
