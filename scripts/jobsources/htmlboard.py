"""Generic adapter for career sites that publish no JSON API.

Rather than a scraper per site, this implements three discovery strategies and one
detail extractor, all driven by config. Adding a reachable board is normally a
config entry, not new code.

Discovery strategies
--------------------
jsonld_itemlist : the listing page carries a schema.org ItemList of every
                  vacancy with titles and URLs (Shawbrook does this).
sitemap         : a sitemap, possibly an index of sitemaps, whose URLs are
                  filtered by pattern (Selby Jennings, StudentJob).
links           : hrefs on a listing page matched by pattern (last resort).

Detail extraction prefers schema.org JobPosting JSON-LD, which many sites emit so
Google for Jobs can index them, and falls back to text extraction.

Politeness matters here. Titles are filtered BEFORE any detail page is fetched, so
a board with thousands of postings costs a handful of requests rather than
thousands. Several of these hosts 429 quickly.
"""

from __future__ import annotations

import html as html_mod
import json
import re
import time
import urllib.parse
from datetime import datetime, timezone

from .fetch import Fetcher, FetchError
from .ats import CODES, place
from .posting import Posting, html_to_text

_LDJSON_RE = re.compile(
    # Some sites write the plus sign as an HTML entity.
    r"<script[^>]*application/ld(?:\+|&#x2B;|&#43;)json[^>]*>(.*?)</script>", re.S | re.I
)
_TRAILING_ID_RE = re.compile(r"(\d{3,})/?$")
_DMY_RE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
_HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.I)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ldjson_objects(markup: str):
    """Yield every JSON-LD object on a page, flattening lists and @graph."""
    for block in _LDJSON_RE.findall(markup):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            obj = stack.pop()
            if not isinstance(obj, dict):
                continue
            yield obj
            graph = obj.get("@graph")
            if isinstance(graph, list):
                stack.extend(graph)


def _type_of(obj: dict) -> str:
    return str(obj.get("@type") or "")


def _title_matches(title: str, include: list[str], exclude: list[str]) -> bool:
    low = (title or "").lower()
    if exclude and any(term in low for term in exclude):
        return False
    if not include:
        return True
    return any(term in low for term in include)


def _discover_itemlist(fetcher: Fetcher, cfg: dict) -> list[tuple[str, str]]:
    markup = fetcher.get(cfg["listing_url"])
    found: list[tuple[str, str]] = []
    for obj in _ldjson_objects(markup):
        if "ItemList" not in _type_of(obj):
            continue
        for element in obj.get("itemListElement") or []:
            if not isinstance(element, dict):
                continue
            url = element.get("url") or (element.get("item") or {}).get("url")
            name = element.get("name") or (element.get("item") or {}).get("name")
            if url and name:
                clean = html_mod.unescape(str(name)).strip()
                found.append((clean, urllib.parse.urljoin(cfg["listing_url"], url)))
    return found


def _discover_sitemap(fetcher: Fetcher, cfg: dict) -> list[tuple[str, str]]:
    """Walk a sitemap, descending one level into an index if present."""
    pattern = re.compile(cfg.get("url_pattern", r".*"))
    roots = [cfg["sitemap_url"]]
    urls: list[str] = []

    markup = fetcher.get(roots[0])
    locs = _LOC_RE.findall(markup)
    if "<sitemapindex" in markup.lower():
        child_pattern = re.compile(cfg.get("sitemap_child_pattern", r".*"))
        children = [u for u in locs if child_pattern.search(u)]
        for child in children[: int(cfg.get("max_child_sitemaps", 3))]:
            try:
                urls.extend(_LOC_RE.findall(fetcher.get(child)))
            except FetchError:
                continue
    else:
        urls = locs

    # Titles are not in a sitemap, so derive a provisional one from the slug.
    out: list[tuple[str, str]] = []
    for url in urls:
        if not pattern.search(url):
            continue
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        slug = re.sub(r"[-_]?(pr\d+|\d{6,})$", "", slug)
        title = slug.replace("-", " ").replace("_", " ").strip().title()
        out.append((title, url))
    return out


