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
    # Widened 15 December 2026. "real estate" and "property" alone missed a
    # construction lending posting that said "residential development" and
    # "construction loans" throughout and never used either word - which is
    # exactly his core specialism (M2).
    "real_estate": (1.0, [
        r"real estate", r"\bpropert(y|ies)\b", r"\bCRE\b", r"\bREIT",
        r"(residential|commercial|mixed[- ]use|industrial|retail|office) develop",
        r"\bhousing\b", r"\bmultifamily\b", r"\bstudent housing\b",
        r"\bbuild[- ]to[- ]rent\b", r"\bBTR\b", r"\blandlord", r"\btenant",
        r"\bletting", r"\bleasehold\b", r"\bfreehold\b", r"\bvaluation surveyor\b",
        r"\bsurveying\b", r"\bland\b[^,;.]{0,20}(acquisition|development|bank)",
    ]),
    "lending": (1.0, [r"\blend(ing|er)\b", r"\bloan", r"\bmortgage", r"\bdebt\b",
                      r"\bcredit facilit", r"\borigination"]),
    "credit_analysis": (1.0, [r"underwrit", r"credit analy", r"credit risk",
                              r"credit paper", r"credit committee", r"\bDSCR\b",
                              r"\bLTV\b", r"\bLTC\b", r"\bICR\b"]),
    # Added 15 December 2026. Francois is open to the whole of real estate, not
    # only the debt side: REPE and REIB first, but equally agency at a good firm
    # or research at a house like PMA or Capital Economics. The gate was turning
    # all of that away, because a pure acquisitions or forecasting posting may
    # never say "loan" or "underwrite".
    #
    # Every pattern below is anchored to real estate in some way. A bare
    # "acquisitions" or "research" would open the gate to the entire market and
    # undo the work that stopped a sales job ranking first.
    "investment_transactions": (1.0, [
        r"real estate private equity", r"\bREPE\b",
        r"real estate investment bank", r"\bREIB\b",
        r"(real estate|propert(y|ies)|\\bCRE\\b)[^,;.]{0,30}(acquisition|disposal|transaction|deal team)",
        r"(acquisition|disposal|transaction)[^,;.]{0,30}(real estate|propert(y|ies)|\\bCRE\\b)",
        r"investment (analyst|associate|manager)[^,;.]{0,30}(real estate|propert|infrastructure)",
        r"(real estate|propert)[^,;.]{0,30}investment (analyst|associate|manager|team)",
        r"capital markets[^,;.]{0,30}(real estate|propert)",
        r"\bjoint venture\b[^,;.]{0,30}(real estate|propert|development)",
    ]),
    "asset_and_development": (1.0, [
        r"asset management[^,;.]{0,30}(real estate|propert(y|ies)\b)",
        r"(real estate|propert)[^,;.]{0,30}asset management",
        r"development (manager|management|appraisal|monitor)",
        r"(residual|development) (valuation|appraisal)",
        r"\bbusiness plan\b[^,;.]{0,30}(asset|propert|scheme)",
        r"\bNOI\b", r"\bERV\b", r"\bvoids?\b", r"\brent roll\b",
        r"letting strateg", r"\basset business plan\b",
    ]),
    "valuation_agency": (1.0, [
        r"\bRICS\b", r"\bAPC\b", r"red book", r"chartered surveyor",
        r"(valuation|appraisal)[^,;.]{0,30}(real estate|propert|asset|portfolio)",
        r"(real estate|propert)[^,;.]{0,30}(valuation|appraisal)",
        r"(investment|letting|leasing|agency|brokerage)[^,;.]{0,25}(agent|surveyor|broker)",
        r"\btenant representation\b", r"\blandlord representation\b",
        r"(commercial|residential) (agency|brokerage)",
    ]),
    # Every pattern here must name real estate. "house view", "market outlook"
    # and "research analyst" were unanchored in the first cut, and a private
    # equity role covering Japanese industrials - no mention of real estate
    # anywhere in it - ranked first at 8.66 on the strength of them.
    "research_strategy": (1.0, [
        r"(real estate|propert(y|ies)|\bCRE\b|\bREIT|\bhousing\b)[^,;.]{0,40}(research|forecast|outlook|strateg)",
        r"(research|forecast|outlook|strateg)[^,;.]{0,40}(real estate|propert(y|ies)|\bCRE\b|\bREIT|\bhousing\b)",
        r"(house view|market outlook)[^,;.]{0,40}(real estate|propert|\bCRE\b|\bREIT)",
        r"(real estate|propert|\bCRE\b|\bREIT)[^,;.]{0,40}(house view|market outlook)",
        r"property economist", r"real estate economist",
        r"(real estate|propert)[^,;.]{0,25}(research|strategy) (analyst|associate)",
    ]),
}

# Patterns must be unambiguous IN CONTEXT. A bare generic word matched anywhere in
# a long description is how a sales job once outranked a real underwriting role:
# "recoverable draw plus commission" matched a drawdown pattern, "distressed
# homeowners" matched distressed debt, and "not automatically an advantage" matched
# automation. Every pattern below is a multi-word phrase, a domain acronym, or a
# word that does not occur in ordinary business prose.

