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
| Expected completion | TODO — confirm the date on your LSE offer |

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
| Current employment status | Full-time postgraduate student, LSE |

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

Taken from `resume.tex`, where employers, titles and dates are immutable per
`.claude/skills/tailor-cv/references/immutables.md`.

| Employer | Title | Location | Dates |
|---|---|---|---|
| Meridian Financial Group | Credit Risk Analyst (Summer Placement) | Providenciales, TCI | June 2026 – present |
| Meridian Financial Group | Credit Risk Analyst (Summer Placement) | Providenciales, TCI | June – September 2025 |
| TCI Rent | Co-Founder (non-operational) | Providenciales, TCI | 2025 – 2026 |
| Coriats HSMA | Compliance Assistant | Providenciales, TCI | July – September 2024 |
| Baker Tilly | Accounting Intern | Providenciales, TCI | June – July 2022 |

**Meridian is two stints, not one.** Forms want one row per period, so it goes in twice, most recent
first. Compressing it to "June 2025 – present" would be a false continuous-employment claim and is
exactly the sort of thing a background check surfaces.

**One still open (OQ-15).** The current Meridian stint shows as "present". If it has a contracted
end date, say so — a form asking for an end date gets a cleaner answer than "current", and it also
settles whether you are employed while at LSE.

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
