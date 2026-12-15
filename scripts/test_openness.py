#!/usr/bin/env python3
"""Offline checks for openness.py: only jobs confirmed open reach To do.

    python3 scripts/test_openness.py
"""
import json
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import openness as OP  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="openness-"))
OP.LIVE_DIR = TMP / "live"
OP.CHECKS_PATH = TMP / "open_checks.json"
TODAY = date(2026, 12, 15)
checks_run = 0
failures = []


def check(name, ok, detail=""):
    global checks_run
    checks_run += 1
    if not ok:
        failures.append(f"{name} {detail}".strip())


def rec(source, source_id, fetched="2026-12-01T10:00:00+00:00"):
    return {"source": source, "source_id": source_id, "fetched_at": fetched}


def P(source, source_id):
    return SimpleNamespace(source=source, source_id=source_id)


NONE = (None, set(), {})

# Links he pasted in are never assumed open.
check("pasted link: not open yet", OP.status(rec("trackr_paste", "x:y", "2026-12-15T09:00:00+00:00"), TODAY, NONE, {})[0] == "unknown")

# A passed closing date closes anything, whatever else says open.
check("closing date passed: closed", OP.status(rec("greenhouse", "a:1", "2026-12-15T09:00:00+00:00"), TODAY, NONE, {}, date(2026, 12, 14))[0] == "closed")

# The live list.
OP.record_live("2026-12-15", [P("greenhouse", "acme:1"), P("greenhouse", "acme:2"), P("workable_search", "w1"), P("smartrecruiters", "sr:9")])
OP.record_live("2026-12-15", [P("greenhouse", "acme:3")])   # a second run the same day adds
live = OP.latest_live(TODAY)
check("live list kept across two runs", {"greenhouse:acme:1", "greenhouse:acme:3"} <= live[1], str(live[1]))
check("board count kept", live[2].get("greenhouse:acme") == 2, str(live[2]))
check("seen on the board: open", OP.status(rec("greenhouse", "acme:1"), TODAY, live, {})[0] == "open")
check("gone from a board read fine: closed", OP.status(rec("greenhouse", "acme:7"), TODAY, live, {})[0] == "closed")
check("board not read at all, old record: not open yet", OP.status(rec("greenhouse", "other:7"), TODAY, live, {})[0] == "unknown")
check("board not read, found yesterday: open", OP.status(rec("greenhouse", "other:7", "2026-12-14T08:00:00+00:00"), TODAY, live, {})[0] == "open")
check("capped board, missing: not proof of closed", OP.status(rec("smartrecruiters", "sr:10"), TODAY, live, {})[0] == "unknown")
check("capped board, seen: open", OP.status(rec("smartrecruiters", "sr:9"), TODAY, live, {})[0] == "open")
check("search hit seen: open", OP.status(rec("workable_search", "w1"), TODAY, live, {})[0] == "open")
check("search hit missing: not open yet", OP.status(rec("workable_search", "w2"), TODAY, live, {})[0] == "unknown")
stale = OP.latest_live(date(2026, 12, 30))
check("a live list over a week old is ignored", stale[0] is None)

# Job boards.
check("board listing read today: open", OP.status(rec("board:targetjobs", "u1", "2026-12-15T07:00:00+00:00"), TODAY, NONE, {})[0] == "open")
check("board listing, old, closes ahead: open", OP.status(rec("board:targetjobs", "u1"), TODAY, NONE, {}, date(2027, 1, 10))[0] == "open")
check("board listing, old, no date: not open yet", OP.status(rec("board:targetjobs", "u1"), TODAY, NONE, {})[0] == "unknown")

# Recorded checks.
now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
OP.save_check("trackr_paste:x:y", "open", "Apply button live on their page", now=now)
OP.save_check("greenhouse:acme:1", "closed", "Page says applications closed", now=now)
checks = OP.load_checks()
check("checked open: open", OP.status(rec("trackr_paste", "x:y"), TODAY, NONE, checks) == ("open", "Apply button live on their page"))
check("checked closed beats the board", OP.status(rec("greenhouse", "acme:1"), TODAY, live, checks)[0] == "closed")
check("a check over a week old no longer counts", OP.status(rec("trackr_paste", "x:y"), date(2026, 12, 23), NONE, checks)[0] == "unknown")
OP.save_check("trackr_paste:q:r", "unknown", "No live posting found", now=now)
check("checked unknown shows what the check found", OP.status(rec("trackr_paste", "q:r"), TODAY, NONE, OP.load_checks()) == ("unknown", "No live posting found"))
try:
    OP.save_check("a:b", "maybe", "x")
    check("bad state refused", False)
except ValueError:
    check("bad state refused", True)
check("checks file is valid JSON", isinstance(json.loads(OP.CHECKS_PATH.read_text()), dict))

if failures:
    print(f"FAILED ({len(failures)} of {checks_run}):")
    for f in failures:
        print("  - " + f)
    sys.exit(1)
print(f"{checks_run} checks. All checks passed.")
