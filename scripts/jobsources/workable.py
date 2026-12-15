"""Workable adapters.

Two distinct endpoints:

- `jobs.workable.com/api/v1/jobs` is a cross-employer search API. Unauthenticated,
  returns full descriptions, and the host's robots.txt carries
  `Content-Signal: search=yes, ai-input=yes, ai-train=no` with no disallow on
  /api/. This is the primary source.
- `apply.workable.com/api/v1/widget/accounts/<tenant>` is a single employer's
  board, for the watchlist.
"""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timezone

from .fetch import Fetcher, FetchError
from .posting import Posting, html_to_text

SEARCH_URL = "https://jobs.workable.com/api/v1/jobs"
ACCOUNT_URL = "https://apply.workable.com/api/v1/widget/accounts/{tenant}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _description(job: dict) -> str:
    """Join the description with the requirements section.

    Requirements are where the hard gates live - Argus, CFA, years of experience -
    so dropping that section would blind the screener to exactly what it screens for.
    """
    parts = [job.get("description"), job.get("requirementsSection")]
    return "\n\n".join(html_to_text(p) for p in parts if p).strip()


def _to_posting(job: dict, source: str, query: str | None) -> Posting | None:
    job_id = job.get("id")
    title = (job.get("title") or "").strip()
    if not job_id or not title:
        return None
    company = job.get("company")
    if isinstance(company, dict):
        company_name = (company.get("title") or "").strip()
    else:
        company_name = (company or "").strip()
    location = job.get("location") or {}
    return Posting(
        source=source,
        source_id=str(job_id),
        title=title,
        company=company_name or "Unknown employer",
        url=job.get("url") or "",
        description=_description(job),
        city=location.get("city"),
        region=location.get("subregion"),
        country=location.get("countryName"),
        posted=job.get("created"),
        employment_type=job.get("employmentType"),
        workplace=job.get("workplace"),
        fetched_at=_now(),
        query=query,
    )


def search(
    fetcher: Fetcher,
    query: str,
    location: str | None = None,
    max_results: int = 100,
) -> tuple[list[Posting], list[str]]:
    """Search Workable. Returns (postings, warnings)."""
    postings: list[Posting] = []
    warnings: list[str] = []
    token: str | None = None

    while len(postings) < max_results:
        params = {"query": query}
        if location:
            params["location"] = location
        if token:
            params["pageToken"] = token
        url = f"{SEARCH_URL}?{urllib.parse.urlencode(params)}"
        try:
            data = fetcher.get_json(url)
        except FetchError as exc:
            warnings.append(f"workable_search[{query}@{location or 'any'}]: {exc.detail}")
            break

        jobs = data.get("jobs") or []
        if not jobs:
            break
        for job in jobs:
            posting = _to_posting(job, "workable_search", query)
            if posting:
                postings.append(posting)

        token = data.get("nextPageToken")
        if not token:
            break

    return postings[:max_results], warnings


def account(fetcher: Fetcher, tenant: str) -> tuple[list[Posting], list[str]]:
    """Fetch one employer's Workable board."""
    url = ACCOUNT_URL.format(tenant=urllib.parse.quote(tenant))
    try:
        data = fetcher.get_json(url)
    except FetchError as exc:
        return [], [f"workable_account[{tenant}]: {exc.detail}"]

    employer = (data.get("name") or tenant).strip()
    postings: list[Posting] = []
    for job in data.get("jobs") or []:
        job.setdefault("company", {"title": employer})
        posting = _to_posting(job, "workable_account", None)
        if posting:
            # The widget endpoint omits absolute URLs on some tenants.
            if not posting.url:
                shortcode = job.get("shortcode") or posting.source_id
                posting.url = f"https://apply.workable.com/{tenant}/j/{shortcode}/"
            postings.append(posting)
    return postings, []
