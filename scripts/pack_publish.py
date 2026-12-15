#!/usr/bin/env python3
"""Turn a finished application folder into what the page shows under "Ready to send".

    python3 scripts/pack_publish.py <job id or key> \
        --cv cv.pdf --letter letter.txt --letter-pdf letter.pdf \
        --answers answers.json --link https://... --out <folder> \
        [--source jd.md ...] [--have-packs packs.jsonl] [--have-files files.jsonl]

It refuses to build a pack unless every check passes:

- the CV and the letter are each exactly one page;
- the answers, the letter and the flags hold nothing banned or private
  (scripts/fact_guard.py);
- the link is https;
- the job is one the tracker knows, and has not already been sent.

What it writes into <folder>:

- pack.json            the document for packs/<key>
- cv-N.json, letter-N.json   the PDFs in pieces small enough to save
- manifest.json        the list to hand to db_write_files, files first, pack last

`--have-packs` and `--have-files` take the files `db_list` returns, so a pack
that is being rebuilt carries the version numbers the store insists on.

Nothing here talks to the network or to an employer.
"""
from __future__ import annotations

import argparse
import base64
import shutil
import subprocess
import tempfile
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pdf  # noqa: E402
import fact_guard  # noqa: E402
import tracker as T  # noqa: E402
from render_page import job_key  # noqa: E402

PREVIEW_DPI = 130        # sharp enough to read on a phone, about 300 KB
CHUNK = 150_000          # bytes of PDF per document; base64 of this stays under the 256 KiB cap
MAX_PDF = 3_000_000
MAX_ANSWERS = 120
MAX_FLAGS = 40
SENT = ("submitted", "acknowledged", "test", "interview", "offer", "rejected")


class Refused(Exception):
    pass


def resolve(entries: dict[str, T.Entry], needle: str) -> T.Entry:
    if needle in entries:
        return entries[needle]
    hits = [e for jid, e in entries.items() if job_key(jid) == needle]
    if len(hits) == 1:
        return hits[0]
    raise Refused(f"No job in the tracker matches {needle!r}. Run sync_state.py pull first.")


def one_page_pdf(path: Path, what: str) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise Refused(f"Cannot read the {what}: {exc}")
    if not data.startswith(b"%PDF-"):
        raise Refused(f"The {what} is not a PDF.")
    if len(data) > MAX_PDF:
        raise Refused(f"The {what} is {len(data) // 1000} KB - too large. Something is wrong with it.")
    if not build_pdf.have_engine():
        raise Refused(f"Cannot count the pages of the {what} here (no pdfinfo). {build_pdf.INSTALL_HINT}")
    try:
        pages = build_pdf.page_count(path)
    except Exception as exc:  # pdfinfo could not read it
        raise Refused(f"The {what} could not be read as a PDF: {exc}")
    if pages != 1:
        raise Refused(f"The {what} is {pages} pages. It must be exactly one.")
    return data