DIFFERENTIATOR_SIGNALS: dict[str, tuple[float, list[str], str]] = {
    # Stated priority, 15 December 2026: REPE and REIB above everything else.
    # Weighted at the top of the scale so these surface ahead of a merely
    # adjacent real estate role, not because the evidence is stronger - it is
    # the same M8 development and A3 quant work - but because this is where he
    # wants to land.
    "repe_reib": (
        2.5,
        [r"real estate private equity", r"\bREPE\b",
         r"real estate investment bank", r"\bREIB\b",
         r"real estate (private equity|investment bank)",
         r"(private equity|investment bank)[^,;.]{0,12}(real estate|propert)\b(?!\s*[,;]|\s+and\b)",
         r"\bopportunistic\b[^,;.]{0,30}(real estate|fund|propert)",
         r"value[- ]add[^,;.]{0,25}(real estate|fund|propert|strateg)"],
        "M8 - underwrote a 34-unit development end to end, pricing and absorption alongside the principal",
    ),
    # M2 + M4 + M5: construction/development is a distinct discipline, and the
    # fact bank is explicit that it should lead for these postings.
    "construction_development": (
        2.5,
        [r"construction (lend|financ|loan|monitor|risk|debt)",
         r"development (financ|lend|loan|exit|appraisal)",
         r"\bGDV\b", r"residential development", r"build[- ]to[- ]rent", r"\bBTR\b",
         r"\bdrawdown", r"loan draws?\b", r"cost overrun", r"\bJCT\b",
         r"bridging (loan|financ)",
         # "mezzanine" alone is a capital-structure term every private equity
         # and leveraged credit posting uses. It anchored a Japanese industrials
         # PE role onto a real estate shortlist, so it must name the asset.
         r"(real estate|propert|development|construction|CRE)[^,;.]{0,30}mezzanine",
         r"mezzanine[^,;.]{0,30}(real estate|propert|development|construction|CRE)"],
        "M2/M4/M5 - construction and development lending, stress testing, site monitoring",
    ),
    # M7: the single most differentiating fact in the file.
    "enforcement_workout": (
        2.5,
        [r"power of sale", r"\bworkouts?\b",
         r"distressed (debt|credit|asset|real estate|propert|loan)",
         r"special situations?\b", r"non[- ]performing", r"\bNPLs?\b",
         r"(loan|debt|balance sheet) restructur", r"\breceivership\b",
         r"loan (default|enforcement|recovery)",
         r"(default|enforcement) (proceeding|process|action)", r"\bforeclosure\b"],
        "M7 - loan default taken through court to power of sale, and onward disposal",
    ),
    # M6: post-close asset management, which most graduate candidates lack entirely.
    "asset_management": (
        1.5,
        [r"loan (monitoring|servicing|administration)", r"portfolio monitoring",
         r"covenant (monitor|compliance|test|breach)", r"borrower relation",
         r"credit surveillance",
         r"asset management[^,;.]{0,30}(real estate|propert|credit|debt|loan)"],
        "M6 - live construction loan intervention and phased completion advice",
    ),
    # A3: the dissertation's named methods are the strongest quant evidence.
    "quantitative_research": (
        1.5,
        [r"econometric", r"\bSVAR\b", r"\bGARCH\b", r"\bStata\b",
         r"(time[- ]series|panel|threshold|regression) (analys|model|method)",
         r"quantitative research", r"\bWRDS\b"],
        "A3 - dissertation (78%): SVAR, DCC-MGARCH, threshold regression in Stata and Python",
    ),
    # T1: a finance candidate who shipped production software is unusual.
    "technical_build": (
        1.2,
        [r"\bproptech\b", r"\bNext\.js\b", r"\bSupabase\b", r"data pipeline",
         r"\bPython\b[^,;.]{0,40}(model|analys|data|financ)",
         r"(model|analys|data|financ)[^,;.]{0,40}\bPython\b",
         r"\bSQL\b[^,;.]{0,40}(quer|data|report)"],
        "T1 - built and shipped a production Next.js/Supabase rental platform",
    ),
    # compliance_aml removed 15 December 2026. C3 is real experience, but
    # Francois does not want compliance roles, and rewarding the signal put KYC
    # postings at the top of a real estate shortlist. The fact remains in the
    # fact bank for a CV bullet where it helps; it is no longer a reason to
    # surface a job.
    # C1/C2/C4: trust and private client work.
    "private_client": (
        1.0,
        [r"\btrustees?\b", r"private client", r"fiduciar", r"holding compan",
         r"\bfamily office\b", r"\bViewpoint\b", r"trust administration"],
        "C1/C2/C4 - trust and holding company administration, Viewpoint certified",
    ),
}

# --------------------------------------------------------------------------
# Negative signals - roles that read as adjacent but are a different job
# --------------------------------------------------------------------------
# Real-estate-adjacent SALES is the main offender. It legitimately mentions
# property, lending, mortgages and underwriting, so the sector gate passes and the
# posting looks plausible. It is not a credit job.

NEGATIVE_SIGNALS: dict[str, tuple[float, list[str]]] = {
    "commission_sales": (
        -6.0,
        [r"\bOTE\b", r"on[- ]target earnings", r"\bcommission[- ]only\b",
         r"uncapped commission", r"\bcold[- ]call", r"door[- ]knock",
         r"\bclosers?\b", r"\bsales (closer|rep|agent|executive)\b",
         r"\bSDR\b", r"inbound leads", r"\bquota\b", r"high[- ]ticket"],
    ),
    "infosec_it": (
        -5.0,
        [r"information security", r"\bcyber ?security\b", r"\bSOC 2\b",
         r"penetration test", r"\bISO 27001\b", r"\bSIEM\b", r"incident response"],
    ),
    "clinical": (
        -6.0,
        [r"\bRN\b", r"\bLPN\b", r"\bBCBA\b", r"\bclinical\b", r"\bpatients?\b",
         r"\bnursing\b", r"\btherap(y|ist)\b", r"\bpharmac"],
    ),
    "legal_practice": (
        -4.0,
        [r"\battorney\b", r"\bparalegal\b", r"bar admission",
         r"\blaw (firm|school)\b", r"litigation associate"],
    ),
    "unrelated_trade": (
        -5.0,
        [r"\bbarista\b", r"\bdrivers?\b", r"\bwarehouse\b", r"retail associate",
         r"customer service representative", r"\bcaregiver\b",
         r"survey(s)? (for|and) (cash|money)", r"mystery shop"],
    ),
}

