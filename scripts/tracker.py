r"""The application tracker.

One record per job Francois has decided to do something about. The digest is a
daily snapshot that goes stale; this is the thing that persists, so it is the
answer to "what have I actually sent, and what is owed a chase".

Status flow, in the order it normally happens:

    shortlisted -> tailored -> submitted -> acknowledged -> interview -> offer
                                                        \-> rejected
                            \-> skipped  (looked at it, decided no)

Nothing here moves a status on its own. A status changes because Francois did
something, or because something arrived - never because a script assumed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TRACKER_PATH = REPO_ROOT / "applications" / "tracker.json"

# Ordered, because the page sorts by how far along something is.
STATUSES = [
    "shortlisted",
    "tailored",
    "submitted",
    "acknowledged",
    "interview",
    "offer",
    "rejected",
    "skipped",
]

# What each status means on the page, in his words rather than the system's.
STATUS_LABEL = {
    "shortlisted": "Worth a look",
    "tailored": "CV ready",
    "submitted": "Applied",
    "acknowledged": "They replied",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "No",
    "skipped": "Passed on it",
}

# Days after submitting with no reply before the page suggests a chase.
CHASE_AFTER_DAYS = 14


@dataclass
class Entry:
    id: str
    company: str
    role: str
    url: str
    location: str = ""
    status: str = "shortlisted"
    first_seen: str = ""
    updated: str = ""
    applied_on: str = ""
    folder: str = ""
    note: str = ""
    history: list[dict[str, str]] = field(default_factory=list)

    def touch(self, status: str, note: str = "", on: str | None = None) -> None:
        stamp = on or date.today().isoformat()
        if status != self.status or note:
            self.history.append({"date": stamp, "status": status, "note": note})
        self.status = status
        self.updated = stamp
        if status == "submitted" and not self.applied_on:
            self.applied_on = stamp
        if note:
            self.note = note


def load(path: Path = TRACKER_PATH) -> dict[str, Entry]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, Entry] = {}
    for item in raw.get("entries", []):
        known = {k: v for k, v in item.items() if k in Entry.__dataclass_fields__}
        out[known["id"]] = Entry(**known)
    return out


def save(entries: dict[str, Entry], path: Path = TRACKER_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(entries.values(), key=lambda e: (STATUSES.index(e.status) if e.status in STATUSES else 99, e.company.lower()))
    payload = {"version": 1, "updated": date.today().isoformat(), "entries": [asdict(e) for e in ordered]}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def upsert_from_posting(entries: dict[str, Entry], posting: dict[str, Any], *, on: str | None = None) -> Entry:
    """Add a shortlisted posting, or leave an existing record alone.

    Deliberately does not overwrite status: if he has already applied, a later
    digest that re-finds the same posting must not reset it to "worth a look".
    """
    stamp = on or date.today().isoformat()
    pid = f"{posting['source']}:{posting['source_id']}"
    existing = entries.get(pid)
    if existing:
        return existing
    bits = [posting.get("city") or "", posting.get("region") or "", posting.get("country") or ""]
    seen: list[str] = []
    for b in bits:
        if b and b not in seen:
            seen.append(b)
    entry = Entry(
        id=pid,
        company=posting.get("company", ""),
        role=posting.get("title", ""),
        url=posting.get("url", ""),
        location=", ".join(seen),
        first_seen=stamp,
        updated=stamp,
    )
    entry.history.append({"date": stamp, "status": "shortlisted", "note": "found by the job finder"})
    entries[pid] = entry
    return entry


def needs_chase(entry: Entry, today: date | None = None) -> int:
    """Days overdue a chase, or 0. Only ever true for something submitted."""
    if entry.status != "submitted" or not entry.applied_on:
        return 0
    try:
        sent = date.fromisoformat(entry.applied_on)
    except ValueError:
        return 0
    elapsed = ((today or date.today()) - sent).days
    return max(0, elapsed - CHASE_AFTER_DAYS)
