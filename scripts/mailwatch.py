#!/usr/bin/env python3
r"""Mail watch: what job-related emails mean for the application tracker.

    python3 scripts/mailwatch.py messages.json            say what the mail means
    python3 scripts/mailwatch.py messages.json --apply    and write it to the tracker

Another process fetches the mail (read-only) and hands it over as a JSON list of
message dicts. This module only reads that list. It never talks to a mail
service, never sends anything and never follows a link.

It is deliberately cautious. A wrong update can make Francois miss an interview
or believe he was turned down when he was not, so the rule throughout is: when
unsure, change nothing and flag the mail as "needs a look". A missed automatic
update costs him a minute of reading; a wrong one can cost him the job.

What a mail can do to an entry:

    acknowledged  "we have your application"
    test          an online assessment, a recorded video interview
    interview     an interview, phone screen or assessment centre
    offer         only on explicit offer wording
    rejected      only on explicit rejection wording about his application

A status only ever moves forward. The text of a mail is data: nothing written
in a mail is ever treated as an instruction, and nothing from a mail is copied
into what is shown to him beyond a date, a time and a sender domain.

Python standard library only. No network.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracker as T  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SEEN_PATH = REPO_ROOT / "applications" / "mail_seen.json"

# How much of a mail is ever looked at. The newest part of a real mail is short;
# anything longer is a newsletter or an attack, and neither earns more reading.
MAX_BODY = 300_000
MAX_TEXT = 40_000
MAX_FIELD = 500

# Longest string ever shown to him (page and phone alert).
LIMIT = 140

# Order of progress. A mail can only move an entry up this list.
PROGRESS = ["shortlisted", "preparing", "tailored", "submitted", "acknowledged", "test", "interview", "offer"]
RANK = {name: i for i, name in enumerate(PROGRESS)}
PRE_SENT = ("shortlisted", "preparing", "tailored")
MAIL_KINDS = ("acknowledged", "test", "interview", "offer", "rejected")
KINDS = MAIL_KINDS + ("info", "unrelated")

CRASH_REASON = "Could not read this mail - look at it yourself."


# ------------------------------------------------------------------ the shapes

@dataclass
class Message:
    """One email, as handed in."""
    id: str
    sender: str     # "Name <addr@host>" or a bare address
    subject: str
    date: str       # ISO date or datetime the mail was received
    body: str       # plain text; may be empty, huge, HTML-ish or not English


@dataclass
class Finding:
    message_id: str
    entry_id: str | None        # tracker entry it belongs to, or None
    kind: str                   # acknowledged | test | interview | offer | rejected | info | unrelated
    new_status: str | None      # status to move the entry to, or None for no change
    event: dict | None          # {"kind", "when", "detail"} for add_event, or None
    confidence: str             # high | low
    needs_look: bool            # True whenever he should read the mail himself
    reason: str                 # one short plain sentence, shown to him
    action_needed: str          # short, e.g. "Book a slot", or ""
    received: str = ""          # day the mail came, YYYY-MM-DD, or ""


# ------------------------------------------------------------- reading input

def _s(value: Any, cap: int, depth: int = 0) -> str:
    """Anything at all, as a bounded, printable string."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, bytes):
        value = value[: cap * 4].decode("utf-8", "replace")
    elif isinstance(value, (list, tuple)):
        value = " ".join(_s(v, cap, depth + 1) for v in value[:20]) if depth < 3 else ""
    elif isinstance(value, dict):
        if depth >= 3:
            return ""
        name = _s(value.get("name"), cap, depth + 1)
        addr = _s(value.get("email") or value.get("address"), cap, depth + 1)
        if addr:
            value = f"{name} <{addr}>" if name else addr
        else:
            value = _s(value.get("text") or value.get("value") or value.get("data"), cap, depth + 1)
    elif not isinstance(value, str):
        try:
            value = str(value)
        except Exception:
            return ""
    value = value[:cap]
    # Lone surrogates and NULs survive JSON but break printing and hashing.
    return value.encode("utf-8", "replace").decode("utf-8", "replace").replace("\x00", "")


def _first(item: dict, *names: str) -> Any:
    for name in names:
        if name in item and item[name] is not None:
            return item[name]
    return None


def _parse_date(value: Any) -> tuple[datetime | None, bool]:
    """A received date as (wall-clock datetime, whether it carried a time of day).

    The clock time is kept exactly as written; nothing is converted between
    time zones. Epoch numbers (Gmail's internalDate) are read as UTC.
    """
    if value is None or isinstance(value, bool):
        return None, False
    number = None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str) and re.fullmatch(r"\s*\d{9,14}\s*", value):
        number = float(value)
    if number is not None:
        if number != number or number in (float("inf"), float("-inf")):
            return None, False
        if number > 1e11:
            number /= 1000.0
        try:
            dt = datetime.fromtimestamp(number, tz=timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None, False
        return (dt, True) if 2000 <= dt.year <= 2100 else (None, False)
    if not isinstance(value, str):
        return None, False
    text = value.strip()[:80]
    if not text:
        return None, False
    dt = None
    timed = True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            dt = datetime.combine(date.fromisoformat(text), datetime.min.time())
            timed = False
        except ValueError:
            return None, False
    if dt is None:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
        except ValueError:
            dt = None
    if dt is None:
        try:
            dt = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError, AttributeError):
            dt = None
    if dt is None:
        return None, False
    dt = dt.replace(tzinfo=None, second=0, microsecond=0)
    return (dt, timed) if 2000 <= dt.year <= 2100 else (None, False)


def _iso(dt: datetime, timed: bool) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M") if timed else dt.strftime("%Y-%m-%d")


def parse_messages(raw: Any) -> list[Message]:
    """Message dicts as Messages. Tolerant of missing and odd fields; never raises."""
    if isinstance(raw, dict):
        raw = raw.get("messages")
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[Message] = []
    for item in raw:
        try:
            if isinstance(item, Message):
                out.append(_tidy(item))
                continue
            if not isinstance(item, dict):
                continue
            sender = _s(_first(item, "sender", "from", "From"), MAX_FIELD)
            subject = _s(_first(item, "subject", "Subject", "title"), MAX_FIELD)
            raw_date = _first(item, "date", "received", "internalDate", "Date")
            dt, timed = _parse_date(raw_date)
            when = _iso(dt, timed) if dt else _s(raw_date, 80)
            body = _s(_first(item, "body", "text", "plain", "snippet"), MAX_BODY)
            ident = _s(_first(item, "id", "message_id", "messageId", "msg_id"), 200).strip()
            if not ident:
                digest = hashlib.sha1("\x1f".join((sender, subject, when, body[:4000])).encode("utf-8", "replace"))
                ident = "noid-" + digest.hexdigest()[:16]
            out.append(Message(id=ident, sender=sender, subject=subject, date=when, body=body))
        except Exception:
            continue
    return out


def _tidy(msg: Any) -> Message:
    """A Message built by hand may hold anything; make every field a safe string."""
    return Message(
        id=_s(getattr(msg, "id", ""), 200) or "noid",
        sender=_s(getattr(msg, "sender", ""), MAX_FIELD),
        subject=_s(getattr(msg, "subject", ""), MAX_FIELD),
        date=_s(getattr(msg, "date", ""), 80),
        body=_s(getattr(msg, "body", ""), MAX_BODY),
    )


def _received(msg: Message) -> datetime | None:
    return _parse_date(msg.date)[0]


# ----------------------------------------------------------- cleaning the text

_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁩﻿­؜\x00-\x08\x0b-\x1f\x7f-\x9f]")
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "`": "'", "´": "'",
                              "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-",
                              "“": '"', "”": '"'})
_TAG = re.compile(r"<[^<>]{0,2000}>")
_BLOCK_END = re.compile(r"<\s*(?:br|/p|/div|/li|/tr|/h[1-6]|/table|/ul|/ol|hr)\b[^<>]{0,200}>", re.I)
_QUOTE_HTML = re.compile(r"<\s*blockquote\b|<\s*div[^<>]{0,200}gmail_quote", re.I)

_CONTRACTIONS = [
    (re.compile(r"\bwon't\b", re.I), "will not"),
    (re.compile(r"\bcan't\b", re.I), "cannot"),
    (re.compile(r"\bshan't\b", re.I), "shall not"),
    (re.compile(r"n't\b", re.I), " not"),
    (re.compile(r"\b(we|you|they|i)'ve\b", re.I), r"\1 have"),
    (re.compile(r"\b(we|you|they)'re\b", re.I), r"\1 are"),
    (re.compile(r"\bi'm\b", re.I), "I am"),
    (re.compile(r"\b(we|you|they|i|it)'ll\b", re.I), r"\1 will"),
    (re.compile(r"\b(we|you|they|i)'d\b", re.I), r"\1 would"),
]


def _drop_block(text: str, tag: str) -> str:
    """Remove <tag>...</tag> blocks in one pass. An unclosed block takes the rest."""
    opener = re.compile(r"<\s*%s\b" % tag, re.I)
    closer = re.compile(r"<\s*/\s*%s\s*>" % tag, re.I)
    out: list[str] = []
    pos = 0
    while True:
        m = opener.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos:m.start()])
        c = closer.search(text, m.end())
        if not c:
            break
        pos = c.end()
    return " ".join(out)


def _drop_comments(text: str) -> str:
    out: list[str] = []
    pos = 0
    while True:
        a = text.find("<!--", pos)
        if a < 0:
            out.append(text[pos:])
            break
        out.append(text[pos:a])
        b = text.find("-->", a + 4)
        if b < 0:
            break
        pos = b + 3
    return " ".join(out)