def _discover_links(fetcher: Fetcher, cfg: dict) -> list[tuple[str, str]]:
    markup = fetcher.get(cfg["listing_url"])
    pattern = re.compile(cfg.get("url_pattern", r".*"))
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for href in _HREF_RE.findall(markup):
        url = urllib.parse.urljoin(cfg["listing_url"], href)
        if url in seen or not pattern.search(url):
            continue
        seen.add(url)
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        out.append((slug.replace("-", " ").strip().title(), url))
    return out


_STRATEGIES = {
    "jsonld_itemlist": _discover_itemlist,
    "sitemap": _discover_sitemap,
    "links": _discover_links,
}


def _posting_from_jobposting(obj: dict, url: str, fallback_company: str) -> Posting | None:
    title = (obj.get("title") or "").strip()
    if not title:
        return None
    org = obj.get("hiringOrganization")
    company = ""
    if isinstance(org, dict):
        company = (org.get("name") or "").strip()
    elif isinstance(org, str):
        company = org.strip()

    city = region = country = None
    location = obj.get("jobLocation")
    if isinstance(location, list):
        location = location[0] if location else None
    if isinstance(location, dict):
        address = location.get("address")
        if isinstance(address, dict):
            city = address.get("addressLocality")
            region = address.get("addressRegion")
            country = address.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name")

    employment = obj.get("employmentType")
    if isinstance(employment, list):
        employment = ", ".join(str(e) for e in employment)

    return Posting(
        source="htmlboard",
        source_id=url,
        title=title,
        company=company or fallback_company,
        url=url,
        description=html_to_text(obj.get("description")),
        city=city,
        region=region,
        country=country,
        posted=obj.get("datePosted"),
        closes=obj.get("validThrough"),
        employment_type=employment,
        fetched_at=_now(),
    )


def _iso_from_dmy(text: str) -> str | None:
    """'24/12/2026' -> '2026-12-24'. None when it is not a real date."""
    m = _DMY_RE.search(text or "")
    if not m:
        return None
    day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return datetime(year, month, day).date().isoformat()
    except ValueError:
        return None


def _search(pattern: str | None, text: str) -> str | None:
    """First group (or whole match) of a configured pattern; None on no match
    or a pattern that does not compile."""
    if not pattern:
        return None
    try:
        m = re.search(pattern, text, re.I | re.S)
    except re.error:
        return None
    if not m:
        return None
    return (m.group(1) if m.groups() else m.group(0)) or None


