#!/usr/bin/env python3
"""Which ready packs still need their form filled on his Mac.

    python3 scripts/formfill/pending.py            # print one line per job, or "Nothing to fill."
    python3 scripts/formfill/pending.py --done ID  # record that ID was filled (or handed to him)
    python3 scripts/formfill/pending.py --page-ready ID [ID ...]  # also count these as ready:
        the job page says their pack is built ("tailored"), even if the tracker in git does not yet

A job is pending when the tracker says it is `tailored` (pack built), its folder has
answers.json and a pack with an https link, and it is not in jobs/filled.txt.

jobs/filled.txt stays on his Mac (not in git). To have a job filled again, the cloud adds
`"<id>": "<UTC time>"` to jobs/refill.json (in git): a request newer than the job's line in
filled.txt makes it pending again. Lines in filled.txt are "<id>" or "<id><TAB><UTC time>";
a line with no time counts as older than any request.
A request can instead be "pack:<built_at>" (the pack's built_at from pack.json): then only a fill
of that pack or a newer one settles it. --done writes "<id><TAB><time><TAB>pack=<built_at>" from
the pack on this Mac's disk, so a fill that ran on an older copy of the pack does not count.

jobs/fill_first.json (in git) is an optional list of job ids to fill before the rest, in that
order (e.g. one that closes tomorrow). The others keep the tracker's order.
Run `git fetch origin claude/eager-lamport-c7cc24 && git merge --no-edit FETCH_HEAD` first.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRACKER = ROOT / "applications" / "tracker.json"
DONE = ROOT / "jobs" / "filled.txt"
REFILL = ROOT / "jobs" / "refill.json"
FIRST = ROOT / "jobs" / "fill_first.json"


def done_records():
    """{job id: (time it was filled, pack built_at it was filled from)}; "" when a line lacks one.
    The latest line for a job wins."""
    out = {}
    if not DONE.exists():
        return out
    for line in DONE.read_text().splitlines():
        parts = [x.strip() for x in line.strip().split("\t")]
        if not parts[0]:
            continue
        when = parts[1] if len(parts) > 1 else ""
        built = next((x[5:] for x in parts[2:] if x.startswith("pack=")), "")
        out[parts[0]] = (when, built)
    return out


def done_times():
    return {k: v[0] for k, v in done_records().items()}


def done_ids():
    return set(done_times())


def refill_requests():
    try:
        data = json.loads(REFILL.read_text())
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str) and v} \
        if isinstance(data, dict) else {}


def fill_first():
    try:
        data = json.loads(FIRST.read_text())
    except (OSError, ValueError):
        return []
    return [i for i in data if isinstance(i, str)] if isinstance(data, list) else []


def _is_done(job_id, done, refill):
    if job_id not in done:
        return False
    when, built = done[job_id] if isinstance(done[job_id], tuple) else (done[job_id], "")
    asked = refill.get(job_id)
    if not asked:
        return True
    if asked.startswith("pack:"):
        return bool(built) and built >= asked[5:]
    return when > asked


def _local_built_at(job_id):
    for pj in (ROOT / "applications").glob("*/pack/pack.json"):
        try:
            data = json.loads(pj.read_text())
        except ValueError:
            continue
        if data.get("id") == job_id:
            return str(data.get("built_at") or "")
    return ""


def pending(page_ready=()):
    out = []
    entries = json.loads(TRACKER.read_text()).get("entries", [])
    done, refill = done_records(), refill_requests()
    packs = {}
    for pj in (ROOT / "applications").glob("*/pack/pack.json"):
        try:
            data = json.loads(pj.read_text())
        except ValueError:
            continue
        packs[data.get("id")] = (pj.parent.parent, data.get("link", ""))
    for e in entries:
        ready = e.get("status") == "tailored" or e.get("id") in page_ready
        if not ready or _is_done(e.get("id"), done, refill) or e.get("id") not in packs:
            continue
        folder, link = packs[e["id"]]
        if not (folder / "answers.json").exists():
            continue
        if not link.startswith("https://"):
            continue
        out.append({"id": e["id"], "company": e.get("company", ""), "role": e.get("role", ""),
                    "folder": str(folder.relative_to(ROOT)), "link": link,
                    "country": "us" if "united states" in (e.get("location") or "").lower() else "uk"})
    first = fill_first()
    rank = lambda j: first.index(j["id"]) if j["id"] in first else len(first)
    return sorted(out, key=rank)  # stable: the rest keep the tracker's order


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--done":
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with DONE.open("a") as f:
            job_id = sys.argv[2].strip()
            built = _local_built_at(job_id)
            f.write(job_id + "\t" + stamp + ("\tpack=" + built if built else "") + "\n")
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
