r"""Turn a day's findings into one page Francois can read in thirty seconds.

The markdown digest is a record: it keeps scores, fact-bank ids, record ids and
a provenance note, because those are what you need when the scorer is wrong.
This page is the opposite - it exists to answer one question per job, which is
"is this worth my morning". So the diagnostics are still here, but folded away
behind a details toggle rather than put in his face.

Nothing is invented. Every sentence on the page comes from the saved posting
record or the tracker; the only transformation is dropping the "M2/M4/M5 - "
prefix from the evidence lines, because the codes mean nothing to him and the
half after the dash already reads as English.
"""

from __future__ import annotations

import html
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracker as tracker_mod  # noqa: E402
from screening import CV_FILES  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

# Fact-bank prefix at the head of an evidence line, e.g. "M2/M4/M5 - ".
EVIDENCE_PREFIX = re.compile(r"^([A-Z]\d+(?:/[A-Z]?\d+)*)\s*[-–]\s*")


def plain(evidence: str) -> tuple[str, str]:
    """Split "M2/M4/M5 - construction lending" into the codes and the English."""
    m = EVIDENCE_PREFIX.match(evidence)
    if not m:
        return "", evidence
    return m.group(1), evidence[m.end():]


def freshness(posted: str | None) -> str:
    if not posted:
        return ""
    try:
        when = datetime.fromisoformat(posted.replace("Z", "+00:00")).date()
    except ValueError:
        return ""
    days = (date.today() - when).days
    if days <= 0:
        return "posted today"
    if days == 1:
        return "posted yesterday"
    if days < 14:
        return f"posted {days} days ago"
    if days < 60:
        return f"posted {days // 7} weeks ago"
    months = days // 30
    return f"posted {months} month{'s' if months > 1 else ''} ago"


def staleness_flag(posted: str | None) -> bool:
    """True when a posting is old enough that it may already be filled."""
    if not posted:
        return False
    try:
        when = datetime.fromisoformat(posted.replace("Z", "+00:00")).date()
    except ValueError:
        return False
    return (date.today() - when).days > 90


def load_records(day: str) -> list[dict[str, Any]]:
    folder = REPO_ROOT / "jobs" / "postings" / day
    if not folder.exists():
        raise SystemExit(f"No saved postings for {day} at {folder}")
    out = []
    for f in sorted(folder.glob("*.json")):
        if f.name.startswith("_"):
            continue
        out.append(json.loads(f.read_text(encoding="utf-8")))
    out.sort(key=lambda r: r.get("assessment", {}).get("score", 0), reverse=True)
    return out


def split_tiers(records: list[dict[str, Any]]) -> tuple[list, list]:
    """Shortlist and near misses, both sorted by score.

    Older runs wrote no verdict, so a record without one is treated as
    shortlisted - that is what the folder used to mean.
    """
    short, near = [], []
    for r in records:
        if r.get("assessment", {}).get("verdict", "shortlist") == "shortlist":
            short.append(r)
        else:
            near.append(r)
    return short, near


