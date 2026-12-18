r"""Build the page Francois uses: jobs to do, applications in progress, done.

    python3 scripts/render_page.py                 latest day with saved postings
    python3 scripts/render_page.py 2026-12-15
    python3 scripts/render_page.py --out page.html

The page is one self-contained HTML file: scripts/page/template.html with the
stylesheet, the script and today's jobs put inside it. The jobs are baked in
here; what he DOES with each one (apply, sent, interview) is kept by the page
in its own saved data and laid over the top, so republishing every morning
never resets anything he has done.

Nothing is invented. Every word on a card comes from the saved posting record
or the tracker. Postings are untrusted text: they are written into the page as
JSON data and shown as plain text, never as markup.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import openness  # noqa: E402
import tracker as tracker_mod  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PAGE_DIR = Path(__file__).resolve().parent / "page"
POSTINGS_DIR = REPO_ROOT / "jobs" / "postings"
DIGEST_DIR = REPO_ROOT / "jobs" / "digests"
SETTINGS_PATH = REPO_ROOT / "jobs" / "page.json"

# Fact-bank prefix at the head of an evidence line, e.g. "M2/M4/M5 - ".
EVIDENCE_PREFIX = re.compile(r"^([A-Z]\d+(?:/[A-Z]?\d+)*)\s*[-–]\s*")

# What each scorer signal means, in two or three words he would use himself.
SIGNAL_WORDS = {
    "repe_reib": "REPE / REIB",
    "investment_transactions": "investment",
    "research_strategy": "research",
    "quantitative_research": "quant research",
    "asset_and_development": "asset management",
    "valuation_agency": "valuation and surveying",
    "construction_development": "development finance",
    "development_underwriting": "development underwriting",
    "enforcement_workout": "workouts",
    "lending": "lending",
    "credit_analysis": "credit",
    "real_estate": "real estate",
}


def plain(evidence: str) -> tuple[str, str]:
    """Split "M2/M4/M5 - construction lending" into the codes and the English."""
    m = EVIDENCE_PREFIX.match(evidence)
    if not m:
        return "", evidence
    return m.group(1), evidence[m.end():]


def mail_moved_on(entry: Any) -> str:
    """The day his email moved this entry to the stage it is at now, or "" if it was not his email."""
    for step in reversed(getattr(entry, "history", None) or []):
        if not isinstance(step, dict) or step.get("status") != entry.status:
            continue
        if str(step.get("note") or "").startswith("mail:"):
            return (str(step.get("date") or "")[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(step.get("date") or "")[:10]) else "")
        return ""
    return ""


def job_key(job_id: str) -> str:
    """A short, path-safe name for a job, the same every time for the same id.

    Record ids come from job boards and can hold any character; the page's
    saved data only accepts a narrow set. A hash is safe whatever the id is.
    """
    return hashlib.sha1(job_id.encode("utf-8")).hexdigest()[:16]


def _posted_days(posted: str | None, today: date) -> int | None:
    if not posted or not isinstance(posted, str):
        return None
    try:
        when = datetime.fromisoformat(posted.replace("Z", "+00:00")).date()
    except ValueError:
        return None
    return (today - when).days


def freshness(posted: str | None, today: date | None = None) -> str:
    days = _posted_days(posted, today or date.today())
    if days is None:
        return ""
    if days <= 0:
        return "Posted today"
    if days == 1:
        return "Posted yesterday"
    if days < 14:
        return f"Posted {days} days ago"
    if days < 60:
        return f"Posted {days // 7} weeks ago"
    months = days // 30
    return f"Posted {months} month{'s' if months > 1 else ''} ago"


def closing_date(closes: Any) -> date | None:
    """The day applications close, when the posting gave one that can be read."""
    if not isinstance(closes, str) or len(closes) < 10:
        return None
    try:
        return date.fromisoformat(closes[:10])
    except ValueError:
        return None


def deadline_label(closes: Any, today: date | None = None) -> str:
    """'Apply by 24 Dec' for a closing date today or later; '' otherwise."""
    day = closing_date(closes)
    today = today or date.today()
    if day is None or day < today:
        return ""
    if day == today:
        return "Closes today"
    label = f"Apply by {day.day} {day.strftime('%b')}"
    return label if day.year == today.year or (day - today).days < 300 else f"{label} {day.year}"


def staleness_flag(posted: str | None, today: date | None = None) -> bool:
    """True when a posting is old enough that it may already be filled."""
    days = _posted_days(posted, today or date.today())
    return days is not None and days > 90


def place_of(rec: dict[str, Any]) -> str:
    """City first, country second. The region in between is noise on a phone."""
    city = (rec.get("city") or "").strip()
    country = (rec.get("country") or "").strip()
    short = {"United Kingdom": "UK", "United States": "US"}.get(country, country)
    bits = [b for b in (city, short) if b]
    return ", ".join(bits)


_US = re.compile(r"(,\s*(US|USA|U\.S\.)\s*$)|United States|\bUSA\b", re.I)


def country_of(place: str, country: str = "") -> str:
    """'us' for American jobs, 'uk' for everything else: the page shows them apart."""
    if country.strip() == "United States" or _US.search(place or ""):
        return "us"
    return "uk"


def why_of(rec: dict[str, Any]) -> str:
    """One short line on what the job is. A line written by the judgement pass wins."""
    written = rec.get("why")
    if isinstance(written, str) and written.strip():
        return written.strip()[:140]
    signals = rec.get("assessment", {}).get("signals", []) or []
    words: list[str] = []
    for name in SIGNAL_WORDS:  # in priority order
        if name in signals and SIGNAL_WORDS[name] not in words:
            words.append(SIGNAL_WORDS[name])
    if not words:
        return ""
    line = ", ".join(words[:3])
    return line[0].upper() + line[1:]


def short_reason(reason: str) -> str:
    """The held-back reason, cut to what fits on a chip."""
    reason = (reason or "").strip()
    if not reason:
        return "Held back"
    swaps = [
        (r"^Nothing in it names real estate.*", "Not real estate"),
        (r"^Not real estate or a finance area.*", "Not your field"),
        (r"^Requires RICS chartered status.*", "Needs a chartered surveyor"),
        (r"^Requires CFA.*", "Needs CFA"),
        (r"^Requires Argus/CoStar.*", "Needs Argus or CoStar"),
        (r"^Requires a qualified accountant.*", "Needs a qualified accountant"),
        (r"^Open only to MBA candidates.*", "MBA students only"),
        (r"^Only for students who graduate in 2028.*", "Only for 2028 graduates"),
        (r"^States ~(\d+)\+ years' experience.*", r"Wants \1+ years' experience"),
        (r"^Title implies seniority.*", "Too senior"),
        (r"^Title names no role in his field.*", "Title is not in your field"),
        (r"^Scored ([\d.]+), below.*", r"Weak match (\1)"),
        (r"^Reads as a different job.*", "A different kind of job"),
        (r"^Outside his field.*", "Outside your field"),
        (r"^Building or quantity surveying.*", "Wants a Building Surveying degree"),
    ]
    first = reason.split(";")[0].strip()
    for pattern, repl in swaps:
        if re.match(pattern, first):
            return re.sub(pattern, repl, first)[:90]
    return first[:90]


def latest_day() -> str | None:
    if not POSTINGS_DIR.exists():
        return None
    days = sorted(p.name for p in POSTINGS_DIR.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name))
    return days[-1] if days else None


def load_records(day: str) -> list[dict[str, Any]]:
    folder = POSTINGS_DIR / day
    out: list[dict[str, Any]] = []
    if not folder.exists():
        return out
    for f in sorted(folder.glob("*.json")):
        if f.name.startswith("_"):
            continue
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # one unreadable record must not take the page down
        if isinstance(rec, dict) and rec.get("source") and rec.get("source_id"):
            out.append(rec)
    return out


# A job he has not acted on stays on the page after the day it was found. The
# finder only reports a posting once, so without this a quiet day would empty
# the page and take yesterday's untouched jobs with it.
CARRY_DAYS = 21        # a job that passed stays on To do this long
CARRY_HELD_DAYS = 7    # a held-back one, a week


def current_records(day: str) -> list[dict[str, Any]]:
    """The records the page shows on `day`: that day's, plus earlier ones still
    worth showing. A job found on several days is taken from the newest."""
    try:
        end = date.fromisoformat(day)
    except ValueError:
        return load_records(day)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    if not POSTINGS_DIR.exists():
        return out
    days = sorted((p.name for p in POSTINGS_DIR.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)), reverse=True)
    for name in days:
        try:
            age = (end - date.fromisoformat(name)).days
        except ValueError:
            continue
        if age < 0 or age > CARRY_DAYS:
            continue
        for rec in load_records(name):
            jid = f"{rec.get('source')}:{rec.get('source_id')}"
            if jid in seen:
                continue
            held = (rec.get("assessment") or {}).get("verdict", "shortlist") != "shortlist"
            if age > 0 and held and age > CARRY_HELD_DAYS:
                continue
            seen.add(jid)
            out.append(rec)
    return out


def load_settings() -> dict[str, Any]:
    """Things the page needs that are not jobs: the Apply task id, mail on or off."""
    if SETTINGS_PATH.exists():
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def build_data(day: str, entries: dict[str, Any] | None = None, today: date | None = None,
               settings: dict[str, Any] | None = None, live: Any = None,
               checks: dict[str, Any] | None = None) -> dict[str, Any]:
    """Everything the page is given, as plain data."""
    today = today or date.today()
    entries = tracker_mod.load() if entries is None else entries
    settings = load_settings() if settings is None else settings
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()

    live = openness.latest_live(today) if live is None else live
    checks = openness.load_checks() if checks is None else checks
    for rec in current_records(day):
        a = rec.get("assessment", {}) or {}
        jid = f"{rec.get('source')}:{rec.get('source_id')}"
        if jid in seen:
            continue
        seen.add(jid)
        entry = entries.get(jid)
        closed_on = closing_date(rec.get("closes"))
        if closed_on is not None and closed_on < today and (entry is None or entry.status == "shortlisted"):
            continue                      # applications have closed and he had not started on it
        untouched = entry is None or entry.status == "shortlisted"
        open_state, open_why = openness.status(rec, today, live, checks, closed_on)
        if open_state == "closed" and untouched:
            continue                      # no longer open to apply, and he had not started on it
        held = a.get("verdict", "shortlist") != "shortlist"
        if held:
            tier = "held"                 # does not fit what he is looking for
        elif open_state == "unknown" and untouched:
            tier = "notopen"              # fits, but nothing confirms it is open: no Apply button yet
        else:
            tier = "main"
        try:
            score = round(float(a.get("score", 0)), 1)
        except (TypeError, ValueError):
            score = 0.0
        jobs.append({
            "key": job_key(jid),
            "id": jid,
            "role": str(rec.get("title") or "Untitled role")[:200],
            "company": str(rec.get("company") or "")[:120],
            "place": place_of(rec)[:120],
            "country": country_of(place_of(rec), str(rec.get("country") or "")),
            "url": str(rec.get("url") or ""),
            "why": why_of(rec),
            "tier": tier,
            "held_reason": (open_why if tier == "notopen" else
                            short_reason(a.get("flag_reason", "")) if held else "")[:90],
            "score": score,
            "fresh": deadline_label(rec.get("closes"), today) or freshness(rec.get("posted"), today),
            "closes": closed_on.isoformat() if closed_on else "",
            "stale": staleness_flag(rec.get("posted"), today),
            "status": entry.status if entry else "shortlisted",
            "events": list(entry.events) if entry else [],
            "applied_on": entry.applied_on if entry else "",
            "note": (entry.note if entry else "")[:140],
            "mail_on": mail_moved_on(entry) if entry else "",
        })

    # Anything he has acted on stays on the page after it drops off the daily list.
    for jid, entry in entries.items():
        if jid in seen or entry.status == "shortlisted":
            continue
        seen.add(jid)
        jobs.append({
            "key": job_key(jid),
            "id": jid,
            "role": entry.role[:200] or "Untitled role",
            "company": entry.company[:120],
            "place": entry.location[:120],
            "country": country_of(entry.location),
            "url": entry.url,
            "why": "",
            "tier": "main",
            "held_reason": "",
            "score": None,
            "fresh": "",
            "closes": "",
            "stale": False,
            "status": entry.status,
            "events": list(entry.events),
            "applied_on": entry.applied_on,
            "note": entry.note[:140],
            "mail_on": mail_moved_on(entry),
        })

    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Europe/London"))
    except Exception:
        now = datetime.now()
    stamp = now.strftime("%-d %b, %H:%M")
    return {
        "day": day,
        "generated": stamp,
        "apply_trigger": str(settings.get("apply_trigger") or ""),
        "mail": "on" if settings.get("mail") == "on" else "off",
        "jobs": jobs,
    }


def embed_json(data: dict[str, Any]) -> str:
    """JSON that is safe inside a <script> element, whatever a posting contains."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
                .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def render_data(data: dict[str, Any]) -> str:
    """The page, with `data` baked in."""
    template = (PAGE_DIR / "template.html").read_text(encoding="utf-8")
    css = (PAGE_DIR / "app.css").read_text(encoding="utf-8")
    js = (PAGE_DIR / "app.js").read_text(encoding="utf-8")
    if "</script" in js.lower() or "</style" in css.lower():
        raise SystemExit("app.js or app.css contains a closing tag and cannot be inlined safely")
    # Placeholders are replaced once each, data last, so nothing inside a
    # posting can be mistaken for a placeholder.
    page = template.replace("/*__CSS__*/", css, 1).replace("/*__JS__*/", js, 1)
    head, sep, tail = page.partition("/*__DATA__*/")
    if not sep:
        raise SystemExit("template.html has no data placeholder")
    return head + embed_json(data) + tail


