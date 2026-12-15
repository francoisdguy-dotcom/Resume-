"""Teamtailor adapter.

Teamtailor boards publish a JSON Feed 1.1 document at /jobs.json. It is a feed
intended for machine consumption, which makes it the cleanest of the
employer-board routes - no HTML parsing at all.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .fetch import Fetcher, FetchError
from .posting import Posting, html_to_text

FEED_URL = "https://{tenant}.teamtailor.com/jobs.json"


def feed(fetcher: Fetcher, tenant: str) -> tuple[list[Posting], list[str]]:
    url = FEED_URL.format(tenant=tenant)
    try:
        data = fetcher.get_json(url)
    except FetchError as exc:
        return [], [f"teamtailor[{tenant}]: {exc.detail}"]

    employer = (data.get("title") or tenant).strip()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    postings: list[Posting] = []

    for item in data.get("items") or []:
        item_id = item.get("id") or item.get("url")
        title = (item.get("title") or "").strip()
        if not item_id or not title:
            continue
        tags = item.get("tags") or []
        # Teamtailor commonly carries the location as a tag rather than a field.
        city = next((t for t in tags if isinstance(t, str)), None)
        postings.append(
            Posting(
                source="teamtailor",
                source_id=str(item_id),
                title=title,
                company=employer,
                url=item.get("url") or "",
                description=html_to_text(
                    item.get("content_html") or item.get("summary") or ""
                ),
                city=city,
                country=None,
                posted=item.get("date_published"),
                fetched_at=now,
                extra={"tenant": tenant, "tags": tags},
            )
        )
    return postings, []
