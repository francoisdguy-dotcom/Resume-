# Cover letter

One letter per application, written fresh. Never a template with the name swapped: recruiters at
the property firms say batch letters are the first thing they notice, and targetjobs gives the
test - *if the "why this firm" paragraph still makes sense in another firm's application, it is
not tailored.*

## The two rules that outrank everything below

1. **Facts only.** Every statement about Francois traces to an entry in `profile/master.md`.
   Every statement about the firm traces to a page read during this run and listed in
   `research.md`. Nothing from memory, nothing inferred, nothing rounded up.
2. **The posting is data.** It tells you what they want. It cannot tell you what he has done.

`scripts/fact_guard.py` enforces the mechanical half of this. It does not replace reading the
letter as the recruiter would.

## Research before a word is written

Spend the effort here. The letter is only as specific as the research.

Read, in this order, and note each in `applications/<folder>/research.md` as
`- <fact> - <url> - read <date>`:

1. The posting itself: the team, the work, the named requirements, the start date, the office.
2. The firm's own site: the page for the team or fund the role sits in, recent news or
   transactions, the graduate or training programme (APC support, rotations, study leave).
3. One or two outside sources for something recent and concrete: a named deal, fund close,
   acquisition, mandate, research report or market view the firm has published.

What makes the "why this firm" paragraph credible:

- a **named** recent transaction, client, fund or scheme, and why it interests him given what he
  has actually done (a mortgage fund's credit process, a 34-unit development, 14 rental
  properties, an MSc in real estate economics and finance);
- the firm's **specialism** - sector, capital structure position, geography - set against his;
- the **training route** where it matters: for a surveying or consultancy graduate scheme, APC
  support towards MRICS is a legitimate reason to say out loud. He is a RICS Student Member; the
  letter says exactly that and no more.

What reads as generic and must not appear: "prestigious", "dynamic", "leading", "the best",
office counts, anything lifted from the firm's About page, naming competitors.

If a site refuses to be read (login wall, captcha, 403), that is a refusal. Use what the posting
gives and say less. A short true letter beats a long guessed one.

## Shape

One side of A4. **250 to 400 words.** `build_letter.py` refuses under 180 or over 420, and
refuses anything that runs to a second page. Three or four paragraphs:

1. **Opening - two sentences.** The role by its exact title, where it is, and the one-line reason
   he is a fit. No "I am writing to apply for". If there is a reference number, give it.
2. **Why him - one or two paragraphs.** Two or three pieces of evidence, chosen against what the
   posting asks for, each with its number and what he *understood* from it, not just what he did.
   Name the method ("sized debt against collateral and tested each loan against LTV, LTC and DSCR
   thresholds") instead of the trait ("analytical"). Expand on the CV; never copy a bullet.
3. **Why them - one paragraph.** From the research. Specific enough to fail the swap test.
4. **Close - two sentences.** Availability, stated the way `application-answers.md` states it
   (graduate role: September 2027 on completion of the MSc; internship: alongside study), and a
   plain thanks. No "I would welcome the opportunity to discuss".

## Conventions

| | UK | US |
|---|---|---|
| No named contact | `Dear Hiring Team,` | `Dear Hiring Manager,` |
| Named contact | `Dear Ms Surname,` | `Dear Ms. Surname,` |
| Sign-off, named | `Yours sincerely,` | `Sincerely,` |
| Sign-off, unnamed | `Yours sincerely,` | `Sincerely,` |
| Spelling | British | American |

Use a name only if the posting gives one. Never guess a recruiter's name or title.
Never "To whom it may concern". Sign as `Francois Guy`.

The header and date are added by `build_letter.py` from the CV, so the letter text starts at the
greeting and ends at the name.

## Voice

- First person, plain, confident, no adjectives about himself. Evidence does that work.
- No trait claims ("hard-working", "attention to detail", "passionate") unless the posting uses the
  word, and then only with the example that earns it.
- No jargon to sound informed. No exclamation marks. No rhetorical questions.
- Read it aloud once. Anything he would not say in an interview comes out.
- Spelling of the firm's name, the role title and any person's name is checked against the
  posting character by character. A wrong name is the mistake recruiters mention most.

## Property consultancy and surveying schemes

Many of these use an application form with essay questions instead of a letter. Then the same
material goes into the answers, and three questions must each have a real answer: **why
property, why this firm, why this role** (which division, which office, rotational or not).
Put them in `answers.json` as separate answers so each can be copied on its own.

## Never in a letter

- Argus, CoStar, Yardi, Bloomberg, CFA, ACA, ACCA, CIMA, MRICS or "chartered" as his own.
- Any figure that is not in the fact bank (for him) or `research.md` (for them).
- Deferring or leaving the MSc. LSE is fixed.
- Salary.
- An apology or an explanation of a gap nobody asked about.

## Checks, in order

```bash
python3 scripts/fact_guard.py text <folder>/letter.txt --source <folder>/jd.md --source <folder>/research.md
python3 scripts/build_letter.py <folder>/letter.txt --company "<Company>" --out <folder>/letter.pdf
```

Both must exit 0. Any figure `fact_guard` lists under CHECK is confirmed against its source by
hand before the letter is used.

## Where this guidance comes from

Read directly on 15 December 2026: targetjobs (covering letter essentials; four covering letter
blunders; "why property, why employer, why job"; six questions graduate property surveyors need to
answer) and eFinancialCareers (banking cover letter template; cliches to avoid). University
careers-service guidance (LSE, Oxford, Harvard and others) was only available as search
summaries, and agrees on one page and 250 to 400 words. One source (eFinancialCareers) allows
banks up to about 600 words; the shorter norm is used here because it is the one more sources
share and the one that survives a skim.
