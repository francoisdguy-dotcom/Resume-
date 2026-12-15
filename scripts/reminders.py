#!/usr/bin/env python3
"""Which tests, interviews and deadlines need a phone alert right now.

    python3 scripts/reminders.py due            # print what is due, change nothing
    python3 scripts/reminders.py due --mark     # print, and record them as sent

An event gets two alerts at most: one the day before, one on the day. Each is
sent once - what has been sent is kept in applications/alerts_sent.json - so
running this three times a day never repeats itself.

"Today" is today in London, whatever clock the machine keeps.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracker as T  # noqa: E402

SENT_PATH = T.REPO_ROOT / "applications" / "alerts_sent.json"
KIND_WORD = {"test": "Test", "interview": "Interview", "deadline": "Deadline"}


def london_today() -> date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/London")).date()
    except Exception:
        return date.today()


def load_sent(path: Path = SENT_PATH) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(x) for x in data.get("sent", [])} if isinstance(data, dict) else set()
    except (OSError, json.JSONDecodeError):
        return set()


def save_sent(sent: set[str], path: Path = SENT_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sent": sorted(sent)}, indent=1) + "\n", encoding="utf-8")


def due(entries: dict[str, T.Entry], today: date, sent: set[str]) -> list[tuple[str, str]]:
    """(marker, alert text) for every alert not yet sent. Soonest first."""
    out: list[tuple[str, str]] = []
    for days, ev, entry in T.upcoming_events(entries, today=today, within_days=1):
        stage = "today" if days == 0 else "tomorrow"
        marker = f"{entry.id}|{ev.get('kind')}|{ev.get('when')}|{stage}"
        if marker in sent:
            continue
        when = str(ev.get("when") or "")
        clock = f" {when[11:16]}" if len(when) >= 16 else ""
        word = KIND_WORD.get(str(ev.get("kind")), "Date")
        company = (entry.company or "a company")[:60]
        text = f"{word} {stage}{clock}: {company}"
        detail = str(ev.get("detail") or "").strip()
        if detail:
            text += f" - {detail[:70]}"
        out.append((marker, text[:190]))
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="List the alerts that are due.")
    ap.add_argument("cmd", choices=["due"])
    ap.add_argument("--mark", action="store_true", help="record what is printed as sent")
    args = ap.parse_args(argv[1:])
    sent = load_sent()
    items = due(T.load(), london_today(), sent)
    for _, text in items:
        print(text)
    if not items:
        print("Nothing due.")
    if args.mark and items:
        save_sent(sent | {m for m, _ in items})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
