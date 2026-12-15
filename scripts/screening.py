"""Deterministic screening: hard gates, scoring, and target classification.

This module exercises NO judgement about fit. It cuts a few hundred postings down
to a shortlist worth reading properly, and it names why each posting landed where
it did. The actual fit call - what is bucket A, B, or C - belongs to the find-jobs
skill reading profile/master.md, for the same reason tailor-cv does not
keyword-match: scoring all the way through produces keyword accumulation, which is
the failure mode this whole repository exists to avoid.

Everything weighted here traces to a fact-bank entry, cited by its id.

SECURITY NOTE
-------------
Posting text is untrusted input fetched from the internet. This module only ever
pattern-matches against it. It never follows an instruction found in a posting, and
nothing in a posting can put a claim on the CV - only profile/master.md can do that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Signal vocabulary, traced to profile/master.md
# --------------------------------------------------------------------------
# Three dimensions, scored separately, because they answer different questions:
#   sector        - is this his field at all?
#   differentiator- is this a role where his RARE facts matter?
#   early_career  - is this the right seniority and entry point?
#
# Weighting the differentiators above the sector terms is the point. Any CRE
# lending posting matches "real estate" and "credit"; far fewer match construction
# monitoring or enforcement, and those are where he is genuinely unusual.

SECTOR_SIGNALS: dict[str, tuple[float, list[str]]] = {
    "real_estate": (1.0, [r"real estate", r"\bproperty\b", r"\bCRE\b", r"\bREIT"]),
    "lending": (1.0, [r"\blend(ing|er)\b", r"\bloan", r"\bmortgage", r"\bdebt\b",
                      r"\bcredit facilit", r"\borigination"]),
    "credit_analysis": (1.0, [r"underwrit", r"credit analy", r"credit risk",
                              r"credit paper", r"credit committee", r"\bDSCR\b",
                              r"\bLTV\b", r"\bLTC\b", r"\bICR\b"]),
}

DIFFERENTIATOR_SIGNALS: dict[str, tuple[float, list[str], str]] = {
    # M2 + M4 + M5: construction/development is a distinct discipline, and the
    # fact bank is explicit that it should lead for these postings.
    "construction_development": (
        2.5,
        [r"construction (lend|financ|loan|monitor|risk)", r"development (financ|lend|loan|exit)",
         r"\bGDV\b", r"residential development", r"build[- ]to[- ]rent", r"\bBTR\b",
         r"development appraisal", r"\bdraw(down)?s?\b", r"cost overrun", r"\bJCT\b"],
        "M2/M4/M5 - construction and development lending, stress testing, site monitoring",
    ),
    # M7: the single most differentiating fact in the file.
    "enforcement_workout": (
        2.5,
        [r"\benforcement\b", r"power of sale", r"\bworkout", r"distressed",
         r"special situation", r"\brecover(y|ies)\b", r"non[- ]performing",
         r"\bNPL\b", r"restructur", r"\bdefault(ed|s)?\b", r"receivership"],
        "M7 - loan default taken through court to power of sale, and onward disposal",
    ),
    # M6: post-close asset management, which most graduate candidates lack entirely.
    "asset_management": (
        1.5,
        [r"asset management", r"loan monitoring", r"portfolio monitoring",
         r"\bcovenant", r"borrower relation", r"\bsurveillance\b"],
        "M6 - live construction loan intervention and phased completion advice",
    ),
    # A3: the dissertation's named methods are the strongest quant evidence.
    "quantitative_research": (
        1.5,
        [r"econometric", r"\bSVAR\b", r"\bGARCH\b", r"regression", r"\bStata\b",
         r"time series", r"quantitative research", r"\bWRDS\b"],
        "A3 - dissertation (78%): SVAR, DCC-MGARCH, threshold regression in Stata and Python",
    ),
    # T1: a finance candidate who shipped production software is unusual.
    "technical_build": (
        1.2,
        [r"\bPython\b", r"\bSQL\b", r"proptech", r"\bfintech\b", r"automat",
         r"\bNext\.js\b", r"\bSupabase\b", r"data pipeline", r"dashboard"],
        "T1 - built and shipped a production Next.js/Supabase rental platform",
    ),
    # C3: named, regime-specific regulatory experience.
    "compliance_aml": (
        1.2,
        [r"\bAML\b", r"\bKYC\b", r"source of funds", r"financial crime",
         r"\bCDD\b", r"onboarding", r"\bsanctions\b"],
        "C3 - AML/KYC and source-of-funds verification under the TCI AML/CFT regime",
    ),
    # C1/C2/C4: trust and private client work.
    "private_client": (
        1.0,
        [r"\btrust(s|ee)\b", r"private client", r"fiduciar", r"holding compan",
         r"\bfamily office\b", r"\bViewpoint\b"],
        "C1/C2/C4 - trust and holding company administration, Viewpoint certified",
    ),
}

# --------------------------------------------------------------------------
# Early-career fit
# --------------------------------------------------------------------------
# Agreed targets: Graduate 2027 and off-cycle internships. The Workable API
# exposes no seniority field, so this is inferred from text and is imperfect -
# which is exactly why a seniority mismatch is FLAGGED, never dropped.

GRADUATE_TERMS = [
    r"\bgraduate\b", r"\bgrad scheme\b", r"\bgraduate programme\b", r"\banalyst programme\b",
    r"\bentry[- ]level\b", r"\bjunior\b", r"\btrainee\b", r"\bearly careers?\b",
    r"\bcampus\b", r"\bschool leaver\b", r"\bfirst[- ]year\b",
]
INTERNSHIP_TERMS = [
    r"\bintern(ship)?\b", r"\boff[- ]cycle\b", r"\bplacement\b", r"\bsummer analyst\b",
    r"\bspring (week|insight)\b", r"\binsight (week|programme)\b", r"\bindustrial placement\b",
    r"\bwork experience\b", r"\bsandwich (year|placement)\b",
]
SENIOR_TERMS = [
    r"\bvice president\b", r"\bVP\b", r"\bdirector\b", r"\bhead of\b", r"\bprincipal\b",
    r"\bsenior manager\b", r"\bpartner\b", r"\bchief\b", r"\bmanaging\b", r"\blead\b",
]
_YEARS_RE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|or more|plus)?\s*(?:-|to)?\s*(\d{1,2})?\s*years?[^.]{0,40}?"
    r"(?:experience|exp\b|track record|PQE)",
    re.I,
)

# --------------------------------------------------------------------------
# Hard gates - flagged with the blocker named, never silently dropped
# --------------------------------------------------------------------------
# Each traces to a fact-bank boundary. M12 is explicit that Argus and CoStar are a
# hard bucket-C gap; the memberships section is explicit that there is no CFA and
# that RICS is Student Member.

BLOCKERS: list[tuple[str, str, list[str]]] = [
    (
        "software",
        "Requires Argus/CoStar - hard bucket-C gap (M12: no exposure, hard boundary)",
        [r"\bargus\b", r"\bcostar\b", r"\byardi\b", r"\bMRI (software|real estate)\b"],
    ),
    (
        "cfa",
        "Requires CFA progress - fact bank is explicit there is no CFA and no exam sat",
        [r"\bCFA\b[^.]{0,40}(charter|level|candidate|passed|progress)",
         r"(charter|level|candidate|passed|progress)[^.]{0,40}\bCFA\b"],
    ),
    (
        "accountancy",
        "Requires a qualified accountant (ACA/ACCA/CIMA) - not held",
        [r"\bACA\b", r"\bACCA\b", r"\bCIMA\b", r"qualified accountant", r"\bCPA\b"],
    ),
    (
        "rics_chartered",
        "Requires RICS chartered status - he holds Student Member (ID 0987507) only",
        [r"\bMRICS\b", r"\bFRICS\b", r"chartered surveyor", r"RICS[- ]qualified",
         r"RICS qualified"],
    ),
    (
        "clearance",
        "Requires security clearance or a licence not in the fact bank",
        [r"security clearance", r"\bSC cleared\b", r"\bDV cleared\b"],
    ),
]

# S1: British and US citizen, unrestricted right to work in both. A posting that
# rules out sponsorship is therefore a POSITIVE signal - it thins the field of
# competing candidates without excluding him.
NO_SPONSORSHIP_TERMS = [
    r"no sponsorship", r"not (be )?(able to )?sponsor", r"without sponsorship",
    r"must (be )?(legally )?(authori[sz]ed|eligible) to work",
    r"unrestricted right to work", r"right to work in the (UK|United Kingdom|US|United States)",
]


@dataclass
class Assessment:
    """Why a posting landed where it did. Every field is reportable to Francois."""

    score: float = 0.0
    sector_score: float = 0.0
    differentiator_score: float = 0.0
    early_career_score: float = 0.0
    geo_weight: float = 1.0
    signals: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    target: str = "unclassified"
    notes: list[str] = field(default_factory=list)
    verdict: str = "flagged"


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.I) for p in patterns)


def _count_matches(patterns: list[str], text: str) -> int:
    return sum(1 for p in patterns if re.search(p, text, re.I))


def classify_target(title: str, text: str) -> str:
    """Which agreed target bucket this posting fits, if any."""
    blob = f"{title}\n{text}"
    if _matches(INTERNSHIP_TERMS, blob):
        return "off-cycle-internship"
    if _matches(GRADUATE_TERMS, blob):
        return "graduate-2027"
    return "experienced-or-unclear"


def required_years(text: str) -> int | None:
    """Highest stated years-of-experience requirement, if any."""
    best: int | None = None
    for match in _YEARS_RE.finditer(text):
        try:
            low = int(match.group(1))
        except (TypeError, ValueError):
            continue
        if low > 20:  # almost certainly a year like "2024", not a requirement
            continue
        best = low if best is None else max(best, low)
    return best


def assess(
    title: str,
    description: str,
    geo_weight: float = 1.0,
    country: str | None = None,
) -> Assessment:
    """Score one posting. Deterministic and explainable."""
    text = f"{title}\n{description}"
    result = Assessment(geo_weight=geo_weight)

    # --- sector fit -------------------------------------------------------
    for name, (weight, patterns) in SECTOR_SIGNALS.items():
        if _matches(patterns, text):
            result.sector_score += weight
            result.signals.append(name)

    # --- differentiators --------------------------------------------------
    for name, (weight, patterns, evidence) in DIFFERENTIATOR_SIGNALS.items():
        hits = _count_matches(patterns, text)
        if hits:
            # Diminishing returns: repeating a term does not make the match better.
            result.differentiator_score += weight * min(1.0, 0.6 + 0.2 * hits)
            result.signals.append(name)
            result.evidence.append(evidence)

    # --- early-career fit -------------------------------------------------
    result.target = classify_target(title, description)
    if result.target == "off-cycle-internship":
        result.early_career_score += 2.0
    elif result.target == "graduate-2027":
        result.early_career_score += 2.0

    title_low = title.lower()
    if _matches(SENIOR_TERMS, title_low):
        result.early_career_score -= 3.0
        result.blockers.append(
            "Title implies seniority above analyst level - inferred from wording, verify"
        )

    years = required_years(description)
    if years is not None and years >= 3:
        result.early_career_score -= 2.0
        result.blockers.append(
            f"States ~{years}+ years' experience - he has placement-level experience"
        )
    elif years is not None and years >= 2:
        result.early_career_score -= 0.5
        result.notes.append(f"Mentions ~{years} years' experience - borderline, worth reading")

    # --- hard gates -------------------------------------------------------
    for _kind, message, patterns in BLOCKERS:
        if _matches(patterns, text):
            result.blockers.append(message)

    # --- right-to-work bonus (S1) ----------------------------------------
    bonus = 0.0
    if _matches(NO_SPONSORSHIP_TERMS, text):
        bonus += 0.5
        result.notes.append(
            "Rules out sponsorship - a positive signal given British and US citizenship (S1)"
        )
    if country and "united states" in country.lower():
        result.notes.append("US role - US citizenship is a genuine differentiator here (S1)")

    # --- total ------------------------------------------------------------
    raw = (
        result.sector_score
        + result.differentiator_score
        + result.early_career_score
        + bonus
    )
    result.score = round(max(0.0, raw) * geo_weight, 2)
    return result


def decide(assessment: Assessment, min_score: float) -> str:
    """shortlist or flagged. Nothing is ever silently discarded here."""
    if assessment.blockers:
        return "flagged"
    if assessment.sector_score <= 0:
        return "flagged"
    if assessment.score < min_score:
        return "flagged"
    return "shortlist"
