# Burford Capital - 2027 Summer Analyst (London) - tailoring notes

Baseline: `resume-research.tex` (strategy and quantitative analytics role: modelling, pricing, Python,
AI tools). UK role, British right-to-work line (unchanged).
Built 18 Dec 2026 (Apply pressed 19:48 UTC).
Gates: fit_check exit 0 (~6.5 lines shorter than resume.tex); build_pdf "One page. Compiled clean.";
fact_guard cv "Clean." Letter: fact_guard "Clean."; build_letter "One page, 373 words. Compiled clean."
Answers: each written answer "Clean." in fact_guard text; whole sheet "Clean." in answers mode.

Open check: read through Workable's public API on 18 Dec 2026: state "published", code SQ03,
published 16 Dec 2026, no closing date. check_link.py OK.
Application address: https://apply.workable.com/burford-capital/j/23CB1335AC/
Form fields could not be read (Workable's form endpoint returned Not Found); the fill on his Mac reads them.

## Dates - read this first
No start date or length is given. A London summer internship in 2027 overlaps the last months of the
LSE MSc (to 31 August 2027), which is not being deferred. Form and letter say "available alongside my
MSc". He should only send it if he can do both.

## Honest read on fit
Good. The role wants modelling, pricing analysis, Excel, Python and AI tools with verification; he has
credit and cash-flow models (template-based), an econometric dissertation in Stata and Python, and a
Claude-based agent with a verification guardrail. Gaps: no litigation finance or legal-asset exposure,
no software requirements-writing or formal testing experience, Python is working knowledge only.

## Evidence map
| Requirement | Bucket | Backing fact |
|---|---|---|
| Outstanding academic record; finance/econ degree | A | A1 First, BSc Finance; S2 LSE MSc |
| Excel proficiency | A | Skills table (Advanced); M3 |
| Python working knowledge | A | Skills table (working knowledge); A3 |
| AI tools, AI-assisted analysis, verifying outputs | A | AI1 job-search agent on Claude, single verified record |
| Analyse investment models and term sheets, pricing | B | M1, M3, M4 credit models and stress tests; M8 pricing strategy |
| Improve predictive capability | B | A3 econometrics (SVAR, DCC-MGARCH, threshold regression) |
| Draft functional requirements, work with tech team, test | B | T1 built and shipped a production platform |
| Litigation finance / legal assets | B (thin) | M7 supported a default through court to power of sale |
| Prompt design specifically | C | Not recorded in the fact bank beyond AI1 |

## Change log (from resume-research.tex)
1. Skills: Advanced Excel moved to lead the Programming & data line (posting requires Excel); removed from "Other".
2. Skills: added "AI tools" line from AI1 (posting asks for AI tools).
3. Skills: Econometrics line moved below Programming & data and AI tools.
4. Meridian: bullets reordered - credit process and models first, pricing second, research third. Text unchanged.
5. TCI Rent: bullet 1 swapped to T1 phrasing (built and shipped the platform, Next.js, Supabase, Netlify), as in the Cantor build.

## Interview prep
- The dissertation finding (4% tipping point) and method - expect it first.
- The Claude agent: what it does, how outputs are verified, what it may never do.
- How he would think about pricing a legal claim vs a loan (duration, binary outcomes, recovery).
- Template-based models: say "adapted", not "built from scratch".
