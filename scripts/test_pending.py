#!/usr/bin/env python3
"""Checks for scripts/formfill/pending.py: which ready packs the Mac fills, and fill-again requests.
Made-up jobs only, in a temporary folder."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "formfill"))
import pending as P  # noqa: E402

FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


tmp = Path(tempfile.mkdtemp())
apps = tmp / "applications"
for i, link in (("a", "https://example.test/a"), ("b", "https://example.test/b"), ("c", "http://bad")):
    f = apps / f"made-up-{i}"
    (f / "pack").mkdir(parents=True)
    (f / "answers.json").write_text("{}")
    (f / "pack" / "pack.json").write_text(json.dumps({"id": f"test:{i}", "link": link}))
(apps / "tracker.json").write_text(json.dumps({"entries": [
    {"id": "test:a", "company": "Acme Test", "status": "tailored"},
    {"id": "test:b", "company": "Beta Test", "status": "tailored"},
    {"id": "test:c", "company": "Gamma Test", "status": "tailored"},
    {"id": "test:d", "company": "Delta Test", "status": "submitted"},
]}))
(tmp / "jobs").mkdir()
P.ROOT, P.TRACKER = tmp, apps / "tracker.json"
P.DONE, P.REFILL = tmp / "jobs" / "filled.txt", tmp / "jobs" / "refill.json"

ids = lambda: sorted(j["id"] for j in P.pending())
check("ready packs with https links are pending", ids() == ["test:a", "test:b"])

P.DONE.write_text("test:a\n")
check("an old line with no time counts as filled", ids() == ["test:b"])

P.REFILL.write_text(json.dumps({"test:a": "2026-12-22T17:00:00Z"}))
check("a fill-again request beats a line with no time", ids() == ["test:a", "test:b"])

P.DONE.write_text("test:a\ttest\n".replace("\ttest", "\t2026-12-22T18:00:00Z"))
check("a fill after the request settles it", ids() == ["test:b"])

P.REFILL.write_text(json.dumps({"test:a": "2026-12-22T19:00:00Z"}))
check("a newer request makes it pending again", ids() == ["test:a", "test:b"])

P.DONE.write_text("test:a\t2026-12-22T18:00:00Z\ntest:a\t2026-12-22T19:30:00Z\n")
check("the latest filled line wins", ids() == ["test:b"])

P.REFILL.write_text("not json")
P.DONE.write_text("test:a\n")
check("a broken request file is ignored", ids() == ["test:b"])

P.REFILL.write_text(json.dumps({"test:d": "2026-12-22T19:00:00Z", "test:zz": "2026-12-22T19:00:00Z"}))
check("a request never makes an unready or unknown job pending", ids() == ["test:b"])

P.REFILL.write_text(json.dumps(["test:a"]))
check("a request file that is not an object is ignored", ids() == ["test:b"])

# a "pack:" request: only a fill of that pack (or newer) settles it
(apps / "made-up-a" / "pack" / "pack.json").write_text(json.dumps({"id": "test:a", "link": "https://example.test/a", "built_at": "2026-12-22T17:43:08+00:00"}))
P.REFILL.write_text(json.dumps({"test:a": "pack:2026-12-22T17:43:08+00:00"}))
P.DONE.write_text("test:a\t2026-12-22T18:30:00Z\n")
check("a fill with no pack recorded does not settle a pack request", ids() == ["test:a", "test:b"])
P.DONE.write_text("test:a\t2026-12-22T18:30:00Z\tpack=2026-12-22T17:37:06+00:00\n")
check("a fill of the older pack does not settle it", ids() == ["test:a", "test:b"])
P.DONE.write_text("test:a\t2026-12-22T18:30:00Z\tpack=2026-12-22T17:43:08+00:00\n")
check("a fill of the new pack settles it", ids() == ["test:b"])
P.DONE.write_text("test:a\t2026-12-22T18:30:00Z\tpack=2026-12-22T17:43:08+00:00\ntest:a\t2026-12-22T18:40:00Z\n")
check("the latest line wins for pack requests too", ids() == ["test:a", "test:b"])

P.FIRST = tmp / "jobs" / "fill_first.json"
P.REFILL.write_text("{}")
P.DONE.write_text("")
P.FIRST.write_text(json.dumps(["test:b", "test:zz"]))
check("fill_first.json puts its jobs first", [j["id"] for j in P.pending()] == ["test:b", "test:a"])
P.FIRST.write_text("{broken")
check("a broken fill_first.json keeps the tracker's order", [j["id"] for j in P.pending()] == ["test:a", "test:b"])

# --done writes a time, so a later request can reopen the job
script = Path(__file__).resolve().parent / "formfill" / "pending.py"
work = tmp / "copy"
(work / "scripts" / "formfill").mkdir(parents=True)
(work / "jobs").mkdir()
(work / "scripts" / "formfill" / "pending.py").write_text(script.read_text())
out = subprocess.run([sys.executable, "-I", str(work / "scripts" / "formfill" / "pending.py"), "--done", "test:x"],
                     capture_output=True, text=True)
line = (work / "jobs" / "filled.txt").read_text().strip()
check("--done records the id with a UTC time", out.returncode == 0 and line.startswith("test:x\t2") and line.endswith("Z"))
(work / "applications" / "made-up-x" / "pack").mkdir(parents=True)
(work / "applications" / "made-up-x" / "pack" / "pack.json").write_text(json.dumps({"id": "test:y", "built_at": "2026-12-22T17:43:08+00:00"}))
subprocess.run([sys.executable, "-I", str(work / "scripts" / "formfill" / "pending.py"), "--done", "test:y"], capture_output=True, text=True)
last = (work / "jobs" / "filled.txt").read_text().strip().splitlines()[-1]
check("--done records the pack it filled from", last.startswith("test:y\t") and last.endswith("\tpack=2026-12-22T17:43:08+00:00"))

real = Path(__file__).resolve().parents[1] / "jobs" / "refill.json"
if real.exists():
    data = json.loads(real.read_text())
    check("jobs/refill.json is an object of id to UTC time or pack:<built_at>",
          isinstance(data, dict) and all(isinstance(v, str) and ((len(v) == 20 and v.endswith("Z")) or v.startswith("pack:20")) for v in data.values()))

print(f"\n{'All' if not FAILS else len(FAILS)} {'checks pass' if not FAILS else 'failed'}")
sys.exit(1 if FAILS else 0)