def board(fetcher: Fetcher, cfg: dict, skip: set[str] | None = None,
          unwanted: set[str] | None = None) -> tuple[list[Posting], list[str]]:
    """Fetch one configured HTML board.

    cfg keys: name, strategy, listing_url | sitemap_url, url_pattern,
    title_include, title_exclude, max_detail_fetches, country, city, and the
    optional ones below.

    order: newest        open the highest-numbered job pages first
    closed_pattern       page text matching this means applications have closed
    closes_pattern       captures the closing date (d/m/yyyy)
    starts_pattern       captures the start date line, kept with the description
    countries            keep only postings in these countries
    body_pattern, company_pattern, prefer_page_title
                         for a page with no structured data: where the job's
                         own text and the employer's name are, and whether the
                         page's title is the job title

    skip      job pages not to open at all (already reported, or known unwanted)
    unwanted  filled in with pages found closed or in the wrong country, so the
              caller can remember them and not open them again
    """
    name = cfg.get("name", "board")
    strategy = cfg.get("strategy", "links")
    discover = _STRATEGIES.get(strategy)
    if discover is None:
        return [], [f"{name}: unknown strategy {strategy!r}"]

    try:
        candidates = discover(fetcher, cfg)
    except FetchError as exc:
        return [], [f"{name}: discovery failed - {exc.detail}"]
    except KeyError as exc:
        return [], [f"{name}: config missing {exc}"]

    include = [t.lower() for t in cfg.get("title_include") or []]
    exclude = [t.lower() for t in cfg.get("title_exclude") or []]
    matched = [(t, u) for t, u in candidates if _title_matches(t, include, exclude)]
    if skip:
        matched = [(t, u) for t, u in matched if u not in skip]
    if cfg.get("order") == "newest":
        def _num(pair: tuple[str, str]) -> int:
            m = _TRAILING_ID_RE.search(pair[1])
            return int(m.group(1)) if m else 0
        matched.sort(key=_num, reverse=True)
    wanted_countries = {str(c).lower() for c in cfg.get("countries") or []}

    warnings: list[str] = []
    if not candidates:
        warnings.append(f"{name}: discovery returned nothing (site layout may have changed)")

    limit = int(cfg.get("max_detail_fetches", 15))
    # A rate-limited board must not be able to consume the whole run. Once the
    # budget is spent we keep what we have and report the shortfall.
    budget = float(cfg.get("time_budget_seconds", 90))
    started = time.monotonic()
    postings: list[Posting] = []

    for title, url in matched[:limit]:
        if time.monotonic() - started > budget:
            warnings.append(
                f"{name}: stopped after {budget:.0f}s budget with "
                f"{len(postings)} of {min(len(matched), limit)} fetched "
                "(host is rate-limiting; raise time_budget_seconds to persist)"
            )
            break
        try:
            markup = fetcher.get(url)
        except FetchError as exc:
            warnings.append(f"{name}[{url}]: {exc.detail}")
            continue

        page_text = None
        if cfg.get("closed_pattern") or cfg.get("closes_pattern") or cfg.get("starts_pattern"):
            page_text = html_to_text(markup)
        if page_text is not None and _search(cfg.get("closed_pattern"), page_text):
            if unwanted is not None:
                unwanted.add(url)          # applications have closed
            continue

        posting = None
        for obj in _ldjson_objects(markup):
            if "JobPosting" in _type_of(obj):
                posting = _posting_from_jobposting(obj, url, name)
                break

        if posting is None:
            # No structured data. Fall back to page text, which is lossy but
            # still gives the screener the requirements to read.
            page_title = _TITLE_RE.search(markup)
            own_title = html_to_text(page_title.group(1)).strip() if page_title else ""
            text = page_text if page_text is not None else html_to_text(markup)
            # Where the board says how, take the job's own words and the
            # employer's name out of the page, leaving the menus behind: menu
            # words ("Property", "Finance") otherwise read as part of the job.
            body = _search(cfg.get("body_pattern"), text) or text
            employer = (_search(cfg.get("company_pattern"), text) or "").strip()
            posting = Posting(
                source="htmlboard",
                source_id=url,
                title=(own_title if cfg.get("prefer_page_title") and own_title else "") or title or own_title or url,
                company=employer[:120] or cfg.get("company", name),
                url=url,
                description=body.strip()[: int(cfg.get("max_chars", 12000))],
                city=cfg.get("city"),
                country=cfg.get("country"),
                fetched_at=_now(),
            )

        posting.extra["board"] = name
        posting.source = f"board:{name}"
        # The address a page gives can be a short code or a nickname ("UK").
        if posting.country:
            given = str(posting.country).strip()
            _, named = place(given)
            posting.country = CODES.get(given.lower()) or named or given
        if not posting.country:
            posting.country = cfg.get("country")
        if wanted_countries and posting.country and str(posting.country).lower() not in wanted_countries:
            if unwanted is not None:
                unwanted.add(url)          # somewhere he is not looking
            continue
        names = cfg.get("company_names") or {}
        if isinstance(names, dict) and posting.company in names:
            posting.company = str(names[posting.company])
        if page_text is not None:
            closes = _iso_from_dmy(_search(cfg.get("closes_pattern"), page_text) or "")
            if closes:
                posting.closes = closes
            starts = _search(cfg.get("starts_pattern"), page_text)
            if starts:
                posting.description = f"Start date: {starts.strip()[:40]}.\n\n{posting.description or ''}"
        postings.append(posting)

    if len(matched) > limit:
        warnings.append(
            f"{name}: {len(matched)} titles matched, fetched the first {limit} "
            "(raise max_detail_fetches to widen)"
        )
    return postings, warnings
