"""Reed.co.uk adapter.

Reed publishes an officially licensed jobseeker API and issues keys free at
https://www.reed.co.uk/developers. Auth is HTTP Basic with the key as the
username and an empty password.

The adapter stays dormant until a key is present, so the pipeline runs with or
without one. Reed widens UK coverage considerably - it carries employers and
recruiters that never touch Workable - but it is deliberately not load-bearing.
"""

from __future__ import annotations

import base64
import os
import pathlib
import urllib.parse
from datetime import datetime, timezone

from .fetch import Fetcher, FetchError
from .posting import Posting, html_to_text

SEARCH_URL = "https://www.reed.co.uk/api/1.0/search"
DETAIL_URL = "https://www.reed.co.uk/api/1.0/jobs/{job_id}"
KEY_ENV = "REED_API_KEY"
KEY_FILE = pathlib.Path(__file__).resolve().parents[2] / "jobs" / ".reed_key"


def api_key() -> str | None:
    """Read the key from the environment, else from the gitignored key file."""
    key = (os.environ.get(KEY_ENV) or "").strip()
    if key:
        return key
    try:
        if KEY_FILE.is_file():
            return KEY_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None
    return None


def _auth_header(key: str) -> dict[str, str]:
    token = base64.b64encode(f"{key}:".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def _iso(value: str | None) -> str | None:
    """Reed returns dd/mm/yyyy. Normalise to ISO so dates sort correctly."""
    if not value:
        return None
    try:
        day, month, year = value.split("/")
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    except (ValueError, AttributeError):
        return value


def search(
    fetcher: Fetcher,
    query: str,
    location: str | None = None,
    max_results: int = 100,
    fetch_full_descriptions: bool = False,
) -> tuple[list[Posting], list[str]]:
    """Search Reed. Returns ([], [note]) when no key is configured."""
    key = api_key()
    if not key:
        return [], [
            "reed: dormant - no API key. Register free at "
            "https://www.reed.co.uk/developers, then set REED_API_KEY or write the "
            "key to jobs/.reed_key (gitignored)."
        ]

    headers = _auth_header(key)
    params = {"keywords": query, "resultsToTake": min(max_results, 100)}
    if location:
        params["locationName"] = location
        params["distanceFromLocation"] = 15
    url = f"{SEARCH_URL}?{urllib.parse.urlencode(params)}"

    try:
        data = fetcher.get_json(url, headers=headers)
    except FetchError as exc:
        if exc.status == 401:
            return [], ["reed: key rejected (401). Check REED_API_KEY is current."]
        return [], [f"reed[{query}]: {exc.detail}"]

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    postings: list[Posting] = []
    warnings: list[str] = []

    for job in data.get("results") or []:
        job_id = job.get("jobId")
        title = (job.get("jobTitle") or "").strip()
        if not job_id or not title:
            continue

        # Reed's search payload truncates the description. The screener needs the
        # requirements text, so optionally pull the full record per posting.
        description = html_to_text(job.get("jobDescription"))
        if fetch_full_descriptions:
            try:
                detail = fetcher.get_json(
                    DETAIL_URL.format(job_id=job_id), headers=headers
                )
                description = html_to_text(detail.get("jobDescription")) or description
            except FetchError as exc:
                warnings.append(f"reed detail[{job_id}]: {exc.detail}")

        postings.append(
            Posting(
                source="reed",
                source_id=str(job_id),
                title=title,
                company=(job.get("employerName") or "Unknown employer").strip(),
                url=job.get("jobUrl") or f"https://www.reed.co.uk/jobs/{job_id}",
                description=description,
                city=job.get("locationName"),
                country="United Kingdom",
                posted=_iso(job.get("date")),
                closes=_iso(job.get("expirationDate")),
                employment_type=(
                    "Full-time" if job.get("fullTime") else
                    "Part-time" if job.get("partTime") else None
                ),
                fetched_at=now,
                query=query,
                extra={
                    "minimum_salary": job.get("minimumSalary"),
                    "maximum_salary": job.get("maximumSalary"),
                    "applications": job.get("applications"),
                },
            )
        )

    return postings, warnings