def card(index: int, rec: dict[str, Any], entry: Any | None) -> str:
    a = rec.get("assessment", {})
    role = html.escape(rec.get("title", "Untitled role"))
    company = html.escape(rec.get("company", ""))
    bits = [rec.get("city") or "", rec.get("region") or "", rec.get("country") or ""]
    loc: list[str] = []
    for b in bits:
        if b and b not in loc:
            loc.append(b)
    location = html.escape(", ".join(loc))
    url = html.escape(rec.get("url", ""), quote=True)
    pid = f"{rec.get('source')}:{rec.get('source_id')}"

    reasons = "".join(
        f"<li>{html.escape(plain(e)[1])}</li>" for e in a.get("evidence", [])
    )
    notes = "".join(
        f'<p class="note">{html.escape(n)}</p>' for n in a.get("notes", [])
    )

    fresh = freshness(rec.get("posted"))
    stale = (
        '<span class="chip chip-warn">may already be filled</span>'
        if staleness_flag(rec.get("posted"))
        else ""
    )

    status = entry.status if entry else "shortlisted"
    # A near miss is not "worth a look" - it is the opposite, and saying so on a
    # card sitting under a "held back" heading reads as a contradiction. Only a
    # posting he has actually acted on overrides this.
    if a.get("verdict", "shortlist") != "shortlist" and (entry is None or entry.status == "shortlisted"):
        status, status_label = "held", "Held back"
    else:
        status_label = html.escape(tracker_mod.STATUS_LABEL.get(status, status))
    chase = tracker_mod.needs_chase(entry) if entry else 0
    chase_chip = (
        f'<span class="chip chip-warn">no reply in {chase + tracker_mod.CHASE_AFTER_DAYS} days &mdash; worth a chase</span>'
        if chase
        else ""
    )

    reason = a.get("flag_reason", "")
    reason_block = (
        f'<p class="held">{html.escape(reason)}</p>' if reason else ""
    )

    codes = ", ".join(sorted({plain(e)[0] for e in a.get("evidence", []) if plain(e)[0]}))
    detail_rows = [
        ("Match score", f"{a.get('score', 0):.2f}"),
        ("Fact-bank evidence", codes or "&mdash;"),
        ("Signals", ", ".join(a.get("signals", [])) or "&mdash;"),
        ("Bracket", a.get("target", "")),
        ("Tailor from", CV_FILES.get(a.get("cv_track", "lending"), "resume.tex")),
        ("Employment", rec.get("employment_type") or "not stated"),
        ("Workplace", (rec.get("workplace") or "not stated").replace("_", " ")),
        ("Found via", rec.get("query") or rec.get("source", "")),
        ("Record id", pid),
    ]
    details = "".join(
        f"<tr><th>{html.escape(str(k))}</th><td>{v if k in ('Fact-bank evidence', 'Signals') else html.escape(str(v))}</td></tr>"
        for k, v in detail_rows
    )

    return f"""
    <article class="card" data-status="{html.escape(status)}">
      <header>
        <span class="rank">{index}</span>
        <div class="headline">
          <h2>{role}</h2>
          <p class="company">{company}{' &middot; ' + location if location else ''}</p>
        </div>
        <span class="status status-{html.escape(status)}">{status_label}</span>
      </header>

      <div class="chips">
        {f'<span class="chip">{html.escape(fresh)}</span>' if fresh else ''}
        {stale}
        {chase_chip}
        <span class="chip">{html.escape(CV_FILES.get(a.get("cv_track", "lending"), "resume.tex"))}</span>
      </div>

      {reason_block}

      <div class="why">
        <h3>Why this one</h3>
        <ul>{reasons or '<li>Matched on sector and role, no single standout.</li>'}</ul>
        {notes}
      </div>

      <div class="actions">
        <a class="btn btn-primary" href="{url}" target="_blank" rel="noopener">Read the posting</a>
        <button class="btn btn-ghost" data-copy="/apply {index}">Copy apply command</button>
      </div>

      <details>
        <summary>How it scored</summary>
        <table>{details}</table>
      </details>
    </article>
    """