def render(day: str, **kwargs: Any) -> str:
    return render_data(build_data(day, **kwargs))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Build the job search page.")
    ap.add_argument("day", nargs="?", default=None, help="YYYY-MM-DD (default: latest saved day)")
    ap.add_argument("--out", type=Path, default=None, help="where to write the page")
    ap.add_argument("--data", type=Path, default=None, help="(tests) bake this JSON file in instead of today's jobs")
    args = ap.parse_args(argv[1:])
    if args.data is not None:
        if args.out is None:
            print("--data needs --out", file=sys.stderr)
            return 1
        args.out.write_text(render_data(json.loads(args.data.read_text(encoding="utf-8"))), encoding="utf-8")
        return 0
    day = args.day or latest_day()
    if not day:
        print("No saved postings yet. Run scripts/find_jobs.py first.", file=sys.stderr)
        return 1
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        print(f"{day!r} is not a date like 2026-12-15.", file=sys.stderr)
        return 1
    out = args.out or (DIGEST_DIR / f"{day}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(day), encoding="utf-8")
    data = build_data(day)
    main_n = sum(1 for j in data["jobs"] if j["tier"] == "main" and j["status"] == "shortlisted")
    held_n = sum(1 for j in data["jobs"] if j["tier"] == "held" and j["status"] == "shortlisted")
    notopen_n = sum(1 for j in data["jobs"] if j["tier"] == "notopen" and j["status"] == "shortlisted")
    print(f"{out}  ({main_n} to do, {held_n} held back, {notopen_n} not open yet, {len(data['jobs'])} in all)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
