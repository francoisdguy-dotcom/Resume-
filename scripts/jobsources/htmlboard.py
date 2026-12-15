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
from .posting import Posting, html_to_text

_LDJSON_RE = re.compile(
    r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I
)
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


def board(fetcher: Fetcher, cfg: dict) -> tuple[list[Posting], list[str]]:
    """Fetch one configured HTML board.

    cfg keys: name, strategy, listing_url | sitemap_url, url_pattern,
    title_include, title_exclude, max_detail_fetches, country, city.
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

        posting = None
        for obj in _ldjson_objects(markup):
            if "JobPosting" in _type_of(obj):
                posting = _posting_from_jobposting(obj, url, name)
                break

        if posting is None:
            # No structured data. Fall back to page text, which is lossy but
            # still gives the screener the requirements to read.
            page_title = _TITLE_RE.search(markup)
            posting = Posting(
                source="htmlboard",
                source_id=url,
                title=title or (html_to_text(page_title.group(1)) if page_title else url),
                company=cfg.get("company", name),
                url=url,
                description=html_to_text(markup)[: int(cfg.get("max_chars", 12000))],
                city=cfg.get("city"),
                country=cfg.get("country"),
                fetched_at=_now(),
            )

        posting.extra["board"] = name
        posting.source = f"board:{name}"
        if not posting.country:
            posting.country = cfg.get("country")
        postings.append(posting)

    if len(matched) > limit:
        warnings.append(
            f"{name}: {len(matched)} titles matched, fetched the first {limit} "
            "(raise max_detail_fetches to widen)"
        )
    return postings, warnings
