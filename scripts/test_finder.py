#!/usr/bin/env python3
"""Tests for the finder's day-to-day behaviour. Nothing here touches the network.

    python3 scripts/test_finder.py

The sources are replaced by made-up postings from made-up companies, and every
file is written to a temporary folder.

What this guards: on 15 Dec 2026 the search ran twice in one day. The second run
saw every posting as "already seen", saved an empty list for the day, and the
page would have shown nothing. A repeat run must only ever add, and a job he has
not acted on must stay on the page on the days that follow.
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import find_jobs as FJ  # noqa: E402
import render_page as RP  # noqa: E402
from jobsources.posting import Posting  # noqa: E402

failures: list[str] = []
count = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    global count
    count += 1
    if not cond:
        failures.append(f"{name}  [{str(detail)[:300]}]" if detail != "" else name)


GOOD = ("Graduate analyst in our real estate private equity team in London. You will underwrite acquisitions, "
        "build cash flow models in Excel, and support debt financing and asset management across a commercial "
        "property portfolio. Graduate scheme starting September 2027. Real estate investment, valuation, lending.")


def posting(n: int, title: str = "Graduate Analyst, Real Estate Investment", desc: str = GOOD) -> Posting:
    return Posting(source="fixture", source_id=f"job-{n}", title=title, company=f"Fixture Capital {n} (test only)",
                   url=f"https://example.invalid/jobs/{n}", description=desc, city="London", country="United Kingdom",
                   posted=date.today().isoformat())


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="finder-"))
    FJ.POSTINGS_DIR = tmp / "postings"
    FJ.SEEN_PATH = tmp / "seen.jsonl"
    FJ.DIGEST_DIR = tmp / "digests"
    RP.POSTINGS_DIR = FJ.POSTINGS_DIR
    import openness as OP
    OP.LIVE_DIR = tmp / "live"            # a test must never write the real live list
    OP.CHECKS_PATH = tmp / "open_checks.json"
    config = FJ.load_config()
    args = SimpleNamespace(min_score=0, limit=0, include_seen=False, dry_run=False)
    today = date.today().isoformat()
    day_dir = FJ.POSTINGS_DIR / today
    feed: list[Posting] = []
    FJ.collect = lambda config, sources, verbose=False: (list(feed), [])  # type: ignore[assignment]

    def records() -> list[str]:
        return sorted(f"{r['source']}:{r['source_id']}" for r in RP.load_records(today))

    def seen_lines() -> int:
        return len(FJ.SEEN_PATH.read_text().splitlines()) if FJ.SEEN_PATH.exists() else 0

    # ---- first run of the day
    feed[:] = [posting(1), posting(2)]
    check("run 1 succeeds", FJ.run(config, {"fixture"}, args) == 0)
    first = records()
    check("run 1 saves both jobs", first == ["fixture:job-1", "fixture:job-2"], first)
    check("run 1 records what it saw", seen_lines() == 2)

    # A line written on a record after reading it.
    rec_file = next(p for p in day_dir.glob("*.json") if "job-1" in p.name)
    rec = json.loads(rec_file.read_text())
    rec["why"] = "Buys and funds commercial property. London."
    rec_file.write_text(json.dumps(rec))

    # ---- the same day, the sources hand back the same postings
    check("run 2 succeeds", FJ.run(config, {"fixture"}, args) == 0)
    check("a second run the same day keeps the day's jobs", records() == first, records())
    check("a second run does not list anything twice in seen", seen_lines() == 2, seen_lines())
    check("the plain-words line on a record survives a re-run", json.loads(rec_file.read_text()).get("why") == "Buys and funds commercial property. London.")

    # ---- the same day, the sources are throttled and hand back nothing
    feed[:] = []
    check("run 3 succeeds", FJ.run(config, {"fixture"}, args) == 0)
    check("a throttled re-run cannot empty the day", records() == first, records())

    # ---- the same day, the corpus file is gone (it is not committed), sources still empty
    (day_dir / "_assessed.jsonl").unlink()
    check("run 4 succeeds", FJ.run(config, {"fixture"}, args) == 0)
    check("a re-run with no corpus rebuilds the day from its records", records() == first, records())

    # ---- the same day, one more posting appears
    feed[:] = [posting(3)]
    FJ.run(config, {"fixture"}, args)
    check("a later run the same day adds to the list", records() == first + ["fixture:job-3"], records())
    check("seen grows by the new one only", seen_lines() == 3, seen_lines())

    # ---- a posting reported on an earlier day is not news
    lines = [json.loads(x) for x in FJ.SEEN_PATH.read_text().splitlines()]
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    old_dir = FJ.POSTINGS_DIR / yesterday
    day_dir.rename(old_dir)
    for row in lines:
        row["first_seen"] = yesterday + "T07:12:00+00:00"
    FJ.SEEN_PATH.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    feed[:] = [posting(1), posting(2), posting(3)]
    FJ.run(config, {"fixture"}, args)
    check("the next day, nothing already reported is reported again", records() == [], records())

    # ---- ...but the page still shows what he has not acted on
    data = RP.build_data(today, entries={}, settings={})
    ids = sorted(j["id"] for j in data["jobs"])
    check("a quiet day does not empty the page", ids == ["fixture:job-1", "fixture:job-2", "fixture:job-3"], ids)
    check("the carried job keeps its plain-words line", any(j["why"] == "Buys and funds commercial property. London." for j in data["jobs"]))

    # ---- and only for so long
    found = date.today() - timedelta(days=1)
    far = (found + timedelta(days=RP.CARRY_DAYS)).isoformat()
    too_far = (found + timedelta(days=RP.CARRY_DAYS + 1)).isoformat()
    check("a job stays listed through the carry window", len(RP.current_records(far)) == 3)
    check("a job drops off once the window has passed", RP.current_records(too_far) == [])
    held_file = next(p for p in old_dir.glob("*.json") if "job-2" in p.name)
    held = json.loads(held_file.read_text())
    held["assessment"]["verdict"] = "flagged"
    held_file.write_text(json.dumps(held))
    week = (found + timedelta(days=RP.CARRY_HELD_DAYS + 1)).isoformat()
    left = sorted(f"{r['source']}:{r['source_id']}" for r in RP.current_records(week))
    check("a held-back job leaves sooner than one that passed", left == ["fixture:job-1", "fixture:job-3"], left)
    check("a newer record of the same job wins", len({f"{r['source']}:{r['source_id']}" for r in RP.current_records(today)}) == len(RP.current_records(today)))
    check("a day that is not a date is ignored", RP.current_records("not-a-day") == [])

    if failures:
        print(f"\nFAILED ({len(failures)} of {count}):")
        for f in failures:
            print("  -", f)
        return 1
    print(f"{count} checks. All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