# Compliance is not a track he wants. A KYC or financial-crime posting can look
# like a match on paper - C3 is genuine experience - so it is refused explicitly
# rather than left to score its way out.
NEGATIVE_SIGNALS["compliance_role"] = (
    -6.0,
    [r"\bKYC\b", r"\bAML\b", r"anti[- ]money laundering", r"financial crime",
     r"customer due diligence", r"\bCDD\b", r"sanctions screening",
     r"\bMLRO\b", r"compliance (officer|analyst|manager|associate|monitoring)",
     r"regulatory (compliance|reporting) (officer|analyst|manager)",
     r"\bfinancial crime\b", r"onboarding (analyst|specialist).{0,20}(KYC|client)"],
)

# --------------------------------------------------------------------------
# Title relevance - a role IS what its title says
# --------------------------------------------------------------------------
# Body text is context; the title is the claim. Weighting them equally let a
# description full of coincidental matches outrank "Real Estate Lending
# Underwriter". A posting whose title carries no relevant role noun does not
# shortlist, however much its body happens to match.

TITLE_ROLE_TERMS = [
    # Role nouns.
    r"\banalyst\b", r"\bunderwrit", r"\bcredit\b", r"\bassociate\b",
    r"\bintern(ship)?\b", r"\bgraduate\b", r"\btrainee\b", r"\bplacement\b",
    r"\bsurveyor\b", r"\binvestment\b", r"\basset manage", r"\bportfolio\b",
    r"\bfinance\b", r"\blending\b", r"\bdebt\b", r"\breal estate\b",
    r"\bpropert(y|ies)\b", r"\brisk\b", r"\bbanking\b", r"\btreasury\b",
    r"\bvaluation\b", r"\bacquisitions?\b", r"\boriginations?\b", r"\bmortgage",
    # Domain terms. A title can name the work precisely without using a role noun:
    # "Draws Coordinator" is construction draw administration (M2/M6) and "Special
    # Assets Officer" is workout and recovery (M7). Both were being rejected for
    # saying Coordinator and Officer, which is the opposite of what the gate is for.
    # Generic role nouns are deliberately NOT here - "Operations Coordinator" should
    # still be held back, because nothing in that title names his field.
    r"\bdraws?\b", r"\bdrawdown", r"\bspecial assets\b", r"\bworkout",
    r"\bservicing\b", r"\bcollateral\b", r"\bapprais", r"\bcovenant",
    r"\bforeclosure\b", r"\bbridging\b", r"\bdevelopment financ",
    r"\bconstruction (financ|lend|loan)", r"\brecover(y|ies)\b",
    r"\bloan[s]?\b", r"\bfund[s]?\b", r"\bREIT", r"\bCRE\b", r"\bvaluations?\b",
    # The finance areas he picked on 15 Dec 2026 (see FINANCE_AREAS).
    r"\bprivate equity\b", r"\bbuy[- ]?outs?\b", r"\binfrastructure (investment|fund|equity|debt|finance)",
    r"\bproject finance\b", r"\bcredit ratings?\b", r"\bratings analyst\b", r"\bM&A\b",
    r"\bcapital markets\b", r"\bleveraged finance\b", r"\bdirect lending\b",
    # More finance, 17 Dec 2026.
    r"\bmarkets\b", r"\btrading\b", r"\bstructuring\b", r"\bfixed income\b", r"\brestructuring\b",
    r"\bdeals\b", r"\bdue diligence\b", r"\bequity research\b", r"\bcorporate finance\b", r"\bsummer analyst\b",
]

# --------------------------------------------------------------------------
# Early-career fit
# --------------------------------------------------------------------------
# Agreed targets: Graduate 2027 and off-cycle internships. The Workable API
# exposes no seniority field, so this is inferred from text and is imperfect -
# which is exactly why a seniority mismatch is FLAGGED, never dropped.