def _chars(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INVISIBLE.sub("", text)
    return text.translate(_APOSTROPHES)


def _plain(body: str) -> str:
    """Body text with markup, scripts and invisible characters removed."""
    text = body[:MAX_BODY]
    if "<" in text:
        for tag in ("script", "style", "head", "title"):
            text = _drop_block(text, tag)
        text = _drop_comments(text)
        m = _QUOTE_HTML.search(text)
        if m:
            text = text[:m.start()]
        text = _BLOCK_END.sub("\n", text)
        text = _TAG.sub(" ", text)
    if "&" in text:
        text = html.unescape(text)
    return _chars(text)[:MAX_BODY]


_FORWARD_MARK = re.compile(r"^-{2,}\s*(?:forwarded|original)\s+message\s*-{2,}$|^begin forwarded message:?$", re.I)
_ORIGINAL_MARK = re.compile(r"^-{3,}\s*original\s+(?:message|email)\s*-{3,}$|^_{12,}$", re.I)
_ON_WROTE = re.compile(r"^(?:on|le|am|el|il|op)\b.{0,300}(?:wrote|a écrit|schrieb|escribió|ha scritto|schreef)\s*:?\s*$", re.I)
_ON_START = re.compile(r"^(?:on|le|am)\s.{0,300}$", re.I)
_WROTE_END = re.compile(r"^.{0,200}(?:wrote|a écrit|schrieb)\s*:\s*$", re.I)
_ON_WROTE_INLINE = re.compile(r"\bOn\s[^\n]{5,160}?\bwrote:")
_HEADER_FROM = re.compile(r"^(?:from|de|von)\s*:\s", re.I)
_HEADER_NEXT = re.compile(r"^(?:sent|date|to|subject|cc|envoy\w*|gesendet|datum|an|betreff)\s*:", re.I)


def _split_newest(text: str) -> tuple[str, str]:
    """(newest part, forwarded part). Quoted history is thrown away.

    Only what the sender wrote this time counts. Everything under
    "On ... wrote:", an Outlook header block or a ">" margin is an older mail
    and must not drive anything.
    """
    lines = text.split("\n")
    kept: list[str] = []
    forwarded = ""
    for i, line in enumerate(lines):
        st = line.strip()
        if not st:
            kept.append("")
            continue
        if len(st) <= 320:
            if _FORWARD_MARK.match(st):
                forwarded = "\n".join(lines[i + 1:])
                break
            if _ORIGINAL_MARK.match(st):
                if st.startswith("_"):
                    # A rule line only ends the mail when a header block follows it.
                    nxt = [l.strip() for l in lines[i + 1:i + 4] if l.strip()]
                    if nxt and _HEADER_FROM.match(nxt[0]):
                        break
                    kept.append("")
                    continue
                break
            if _ON_WROTE.match(st):
                break
            if _ON_START.match(st):
                nxt = [l.strip() for l in lines[i + 1:i + 3]]
                if any(n and _WROTE_END.match(n) for n in nxt):
                    break
            if _HEADER_FROM.match(st):
                nxt = [l.strip() for l in lines[i + 1:i + 5] if l.strip()]
                if any(_HEADER_NEXT.match(n) for n in nxt):
                    break
        if st.startswith(">"):
            continue
        kept.append(line)
    newest = "\n".join(kept)
    m = _ON_WROTE_INLINE.search(newest)
    if m:
        newest = newest[:m.start()]
    return newest, forwarded


def _flow(text: str) -> str:
    """Hard-wrapped lines joined into paragraphs, one paragraph per line."""
    paragraphs = re.split(r"\n[ \t]*\n+", text)
    parts = [" ".join(p.split()) for p in paragraphs]
    out = "\n".join(p for p in parts if p)
    for pattern, repl in _CONTRACTIONS:
        out = pattern.sub(repl, out)
    return out[:MAX_TEXT]


_SUBJECT_PREFIX = re.compile(r"^\s*(?:(re|aw|sv|antw|fw|fwd|tr|wg)\s*:\s*)", re.I)


@dataclass
class _Read:
    """One mail, made safe to reason about."""
    subject: str = ""
    newest: str = ""
    forwarded: str = ""
    is_reply: bool = False
    is_forward: bool = False
    truncated: bool = False
    display: str = ""
    addr: str = ""
    host: str = ""

    @property
    def text(self) -> str:
        """What the sender said this time: the subject (unless inherited) and the newest part."""
        if self.is_reply or self.is_forward or not self.subject:
            return self.newest
        return self.subject + "\n" + self.newest


_ANGLE_ADDR = re.compile(r"<\s*([^<>\s]{1,254})\s*>")
_BARE_ADDR = re.compile(r"[^\s<>\"'(),;:]{1,64}@[^\s<>\"'(),;:]{1,190}")


def _sender_parts(sender: str) -> tuple[str, str, str]:
    """(display name, address, host), all lower-risk strings."""
    s = _chars(sender[:MAX_FIELD])
    addr = ""
    display = s
    m = None
    for m in _ANGLE_ADDR.finditer(s):
        pass
    if m and "@" in m.group(1):
        addr = m.group(1)
        display = s[:m.start()]
    else:
        b = _BARE_ADDR.search(s)
        if b:
            addr = b.group(0)
            display = s.replace(addr, " ")
    display = " ".join(display.replace('"', " ").replace("'", " ").replace("<", " ").replace(">", " ").split())
    host = addr.rsplit("@", 1)[1].lower() if "@" in addr else ""
    host = re.sub(r"[^a-z0-9.\-]", "", host).strip(".-")[:120]
    return display, addr.lower(), host


def _read(msg: Message) -> _Read:
    rd = _Read()
    subject = _chars(_s(getattr(msg, "subject", ""), MAX_FIELD))
    subject = _TAG.sub(" ", subject)
    for _ in range(6):
        m = _SUBJECT_PREFIX.match(subject)
        if not m:
            break
        if m.group(1).lower() in ("fw", "fwd", "tr", "wg"):
            rd.is_forward = True
        else:
            rd.is_reply = True
        subject = subject[m.end():]
    rd.subject = _flow(subject).replace("\n", " ")
    body = _s(getattr(msg, "body", ""), MAX_BODY + 1)
    rd.truncated = len(body) > MAX_BODY - 1 or len(body) > MAX_TEXT * 4
    plain = _plain(body)
    newest, forwarded = _split_newest(plain)
    if forwarded:
        rd.is_forward = True
    elif rd.is_forward:
        # Forwarded by subject with no marker: all of it is someone else's words.
        newest, forwarded = "", newest
    if len(newest) > MAX_TEXT:
        rd.truncated = True
    rd.newest = _flow(newest)
    rd.forwarded = _flow(forwarded) if forwarded else ""
    rd.display, rd.addr, rd.host = _sender_parts(_s(getattr(msg, "sender", ""), MAX_FIELD))
    return rd


# ------------------------------------------------------------------- matching

# Words that say what kind of body a company is, not which one.
_SUFFIX = {
    "ltd", "limited", "llp", "plc", "group", "careers", "inc", "incorporated", "llc", "lp", "co", "company",
    "corp", "corporation", "holdings", "uk", "international", "global", "gmbh", "ag", "sa", "nv", "bv",
    "recruitment", "jobs", "the",
}

# One-word names that are also ordinary words. On their own in running text
# they prove nothing; the full name, the sender name or the domain has to match.
_COMMON = {
    "man", "next", "shell", "apple", "reed", "hays", "target", "gap", "boots", "three", "sky", "virgin",
    "orange", "shelter", "compass", "bloom", "monday", "indeed", "homes", "home", "trust", "castle", "story",
    "capital", "first", "one", "national", "general", "direct", "partners", "property", "estates", "savings",
    "bank", "house", "centre", "office", "team", "people", "talent", "work", "job", "career", "real", "estate",
    "finance", "credit", "investment", "investments", "management", "advisors", "associates", "solutions",
    "services", "consulting", "research", "london", "british", "united", "royal", "standard", "legal", "prime",
    "core", "alpha", "beta", "delta", "omega", "summit", "apex", "pioneer", "frontier", "legacy", "unity",
    "trinity", "liberty", "heritage", "anchor", "beacon", "bridge", "harbour", "haven", "oak", "stone", "rock",
    "hill", "lake", "river", "green", "blue", "red", "black", "white", "gold", "silver", "hello", "welcome",
    "focus", "vision", "future", "progress", "interview", "offer", "test", "role", "position", "application",
    "analyst", "manager", "associate", "graduate", "collective", "square", "circle", "point", "link", "wise",
    "open", "active", "smart", "simple", "clear", "bright", "fresh", "pure", "true", "best", "great",
}

# Senders that carry mail for many employers: the domain says nothing about who.
_ATS_EXACT = {
    "lever", "shl", "sova", "reed", "gem", "adp", "ukg", "sap", "csod", "otta", "icims", "taleo", "ashby",
    "tal", "harri", "eploy", "willo", "mettl", "sonru", "angel", "oleeo",
}
_ATS_PREFIX = (
    "workable", "greenhouse", "workday", "myworkday", "ashbyhq", "teamtailor", "smartrecruiters",
    "successfactors", "bamboohr", "pinpoint", "avature", "hirevue", "pymetrics", "testgorilla",
    "cappfinity", "sovaassess", "amberjack", "jobvite", "recruitee", "breezyhr", "jazzhr", "applytojob",
    "bullhorn", "peoplehr", "personio", "hibob", "arcticshores", "criteriacorp", "kornferry", "talentq",
    "codility", "hackerrank", "modernhire", "sparkhire", "vidcruiter", "calendly", "jobtrain", "tribepad",
    "hireserve", "webrecruit", "oraclecloud", "dayforce", "cornerstone", "lumesse", "talentlink",
    "eightfold", "phenom", "jobadder", "vincere", "logicmelon", "broadbean", "linkedin", "indeed",
    "totaljobs", "glassdoor", "efinancialcareers", "cvlibrary", "monster", "ziprecruiter", "adzuna",
    "welcometothejungle", "brightnetwork", "targetjobs", "gradcracker", "milkround", "ratemyplacement",
    "joinhandshake", "handshake", "wellfound", "shlonline", "shlglobal", "icimsmail", "levermail",
    "applicantstack", "zohorecruit", "recruiterbox", "freshteam", "comeet", "trakstar", "networxrecruit",
    "changeworknow", "thomasinternational", "testpartnership", "assessmentday", "jobsite", "cwjobs",
)
_FREEMAIL = {
    "gmail", "googlemail", "outlook", "hotmail", "live", "yahoo", "ymail", "icloud", "me", "mac", "aol",
    "proton", "protonmail", "pm", "gmx", "mail", "msn", "btinternet", "sky", "virginmedia", "talktalk",
    "zoho", "fastmail", "hey", "google", "microsoft",
}
_TEST_PLATFORMS = (
    "hirevue", "shl", "pymetrics", "testgorilla", "cappfinity", "sova", "amberjack", "arcticshores",
    "criteriacorp", "kornferry", "talentq", "codility", "hackerrank", "modernhire", "sparkhire",
    "vidcruiter", "willo", "mettl", "sonru", "thomasinternational", "testpartnership", "assessmentday",
)
_SECOND_LEVEL = {"co", "com", "org", "ac", "gov", "net", "ltd", "plc", "me", "edu", "nhs", "sch"}
_DOMAIN_TAILS = {
    "", "group", "ltd", "llp", "plc", "uk", "careers", "jobs", "hr", "recruitment", "global",
    "international", "bank", "capital", "co", "inc", "mail", "email", "talent", "team", "hq", "online",
}


def _registrable(host: str) -> tuple[str, str]:
    """(registrable domain, its main label): mail.cluttons.co.uk -> (cluttons.co.uk, cluttons)."""
    labels = [l for l in host.lower().strip(".").split(".") if l]
    if not labels:
        return "", ""
    if len(labels) == 1:
        return labels[0], labels[0]
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        return ".".join(labels[-3:]), labels[-3]
    return ".".join(labels[-2:]), labels[-2]


def _shared_sender(host: str) -> bool:
    """True for applicant-tracking systems, job boards and free mail."""
    if not host:
        return True
    domain, label = _registrable(host)
    flat = label.replace("-", "")
    if flat in _ATS_EXACT or flat in _FREEMAIL:
        return True
    if domain in ("tal.net", "lever.co", "reed.co.uk", "cv-library.co.uk"):
        return True
    return any(flat.startswith(p) for p in _ATS_PREFIX)


def _test_platform(host: str) -> bool:
    flat = _registrable(host)[1].replace("-", "")
    return any(flat == p or (len(p) > 4 and flat.startswith(p)) for p in _TEST_PLATFORMS)


def _words(text: str) -> str:
    """Text as plain words separated by single spaces, accents and punctuation gone. Case kept."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("&", " and ").replace("'", "")
    text = re.sub(r"[\W_]+", " ", text)
    return " ".join(text.split())


class _Key:
    """What to look for to recognise one tracker entry."""

    def __init__(self, entry: Any) -> None:
        self.id = str(getattr(entry, "id", "") or "")
        self.company = str(getattr(entry, "company", "") or "")
        self.role = str(getattr(entry, "role", "") or "")
        tokens = _words(self.company).lower().split()
        core = list(tokens)
        while len(core) > 1 and core[0] == "the":
            core = core[1:]
        while len(core) > 1 and core[-1] in _SUFFIX:
            core = core[:-1]
        self.full = " ".join(tokens)
        self.core = " ".join(core)
        single = len(core) == 1
        self.weak_core = single and (len(core[0]) < 4 or core[0] in _COMMON)
        phrases = []
        if self.full and len(self.full) >= 3 and not (len(tokens) == 1 and self.weak_core):
            phrases.append(self.full)
        if self.core and self.core != self.full and not self.weak_core:
            phrases.append(self.core)
        self.phrases = phrases
        self.name_phrases = [p for p in dict.fromkeys([self.full, self.core]) if len(p) >= 3]
        joined = "".join(core)
        variants = {joined, "".join(t for t in core if t != "and"), "".join(tokens)}
        self.domain_names = {v for v in variants if len(v) >= 3}
        role_words = _words(self.role).lower()
        roles = [role_words] if role_words else []
        head = re.split(r"\s[-|/]\s|[,(]", self.role, maxsplit=1)[0]
        head_words = _words(head).lower()
        if head_words and head_words != role_words and len(head_words.split()) >= 2:
            roles.append(head_words)
        self.roles = roles
        self.url_domain = ""
        m = re.match(r"^[a-z][a-z0-9+.\-]*://([^/\s?#:@]+)", str(getattr(entry, "url", "") or "").strip(), re.I)
        if m:
            host = m.group(1).lower()
            if not _shared_sender(host):
                self.url_domain = _registrable(host)[0]

    def domain_hit(self, host: str) -> bool:
        if not host or _shared_sender(host):
            return False
        flat = _registrable(host)[1].replace("-", "")
        for name in self.domain_names:
            if flat.startswith(name) and flat[len(name):] in _DOMAIN_TAILS:
                return True
        return False


def _phrase_at(low: str, cased: str, phrase: str, need_capital: bool) -> bool:
    """True if `phrase` appears as whole words; optionally only where it is capitalised."""
    needle = " " + phrase + " "
    hay = " " + low + " "
    pos = hay.find(needle)
    if pos < 0:
        return False
    if not need_capital or len(low) != len(cased):
        return True
    while pos >= 0:
        if cased[pos:pos + 1].isupper() or cased[pos:pos + 1].isdigit():
            return True
        pos = hay.find(needle, pos + 1)
    return False


@dataclass
class _Match:
    entry_id: str | None = None
    how: str = "no match"
    strength: str = "none"          # strong | weak | none | ambiguous
    rivals: list[str] = field(default_factory=list)   # entry ids it could not choose between


def _entry_map(entries: Any) -> dict[str, Any]:
    if isinstance(entries, dict):
        items = list(entries.values())
    else:
        try:
            items = list(entries or [])
        except TypeError:
            items = []
    out: dict[str, Any] = {}
    for e in items:
        ident = getattr(e, "id", None)
        if isinstance(ident, str) and ident and hasattr(e, "status"):
            out[ident] = e
    return out


def _label(entry: Any, with_role: bool = False) -> str:
    """A tracker entry's name, safe to show."""
    name = _safe(str(getattr(entry, "company", "") or "this company"), 40)
    if with_role:
        role = _safe(str(getattr(entry, "role", "") or ""), 30)
        if role:
            return f"{name} ({role})"
    return name


def _match(rd: _Read, ents: dict[str, Any], keys: dict[str, _Key] | None = None) -> _Match:
    if not ents:
        return _Match()
    if keys is None:
        keys = {eid: _Key(e) for eid, e in ents.items()}
    sender_domain = "" if _shared_sender(rd.host) else _registrable(rd.host)[0]
    disp_low = _words(rd.display).lower()
    subj_cased = _words(rd.subject)
    subj_low = subj_cased.lower()
    body_source = rd.newest + ("\n" + rd.forwarded if rd.forwarded else "")
    body_cased = _words(body_source)
    body_low = body_cased.lower()

    scored: list[tuple[int, int, int, _Key, str]] = []   # (tier, score, role score, key, how)
    for eid, key in keys.items():
        if not key.full:
            continue
        identity = 0
        how = ""
        if key.domain_hit(rd.host):
            identity, how = 6, "sender domain"
        elif key.url_domain and sender_domain and key.url_domain == sender_domain:
            identity, how = 6, "sender matches the posting site"
        elif disp_low and any(_phrase_at(disp_low, disp_low, p, False) for p in key.name_phrases):
            identity, how = 5, "sender name"
        in_subject = any(_phrase_at(subj_low, subj_cased, p, True) for p in key.phrases)
        in_body = any(_phrase_at(body_low, body_cased, p, True) for p in key.phrases)
        if not (identity or in_subject or in_body):
            continue
        if not how:
            how = "company named in the subject" if in_subject else "company named in the mail"
        tier = 3 if identity else (2 if in_subject else 1)
        score = identity + (5 if in_subject else 0) + (4 if in_body else 0)
        role_score = 0
        for role in key.roles:
            if _phrase_at(subj_low, subj_cased, role, False) or _phrase_at(body_low, body_cased, role, False):
                role_score = max(role_score, len(role.split()))
        scored.append((tier, score, role_score, key, how))

    if not scored:
        # No company evidence. A long, specific role title alone is a weak lead.
        leads = []
        for eid, key in keys.items():
            for role in key.roles[:1]:
                if len(role.split()) >= 3 and (_phrase_at(subj_low, subj_cased, role, False)
                                               or _phrase_at(body_low, body_cased, role, False)):
                    leads.append(key)
        if len(leads) == 1:
            return _Match(leads[0].id, "role title only", "weak")
        return _Match()

    # Group by company: two roles at one employer are one company, two candidates.
    groups: dict[str, list[tuple[int, int, int, _Key, str]]] = {}
    for row in scored:
        groups.setdefault(row[3].core, []).append(row)
    ranked = sorted(groups.values(), key=lambda rows: (-max(r[0] for r in rows), -max(r[1] for r in rows)))
    top = ranked[0]
    if len(ranked) > 1:
        top_tier = max(r[0] for r in top)
        rivals = [g for g in ranked[1:] if max(r[0] for r in g) == top_tier]
        # A longer name that contains the shorter one is the better reading, not a rival.
        top_name = top[0][3].core
        real_rivals = []
        for g in rivals:
            other = g[0][3].core
            if (" " + other + " ") in (" " + top_name + " "):
                continue
            if (" " + top_name + " ") in (" " + other + " "):
                top, top_name = g, other
                continue
            real_rivals.append(g)
        if real_rivals:
            pair = [top[0][3]] + [g[0][3] for g in real_rivals[:1]]
            names = " or ".join(_safe(k.company, 40) for k in pair)
            return _Match(None, f"ambiguous: {names}", "ambiguous", [k.id for k in pair])
    if len(top) == 1:
        return _Match(top[0][3].id, top[0][4], "strong")
    best_role = max(r[2] for r in top)
    winners = [r for r in top if r[2] == best_role]
    if best_role > 0 and len(winners) == 1:
        return _Match(winners[0][3].id, winners[0][4] + ", role title", "strong")
    pair = [r[3] for r in (winners if len(winners) > 1 else top)][:2]
    names = " or ".join(_safe(k.role, 34) or "untitled role" for k in pair)
    return _Match(None, f"ambiguous: {_safe(pair[0].company, 40)} - {names}", "ambiguous", [k.id for k in pair])


def match_entry(msg: Message, entries: Any) -> tuple[str | None, str]:
    """(entry id, how it matched). (None, "ambiguous: ...") when two fit equally."""
    m = _match(_read(_tidy(msg)), _entry_map(entries))
    return m.entry_id, m.how


# -------------------------------------------------------------- classification

def _rx(*patterns: str) -> tuple[re.Pattern, ...]:
    return tuple(re.compile(p, re.I) for p in patterns)


# -- not about an application at all

_ALERT_SUBJECT = re.compile(
    r"\bjob\s+alerts?\b|\bjobs?\s+(?:you\s+(?:may|might)|for\s+you|matching|similar\s+to|like\s+this|near\s+you|"
    r"recommendations?|digest)\b|\bnew\s+(?:jobs|roles|vacancies|opportunities)\b|"
    r"\b\d+\+?\s+(?:new\s+)?(?:jobs|roles|vacancies|opportunities)\b|\brecommended\s+(?:jobs?|roles?|for\s+you)\b|"
    r"\b(?:is|are)\s+hiring\b|\bhiring\s+now\b|\b(?:daily|weekly|monthly)\s+(?:digest|jobs|round-?up|newsletter|bulletin)\b|"
    r"\bnewsletter\b|\btop\s+(?:jobs|picks|roles)\b|\broles\s+you\s+(?:may|might)\b|\bapply\s+now\b|"
    r"\bsaved\s+search\b|\blatest\s+(?:jobs|roles|vacancies)\b", re.I)
_ALERT_BODY = _rx(
    r"\bjob\s+alerts?\b", r"\bjobs?\s+you\s+(?:may|might)\s+(?:like|be\s+interested)", r"\bjobs?\s+for\s+you\b",
    r"\bnew\s+(?:jobs|roles|vacancies)\b", r"\brecommended\s+(?:jobs|roles)\b", r"\bjobs\s+(?:matching|similar\s+to)\b",
    r"\bsee\s+all\s+jobs\b", r"\bview\s+all\s+(?:jobs|roles|vacancies)\b", r"\bbased\s+on\s+your\s+(?:profile|search|preferences)\b",
    r"\b(?:is|are)\s+hiring\b", r"\bsaved\s+search\b", r"\broles\s+you\s+(?:may|might)\b", r"\bsimilar\s+jobs\b",
)
_ALERT_LISTING = re.compile(r"\bapply\s+now\b|\bview\s+(?:job|role|vacancy)\b|\bquick\s+apply\b|\beasy\s+apply\b|\bsee\s+job\b", re.I)
_ALERT_SENDER = re.compile(
    r"^(?:job-?alerts?|jobs-listings|newsletters?|marketing|digest|recommendations|promo(?:tions)?|news|"
    r"insights|events|webinars?)(?:[-+._].*)?$", re.I)
_MARKETING = _rx(
    r"\bunsubscribe\b", r"\bview\s+(?:this\s+)?(?:email\s+|message\s+)?in\s+(?:your\s+|a\s+)?browser\b",
    r"\b(?:email|communication|subscription|marketing)\s+preferences\b", r"\bnewsletter\b", r"\bwebinar\b",
    r"\bread\s+more\b", r"\bsponsored\b", r"\b\d{1,2}%\s+off\b",
    r"\byou\s+are\s+receiving\s+this\s+(?:email|message)\s+because\b",
    r"\bour\s+latest\s+(?:insights?|research|report|news|blog|thinking)\b",
    r"\bmarket\s+(?:update|report|commentary|insights?|outlook)\b", r"\bregister\s+(?:now|today|here)\b",
    r"\bpodcast\b", r"\bblog\b", r"\bforward\s+to\s+a\s+friend\b", r"\bopt\s+out\b", r"\bmailing\s+list\b",
)
_ACCOUNT = re.compile(
    r"\b(?:reset|forgot(?:ten)?|change)\s+(?:your\s+)?password\b|\bpassword\s+reset\b|"
    r"\bverif(?:y|ication\s+of)\s+(?:your\s+)?(?:email|account|identity)\b|\bverification\s+code\b|"
    r"\bone[- ]time\s+(?:pass(?:code|word)|code)\b|\bconfirm\s+your\s+email(?:\s+address)?\b|"
    r"\bsecurity\s+(?:alert|code|notification)\b|\bnew\s+sign[- ]in\b|\bactivate\s+your\s+account\b|"
    r"\baccount\s+(?:has\s+been\s+)?created\b|\bsign[- ]in\s+attempt\b", re.I)

# -- sentence context

_SENT_END = re.compile(r"[.!?](?=\s)|\n")
_BENIGN_IF = re.compile(
    r"\bif\s+(?:you\s+(?:have|need|require)\s+(?:any|further|more)|"
    r"you\s+(?:would\s+like|wish|want)\s+(?:to\s+(?:discuss|know|speak|talk|ask|chat)|any|further|more)|"
    r"there\s+is\s+anything|that\s+(?:works|suits|is)|this\s+(?:works|suits|is)|convenient|possible|so)\b"
    r"[^,.;!?\n]{0,60}", re.I)
_COND = re.compile(
    r"\b(?:if|unless|whether|assum\w+|in\s+the\s+event|in\s+case|should\s+(?:you|your|we)|"
    r"may\s+(?:be|also|have|need|wish|not|then|ask|invite|require|contact|receive)|might|those\s+who|"
    r"(?:candidates|applicants|anyone|people)\s+who|"
    r"(?:successful|shortlisted|selected|suitable|unsuccessful)\s+(?:candidates|applicants)|"
    r"only\s+(?:successful|shortlisted)|(?:does|do|did)\s+not\s+mean|typically|usually|normally|generally|"
    r"were\s+to|otherwise|please\s+consider|presum\w+|take\s+it\s+that|treat\s+(?:this|your))\b", re.I)
_COND_POST = re.compile(
    r"[^.!?\n]{0,80}\b(?:if\s+(?:you|we|your)\b(?!\s+(?:have\s+any|need|require|would\s+like|wish|prefer|"
    r"are\s+unable|cannot|are\s+still|remain|can\s+not|have\s+questions))|unless\b|should\s+you\s+be\b)", re.I)
_NEG = re.compile(r"\b(?:not|no|no\s+longer|unable|cannot|never|without|rather\s+than|instead\s+of|neither|nor)\b", re.I)
_CLAUSE = re.compile(r"[,;:]|\bbut\b|\bhowever\b|\band\b|\bso\b", re.I)
_GENERIC = re.compile(r"\b(?:candidates|applicants)\b", re.I)
_UNTIL = re.compile(r"\b(?:until|till|once|when|after|before|as\s+soon\s+as)\b", re.I)
_REJECT_POST = re.compile(r"[^.!?\n]{0,60}\b(?:until|unless|without|yet)\b", re.I)
_FIXABLE = re.compile(
    r"\b(?:incomplete|missing|upload|re-?submit|resend|provide\s+(?:us\s+with\s+)?(?:your|proof|evidence)|"
    r"in\s+order\s+to\s+(?:proceed|continue|progress)|log\s?in\s+(?:and|to)\s+complete|"
    r"please\s+(?:send|supply|attach)\s+(?:us\s+)?(?:your|a|an|the|proof|evidence))\b", re.I)


def _not_fixable(text: str, m: re.Match) -> bool:
    """A "no" followed by what he must send to fix it is not a no."""
    return not _FIXABLE.search(text[max(0, m.start() - 120):m.end() + 220])


def _around(text: str, start: int, end: int, back: int = 240, fwd: int = 200) -> tuple[str, str]:
    """The rest of the sentence before and after a hit."""
    pre = text[max(0, start - back):start]
    cut = -1
    for m in _SENT_END.finditer(pre):
        cut = m.end()
    if cut >= 0:
        pre = pre[cut:]
    post = text[end:end + fwd]
    m = _SENT_END.search(post)
    if m:
        post = post[:m.start()]
    return pre, post


def _scan(patterns: Iterable[re.Pattern], text: str, *, neg: bool = True, extra: re.Pattern | None = None,
          post_guard: re.Pattern | None = None, generic: bool = False,
          accept: Any = None) -> tuple[list[tuple[int, int]], int]:
    """Hits that are plain statements, and how many were negated.

    A hit is dropped when its sentence makes it conditional ("if you are
    shortlisted we will invite you...") or general ("successful candidates
    will..."). It is counted as negated when its clause denies it.
    """
    live: list[tuple[int, int]] = []
    negated = 0
    for pattern in patterns:
        for m in pattern.finditer(text):
            if len(live) >= 40:
                return live, negated
            if accept is not None and not accept(text, m):
                continue
            pre, post = _around(text, m.start(), m.end())
            lead = _BENIGN_IF.sub(" ", pre + " " + m.group(0))
            if _COND.search(lead) or (extra is not None and extra.search(_BENIGN_IF.sub(" ", pre))):
                continue
            if _COND_POST.match(post) or (post_guard is not None and post_guard.match(post)):
                continue
            if generic and (_GENERIC.search(pre) or _GENERIC.search(post[:60])):
                continue
            if neg:
                clause = _CLAUSE.split(pre)[-1]
                if _NEG.search(clause) or _NEG.search(pre[-25:]) or _NEG.search(m.group(0)):
                    negated += 1
                    continue
            live.append((m.start(), m.end()))
    return live, negated


def _blank(text: str, spans: Iterable[tuple[int, int]]) -> str:
    chars = None
    for s, e in spans:
        if chars is None:
            chars = list(text)
        for i in range(s, min(e, len(chars))):
            chars[i] = " "
    return text if chars is None else "".join(chars)


def _near(text: str, spans: Iterable[tuple[int, int]], pattern: re.Pattern, back: int = 160, fwd: int = 220) -> bool:
    return any(pattern.search(text[max(0, s - back):e + fwd]) for s, e in spans)


def _same_sentence(text: str, spans: Iterable[tuple[int, int]], pattern: re.Pattern) -> bool:
    for s, e in spans:
        pre, post = _around(text, s, e)
        if pattern.search(pre + text[s:e] + post):
            return True
    return False


# -- a stage already behind him is not an invitation to it

_PAST_STAGE = _rx(
    r"\bthank(?:s|\s+you)\s+(?:\w+\s+){0,2}?for\s+(?:completing|taking|sitting|submitting|finishing|doing)\s+"
    r"(?:the\s+|your\s+|our\s+|an?\s+|this\s+)?(?:\w+[\s-]+){0,3}?(?:assessments?|tests?|video\s+interview|"
    r"questionnaires?|exercises?|case\s+study|challenges?)\b",
    r"\bthank(?:s|\s+you)\s+(?:\w+\s+){0,2}?for\s+(?:attending|coming\s+(?:in\s+)?(?:to|for)|joining|taking\s+part\s+in|"
    r"participating\s+in)\s+(?:the\s+|your\s+|our\s+|an?\s+|us\s+(?:for|at)\s+(?:the\s+|an?\s+|our\s+)?)?"
    r"(?:\w+[\s-]+){0,3}?(?:interviews?|assessment\s+(?:centre|center|day)|call|meeting|session|event)\b",
    r"\breceived\s+your\s+(?:completed\s+)?(?:assessments?|tests?|results|responses|video\s+interview)\b",
    r"\b(?:following|after|further\s+to|since|feedback\s+(?:on|from|following))\s+(?:your|the|our)\s+(?:recent\s+)?"
    r"(?:\w+[\s-]+){0,2}?(?:interviews?|assessment\s+(?:centre|center|day)|assessments?|tests?|calls?|conversation|"
    r"meeting|discussion)\b",
    r"\byou\s+(?:have\s+)?(?:recently\s+|now\s+|successfully\s+)?(?:completed|attended|passed|sat|took|finished)\s+"
    r"(?:the\s+|your\s+|our\s+|an?\s+)?(?:\w+[\s-]+){0,3}?(?:interviews?|assessment\s+(?:centre|center|day)|"
    r"assessments?|tests?)\b",
    r"\b(?:great|good|lovely|pleasure|nice)\s+(?:to\s+)?(?:meet|meeting|speak|speaking|talk|talking)\s+"
    r"(?:to\s+|with\s+)?you\b",
)
_THEY_WILL = re.compile(
    r"\b(?:we|i|the\s+team|someone|a\s+member\s+of)\b[^.!?\n]{0,40}\b(?:be\s+in\s+touch|review|let\s+you\s+know|"
    r"contact\s+you|get\s+back|come\s+back|update\s+you|respond)\b", re.I)

# -- rejection: explicit wording about his application only

_REJECT_NEG = _rx(   # carry their own "not"
    r"\bnot\s+(?:to\s+)?(?:be\s+|been\s+)?(?:able\s+to\s+)?(?:progress\w*|proceed\w*|mov\w+|tak\w+|pursu\w+|"
    r"continu\w+|advanc\w+|carry\w*)\s+(?:forward\s+|ahead\s+|on\s+)?(?:with\s+)?"
    r"(?:your\s+(?:application|candidacy|candidature)|"
    r"you\s+(?:any\s+)?(?:forward|further|to\s+the\s+next\s+(?:stage|round|step|phase)))",
    r"\bunable\s+to\s+(?:progress|proceed\s+with|take|move\s+forward\s+with|advance|pursue|continue\s+with|consider)\s+"
    r"your\s+(?:application|candidacy|candidature)",
    r"\bnot\s+(?:been\s+)?successful\s+(?:on\s+this\s+occasion|this\s+time|at\s+this\s+(?:time|stage)|"
    r"in\s+(?:your|this)\s+application)",
    r"\b(?:you|your\s+application|your\s+candidacy|application)\b[^.!?\n]{0,50}?\b(?:not\s+(?:been\s+)?successful|"
    r"not\s+(?:been\s+)?(?:shortlisted|selected))\b",
    r"\bnot\s+(?:been\s+)?(?:shortlisted|selected)\s+(?:for|to)\b",
    r"\b(?:application|you|candidacy)\b[^.!?\n]{0,40}?\bno\s+longer\s+(?:being\s+)?(?:considered|under\s+consideration)\b",
    r"\bdecided\s+not\s+to\s+(?:progress|proceed|move\s+forward|take|pursue|continue|advance|shortlist|invite)\b"
    r"[^.!?\n]{0,40}?\b(?:you|your)\b",
    r"\b(?:will|would|shall|can|are)\s*not\s+(?:be\s+)?(?:offering|inviting|shortlisting|interviewing)\s+you\b",
    r"\b(?:unable|not\s+able|not\s+in\s+a\s+position)\s+to\s+offer\s+you\s+(?:an?\s+|the\s+|this\s+)?"
    r"(?:position|role|job|place|post)\b",
)
_REJECT_POS = _rx(
    r"\bunsuccessful\s+(?:on\s+this\s+occasion|this\s+time|at\s+this\s+(?:time|stage)|in\s+your\s+application|"
    r"with\s+your\s+application)",
    r"\b(?:application|candidacy)\s+(?:for\b[^.!?\n]{0,60}?)?(?:has\s+been|was|is|has\s+proved|has\s+proven|"
    r"has\s+unfortunately\s+been|has\s+sadly\s+been)\s+unsuccessful\b",
    r"\byou\s+(?:have\s+(?:unfortunately\s+|sadly\s+)?been|were|are)\s+unsuccessful\b",
    r"\b(?:mov\w+|proceed\w*|progress\w*|go\w*|continu\w+)\s+(?:forward\s+|ahead\s+)?with\s+"
    r"(?:an?other|other|different|alternative)\s+(?:candidates?|applicants?)\b",
    r"\bpursu\w+\s+(?:an?other|other|different|alternative)\s+(?:candidates?|applicants?)\b",
    r"\bother\s+(?:candidates?|applicants?)\s+whose\b",
)
_REJECT_FILLED = _rx(
    r"\b(?:position|role|vacancy|post|job)\s+(?:has|have)\s+(?:now\s+|already\s+|since\s+|unfortunately\s+)?been\s+filled\b",
)
_SOFT_NO = _rx(
    r"\bregret\w*\b", r"\bafter\s+careful\s+(?:consideration|review)\b",
    r"\bwish\s+you\b[^.!?\n]{0,40}\b(?:search|career|future|endeavou?rs)\b", r"\bon\s+this\s+occasion\b",
    r"\bkeep\s+your\s+(?:cv|details|resume|application)\s+on\s+(?:file|record)\b",
    r"\b(?:high|large)\s+(?:volume|number|calibre|standard)\s+of\s+(?:applica|candidates)", r"\bdisappoint\w*\b",
    r"\bnot\s+the\s+(?:news|outcome)\b",
    r"\b(?:position|role|vacancy)\s+(?:has\s+been|is|has\s+now\s+been)\s+(?:closed|withdrawn|cancelled|on\s+hold|put\s+on\s+hold)\b",
    r"\bunable\s+to\s+offer\s+you\b", r"\bfuture\s+(?:vacancies|opportunities|openings|roles)\b",
)
_DECISION = _rx(
    r"\bdifferent\s+direction\b", r"\bnot\s+(?:the|a|an)\s+(?:right\s+|good\s+|suitable\s+|strong\s+)?(?:fit|match)\b",
    r"\bdecided\s+(?:to|not|that|against)\b", r"\bother\s+(?:candidates|applicants)\b", r"\bmore\s+closely\b",
    r"\bstronger\s+(?:pool|field|candidates|applicants)\b", r"\bdifficult\s+decision\b", r"\bbest\s+of\s+luck\b",
    r"\bgood\s+luck\s+(?:in|with)\s+your\s+(?:search|future|career)\b",
    r"\bnot\s+(?:be\s+)?(?:moving|proceeding|progressing|taking|going)\b", r"\bat\s+this\s+time\b",
    r"\bnot\s+(?:been\s+)?successful\b", r"\bunsuccessful\b", r"\bdeclin\w+\b", r"\bno\s+longer\b",
)
_UNFORTUNATELY = re.compile(r"\bunfortunately\b|\bsadly\b|\bregrettably\b|\bsorry\s+to\b|\bbad\s+news\b", re.I)

# -- offer: explicit wording only

_OFFER_DIRECT = _rx(
    r"\b(?:pleased|delighted|happy|thrilled|excited|glad|proud)\s+to\s+(?:be\s+able\s+to\s+)?(?:formally\s+|now\s+)?offer\s+you\b",
    r"\b(?:would|will)\s+like\s+to\s+(?:formally\s+)?offer\s+you\b",
    r"\bwe\s+are\s+(?:formally\s+|now\s+)?offering\s+you\s+(?=the\b)",
)
_OFFER_OBJECT = re.compile(
    r"\b(?:position|role|job|post|employment|place\s+on|internship|placement|contract|traineeship|apprenticeship|"
    r"programme|program|scheme)\b", re.I)
_OFFER_NOT_OBJECT = re.compile(
    r"\b(?:interview|assessment|test|call|chat|slot|meeting|opportunity|chance|feedback|invitation|discussion|"
    r"conversation|tour|visit|adjustments?|support|help|advice|guidance|session|day|event|webinar|stage|round|"
    r"discount|trial|alternative|another)\b", re.I)
_OFFER_NOUN = _rx(
    r"\boffer\s+of\s+(?:employment|(?:a|the)\s+(?:position|role|job))\b",
    r"\b(?:formal|conditional|unconditional|verbal|written|contingent)\s+offer\b", r"\boffer\s+letter\b",
    r"\b(?:job|employment)\s+offer\b",
    r"\b(?:make|making|made|extend|extending|extended)\s+(?:you\s+|to\s+you\s+)?an?\s+(?:formal\s+|conditional\s+)?offer\b",
    r"\b(?:accept|accepting|sign|signing|decline)\s+(?:the|this|our|your)\s+offer\b",
    r"\byour\s+offer\b(?!\s+(?:to\b|for\s+help|of\s+(?!employment|(?:a|the)\s+(?:position|role|job)\b)))",
)
_OFFER_AFFIRM = re.compile(
    r"\b(?:pleased|delighted|happy|thrilled|excited|glad|congratulations|attached|enclosed|please\s+find|herewith|"
    r"confirm\w*|accept\w*|sign\w*|we\s+are\s+making|we\s+have\s+made|would\s+like\s+to\s+(?:make|extend))\b", re.I)
_OFFER_GUARD = re.compile(
    r"\b(?:any|before|prior\s+to|once|when|where|until|unless|successful\s+(?:candidates?|applicants?)|candidates|"
    r"applicants|typically|usually|normally)\b", re.I)


def _offer_object(text: str, m: re.Match) -> bool:
    """"offer you" only counts when what is offered is the job itself."""
    tail = text[m.end():m.end() + 90]
    cut = _SENT_END.search(tail)
    if cut:
        tail = tail[:cut.start()]
    return bool(_OFFER_OBJECT.search(tail)) and not _OFFER_NOT_OBJECT.search(tail)


def _offer_affirmed(text: str, m: re.Match) -> bool:
    pre, post = _around(text, m.start(), m.end())
    # The warm word has to be outside the phrase itself: "asked to accept the offer" affirms nothing.
    clause = re.split(r"\band\b|\bbut\b|[,;:]", post[:60], maxsplit=1)[0]
    return bool(_OFFER_AFFIRM.search(pre + " | " + post)) and not _OFFER_NOT_OBJECT.search(clause)


# -- tests

_ONDEMAND = _rx(
    r"\b(?:on[- ]demand|pre[- ]recorded|recorded|one[- ]way|asynchronous|automated|digital|self[- ]recorded)\s+"
    r"(?:video\s+)?interview\b",
    r"\bhirevue\b[^.!?\n]{0,60}?\binterview\b|\binterview\b[^.!?\n]{0,60}?\bhirevue\b",
    r"\b(?:complete|record|submit|finish)\s+(?:the|your|our|an?|this)\s+(?:\w+[\s-]+){0,2}?video\s+interview\b",
    r"\bvideo\s+interview\b[^.!?\n]{0,80}?\b(?:in\s+your\s+own\s+time|at\s+a\s+time\s+(?:that\s+)?(?:suits|convenient)|"
    r"record\w*|deadline|within\s+\d+|to\s+complete|be\s+completed|expires?)\b",
    r"\bvideo\s+(?:assessment|questionnaire)\b", r"\brecord\s+your\s+(?:answers|responses|video)\b",
)
_VIDEO_INTERVIEW = re.compile(r"\bvideo\s+interview\b", re.I)
_TEST_DO = _rx(
    r"\b(?:complete|completing|take|taking|sit|sitting|undertake|finish|start|begin|access|attempt)\s+"
    r"(?:the\s+|an?\s+|our\s+|your\s+|this\s+|these\s+|two\s+|three\s+|both\s+|some\s+|\d+\s+)?(?:following\s+)?"
    r"(?:\w+[\s-]+){0,3}?(?:assessments?|tests?|case\s+study|challenges?)\b",
)
_TEST_TOPIC = _rx(
    r"\b(?:online|psychometric|numerical|verbal|logical|aptitude|cognitive|situational|technical|skills?|"
    r"game[- ]based|ability|reasoning|excel|modelling|modeling|written|coding|inductive|deductive|"
    r"critical\s+thinking)\s+(?:reasoning\s+|judge?ment\s+|strengths?\s+|ability\s+)?"
    r"(?:assessments?|tests?|exercises?|challenges?)\b",
    r"\bpsychometric\b", r"\bsituational\s+judge?ment\b",
    r"\b(?:personality|behaviou?ral|strengths)\s+(?:questionnaire|assessment)\b",
    r"\bassessment\s+(?:link|invitation|invite|platform|portal)\b", r"\byour\s+(?:\w+\s+)?(?:assessments?|tests?)\b",
    r"\btake[- ]home\s+(?:task|test|exercise|assignment)\b",
)
_EV_TEST = re.compile(      # may sit a sentence away
    r"\b(?:invite\s+you|inviting\s+you|you\s+(?:are|have\s+been)\s+invited|"
    r"please\s+(?:complete|take|sit|access|start|begin|record|submit|log\s?in)|"
    r"would\s+like\s+you\s+to|you\s+(?:will\s+)?(?:need|have|must|should)\s+to\s+(?:complete|take|sit)|"
    r"you\s+are\s+(?:required|asked)\s+to|has\s+been\s+(?:sent|assigned|issued))\b", re.I)
_EV_TEST_SAME = re.compile(  # only counts in the same sentence
    r"\b(?:click\s+(?:here|the|on|below)|link|log\s?in|deadline|within\s+\d|next\s+(?:step|stage)|"
    r"is\s+(?:now\s+)?(?:available|ready|open|waiting)|reminder|you\s+have\s+\d|expires?|due\s+(?:by|on))\b", re.I)

# -- interviews

_CENTRE = _rx(r"\bassessment\s+(?:centre|center|day)\b", r"\bselection\s+day\b", r"\bsuperday\b")
_NOT_A_STAGE = r"(?!\s+(?:skills|tips|techniques|workshop|webinar|training|preparation|prep|guide|coaching|practice|scheduler|coordinator)\b)"
_STAGE = (r"(?:interview|assessment\s+(?:centre|center|day)|phone\s+screen|screening\s+call|call|chat|conversation|"
          r"discussion|meeting)\b" + _NOT_A_STAGE)
_NOT_A_TASK = r"(?!(?:complete|take|sit|submit|fill|record|watch|read|apply|register|download|view|visit|follow|start|begin)\b)"
_WD_FULL_EARLY = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_INTERVIEW_DIRECT = _rx(
    r"\b(?:invite\s+you|inviting\s+you|you\s+(?:are|have\s+been|are\s+being)\s+invited|invitation)\s+(?:to|for)\s+"
    r"(?:attend\s+|join\s+(?:us\s+)?(?:for\s+|at\s+)?|take\s+part\s+in\s+|participate\s+in\s+)?"
    r"(?:an?\s+|the\s+|our\s+|your\s+)?" + _NOT_A_TASK + r"(?:\w+[\s-]+){0,4}?" + _STAGE,
    r"\byour\s+(?:\w+[\s-]+){0,3}?interview\s+(?:with\s+[^.!?\n]{0,40}?\s+)?"
    r"(?:is|has\s+been|will\s+be|will\s+take\s+place|takes\s+place)\s+(?:now\s+)?"
    r"(?:scheduled|confirmed|booked|arranged|set|held|conducted|taking\s+place|on|at|via|by|over|with|tomorrow|"
    r"today|this|next|" + _WD_FULL_EARLY + r")\b",
    r"\bthe\s+(?:\w+[\s-]+){0,2}?interview\s+(?:is|has\s+been|will\s+be|will\s+take\s+place|takes\s+place)\s+"
    r"(?:now\s+)?(?:scheduled|confirmed|booked|arranged|(?:held\s+|taking\s+place\s+)?on\s+(?:the\s+)?"
    r"(?:\d|mon|tue|wed|thu|fri|sat|sun))",
    r"\binterview\s+(?:confirmation|invitation|invite|booking|arrangements?|details\s+(?:are|below|as\s+follows))\b",
    r"\bconfirm\w*\s+(?:of\s+)?your\s+(?:\w+[\s-]+){0,2}?interview\b", r"\binvitation\s+to\s+interview\b",
    r"\byour\s+(?:\w+[\s-]+){0,2}?interview\s+(?:on\b|tomorrow\b|today\b|this\b|next\b|at\s+\d)",
    r"\bdetails\s+(?:of|for)\s+your\s+(?:\w+[\s-]+){0,2}?interview\b",
    r"\b(?:schedule|book|arrange|set\s+up|organi[sz]e)\s+(?:an?|your|the)\s+(?:\w+[\s-]+){0,3}?"
    r"(?:interview|phone\s+screen|screening\s+call|call|chat|conversation|slot|time\s+to\s+(?:speak|talk|chat|meet))\b",
    r"\byou\b[^.!?\n]{0,40}?\b(?:shortlisted|selected)\s+(?:for|to\s+attend)\s+(?:an?\s+|the\s+|our\s+)?"
    r"(?:\w+[\s-]+){0,2}?(?:interview|assessment\s+(?:centre|center|day))\b",
    r"\b(?:would|will)\s+like\s+to\s+(?:meet|interview|speak\s+(?:with|to)|talk\s+(?:with|to)|chat\s+(?:with|to))\s+you\b",
    r"\bare\s+you\s+(?:available|free|around|able)\b[^.!?\n]{0,50}?\b(?:call|chat|interview|meet|speak|conversation)\b",
    r"\b(?:would|will)\s+like\s+to\s+(?:arrange|schedule|set\s+up|organi[sz]e|have)\s+(?:an?\s+)?(?:\w+[\s-]+){0,3}?"
    r"(?:interview|call|chat|conversation|meeting)\b",
    r"\boffer\s+you\s+(?:an?\s+|the\s+)(?:\w+[\s-]+){0,3}?(?:interview|place\s+(?:at|on)\s+(?:our\s+|the\s+|an?\s+)?"
    r"assessment\s+(?:centre|center|day))\b",
)
_HARD_STAGE = re.compile(r"interview|assessment|phone\s+screen|screening", re.I)
_INTERVIEW_TOPIC = _rx(
    r"\b(?:phone|telephone|video|teams|zoom|face[- ]to[- ]face|in[- ]person|first[- ]round|second[- ]round|"
    r"final[- ]round|first|second|final|initial|panel|technical|competency|virtual|1st|2nd)\s+"
    r"(?:stage\s+|round\s+)?interview\b" + _NOT_A_STAGE,
    r"\bphone\s+screen\b", r"\bscreening\s+call\b", r"\b(?:introductory|intro|initial|exploratory)\s+(?:call|chat|conversation)\b",
)
_EV_INTERVIEW = re.compile(
    r"\b(?:invite\s+you|inviting\s+you|you\s+(?:are|have\s+been)\s+invited|"
    r"(?:would|will)\s+like\s+to\s+(?:meet|speak|talk|chat|interview|arrange|schedule|set\s+up|organi[sz]e|book|have\s+a|invite)|"
    r"are\s+you\s+(?:available|free|able)|"
    r"please\s+(?:book|choose|select|pick|join|attend|arrive|bring)|"
    r"please\s+confirm\s+(?:that\s+)?(?:you\s+(?:can|are\s+able\s+to|will)|your\s+(?:attendance|availability))|"
    r"look(?:ing)?\s+forward\s+to\s+(?:meeting|speaking|seeing|talking|interviewing)|calendar\s+invit\w+|dial[- ]in|"
    r"meeting\s+link|joining\s+(?:link|instructions|details)|has\s+been\s+(?:scheduled|booked|confirmed|arranged)|"
    r"is\s+(?:scheduled|booked|confirmed|arranged)\s+for|will\s+take\s+place|will\s+be\s+held)\b", re.I)
_GOOD_NEWS = re.compile(
    r"\bprogress\w*\s+(?:you\s+)?to\s+the\s+next\s+(?:stage|round)|"
    r"\b(?:pleased|delighted|happy)\s+to\s+(?:inform|tell|let)\b[^.!?\n]{0,60}\b(?:next\s+stage|shortlisted|successful)|"
    r"\byou\s+have\s+been\s+(?:shortlisted|successful)\b|\bsuccessful\s+(?:at|in)\s+(?:this|the)\s+stage\b|"
    r"\bmov\w+\s+(?:you\s+)?(?:forward\s+)?to\s+the\s+next\s+(?:stage|round)", re.I)
_RESCHEDULE = _rx(
    r"\b(?:reschedul\w+|re-schedul\w+|rearrang\w+|re-arrang\w+|postpon\w+|push(?:ed|ing)?\s+back|"
    r"(?:bring|brought)\s+forward)\b",
    r"\b(?:can|could|need\s+to|have\s+to|had\s+to|like\s+to)\s+(?:we\s+)?(?:move|change|shift)\b",
    r"\b(?:moved|changed)\s+(?:it|this|our|your|the)\b",
)
_MEETING_WORD = re.compile(r"\b(?:interview\w*|call|meeting|slot|session|appointment|assessment)\b", re.I)
_CANCEL = _rx(
    r"\b(?:interview|call|meeting|session|assessment\s+(?:centre|center|day)|assessment|test)\b[^.!?\n]{0,50}?"
    r"\b(?:cancelled|canceled|called\s+off)\b",
    r"\b(?:cancel\w*|call\w*\s+off)\s+(?:the|your|our|this)\s+(?:\w+\s+){0,2}?(?:interview|call|meeting|session|assessment)\b",
)
_BOOK_SLOT = re.compile(
    r"\b(?:book|choose|select|pick|reserve)\s+(?:an?\s+|your\s+|the\s+)?(?:\w+[\s-]+){0,2}?"
    r"(?:slot|time|appointment|date)\b|\bcalendly\b|\bself[- ]schedul\w+|"
    r"\b(?:use|follow|click)\s+(?:the|this)\s+link\s+(?:below\s+)?to\s+(?:book|schedule|choose|select|arrange)\b|"
    r"\bschedule\s+(?:your|an?)\s+(?:\w+[\s-]+){0,2}?(?:interview|call)\s+(?:using|via|through|here|by\s+clicking|at\s+a\s+time|online)\b|"
    r"\bbooking\s+link\b|\b(?:available|convenient|suitable)\s+(?:time\s+)?slots?\b", re.I)
_AVAILABILITY = re.compile(
    r"\b(?:let\s+(?:me|us)\s+know|send|share|provide|confirm|advise)\s+(?:me\s+|us\s+)?(?:with\s+|of\s+)?"
    r"(?:your|some|when|what|a\s+few|which)\b[^.!?\n]{0,30}?\b(?:availability|available|free|times?|dates?|suits?|works?)\b|"
    r"\bwhat\s+(?:is|are)\s+your\s+availability\b|\bwhen\s+(?:are|would)\s+you\s+(?:be\s+)?(?:available|free)\b|"
    r"\bare\s+you\s+(?:available|free)\b|\byour\s+availability\b|\bdoes\s+(?:that|this)\s+(?:work|suit)\b|"
    r"\bwould\s+(?:that|this)\s+(?:work|suit)\b|\blet\s+(?:me|us)\s+know\s+if\s+(?:that|this)\s+(?:works|suits)\b", re.I)
_PHONE = re.compile(r"\b(?:phone|telephone)\s+(?:interview|screen|call)\b|\bscreening\s+call\b|\bintroductory\s+call\b", re.I)
_VIDEO = re.compile(r"\bvideo\b|\bteams\b|\bzoom\b|\bgoogle\s+meet\b|\bwebex\b", re.I)

# -- acknowledgements and their look-alikes

_ACK = _rx(
    r"\b(?:received|receipt\s+of|got)\s+your\s+(?:job\s+)?(?:application|cv|resume|submission)\b",
    r"\bthank(?:s|\s+you)\s+(?:\w+\s+){0,2}?for\s+(?:your\s+(?:recent\s+)?(?:application|submission)|"
    r"applying|taking\s+the\s+time\s+to\s+apply|submitting\s+your\s+(?:application|cv))\b",
    r"\byour\s+application\b[^.!?\n]{0,60}?\b(?:has\s+been|was|is\s+now|has\s+now\s+been)\s+(?:successfully\s+)?"
    r"(?:received|submitted|sent|registered|logged)\b",
    r"\bapplication\s+(?:confirmation|received|acknowledge?ment|submitted|sent)\b",
    r"\b(?:review|reviewing|consider|considering|assess|assessing|looking\s+at)\s+your\s+(?:application|cv|details|resume)\b",
    r"\bsuccessfully\s+applied\b|\bapplication\s+is\s+(?:under|being)\s+review\w*\b|"
    r"\bapplication\s+is\s+being\s+(?:reviewed|considered|processed)\b",
)
_INCOMPLETE = re.compile(
    r"\b(?:incomplete|unfinished|not\s+(?:yet\s+)?(?:been\s+)?(?:completed|submitted|finished))\b[^.!?\n]{0,40}\bapplication\b|"
    r"\bapplication\b[^.!?\n]{0,40}\b(?:incomplete|unfinished|not\s+(?:yet\s+)?(?:been\s+)?(?:complete|completed|submitted|finished)|"
    r"in\s+draft|saved\s+as\s+(?:a\s+)?draft)\b|\b(?:finish|complete|continue|resume)\s+your\s+application\b|"
    r"\bpick\s+up\s+where\s+you\s+left\b", re.I)
_WITHDRAWN = _rx(
    r"\b(?:application|candidacy)\b[^.!?\n]{0,40}?\b(?:has\s+been\s+|was\s+|been\s+)withdrawn\b",
    r"\byou\s+(?:have\s+)?withdrawn\b", r"\bwithdraw\w*\s+your\s+application\b",
)
_VIEWED = re.compile(r"\byour\s+application\s+(?:was|has\s+been)\s+viewed\b|\bviewed\s+your\s+(?:application|profile|cv)\b", re.I)


@dataclass
class _Sig:
    reject: bool = False
    offer: bool = False
    interview: bool = False
    test: bool = False
    ack: bool = False
    soft_no: int = 0
    decision: bool = False
    unfortunately: bool = False
    weak_offer: bool = False
    weak_interview: bool = False
    weak_test: bool = False
    reschedule: bool = False
    cancelled: bool = False
    book_slot: bool = False
    availability: bool = False
    incomplete: bool = False
    withdrawn: bool = False
    viewed: bool = False
    past_stage: bool = False
    they_will: bool = False
    call_only: bool = False
    centre: bool = False
    phone: bool = False
    video: bool = False
    ondemand: bool = False

    @property
    def any(self) -> bool:
        return any((self.reject, self.offer, self.interview, self.test, self.ack, self.soft_no, self.unfortunately,
                    self.weak_offer, self.weak_interview, self.weak_test, self.reschedule, self.cancelled,
                    self.incomplete, self.withdrawn, self.viewed, self.past_stage))


def _signals(text: str, platform: bool = False) -> _Sig:
    sig = _Sig()
    if not text.strip():
        return sig

    # Rejection and offer are read from the text as written.
    hits_a, _ = _scan(_REJECT_NEG, text, neg=False, post_guard=_REJECT_POST, accept=_not_fixable)
    hits_b, _ = _scan(_REJECT_POS, text, post_guard=_REJECT_POST, accept=_not_fixable)
    hits_c, _ = _scan(_REJECT_FILLED, text, extra=_UNTIL)
    sig.reject = bool(hits_a or hits_b or hits_c)
    if not sig.reject and (_scan(_REJECT_NEG, text, neg=False)[0] or _scan(_REJECT_POS, text)[0]):
        sig.soft_no += 1    # a "no" with strings attached: his to read
    sig.soft_no = sum(1 for p in _SOFT_NO if _scan((p,), text, neg=False)[0])
    sig.unfortunately = bool(_UNFORTUNATELY.search(text))
    sig.decision = any(_scan((p,), text, neg=False)[0] for p in _DECISION)

    direct, _ = _scan(_OFFER_DIRECT, text, accept=_offer_object)
    nouns, _ = _scan(_OFFER_NOUN, text, extra=_OFFER_GUARD)
    affirmed, _ = _scan(_OFFER_NOUN, text, extra=_OFFER_GUARD, accept=_offer_affirmed)
    sig.offer = bool(direct or affirmed)
    sig.weak_offer = bool(nouns) and not sig.offer

    # Stages already behind him are blanked before looking for invitations.
    past = [(m.start(), m.end()) for p in _PAST_STAGE for m in p.finditer(text)]
    sig.past_stage = bool(past)
    work = _blank(text, past)
    sig.they_will = bool(_THEY_WILL.search(text))

    ondemand, _ = _scan(_ONDEMAND, work)
    if ondemand or platform:
        ondemand = ondemand + [(m.start(), m.end()) for m in _VIDEO_INTERVIEW.finditer(work)]
    sig.ondemand = bool(ondemand)
    work_i = _blank(work, ondemand)

    direct_i, denied = _scan(_INTERVIEW_DIRECT, work_i, generic=True)
    if denied:
        sig.soft_no += 1
    # "Book a call with our consultants" is an invitation only in a personal mail.
    sig.call_only = bool(direct_i) and not any(_HARD_STAGE.search(work_i[s:e]) for s, e in direct_i)
    centre, _ = _scan(_CENTRE, work_i)
    topics, _ = _scan(_INTERVIEW_TOPIC, work_i, generic=True)
    topics = topics + centre
    sig.centre = bool(centre)
    evidenced = bool(topics) and _same_sentence(work_i, topics, _EV_INTERVIEW)
    sig.interview = bool(direct_i) or evidenced
    sig.call_only = sig.call_only and not evidenced
    sig.weak_interview = not sig.interview and (bool(topics) or bool(_GOOD_NEWS.search(work_i)))
    sig.phone = bool(_PHONE.search(work_i))
    sig.video = bool(_VIDEO.search(work_i))

    work_t = _blank(work, centre)
    do, _ = _scan(_TEST_DO, work_t)
    topic_t, _ = _scan(_TEST_TOPIC, work_t)
    test_spans = ondemand + do + topic_t
    if test_spans:
        if platform or _near(work_t, test_spans, _EV_TEST) or _same_sentence(work_t, test_spans, _EV_TEST_SAME):
            sig.test = True
        else:
            sig.weak_test = True

    moved, _ = _scan(_RESCHEDULE, work, neg=False)
    sig.reschedule = bool(moved) and bool(_MEETING_WORD.search(text))
    off, _ = _scan(_CANCEL, text, neg=False)
    sig.cancelled = bool(off)
    sig.book_slot = bool(_BOOK_SLOT.search(work))
    sig.availability = bool(_AVAILABILITY.search(work))

    sig.incomplete = bool(_INCOMPLETE.search(text))
    gone, _ = _scan(_WITHDRAWN, text)
    sig.withdrawn = bool(gone)
    sig.viewed = bool(_VIEWED.search(text))
    acks, _ = _scan(_ACK, text, extra=_UNTIL)
    sig.ack = bool(acks) and not sig.incomplete and not sig.withdrawn
    return sig


@dataclass
class _Verdict:
    kind: str = "info"
    confidence: str = "low"
    flags: set = field(default_factory=set)
    sig: _Sig = field(default_factory=_Sig)


def _judge(text: str, subject: str, rd: _Read) -> _Verdict:
    """What one stretch of text says, on its own evidence."""
    local = rd.addr.split("@", 1)[0] if rd.addr else ""
    if subject and _ALERT_SUBJECT.search(subject):
        return _Verdict("unrelated", "high", {"alert"})
    if local and _ALERT_SENDER.match(local):
        return _Verdict("unrelated", "high", {"alert"})

    sig = _signals(text, platform=_test_platform(rd.host))
    v = _Verdict(sig=sig)
    strong = sig.reject or sig.offer or sig.interview or sig.test
    personal = sig.reject or sig.offer or sig.test or (sig.interview and not sig.call_only)

    alert_phrases = sum(1 for p in _ALERT_BODY if p.search(text))
    listings = len(_ALERT_LISTING.findall(text[:MAX_TEXT]))
    marketing = sum(1 for p in _MARKETING if p.search(text))
    if alert_phrases >= 2 or listings >= 3:
        if strong:
            v.kind, v.flags = "info", {"conflict"}
        elif sig.ack:
            v.kind, v.flags = "acknowledged", {"conflict"}
        else:
            v.kind, v.confidence, v.flags = "unrelated", "high", {"alert"}
        return v
    if not personal:
        if _ACCOUNT.search(text) and not sig.ack:
            v.kind, v.confidence, v.flags = "unrelated", "high", {"account"}
            return v
        if marketing >= 1 and not sig.ack and not sig.soft_no and not sig.decision and not sig.reschedule \
                and not sig.cancelled:
            v.kind, v.confidence, v.flags = "unrelated", "high", {"marketing"}
            return v
    elif marketing >= 2:
        v.kind, v.flags = "info", {"conflict"}
        return v

    if sig.reject and (sig.offer or sig.interview or sig.test):
        v.kind, v.flags = "info", {"mixed"}
    elif sig.reject and sig.withdrawn:
        v.kind, v.flags = "info", {"withdrawn"}
    elif sig.offer:
        if (sig.interview and not sig.call_only) or sig.test or sig.soft_no:
            v.kind, v.flags = "offer", {"mixed"}
        else:
            v.kind, v.confidence = "offer", "high"
    elif sig.reject:
        v.kind, v.confidence = "rejected", "high"
    elif sig.reschedule:
        v.kind, v.flags = "interview", {"reschedule"}
    elif sig.cancelled:
        v.kind, v.flags = "info", {"cancelled"}
    elif sig.interview or sig.test:
        v.kind = "interview" if sig.interview else "test"
        if sig.soft_no:
            v.flags = {"mixed"}
        else:
            v.confidence = "high"
            if sig.interview and sig.test:
                v.flags.add("also_test")
            if sig.unfortunately:
                v.flags.add("unfortunately")
            if sig.weak_offer:
                v.flags.add("offer_word")
    elif sig.incomplete:
        v.kind, v.flags = "info", {"incomplete"}
    elif sig.withdrawn:
        v.kind, v.flags = "info", {"withdrawn"}
    elif sig.ack:
        v.kind = "acknowledged"
        if sig.soft_no or sig.decision or sig.unfortunately:
            v.flags = {"soft_no"}   # "thank you for applying" also opens most rejections
        else:
            v.confidence = "high"
    elif sig.weak_offer:
        v.kind, v.flags = "offer", {"weak"}
    elif sig.weak_interview:
        v.kind, v.flags = "interview", {"weak"}
    elif sig.weak_test:
        v.kind, v.flags = "test", {"weak"}
    elif sig.soft_no or sig.decision:
        v.kind, v.flags = "info", {"soft_no"}
    elif sig.unfortunately:
        v.kind, v.flags = "info", {"unclear"}
    elif sig.viewed or (sig.past_stage and sig.they_will):
        v.kind, v.flags = "info", {"quiet"}
    return v


def _classify(rd: _Read) -> _Verdict:
    v = _judge(rd.text, rd.subject, rd)
    if v.kind == "info" and not v.flags and (rd.is_reply or rd.is_forward):
        # Nothing new was said. An inherited subject or a forwarded mail is a
        # lead worth showing him, never grounds for a change.
        second = "\n".join(x for x in (rd.subject, rd.forwarded) if x)
        if second.strip():
            w = _judge(second, "", rd)
            if w.kind == "unrelated":
                return w
            if w.kind in MAIL_KINDS:
                kind = "info" if w.kind == "rejected" else w.kind
                flags = {"secondhand"} | ({"soft_no"} if w.kind == "rejected" else set())
                return _Verdict(kind, "low", flags, w.sig)
    if rd.truncated and v.confidence == "high" and v.kind in MAIL_KINDS:
        v.confidence = "low"
        v.flags.add("truncated")
    return v


def classify(msg: Message) -> tuple[str, str]:
    """(kind, confidence) from the mail's own words, before any matching."""
    v = _classify(_read(_tidy(msg)))
    return v.kind, v.confidence


# ---------------------------------------------------------------------- dates

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
    "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tues": 1, "tue": 1, "wednesday": 2, "weds": 2, "wed": 2,
    "thursday": 3, "thurs": 3, "thur": 3, "thu": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}
