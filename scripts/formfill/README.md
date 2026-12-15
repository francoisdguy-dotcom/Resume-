# formfill

Fills a job-application form with standing answers, then stops. The submit is always yours.

    window.__formfill.fillForm(document, answers, options)   // in the page; returns a report

## What it fills
- Text boxes, big text boxes, selects, radio groups, yes/no tick-boxes, div-style dropdowns.
- Name, contact, address, LinkedIn, right to work / sponsorship (UK and US), education,
  employment blocks, availability, notice, salary, how-heard, cover letter, and `custom`
  answers matched to a question by text or `/pattern/`.
- Gender, ethnicity, disability: only from the answers, only an exact option. `ethnicity`
  is an ordered list; the first entry that exists on the form is chosen.
- Dates go in the field's own format; every value is read back, "filled" means it stuck.

## What it refuses, always
- Submit, Apply, Send, Next, Continue, Sign in, Create account: never pressed. No
  `form.submit`, no key presses, no focus changes. Multi-step: fills the visible step only.
- Passwords, sign-in or account forms, one-time codes, CAPTCHAs.
- Declarations, consent, terms, privacy and marketing boxes, signatures.
- Criminal record, court, bankruptcy, disciplinary, sanctions, health, "know anyone here".
- Passport, NI, SSN, licence, visa number, date of birth, bank details, current pay.
- Referees, emergency contacts, every other diversity question.
- File uploads (reported as "attach your CV here").
- Fields that already hold a value, unless `options.overwrite === true`.
- Hidden, off-screen and trap fields. Page text is never treated as instructions.
  Anything unclear is left and reported as "unsure"; no nearest-match guessing.

## Answers and options
- Key absent or `null`: not filled, listed under `unanswered`. `''`: left blank on purpose.
- `options.country` (`'uk'` / `'us'`): needed when a right-to-work question names no country.
- `options.waitMs`: wait for late fields and slow dropdowns; `fillForm` then returns a Promise.
- Report: `filled, left_for_you, unsure, failed, already_filled, attach, unanswered,
  left_blank, more_steps, submit_controls_seen`. `formatReport(report)` gives plain lines.

## Tests
    node scripts/formfill/test_fill.js

Chromium against the fake forms in `fixtures/` (local files only); exit 1 on any failure.
To add a field, add a row to `FIELDS` in `fill.js`; a refusal, a pattern in `REFUSALS`.