GRADUATE_TERMS = [
    r"\bgraduate\b", r"\bgrad scheme\b", r"\bgraduate programme\b", r"\banalyst programme\b",
    r"\bentry[- ]level\b", r"\bjunior\b", r"\btrainee\b", r"\bearly careers?\b",
    r"\bcampus\b", r"\bschool leaver\b",
]
# Phrases that REFUSE the graduate bucket, however many graduate words follow.
# "This is not an entry-level position" contains "entry-level", and matching it
# as a graduate role is the exact opposite of what the posting says. Negation is
# the one place a keyword matcher reliably reads a posting backwards.
NOT_GRADUATE_TERMS = [
    r"\bnot an entry[- ]level\b", r"\bnot entry[- ]level\b",
    r"\bno(t suitable for)? (recent )?graduates?\b",
    r"\bnot a (graduate|junior|trainee)\b",
    r"\bthis is not an? (entry|junior|graduate)\b",
    r"\bnot a junior\b", r"\bnon[- ]graduate\b",
]
INTERNSHIP_TERMS = [
    r"\bintern(ship)?\b", r"\boff[- ]cycle\b", r"\bplacement\b", r"\bsummer analyst\b",
    r"\bspring (week|insight)\b", r"\binsight (week|programme)\b", r"\bindustrial placement\b",
    r"\bwork experience\b", r"\bsandwich (year|placement)\b",
]
# Hard seniority: well above analyst entry level.
SENIOR_TERMS = [
    r"\bvice president\b", r"\bVP\b", r"\bdirector\b", r"\bhead of\b", r"\bprincipal\b",
    r"\bsenior manager\b", r"\bpartner\b", r"\bchief\b", r"\bmanaging\b",
]
# Soft seniority: still analyst-track, but a stretch for a 2027 graduate. Worth
# flagging rather than burying - he can judge whether to try.
MID_TERMS = [r"\bsenior\b", r"\blead\b", r"\bmanager\b", r"\bspecialist\b"]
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
        "mba-only",
        "Open only to MBA candidates - the LSE course is an MSc, so this is an eligibility "
        "gate rather than a gap that a good application can argue past",
        [r"pursuing an MBA", r"\bMBA (candidate|student)s?\b",
         r"enrolled in an MBA", r"\bMBA programme?\b[^.]{0,30}\brequired\b"],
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

# "Chartered surveyor" and "MRICS" appear in two opposite kinds of posting: a job
# that needs someone already chartered, and a graduate scheme that trains people
# towards it. The second kind is exactly what he is looking for.
TRAINEE_TITLE = re.compile(r"\b(graduate|trainee|intern|internship|placement|assistant surveyor)\b", re.I)
CHARTERSHIP_PATHWAY = [
    r"\bAPC\b", r"assessment of professional competence",
    r"(towards?|achiev\w+|gain\w*|attain\w*|obtain\w*|complet\w+|support\w* (you )?(through|to))[^.]{0,60}"
    r"(MRICS|chartership|chartered status|RICS (accreditation|qualification|membership))",
    r"(become|becoming|qualify(ing)? as|train(ing)? (to be|as|to become))[^.]{0,30}chartered",
]
CHARTERED_ALREADY = [
    r"(MRICS|FRICS|RICS[- ]qualified|chartered)[^.]{0,40}\b(required|essential|is a must|mandatory)\b",
    r"\b(must|should|will) (be|hold|have)[^.]{0,30}(MRICS|FRICS|RICS[- ]qualified|chartered surveyor)",
    r"\b(qualified|experienced) chartered surveyor\b",
]


# Summer internships are often open only to students with a year still to go.
# He finishes in 2027, so those are closed to him however well they fit.
GRADUATES_2028 = [
    r"\bgraduat\w+[^.;]{0,50}\b2028\b", r"\bclass of 2028\b",
    r"\b2028 graduat\w+", r"\brising (junior|senior)s?\b",
]
PENULTIMATE = re.compile(r"\bpenultimate[- ]year\b|\bpenultimate year of\b|\bin (your|their) penultimate\b", re.I)
# "Penultimate or final year", or a line naming postgraduates, lets him in.
FINALISTS_TOO = [
    r"penultimate\W+(year\W+)?(or|and|/)\W*(final|last)", r"(final|last)\W+(year\W+)?(or|and|/)\W*penultimate",
    r"\b(master'?s|msc|postgraduate)s? (student|candidate|degree student)s?\b",
    r"\bgraduat\w+[^.;]{0,40}\b2027\b",
]


def wrong_student_year(text: str) -> bool:
    """True when a posting is open only to students who finish after he does."""
    if _matches(GRADUATES_2028, text):
        return not re.search(r"\bgraduat\w+[^.;]{0,40}\b2027\b", text, re.I)
    return bool(PENULTIMATE.search(text)) and not _matches(FINALISTS_TOO, text)


def trains_towards_chartership(title: str, text: str) -> bool:
    """True when a posting that names chartered status is a route to it, not a
    demand for it."""
    if _matches(CHARTERED_ALREADY, text):
        return False
    return bool(TRAINEE_TITLE.search(title or "")) or _matches(CHARTERSHIP_PATHWAY, text)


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
    title_score: float = 0.0
    negative_score: float = 0.0
    geo_weight: float = 1.0
    signals: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    target: str = "unclassified"
    cv_track: str = "lending"
    notes: list[str] = field(default_factory=list)
    verdict: str = "flagged"
    # A full-time role wanted now, which the MSc rules out. Held back by decide().
    starts_now: bool = False
    # An agent or broker role at a firm that is not on the top-firms list.
    agency_off_list: bool = False
    # A construction discipline (building or quantity surveying): real estate in
    # name, but it asks for that degree and leads to a different career.
    construction_surveying: bool = False
    # Finance areas outside real estate that the role itself is in.
    finance_areas: list[str] = field(default_factory=list)
    # Set by decide(), so the digest reports the gate that actually fired.
    flag_reason: str = ""