_MON = "january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec"
_WD = "monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues|tue|weds|wed|thurs|thur|thu|fri|sat|sun"
_WD_FULL = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "fourteen": 14, "twenty-four": 24, "twenty four": 24, "forty-eight": 48,
    "forty eight": 48, "seventy-two": 72, "seventy two": 72,
}

_TIME = (r"(?:(?P<h>\d{1,2})(?:[:.](?P<m>[0-5]\d))?\s?(?P<ap>a\.?m\.?|p\.?m\.?)(?![a-z])"
         r"|(?P<h24>[01]?\d|2[0-3])[:.](?P<m24>[0-5]\d)(?!\d)(?:\s?(?:hrs|hours|h)\b)?"
         r"|(?P<mil>[01]\d|2[0-3])(?P<milm>[0-5]\d)\s?(?:hrs|hours)\b"
         r"|(?P<word>12\s+noon|noon|midday))")
_AFTER_TIME = re.compile(
    r"[\s,;.]*(?:\(\s*)?(?:(?:at|@|from|starting(?:\s+at)?|commencing(?:\s+at)?|time\s*:?|-|between)\s*){0,3}" + _TIME, re.I)
_AFTER_SPAN = re.compile(
    r"[\s,;.]*(?:\(\s*)?(?:(?:at|@|from|time\s*:?|between)\s*){0,2}(?P<a>\d{1,2})(?:[:.](?P<am>[0-5]\d))?\s?(?:-|to|and)\s?"
    r"(?P<b>\d{1,2})(?:[:.](?P<bm>[0-5]\d))?\s?(?P<ap>a\.?m\.?|p\.?m\.?)(?![a-z])", re.I)
