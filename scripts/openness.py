#!/usr/bin/env python3
"""Is a job open to apply to? Only jobs confirmed open go on To do.

Francois, 15 Dec 2026: "before u put something in job search, do a deep check, make sure its
available to apply if not, put in a different pile and say not open yet."

A job is one of:
    open     - seen live on its employer's own board today (or on the last search), or a person
               or run checked it and recorded so in the last 7 days
    closed   - its closing date has passed, it vanished from a board that was read fine, or a
               check found it closed. It leaves the page.
    unknown  - nothing confirms it. It goes in the "Not open yet" pile, with no Apply button,
               until a check confirms it.

The evidence:
    jobs/live/<day>.json   written by find_jobs.py: every posting id each source returned that
                           day, and how many each employer board returned.
    jobs/open_checks.json  written by `openness.py set`: a recorded check for one job.

    python3 scripts/openness.py set '<job id>' open|closed|unknown --how "<what showed it>"
    python3 scripts/openness.py list            # what is not confirmed open, and why
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LIVE_DIR = ROOT / "jobs" / "live"
CHECKS_PATH = ROOT / "jobs" / "open_checks.json"

# A recorded check counts for a week; after that the job must be seen again.
CHECK_DAYS = 7
# A job board listing (TargetJobs, Cushman) is evidence the job was open when it was read.
BOARD_DAYS = 3
# Employer systems that return every open job on a board in one read: if a board was read
# fine and a job is no longer on it, it has closed.
WHOLE_BOARD = {"greenhouse", "lever", "ashby"}
# Employer systems read in pages with a cap (Workday, SmartRecruiters): seen means open, but a
# job missing from a capped read may only be past the cap, so missing proves nothing.
CAPPED_BOARD = {"workday", "smartrecruiters"}
# Searches that return some jobs, not all: seen means open, missing means nothing.
PARTIAL = {"workable_search", "workable_account", "workable_accounts", "teamtailor", "reed"} | CAPPED_BOARD
# Sources where nothing was read live: links he pasted in.
UNREAD = {"trackr_paste"}


def _day(text: Any) -> date | None:
    try:
        return date.fromisoformat(str(text or "")[:10])
    except ValueError:
        return None


def tenant_of(source: str, source_id: str) -> str:
    """The board a posting came from, e.g. 'greenhouse:northmarq'."""
    return f"{source}:{str(source_id).split(':', 1)[0]}"


# ---------------------------------------------------------------- live lists

def record_live(day: str, postings: list[Any], path_dir: Path | None = None) -> Path:
    """Add the day's raw postings to jobs/live/<day>.json. A second run the same day adds."""
    d = path_dir or LIVE_DIR
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{day}.json"
    data: dict[str, Any] = {"ids": [], "boards": {}}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data["ids"] = list(loaded.get("ids") or [])
                data["boards"] = dict(loaded.get("boards") or {})
        except (OSError, json.JSONDecodeError):
            pass
    ids = set(data["ids"])
    counts: dict[str, int] = {}
    for p in postings:
        ids.add(f"{p.source}:{p.source_id}")
        if p.source in WHOLE_BOARD:
            t = tenant_of(p.source, p.source_id)
            counts[t] = counts.get(t, 0) + 1
    for t, n in counts.items():
        data["boards"][t] = max(int(data["boards"].get(t, 0)), n)
    data["ids"] = sorted(ids)
    path.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    return path


def latest_live(today: date, live_dir: Path | None = None) -> tuple[date | None, set[str], dict[str, int]]:
    """The newest live list on or before today, within the last week."""
    d = live_dir or LIVE_DIR
    if not d.exists():
        return None, set(), {}
    days = []
    for p in d.glob("*.json"):
        day = _day(p.stem)
        if day and day <= today and (today - day).days <= CHECK_DAYS:
            days.append((day, p))
    if not days:
        return None, set(), {}
    day, path = max(days)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, set(), {}
    return day, set(data.get("ids") or []), {k: int(v) for k, v in (data.get("boards") or {}).items()}


# ---------------------------------------------------------------- checks