# --------------------------------------------------------------------------
# Finance areas outside real estate
# --------------------------------------------------------------------------
# Widened 15 December 2026, his words: "it doesnt need to be exclusively real
# estate, but ideally real estate, finance rolls ... private equity, asset
# management etc." His Trackr interests name the rest: private credit,
# infrastructure, corporate and private banking, credit ratings.
#
# A firm's boilerplate names its business in every posting it writes, so a
# "Data Engineer" at a private equity firm would read as private equity. An area
# therefore counts only when the TITLE names it, or the body names it as the
# team or desk the role sits in.
FINANCE_AREAS: dict[str, list[str]] = {
    "private equity": [r"private equity", r"\bbuy[- ]?outs?\b", r"growth equity", r"\bsecondaries\b",
                       r"co-?investments?\b", r"\bPE (fund|firm|team|associate|analyst)"],
    "asset management": [r"asset management", r"investment management", r"portfolio management",
                         r"fund management", r"wealth management", r"\binvestments? (team|analyst|associate|graduate|intern)"],
    "private credit": [r"private (credit|debt)", r"direct lending", r"leveraged finance", r"structured (credit|finance)",
                       r"asset[- ]based (finance|lending)", r"specialty financ", r"credit (fund|investing|investments|strateg)",
                       r"debt (fund|advisory|capital markets)", r"special situations"],
    "infrastructure": [r"infrastructure (investment|fund|equity|debt|finance|private|team|group|asset)",
                       r"project finance", r"real assets", r"infrastructure"],
    "banking": [r"corporate (banking|finance)", r"private bank(ing)?", r"commercial banking", r"relationship (manager|banking)",
                r"investment bank(ing)?", r"\bM&A\b", r"mergers (and|&) acquisitions", r"capital markets", r"\b(DCM|ECM)\b",
                r"transaction (services|advisory)", r"financial sponsors?", r"global banking", r"lending (team|analyst|graduate)"],
    "credit ratings": [r"credit ratings?", r"ratings? agenc", r"ratings? (analyst|associate|intern|team|group)",
                       r"\bratings\b"],
    # Added 17 Dec 2026 ("more finance roles"): the rest of the front office his
    # daily search already asks for - markets, deals and restructuring, research.
    "markets": [r"global markets", r"sales (and|&) trading", r"\bS&T\b", r"fixed income", r"\bFICC\b",
                r"\bmarkets (analyst|associate|graduate|intern|internship|programme|program|division|desk)",
                r"\b(rates|credit|equities|fx|commodities) (trading|sales|desk|structuring)", r"\bstructuring\b",
                r"\btrading (analyst|associate|graduate|intern|desk|programme)"],
    "deals and restructuring": [r"restructuring", r"\bdeals?\b (team|advisory|graduate|analyst|associate|programme)",
                                r"financial due diligence", r"valuations? (advisory|services)", r"lead advisory",
                                r"\b(turnaround|insolvency)\b", r"debt advisory"],
    "research": [r"equity research", r"credit research", r"investment research", r"\bmacro (research|strategy)"],
}
# The wording that puts an area in the role rather than the firm's blurb.
_AREA_ROLE = (r"[^.;\n]{0,40}\b(team|division|group|desk|function|department|analyst|associate|"
              r"intern|internship|programme|program|rotation|graduate|placement)\b")
_ROLE_AREA = r"\b(join|within|in|on|support|supporting|across) (our|the|a)\b[^.;\n]{0,30}"
# Titles naming a job that is not investment work, wherever it sits.
NON_FINANCE_FUNCTION_TITLE = re.compile(
    r"\b(technology|software|engineer(ing)?|developer|data (engineer|scientist|platform)|devops|cyber|"
    r"\bIT\b|it support|infrastructure engineer|cloud|network|desktop|operations|ops|middle office|back office|"
    r"fund accounting|accountant|payroll|tax|audit|legal|counsel|paralegal|compliance|kyc|aml|"
    r"hr|human resources|people|talent|recruit\w*|marketing|communications|design|events?|"
    r"sales|business development|client (service|services|relations)|investor relations|"
    r"office manager|executive assistant|receptionist|facilities|procurement|product manager|"
    r"COO|chief operating|client group|distribution|product specialist)\b",
    re.I,
)


# Front-office titles that contain a support-function word ("Sales & Trading").
FRONT_OFFICE_TITLE = re.compile(r"sales (and|&) trading|\bS&T\b|(rates|credit|equities|fx|fixed income) sales", re.I)


def finance_areas(title: str, description: str) -> list[str]:
    """The finance areas this role itself is in, real estate aside."""
    title = title or ""
    body = description or ""
    found: list[str] = []
    title_function_elsewhere = bool(NON_FINANCE_FUNCTION_TITLE.search(FRONT_OFFICE_TITLE.sub("", title)))
    if title_function_elsewhere:
        # A support job at a finance firm, even when the title also names the
        # division ("Asset Management: COO Internship").
        return []
    for area, patterns in FINANCE_AREAS.items():
        in_title = any(re.search(p, title, re.I) for p in patterns)
        if in_title:
            found.append(area)
            continue
        for p in patterns:
            if re.search(f"(?:{p}){_AREA_ROLE}", body, re.I) or re.search(f"{_ROLE_AREA}(?:{p})", body, re.I):
                found.append(area)
                break
    # A bare "ratings" or "infrastructure" in a body is too loose to stand alone.
    if "credit ratings" in found and not re.search(r"credit ratings?|ratings? agenc|ratings? analyst", f"{title}\n{body}", re.I):
        found.remove("credit ratings")
    return found


# Sector signals that actually say "real estate". lending and credit_analysis
# deliberately are not here: a corporate credit or commodities financing role
# matches both and is not his field. Francois asked for all of real estate, so
# real estate is the thing the gate tests for.
RE_ANCHORED_SIGNALS = {
    "real_estate",
    # Construction and development lending is real estate by definition, and a
    # posting can describe it in full without ever writing "real estate".
    "construction_development",
    "investment_transactions",
    "asset_and_development",
    "valuation_agency",
    "research_strategy",
}

