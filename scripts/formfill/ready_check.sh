#!/bin/bash
# Cheap first step of the Mac fill task: sync with the cloud and list jobs whose
# pack is ready and not yet filled. Prints "Nothing to fill." when there are none.
cd "$(dirname "$0")/../.." || exit 1
LOCK="$HOME/Library/Application Support/JobAgent/filling.lock"
# Another run is still filling (lock under 40 minutes old): stay out of its way.
if [ -f "$LOCK" ] && [ $(( $(date +%s) - $(stat -f %m "$LOCK") )) -lt 2400 ]; then echo "Nothing to fill."; exit 0; fi
git checkout -q -- applications/tracker.json jobs/ 2>/dev/null
if ! git fetch -q origin claude/eager-lamport-c7cc24 2>/dev/null; then echo "FETCH FAILED"; exit 2; fi
git checkout -q claude/eager-lamport-c7cc24 2>/dev/null
if ! git merge --no-edit -q -X theirs FETCH_HEAD >/dev/null 2>&1; then
  # 17 Dec 2026: leftover local edits blocked every update for 19 hours, so
  # Swiss Re and Cantor were never filled. The Mac only ever needs GitHub's
  # copy: set local changes aside (recoverable with git stash list) and retry.
  git merge --abort 2>/dev/null
  git stash push -q --include-untracked -m "ready_check autosave $(date '+%d %b %H:%M')" >/dev/null 2>&1
  if ! git merge --no-edit -q -X theirs FETCH_HEAD >/dev/null 2>&1; then git merge --abort 2>/dev/null; echo "MERGE CONFLICT"; exit 3; fi
fi
OUT=$(python3 scripts/formfill/pending.py "$@")
echo "$OUT"
case "$OUT" in "Nothing to fill."*|"") ;; *) touch "$LOCK" ;; esac
