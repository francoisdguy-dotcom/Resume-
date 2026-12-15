r"""The application tracker.

One record per job Francois has decided to do something about. The digest is a
daily snapshot that goes stale; this is the thing that persists, so it is the
answer to "what have I actually sent, and what is owed a chase".

Status flow, in the order it normally happens:

    shortlisted -> preparing -> tailored -> submitted -> acknowledged
                -> test -> interview -> offer
                                    \-> rejected
                \-> skipped  (looked at it, decided no)

"preparing" means he pressed Apply and the pack is being built. "tailored"
means the pack is ready and waiting for him to send it. Only he moves anything
to "submitted" - nothing in this system presses a submit button.

Nothing here moves a status on its own. A status changes because Francois did
something, or because something arrived - never because a script assumed.

Events are the dated things he must turn up for: a test, an interview, a
deadline. They live on the entry they belong to.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TRACKER_PATH = REPO_ROOT / "applications" / "tracker.json"

# Ordered, because the page sorts by how far along something is.
STATUSES = [
    "shortlisted",
    "preparing",
    "tailored",
    "submitted",
    "acknowledged",
    "test",
    "interview",
    "offer",
    "rejected",
    "skipped",
]

# What each status means on the page, in his words rather than the system's.
STATUS_LABEL = {
    "shortlisted": "New",
    "preparing": "Getting ready",
    "tailored": "Ready to send",
    "submitted": "Sent",
    "acknowledged": "They replied",
    "test": "Test",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "No",
    "skipped": "Passed",
}

# Still in play: anything not finished one way or the other.
LIVE_STATUSES = ("shortlisted", "preparing", "tailored", "submitted", "acknowledged", "test", "interview")

# The kinds of dated thing an entry can carry.
EVENT_KINDS = ("test", "interview", "deadline")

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
    events: list[dict[str, str]] = field(default_factory=list)
    # What the page's saved state said the last time it was read. A page value
    # only counts as his change if it differs from this.
    page: dict[str, Any] = field(default_factory=dict)

    def add_event(self, kind: str, when: str, detail: str = "", source: str = "") -> bool:
        """Record a test, interview or deadline. Returns False if it was already there.

        `when` is an ISO date (2026-12-18) or date and time (2026-12-18T14:00).
        The same kind at the same time is the same event, however it was worded.
        """
        if kind not in EVENT_KINDS:
            raise ValueError(f"unknown event kind {kind!r}")
        _parse_when(when)  # raises ValueError on anything that is not a date
        for ev in self.events:
            if ev.get("kind") == kind and ev.get("when") == when:
                return False
        self.events.append({"kind": kind, "when": when, "detail": detail, "source": source})
        self.events.sort(key=lambda ev: ev.get("when", ""))
        return True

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


def _parse_when(when: str) -> datetime:
    """An event time as a datetime. A bare date counts as the start of that day."""
    if not isinstance(when, str) or not when.strip():
        raise ValueError("an event needs a date")
    text = when.strip()
    if len(text) == 10:
        return datetime.combine(date.fromisoformat(text), datetime.min.time())
    return datetime.fromisoformat(text)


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
    """Days since it was sent, once that reaches CHASE_AFTER_DAYS; otherwise 0.

    The page shows "Chase?" from the same day, so the two never disagree.
    Only ever true for something submitted.
    """
    if entry.status != "submitted" or not entry.applied_on:
        return 0
    try:
        sent = date.fromisoformat(entry.applied_on)
    except ValueError:
        return 0
    elapsed = ((today or date.today()) - sent).days
    return elapsed if elapsed >= CHASE_AFTER_DAYS else 0


def upcoming_events(entries: dict[str, Entry], today: date | None = None, within_days: int = 14) -> list[tuple[int, dict[str, str], Entry]]:
    """Events from today up to `within_days` ahead, soonest first.

    Each item is (days from today, event, entry). Events on finished
    applications (rejected, skipped) are left out. An event with a date that
    cannot be read is skipped rather than allowed to break the page.
    """
    now = today or date.today()
    out: list[tuple[int, dict[str, str], Entry]] = []
    for entry in entries.values():
        if entry.status in ("rejected", "skipped"):
            continue
        for ev in entry.events:
            try:
                when = _parse_when(ev.get("when", ""))
            except (ValueError, TypeError):
                continue
            delta = (when.date() - now).days
            if 0 <= delta <= within_days:
                out.append((delta, ev, entry))
    out.sort(key=lambda item: (item[1].get("when", ""), item[2].company.lower()))
    return out
