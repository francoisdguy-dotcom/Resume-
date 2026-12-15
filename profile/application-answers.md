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
| Full legal name | TODO — as it appears on your passport, if it differs from "Francois D Guy" |
| Preferred name | Francois |
| Email | francoisdguy@gmail.com |
| Phone | TODO — mobile, with country code, e.g. +44 7… |
| LinkedIn | linkedin.com/in/francoisdguy |
| Current city | TODO — London? portals ask for city and postcode |
| Postcode | TODO |
| Pronouns | TODO — only if you want it stated; forms rarely require it |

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
| Expected completion | TODO — confirm the date on your LSE offer |

Where a form has one education slot, give Durham: it is the completed, classified degree. Where it
has two, LSE goes first as the current one.

## Availability

| Question as asked | Answer |
|---|---|
| When can you start? | TODO — see the note below |
| Notice period | TODO — does the current placement have a contracted end date? (OQ-15) |

**This needs a decision from you, and it changes how `/apply` answers.** S2 records that you would
defer LSE for the right opportunity. A form that asks "when can you start" gets a date; it does not
get a conditional. So pick one and I will use it consistently:

- *"Immediately"* / a near date — treats the right permanent role as the priority, and the deferral
  as already decided in principle.
- *"From September 2027"* — treats LSE as fixed and targets internships and 2027 graduate intakes.

Deferral itself belongs in a cover note or a conversation, never in a form field. Saying "I would
defer my master's for this" unprompted on an application reads as over-eager; saying it when they
ask reads as committed.

## Compensation

| Field | Answer |
|---|---|
| Salary expectation | TODO — a range, e.g. "£35,000 – £45,000" |
| US equivalent | TODO — US postings ask in USD; the #1 match advertises $50,000–$90,000 |
| Current salary | Leave blank. Illegal to require in several US states, and never to your advantage |

Where a form forces a number, the honest and safe answer is the bottom of your range, not the top.
Where it allows text, "open, and guided by the market for the role" passes most validators.

## Current and past employment

| Employer | Title | Dates |
|---|---|---|
| Meridian | Credit Risk Analyst | TODO — confirm start date and whether there is an end date |
| TCI Rent | Co-Founder (non-operational) | TODO — confirm dates |
| Coriats HSMA | Compliance Assistant | TODO — confirm dates |
| Baker Tilly | Accounting Intern | TODO — confirm dates |

Dates are the one thing a background check verifies line by line, so these must come from you rather
than be inferred from the CV.

## Referees

| Field | Answer |
|---|---|
| Referee 1 | TODO — name, title, employer, email, relationship |
| Referee 2 | TODO — same |
| May we contact them before an offer? | TODO — usually "not until offer stage" |

Ask them before listing them. A referee contacted cold is a worse reference than no referee.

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

## Questions only you can answer

`/apply` will always leave these to you and say so:

- Criminal convictions, financial-conduct and regulatory-fitness declarations. These are legal
  statements about yourself.
- Diversity monitoring — ethnicity, gender, disability, sexual orientation. Usually optional and
  always yours to decide; `/apply` does not fill them in either direction.
- "Do you know anyone who works here?"
- Anything asking you to certify the application is true and complete. That certification is the
  reason you press submit rather than me.

## Per-application writing

"Why this firm" and "why this role" are written fresh by `/apply` from the posting and the fact
bank. They are not templated here, because a reused paragraph with the company name swapped is
visible at a glance and does more harm than a short plain answer.
