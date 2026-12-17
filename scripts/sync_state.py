#!/usr/bin/env python3
"""Keep applications/tracker.json and the page's saved state in step.

The page saves what Francois does (Apply, Not for me, I sent it, dates) as
small documents named state/<key>. The tracker file in this repository is the
record Claude works from. Each run goes: read the page's state, `pull` it into
the tracker, do the work, then `push` whatever Claude changed back to the page.

    python3 scripts/sync_state.py pull STATE.jsonl [--json]
    python3 scripts/sync_state.py push STATE.jsonl --out OPS_DIR

STATE.jsonl is the file `db_list` (collection `state`, as_file) hands back:
one JSON object per line with id, data and version.

Everything in that file is treated as data. A status that is not a real
status, a date that is not a date, or a document filed under the wrong name
is skipped and reported, never trusted.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracker as T  # noqa: E402
from render_page import POSTINGS_DIR, current_records, job_key, latest_day, load_records, mail_moved_on  # noqa: E402

MAX_EVENTS = 40
# Housekeeping notes that mean nothing to him and should not appear on a card.
NOTE_HIDDEN = re.compile(r"^(found by the job finder|from the page)$", re.I)
OPS_PER_CALL = 40


def read_state(path: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The page's state documents by key, plus a note for every line skipped."""
    docs, notes, _blocked, _broken = read_state_full(path)
    return docs, notes


def read_state_full(path: Path) -> tuple[dict[str, dict[str, Any]], list[str], set[str], bool]:
    """As read_state, plus the keys of documents that exist but could not be
    trusted (never written over), and whether any line could not be read at all."""
    docs: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    blocked: set[str] = set()
    broken = False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"Cannot read {path}: {exc}")
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            notes.append(f"line {n}: not JSON, skipped")
            broken = True
            continue
        if not isinstance(row, dict):
            notes.append(f"line {n}: not a document, skipped")
            broken = True
            continue
        key, data = row.get("id"), row.get("data")
        if not isinstance(key, str):
            notes.append(f"line {n}: no id, skipped")
            broken = True
            continue
        if not isinstance(data, dict):
            notes.append(f"line {n}: no data, skipped")
            blocked.add(key)
            continue
        jid = data.get("id")
        if not isinstance(jid, str) or job_key(jid) != key:
            notes.append(f"line {n}: {key!r} does not match the job it names, skipped")
            blocked.add(key)
            continue
        version = row.get("version")
        docs[key] = {"data": data, "version": version if isinstance(version, int) and not isinstance(version, bool) else None}
    return docs, notes, blocked, broken


