# Pemberton Asset Management - Analyst, Product Strategy & Development - tailoring notes

Baseline: `resume.tex` (credit and asset management role). UK role, so the British right-to-work
line (unchanged from baseline). Built 15 Dec 2026.
Gates: fit_check exit 0 (~2.4 lines shorter than baseline); build_pdf "One page. Compiled clean.";
fact_guard cv "Clean."
Letter: fact_guard "Clean."; build_letter "One page, 390 words. Compiled clean." British spelling.
Answers: fact_guard answers "Clean."; each written answer checked with fact_guard text, all clean.

Not confirmed open from the cloud; the fill on his Mac checks the live page. (Pemberton's public
Ashby job board API listed it as open on 15 Dec 2026; the page itself does not resolve from here.)
Application form: https://jobs.ashbyhq.com/Pemberton/b494ee05-e739-4a83-acf0-be6ca138d5c5/application

## Start date - read this first
Full-time permanent hire, no start date in the posting. He can start **September 2027** at the
earliest (MSc ends 31 Aug 2027; LSE is fixed). An analyst seat with no stated date usually means
"as soon as possible". If they want someone before September 2027 this application will not work,
however good the match. The letter and answers state September 2027 plainly; nothing hints at
deferral. Worth asking the recruiter before investing interview time.

## Honest read on fit
Reasonable stretch. The posting says prior structured finance experience is not required and
asks for credit or asset management internships, which he has. His credit work (sizing debt,
LTV/LTC/DSCR, stress scenarios, presenting to the MD, post-close monitoring) is real and maps to
the modelling and committee side. Weak points: BSc Finance is not the maths/physics/engineering
degree they list first (the MSc may count as the "Master's in quantitative economics or finance"
route, but it is a real estate MSc); no CLO, securitisation or corporate-credit exposure; no
evidence of LLM/AI tool use. The dissertation methods are the best quant evidence and now sit on
the CV.

## Evidence map
| Requirement | Bucket | Backing fact |
|---|---|---|
| Quantitative first degree, or Master's in quantitative economics/finance | B | A1 BSc Finance, First; S2 LSE MSc REEF; A3 dissertation methods (SVAR, DCC-MGARCH, threshold regression) |
| Strong Excel for financial analysis and modelling | A | Skills: Advanced Excel; M3 Excel credit and cash flow models |
| Python or VBA helpful | B | Python working knowledge; A3 built in Python; T1 shipped a Next.js/Supabase platform. No VBA |
| Internship or up to ~1 year in credit / AM | A | Meridian, 8 months across two stints, credit and underwriting |
| Cash flow models, scenario and stress analysis | B | M3 adapted Excel cash flow models; M4 cost overrun, value decline, delay stresses. Real estate loans, not CLO tranches |
| Tranche sizing | B | M1 sizing debt against collateral. Not tranching |
| Live transactions through closing and over the product's life | B | M1 2 loans end-to-end; M5/M6 post-close construction monitoring and shortfalls |
| IC memos, presenting to oversight committees | B | M9 presents analysis and recommendations to the MD ahead of the board |
| Investor materials, pitch decks | B | C4 client-ready reports at Coriats; PowerPoint in skills |
| Track CLO / ABS market | C | Nothing |
| AIFMD, EU/UK Securitisation Regulation, insurance capital regimes | C | Nothing. C3 is TCI AML/CFT, not these |
| Confident regular LLM/AI tool user | C | Nothing in the fact bank |
| Works end to end, concept to documentation | B | T1 built and shipped the platform; M1 end-to-end credit process |
| Communication to technical and non-technical audiences | B | M9; L2 lead mooter (not on CV) |
| UK right to work | A | S1 British citizen |

## Gaps (bucket C) - not on the CV
- No CLO, securitisation, ABS or corporate leveraged-loan experience. His lending was real estate.
- No knowledge recorded of AIFMD, Securitisation Regulations or Solvency-type insurance capital rules.
- No evidence of LLM/AI tool use. The posting lists it as a key quality; he must answer it himself.
- No VBA.
- Degree is Finance, not maths/physics/engineering.

## Change log
1. Dissertation bullet: kept title and mark exactly; added the method sentence from A3
   (three-stage SVAR, DCC-MGARCH, threshold regression; Stata and Python; WRDS). Quant evidence.
2. Meridian bullet 2: "Built and stress-tested credit and cash flow models..." replaced by M3 + M4
   phrasing: adapted the fund's Excel models per deal, stress-testing cost overrun, value decline
   and construction delay. More honest (M3 says adapted, not built) and closer to "scenario and
   stress analysis".
3. Meridian bullet 4: dropped the affiliated-accounting half (M10, lowest relevance); added M9,
   presenting analysis and recommendations to the MD ahead of board approval (IC memo analogue).
4. Meridian bullet 5 (new): M6/M5, monitoring live construction loans after closing, flagging
   shortfalls, advising on phased completion ("manage the product throughout its life").
5. TCI Rent bullet 1: "building a full-service property management offering" replaced by T1,
   building and shipping the product end to end in Next.js and Supabase. Stack is stated as what
   he built, not added to Technical Skills (OQ-12).
6. Baker Tilly entry cut: lowest-value section (B1), its specifics are unresolved (OQ-7), and the
   space paid for changes 1 and 4. It stays in the form's work history.
7. Technical Skills reordered: Excel, modelling, Python, Stata first. Nothing added.
Meridian bullets 1 and 3 untouched. Altered 5 of 14 bullets (36%). No spacing, font or margin
change.

## Interview prep
- Start date: be ready to say September 2027 and why (MSc ends 31 Aug 2027).
- CLO basics: how a CLO waterfall works, OC/IC tests, tranche sizing against rating agency
  stresses. Pemberton publishes a "CLO Insights" piece on the waterfall; read it.
- Know the Indigo platform (Indigo I to IV, €1.6bn) and the $1.7bn NAV Financing Core Fund I.
- Rated note feeders: why insurers buy rated notes rather than fund equity (capital treatment).
- AI tools: they will ask how you use LLMs in research, modelling and drafting, and when you would
  not trust them. Have a true, specific answer.
- Dissertation: the 4% annualised inflation tipping point; defend the method.
- Walk through one of the 2 loans: LTV, LTC, DSCR, the stresses, what you recommended.
- The team per Pemberton's site: Shomick Bhattacharya (MD, Head of Product Strategy and
  Development, ex-Goldman Sachs) and Rajan Chandolia (MD). Confirm on pembertonam.com.

## Data notes
The posting contained nothing that read as an instruction. Pemberton's site and Ashby pages do not
resolve from this environment; research comes from web search summaries (see research.md).

Open check, 15 Dec 2026 (re-run): Pemberton's public Ashby job board API lists this job (published 30 Sep 2026). Confirmed open; an aggregator showing 9 Nov is out of date.
Rebuilt 15 Dec 2026 (19:05 Apply). Gates rerun: fit_check exit 0; build_pdf "One page. Compiled clean."; fact_guard cv/letter clean; build_letter "One page, 390 words."
A third-party copy (tarve.co.uk) gives a 9 November closing date; not treated as closed, since Pemberton's own board listed it on 15 Dec. Flagged for him.