# Sector signals establish that a posting is in his field. They do not measure
# how good a fit it is - that is what the differentiators are for. Without a cap
# a wordy posting touching six sectors outscores a focused one touching two, and
# the seniority penalty, tuned when three was the maximum, stops biting.
MAX_SECTOR_SCORE = 3.0


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.I) for p in patterns)


def _count_matches(patterns: list[str], text: str) -> int:
    return sum(1 for p in patterns if re.search(p, text, re.I))


def title_relevance(title: str) -> float:
    """How strongly the title names a role in his field.

    0.0 means the title carries no relevant role noun at all, which blocks
    shortlisting outright - a body full of coincidental matches must not promote
    a job that is not, by its own name, in his field.
    """
    low = (title or "").lower()
    hits = sum(1 for p in TITLE_ROLE_TERMS if re.search(p, low, re.I))
    if hits == 0:
        return 0.0
    return min(2.0, 0.8 + 0.4 * hits)


def classify_target(title: str, text: str) -> str:
    """Which agreed target bucket this posting fits, if any.

    "experienced-or-unclear" is the honest default: it means the posting said
    nothing about an intake, not that it is an experienced hire. Keeping those
    two cases in one bucket is deliberate - the only thing that separates them
    is reading the posting, which is the judgement pass's job, not this one's.
    """
    blob = f"{title}\n{text}"
    if _matches(INTERNSHIP_TERMS, blob):
        return "off-cycle-internship"
    if _matches(GRADUATE_TERMS, blob) and not _matches(NOT_GRADUATE_TERMS, blob):
        return "graduate-2027"
    return "experienced-or-unclear"


# Which baseline CV a posting should be tailored from. There are two, and they
# are not interchangeable: resume.tex leads with lending and credit, while
# resume-research.tex leads with the dissertation's econometrics and the
# forecasting skills. Sending the lending CV to a research house buries the one
# thing that would make him interesting to them, and the reverse is equally bad.
CV_FILES = {
    "research": "resume-research.tex",
    "lending": "resume.tex",
}


def cv_track(signals: list[str]) -> str:
    """Which baseline CV to start a tailored version from.

    Research wins on a tie. A posting carrying both lending and research signals
    is usually a research seat inside a debt business, and the research CV still
    carries the full work history - whereas the lending CV carries no econometrics
    at all, so routing a research role to it loses evidence that cannot be
    recovered by tailoring.
    """
    research = {"research_strategy", "quantitative_research"}
    if research & set(signals):
        return "research"
    return "lending"


# Words that say a seat is held for a later intake, or is not a full-time
# permanent desk at all. Any of these means the MSc does not rule the role out.
LATER_START_TERMS = [
    r"\b202[789]\b[^,;.]{0,40}\b(intake|cohort|start|programme|program|scheme)\b",
    r"\b(intake|cohort|programme|program|scheme|start(ing|s)?( date)?)\b[^,;.]{0,40}\b202[789]\b",
    r"\bgraduate (scheme|programme|program|intake|rotation)\b",
    r"\b(september|autumn|summer) (2027 )?(intake|start)\b",
    r"\bpart[- ]time\b",
]
# A named start before the course ends. The MSc runs to 31 August 2027, so a
# full-time graduate job that starts in January 2027 cannot be taken, even though
# "graduate" and "2027" both read as a later intake. July and August are left
# out: the taught part is over by then.
_EARLY_MONTH = r"(december 2026|(?:january|february|march|april|may|june) 2027)"
_EARLY_START_RE = re.compile(
    r"\b(join\w*|start\w*|commenc\w+|begin\w*)\b([^.;\n]{0,60}?)\b" + _EARLY_MONTH, re.I)
_EARLY_INTAKE_RE = re.compile(r"\b" + _EARLY_MONTH + r" (start|intake)\b", re.I)
# Dates near a start word that are about something else: "start your
# application ... closes 4 January 2027", "interviews begin in February 2027".
_NOT_A_START = re.compile(r"appl|clos|deadline|interview|assessment|open|review|offer", re.I)


def early_start(blob: str) -> bool:
    """True when the posting names a start between December 2026 and June 2027."""
    if _EARLY_INTAKE_RE.search(blob):
        return True
    for m in _EARLY_START_RE.finditer(blob):
        around = blob[max(0, m.start() - 30):m.end()]      # "Interviews begin in February 2027"
        if not _NOT_A_START.search(around):
            return True
    return False


# Words that say they want someone at the desk now, whatever else is written.
START_NOW_TERMS = [
    r"\bimmediate(ly)? (start|available|availability)\b", r"\bstart(ing)? immediately\b",
    r"\bstart (asap|as soon as possible)\b", r"\basap start\b",
    r"\bimmediate (joiner|vacancy|opening|need|requirement)\b",
]


def starts_immediately(title: str, text: str) -> bool:
    """True when the posting reads as a full-time role someone fills now.

    Matters because the MSc runs to 31 August 2027: a permanent role wanting
    somebody at a desk this quarter is not an option, however well it scores.
    Internships, placements, part-time work and dated or programme intakes are
    not caught - those he can do alongside the course or after it.

    The default is True on purpose. A posting that says nothing about timing is
    almost always hiring for now, and guessing the other way put a list of
    jobs he could not take in front of him.
    """
    blob = f"{title}\n{text}"
    if _matches(START_NOW_TERMS, blob) and not _matches(INTERNSHIP_TERMS, title):
        return True
    if early_start(blob) and not _matches(INTERNSHIP_TERMS, title) \
            and not re.search(r"\bpart[- ]time\b", blob, re.I):
        return True
    if _matches(INTERNSHIP_TERMS, blob):
        return False
    if _matches(LATER_START_TERMS, blob):
        return False
    return True