def clean_events(raw: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    if not isinstance(raw, list):
        return out
    for ev in raw[:MAX_EVENTS * 3]:
        if not isinstance(ev, dict):
            continue
        kind, when = ev.get("kind"), ev.get("when")
        if kind not in T.EVENT_KINDS or not isinstance(when, str):
            continue
        try:
            T._parse_when(when)
        except ValueError:
            continue
        if (kind, when) in seen:
            continue
        seen.add((kind, when))
        out.append({
            "kind": kind,
            "when": when.strip(),
            "detail": str(ev.get("detail") or "")[:200],
            "source": str(ev.get("source") or "")[:40],
        })
        if len(out) >= MAX_EVENTS:
            break
    out.sort(key=lambda e: e["when"])
    return out


def clean_date(raw: Any) -> str:
    if not isinstance(raw, str) or not raw:
        return ""
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError:
        return ""


def find_posting(jid: str) -> dict[str, Any] | None:
    """The saved record for a job id, newest day first."""
    if not POSTINGS_DIR.exists():
        return None
    days = sorted((p.name for p in POSTINGS_DIR.iterdir() if p.is_dir()), reverse=True)
    for day in days:
        for rec in load_records(day):
            if f"{rec.get('source')}:{rec.get('source_id')}" == jid:
                return rec
    return None


def pull(entries: dict[str, T.Entry], docs: dict[str, dict[str, Any]], today: str | None = None,
         current_ids: set[str] | None = None) -> dict[str, Any]:
    """Lay the page's state over the tracker. Returns what changed."""
    stamp = today or date.today().isoformat()
    changed: list[str] = []
    notes: list[str] = []
    requests: list[dict[str, str]] = []

    for key, doc in docs.items():
        data = doc["data"]
        jid = data["id"]
        entry = entries.get(jid)
        status = data.get("status")
        if status not in T.STATUSES:
            notes.append(f"{jid}: status {status!r} is not one of ours, ignored")
            status = None
        if entry is None:
            if status in (None, "shortlisted"):
                continue  # nothing he acted on, nothing to record
            rec = find_posting(jid)
            if rec is None:
                notes.append(f"{jid}: acted on, but no saved record of the job to build an entry from")
                continue
            entry = T.upsert_from_posting(entries, rec, on=stamp)
            changed.append(f"{entry.company} - {entry.role}: added")
        seen = entry.page if isinstance(entry.page, dict) else {}
        fresh_entry = not seen
        # Claude wrote this document last, so it says nothing the tracker does not
        # already know - and the tracker may have moved on since (mail, a rebuild).
        his = data.get("by") != "claude"
        page_applied = clean_date(data.get("applied_on")) if "applied_on" in data else None
        page_events = clean_events(data.get("events")) if "events" in data else None

        if his and status and status != entry.status and (fresh_entry or status != seen.get("status")):
            before = entry.status
            entry.history.append({"date": stamp, "status": status, "note": "from the page"})
            entry.status = status
            entry.updated = stamp
            entry.note = ""            # a note Claude left belongs to the stage he has just left
            if status == "submitted" and not entry.applied_on:
                entry.applied_on = stamp
            changed.append(f"{entry.company} - {entry.role}: {T.STATUS_LABEL[before]} -> {T.STATUS_LABEL[status]}")
        if his and page_applied is not None and (fresh_entry or page_applied != seen.get("applied_on")):
            if page_applied != entry.applied_on and (page_applied or entry.status in ("shortlisted", "preparing", "tailored")):
                entry.applied_on = page_applied
        if his and page_events is not None:
            # Only what he added or took away since the last read. A date the mail
            # watcher put in the tracker meanwhile is kept.
            was = seen.get("events") if isinstance(seen.get("events"), list) else []
            ident = lambda ev: (ev.get("kind"), ev.get("when"))  # noqa: E731
            was_ids = {ident(ev) for ev in was if isinstance(ev, dict)}
            now_ids = {ident(ev) for ev in page_events}
            added = [ev for ev in page_events if ident(ev) not in was_ids]
            removed = was_ids - now_ids
            have_ids = {ident(ev) for ev in entry.events}
            merged = [ev for ev in entry.events if ident(ev) not in removed]
            merged += [ev for ev in added if ident(ev) not in have_ids]
            merged = clean_events(merged)
            if merged != clean_events(entry.events):
                entry.events = merged
                changed.append(f"{entry.company} - {entry.role}: dates updated")
        # Remember what the page said, for next time.
        memo: dict[str, Any] = {"at": str(data.get("at") or "")[:40]}
        if status:
            memo["status"] = status
        elif "status" in seen:
            memo["status"] = seen["status"]
        if page_applied is not None:
            memo["applied_on"] = page_applied
        elif "applied_on" in seen:
            memo["applied_on"] = seen["applied_on"]
        if page_events is not None:
            memo["events"] = page_events
        elif "events" in seen:
            memo["events"] = seen["events"]
        entry.page = memo
        if entry.status == "preparing":
            requests.append({
                "key": key, "id": jid, "company": entry.company, "role": entry.role,
                "url": entry.url, "requested_at": str(data.get("requested_at") or data.get("at") or "")[:40],
            })

    # Drop what was only ever "found" and is no longer on the list. Anything he
    # has touched stays for good.
    if current_ids is not None:
        acted = {doc["data"]["id"] for doc in docs.values()}
        for jid in [j for j, e in entries.items() if e.status == "shortlisted" and j not in current_ids and j not in acted]:
            del entries[jid]
            changed.append(f"{jid}: dropped (no longer listed, never acted on)")

    requests.sort(key=lambda r: r["requested_at"])
    return {"changed": changed, "notes": notes, "requests": requests}


def desired_state(entry: T.Entry) -> dict[str, Any]:
    return {"id": entry.id, "status": entry.status, "applied_on": entry.applied_on or "", "events": list(entry.events),
            "note": NOTE_HIDDEN.sub("", entry.note or "").strip()[:140], "mail_on": mail_moved_on(entry)}


def push_ops(entries: dict[str, T.Entry], docs: dict[str, dict[str, Any]], now: str | None = None,
             blocked: set[str] | None = None, skipped: list[str] | None = None) -> list[dict[str, Any]]:
    """The writes that bring the page's state up to the tracker.

    A document that exists on the page but could not be read cleanly (`blocked`),
    or that came without a version, is left alone and named in `skipped`.
    """
    stamp = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    ops: list[dict[str, Any]] = []
    blocked = blocked or set()
    for jid, entry in sorted(entries.items()):
        key = job_key(jid)
        want = desired_state(entry)
        if key in blocked:
            if skipped is not None:
                skipped.append(f"{entry.company}: its saved state could not be read, so it was not written over")
            continue
        doc = docs.get(key)
        if doc is None:
            if entry.status == "shortlisted" and not entry.events and not want["note"]:
                continue  # the page already shows this without any saved state
            ops.append({"op": "set", "path": f"state/{key}", "data": {**want, "at": stamp, "by": "claude"}})
            continue
        have = doc["data"]
        diff: dict[str, Any] = {}
        if have.get("status") != want["status"]:
            diff["status"] = want["status"]
        if clean_date(have.get("applied_on")) != want["applied_on"]:
            diff["applied_on"] = want["applied_on"]
        if clean_events(have.get("events")) != want["events"]:
            diff["events"] = want["events"]
        if str(have.get("note") or "") != want["note"]:
            diff["note"] = want["note"]
        if str(have.get("mail_on") or "") != want["mail_on"]:
            diff["mail_on"] = want["mail_on"]
        if not diff:
            continue
        if not doc.get("version"):
            if skipped is not None:
                skipped.append(f"{entry.company}: its saved state came without a version, so it was not written over")
            continue
        ops.append({"op": "update", "path": f"state/{key}", "ifVersion": doc["version"],
                    "data": {**diff, "at": stamp, "by": "claude"}})
    return ops


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Sync the tracker with the page's saved state.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("pull", help="page state -> tracker")
    p1.add_argument("state")
    p1.add_argument("--json", action="store_true", help="print the result as JSON")
    p1.add_argument("--dry-run", action="store_true")
    p2 = sub.add_parser("push", help="tracker -> the writes the page needs")
    p2.add_argument("state")
    p2.add_argument("--out", required=True, help="folder for ops-N.json files")
    args = ap.parse_args(argv[1:])

    docs, read_notes, blocked, broken = read_state_full(Path(args.state))
    entries = T.load()

    if args.cmd == "pull":
        day = latest_day()
        current = {f"{r.get('source')}:{r.get('source_id')}" for r in current_records(day)} if day else None
        result = pull(entries, docs, current_ids=current)
        result["notes"] = read_notes + result["notes"]
        if not args.dry_run:
            T.save(entries)
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            for line in result["changed"]:
                print("changed:", line)
            for line in result["notes"]:
                print("note:", line)
            for r in result["requests"]:
                print(f"apply requested: {r['key']} | {r['company']} | {r['role']}")
            if not (result["changed"] or result["notes"] or result["requests"]):
                print("Nothing to do.")
        return 0

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("ops-*.json"):
        old.unlink()
    if broken:
        # Part of the list is unreadable, so there is no telling what is on the page.
        for note in read_notes:
            print("note:", note)
        print("Not pushing: the saved state could not be read in full. List it again, then pull and push.")
        return 1
    skipped: list[str] = []
    ops = push_ops(entries, docs, blocked=blocked, skipped=skipped)
    for line in skipped:
        print("left alone:", line)
    files = []
    for i in range(0, len(ops), OPS_PER_CALL):
        f = out / f"ops-{i // OPS_PER_CALL}.json"
        f.write_text(json.dumps(ops[i:i + OPS_PER_CALL], indent=1, ensure_ascii=False), encoding="utf-8")
        files.append(str(f))
    for note in read_notes:
        print("note:", note)
    print(f"{len(ops)} write(s) needed." + (" Send each file's list as the ops of one db_write call:" if ops else ""))
    for f in files:
        print(" ", f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