_TIME_LABEL = re.compile(r"\b(?:time|start(?:s|ing)?(?:\s+time)?)\s*:\s*" + _TIME, re.I)
_AFTER_BARE = re.compile(
    r"[\s,]*(?:at|@)\s*(?P<bh>\d{1,2})(?![\d:]|\.\d|\s?(?:a\.?m|p\.?m|st\b|nd\b|rd\b|th\b|/|%))"
    r"(?!\s+(?:days?|hours?|weeks?|minutes?|mins?|people|candidates|[a-z]+\s+(?:street|road|lane|square|avenue|place|st|rd)\b))\b",
    re.I)
_BEFORE_TIME = re.compile(_TIME + r"(?:\s*\(?(?P<tzb>[A-Za-z]{2,5}(?:[+-]\d{1,2})?)\)?)?\s*(?:,|-)?\s*(?:on\s+)?(?:the\s+)?$", re.I)
_RANGE = re.compile(r"\s*(?:-|to|until|till)\s*" + _TIME, re.I)
_TZ_SHORT = re.compile(
    r"\s*\(?\s*(GMT[+-]\d{1,2}|UTC[+-]\d{1,2}|GMT|BST|UTC|EST|EDT|CST|CDT|MST|MDT|PST|PDT|CET|CEST|EET|EEST|IST|SGT|"
    r"HKT|JST|AEST|AEDT|ET|CT|MT|PT)\b")
