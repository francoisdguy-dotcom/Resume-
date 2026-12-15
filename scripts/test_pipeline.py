#!/usr/bin/env python3
"""Tests for the apply chain: sync, facts guard, letter, pack.

    python3 scripts/test_pipeline.py

Uses one made-up company ("Fixture & Sons") and files in a temp folder.
Nothing real is read from the page, and nothing is sent anywhere.
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_letter  # noqa: E402
import build_pdf  # noqa: E402
import fact_guard  # noqa: E402
import pack_publish as PP  # noqa: E402
import sync_state as S  # noqa: E402
import tracker as T  # noqa: E402
from render_page import job_key  # noqa: E402

failures: list[str] = []
count = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    global count
    count += 1
    if not cond:
        failures.append(f"{name}  [{str(detail)[:300]}]" if detail != "" else name)


def entry(jid: str, **kw: object) -> T.Entry:
    base = dict(id=jid, company="Fixture & Sons", role="Graduate Analyst", url="https://example.invalid/j", status="shortlisted")
    base.update(kw)
    return T.Entry(**base)  # type: ignore[arg-type]


def doc(jid: str, version: int = 1, **data: object) -> dict:
    return {"id": job_key(jid), "data": {"id": jid, **data}, "version": version}


def state_file(tmp: Path, rows: list[object]) -> Path:
    p = tmp / "state.jsonl"
    p.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows), encoding="utf-8")
    return p


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="pipeline-"))

    # ------------------------------------------------------------------ sync: reading
    A, B, C = "fix:a", "fix:b", "fix:c"
    docs, notes = S.read_state(state_file(tmp, [
        doc(A, status="preparing", at="2026-12-15T08:00:00Z"),
        "not json at all",
        "[1,2,3]",
        json.dumps({"id": "deadbeefdeadbeef", "data": {"id": B, "status": "offer"}, "version": 3}),   # filed under the wrong key
        json.dumps({"id": job_key(C), "data": "nope"}),
        json.dumps({"id": 5, "data": {}}),
        "",
        doc(C, version=7, status="skipped"),
    ]))
    check("read: good documents kept", set(docs) == {job_key(A), job_key(C)})
    check("read: every bad line reported", len(notes) == 5, notes)
    check("read: a document under the wrong name is not trusted", job_key(B) not in docs and "deadbeefdeadbeef" not in docs)
    check("read: version carried", docs[job_key(C)]["version"] == 7)

    # ------------------------------------------------------------------ sync: pull
    entries = {A: entry(A), C: entry(C), B: entry(B, status="submitted", applied_on="2026-12-01")}
    res = S.pull(entries, docs, today="2026-12-15", current_ids={A, C, B})
    check("pull: apply request moves it to preparing", entries[A].status == "preparing")
    check("pull: request listed once with its key", [r["key"] for r in res["requests"]] == [job_key(A)])
    check("pull: not for me recorded", entries[C].status == "skipped")
    check("pull: untouched entry left alone", entries[B].status == "submitted" and entries[B].applied_on == "2026-12-01")
    check("pull: history written", entries[A].history[-1]["status"] == "preparing")
    res2 = S.pull(entries, docs, today="2026-12-15", current_ids={A, C, B})
    check("pull twice: nothing changes the second time", res2["changed"] == [], res2["changed"])

    bad_docs = {job_key(A): {"data": {"id": A, "status": "banana", "applied_on": "soon", "events": [
        {"kind": "interview", "when": "2026-12-18T14:00", "detail": "x" * 900, "source": "mail"},
        {"kind": "interview", "when": "2026-12-18T14:00"},
        {"kind": "party", "when": "2026-12-18"},
        {"kind": "test", "when": "2026-02-31"},
        {"kind": "test", "when": 20261218},
        "junk", None,
    ]}, "version": 2}}
    entries = {A: entry(A, status="tailored")}
    res = S.pull(entries, bad_docs, today="2026-12-15")
    check("pull: unknown status ignored and reported", entries[A].status == "tailored" and any("banana" in n for n in res["notes"]))
    check("pull: only real, unique dates kept", len(entries[A].events) == 1 and entries[A].events[0]["when"] == "2026-12-18T14:00")
    check("pull: long text cut", len(entries[A].events[0]["detail"]) == 200)
    check("pull: a bad sent-date is not stored", entries[A].applied_on == "")

    entries = {A: entry(A), B: entry(B), C: entry(C, status="submitted")}
    S.pull(entries, {}, today="2026-12-15", current_ids={A})
    check("pull: stale, never-touched entries dropped", set(entries) == {A, C})
    entries = {A: entry(A), B: entry(B)}
    S.pull(entries, {job_key(B): {"data": {"id": B, "status": "shortlisted"}, "version": 1}}, today="2026-12-15", current_ids={A})
    check("pull: something he put back is kept even off the list", B in entries)
    entries = {}
    res = S.pull(entries, {job_key("ghost:1"): {"data": {"id": "ghost:1", "status": "preparing"}, "version": 1}}, today="2026-12-15")
    check("pull: a job with no saved record is reported, not invented", entries == {} and any("no saved record" in n for n in res["notes"]))

    sent = {A: entry(A, status="submitted", applied_on="2026-12-10")}
    S.pull(sent, {job_key(A): {"data": {"id": A, "status": "submitted", "applied_on": ""}, "version": 1}}, today="2026-12-15")
    check("pull: an empty date cannot wipe a real sent-date", sent[A].applied_on == "2026-12-10")

    # ------------------------------------------------------------------ sync: push
    entries = {
        A: entry(A, status="tailored"),
        B: entry(B, status="interview", applied_on="2026-12-01", events=[{"kind": "interview", "when": "2026-12-18T14:00", "detail": "", "source": "mail"}]),
        C: entry(C),
    }
    have = {
        job_key(A): {"data": {"id": A, "status": "preparing", "signal": "fired"}, "version": 4},
        job_key(B): {"data": {"id": B, "status": "interview", "applied_on": "2026-12-01", "events": [{"kind": "interview", "when": "2026-12-18T14:00", "detail": "", "source": "mail"}]}, "version": 2},
    }
    ops = S.push_ops(entries, have, now="2026-12-15T09:00:00+00:00")
    check("push: only what differs is written", len(ops) == 1 and ops[0]["path"] == f"state/{job_key(A)}", ops)
    check("push: update carries the version read", ops[0]["op"] == "update" and ops[0]["ifVersion"] == 4)
    check("push: only changed fields, his other fields untouched", set(ops[0]["data"]) == {"status", "at", "by"} and ops[0]["data"]["by"] == "claude")
    entries[C].status = "acknowledged"
    ops = S.push_ops(entries, have, now="x")
    newdoc = [o for o in ops if o["path"] == f"state/{job_key(C)}"][0]
    check("push: a job with no document gets a whole one, no version", newdoc["op"] == "set" and "ifVersion" not in newdoc and newdoc["data"]["id"] == C)
    check("push: nothing written for an untouched job", S.push_ops({C: entry(C)}, {}) == [])
    noted = {A: entry(A, status="skipped", note="Closed before we applied")}
    ops = S.push_ops(noted, {job_key(A): {"data": {"id": A, "status": "skipped"}, "version": 1}}, now="x")
    check("push: a note Claude left reaches the page", len(ops) == 1 and ops[0]["data"].get("note") == "Closed before we applied", ops)
    check("push: housekeeping notes are not shown to him", S.desired_state(entry(A, note="from the page"))["note"] == "")
    back = {A: entry(A, status="skipped", note="Closed before we applied")}
    S.pull(back, {job_key(A): {"data": {"id": A, "status": "shortlisted"}, "version": 2}}, today="2026-12-15")
    check("pull: when he moves a job himself, the old note is cleared", back[A].status == "shortlisted" and back[A].note == "")
    check("push then pull is stable", S.push_ops({B: entries[B]}, have) == [])

    # ---- a page document that has not changed since it was last read never wins
    iv = {"kind": "interview", "when": "2026-12-18T14:00", "detail": "", "source": "mail"}
    dl = {"kind": "deadline", "when": "2026-12-20", "detail": "", "source": "you"}
    e1 = {A: entry(A, status="submitted", applied_on="2026-12-10")}
    page1 = {job_key(A): {"data": {"id": A, "status": "submitted", "applied_on": "2026-12-10", "events": [dl], "by": "you", "at": "t1"}, "version": 3}}
    S.pull(e1, page1, today="2026-12-15")
    check("pull: his deadline arrives", e1[A].events == [dl] and e1[A].page.get("status") == "submitted")
    e1[A].touch("interview", on="2026-12-16")          # the mail watcher moves it on, not yet pushed
    e1[A].add_event("interview", "2026-12-18T14:00", source="mail")
    res = S.pull(e1, page1, today="2026-12-16")
    check("pull: an unchanged page document cannot undo the tracker", e1[A].status == "interview" and iv in e1[A].events and dl in e1[A].events and res["changed"] == [], (e1[A].status, e1[A].events, res))
    page2 = {job_key(A): {"data": {"id": A, "status": "submitted", "applied_on": "2026-12-10", "events": [dl, {"kind": "test", "when": "2026-12-17", "detail": "", "source": "you"}], "by": "you", "at": "t2"}, "version": 4}}
    S.pull(e1, page2, today="2026-12-16")
    check("pull: a date he adds joins the tracker's dates, losing none", e1[A].status == "interview" and len(e1[A].events) == 3 and iv in e1[A].events, e1[A].events)
    page3 = {job_key(A): {"data": {"id": A, "status": "submitted", "applied_on": "2026-12-10", "events": [dl], "by": "you", "at": "t3"}, "version": 5}}
    S.pull(e1, page3, today="2026-12-16")
    check("pull: a date he removes goes, the others stay", [ev["kind"] for ev in e1[A].events] == ["interview", "deadline"], e1[A].events)
    stale = {job_key(A): {"data": {"id": A, "status": "submitted", "events": [], "by": "claude", "at": "t4"}, "version": 6}}
    S.pull(e1, stale, today="2026-12-16")
    check("pull: a document Claude wrote last never overrides the tracker", e1[A].status == "interview" and len(e1[A].events) == 2)
    e2 = {A: entry(A)}
    prep = {job_key(A): {"data": {"id": A, "status": "preparing", "signal": "sending", "by": "you", "at": "t1"}, "version": 1}}
    r1 = S.pull(e2, prep, today="2026-12-15")
    e2[A].touch("tailored", on="2026-12-15")           # the pack is built; the push is then refused
    prep2 = {job_key(A): {"data": {"id": A, "status": "preparing", "signal": "fired", "by": "you", "at": "t2"}, "version": 2}}
    r2 = S.pull(e2, prep2, today="2026-12-15")
    check("pull: a late 'signal' write does not send a built job back to the queue", len(r1["requests"]) == 1 and e2[A].status == "tailored" and r2["requests"] == [], (e2[A].status, r2))
    sentp = {job_key(A): {"data": {"id": A, "status": "submitted", "applied_on": "2026-12-15", "by": "you", "at": "t3"}, "version": 3}}
    S.pull(e2, sentp, today="2026-12-15")
    check("pull: his own next step still lands", e2[A].status == "submitted" and e2[A].applied_on == "2026-12-15")
    T.save(e2, tmp / "rt.json")
    check("tracker: what the page said is kept across save and load", T.load(tmp / "rt.json")[A].page.get("status") == "submitted")

    # ---- push never writes over what it could not read
    skipped: list[str] = []
    ops = S.push_ops({A: entry(A, status="tailored")}, {job_key(A): {"data": {"id": A, "status": "preparing"}, "version": None}}, now="x", skipped=skipped)
    check("push: a document without a version is left alone and named", ops == [] and len(skipped) == 1, (ops, skipped))
    skipped = []
    ops = S.push_ops({A: entry(A, status="tailored")}, {}, now="x", blocked={job_key(A)}, skipped=skipped)
    check("push: a document that could not be read is left alone and named", ops == [] and len(skipped) == 1, (ops, skipped))
    d3, n3, blocked3, broken3 = S.read_state_full(state_file(tmp, [{"id": job_key(A), "data": {"id": "someone:else"}, "version": 1}, doc(B, status="skipped")]))
    check("read: a mismatched document is blocked by key, the rest read", blocked3 == {job_key(A)} and not broken3 and job_key(B) in d3)
    d4, n4, blocked4, broken4 = S.read_state_full(state_file(tmp, ["{not json", doc(B, status="skipped")]))
    check("read: an unreadable line marks the whole list as broken", broken4 and job_key(B) in d4)
    sfb = state_file(tmp, ["{not json"])
    proc = subprocess.run([sys.executable, str(HERE / "sync_state.py"), "push", str(sfb), "--out", str(tmp / "ops-b")], capture_output=True, text=True)
    check("push CLI refuses a state list it could not read in full", proc.returncode == 1 and "Not pushing" in proc.stdout and not list((tmp / "ops-b").glob("ops-*.json")), proc.stdout)

    # ---- chase: the tracker and the page agree on the day
    from datetime import date as _d
    sent14 = entry(A, status="submitted", applied_on="2026-12-01")
    check("chase: not yet at 13 days", T.needs_chase(sent14, _d(2026, 12, 14)) == 0)
    check("chase: due at 14 days, the same day the page says so", T.needs_chase(sent14, _d(2026, 12, 15)) == 14)
    check("chase: counts on", T.needs_chase(sent14, _d(2026, 12, 20)) == 19)
    check("chase: never for a job that has moved on", T.needs_chase(entry(A, status="interview", applied_on="2026-12-01"), _d(2026, 12, 30)) == 0)

    # CLI round trip on a temp folder
    out = tmp / "ops"
    sf = state_file(tmp, [])
    proc = subprocess.run([sys.executable, str(HERE / "sync_state.py"), "push", str(sf), "--out", str(out)], capture_output=True, text=True)
    check("push CLI runs on an empty state file", proc.returncode == 0, proc.stderr)
    proc = subprocess.run([sys.executable, str(HERE / "sync_state.py"), "pull", str(sf), "--dry-run", "--json"], capture_output=True, text=True)
    check("pull CLI prints JSON", proc.returncode == 0 and "requests" in json.loads(proc.stdout), proc.stderr)

    # ------------------------------------------------------------------ facts guard
    allowed = fact_guard.allowed_numbers([])

    def scan(text: str, strict: bool = False) -> tuple[list[str], list[str]]:
        return fact_guard.scan(text, allowed, strict_numbers=strict)

    for bad in [
        "Proficient in Argus Enterprise.", "I use CoStar and Co-Star.", "Yardi Voyager user.", "Bloomberg terminal.",
        "CFA Level I candidate.", "Chartered Financial Analyst.", "ACA part-qualified.", "ACCA.", "CIMA.",
        "MRICS.", "AssocRICS and FMRICS", "I am a chartered surveyor.", "a $38m development", "a $38 million scheme",
        "Credit Risk Analyst (Summer Placement)",
    ]:
        p, _ = scan(bad)
        if bad.startswith("AssocRICS"):
            check(f"guard catches: {bad}", any("MRICS" in x for x in p), p)
        else:
            check(f"guard catches: {bad}", len(p) >= 1, p)
    for fine in [
        "An academic year at LSE.", "Royal Institution of Chartered Surveyors (RICS) Student Member.",
        "I value accuracy.", "Macabre.", "A cost-arbitrage idea.", "The cfa of the matter in lower case.",
        "c.$50m residential development", "2 live loan applications totalling $400k", "RICS Student Member (ID 0987507)",
        "Available from September 2027.", "+44 7886 191376",
        "I hold a US passport. RICS Student Member (ID 0987507). Phone +44 7886191376.",
    ]:
        p, c = scan(fine, strict=True)
        check(f"guard passes: {fine}", p == [], p)
    for private in ["NI: AB 12 34 56 C", "SSN 123-45-6789", "Passport no. 123456789", "Sort code 12-34-56", "My IBAN is GB00", "DOB: 01/02/2003", "Date of birth 2003-02-01"]:
        p, _ = scan(private)
        check(f"guard blocks private: {private}", any(x.startswith("private") for x in p), p)
    p, c = scan("Your fund manages 4,750 homes and raised 900m.")
    check("guard: unknown figures listed to check, not failed, in a letter", p == [] and c and "4,750" in c[0] and "900m" in c[0], (p, c))
    p, c = scan("Your fund manages 4,750 homes.", strict=True)
    check("guard: unknown figures fail on a CV", len(p) == 1)
    src = tmp / "jd.md"
    src.write_text("We manage 4,750 homes across the UK.", encoding="utf-8")
    p, c = fact_guard.scan("Your fund manages 4,750 homes.", fact_guard.allowed_numbers([src]), strict_numbers=True)
    check("guard: a figure from a named source is allowed", p == [] and c == [])
    for cv in ("resume.tex", "resume-research.tex"):
        proc = subprocess.run([sys.executable, str(HERE / "fact_guard.py"), "cv", str(HERE.parent / cv)], capture_output=True, text=True)
        check(f"guard: {cv} is clean", proc.returncode == 0, proc.stdout)
    tampered = tmp / "t.tex"
    tampered.write_text((HERE.parent / "resume.tex").read_text().replace("\\$400k", "\\$900k"), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(HERE / "fact_guard.py"), "cv", str(tampered)], capture_output=True, text=True)
    check("guard: an inflated figure on a CV fails", proc.returncode == 1 and "900k" in proc.stdout, proc.stdout)
    ans = tmp / "a.json"
    ans.write_text(json.dumps({"answers": [{"q": "Argus proficiency?", "a": "None"}, {"q": "Do you hold the CFA?", "a": "No"}]}), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(HERE / "fact_guard.py"), "answers", str(ans)], capture_output=True, text=True)
    check("guard: a question may name a tool; the answer is what counts", proc.returncode == 0, proc.stdout)
    for q, a in [("Date of birth", "14/03/2001"), ("Passport number", "123456789"), ("Sort code", "12-34-56"), ("Sort code", "123456"),
                 ("Account number", "12345678"), ("National Insurance number", "ab123456c"), ("NI number", "AB-12-34-56-C"),
                 ("SSN", "123456789"), ("Anything else?", "D.O.B. 14/03/2001"), ("About you", "Born 14 March 2001"),
                 ("Travel", "Passport number is 123456789"), ("UK driving licence number", "GUY99 123456"), ("Share code", "W12 345 67X")]:
        ans.write_text(json.dumps({"answers": [{"q": "Name", "a": "Francois Guy"}, {"q": q, "a": a}]}), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(HERE / "fact_guard.py"), "answers", str(ans)], capture_output=True, text=True)
        check(f"guard: private answer refused: {q} / {a}", proc.returncode == 1 and "private" in proc.stdout and "answer 2" in proc.stdout, proc.stdout)
    for q, a in [("Do you have a valid passport?", "Yes"), ("Date of birth", "Left for you"), ("Do you have a UK bank account number and sort code?", "Yes"),
                 ("Phone", "+44 7886 191376"), ("When can you start?", "September 2027"), ("Are you over 18?", "Yes"),
                 ("Right to work", "British citizen. I also hold a US passport."), ("RICS membership", "Student Member (ID 0987507)")]:
        ans.write_text(json.dumps({"answers": [{"q": q, "a": a}]}), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(HERE / "fact_guard.py"), "answers", str(ans)], capture_output=True, text=True)
        check(f"guard: ordinary answer passes: {q} / {a}", proc.returncode == 0, proc.stdout)
    for note in ["Bank details: the form asks for sort code and account number. Add them yourself.", "Date of birth: question 12 asks for it."]:
        check(f"guard: a note that only names a private field is not a leak: {note[:30]}", fact_guard.private_in(note) == [], fact_guard.private_in(note))
    proc = subprocess.run([sys.executable, str(HERE / "fact_guard.py"), "text", str(tmp / "missing.txt")], capture_output=True, text=True)
    check("guard: missing file is exit 2", proc.returncode == 2)

    # ------------------------------------------------------------------ letter
    check("letter: every special character is escaped",
          build_letter.escape("\\input{x} $5 & 10% #1 a_b ~ ^ <b> | \"q\"") ==
          r"\textbackslash{}input\{x\} \$5 \& 10\% \#1 a\_b \textasciitilde{} \textasciicircum{} \textless{}b\textgreater{} \textbar{} ''q''")
    check("letter: control and invisible characters dropped", build_letter.escape("a\x00b\x1bc\u200bd\u202e") == "abcd")
    for odd in ["\U0001F600", "\u4e2d", "\u2192", "\u03b1"]:
        try:
            build_letter.escape("fine " + odd + " text")
            check(f"letter: refuses a character it cannot print (U+{ord(odd):04X})", False)
        except ValueError as exc:
            check(f"letter: refuses a character it cannot print (U+{ord(odd):04X})", f"U+{ord(odd):04X}" in str(exc), str(exc))
    check("letter: accented names survive", build_letter.escape("S\u00f8ndergaard S\u00e3o \u00c5sa \u0160koda Mu\u00f1oz") == "S\u00f8ndergaard S\u00e3o \u00c5sa \u0160koda Mu\u00f1oz")
    check("letter: odd hyphens and spaces become plain ones", build_letter.escape("long\u2011term \u00a350\u202fmillion 3\u00d74") == r"long-term \pounds{}50 million 3x4")
    check("letter: paragraphs split on blank lines", build_letter.paragraphs("a\nb\n\n\n c \r\n\r\nd") == ["a b", "c", "d"])
    header = build_letter.header_from_cv()
    check("letter: header comes from the CV and omits the right-to-work line", "Francois D. Guy" in header and "7886 191376" in header and "right to work" not in header)

    engine = build_pdf.have_engine()
    para = ("I am writing about the graduate analyst role at Fixture & Sons. During two summers at a private real estate "
            "mortgage fund I owned the credit process on 2 live loan applications totalling $400k, and I would bring that "
            "same care to your team. ")
    good = tmp / "letter.txt"
    good.write_text("Dear Hiring Team,\n\n" + "\n\n".join([para * 2] * 3) + "\n\nYours sincerely,\n\nFrancois Guy\n", encoding="utf-8")
    letter_pdf = tmp / "letter.pdf"
    cv_pdf = tmp / "cv.pdf"
    if engine:
        run = lambda *a: subprocess.run([sys.executable, str(HERE / "build_letter.py"), *a], capture_output=True, text=True)  # noqa: E731
        proc = run(str(good), "--company", "Fixture & Sons {Ltd} \\evil", "--out", str(letter_pdf))
        check("letter: builds to one page", proc.returncode == 0 and build_pdf.page_count(letter_pdf) == 1, proc.stdout)
        long = tmp / "long.txt"
        long.write_text("Dear Hiring Team,\n\n" + "\n\n".join([para * 5] * 8), encoding="utf-8")
        check("letter: two pages refused", run(str(long), "--company", "X", "--out", str(tmp / "l2.pdf")).returncode == 1)
        short = tmp / "short.txt"
        short.write_text("Dear Hiring Team,\n\nHire me.\n", encoding="utf-8")
        check("letter: a three-word letter refused", run(str(short), "--company", "X", "--out", str(tmp / "l3.pdf")).returncode == 1)
        empty = tmp / "empty.txt"
        empty.write_text(" \n\n", encoding="utf-8")
        check("letter: empty refused", run(str(empty), "--company", "X", "--out", str(tmp / "l4.pdf")).returncode == 2)
        check("letter: blank company refused", run(str(good), "--company", "  ", "--out", str(tmp / "l5.pdf")).returncode == 2)
        code, msg = build_pdf.build(HERE.parent / "resume.tex", cv_pdf)
        check("cv: the lending CV builds to one page", code == 0, msg)
        code, msg = build_pdf.build(HERE.parent / "resume-research.tex", tmp / "cv2.pdf")
        check("cv: the research CV builds to one page", code == 0, msg)
    else:
        print("NOTE: no LaTeX engine here - PDF tests skipped. " + build_pdf.INSTALL_HINT)

    # ------------------------------------------------------------------ pack
    answers = tmp / "answers.json"
    answers.write_text(json.dumps({
        "answers": [{"q": "Full legal name", "a": "Francois Guy"}, {"q": "Right to work in the UK?", "a": "Yes"},
                    {"q": "Why this firm?", "a": "Because of the work you do on 4,750 homes."}],
        "flags": ["Referees: the form asks for two. Add them yourself.", "  "],
    }), encoding="utf-8")
    e = entry("fix:pack", status="preparing")
    out = tmp / "pack"

    def refused(**kw: object) -> str:
        args = dict(entry=e, cv=cv_pdf, letter=good, letter_pdf=letter_pdf, answers_path=answers,
                    link="https://example.invalid/apply", out=out, sources=[])
        args.update(kw)
        try:
            PP.build(**args)  # type: ignore[arg-type]
        except PP.Refused as exc:
            return str(exc)
        return ""

    if engine:
        result = PP.build(e, cv_pdf, good, letter_pdf, answers, "https://example.invalid/apply", out, [],
                          have={f"packs/{job_key(e.id)}": 9})
        manifest = json.loads(Path(result["manifest"]).read_text())
        key = job_key(e.id)
        check("pack: files first, pack last", manifest[-1]["path"] == f"packs/{key}" and all(m["path"].startswith(f"files/{key}-") for m in manifest[:-1]))
        check("pack: every document fits the store", all(Path(m["file_path"]).stat().st_size < 256 * 1024 for m in manifest))
        check("pack: the existing pack carries its version, new files do not", manifest[-1].get("ifVersion") == 9 and "ifVersion" not in manifest[0])
        pack = json.loads((out / "pack.json").read_text())
        parts = [json.loads((out / f"cv-{i}.json").read_text())["b64"] for i in range(pack["cv_parts"])]
        check("pack: the CV pieces rebuild the exact PDF", b"".join(base64.b64decode(p) for p in parts) == cv_pdf.read_bytes())
        lparts = [json.loads((out / f"letter-{i}.json").read_text())["b64"] for i in range(pack["letter_parts"])]
        check("pack: the letter pieces rebuild the exact PDF", b"".join(base64.b64decode(p) for p in lparts) == letter_pdf.read_bytes())
        cdocs = [json.loads((out / f"cv-{i}.json").read_text()) for i in range(pack["cv_parts"])]
        check("pack: every piece carries the build stamp and its place", all(d["built_at"] == pack["built_at"] and d["n"] == pack["cv_parts"] and d["i"] == i for i, d in enumerate(cdocs)))
        check("pack: the pack records each file's size", pack["cv_bytes"] == len(cv_pdf.read_bytes()) and pack["letter_bytes"] == len(letter_pdf.read_bytes()))
        check("pack: names, link, flags and answers are as given", pack["cv_name"] == "Francois Guy CV - Fixture & Sons" and pack["link"] == "https://example.invalid/apply"
              and pack["flags"] == ["Referees: the form asks for two. Add them yourself."] and len(pack["answers"]) == 3 and pack["id"] == "fix:pack")
        check("pack: paths are ones the store accepts", all(__import__("re").fullmatch(r"(files|packs)/[A-Za-z0-9_\-.~:@+]+", m["path"]) for m in manifest))
        again = PP.build(e, cv_pdf, good, None, answers, "https://example.invalid/apply", out, [])
        check("pack: rebuilding clears old pieces", not list(out.glob("letter-*.json")) and again["documents"] == pack["cv_parts"] + pack["cv_preview_parts"] + 1)
        pack = json.loads((out / "pack.json").read_text())
        img = b"".join(base64.b64decode(json.loads((out / f"cvimg-{i}.json").read_text())["b64"]) for i in range(pack["cv_preview_parts"]))
        check("pack: the CV picture is a JPEG of the page", pack["cv_preview_parts"] >= 1 and img[:2] == b"\xff\xd8" and len(img) == pack["cv_preview_bytes"])
        idocs = [json.loads((out / f"cvimg-{i}.json").read_text()) for i in range(pack["cv_preview_parts"])]
        check("pack: picture pieces carry the build stamp", all(d["built_at"] == pack["built_at"] and d["n"] == pack["cv_preview_parts"] for d in idocs))
        real_preview = PP.cv_preview
        PP.cv_preview = lambda pdf: b""
        try:
            bare = PP.build(e, cv_pdf, good, None, answers, "https://example.invalid/apply", out, [])
        finally:
            PP.cv_preview = real_preview
        pack = json.loads((out / "pack.json").read_text())
        check("pack: no renderer, no picture, pack still built", pack["cv_preview_parts"] == 0 and not list(out.glob("cvimg-*.json")) and bare["documents"] == pack["cv_parts"] + 1)

        check("pack: http link refused", "https" in refused(link="http://example.invalid/apply"))
        check("pack: script link refused", "https" in refused(link="javascript:alert(1)"))
        check("pack: two-page CV refused", "pages" in refused(cv=(lambda p: (build_pdf.build(_two_pages(tmp), p), p)[1])(tmp / "two.pdf")))
        notpdf = tmp / "not.pdf"
        notpdf.write_text("hello", encoding="utf-8")
        check("pack: a non-PDF refused", "not a PDF" in refused(cv=notpdf))
        check("pack: a missing CV refused", "Cannot read" in refused(cv=tmp / "nope.pdf"))
        for status in PP.SENT:
            e2 = entry("fix:pack", status=status)
            check(f"pack: refuses a job already {status}", "already marked" in refused(entry=e2))
        badl = tmp / "badl.txt"
        badl.write_text(good.read_text() + "\nI am proficient in Argus and hold the CFA.", encoding="utf-8")
        msg = refused(letter=badl)
        check("pack: a letter with a banned claim refused", "Argus" in msg and "CFA" in msg, msg)

        def with_answers(obj: object) -> str:
            f = tmp / "bad_answers.json"
            f.write_text(json.dumps(obj), encoding="utf-8")
            return refused(answers_path=f)

        check("pack: an answer claiming a tool refused", "Bloomberg" in with_answers({"answers": [{"q": "Tools", "a": "Excel, Bloomberg"}]}))
        check("pack: a private number in an answer refused", "private" in with_answers({"answers": [{"q": "NI", "a": "AB123456C"}]}))
        check("pack: a date of birth as an answer refused", "private" in with_answers({"answers": [{"q": "Date of birth", "a": "14/03/2001"}]}))
        check("pack: a passport number as an answer refused", "private" in with_answers({"answers": [{"q": "Passport number", "a": "123456789"}]}))
        check("pack: bank details as answers refused", "private" in with_answers({"answers": [{"q": "Sort code", "a": "12-34-56"}]})
              and "private" in with_answers({"answers": [{"q": "Account number", "a": "12345678"}]}))
        check("pack: a private value inside a flag refused", "private" in with_answers({"answers": [{"q": "a", "a": "b"}], "flags": ["Sort code 12-34-56 is needed"]}))
        for okflag in ["Bank details: the form asks for sort code and account number. Add them yourself.",
                       "The form asks if you hold CFA or ACA. Left for you.", "Asks about Argus experience. Left blank.",
                       "Date of birth: question 12 asks for it. Add it yourself.", "Passport number: add it yourself."]:
            check(f"pack: a flag may name what the form asks for: {okflag[:28]}", with_answers({"answers": [{"q": "a", "a": "b"}], "flags": [okflag]}) == "", with_answers({"answers": [{"q": "a", "a": "b"}], "flags": [okflag]}))
        check("pack: a TODO answer refused", "TODO" in with_answers({"answers": [{"q": "Salary", "a": "TODO"}]}))
        check("pack: an empty answer refused", "empty" in with_answers({"answers": [{"q": "Salary", "a": " "}]}))
        check("pack: answers of the wrong shape refused", with_answers(["x"]) != "" and with_answers({"answers": [3]}) != "" and with_answers({"answers": [{"q": 1, "a": 2}]}) != "")
        check("pack: flags of the wrong shape refused", "flags" in with_answers({"answers": [{"q": "a", "a": "b"}], "flags": "x"}))
        check("pack: a missing source refused", "source" in refused(sources=[tmp / "nope.md"]))
        entries = {"fix:pack": e}
        check("pack: found by id or by key", PP.resolve(entries, "fix:pack") is e and PP.resolve(entries, job_key("fix:pack")) is e)
        try:
            PP.resolve(entries, "nothing")
            check("pack: an unknown job refused", False)
        except PP.Refused:
            check("pack: an unknown job refused", True)

    if failures:
        print(f"\nFAILED ({len(failures)} of {count}):")
        for f in failures:
            print("  -", f)
        return 1
    print(f"{count} checks. All checks passed.")
    return 0


def _two_pages(tmp: Path) -> Path:
    src = tmp / "two.tex"
    src.write_text("\\documentclass{article}\\begin{document}one\\newpage two\\end{document}", encoding="utf-8")
    return src


if __name__ == "__main__":
    raise SystemExit(main())
