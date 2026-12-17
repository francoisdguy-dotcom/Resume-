#!/usr/bin/env python3
"""Regression tests for screening and normalisation.

    python3 scripts/test_screening.py

The gates are regex-based and will need tuning as real postings expose cases they
get wrong. These tests exist so tuning one pattern does not silently break
another - particularly the hard gates, where a false negative puts an unsupported
claim within reach of the CV.

No network access. Pure functions only.
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from jobsources.posting import Posting, html_to_text, slugify  # noqa: E402
from screening import (  # noqa: E402
    assess, classify_target, cv_track, decide, required_years, starts_immediately,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}: got {got!r}, wanted {want!r}")


def section(name: str) -> None:
    print(f"\n{name}")
    print("-" * len(name))


# ---------------------------------------------------------------- verdicts
section("Verdicts")

VERDICT_CASES = [
    # (title, description, geo_weight, country, expected verdict)
    ("Graduate Analyst, Development Finance",
     "Underwrite construction loans, test LTV and DSCR, monitor drawdowns against "
     "budget, assess cost overrun risk on residential development. Graduate programme.",
     1.0, "United Kingdom", "shortlist"),
    ("Off-Cycle Intern, Real Estate Debt",
     "Six-month off-cycle placement supporting underwriting of development finance "
     "transactions. Must be authorised to work in the UK; no sponsorship available.",
     1.0, "United Kingdom", "shortlist"),
    # Says nothing about timing, so it reads as a desk to fill now - and the MSc
    # runs to August 2027. A strong fit, held back for timing.
    ("Analyst, Special Situations",
     "Distressed real estate debt, workouts, enforcement and recovery on "
     "non-performing loans. Assess restructuring options and covenants.",
     1.0, "United Kingdom", "flagged"),
    # The same role as a part-time placement is one he can do alongside the course.
    ("Analyst, Special Situations (Part-Time)",
     "Part-time role alongside study. Distressed real estate debt, workouts, enforcement "
     "and recovery on non-performing loans. Assess restructuring options and covenants.",
     1.0, "United Kingdom", "shortlist"),
    # Generic credit work is real but undifferentiated - below threshold.
    ("Credit Analyst",
     "Corporate credit analysis for mid-market lending. Prepare credit papers.",
     1.0, "United Kingdom", "flagged"),
    # Hard gates must flag regardless of how good the rest of the match is.
    ("Real Estate Credit Analyst",
     "Underwrite CRE development loans, construction monitoring, enforcement work. "
     "Argus Enterprise cash flow modelling essential.",
     1.0, "United Kingdom", "flagged"),
    ("Real Estate Analyst",
     "Development finance underwriting. CFA charterholder or Level II candidate required.",
     1.0, "United Kingdom", "flagged"),
    ("Property Analyst",
     "Construction lending and development appraisal. MRICS required.",
     1.0, "United Kingdom", "flagged"),
    ("Finance Analyst",
     "Real estate lending team. Qualified accountant (ACA or ACCA) essential.",
     1.0, "United Kingdom", "flagged"),
    # A graduate scheme that trains towards chartership is not a job that
    # demands it. The first live run with TargetJobs held these back wrongly.
    ("Graduate Chartered Surveyor 2027",
     "Two-year graduate programme starting September 2027 in commercial property valuation "
     "and investment. We support you through your APC to become a chartered surveyor (MRICS).",
     1.0, "United Kingdom", "shortlist"),
    ("Graduate Surveyor, Valuation - September 2027",
     "Join our real estate valuation team on the graduate scheme starting September 2027. "
     "You will work towards MRICS with a structured training programme.",
     1.0, "United Kingdom", "shortlist"),
    # Summer internships closed to him: he finishes in 2027.
    ("Asset Management Intern - London (July 2027 Start)",
     "Six-week real estate asset management internship in our Value and Risk Advisory team. "
     "To apply for this role you need to be in your penultimate year of University.",
     1.0, "United Kingdom", "flagged"),
    ("Private Markets Internship, Real Estate",
     "Eight-week summer internship in real estate private markets from 28 June 2027. Minimum "
     "requirements: expected graduation date of Summer 2028 (penultimate year student, or "
     "final year student intending to study a Master's degree).",
     1.0, "United Kingdom", "flagged"),
    # Open to him: finalists and postgraduates are named.
    ("Real Estate Summer Internship 2027",
     "Ten-week real estate debt internship supporting underwriting of development finance "
     "transactions. Open to penultimate or final year students and to Master's students "
     "graduating in 2027.",
     1.0, "United Kingdom", "shortlist"),
    # A graduate job with a named start before the course ends.
    ("Graduate Surveyor, Business Space Agency",
     "We are looking for a Graduate Surveyor to join our commercial property agency and "
     "valuation team in January 2027. Structured training towards your APC.",
     1.0, "United Kingdom", "flagged"),
    # Dates that are not the start: the closing date and the assessment day.
    ("Graduate Surveyor 2027",
     "Graduate programme in commercial property valuation and investment, with support through "
     "your APC. Applications close: 4th January 2027. Interviews begin in February 2027. "
     "Programme starts: 6th September 2027.",
     1.0, "United Kingdom", "shortlist"),
    # An internship that starts in January is one he can do alongside the course.
    ("Off-Cycle Intern, Real Estate Debt",
     "Six-month off-cycle internship starting January 2027, supporting underwriting of "
     "development finance transactions.",
     1.0, "United Kingdom", "shortlist"),
    # Still held back: the role needs someone who is already chartered.
    ("Property Surveyor",
     "Commercial property valuation for our real estate lending team. You must be a "
     "chartered surveyor; MRICS essential. We also mentor APC candidates.",
     1.0, "United Kingdom", "flagged"),
    ("Graduate Surveyor",
     "Graduate programme starting September 2027, real estate valuation. MRICS is required "
     "at the point of joining.",
     1.0, "United Kingdom", "flagged"),
    # Seniority above analyst level.
    ("Vice President, Real Estate Credit",
     "Lead CRE debt underwriting. 8 years of experience required.",
     1.0, "United Kingdom", "flagged"),
    # Outside his field entirely.
    ("Board Certified Behavior Analyst",
     "Clinical behaviour analysis in a paediatric setting. 3 years of experience.",
     1.0, "United States", "flagged"),
    ("Barista", "Make coffee. Friendly team.", 1.0, "United Kingdom", "flagged"),
    # --- the cases a real run got wrong, kept as regressions -----------------
    # This outranked every genuine posting in the first live digest. It is
    # real-estate-adjacent SALES, so the sector gate legitimately passes: the body
    # mentions property, lending, mortgages and underwriting. What promoted it was
    # three coincidental substring matches plus no title weighting.
    ("High-Ticket B2C Sales Closer. Inbound Leads Provided. 1st Year OTE $100K-150K",
     "Speak with distressed homeowners about their property. Experience in real "
     "estate lending, mortgage or underwriting is useful but traditional real "
     "estate-agent experience is not automatically an advantage. Compensation: "
     "base or recoverable draw plus performance-based commission. Inbound leads "
     "provided, no cold-calling.",
     1.0, "United States", "flagged"),
    # Ranked second in that same digest, on "incident response" and T1 tech terms.
    ("Information Security Manager - 12 month FTC",
     "Lead information security for a property data business. Mortgage and "
     "valuation platforms. ISO 27001, SIEM, incident response. Python and SQL "
     "queries across the data estate.",
     1.0, "United Kingdom", "flagged"),
    # Title carries no role noun in his field, so body matches are coincidence.
    ("Operations Coordinator",
     "Support a real estate lending team. Credit files, underwriting packs, "
     "drawdown schedules and covenant monitoring.",
     1.0, "United Kingdom", "flagged"),
]

for title, desc, geo, country, want in VERDICT_CASES:
    result = assess(title, desc, geo, country)
    got = decide(result, 5.0)
    check(f"verdict[{title[:38]}]", got, want)
    print(f"  {got:<10} score={result.score:<6} {title[:46]}")


# ------------------------------------------------- sector gate separates noise
section("Sector gate")

# A posting with no sector signal must score zero sector, so the digest counts it
# as outside his field rather than listing it as a near miss.
check("barista sector", assess("Barista", "Make coffee.").sector_score, 0.0)
check(
    "clinical sector",
    assess("Board Certified Behavior Analyst", "Clinical behaviour analysis.").sector_score,
    0.0,
)
nonzero = assess("Credit Analyst", "Mid-market lending credit papers.").sector_score
print(f"  barista=0.0  clinical=0.0  generic credit={nonzero}")
if nonzero <= 0:
    FAILURES.append("generic credit posting should carry a non-zero sector score")


# -------------------------------------------- differentiators outrank generics
section("Differentiators outrank generic sector matches")

generic = assess(
    "Credit Analyst",
    "Real estate lending. Underwrite loans and prepare credit papers for committee.",
    1.0, "United Kingdom",
)
specific = assess(
    "Credit Analyst",
    "Real estate lending. Underwrite construction and development loans, monitor "
    "drawdowns against budget, stress cost overrun and programme delay.",
    1.0, "United Kingdom",
)
print(f"  generic={generic.score}  construction-specific={specific.score}")
if specific.score <= generic.score:
    FAILURES.append(
        "a construction/development posting must outrank an otherwise identical "
        "generic one - that ordering is the whole point of the weighting"
    )


# ---------------------------------------------------------- target classifier
section("Target classification")

check("grad", classify_target("Graduate Analyst", "Our graduate programme."), "graduate-2027")
check("intern", classify_target("Summer Analyst", "Off-cycle placement."), "off-cycle-internship")
check("neither", classify_target("Credit Analyst", "Underwrite loans."), "experienced-or-unclear")
# Internship wins when a posting mentions both, since it is the more specific signal.
check("both", classify_target("Graduate Internship", "Graduate internship programme."),
      "off-cycle-internship")
print("  graduate / internship / neither / both-prefers-internship: checked")


# -------------------------------------------------------------- years parsing
section("Years-of-experience parsing")

for text, want in [
    ("8 years of experience", 8),
    ("3-5 years experience", 3),
    ("7+ years PQE", 7),
    ("minimum 2 years' experience", 2),
    ("in 2024 we grew the book", None),
    ("no experience necessary", None),
    ("", None),
]:
    got = required_years(text)
    check(f"years[{text[:28]}]", got, want)
print("  7 cases checked, including the 2024-is-not-a-requirement case")


# ------------------------------------------------------- right-to-work bonus
section("Right-to-work inversion (S1)")

plain = assess("Analyst, Real Estate Debt", "Underwrite CRE loans.", 1.0, "United States")
no_sponsor = assess(
    "Analyst, Real Estate Debt",
    "Underwrite CRE loans. Must be legally authorized to work in the United States; "
    "no sponsorship available.",
    1.0, "United States",
)
print(f"  plain={plain.score}  rules-out-sponsorship={no_sponsor.score}")
if no_sponsor.score <= plain.score:
    FAILURES.append(
        "ruling out sponsorship must score HIGHER - he holds both citizenships, so it "
        "thins the field without excluding him (S1)"
    )
if not any("sponsorship" in n for n in no_sponsor.notes):
    FAILURES.append("the sponsorship inversion should be explained in the notes")


# -------------------------------------------------------------- normalisation
section("Normalisation")

post = Posting(
    source="workable_search", source_id="abc", title="Credit Analyst, Development Finance",
    company="Example Debt Partners", url="https://example.com",
    city="London", region="England", country="United Kingdom",
)
check("id", post.id, "workable_search:abc")
check("dir_name", post.dir_name, "example-debt-partners-credit-analyst-development-finance")
check("location", post.location_label, "London, England, United Kingdom")
# A region that merely repeats the city should not be printed twice.
check("dup city/region",
      Posting(source="s", source_id="i", title="T", company="C", url="u",
              city="London", region="London", country="United Kingdom").location_label,
      "London, United Kingdom")
# Same role, same place, different source ids - must share a fingerprint.
a = Posting(source="workable_search", source_id="1", title="Credit Analyst",
            company="Acme", url="u1", city="London", country="United Kingdom")
b = Posting(source="reed", source_id="999", title="Credit Analyst",
            company="Acme", url="u2", city="London", country="United Kingdom")
check("cross-source fingerprint", a.fingerprint, b.fingerprint)
check("html bullets",
      html_to_text("<p>Lead <b>underwriting</b></p><ul><li>LTV &amp; DSCR</li></ul>"),
      "Lead underwriting\n- LTV & DSCR")
check("slugify", slugify("Credit Analyst, Development Finance!"),
      "credit-analyst-development-finance")
print("  id / dir_name / location / dedup / html / slug: checked")


# ------------------------------------------------- title gate and negatives
section("Title gate and negative signals")

from screening import title_relevance  # noqa: E402

check("no role noun", title_relevance("High-Ticket B2C Sales Closer"), 0.0)

# Titles that name the work precisely without using a role noun. Both of these
# were false negatives in a live run: draws administration is M2/M6 and special
# assets is M7, and they were rejected for saying "Coordinator" and "Officer".
for title in ["Draws Coordinator", "Special Assets Officer", "Loan Servicing Officer",
              "Construction Loan Administrator"]:
    if title_relevance(title) <= 0:
        FAILURES.append(f"{title!r} names his field via a domain term and must pass the gate")

# Generic role nouns alone must still NOT pass - nothing here names his field.
for title in ["Operations Coordinator", "Information Security Manager",
              "Fractional MLRO / Nominated Officer"]:
    if title_relevance(title) > 0:
        FAILURES.append(f"{title!r} names no part of his field and must not pass the gate")

# Every flagged posting must say which gate fired, and say it truthfully.
for title, desc, want_fragment in [
    ("Real Estate Analyst", "Argus Enterprise required.", "Argus"),
    ("Operations Coordinator", "Real estate lending team, drawdown schedules.", "Title names no role"),
    ("Barista", "Make coffee.", "Outside his field"),
    # Reason updated 15 Dec 2026: once real estate became a requirement rather
    # than one sector among several, this posting stopped being "a bit short" and
    # became "not his field". The new reason names the real blocker - mid-market
    # corporate credit is the exact case the anchor rule was written for.
    # Reason updated again the same day, when the finance areas he picked came in.
    ("Credit Analyst", "Mid-market corporate credit papers.", "finance area you picked"),
]:
    a = assess(title, desc, 1.0, "United Kingdom")
    decide(a, 5.0)
    if want_fragment.lower() not in a.flag_reason.lower():
        FAILURES.append(
            f"flag_reason for {title!r} should mention {want_fragment!r}, "
            f"got {a.flag_reason!r}"
        )
print("  domain-term titles pass, generic ones do not, flag reasons are truthful")
check("one role noun", round(title_relevance("Credit Manager"), 1), 1.2)
if title_relevance("Real Estate Lending Underwriter") <= title_relevance("Operations Coordinator"):
    FAILURES.append("a title naming the actual role must outscore one that does not")

sales = assess(
    "High-Ticket Sales Closer OTE $150K",
    "Real estate lending and mortgage underwriting exposure. Distressed homeowners. "
    "Recoverable draw plus uncapped commission. Inbound leads.",
    1.0, "United States",
)
underwriter = assess(
    "Real Estate Lending Underwriter",
    "Underwrite construction and development loans against LTV, LTC and DSCR. "
    "Monitor drawdowns and covenant compliance.",
    1.0, "United States",
)
print(f"  sales closer={sales.score}  real underwriter={underwriter.score}")
if sales.score >= underwriter.score:
    FAILURES.append(
        "a commission sales role must NOT outrank a real underwriting role - "
        "this is the exact inversion the first live digest produced"
    )
if sales.negative_score >= 0:
    FAILURES.append("commission sales language should carry a negative score")

# The tightened patterns must no longer fire on ordinary business prose.
for phrase, signal in [
    ("recoverable draw plus commission", "construction_development"),
    ("speak with distressed homeowners", "enforcement_workout"),
    ("not automatically an advantage", "technical_build"),
]:
    got = assess("Analyst", phrase).signals
    if signal in got:
        FAILURES.append(f"{signal!r} still fires on {phrase!r} - pattern too loose")
print("  tightened patterns no longer fire on: draw / distressed homeowners / automatically")



# Negation. Found live: High Rise Capital's posting says "This is not an
# entry-level position" and was bucketed graduate-2027, because the phrase
# contains "entry-level". Negation is where a keyword matcher reads a posting
# exactly backwards, and it started to matter once availability was fixed to
# September 2027 - a mislabelled intake makes an impossible role look open.
check(
    "negation: 'not an entry-level position'",
    classify_target("Commercial Finance Advisor", "This is not an entry-level position. 5+ years required."),
    "experienced-or-unclear",
)
check(
    "negation: 'not suitable for recent graduates'",
    classify_target("Analyst", "We are not suitable for recent graduates."),
    "experienced-or-unclear",
)
check(
    "a real entry-level posting still classifies",
    classify_target("Draws Coordinator", "Draws Coordinator (Entry-Level). This entry-level role supports..."),
    "graduate-2027",
)
print("  negation guard holds; a genuine entry-level posting still classifies")

# Availability. The MSc runs to summer 2027, so an undated permanent role is
# only reachable as an internship or if the employer holds the seat.
check("undated permanent role reads as immediate", starts_immediately("Associate", "Support the financing desk."), True)
check("dated 2027 intake does not", starts_immediately("Analyst", "Our 2027 graduate intake opens now."), False)
check("internship does not", starts_immediately("Summer Intern", "Summer internship programme."), False)
print("  availability flags immediate starts, not dated intakes or internships")


# The widened sector gate, 15 December 2026. Francois is open to all of real
# estate, REPE and REIB first. The gate must open for those without reopening
# for everything - the sales-closer failure is the thing being guarded against.
for title, desc, want_in in [
    ("Analyst, Real Estate Private Equity",
     "European real estate private equity, value-add and opportunistic acquisitions and "
     "dispositions, investment committee papers, joint ventures with operating partners.",
     "repe_reib"),
    ("Real Estate Research Analyst",
     "Produce the house view on UK commercial real estate, econometric forecasting models "
     "for rents and yields, market outlook pieces. Stata or Python.",
     "research_strategy"),
    ("Graduate Surveyor - Investment Agency",
     "RICS APC pathway, commercial investment agency, valuations and appraisals, rent roll "
     "and ERV analysis, disposals for institutional landlords.",
     "valuation_agency"),
]:
    a = assess(title, desc)
    if want_in not in a.signals:
        FAILURES.append(f"{title!r}: expected signal {want_in!r}, got {a.signals}")
    if a.score < 5.0:
        FAILURES.append(f"{title!r}: scored {a.score}, below the 5.0 shortlist threshold")
print("  widened gate admits REPE, research and agency above threshold")

# ...and still refuses what it refused before.
for title, desc in [
    ("Operations Coordinator", "Scheduling, office administration and diary management."),
    ("High-Ticket B2C Sales Closer", "Inbound leads provided, 1st year OTE $150K commission."),
    ("Information Security Manager", "SOC operations, incident response, vulnerability management."),
]:
    got = assess(title, desc).score
    if got > 0:
        FAILURES.append(f"{title!r}: scored {got}, should be 0.0 after widening")
print("  widened gate still scores unrelated work at 0.0")

# Routing: the two CVs are not interchangeable.
check("research role routes to the research CV",
      cv_track(["real_estate", "research_strategy"]), "research")
check("quant signal alone routes to the research CV",
      cv_track(["real_estate", "quantitative_research"]), "research")
check("lending role routes to the lending CV",
      cv_track(["real_estate", "lending", "credit_analysis"]), "lending")
print("  CV routing sends research roles to resume-research.tex")

# Start-now gate, 15 December 2026. His choice: a full-time role wanted now
# goes to "held back", with the reason said plainly. The fit is not in doubt -
# the timing is - so the reason must be the timing, not a weaker excuse.
from screening import decide as _decide, is_agency_title, is_top_agency_firm  # noqa: E402

_now = assess("Real Estate Lending Underwriter",
              "Underwrite construction loans and bridging facilities secured on residential "
              "development. Test LTV and DSCR, monitor drawdowns. Immediate start.")
check("start-now role is held back", _decide(_now, 5.0), "flagged")
check("start-now reason names the timing", "Starts now" in _now.flag_reason, True)
check("start-now role still scores as a fit", _now.score >= 5.0, True)

_later = assess("Graduate Analyst, Real Estate Debt",
                "Join our graduate programme, September 2027 intake. Underwrite construction "
                "loans secured on residential development, test LTV and DSCR.")
check("2027 intake is not held back for timing", _decide(_later, 5.0), "shortlist")

_intern = assess("Off-Cycle Intern, Real Estate Private Equity",
                 "Six-month off-cycle internship in European real estate private equity. "
                 "Value-add acquisitions, investment committee papers.")
check("internship is not held back for timing", _decide(_intern, 5.0), "shortlist")

# "Immediate start" beats a stray mention of the graduate scheme in the body,
# but an internship that starts immediately is still an internship.
check("explicit immediate start wins over programme wording",
      starts_immediately("Analyst", "Sits alongside our graduate programme. Immediate start required."), True)
check("an immediate-start internship is still fine",
      starts_immediately("Real Estate Intern", "Immediate start. Three-month internship."), False)
check("part-time work is fine", starts_immediately("Research Assistant", "Part-time, 2 days a week."), False)
# A weak start-now role must report its real problem, not the timing.
_weak = assess("Credit Analyst", "Corporate credit analysis for mid-market lending. Prepare credit papers.")
_decide(_weak, 5.0)
check("a role held back for fit does not blame timing", "Starts now" in _weak.flag_reason, False)
print("  start-now roles are held back, with timing given as the reason")

# Agency roles count only at firms on the list.
check("agent title detected", is_agency_title("Entry-Level Real Estate Agent"), True)
check("negotiator title detected", is_agency_title("Lettings Negotiator"), True)
check("surveyor is not agency sales", is_agency_title("Graduate Surveyor - Investment Agency"), False)
check("analyst is not agency sales", is_agency_title("Real Estate Investment Analyst"), False)
check("managing agent surveyor is caught by 'agent'", is_agency_title("Managing Agent"), True)
check("an underwriter who deals with brokers is not an agent", is_agency_title("Broker Support Underwriter"), False)
check("a brokerage analyst is not an agent", is_agency_title("Brokerage Analyst"), False)
check("Savills UK Ltd is on the list", is_top_agency_firm("Savills UK Ltd"), True)
check("Knight Frank LLP is on the list", is_top_agency_firm("Knight Frank LLP"), True)
check("CBRE Investment Management is on the list", is_top_agency_firm("CBRE Investment Management"), True)
check("whole words only - Shines is not Hines", is_top_agency_firm("Shines Lettings"), False)
check("unknown firm is not on the list", is_top_agency_firm("Story Homes"), False)
check("empty company is not on the list", is_top_agency_firm(""), False)
check("a custom list replaces the default", is_top_agency_firm("Story Homes", ["Story Homes"]), True)

_desc = ("Join our real estate brokerage as an agent. Residential property sales and lettings, "
         "landlord and tenant work, valuations. Part-time or internship considered.")
_off = assess("Real Estate Agent Intern", _desc, company="Kingdom Homes")
_on = assess("Real Estate Agent Intern", _desc, company="Knight Frank")
_decide(_off, 0.0); _decide(_on, 0.0)
check("agent role at an unlisted firm is held back", "top-firms list" in _off.flag_reason, True)
check("the same role at a listed firm is not held back for the firm", "top-firms list" in _on.flag_reason, False)
_none = assess("Real Estate Agent Intern", _desc)
check("no company given - the firm check is skipped, not guessed", _none.agency_off_list, False)
print("  agency roles count only at firms on the list")

# The research patterns were double-escaped and never matched. They do now.
_r = assess("Analyst", "You will write CRE research and REIT strategy notes for the investment team.")
check("CRE research now reads as research", "research_strategy" in _r.signals, True)
_l = assess("Account Executive", "Own the land and expand strategy for enterprise software accounts.")
check("'land and expand strategy' is not real estate research", "research_strategy" in _l.signals, False)
print("  research patterns match what they were written to match")

# Building and quantity surveying are construction disciplines with their own
# degree. A valuation or general practice surveyor is his field and must stay.
_gd = ("Graduate programme starting 2027. Real estate consultancy. You will work on commercial "
       "property valuation, loan security valuations for lenders, and investment advice. APC support.")
for _t in ["Graduate Building Surveyor", "Assistant Quantity Surveyor", "Graduate Building Surveying Programme",
           "Party Wall Surveyor", "Land Surveyor (Graduate)", "Building Control Surveyor"]:
    _a = assess(_t, _gd, company="Savills")
    _decide(_a, 0.0)
    check(f"{_t!r} is held back as construction surveying", _a.construction_surveying and "that degree" in _a.flag_reason, True)
for _t in ["Graduate Surveyor", "Graduate Valuation Surveyor", "Commercial Surveyor (Graduate)",
           "Graduate General Practice Surveyor", "Investment Surveyor", "Rural Surveyor"]:
    _a = assess(_t, _gd, company="Savills")
    check(f"{_t!r} is not treated as construction surveying", _a.construction_surveying, False)
print("  construction surveying is held back; valuation and general practice are not")

# ------------------------------------------------- finance outside real estate
section("Finance areas he picked (15 Dec 2026)")
from screening import finance_areas  # noqa: E402
_PE_FIRM = ("Fixture Partners is a leading private equity firm and asset management business with "
            "investments across infrastructure and private credit. ")
for _t, _d, _want in [
    ("Private Equity Off-Cycle Intern 2027",
     "Six-month off-cycle internship in our private equity team: screening deals, building LBO models "
     "and supporting due diligence on buyouts.", "shortlist"),
    ("Investment Analyst - Graduate Programme 2027",
     "Join our asset management division on the September 2027 graduate programme, covering multi-asset "
     "portfolios and fund analysis.", "shortlist"),
    ("Infrastructure Investment Summer Intern 2027",
     "Ten-week summer internship in the infrastructure equity team: project finance models and asset "
     "valuation for renewable and transport assets.", "shortlist"),
    ("Credit Ratings Analyst - Graduate 2027",
     "Join our structured finance ratings team on the September 2027 graduate programme, analysing "
     "credit risk for rating committee.", "shortlist"),
    ("Corporate Banking Graduate Programme 2027",
     "Two-year graduate programme starting September 2027 in corporate banking, supporting relationship "
     "managers with credit papers for lending to mid-market companies.", "shortlist"),
    ("Private Credit Summer Analyst 2027",
     "Summer internship in our direct lending team, supporting underwriting of senior loans to "
     "sponsor-backed companies.", "shortlist"),
    # A support job at a finance firm is not a finance job.
    ("Data Engineer Intern 2027", _PE_FIRM + "Ten-week internship building data pipelines in Python and SQL.", "flagged"),
    ("Technology Summer Analyst 2027", _PE_FIRM + "Summer internship in our technology division writing software.", "flagged"),
    ("Fund Accounting Graduate 2027", _PE_FIRM + "Graduate programme starting September 2027 in fund accounting.", "flagged"),
    ("Investor Relations Intern 2027", _PE_FIRM + "Summer internship preparing investor reporting packs.", "flagged"),
    ("Compliance Analyst Graduate 2027", _PE_FIRM + "Graduate programme in compliance: KYC and AML reviews.", "flagged"),
    # The firm's blurb alone does not make a vague title a finance role.
    ("Graduate Analyst 2027", _PE_FIRM + "Graduate programme starting September 2027 supporting the office team.", "flagged"),
]:
    _a = assess(_t, _d, 1.0, "United Kingdom")
    check(f"finance: {_t!r}", (decide(_a, 5.0), _a.finance_areas, _a.flag_reason)[0], _want)
check("finance areas named from the title", finance_areas("Private Credit Analyst", ""), ["private credit"])
check("finance areas from the team the role sits in", "asset management" in finance_areas("Analyst", "You will join our asset management team."), True)
check("finance areas: boilerplate alone does not count", finance_areas("Analyst", "We are a global private equity firm."), [])
# More finance, 17 Dec 2026: markets, deals and restructuring, research.
check("markets: Sales & Trading is front office, not a sales job",
      "markets" in finance_areas("Sales & Trading Graduate Programme 2027", ""), True)
check("deals: restructuring named in the title", "deals and restructuring" in finance_areas("Restructuring Analyst - Graduate 2027", ""), True)
check("research: equity research named in the title", "research" in finance_areas("Equity Research Summer Analyst 2027", ""), True)
check("a plain sales job is still not finance", finance_areas("Sales Executive Graduate", ""), [])
for _t in ("Global Markets Summer Analyst 2027 - London", "Restructuring Graduate Programme 2027", "Sales & Trading Graduate Programme 2027"):
    _a = assess(_t, "Graduate programme in London starting September 2027.", 1.0, "United Kingdom")
    check(f"more finance shortlists: {_t!r}", decide(_a, 4.5), "shortlist")
check("finance areas: a support title ignores the body", finance_areas("Software Engineer", "Join our private equity team."), [])
check("finance areas: a support title ignores a division in the title too", finance_areas("Asset Management: COO Internship", ""), [])
check("finance areas: client group and product is not investment work", finance_areas("Asset Management: Client Group & Product Internship", ""), [])
# Real estate first.
_re = assess("Real Estate Private Equity Off-Cycle Intern 2027",
             "Six-month off-cycle internship in our real estate private equity team: screening deals, building "
             "models and supporting due diligence on acquisitions.", 1.0, "United Kingdom")
_pe = assess("Private Equity Off-Cycle Intern 2027",
             "Six-month off-cycle internship in our private equity team: screening deals, building "
             "models and supporting due diligence on buyouts.", 1.0, "United Kingdom")
check("real estate outranks the same role in general private equity", _re.score > _pe.score, True)
check("a finance-only role says so", any("Finance, not real estate" in n for n in _pe.notes), True)
# Compliance stays out, wherever it sits.
_c = assess("Private Equity Compliance Analyst", "Join our private equity compliance team: KYC, AML and "
            "financial crime monitoring.", 1.0, "United Kingdom")
check("compliance in a private equity firm is still held back", decide(_c, 5.0), "flagged")
print("  finance areas count; support jobs at finance firms do not; real estate ranks first")

# -------------------------------------------------------------------- summary
print()
if FAILURES:
    print(f"FAILED ({len(FAILURES)}):")
    for failure in FAILURES:
        print(f"  - {failure}")
    raise SystemExit(1)
print("All checks passed.")