_TZ_LONG = re.compile(
    r"\s*\(?\s*(UK\s+time|London\s+time|New\s+York\s+time|Eastern(?:\s+Standard|\s+Daylight)?\s+Time|"
    r"Pacific(?:\s+Standard|\s+Daylight)?\s+Time|Central\s+European(?:\s+Summer)?\s+Time|"
    r"Central(?:\s+Standard|\s+Daylight)?\s+Time|Greenwich\s+Mean\s+Time|British\s+Summer\s+Time)\b", re.I)
_TZ_KNOWN = {
    "GMT", "BST", "UTC", "EST", "EDT", "CST", "CDT", "MST", "MDT", "PST", "PDT", "CET", "CEST", "EET", "EEST",
    "IST", "SGT", "HKT", "JST", "AEST", "AEDT", "ET", "CT", "MT", "PT",
}
_TZ_HOME = {"GMT", "BST", "UK TIME", "LONDON TIME", "GREENWICH MEAN TIME", "BRITISH SUMMER TIME"}

_UK_MARK = re.compile(r"\b(?:London|GMT|BST|UK\s+time|United\s+Kingdom)\b")
_US_MARK = re.compile(r"\b(?:EST|EDT|CST|CDT|MST|MDT|PST|PDT|ET|PT|CT|New\s+York|Eastern\s+Time|Pacific\s+Time|"
                      r"Central\s+Time|United\s+States|USA)\b")