def render(day: str) -> str:
    records = load_records(day)
    shortlisted, near = split_tiers(records)
    entries = tracker_mod.load()
    cards = "\n".join(
        card(i, r, entries.get(f"{r.get('source')}:{r.get('source_id')}"))
        for i, r in enumerate(shortlisted, start=1)
    )
    near_cards = "\n".join(
        card(i, r, entries.get(f"{r.get('source')}:{r.get('source_id')}"))
        for i, r in enumerate(near, start=len(shortlisted) + 1)
    )
    near_block = (
        f"""<details class="tier">
      <summary><strong>{len(near)} held back</strong> &mdash; each with the reason.
      The scorer is not always right; if one of these looks good, say so and it gets promoted.</summary>
      {near_cards}
    </details>"""
        if near
        else ""
    )

    applied = sum(1 for e in entries.values() if e.status in ("submitted", "acknowledged", "interview", "offer"))
    chases = sum(1 for e in entries.values() if tracker_mod.needs_chase(e))
    pretty_day = datetime.strptime(day, "%Y-%m-%d").strftime("%A %-d %B %Y")

    chase_line = (
        f"<p class=\"alert\">{chases} application{'s' if chases != 1 else ''} with no reply for over "
        f"{tracker_mod.CHASE_AFTER_DAYS} days. Worth a chase.</p>"
        if chases
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jobs &mdash; {html.escape(pretty_day)}</title>
<meta name="claude:search" content="A daily shortlist of real estate finance and credit jobs worth applying to, ranked best first. Each job is a card giving the employer, location, how recently it was posted, and a short plain-English reason it is a good match, with a button through to the original posting and a toggle revealing how it scored. Also called a job digest, job feed, application shortlist or careers dashboard.">
<style>
  :root {{
    --ink: #1a1a1a; --ink-soft: #5c5c5c; --line: #e4e0d8;
    --bg: #faf9f6; --card: #ffffff; --accent: #1f4e46; --warn: #8a5a1b;
    --warn-bg: #fdf4e3;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --ink: #ece9e3; --ink-soft: #a3a09a; --line: #32302c;
      --bg: #171614; --card: #201f1c; --accent: #7fb5a8; --warn: #e0b36a;
      --warn-bg: #2a2114;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 2rem 1.25rem 4rem;
    background: var(--bg); color: var(--ink);
    font: 16px/1.55 ui-sans-serif, -apple-system, "Segoe UI", system-ui, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  main {{ max-width: 44rem; margin: 0 auto; }}
  .page-head {{ margin-bottom: 2rem; }}
  .page-head h1 {{ font-size: 1.5rem; margin: 0 0 .35rem; letter-spacing: -0.01em; }}
  .page-head p {{ margin: 0; color: var(--ink-soft); font-size: .95rem; }}
  .alert {{
    margin: 1rem 0 0; padding: .7rem .9rem; border-radius: 8px;
    background: var(--warn-bg); color: var(--warn); font-size: .9rem;
    border: 1px solid color-mix(in srgb, var(--warn) 25%, transparent);
  }}
  .card {{
    background: var(--card); border: 1px solid var(--line); border-radius: 12px;
    padding: 1.25rem; margin-bottom: 1rem;
  }}
  .card header {{ display: flex; gap: .85rem; align-items: flex-start; }}
  .rank {{
    flex: none; width: 1.75rem; height: 1.75rem; border-radius: 50%;
    background: var(--accent); color: var(--card);
    display: grid; place-items: center; font-size: .85rem; font-weight: 600;
  }}
  .headline {{ flex: 1 1 auto; min-width: 0; }}
  .card h2 {{ font-size: 1.08rem; margin: 0 0 .15rem; line-height: 1.35; }}
  .company {{ margin: 0; color: var(--ink-soft); font-size: .9rem; }}
  .status {{
    flex: none; font-size: .72rem; text-transform: uppercase; letter-spacing: .05em;
    padding: .25rem .5rem; border-radius: 5px; border: 1px solid var(--line);
    color: var(--ink-soft); white-space: nowrap;
  }}
  .status-held {{ opacity: .75; }}
  .status-submitted, .status-acknowledged, .status-interview, .status-offer {{
    background: var(--accent); color: var(--card); border-color: var(--accent);
  }}
  .chips {{ display: flex; flex-wrap: wrap; gap: .4rem; margin: .8rem 0 0; }}
  .chip {{
    font-size: .78rem; color: var(--ink-soft);
    border: 1px solid var(--line); border-radius: 20px; padding: .15rem .6rem;
  }}
  .chip-warn {{ color: var(--warn); background: var(--warn-bg); border-color: transparent; }}
  .why {{ margin-top: 1rem; }}
  .why h3 {{
    font-size: .74rem; text-transform: uppercase; letter-spacing: .07em;
    color: var(--ink-soft); margin: 0 0 .4rem; font-weight: 600;
  }}
  .why ul {{ margin: 0; padding-left: 1.1rem; }}
  .why li {{ margin-bottom: .2rem; }}
  .note {{ margin: .6rem 0 0; font-size: .88rem; color: var(--ink-soft); font-style: italic; }}
  .actions {{ display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1.1rem; }}
  .btn {{
    font: inherit; font-size: .88rem; padding: .45rem .9rem; border-radius: 7px;
    cursor: pointer; text-decoration: none; display: inline-block; border: 1px solid var(--accent);
  }}
  .btn-primary {{ background: var(--accent); color: var(--card); }}
  .btn-ghost {{ background: transparent; color: var(--accent); }}
  .btn:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
  details {{ margin-top: 1rem; border-top: 1px solid var(--line); padding-top: .7rem; }}
  summary {{
    cursor: pointer; font-size: .8rem; color: var(--ink-soft);
    list-style: none; user-select: none;
  }}
  summary::-webkit-details-marker {{ display: none; }}
  summary::before {{ content: "▸ "; }}
  details[open] summary::before {{ content: "▾ "; }}
  details table {{ width: 100%; border-collapse: collapse; margin-top: .6rem; font-size: .82rem; }}
  details th {{
    text-align: left; font-weight: 500; color: var(--ink-soft);
    padding: .25rem .6rem .25rem 0; vertical-align: top; white-space: nowrap;
  }}
  details td {{ padding: .25rem 0; word-break: break-word; }}
  .held {{
    margin: .9rem 0 0; padding: .55rem .75rem; border-radius: 7px;
    background: var(--warn-bg); color: var(--warn); font-size: .86rem;
    border: 1px solid color-mix(in srgb, var(--warn) 22%, transparent);
  }}
  .tier {{ margin-top: 2rem; border: none; padding: 0; }}
  .tier > summary {{
    font-size: .95rem; color: var(--ink); padding: .8rem 0;
    border-top: 1px solid var(--line); border-bottom: 1px solid var(--line);
    margin-bottom: 1rem;
  }}
  .tier > summary strong {{ color: var(--accent); }}
  footer {{ margin-top: 2.5rem; font-size: .82rem; color: var(--ink-soft); }}
  footer code {{
    background: color-mix(in srgb, var(--ink) 7%, transparent);
    padding: .1rem .35rem; border-radius: 4px; font-size: .95em;
  }}
</style>
</head>
<body>
<main>
  <div class="page-head">
    <h1>{len(records)} worth a look</h1>
    <p>{html.escape(pretty_day)} &middot; {applied} applied so far</p>
    {chase_line}
  </div>

  {cards}

  {near_block}

  <footer>
    <p>Say <code>/apply 1</code> (or any number above) and the CV gets tailored to that
    posting, the evidence map and gap report get written, and the tracker updates.
    Nothing is submitted without you.</p>
  </footer>
</main>
<script>
  document.querySelectorAll("[data-copy]").forEach(function (b) {{
    b.addEventListener("click", function () {{
      var text = b.getAttribute("data-copy");
      var done = function () {{
        var was = b.textContent;
        b.textContent = "Copied";
        setTimeout(function () {{ b.textContent = was; }}, 1400);
      }};
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(text).then(done, done);
      }} else {{
        done();
      }}
    }});
  }});
</script>
</body>
</html>
"""


def main(argv: list[str]) -> int:
    day = argv[1] if len(argv) > 1 else date.today().isoformat()
    out = REPO_ROOT / "jobs" / "digests" / f"{day}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(day), encoding="utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
