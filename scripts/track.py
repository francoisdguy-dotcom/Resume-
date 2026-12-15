r"""Command line for the application tracker.

    python3 scripts/track.py list
    python3 scripts/track.py list --open          only what is still live
    python3 scripts/track.py set <id|company> submitted
    python3 scripts/track.py set <id|company> rejected --note "no reason given"
    python3 scripts/track.py chase                what is owed a follow-up
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracker as T  # noqa: E402

LIVE = ("shortlisted", "tailored", "submitted", "acknowledged", "interview")


def resolve(entries: dict[str, T.Entry], needle: str) -> list[T.Entry]:
    if needle in entries:
        return [entries[needle]]
    low = needle.lower()
    return [e for e in entries.values() if low in e.company.lower() or low in e.role.lower()]


def cmd_list(args: argparse.Namespace) -> int:
    entries = T.load()
    rows = [e for e in entries.values() if not args.open_only or e.status in LIVE]
    if not rows:
        print("Nothing tracked yet." if not entries else "Nothing still open.")
        return 0
    rows.sort(key=lambda e: (T.STATUSES.index(e.status) if e.status in T.STATUSES else 99, e.company.lower()))
    width = max(len(T.STATUS_LABEL.get(e.status, e.status)) for e in rows)
    for e in rows:
        label = T.STATUS_LABEL.get(e.status, e.status)
        due = T.needs_chase(e)
        tail = f"   [chase: {due + T.CHASE_AFTER_DAYS}d no reply]" if due else ""
        print(f"  {label:<{width}}  {e.company} - {e.role}{tail}")
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    entries = T.load()
    found = resolve(entries, args.which)
    if not found:
        print(f"Nothing tracked matching {args.which!r}.", file=sys.stderr)
        return 1
    if len(found) > 1:
        print(f"{args.which!r} matches more than one - be specific:", file=sys.stderr)
        for e in found:
            print(f"  {e.company} - {e.role}   ({e.id})", file=sys.stderr)
        return 1
    entry = found[0]
    if args.status not in T.STATUSES:
        print(f"Unknown status {args.status!r}. One of: {', '.join(T.STATUSES)}", file=sys.stderr)
        return 1
    was = entry.status
    entry.touch(args.status, note=args.note or "", on=args.on)
    T.save(entries)
    print(f"{entry.company} - {entry.role}")
    print(f"  {T.STATUS_LABEL.get(was, was)} -> {T.STATUS_LABEL.get(args.status, args.status)}")
    return 0


def cmd_chase(args: argparse.Namespace) -> int:
    entries = T.load()
    due = [(T.needs_chase(e), e) for e in entries.values()]
    due = sorted(((d, e) for d, e in due if d), reverse=True, key=lambda p: p[0])
    if not due:
        print("Nothing overdue a chase.")
        return 0
    for days, e in due:
        total = days + T.CHASE_AFTER_DAYS
        print(f"  {total:>3}d  {e.company} - {e.role}   (sent {e.applied_on})")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Track what has been applied to.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="show everything tracked")
    p_list.add_argument("--open", dest="open_only", action="store_true", help="only what is still live")
    p_list.set_defaults(func=cmd_list)

    p_set = sub.add_parser("set", help="move something to a new status")
    p_set.add_argument("which", help="record id, or part of a company or role name")
    p_set.add_argument("status", help=", ".join(T.STATUSES))
    p_set.add_argument("--note", default="", help="why, in a few words")
    p_set.add_argument("--on", default=None, help="date it happened (default today)")
    p_set.set_defaults(func=cmd_set)

    p_chase = sub.add_parser("chase", help="what is owed a follow-up")
    p_chase.set_defaults(func=cmd_chase)

    args = ap.parse_args(argv[1:])
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