def load_checks(path: Path | None = None) -> dict[str, dict[str, Any]]:
    p = path or CHECKS_PATH
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def save_check(job_id: str, state: str, how: str, path: Path | None = None, now: datetime | None = None) -> None:
    if state not in ("open", "closed", "unknown"):
        raise ValueError(f"state must be open, closed or unknown, not {state!r}")
    p = path or CHECKS_PATH
    checks = load_checks(p)
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    checks[job_id] = {"state": state, "how": how.strip()[:300], "on": stamp}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(checks, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- the decision

def status(rec: dict[str, Any], today: date, live: tuple[date | None, set[str], dict[str, int]],
           checks: dict[str, dict[str, Any]], closes: date | None = None) -> tuple[str, str]:
    """(open|closed|unknown, a short reason he can read)."""
    state, why = _status(rec, today, live, checks, closes)
    if state == "unknown":
        check = checks.get(f"{rec.get('source')}:{rec.get('source_id')}") or {}
        on = _day(check.get("on"))
        if check.get("state") == "unknown" and on and 0 <= (today - on).days <= CHECK_DAYS and check.get("how"):
            why = str(check["how"])
    return state, why


def _status(rec: dict[str, Any], today: date, live: tuple[date | None, set[str], dict[str, int]],
            checks: dict[str, dict[str, Any]], closes: date | None = None) -> tuple[str, str]:
    source = str(rec.get("source") or "")
    source_id = str(rec.get("source_id") or "")
    jid = f"{source}:{source_id}"

    if closes is not None and closes < today:
        return "closed", "Closing date has passed"

    check = checks.get(jid)
    if check:
        on = _day(check.get("on"))
        if on and 0 <= (today - on).days <= CHECK_DAYS:
            state = str(check.get("state"))
            if state == "closed":
                return "closed", str(check.get("how") or "Checked: closed")
            if state == "open":
                return "open", str(check.get("how") or "Checked: open")
            # A recorded "unknown" falls through: live evidence can still settle it.

    live_day, ids, boards = live
    if source in UNREAD:
        return "unknown", "Not checked yet: a link you pasted"
    if live_day is not None and jid in ids:
        return "open", f"On the employer's board {live_day:%-d %b}"
    if source in WHOLE_BOARD:
        t = tenant_of(source, source_id)
        if live_day is not None and boards.get(t, 0) > 0:
            return "closed", "Gone from the employer's board"
        fetched = _day(rec.get("fetched_at"))
        if fetched and (today - fetched).days <= 1:
            return "open", "On the employer's board"
        return "unknown", "Board not read lately"
    if source.startswith("board") or source == "htmlboard":
        fetched = _day(rec.get("fetched_at"))
        if fetched and (today - fetched).days <= BOARD_DAYS:
            return "open", "Listed on the job board"
        if closes is not None and closes >= today:
            return "open", f"Open until {closes:%-d %b}"
        return "unknown", "Not seen on the job board lately"
    if source in PARTIAL:
        fetched = _day(rec.get("fetched_at"))
        if fetched and (today - fetched).days <= 1:
            return "open", "Listed today"
        return "unknown", "Not seen listed lately"
    return "unknown", "Not checked yet"


# ---------------------------------------------------------------- command line

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set", help="record a check for one job")
    s.add_argument("job_id")
    s.add_argument("state", choices=["open", "closed", "unknown"])
    s.add_argument("--how", required=True, help="what showed it, in a few plain words")
    sub.add_parser("list", help="jobs on the page that are not confirmed open")
    args = ap.parse_args(argv)

    if args.cmd == "set":
        save_check(args.job_id, args.state, args.how)
        print(f"{args.job_id}: {args.state} ({args.how.strip()[:80]})")
        return 0

    import render_page  # the page's own idea of which records are current
    today = date.today()
    live = latest_live(today)
    checks = load_checks()
    n = 0
    for rec in render_page.current_records(today.isoformat()):
        state, why = status(rec, today, live, checks, render_page.closing_date(rec.get("closes")))
        if state != "open":
            n += 1
            print(f"{state:7}  {rec.get('source')}:{rec.get('source_id')}  {rec.get('company')} - {rec.get('title')}  ({why})")
    if not n:
        print("Every job on the page is confirmed open.")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