# --------------------------------------------------------------------------
# Agency roles: only at firms he would be proud to join
# --------------------------------------------------------------------------
# His words: open to "even an agent at a prestigious real estate firm". So an
# agent, negotiator or broker role counts only when the firm is on this list.
# It is a default, written down so he can change it - edit `agency_firms` in
# jobs/config.yml to add or remove a name.
TOP_AGENCY_FIRMS = [
    "CBRE", "JLL", "Jones Lang LaSalle", "Knight Frank", "Savills",
    "Cushman & Wakefield", "Cushman and Wakefield", "Colliers", "Avison Young",
    "BNP Paribas Real Estate", "Gerald Eve", "Newmark", "Carter Jonas",
    "Cluttons", "Strutt & Parker", "Strutt and Parker", "Montagu Evans",
    "Allsop", "Lambert Smith Hampton", "Bidwells", "Eastdil", "Hines",
    "Marcus & Millichap", "Marcus and Millichap", "Berkadia", "Walker & Dunlop",
    "Walker and Dunlop", "Sotheby", "Christie's", "Beauchamp Estates",
]
# Titles that are agency work. Read from the title only - the body of almost
# any property posting mentions agents somewhere.
AGENT_TITLE_TERMS = [
    r"\b(estate|real estate|property|letting|lettings|sales|leasing|rental) (agent|negotiator)\b",
    r"\bnegotiator\b", r"\brealtor\b", r"\bbroker\b", r"\bbrokerage\b",
    r"\blettings? (consultant|advisor|adviser|manager|executive)\b",
    r"\b(sales|leasing) (consultant|advisor|adviser|executive)\b",
    r"\bagent\b",
]


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


# A title that also names analytical or lending work is that work, not agency:
# "Broker Support Underwriter" at a bridging lender underwrites loans.
NOT_AGENCY_TITLE_TERMS = [
    r"\bunderwrit", r"\bcredit\b", r"\blending\b", r"\banalyst\b", r"\bsurveyor\b",
    r"\bresearch\b", r"\bvaluer\b",
]


# Titles for the construction side of surveying. "Surveyor" alone, or a
# valuation, commercial or general practice surveyor, is his field and stays.
CONSTRUCTION_SURVEYING_TITLE = re.compile(
    r"\b(building|quantity|party wall|land|hydrographic|setting[- ]out|measured|site)\s+survey(or|ing)\b"
    r"|\bbuilding\s+control\b|\bclerk of works\b",
    re.I,
)


def is_agency_title(title: str) -> bool:
    title = title or ""
    if _matches(NOT_AGENCY_TITLE_TERMS, title):
        return False
    return _matches(AGENT_TITLE_TERMS, title)