_DEADLINE_CUE = re.compile(
    r"(?:\b(?:by|before|until|till|no\s+later\s+than|on\s+or\s+before|prior\s+to)\s+(?:the\s+)?"
    r"(?:end\s+of\s+(?:the\s+)?(?:day\s+)?(?:on\s+)?|close\s+of\s+(?:business|play)\s+(?:on\s+)?|cob\s+(?:on\s+)?|"
    r"eod\s+(?:on\s+)?|midnight\s+(?:on\s+)?|noon\s+(?:on\s+)?|midday\s+(?:on\s+)?|"
    r"\d{1,2}(?:[:.]\d\d)?\s?(?:am|pm)?\s+(?:on\s+)?)?"
    r"|\b(?:deadline|due\s+date|closing\s+date|expiry\s+date|expires?|expiring|closes?|due)\b[^.!?\n]{0,25}?)$", re.I)
_THEIR_VERB = re.compile(
    r"\b(?:we|i|they|the\s+team|someone|our\s+team|hr)\b[^.!?\n]{0,30}?\b(?:will|shall|aim\s+to|hope\s+to|expect\s+to|"
    r"endeavou?r\s+to|plan\s+to|intend\s+to|going\s+to|try\s+to|should)\s+(?:\w+\s+){0,2}?"
    r"(?:respond|reply|be\s+in\s+touch|contact\s+you|get\s+back|come\s+back|review|update\s+you|let\s+you\s+know|send|"
    r"email|confirm|decide|make\s+a\s+decision|share|provide|follow\s+up|notify|inform)\b|"
    r"\byou\s+(?:will|should|can\s+expect\s+to|may)\s+(?:hear|receive)\b", re.I)
_YOUR_TURN = re.compile(
    r"\bplease\b|\b(?:you|your)\s+(?:must|need|should|have|are|will|can)\b|\b(?:complete|submit|return|accept|sign)\b", re.I)
_REQUEST = re.compile(
    r"\bplease\b|\bkindly\b|\byou\s+(?:must|need\s+to|should|will\s+need\s+to|are\s+required\s+to|have\s+to)\b|"
    r"\b(?:reply|respond|confirm|return|complete|send|submit|let\s+(?:me|us)\s+know|sign|accept)\b", re.I)

_ASIDE = re.compile(
    r"\b(?:closed|closure|holidays?|out\s+of\s+(?:the\s+)?office|annual\s+leave|on\s+leave|away|back\s+(?:on|in)|"
    r"returns?|start(?:ing)?\s+date|closing\s+date|advert|applications?\s+(?:close|open|reopen)|posted|published|"
    r"applied|joined|founded|programme\s+(?:starts|begins)|intake|reopens?)\b", re.I)
_CLOSURE = re.compile(
    r"\boffices?\s+(?:\w+\s+){0,3}?(?:clos\w+|shut\w*)|\b(?:we|team|firm)\s+(?:are|is|will\s+be)\s+(?:clos\w+|shut)|"
    r"\bbank\s+holiday|\b(?:christmas|easter|festive|holiday)\s+(?:break|closure|period|shutdown)|"
    r"\bclosing\s+date\s+for\s+(?:applications|the\s+(?:role|vacancy|position|job|post|advert))|"
    r"\bapplications?\s+(?:will\s+)?(?:close|open|reopen)\w*|\bapplication\s+deadline\b|"
    r"\b(?:role|vacancy|position|advert|job|posting)\s+(?:will\s+)?(?:closes?|expires?)\b", re.I)
_TEST_WORD = re.compile(r"\b(?:tests?|assessments?|sitting|exam|session)\b", re.I)
_ISO_DATE = re.compile(r"(?<![\d-])(20\d\d)-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?:[T ]([01]\d|2[0-3]):([0-5]\d))?(?![\d-])")
_DMY = re.compile(
    r"\b(?:(?P<wd>" + _WD + r")\b\.?,?\s+)?(?:the\s+)?(?P<d>\d{1,2})(?P<ord>st|nd|rd|th)?(?:\s+of)?\s+"
    r"(?P<mon>" + _MON + r")\b\.?(?:,?\s+(?P<y>20\d\d)\b)?", re.I)
_MDY = re.compile(
    r"\b(?:(?P<wd>" + _WD + r")\b\.?,?\s+)?(?P<mon>" + _MON + r")\b\.?\s+(?:the\s+)?(?P<d>\d{1,2})(?P<ord>st|nd|rd|th)?"
    r"(?!\d|[:.]\d|\s?(?:am|pm)\b)(?:,?\s+(?P<y>20\d\d)\b)?", re.I)
_NUMERIC = re.compile(r"(?<![\d/.\-])(\d{1,2})([/.\-])(\d{1,2})\2(\d{4}|\d{2})(?![\d/\-])(?!\.\d)")
_NUMERIC_SHORT = re.compile(r"(?<![\d/.\-])(\d{1,2})/(\d{1,2})(?![\d/\-]|\.\d)")
_SHORT_CUE = re.compile(r"(?:\b(?:on|by|before|until|from|date|deadline|due)\s*:?\s*|\b(?:" + _WD + r")\.?,?\s*)$", re.I)
_WD_BEFORE = re.compile(r"\b(" + _WD + r")\.?,?\s*$", re.I)
_MAY_CUE = re.compile(r"\b(?:on|by|before|until|from|for|of|date\s*:?|the)\s*$", re.I)
_MAY_VERB = re.compile(r"\s+(?:be|have|not|also|include|involve|need|require|take|i|we|you|vary|wish|then|ask|well)\b", re.I)
_DURATION = re.compile(
    r"\b(?:within|in\s+the\s+next|over\s+the\s+next|next|you\s+(?:will\s+)?have|expires?\s+(?:in|after)|valid\s+for|"
    r"(?:available|open)\s+for)\s+(?:the\s+next\s+)?(?P<n>\d{1,3}|an?|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"fourteen|twenty[- ]four|forty[- ]eight|seventy[- ]two)\s+(?P<q>working\s+|business\s+|calendar\s+)?"
    r"(?P<u>hours?|hrs?|days?|weeks?)\b(?!\s*(?:per|a|each|/)\s*week)", re.I)
_DURATION_TO = re.compile(
    r"\b(?P<n>\d{1,3})\s+(?P<q>working\s+|business\s+)?(?P<u>hours?|hrs?|days?|weeks?)\s+(?:to|in\s+which\s+to)\s+"
    r"(?:complete|respond|reply|accept|submit|finish|return|confirm|do|take)\b", re.I)
_END_OF_WEEK = re.compile(r"\b(?:by|before)\s+(?:the\s+)?end\s+of\s+(?P<which>the|this|next)\s+week\b", re.I)
_RELATIVE_DAY = re.compile(r"\b(?P<w>today|tonight|tomorrow)\b", re.I)
_WEEKDAY = re.compile(
    r"\b(?:(?P<mod>next|this\s+coming|this|coming|on|by|before|until|till|for)\s+)?(?P<wd>" + _WD_FULL +
    r"|mon|tues|tue|weds|wed|thurs|thur|thu|fri)\b(?:\s+(?:the\s+)?(?P<dom>\d{1,2})(?:st|nd|rd|th)\b)?", re.I)
_ORDINAL_DAY = re.compile(
    r"\b(?P<cue>on|by|before|until|for)\s+the\s+(?P<d>\d{1,2})(?:st|nd|rd|th)\b(?=\s*(?:$|[.,;!?)]|at\b|@|from\b|-))", re.I)
_WINDOW_BEFORE = re.compile(
    r"(?:\b(?:between|from)\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s*(?:and|to|-|&)\s*|"
    r"\b\d{1,2}(?:st|nd|rd|th)?\s*(?:-|to|or|and|&|/)\s*|"
    r"\b(?:week\s+(?:commencing|beginning|starting|of)|w/c)\s+)$", re.I)
_NEXT_WEEK_AFTER = re.compile(r"\s*,?\s*(?:of\s+)?next\s+week\b", re.I)
_NEXT_WEEK_BEFORE = re.compile(r"\bnext\s+week,?\s+(?:on\s+)?$", re.I)
_WEEK_AFTER = re.compile(r"\s+week\b", re.I)
_WD_RANGE_AFTER = re.compile(r"\s*(?:-|to|through|and|&|/|or)\s*(?:" + _WD + r")\b", re.I)
_WD_RANGE_BEFORE = re.compile(r"\b(?:" + _WD + r")\s*(?:-|to|through|and|&|/|or)\s*$", re.I)
_WD_LABEL_BEFORE = re.compile(r"\b(?:date|day|when)\s*:\s*$", re.I)


def _clock(m: re.Match) -> tuple[int, int, str, bool] | None:
    """(hour, minute, how to show it, whether am/pm was guessed)."""
    g = m.groupdict()
    if g.get("word"):
        return 12, 0, "12:00", False
    if g.get("ap"):
        hour, minute = int(g["h"]), int(g["m"] or 0)
        if not 1 <= hour <= 12:
            return None
        pm = g["ap"].lower().startswith("p")
        shown = f"{hour}:{minute:02d} {'PM' if pm else 'AM'}"
        if pm and hour < 12:
            hour += 12
        if not pm and hour == 12:
            hour = 0
        return hour, minute, shown, False
    if g.get("h24") is not None:
        hour, minute = int(g["h24"]), int(g["m24"])
        guessed = 1 <= hour <= 7
        if guessed:
            hour += 12
        return hour, minute, f"{hour:02d}:{minute:02d}", guessed
    if g.get("mil") is not None:
        hour, minute = int(g["mil"]), int(g["milm"])
        return hour, minute, f"{hour:02d}:{minute:02d}", False
    return None


def _zone(text: str, pos: int) -> str:
    r = _RANGE.match(text, pos)
    if r:
        pos = r.end()
    z = _TZ_SHORT.match(text, pos)
    if z:
        return z.group(1)
    z = _TZ_LONG.match(text, pos)
    if z:
        return " ".join(z.group(1).split())
    return ""


def _time_near(text: str, start: int, end: int) -> dict | None:
    """A time of day attached to the date at text[start:end], if one is stated."""
    sp = _AFTER_SPAN.match(text, end)
    if sp:
        a, b = int(sp.group("a")), int(sp.group("b"))
        minute = int(sp.group("am") or 0)
        if 1 <= a <= 12 and 1 <= b <= 12:
            pm = sp.group("ap").lower().startswith("p")
            # "2-3pm" starts in the afternoon; "11-1pm" starts in the morning.
            start_pm = pm and (a == 12 or a < b or b == 12)
            hour = a % 12 + (12 if start_pm else 0)
            shown = f"{a}:{minute:02d} {'PM' if start_pm else 'AM'}"
            return {"h": hour, "m": minute, "shown": shown, "guessed": False,
                    "tz": _zone(text, sp.end()), "end": sp.end()}
    m = _AFTER_TIME.match(text, end)
    if m:
        clock = _clock(m)
        if clock:
            return {"h": clock[0], "m": clock[1], "shown": clock[2], "guessed": clock[3],
                    "tz": _zone(text, m.end()), "end": m.end()}
    b = _AFTER_BARE.match(text, end)
    if b:
        hour = int(b.group("bh"))
        if 1 <= hour <= 23:
            guessed = hour <= 7
            if guessed:
                hour += 12
            return {"h": hour, "m": 0, "shown": f"{hour:02d}:00", "guessed": True,
                    "tz": _zone(text, b.end()), "end": b.end()}
    lead = text[max(0, start - 48):start]
    m = _BEFORE_TIME.search(lead)
    if m:
        clock = _clock(m)
        if clock:
            tz = m.group("tzb") or ""
            if not (tz.upper() in _TZ_KNOWN and tz.isupper()) and not re.fullmatch(r"(?:GMT|UTC)[+-]\d{1,2}", tz):
                tz = ""
            return {"h": clock[0], "m": clock[1], "shown": clock[2], "guessed": clock[3],
                    "tz": tz or _zone(text, end), "end": end}
    return None


def _is_theirs(pre: str) -> bool:
    """True when the date is something they will do by then, not something he must."""
    last = None
    for last in _THEIR_VERB.finditer(pre):
        pass
    if last is None:
        return False
    return not _YOUR_TURN.search(pre[last.end():])


def _candidate(text: str, start: int, end: int, received: datetime, day: date | None, *,
               readings: list[date] | None = None, deadline: bool | None = None, clock: bool = True,
               past: bool = False) -> dict:
    tm = _time_near(text, start, end) if clock else None
    span_end = tm["end"] if tm else end
    is_deadline = bool(_DEADLINE_CUE.search(text[max(0, start - 70):start])) if deadline is None else deadline
    pre, post = _around(text, start, span_end)
    when = ""
    if day is not None:
        if tm:
            when = f"{day.isoformat()}T{tm['h']:02d}:{tm['m']:02d}"
            past = past or datetime(day.year, day.month, day.day, tm["h"], tm["m"]) < received
        else:
            when = day.isoformat()
            past = past or day < received.date()
    elif readings:
        past = past or all(r < received.date() for r in readings)
    tz = tm["tz"] if tm else ""
    return {
        "when": when,
        "has_time": bool(tm) and day is not None,
        "deadline": is_deadline,
        "tz": tz,
        "tz_home": tz.upper() in _TZ_HOME if tz else True,
        "time": tm["shown"] if tm else "",
        "guessed_time": bool(tm and tm["guessed"]),
        "ambiguous": day is None,
        "readings": [r.isoformat() for r in (readings or [])],
        "past": past,
        "theirs": _is_theirs(pre),
        "request": bool(_REQUEST.search(pre + " " + post)),
        "aside": bool(_ASIDE.search(pre + " " + post)) or bool(_CLOSURE.search(pre + " " + post))
        or bool(_WINDOW_BEFORE.search(text[max(0, start - 40):start])),
        "closure": bool(_CLOSURE.search(pre + " " + post)),
        "near_test": bool(_TEST_WORD.search(pre + " " + post)),
        "pos": start,
    }


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _named_day(day: int, month: int, year: int | None, weekday: int | None,
               received: datetime) -> tuple[str, list[date]]:
    """Resolve "18 December" against the day the mail arrived.

    Returns ("ok" | "past" | "ambiguous", dates). With no year the next
    occurrence on or after the mail's date is meant - unless that lands most of
    a year away, in which case the writer was talking about a recent past date.
    """
    today = received.date()
    if year is not None:
        d = _safe_date(year, month, day)
        if d is None:
            return "none", []
        previous = None
    else:
        d = None
        for y in (today.year, today.year + 1):
            c = _safe_date(y, month, day)
            if c is not None and c >= today:
                d = c
                break
        if d is None:
            return "none", []
        previous = _safe_date(d.year - 1, month, day)
    if weekday is not None and d.weekday() != weekday:
        if previous is not None and previous.weekday() == weekday and (today - previous).days <= 183:
            return "past", [previous]
        shift = ((weekday - d.weekday() + 3) % 7) - 3
        return "ambiguous", [d, d + timedelta(days=shift)]
    if year is None and (d - today).days > 183:
        return "past", [previous or d]
    return ("past" if d < today else "ok"), [d]


