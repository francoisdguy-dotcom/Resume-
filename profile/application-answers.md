# Application answer sheet

Every field a job application asks for, answered once. `/apply` reads this and fills the form, so
anything wrong here goes wrong on every application — it is worth ten minutes of checking.

Two rules this file keeps:

- **Nothing here outranks `profile/master.md`.** Where they disagree, the fact bank wins and this
  file is the thing that is wrong.
- **No identity or financial numbers live here.** No passport number, National Insurance number,
  visa number, driving licence, date of birth or bank details. A repository is the wrong place for
  them and they are not needed to *fill* a form — the portal asks for them at the point it needs
  them, and you type them in then. If a form demands one, `/apply` leaves it blank and tells you.

`TODO` marks something only Francois can answer. Until it is filled, `/apply` leaves that field
blank and names it rather than guessing.

---

## Identity and contact

| Field | Answer |
|---|---|
| Full legal name | Francois Guy |
| Preferred name | Francois |
| Email | francoisdguy@gmail.com |
| Phone | +44 7886 191376 |
| LinkedIn | linkedin.com/in/francoisdguy |
| Address | 28 Martin Lane, London EC4R 0DR, United Kingdom |
| City | London |
| Postcode | EC4R 0DR |
| Pronouns | Not stated — forms rarely require it |

## Right to work

| Question as asked | Answer |
|---|---|
| Are you legally authorised to work in the UK? | **Yes** — British citizen, unrestricted |
| Will you now or in future require UK visa sponsorship? | **No** |
| Are you legally authorised to work in the US? | **Yes** — US citizen, unrestricted |
| Will you now or in future require US visa sponsorship? | **No** |
| Other citizenships held | St Vincent and the Grenadines; Turks and Caicos Islands |

Source: S1. The dual UK/US citizenship is a genuine advantage on US postings and should never be
left blank on a US form — it is frequently the first filter.

## Education

