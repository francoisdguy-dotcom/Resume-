#!/usr/bin/env python3
"""Which ready packs still need their form filled on his Mac.

    python3 scripts/formfill/pending.py            # print one line per job, or "Nothing to fill."
    python3 scripts/formfill/pending.py --done ID  # record that ID was filled (or handed to him)
    python3 scripts/formfill/pending.py --page-ready ID [ID ...]  # also count these as ready:
        the job page says their pack is built ("tailored"), even if the tracker in git does not yet

A job is pending when the tracker says it is `tailored` (pack built), its folder has
answers.json and a pack with an https link, and it is not in jobs/filled.txt.
Run `git fetch origin claude/eager-lamport-c7cc24 && git merge --no-edit FETCH_HEAD` first.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRACKER = ROOT / "applications" / "tracker.json"
DONE = ROOT / "jobs" / "filled.txt"


def done_ids():
    if not DONE.exists():
        return set()
    return {line.strip() for line in DONE.read_text().splitlines() if line.strip()}


def pending(page_ready=()):
    out = []
    entries = json.loads(TRACKER.read_text()).get("entries", [])
    seen = done_ids()
    packs = {}
    for pj in (ROOT / "applications").glob("*/pack/pack.json"):
        try:
            data = json.loads(pj.read_text())
        except ValueError:
            continue
        packs[data.get("id")] = (pj.parent.parent, data.get("link", ""))
    for e in entries:
        ready = e.get("status") == "tailored" or e.get("id") in page_ready
        if not ready or e.get("id") in seen or e.get("id") not in packs:
            continue
        folder, link = packs[e["id"]]
        if not (folder / "answers.json").exists():
            continue
        if not link.startswith("https://"):
            continue
        out.append({"id": e["id"], "company": e.get("company", ""), "role": e.get("role", ""),
                    "folder": str(folder.relative_to(ROOT)), "link": link,
                    "country": "us" if "united states" in (e.get("location") or "").lower() else "uk"})
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--done":
        with DONE.open("a") as f:
            f.write(sys.argv[2].strip() + "\n")
        print("Recorded.")
        return 0
    page_ready = set(sys.argv[2:]) if len(sys.argv) > 1 and sys.argv[1] == "--page-ready" else set()
    jobs = pending(page_ready)
    if not jobs:
        print("Nothing to fill.")
        return 0
    for j in jobs:
        print(json.dumps(j))
    return 0


if __name__ == "__main__":
    sys.exit(main())