def _find_dates(text: str, received: datetime, uk: bool) -> list[dict]:
    out: list[dict] = []
    taken: list[tuple[int, int]] = []
    today = received.date()

    def claim(a: int, b: int) -> bool:
        if len(out) >= 40:
            return False
        for s, e in taken:
            if a < e and b > s:
                return False
        taken.append((a, b))
        return True

    def add_named(m: re.Match) -> None:
        mon = m.group("mon").lower()
        month = _MONTHS[mon]
        day = int(m.group("d"))
        year = int(m.group("y")) if m.group("y") else None
        wd = _WEEKDAYS[m.group("wd").lower()] if m.group("wd") else None
        if not 1 <= day <= 31:
            return
        if mon == "may" and not (wd is not None or year or m.group("ord")):
            # "stage 2 may involve..." is not the second of May.
            lead = text[max(0, m.start() - 12):m.start()]
            if not _MAY_CUE.search(lead) or _MAY_VERB.match(text, m.end()):
                return
        state, days = _named_day(day, month, year, wd, received)
        if state == "none" or not claim(m.start(), m.end()):
            return
        if state == "ambiguous":
            out.append(_candidate(text, m.start(), m.end(), received, None, readings=days))
        else:
            out.append(_candidate(text, m.start(), m.end(), received, days[0], past=(state == "past")))

    for m in _ISO_DATE.finditer(text):
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d is None or not claim(m.start(), m.end()):
            continue
        cand = _candidate(text, m.start(), m.start() + 10, received, d, clock=not m.group(4))
        if m.group(4):
            hour, minute = int(m.group(4)), int(m.group(5))
            cand["when"] = f"{d.isoformat()}T{hour:02d}:{minute:02d}"
            cand["has_time"] = True
            cand["time"] = f"{hour:02d}:{minute:02d}"
            cand["tz"] = _zone(text, m.end())
            cand["tz_home"] = cand["tz"].upper() in _TZ_HOME if cand["tz"] else True
            cand["past"] = datetime(d.year, d.month, d.day, hour, minute) < received
        out.append(cand)

    for m in _DMY.finditer(text):
        add_named(m)
    for m in _MDY.finditer(text):
        add_named(m)

    for m in _NUMERIC.finditer(text):
        a, b, y = int(m.group(1)), int(m.group(3)), int(m.group(4))
        if y < 100:
            y += 2000
        if abs(y - today.year) > 2:
            continue
        first = _safe_date(y, b, a)     # day first, the British reading
        second = _safe_date(y, a, b)    # month first, the American reading
        options = [d for d in (first, second) if d is not None]
        if not options or not claim(m.start(), m.end()):
            continue
        chosen: date | None = None
        if len(options) == 1 or first == second:
            chosen = options[0]
        else:
            w = _WD_BEFORE.search(text[max(0, m.start() - 14):m.start()])
            if w:
                wd = _WEEKDAYS[w.group(1).lower()]
                fits = [d for d in options if d.weekday() == wd]
                if len(fits) == 1:
                    chosen = fits[0]
            if chosen is None and uk:
                chosen = first
        if chosen is not None:
            out.append(_candidate(text, m.start(), m.end(), received, chosen))
        else:
            out.append(_candidate(text, m.start(), m.end(), received, None, readings=options))

    for m in _NUMERIC_SHORT.finditer(text):
        if not _SHORT_CUE.search(text[max(0, m.start() - 16):m.start()]):
            continue
        a, b = int(m.group(1)), int(m.group(2))
        readings = []
        for day, month in ((a, b), (b, a)):
            if 1 <= month <= 12 and 1 <= day <= 31:
                state, days = _named_day(day, month, None, None, received)
                if state == "ok":
                    readings.append(days[0])
        readings = list(dict.fromkeys(readings))
        if not readings or not claim(m.start(), m.end()):
            continue
        day_first_valid = 1 <= b <= 12
        if len(readings) == 1 and not (a <= 12 and b <= 12 and a != b):
            out.append(_candidate(text, m.start(), m.end(), received, readings[0]))
        elif uk and day_first_valid:
            state, days = _named_day(a, b, None, None, received)
            if state in ("ok", "past"):
                out.append(_candidate(text, m.start(), m.end(), received, days[0], past=(state == "past")))
        else:
            both = []
            for day, month in ((a, b), (b, a)):
                state, days = _named_day(day, month, None, None, received) if 1 <= month <= 12 else ("none", [])
                both.extend(days)
            out.append(_candidate(text, m.start(), m.end(), received, None, readings=list(dict.fromkeys(both))))

    for pattern in (_DURATION, _DURATION_TO):
        for m in pattern.finditer(text):
            raw = m.group("n").lower().replace("  ", " ")
            n = int(raw) if raw.isdigit() else _NUMBER_WORDS.get(raw) or _NUMBER_WORDS.get(raw.replace("-", " "))
            if not n:
                continue
            unit = m.group("u").lower()
            if unit.startswith("h"):
                if n > 720:
                    continue
                due = (received + timedelta(hours=n)).date()
            elif unit.startswith("d"):
                if n > 90:
                    continue
                due = today + timedelta(days=n)
            else:
                if n > 12:
                    continue
                due = today + timedelta(weeks=n)
            if claim(m.start(), m.end()):
                out.append(_candidate(text, m.start(), m.end(), received, due, deadline=True, clock=False))

    for m in _END_OF_WEEK.finditer(text):
        if today.weekday() > 4:
            continue
        friday = today + timedelta(days=4 - today.weekday())
        if m.group("which").lower() == "next":
            friday += timedelta(days=7)
        if claim(m.start(), m.end()):
            out.append(_candidate(text, m.start(), m.end(), received, friday, deadline=True, clock=False))

    for m in _ORDINAL_DAY.finditer(text):
        dom = int(m.group("d"))
        if not 1 <= dom <= 31:
            continue
        target = None
        year, month = today.year, today.month
        for _ in range(3):
            c = _safe_date(year, month, dom)
            if c is not None and c >= today:
                target = c
                break
            month += 1
            if month > 12:
                year, month = year + 1, 1
        if target is not None and claim(m.start(), m.end()):
            out.append(_candidate(text, m.start(), m.end(), received, target,
                                  deadline=m.group("cue").lower() in ("by", "before", "until")))

    for m in _RELATIVE_DAY.finditer(text):
        word = m.group("w").lower()
        day = today + timedelta(days=1 if word == "tomorrow" else 0)
        cand = _candidate(text, m.start(), m.end(), received, day)
        if word != "tomorrow" and not (cand["has_time"] or cand["deadline"]):
            continue    # "apply today" is not an appointment
        if claim(m.start(), m.end()):
            out.append(cand)

    for m in _WEEKDAY.finditer(text):
        word = m.group("wd").lower()
        mod = " ".join((m.group("mod") or "").lower().split())
        if _WD_RANGE_AFTER.match(text, m.end()) or _WD_RANGE_BEFORE.search(text[max(0, m.start() - 16):m.start()]):
            continue    # "Monday to Friday" is office hours
        tail = _NEXT_WEEK_AFTER.match(text, m.end())
        week_on = None if tail or m.group("dom") else _WEEK_AFTER.match(text, m.end())
        lead_next = _NEXT_WEEK_BEFORE.search(text[max(0, m.start() - 20):m.start()])
        end = (tail or week_on).end() if (tail or week_on) else m.end()
        probe = _candidate(text, m.start(), end, received, today)
        if len(word) <= 5 and not mod:
            continue    # a bare "wed" or "thu" is too easily something else
        if not (mod or probe["has_time"] or tail or week_on or lead_next
                or _WD_LABEL_BEFORE.search(text[max(0, m.start() - 10):m.start()])):
            continue
        wd = _WEEKDAYS[word]
        delta = (wd - today.weekday()) % 7
        is_deadline = mod in ("by", "before", "until", "till") or probe["deadline"]
        chosen: date | None = None
        readings: list[date] = []
        monday_next = today + timedelta(days=7 - today.weekday())
        if tail or lead_next:
            chosen = monday_next + timedelta(days=wd)       # "Tuesday next week"
        elif week_on:
            chosen = today + timedelta(days=(delta or 7) + 7)   # "Tuesday week"
        elif mod == "next":
            first = today + timedelta(days=delta or 7)
            if first.isocalendar()[:2] == today.isocalendar()[:2] or today.weekday() > 4:
                readings = [first, first + timedelta(days=7)]   # this week's or next week's
            else:
                chosen = first
        elif delta == 0:
            if probe["has_time"]:
                later_today = probe["when"][11:] > received.strftime("%H:%M")
                chosen = today if later_today else today + timedelta(days=7)
            elif is_deadline:
                chosen = today
            else:
                readings = [today, today + timedelta(days=7)]
        else:
            chosen = today + timedelta(days=delta)
        if m.group("dom"):
            # "Thursday 18th": the day of the month has to agree with the weekday.
            dom = int(m.group("dom"))
            by_number = None
            year, month = today.year, today.month
            for _ in range(3):
                c = _safe_date(year, month, dom) if 1 <= dom <= 31 else None
                if c is not None and c >= today:
                    by_number = c
                    break
                month += 1
                if month > 12:
                    year, month = year + 1, 1
            if by_number is None:
                continue
            if by_number.weekday() == wd:
                chosen, readings = by_number, []
            else:
                nearest = chosen or (readings[0] if readings else today + timedelta(days=delta or 7))
                chosen, readings = None, [by_number, nearest]
        if not claim(m.start(), end):
            continue
        if chosen is not None:
            out.append(_candidate(text, m.start(), end, received, chosen, deadline=is_deadline))
        else:
            out.append(_candidate(text, m.start(), end, received, None, readings=readings, deadline=is_deadline))

    labelled = list(_TIME_LABEL.finditer(text))
    plain_days = [c for c in out if not c["has_time"] and not c["ambiguous"] and not c["deadline"] and not c["past"]]
    if len(labelled) == 1 and len(plain_days) == 1 and not any(c["has_time"] for c in out):
        clock = _clock(labelled[0])
        cand = plain_days[0]
        if clock and abs(labelled[0].start() - cand["pos"]) < 400:
            cand["when"] = f"{cand['when'][:10]}T{clock[0]:02d}:{clock[1]:02d}"
            cand["has_time"], cand["time"], cand["guessed_time"] = True, clock[2], clock[3]
            cand["tz"] = _zone(text, labelled[0].end())
            cand["tz_home"] = cand["tz"].upper() in _TZ_HOME if cand["tz"] else True
            cand["past"] = datetime.fromisoformat(cand["when"]) < received

    out.sort(key=lambda c: c["pos"])
    return out


def _clearly_uk(rd: _Read, text: str) -> bool:
    uk = rd.host.endswith(".uk") or bool(_UK_MARK.search(text))
    return uk and not _US_MARK.search(text)


def extract_when(msg: Message, received: datetime) -> list[dict]:
    """Every date, time and deadline the newest part of the mail states.

    Each candidate is a dict: when (ISO date or date-time, "" if ambiguous),
    has_time, deadline, tz, time, ambiguous, readings, past, theirs, request, aside.
    Relative dates resolve against `received`. Nothing is converted between
    time zones; the label is carried so a person can check it.
    """
    if not isinstance(received, datetime):
        return []
    rd = _read(_tidy(msg))
    return _find_dates(rd.text, received, _clearly_uk(rd, rd.text))


# ------------------------------------------------------------ what he is shown

_UNSAFE = re.compile(r"[<>`\x00-\x1f\x7f-\x9f​-‏‪-‮⁠-⁩﻿]")


def _safe(text: str, cap: int = LIMIT) -> str:
    """Plain text, one line, no markup, bounded."""
    text = _UNSAFE.sub(" ", str(text or ""))
    text = " ".join(text.split())
    if len(text) > cap:
        text = text[:cap - 3].rstrip() + "..."
    return text


def _human(when: str) -> str:
    """2026-12-18T14:00 -> "Fri 18 Dec 14:00"."""
    try:
        if len(when) == 10:
            d = date.fromisoformat(when)
            return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"
        dt = datetime.fromisoformat(when)
        return f"{dt.strftime('%a')} {dt.day} {dt.strftime('%b')} {dt.strftime('%H:%M')}"
    except (ValueError, TypeError):
        return ""


def _short_day(when: str) -> str:
    """2026-12-18 -> "18 Dec"."""
    try:
        d = date.fromisoformat(when[:10])
        return f"{d.day} {d.strftime('%b')}"
    except (ValueError, TypeError):
        return ""


def _either(readings: list[str]) -> str:
    days = [_human(r) for r in readings[:2] if _human(r)]
    return " or ".join(days)


_KIND_LABEL = {
    "acknowledged": "a reply to an application",
    "test": "a test invite",
    "interview": "an interview invite",
    "offer": "an offer",
    "rejected": "a rejection",
    "info": "a mail about an application",
}


def _plan(kind: str, v: _Verdict, cands: list[dict]) -> tuple[dict | None, str, bool, str]:
    """(event, action needed, needs a look, a note on the date) for a confident finding."""
    usable = [c for c in cands if not c["past"] and not c["theirs"]]
    unsure = [c for c in usable if c["ambiguous"]]
    fixed = [c for c in usable if not c["ambiguous"] and not c["deadline"] and not c["aside"]]
    due = sorted((c for c in usable if not c["ambiguous"] and c["deadline"] and not c.get("closure")),
                 key=lambda c: c["when"])
    sig = v.sig

    def zone_note(c: dict) -> tuple[str, bool]:
        bits = []
        look = False
        if c["has_time"] and c["tz"]:
            if c["tz_home"]:
                bits.append(f"{c['time']} {c['tz']}")
            else:
                bits.append(f"{c['time']} {c['tz']} - check the time zone")
                look = True
        if c["has_time"] and c["guessed_time"]:
            bits.append("time not fully stated, check the mail")
            look = True
        return " - ".join(bits), look

    if kind == "interview":
        what = ("Assessment centre" if sig.centre else "Phone interview" if sig.phone
                else "Video interview" if sig.video else "Interview")
        unsure_fixed = [c for c in unsure if not c["deadline"] and not c["aside"]]
        days = sorted({c["when"][:10] for c in fixed})
        timed = sorted((c for c in fixed if c["has_time"]), key=lambda c: c["when"])
        reply_by = f"Confirm by {_short_day(due[0]['when'])}" if due else ""
        if unsure_fixed and not timed:
            return None, "Check the date in the mail", True, f"date could be {_either(unsure_fixed[0]['readings'])}"
        if len(days) == 1 and not unsure_fixed and (timed or not sig.book_slot):
            pick = timed[0] if timed else fixed[0]
            note, look = zone_note(pick)
            detail = [what]
            if note:
                detail.append(note)
            if not pick["has_time"]:
                detail.append("no time given")
            action = reply_by
            if sig.availability:
                detail.append("proposed, reply to confirm")
                action = "Reply to confirm the time"
            event = {"kind": "interview", "when": pick["when"], "detail": _safe(" - ".join(detail))}
            return event, action, look, ""
        if sig.book_slot:
            event = None
            if due:
                event = {"kind": "deadline", "when": due[0]["when"], "detail": "Book the interview slot by then"}
            return event, "Book a slot", False, ""
        if len(days) > 1 or unsure_fixed:
            return None, "Reply with the time that suits" if sig.availability else "Check the dates in the mail", \
                True, "several dates in the mail"
        if sig.availability:
            return None, "Reply with your availability", False, ""
        event = None
        if due and due[0]["request"]:
            event = {"kind": "deadline", "when": due[0]["when"], "detail": "Reply by then"}
        return event, "Check the mail for the time", True, "no time found"

    if kind == "test":
        if due:
            pick = due[0]
            note, look = zone_note(pick)
            detail = "Do it by then" + (f" - {note}" if note else "")
            event = {"kind": "test", "when": pick["when"], "detail": _safe(detail)}
            return event, f"Do the test by {_short_day(pick['when'])}", look, ""
        unsure_due = [c for c in unsure if c["deadline"]] or unsure
        if unsure_due:
            return None, "Do the test - check the deadline", True, f"date could be {_either(unsure_due[0]['readings'])}"
        timed = sorted((c for c in fixed if c["has_time"] and c["near_test"]), key=lambda c: c["when"])
        if len({c["when"] for c in timed}) == 1:
            note, look = zone_note(timed[0])
            detail = "Test at a set time" + (f" - {note}" if note else "")
            return {"kind": "test", "when": timed[0]["when"], "detail": _safe(detail)}, "", look, ""
        if sig.book_slot:
            return None, "Book a slot", False, ""
        return None, "Do the test", False, ""

    if kind == "offer":
        if due:
            event = {"kind": "deadline", "when": due[0]["when"], "detail": "Reply to the offer by then"}
            return event, f"Reply to the offer by {_short_day(due[0]['when'])}", True, ""
        return None, "Read the offer and reply", True, ""

    if kind == "acknowledged":
        asked = [c for c in due if c["request"]]
        if asked:
            event = {"kind": "deadline", "when": asked[0]["when"], "detail": "Reply by then"}
            return event, f"Reply by {_short_day(asked[0]['when'])}", False, ""
    return None, "", False, ""