def is_top_agency_firm(company: str, firms: list[str] | None = None) -> bool:
    """Whether the employer is on the list, matching whole words only.

    "Savills UK Ltd" is Savills. "Hines" must not match "Shines Lettings".
    """
    have = f" {_plain(company)} "
    for firm in (firms if firms is not None else TOP_AGENCY_FIRMS):
        want = _plain(firm)
        if want and f" {want} " in have:
            return True
    return False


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
    company: str | None = None,
    agency_firms: list[str] | None = None,
) -> Assessment:
    """Score one posting. Deterministic and explainable."""
    text = f"{title}\n{description}"
    result = Assessment(geo_weight=geo_weight)

    # --- sector fit -------------------------------------------------------
    for name, (weight, patterns) in SECTOR_SIGNALS.items():
        if _matches(patterns, text):
            result.sector_score += weight
            result.signals.append(name)

    # --- finance areas outside real estate -------------------------------
    areas = finance_areas(title, description)
    if areas:
        result.finance_areas = areas
        # A title that names the area is the role's own claim; a body mention
        # of the team it sits in is weaker evidence.
        named_in_title = any(re.search(p, title or "", re.I) for a in areas for p in FINANCE_AREAS[a])
        result.sector_score += 2.5 if named_in_title else 1.5
        result.signals.append("finance")

    # --- title relevance --------------------------------------------------
    # The title is the role's own claim about itself, so it is scored separately
    # and gates the shortlist. See title_relevance().
    result.title_score = title_relevance(title)
    if result.title_score == 0.0:
        result.notes.append(
            "Title names no role in his field - body matches alone did not promote it"
        )

    # --- negative signals ---------------------------------------------------
    for name, (penalty, patterns) in NEGATIVE_SIGNALS.items():
        if _matches(patterns, text):
            result.negative_score += penalty
            result.signals.append(f"-{name}")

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
    title_low = title.lower()
    senior_title = _matches(SENIOR_TERMS, title_low)
    mid_title = _matches(MID_TERMS, title_low)

    # The graduate/internship bonus is only earned when the TITLE does not contradict
    # it. A "Senior KYC Analyst" whose body happens to mention a graduate scheme is
    # not a graduate role, and awarding it the bonus once ranked it above a Nomura
    # financing associate.
    if result.target in ("off-cycle-internship", "graduate-2027"):
        if senior_title or mid_title:
            result.notes.append(
                f"Body reads as {result.target} but the title does not - "
                "early-career bonus withheld"
            )
            result.target = "experienced-or-unclear"
        else:
            result.early_career_score += 2.0

    if senior_title:
        result.early_career_score -= 3.0
        result.blockers.append(
            "Title implies seniority above analyst level - inferred from wording, verify"
        )
    elif mid_title:
        result.early_career_score -= 1.0
        result.notes.append(
            "Title suggests a step above entry level - a stretch, not a bar"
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
    if wrong_student_year(text):
        result.blockers.append("Only for students who graduate in 2028 - he finishes in 2027")
    for kind, message, patterns in BLOCKERS:
        if not _matches(patterns, text):
            continue
        if kind == "rics_chartered" and trains_towards_chartership(title, text):
            # A graduate scheme that trains people to become chartered cannot
            # also require it. Student Member is the right starting point.
            result.notes.append("Trains towards RICS chartership (APC) - Student Member is the starting point")
            continue
        result.blockers.append(message)

    # --- right-to-work bonus (S1) ----------------------------------------
    bonus = 0.0
    real_estate = bool(RE_ANCHORED_SIGNALS & set(result.signals))
    if result.finance_areas and not real_estate:
        # Real estate first, as he asked: a finance role ranks below an equally
        # good real estate one.
        # 17 Dec 2026: "more finance roles". Finance now ranks level with real
        # estate (it was 0.25 behind since 15 Dec).
        result.notes.append(f"Finance, not real estate ({', '.join(result.finance_areas)})")
    if _matches(NO_SPONSORSHIP_TERMS, text):
        bonus += 0.5
        result.notes.append(
            "Rules out sponsorship - a positive signal given British and US citizenship (S1)"
        )
    if country and "united states" in country.lower():
        result.notes.append("US role - US citizenship is a genuine differentiator here (S1)")
    if starts_immediately(title, description):
        result.starts_now = True
        result.notes.append(
            "Reads as a full-time role starting now - the MSc runs to 31 August 2027"
        )
    if CONSTRUCTION_SURVEYING_TITLE.search(title or ""):
        result.construction_surveying = True
        result.notes.append("Building or quantity surveying - a construction discipline with its own degree")
    # Agency work counts only at a firm on the list. With no company given the
    # check cannot be made, so it is skipped rather than guessed.
    if company is not None and is_agency_title(title) and not is_top_agency_firm(company, agency_firms):
        result.agency_off_list = True
        result.notes.append("Agent or broker role at a firm that is not on the top-firms list")

    result.sector_score = min(result.sector_score, MAX_SECTOR_SCORE)
    result.cv_track = cv_track(result.signals)

    # --- total ------------------------------------------------------------
    raw = (
        result.sector_score
        + result.differentiator_score
        + result.early_career_score
        + result.title_score
        + result.negative_score
        + bonus
    )
    result.score = round(max(0.0, raw) * geo_weight, 2)
    return result


def decide(assessment: Assessment, min_score: float) -> str:
    """shortlist or flagged. Nothing is ever silently discarded here.

    Also records WHY on the assessment. The flagged section of the digest exists
    to name the blocker honestly, so the reason must come from the same place as
    the decision - deriving it separately let the two drift, and a posting held
    back by the title gate was reported as "below threshold" while scoring well
    above it.
    """
    if assessment.blockers:
        assessment.flag_reason = "; ".join(assessment.blockers)
        return "flagged"
    if assessment.sector_score <= 0:
        assessment.flag_reason = "Outside his field on the evidence available"
        return "flagged"
    # Real estate is the common thread across every track he wants - REPE, REIB,
    # research, agency, lending. Matching "lending" and "credit" alone describes
    # a corporate credit or commodities financing desk, which is not the ask.
    # Real estate first; since 15 December 2026 the finance areas he chose
    # (private equity, asset management, private credit, infrastructure,
    # corporate and private banking, credit ratings) count too.
    if not (RE_ANCHORED_SIGNALS & set(assessment.signals)) and not assessment.finance_areas:
        others = [s for s in assessment.signals if not s.startswith("-")]
        assessment.flag_reason = (
            "Not real estate or a finance area you picked - it matched only on "
            f"{', '.join(others) or 'general finance language'}"
        )
        return "flagged"
    # A role is what its title says. Without a relevant role noun in the title,
    # body matches are coincidence rather than evidence.
    if assessment.title_score <= 0:
        assessment.flag_reason = (
            f"Title names no role in his field, so the body's matches read as "
            f"coincidence (it would otherwise have scored {assessment.score})"
        )
        return "flagged"
    # A negative signal that outweighs the positives is a different job.
    if assessment.negative_score <= -4.0:
        negatives = [s.lstrip("-") for s in assessment.signals if s.startswith("-")]
        assessment.flag_reason = (
            f"Reads as a different job: {', '.join(negatives) or 'negative signals'}"
        )
        return "flagged"
    if assessment.score < min_score:
        assessment.flag_reason = (
            f"Scored {assessment.score}, below the {min_score} threshold"
        )
        return "flagged"
    # From here down the role is a real fit. These two hold it back for reasons
    # that are about him, not about the match - so they come last, and the page
    # can say "good fit, wrong timing" rather than burying it under a weaker reason.
    if assessment.construction_surveying:
        assessment.flag_reason = "Building or quantity surveying - asks for that degree"
        return "flagged"
    if assessment.agency_off_list:
        assessment.flag_reason = "Agent role, and the firm is not on your top-firms list"
        return "flagged"
    if assessment.starts_now:
        assessment.flag_reason = "Starts now - your MSc runs to August 2027"
        return "flagged"
    assessment.flag_reason = ""
    return "shortlist"