| Field | Answer |
|---|---|
| Institution | Durham University (St Chad's College) |
| Qualification | BSc Finance |
| Result | Class I Honours (First) |
| Attended | 2023 – 2026 |
| Awarded | 2 July 2026 |
| Institution (current) | London School of Economics and Political Science |
| Qualification | MSc Real Estate Economics and Finance |
| Started | September 2026 |
| Expected completion | 31 August 2027 |

GCSE and A-level questions (school, subjects, grades, years): **N/A**. Francois, 22 Dec 2026:
"put NA for GCSE and A levels."

Where a form has one education slot, give Durham: it is the completed, classified degree. Where it
has two, LSE goes first as the current one.

## Availability

**Decided: LSE is fixed.** The MSc runs to summer 2027 and is not being deferred. Every answer
below follows from that, and `/apply` does not offer deferral, hint at it, or leave it ambiguous.

| Question as asked | Answer |
|---|---|
| When can you start? (permanent / graduate) | **September 2027**, on completion of the MSc |
| When can you start? (internship / placement) | **Immediately**, alongside study |
| Notice period | None — currently a student |
| Current employment status | Full-time postgraduate student, LSE — not currently employed |

This narrows what is worth applying for, and it should. A permanent role advertised for an
immediate start is not a real option before September 2027, however well it matches on paper.
`/apply` will say so rather than produce a tailored CV for something you cannot take.

What stays open: an off-cycle internship, a spring or summer placement, and any 2027 graduate
intake — which is exactly what the finder is configured to look for.

S2 records that you *would* defer for the right opportunity. That stays in the fact bank for a
conversation, not a form. Volunteering "I'd drop my master's for this" on an application reads as
over-eager; saying it when someone asks reads as committed.

## Compensation

**Position: no floor.** Francois would accept any salary for the right role, and would rather have
a good one. Those two things point in opposite directions on a form, so the rule is:

| Situation | What `/apply` enters |
|---|---|
| Field is optional | Leave blank |
| Field takes text | "Open, and guided by the market for the role" |
| Posting advertises a range | The advertised range, unchanged |
| Field forces a number, no range given | Leave blank and flag it for you |
| Current salary | Leave blank. Illegal to require in several US states, and never to your advantage |

The reason `/apply` will not invent a low figure despite "any salary is fine": a number on a form is
an anchor that follows you to the offer. Being genuinely flexible is a good position to hold in a
conversation and a bad one to write down first. Where a form will not submit without a figure,
you get asked rather than defaulted.

## Current and past employment

Employers, titles and dates are fixed by `.claude/skills/tailor-cv/references/immutables.md`.

| Employer | Title | Location | Dates |
|---|---|---|---|
| Meridian Financial Group | Credit & Underwriting Analyst | Providenciales, TCI | June – September 2026 |
| Meridian Financial Group | Credit & Underwriting Analyst | Providenciales, TCI | June – September 2025 |
| TCI Rent | Co-Founder (non-operational) | Providenciales, TCI | 2025 – 2026 |
| Coriats HSMA | Compliance Assistant | Providenciales, TCI | July – September 2024 |
| Baker Tilly | Accounting Intern | Providenciales, TCI | June – July 2022 |

Where a form has room, describe Meridian as "a private real estate mortgage fund".

**Meridian is two stints, not one.** Forms want one row per period, so it goes in twice, most recent
first. Compressing it to "June 2025 – September 2026" would be a false continuous-employment claim
and is exactly the sort of thing a background check surfaces.

**Both Meridian stints have ended.** Nothing is current, so "are you currently employed?" is
**No — full-time postgraduate student**. The CV said "Present" until 15 December 2026; that was
stale and has been corrected.

## Referees

**Francois handles these himself.** `/apply` never fills a referee field, never guesses a name from
the fact bank, and never ticks a box permitting contact.

Where a form asks for referees, `/apply` leaves the fields empty and tells you — with the company,
how many are wanted, and whether the form will submit without them. You supply them directly.

Ask a referee before listing them. One contacted cold is worse than no referee at all.

## Memberships and certifications

- RICS Student Member — ID 0987507
- NAIOP Student Member — ID 965337
- A.CRE Real Estate Financial Modeling Accelerator

**Not held, and never to be entered on any form:** CFA at any level (not a candidate, never sat an
exam), ACA, ACCA, CIMA, Argus, CoStar, Yardi, Bloomberg.

## Software

Advanced: Excel, Stata. Working knowledge: Python.

If a form offers a proficiency dropdown for Argus, CoStar, Yardi or Bloomberg, the answer is **None**
or the field is left blank. M12 is a hard boundary: these are the tools a real estate finance
employer will test, and claiming one is the fastest way to fail an interview.

## Diversity monitoring

His answers, given 15 December 2026. Fill these three and nothing else.

| Question | Answer |
|---|---|
| Gender | **Male** |
| Disability | **No** |
| Ethnicity | **Black Caribbean** — pick the first of these that the form offers: |

1. "Black Caribbean", "Black or Black British – Caribbean", "Black / African / Caribbean / Black
   British – Caribbean", or any option that is Black **and** Caribbean
2. "Mixed – White and Black Caribbean", or another mixed option that names Black Caribbean
3. US-style lists with no Caribbean option: "Black or African American"

If none of those is offered, leave it blank and flag it. Never pick "Other" and type something in,
and never pick "Prefer not to say" for him — a blank he can fill is better than an answer he did
not give.

Every other diversity question — religion, sexual orientation, age band, social background, veteran
status, anything not in the table — is **left blank and flagged**. He has not answered them.

## Standing answers he gave on 15 Dec 2026

Asked on every form, answered the same way every time:

| Question | Answer |
|---|---|
| Relatives or family working at the firm | **No** |
| Conflict of interest | **No** |
| Government / public official, politically exposed person | **No** |
| Outside business activities or other employment | **No** |
| How did you hear about this role | Any **online** option (LinkedIn, job board, website). Not "Other". |
| Consent boxes (privacy notice, data processing, group companies, "I agree" to terms, email updates) | **Always tick** |
| Dates where only the month is known (education and work, start and end) | The **1st** of that month |

Consent is not a declaration: a box that certifies the application is true and complete, or any
criminal, regulatory or fitness statement, stays his (below).

## Questions only you can answer

`/apply` will always leave these to you and say so:

- Criminal convictions, financial-conduct and regulatory-fitness declarations. These are legal
  statements about yourself.
- Any diversity question beyond gender, disability and ethnicity (above).
- Referees.
- Anything asking you to certify the application is true and complete. That certification is the
  reason you press submit rather than me.
- Passwords and account creation. If a site needs an account, you make it.

## Per-application writing

"Why this firm", "why this role" and the cover letter are written fresh for each application, from
research on the firm and from the fact bank — see `.claude/skills/apply/references/cover-letter.md`.
They are not templated here, because a reused paragraph with the company name swapped is visible at
a glance and does more harm than a short plain answer. Facts only: nothing goes in that
`profile/master.md` does not support.