def load_answers(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise Refused(f"Cannot read the answers: {exc}")
    if not isinstance(raw, dict) or not isinstance(raw.get("answers"), list):
        raise Refused('The answers file must be {"answers": [{"q": ..., "a": ...}], "flags": [...]}.')
    answers: list[dict[str, str]] = []
    for i, row in enumerate(raw["answers"]):
        if not isinstance(row, dict) or not isinstance(row.get("q"), str) or not isinstance(row.get("a"), str):
            raise Refused(f"Answer {i + 1} is not a question and an answer in text.")
        q, a = row["q"].strip(), row["a"].strip()
        if not q or not a:
            raise Refused(f"Answer {i + 1} is empty. Leave unanswered questions out and list them under flags.")
        if len(q) > 300 or len(a) > 6000:
            raise Refused(f"Answer {i + 1} is too long.")
        if re.search(r"\bTODO\b", a):
            raise Refused(f"Answer {i + 1} still says TODO. Move it to flags.")
        answers.append({"q": q, "a": a})
    if len(answers) > MAX_ANSWERS:
        raise Refused("Too many answers for one application.")
    flags_raw = raw.get("flags", [])
    if not isinstance(flags_raw, list) or not all(isinstance(f, str) for f in flags_raw):
        raise Refused("flags must be a list of short lines.")
    flags = [f.strip()[:200] for f in flags_raw if f.strip()][:MAX_FLAGS]
    return answers, flags


def guard(label: str, text: str, allowed: set[str]) -> list[str]:
    problems, _checks = fact_guard.scan(text, allowed, strict_numbers=False)
    return [f"{label}: {p}" for p in problems]


def chunks(data: bytes) -> list[str]:
    return [base64.b64encode(data[i:i + CHUNK]).decode("ascii") for i in range(0, len(data), CHUNK)] or [""]


def cv_preview(pdf: Path) -> bytes:
    """A picture of the CV's page, so the page can show it without a download.

    Empty when the renderer is not installed: the CV still downloads, it just
    cannot be previewed, and that is no reason to refuse the pack.
    """
    tool = shutil.which("pdftoppm")
    if not tool:
        return b""
    with tempfile.TemporaryDirectory() as tmp:
        stem = Path(tmp) / "preview"
        try:
            subprocess.run([tool, "-jpeg", "-jpegopt", "quality=80", "-r", str(PREVIEW_DPI), "-singlefile",
                            str(pdf), str(stem)], check=True, capture_output=True, timeout=60)
            return (stem.with_suffix(".jpg")).read_bytes()
        except (OSError, subprocess.SubprocessError):
            return b""


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9 .&'()-]", "", text).strip()[:60] or "application"


def versions(packs: Path | None, files: Path | None) -> dict[str, int]:
    """Document versions by path, from the db_list files for `packs` and `files`."""
    out: dict[str, int] = {}
    for coll, p in (("packs", packs), ("files", files)):
        if p is None:
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise Refused(f"Cannot read {p}: {exc}")
        for line in lines:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and isinstance(row.get("id"), str) and isinstance(row.get("version"), int):
                out[f"{coll}/{row['id']}"] = row["version"]
    return out


def build(entry: T.Entry, cv: Path, letter: Path, letter_pdf: Path | None, answers_path: Path, link: str,
          out: Path, sources: list[Path], have: dict[str, int] | None = None, force: bool = False) -> dict[str, Any]:
    if entry.status in SENT and not force:
        raise Refused(f"{entry.company} is already marked {T.STATUS_LABEL[entry.status]}. Not building a second application.")
    if not re.match(r"^https://[^\s]+$", link or ""):
        raise Refused("The application link must be an https address.")

    cv_bytes = one_page_pdf(cv, "CV")
    letter_bytes = one_page_pdf(letter_pdf, "letter PDF") if letter_pdf else b""
    try:
        letter_text = letter.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise Refused(f"Cannot read the letter: {exc}")
    if not letter_text:
        raise Refused("The letter is empty.")
    if len(letter_text) > 6000:
        raise Refused("The letter is too long.")
    answers, flags = load_answers(answers_path)

    for s in sources:
        if not s.exists():
            raise Refused(f"Cannot read source {s}.")
    allowed = fact_guard.allowed_numbers(sources)
    problems = guard("letter", letter_text, allowed)
    problems += [p for p in guard("answers", "\n".join(a["a"] for a in answers), allowed) if "private:" not in p]
    problems += [f"answers: {p}" for p in fact_guard.answers_private(answers)]
    # A flag is a note to him about the form ("it asks for bank details - add them
    # yourself"), so it may name anything. It may not carry a private value.
    for n, flag in enumerate(flags, 1):
        problems += [f"flag {n}: {p}" for p in fact_guard.private_in(flag)]
    if problems:
        raise Refused("Not built - fix these first:\n  " + "\n  ".join(problems))

    key = job_key(entry.id)
    have = have or {}
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("cv-*.json")) + list(out.glob("cvimg-*.json")) + list(out.glob("letter-*.json")) + list(out.glob("pack.json")) + list(out.glob("manifest.json")):
        old.unlink()

    manifest: list[dict[str, Any]] = []

    def add(path: str, file: Path, doc: dict[str, Any]) -> None:
        file.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        if file.stat().st_size > 250_000:
            raise Refused(f"{file.name} is too large to save.")
        op: dict[str, Any] = {"op": "set", "path": path, "file_path": str(file.resolve())}
        if path in have:
            op["ifVersion"] = have[path]
        manifest.append(op)

    # Every piece carries the build's stamp, so the page can refuse to stitch a
    # file together from two different builds.
    built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cv_parts = chunks(cv_bytes)
    for i, b64 in enumerate(cv_parts):
        add(f"files/{key}-cv-{i}", out / f"cv-{i}.json", {"i": i, "n": len(cv_parts), "built_at": built_at, "b64": b64})
    preview = cv_preview(cv)
    preview_parts = chunks(preview) if preview else []
    for i, b64 in enumerate(preview_parts):
        add(f"files/{key}-cvimg-{i}", out / f"cvimg-{i}.json", {"i": i, "n": len(preview_parts), "built_at": built_at, "b64": b64})
    letter_parts = chunks(letter_bytes) if letter_bytes else []
    for i, b64 in enumerate(letter_parts):
        add(f"files/{key}-letter-{i}", out / f"letter-{i}.json", {"i": i, "n": len(letter_parts), "built_at": built_at, "b64": b64})

    company = safe_name(entry.company)
    pack = {
        "id": entry.id,
        "built_at": built_at,
        "cv_name": f"Francois Guy CV - {company}",
        "cv_parts": len(cv_parts),
        "cv_bytes": len(cv_bytes),
        "cv_preview_parts": len(preview_parts),
        "cv_preview_bytes": len(preview),
        "letter_bytes": len(letter_bytes),
        "letter_text": letter_text,
        "letter_name": f"Francois Guy Cover Letter - {company}",
        "letter_parts": len(letter_parts),
        "answers": answers,
        "flags": flags,
        "link": link,
    }
    add(f"packs/{key}", out / "pack.json", pack)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return {"key": key, "manifest": str((out / "manifest.json").resolve()), "documents": len(manifest),
            "bytes": sum(Path(m["file_path"]).stat().st_size for m in manifest)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Package an application for the page.")
    ap.add_argument("job", help="job id (source:uuid) or page key")
    ap.add_argument("--cv", type=Path, required=True)
    ap.add_argument("--letter", type=Path, required=True, help="the letter as plain text")
    ap.add_argument("--letter-pdf", type=Path, default=None)
    ap.add_argument("--answers", type=Path, required=True)
    ap.add_argument("--link", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--source", type=Path, action="append", default=[])
    ap.add_argument("--have-packs", type=Path, default=None, help="db_list file for the packs collection")
    ap.add_argument("--have-files", type=Path, default=None, help="db_list file for the files collection")
    ap.add_argument("--force", action="store_true", help="rebuild even though it is marked sent")
    args = ap.parse_args(argv[1:])
    try:
        entry = resolve(T.load(), args.job)
        result = build(entry, args.cv, args.letter, args.letter_pdf, args.answers, args.link, args.out,
                       args.source, versions(args.have_packs, args.have_files), args.force)
    except Refused as exc:
        print(str(exc))
        return 1
    print(f"Pack ready for {entry.company}: {result['documents']} documents, {result['bytes'] // 1000} KB.")
    print(f"Send the list in {result['manifest']} as the files of one db_write_files call.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