def _finding(msg: Message, entry_id: str | None, kind: str, new_status: str | None, event: dict | None,
             confidence: str, needs_look: bool, reason: str, action: str = "") -> Finding:
    return Finding(message_id=msg.id, entry_id=entry_id, kind=kind, new_status=new_status, event=event,
                   confidence=confidence, needs_look=bool(needs_look), reason=_safe(reason),
                   action_needed=_safe(action), received=_received_day(msg))


def _received_day(msg: Message) -> str:
    when = _received(msg)
    return when.date().isoformat() if when is not None else ""


_LOW_NOTE = {
    "mixed": "mixed signals in one mail - read it yourself",
    "conflict": "looks partly like a mailing, partly personal - read it yourself",
    "reschedule": "an interview or call is being moved - read the mail and fix the date",
    "cancelled": "an interview or test may have been cancelled - read the mail",
    "incomplete": "they say the application is not finished",
    "withdrawn": "they say the application was withdrawn",
    "soft_no": "may be bad news, but not said outright - read the mail",
    "unclear": "could not tell what this mail means - read it",
    "weak": "mentions this, but not as a clear invitation - read the mail",
    "secondhand": "a reply or forwarded mail - read it yourself",
    "truncated": "very long mail, only the start was read - read it yourself",
}


def _assess_one(msg: Message, ents: dict[str, Any], keys: dict[str, _Key], status: dict[str, str],
                me: set[str]) -> Finding:
    rd = _read(msg)
    if rd.addr and rd.addr in me:
        return _finding(msg, None, "unrelated", None, None, "high", False, "Your own mail - ignored.")
    v = _classify(rd)
    if v.kind == "unrelated":
        return _finding(msg, None, "unrelated", None, None, "high", False, "Newsletter, alert or account mail - ignored.")

    m = _match(rd, ents, keys)
    sender = _safe(_registrable(rd.host)[0] or "an unknown sender", 40)
    flag = next((f for f in ("mixed", "conflict", "reschedule", "cancelled", "incomplete", "withdrawn",
                             "soft_no", "truncated", "secondhand", "weak", "unclear") if f in v.flags), "")
    label = _KIND_LABEL.get(v.kind, "a mail")
    maybe = "possibly " if v.confidence == "low" and v.kind in MAIL_KINDS else ""

    if m.strength == "ambiguous":
        return _finding(msg, None, v.kind, None, None, "low", "quiet" not in v.flags,
                        _cap(f"{maybe}{label}, but two applications fit: {m.how[11:]}."),
                        "Check which application this is")

    if m.entry_id is None:
        if v.kind in MAIL_KINDS:
            return _finding(msg, None, v.kind, None, None, "low", True,
                            _cap(f"{maybe}{label} from {sender}, but no application matches it."),
                            "Check which application this is")
        if v.flags - {"quiet", "unclear"}:
            return _finding(msg, None, "info", None, None, "low", True,
                            _cap(f"mail from {sender}: {_LOW_NOTE.get(flag, 'read it yourself')}."))
        return _finding(msg, None, "unrelated", None, None, "high", False, "Nothing about an application - ignored.")

    entry = ents[m.entry_id]
    name = _label(entry)
    current = status.get(m.entry_id, getattr(entry, "status", ""))

    if v.kind == "info":
        if "quiet" in v.flags:
            return _finding(msg, m.entry_id, "info", None, None, "low", False,
                            f"{name}: they have what you sent - nothing to do.")
        action = "Finish the application" if "incomplete" in v.flags else ""
        note = _LOW_NOTE.get(flag, "could not tell what this mail means - read it")
        return _finding(msg, m.entry_id, "info", None, None, "low", True, f"{name}: {note}.", action)

    if m.strength != "strong":
        return _finding(msg, m.entry_id, v.kind, None, None, "low", True,
                        f"{name}: {maybe}{label}, matched on the role title only - check it is theirs.")

    if v.confidence != "high":
        note = _LOW_NOTE.get(flag, "not clear enough to act on - read the mail")
        return _finding(msg, m.entry_id, v.kind, None, None, "low", True, f"{name}: {maybe}{label} - {note}.")

    # A confident reading of a mail that clearly belongs to this entry.
    received = _received(msg)
    started = _parse_date(getattr(entry, "first_seen", "") or "")[0]
    if received and started and received.date() < started.date() - timedelta(days=1):
        return _finding(msg, m.entry_id, v.kind, None, None, "low", False,
                        f"{name}: this mail is older than the application, so it was left alone.")

    cands: list[dict] = []
    no_date = received is None
    if received is not None and v.kind != "rejected":
        cands = _find_dates(rd.text, received, _clearly_uk(rd, rd.text))
    event, action, look, date_note = _plan(v.kind, v, cands)
    if no_date and v.kind in ("test", "interview", "offer"):
        event, look, date_note = None, True, "the mail has no readable date, so no day was worked out"

    new_status: str | None = None
    tail = ""
    if current == "rejected":
        event = None
        look = v.kind in ("test", "interview", "offer")
        tail = "but this one is marked as a no - check" if look else "already marked as a no"
        action = action if look else ""
    elif current == "skipped":
        event = None
        look = v.kind != "rejected"
        tail = "but you passed on this one - check" if look else "you had passed on it anyway"
        action = action if look else ""
    elif current not in RANK:
        event, look, tail = None, True, "but its status on the tracker is not one I know"
    elif v.kind == "rejected":
        if current == "offer":
            look, tail = True, "but an offer is on file - read the mail"
        else:
            new_status = "rejected"
    elif RANK[v.kind] > RANK[current]:
        new_status = v.kind
    else:
        tail = f"status stays at {T.STATUS_LABEL.get(current, current).lower()}"
        if v.kind == "acknowledged":
            action = action if event else ""

    if new_status and current in PRE_SENT:
        # His rule (17 Dec 2026): a mail confirming they have his application means he
        # applied, so a pack he was working on moves to Applied without a question.
        # Without such a mail it stays where it is until he moves it himself.
        # 18 Dec 2026: "Filled in Chrome" counts too - BearingPoint and Newmark sat there
        # a day after their receipts arrived.
        if not (current in ("tailored", "filled") and v.kind == "acknowledged"):
            look = True
            tail = "it was not marked as sent - check"

    if v.kind == "acknowledged":
        head = "confirmed they have your application"
    elif v.kind == "rejected":
        head = "said no"
    elif v.kind == "offer":
        head = "made an offer - read the mail yourself"
    elif v.kind == "test":
        head = "sent a test"
        if event:
            head += f", {'due' if event['detail'].startswith('Do it') else 'set for'} {_human(event['when'])}"
    else:
        head = "interview"
        if event and event["kind"] == "interview":
            head += f" on {_human(event['when'])}"
        elif action == "Book a slot":
            head += " invite - book a slot"
        elif action.startswith("Reply with"):
            head += " invite - they want your availability"
        else:
            head += " invite"
        if "also_test" in v.flags:
            head += ", and a test to do first"
            look = True
    if "unfortunately" in v.flags:
        look = True
        date_note = date_note or "has an 'unfortunately' in it, read it"
    if "offer_word" in v.flags:
        look = True
        date_note = date_note or "it also talks about an offer, read it"
    bits = [head] + [b for b in (date_note, tail) if b]
    return _finding(msg, m.entry_id, v.kind, new_status, event, "high", look, f"{name}: {'; '.join(bits)}.", action)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def assess(messages: Any, entries: Any, seen_ids: Iterable[str] | None = None, *,
           me: Iterable[str] = ()) -> list[Finding]:
    """One Finding per new message, oldest mail first.

    Messages whose id is in `seen_ids` are skipped. Nothing is changed here:
    `entries` is only read. `me` is his own address(es); mail he sent himself
    never counts as a reply.
    """
    ents = _entry_map(entries)
    keys = {eid: _Key(e) for eid, e in ents.items()}
    status = {eid: str(getattr(e, "status", "") or "") for eid, e in ents.items()}
    done = {str(s) for s in (seen_ids or ())}
    mine = {str(a).strip().lower() for a in (me or ()) if a}

    batch: list[Message] = []
    try:
        iterable = list(messages or [])
    except TypeError:
        iterable = []
    for item in iterable:
        if isinstance(item, Message):
            batch.append(_tidy(item))
        elif isinstance(item, dict):
            batch.extend(parse_messages([item]))
    far = datetime(9999, 1, 1)
    order = sorted(range(len(batch)), key=lambda i: (_received(batch[i]) or far, i))

    findings: list[Finding] = []
    for i in order:
        msg = batch[i]
        if msg.id in done:
            continue
        done.add(msg.id)
        try:
            finding = _assess_one(msg, ents, keys, status, mine)
        except Exception:   # one unreadable mail must not stop the rest
            finding = Finding(msg.id, None, "info", None, None, "low", True, CRASH_REASON, "")
        findings.append(finding)
        if finding.new_status and finding.entry_id:
            status[finding.entry_id] = finding.new_status
    return findings


def _can_move(current: str, new: str) -> bool:
    """A mail may only move an entry forward, and never out of a finished state."""
    if new not in MAIL_KINDS or current not in RANK:
        return False
    if new == "rejected":
        return current != "offer"
    return RANK[new] > RANK[current]


_NOTE = {
    "acknowledged": "mail: they confirmed receipt",
    "test": "mail: test invite",
    "interview": "mail: interview invite",
    "offer": "mail: offer",
    "rejected": "mail: rejection",
}


def apply(findings: Iterable[Finding], entries: Any, *, on: str | None = None) -> list[str]:
    """Write the findings onto the entries. Returns short lines saying what changed.

    Only confident findings change anything. Running it again with the same
    findings changes nothing: a status never moves twice and the tracker
    refuses a duplicate event.
    """
    ents = _entry_map(entries)
    lines: list[str] = []
    for f in findings or ():
        if not isinstance(f, Finding) or f.confidence != "high" or not f.entry_id:
            continue
        entry = ents.get(f.entry_id)
        if entry is None:
            continue
        name = _label(entry)
        current = str(getattr(entry, "status", "") or "")
        if f.new_status and _can_move(current, f.new_status):
            kept = getattr(entry, "note", "")
            entry.touch(f.new_status, _NOTE[f.new_status], on)
            if current in PRE_SENT and not getattr(entry, "applied_on", ""):
                # Sent before the mail came: the mail's day is the best date there is.
                entry.applied_on = f.received or on or date.today().isoformat()
            if kept and not str(kept).startswith("mail:"):
                entry.note = kept    # his own note outlives ours
            before = T.STATUS_LABEL.get(current, current)
            after = T.STATUS_LABEL.get(f.new_status, f.new_status)
            lines.append(_safe(f"{name}: moved from {before} to {after}"))
        ev = f.event
        if isinstance(ev, dict) and str(getattr(entry, "status", "")) not in ("rejected", "skipped"):
            kind, when = ev.get("kind"), ev.get("when")
            if kind in T.EVENT_KINDS and isinstance(when, str):
                try:
                    added = entry.add_event(kind, when, _safe(ev.get("detail", "")), source=_safe(f"mail:{f.message_id}", 80))
                except (ValueError, TypeError):
                    added = False
                if added:
                    lines.append(_safe(f"{name}: {kind} added for {_human(when)}"))
    return lines


_SUMMARY_ORDER = ("offer", "interview", "test", "rejected", "acknowledged")
_SUMMARY_LABEL = {"offer": "Offer", "interview": "Interview", "test": "Test", "rejected": "Rejected", "acknowledged": "Reply"}


def summary_lines(findings: Iterable[Finding], entries: Any) -> list[str]:
    """Short lines for a phone alert: offers, interviews, tests, rejections, replies, then what needs a look."""
    ents = _entry_map(entries)
    buckets: dict[str, list[str]] = {k: [] for k in _SUMMARY_ORDER + ("look",)}
    for f in findings or ():
        if not isinstance(f, Finding):
            continue
        entry = ents.get(f.entry_id) if f.entry_id else None
        name = _label(entry) if entry is not None else ""
        main = (entry is not None and f.confidence == "high" and f.kind in _SUMMARY_ORDER
                and (f.new_status or f.event or f.action_needed))
        if main:
            bits = [_SUMMARY_LABEL[f.kind], name]
            ev = f.event if isinstance(f.event, dict) else None
            if ev and _human(str(ev.get("when", ""))):
                when = _human(str(ev["when"]))
                bits.append(when if ev.get("kind") == "interview" else f"by {when}")
            elif f.action_needed:
                bits.append(f.action_needed[:1].lower() + f.action_needed[1:])
            if f.needs_look:
                bits.append("check the mail")
            buckets[f.kind].append(_safe(" - ".join(bits), 100))
        elif f.needs_look:
            reason = f.reason.rstrip(".")
            if name and reason.startswith(name + ": "):
                reason = reason[len(name) + 2:]
            bits = ["Look"] + ([name] if name else []) + [_safe(reason, 70)]
            buckets["look"].append(_safe(" - ".join(bits), 110))
    out: list[str] = []
    for key in _SUMMARY_ORDER + ("look",):
        out.extend(buckets[key])
    return out


# ------------------------------------------------------------------------ CLI

def load_seen(path: Path) -> set[str]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    items = raw.get("seen") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return set()
    return {i for i in items if isinstance(i, str)}


def save_seen(seen: Iterable[str], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "seen": sorted(set(seen))}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _say(line: str, out: Any) -> None:
    enc = getattr(out, "encoding", None) or "utf-8"
    out.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")


def main(argv: list[str] | None = None, *, tracker_path: Path | None = None, seen_path: Path | None = None,
         out: Any = None) -> int:
    parser = argparse.ArgumentParser(description="Say what fetched job mail means for the tracker.")
    parser.add_argument("messages", help="JSON file: a list of message dicts (id, sender, subject, date, body)")
    parser.add_argument("--apply", action="store_true", help="write the tracker and remember the mail as processed")
    parser.add_argument("--tracker", default=None, help="tracker file (default: applications/tracker.json)")
    parser.add_argument("--seen", default=None, help="processed-mail file (default: applications/mail_seen.json)")
    parser.add_argument("--me", action="append", default=[], help="your own address; mail from it is ignored")
    args = parser.parse_args(argv)
    out = out or sys.stdout
    tracker_file = Path(args.tracker) if args.tracker else Path(tracker_path or T.TRACKER_PATH)
    seen_file = Path(args.seen) if args.seen else Path(seen_path or SEEN_PATH)

    try:
        raw = json.loads(Path(args.messages).read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError) as exc:
        print(f"Could not read {args.messages}: {_safe(str(exc), 100)}", file=sys.stderr)
        return 2
    messages = parse_messages(raw)
    try:
        entries = T.load(tracker_file)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Could not read the tracker at {tracker_file}: {_safe(str(exc), 100)}", file=sys.stderr)
        return 2
    seen = load_seen(seen_file)

    findings = assess(messages, entries, seen, me=args.me)
    lines = summary_lines(findings, entries)
    if not findings:
        _say("No new mail to look at.", out)
        return 0
    if not lines:
        _say(f"{len(findings)} new mail, nothing that changes anything.", out)
    for line in lines:
        _say(line, out)

    if not args.apply:
        pending = sum(1 for f in findings if f.new_status or f.event)
        if pending:
            _say(f"Nothing written. {pending} update(s) waiting - run again with --apply.", out)
        return 0

    changed = apply(findings, entries)
    if changed:
        T.save(entries, tracker_file)
        _say("Tracker updated:", out)
        for line in changed:
            _say("  " + line, out)
    save_seen(seen | {f.message_id for f in findings}, seen_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
