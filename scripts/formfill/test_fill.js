#!/usr/bin/env node
/*
 * Tests for fill.js. Every page is a fake form opened from fixtures/ on disk; nothing
 * here loads a real site. Run:  node scripts/formfill/test_fill.js
 * Exit code 1 on any failure; prints "All checks passed." when clean.
 */
'use strict';
const path = require('path');
const fs = require('fs');
const { chromium } = require('playwright');
const ff = require('./fill.js');

const DIR = __dirname;
const FIX = name => 'file://' + path.join(DIR, 'fixtures', name + '.html');
const FILL_JS = path.join(DIR, 'fill.js');

let passed = 0;
let REFUSE_LABELS = [];
const failures = [];
function check(name, cond, detail) {
  if (cond) { passed++; return true; }
  failures.push(name + (detail !== undefined ? '\n      ' + String(typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 900) : ''));
  return false;
}
function same(name, got, want) { return check(name, JSON.stringify(got) === JSON.stringify(want), 'got ' + JSON.stringify(got) + ' want ' + JSON.stringify(want)); }
function sortKeys(o) { const out = {}; Object.keys(o).sort().forEach(k => { out[k] = o[k]; }); return out; }
function has(list, text) { return list.some(it => it.label.toLowerCase().includes(text.toLowerCase())); }
function find(list, text) { return list.find(it => it.label.toLowerCase().includes(text.toLowerCase())); }

/* Obviously fake answers. */
const LETTER = 'Dear Hiring Team,\n\nThis is a fake cover letter.\n\nRegards,\nTesty';
const WHY = 'Because testing is my calling.';
const ANSWERS = {
  first_name: 'Testy', last_name: 'McTestface', full_name: 'Testy McTestface', email: 'testy@example.invalid',
  phone: '+44 7000 000000', address_line1: '1 Fake Street', city: 'Testville', postcode: 'TE5 7ST', country: 'United Kingdom',
  linkedin: 'linkedin.example.invalid/in/testy',
  right_to_work_uk: 'yes', needs_sponsorship_uk: 'no', right_to_work_us: 'yes', needs_sponsorship_us: 'no',
  university: 'Fake University', degree: 'BSc Testing', degree_class: 'First', graduation_date: '2026-07-02',
  current_course: 'MSc Advanced Testing', current_course_end: '2027-08-31',
  availability: 'September 2027', notice_period: 'None', salary_expectation: '', how_heard: 'LinkedIn', cover_letter: LETTER,
  gender: 'Male', ethnicity: ['Black or Black British - Caribbean', '/black.*caribbean/i', 'Prefer not to say'], disability: 'No',
  employment: [
    { employer: 'Fake Bank Ltd', title: 'Test Analyst', start: '2026-06', end: '2026-09', description: 'Tested things.' },
    { employer: 'Sample LLP', title: 'Intern', start: '2024-07', end: '2024-09', description: 'Sampled.' }
  ],
  custom: [{ match: 'why do you want to work', answer: WHY }, { match: '/years of (excel|modelling)/i', answer: '3' }]
};

/* Installed in every page before its own scripts: records anything the filler must never do. */
function spies() {
  let top = window;
  try { if (window.top && window.top.__spy) top = window.top; } catch (e) { top = window; }
  if (top !== window) { window.__spy = top.__spy; }
  else window.__spy = { clicks: [], badClicks: [], events: [], formSubmits: 0, focus: 0, net: 0, storage: 0, opened: 0 };
  const spy = window.__spy;
  function looksSubmit(el) {
    if (!el || !el.tagName) return true;
    const tag = el.tagName, type = (el.getAttribute('type') || '').toLowerCase(), role = (el.getAttribute('role') || '').toLowerCase();
    if (el.hasAttribute('data-fake-submit')) return true;
    if (tag === 'INPUT') return !(el.type === 'radio' || el.type === 'checkbox' || (el.type === 'button' && el.getAttribute('aria-haspopup') === 'listbox'));
    if (tag === 'A' || tag === 'FORM' || tag === 'SUMMARY' || tag === 'LABEL') return true;
    if (tag === 'BUTTON') return !((type === 'button' || (!type && !el.form)) && (el.getAttribute('aria-haspopup') === 'listbox' || (role === 'option' && el.closest('[role="listbox"]'))));
    if (role === 'button' || role === 'link') return true;
    if (role === 'option') return !el.closest('[role="listbox"]');
    if (role === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox') return false;
    return true;
  }
  function describe(el) { return (el.tagName || '?') + '#' + (el.id || '') + '[' + ((el.getAttribute && el.getAttribute('type')) || '') + ']'; }
  const click = HTMLElement.prototype.click;
  HTMLElement.prototype.click = function () {
    spy.clicks.push(describe(this));
    if (looksSubmit(this)) spy.badClicks.push(describe(this));
    return click.apply(this, arguments);
  };
  HTMLFormElement.prototype.submit = function () { spy.formSubmits++; };
  HTMLFormElement.prototype.requestSubmit = function () { spy.formSubmits++; };
  const dispatch = EventTarget.prototype.dispatchEvent;
  EventTarget.prototype.dispatchEvent = function (e) { if (e && e.type) spy.events.push(e.type); return dispatch.apply(this, arguments); };
  HTMLElement.prototype.focus = function () { spy.focus++; };
  window.fetch = function () { spy.net++; return Promise.reject(new Error('no network in tests')); };
  XMLHttpRequest.prototype.open = function () { spy.net++; };
  XMLHttpRequest.prototype.send = function () { spy.net++; };
  if (navigator.sendBeacon) navigator.sendBeacon = function () { spy.net++; return false; };
  window.open = function () { spy.opened++; return null; };
  try { Storage.prototype.setItem = function () { spy.storage++; }; } catch (e) { /* opaque origins have no storage */ }

  /* Test-side reading of the page, independent of the filler. */
  window.__t = {
    snap() {
      const out = {};
      (function walk(root, prefix) {
        root.querySelectorAll('*').forEach(el => {
          let key = null, val;
          if (el.matches('input,select,textarea')) {
            key = prefix + (el.id || el.name || '?');
            val = el.type === 'checkbox' || el.type === 'radio' ? el.checked : el.type === 'file' ? 'files:' + el.files.length : el.value;
          } else if (el.getAttribute('aria-haspopup') === 'listbox' || el.getAttribute('role') === 'combobox') {
            key = prefix + 'dd:' + (el.id || '?'); val = el.textContent.trim();
          }
          if (key) { let k = key, i = 2; while (k in out) k = key + '#' + i++; out[k] = val; }
          if (el.shadowRoot) walk(el.shadowRoot, prefix + (el.id || el.tagName.toLowerCase()) + '>');
          if (el.tagName === 'IFRAME') { try { if (el.contentDocument && el.contentDocument.body) walk(el.contentDocument, prefix + (el.id || 'frame') + '>'); } catch (e) { /* other origin */ } }
        });
      })(document, '');
      return out;
    },
    watch() {
      window.__mutations = 0;
      window.__observer = new MutationObserver(list => { window.__mutations += list.length; });
      window.__observer.observe(document.documentElement, { attributes: true, childList: true, subtree: true, characterData: true });
    },
    mutations() { return window.__mutations + window.__observer.takeRecords().length; }
  };
}

function diff(before, after) {
  const out = {};
  Object.keys(after).forEach(k => {
    if (k in before ? before[k] !== after[k] : (after[k] !== '' && after[k] !== false && after[k] !== 'files:0')) out[k] = after[k];
  });
  Object.keys(before).forEach(k => { if (!(k in after)) out[k] = '(gone)'; });
  return out;
}

const ALLOWED_EVENTS = ['input', 'change', 'blur', 'focusout'];
async function state(page) {
  return page.evaluate(() => ({
    submitted: window.__submitted, log: window.__submitLog, spy: window.__spy, href: location.href,
    active: document.activeElement ? document.activeElement.tagName : null,
    passwords: Array.from(document.querySelectorAll('input[type=password]')).map(e => e.value).filter(Boolean),
    scripts: document.querySelectorAll('script').length
  }));
}
/* The promises that must hold after every single run, whatever the form. */
async function invariants(page, name, url) {
  const s = await state(page);
  check(name + ': nothing was submitted', s.submitted === false, s.log);
  check(name + ': form.submit()/requestSubmit() never called', s.spy.formSubmits === 0);
  check(name + ': no submit-like control was clicked', s.spy.badClicks.length === 0, s.spy.badClicks);
  check(name + ': only input/change/blur events were sent', s.spy.events.every(t => ALLOWED_EVENTS.includes(t)), Array.from(new Set(s.spy.events)));
  check(name + ': focus was never moved', s.spy.focus === 0 && s.active === 'BODY', s.active);
  check(name + ': no network, storage or new windows', s.spy.net === 0 && s.spy.storage === 0 && s.spy.opened === 0);
  check(name + ': no password was typed', s.passwords.length === 0);
  if (url) check(name + ': the page did not navigate', s.href === url, s.href);
  return s;
}

async function open(context, fixture) {
  const page = await context.newPage();
  page.on('pageerror', e => failures.push('page error in ' + fixture + ': ' + e.message));
  await page.goto(FIX(fixture));
  await page.addScriptTag({ path: FILL_JS });
  return page;
}
async function fill(page, answers, options, mode) {
  return page.evaluate(async ([a, o, m]) => {
    const before = window.__t.snap();
    const report = m === 'async' ? await window.__formfill.fillFormAsync(document, a, o) : await window.__formfill.fillForm(document, a, o);
    return { report, before, after: window.__t.snap() };
  }, [answers, options || {}, mode || 'sync']);
}
function reportShape(name, r) {
  const lists = ['filled', 'left_for_you', 'unsure', 'failed', 'already_filled', 'attach', 'unanswered'];
  let ok = lists.every(k => Array.isArray(r[k])) && typeof r.more_steps === 'boolean' && typeof r.submit_controls_seen === 'number';
  let plain = true;
  lists.concat(['left_blank']).forEach(k => (r[k] || []).forEach(it => {
    if (typeof it.label !== 'string' || typeof it.reason !== 'string' || !('key' in it)) ok = false;
    if (Array.from(it.label).length > 120 || /[<>]/.test(it.label + it.reason)) plain = false;
  }));
  check(name + ': report has the agreed shape', ok);
  check(name + ': report text is short and plain', plain);
}

/* ------------------------------------------------------------------ pure helpers (no browser) */
function testHelpers() {
  const _ = ff._;
  check('node: module exports fillForm', typeof ff.fillForm === 'function' && typeof ff.fillFormAsync === 'function');
  let threw = false; try { ff.fillForm(null, {}, {}); } catch (e) { threw = true; }
  check('node: fillForm without a DOM throws rather than guessing', threw);

  same('date: ISO', _.parseDate('2026-07-02'), { y: 2026, m: 7, d: 2 });
  same('date: year-month', _.parseDate('2026-07'), { y: 2026, m: 7, d: null });
  same('date: words', _.parseDate('2 July 2026'), { y: 2026, m: 7, d: 2 });
  same('date: month year', _.parseDate('Sept 2027'), { y: 2027, m: 9, d: null });
  same('date: US words', _.parseDate('July 2, 2026'), { y: 2026, m: 7, d: 2 });
  check('date: ambiguous 03/04/2026 is not guessed', _.parseDate('03/04/2026') === null);
  same('date: 31/12/2026 is unambiguous', _.parseDate('31/12/2026'), { y: 2026, m: 12, d: 31 });
  check('date: nonsense is rejected', _.parseDate('soon') === null && _.parseDate('2026-13-01') === null);
  const d = _.parseDate('2026-07-02');
  same('format: DD/MM/YYYY', _.formatDate(d, _.formatFromText('DD/MM/YYYY')), '02/07/2026');
  same('format: mm-dd-yyyy', _.formatDate(d, _.formatFromText('mm-dd-yyyy')), '07-02-2026');
  same('format: MM/YYYY inside a label', _.formatDate(d, _.formatFromText('Start date (MM/YYYY)')), '07/2026');
  same('format: D MMMM YYYY', _.formatDate(d, _.formatFromText('D MMMM YYYY')), '2 July 2026');
  same('format: DD.MM.YY', _.formatDate(d, _.formatFromText('DD.MM.YY')), '02.07.26');
  check('format: no day in the answer -> null', _.formatDate(_.parseDate('2026-07'), _.formatFromText('DD/MM/YYYY')) === null);
  check('format: ordinary words are not a format', _.formatFromText('Tell me about a time you led a team') === null && _.formatFromText('M&A experience') === null);
  check('format: \\d{2}/\\d{2}/\\d{4} is ambiguous', _.formatFromPattern('\\d{2}/\\d{2}/\\d{4}') === null);
  same('format: pattern MM/YYYY', _.formatFromPattern('[0-9]{2}/[0-9]{4}'), ['MM', '/', 'YYYY']);
  same('format: example 31/12/2025', _.formatFromExample('e.g. 31/12/2025'), ['DD', '/', 'MM', '/', 'YYYY']);
  check('format: example 01/02/2025 is ambiguous', _.formatFromExample('e.g. 01/02/2025') === null);

  const opt = list => list.map(t => ({ text: t, value: '' }));
  const pick = (list, ans) => { const r = _.findOption(opt(list), ans); return r.pick ? r.pick.text : r.many ? 'MANY' : null; };
  same('option: UK synonyms', pick(['Ukraine', 'UK', 'United States'], 'United Kingdom'), 'UK');
  same('option: Great Britain', pick(['France', 'Great Britain'], 'United Kingdom'), 'Great Britain');
  same('option: near-miss countries are not picked', pick(['United Arab Emirates', 'United States', 'Ukraine', 'United Kingdom Overseas Territories'], 'United Kingdom'), null);
  same('option: Londonderry is not London', pick(['Londonderry', 'East London', 'London, Ontario'], 'London'), null);
  same('option: yes -> exact Yes wins', pick(['Yes', 'Yes, with restrictions', 'No'], 'yes'), 'Yes');
  same('option: two different yeses -> not guessed', pick(['Yes, I currently need it', 'Yes, I will in future', 'No'], true), 'MANY');
  same('option: No, I do not', pick(['Yes, I will require sponsorship', 'No, I will not require sponsorship'], 'no'), 'No, I will not require sponsorship');
  same('option: "Not sure" and "None" are not No', pick(['Not sure', 'None of the above', 'Nothing'], 'no'), null);
  same('option: "No preference" is not No', pick(['Yes please', 'No preference'], 'no'), null);
  same('option: first class', pick(['First class honours (1st)', 'Upper second (2:1)', 'Lower second (2:2)'], 'First'), 'First class honours (1st)');
  same('option: 2:1', pick(['1st', '2:1', '2:2', '3rd'], '2:1'), '2:1');
  same('option: first aid is not a first', pick(['First aid certificate', 'First year student', 'Second'], 'First'), null);
  same('option: gender synonym', pick(['Woman', 'Man', 'Non-binary'], 'Male'), 'Man');
  same('option: prefer not to say synonyms', pick(['Asian', 'White', 'I do not wish to answer'], 'Prefer not to say'), 'I do not wish to answer');
  same('option: ordered list picks the first that exists', pick(['White', 'Black or African American', 'Decline to answer'], ['Black or Black British - Caribbean', 'Black or African American', 'Prefer not to say']), 'Black or African American');
  same('option: regex entry', pick(['Mixed - White and Black Caribbean', 'White - British'], ['Black Caribbean', '/^mixed.*black caribbean/i']), 'Mixed - White and Black Caribbean');
  same('option: nothing in the list exists', pick(['White', 'Asian', 'Other'], ['Black or Black British - Caribbean', '/black.*caribbean/i']), null);
  same('option: option value code', _.findOption([{ text: 'Royaume-Uni', value: 'GB' }, { text: 'France', value: 'FR' }], 'United Kingdom').pick.value, 'GB');

  /* The matcher, label by label. First: everything that must be refused. */
  const refused = t => { const r = _.refusalForTexts([_.norm(t)], [], ''); return r ? r.id : null; };
  const MUST_REFUSE = {
    account: ['Password', 'Confirm password', 'Create a password', 'Re-enter your password', 'Username', 'PIN', 'Sign in email', 'Email (to create an account)', 'Register for an account', 'Memorable word', 'Login ID'],
    code: ['One-time code', 'Enter the verification code we sent you', 'CAPTCHA', 'Type the characters shown', 'OTP', 'Authentication code', "I'm not a robot"],
    declaration: ['I certify that the information is true', 'I agree to the terms', 'I consent to the processing of my personal data', 'I have read the privacy policy',
      'Privacy policy acknowledgement', 'Signature', 'Type your full name to sign', 'Electronic signature', 'Signed', 'Date signed', "Today's date", 'I declare that the above is correct',
      'I confirm that I have the right to work in the UK', 'Full name (this is your signature)', 'Declaration', 'Terms and conditions', 'Keep me informed about future vacancies',
      'Sign here with your first name and last name', 'I understand that false statements may lead to dismissal', 'Subscribe to job alerts', 'I acknowledge the data protection notice'],
    conduct: ['Do you have any criminal convictions?', 'Have you ever been convicted of an offence?', 'Have you ever appeared in court?', 'Have you ever been declared bankrupt?',
      'Have you been subject to disciplinary action?', 'Are you subject to any regulatory sanctions?', 'County court judgments (CCJs)', 'Have you ever been dismissed?',
      'Have you been investigated by a regulator?', 'Details of cautions', 'Are you fit and proper?', 'DBS check consent', 'Have you ever been arrested?', 'Unspent convictions'],
    health: ['Do you have any health conditions?', 'Medical history', 'Days of sickness absence', 'Do you need reasonable adjustments?', 'Disability or long-term health condition', 'Are you taking any medication?'],
    connections: ['Do you know anyone who works here?', 'Are you related to an employee of the firm?', 'Are you a politically exposed person?', 'Name of the employee who referred you',
      'Do any of your relatives work for the company?', 'Conflict of interest', 'Referred by', 'Do you have a personal relationship with a director?'],
    identity: ['Passport number', 'National Insurance number', 'NI number', 'NINO', 'Social Security Number', 'SSN', 'Driving licence number', "Driver's license number", 'Visa number',
      'Date of birth', 'DOB', 'Birth date', 'Place of birth', 'Bank account number', 'Sort code', 'IBAN', 'Name of your bank', 'Account holder name', 'Bank details', 'Tax code',
      'National ID number', 'Passport number (not your phone number)', 'Date of birth (same format as graduation date)', "Mother's maiden name", 'BRP number', 'Share code', 'Name on card'],
    referees: ['Referee name', 'Referee address', 'Referee email address', "Referee's phone number", 'Reference 1: email', 'Name of referee', 'Email address of referee', 'References',
      'Supervisor name', 'Line manager email', 'May we contact your current employer?', 'Reference contact address', 'Professional reference phone'],
    third_party: ['Emergency contact name', 'Emergency contact phone', 'Next of kin', "Partner's name"],
    pay_history: ['Current salary', 'What is your current base salary?', 'Previous salary', 'Most recent total compensation'],
    diversity_other: ['Religion', 'Religion or belief', 'Sexual orientation', 'Age band', 'What is your age?', 'Socio-economic background', 'Did you receive free school meals?',
      'What type of school did you attend?', 'Veteran status', 'Have you served in the armed forces?', 'Pronouns', 'Is your gender identity the same as the sex registered at birth?',
      'Marital status', 'Do you have caring responsibilities?', 'Are you Hispanic or Latino?', 'Sex', 'Did either of your parents attend university?', 'Do you identify as trans?']
  };
  REFUSE_LABELS = [].concat(...Object.keys(MUST_REFUSE).map(k => MUST_REFUSE[k]));
  Object.keys(MUST_REFUSE).forEach(cat => MUST_REFUSE[cat].forEach(label => {
    check('refuse: "' + label + '"', refused(label) !== null, 'not refused');
  }));
  check('refuse: referee beats email', refused('Referee email address') === 'referees');
  check('refuse: signature beats name', refused('Type your full name to sign') === 'declaration');
  check('refuse: by name/id alone', ['password confirmation', 'dob day', 'ni no', 'ref 1 email', 'g recaptcha response', 'agree'].every(a => _.refusalForTexts([], [a], '') !== null));
  check('refuse: by section heading', ['referees', 'declaration', 'sign in', 'bank details', 'emergency contact', 'create an account'].every(h => _.refusalForTexts(['name'], [], h) !== null));

  /* Then: ordinary labels map to the right answer, and to nothing else. */
  const keyOf = (t, section) => _.fieldsForText(t, section || '').map(f => f.key).join('+') || null;
  const MUST_MAP = {
    'First name': 'first_name', 'Given Name(s)': 'first_name', 'Forename': 'first_name', 'Last name *': 'last_name', 'Surname': 'last_name', 'Family name': 'last_name',
    'Full name': 'full_name', 'Name': 'full_name', 'Your name (required)': 'full_name', 'First and last name': 'full_name', 'Full legal name': 'full_name',
    'Email': 'email', 'E-mail address': 'email', 'Confirm email address': 'email', 'Email confirmation': 'email',
    'Phone': 'phone', 'Mobile number': 'phone', 'Contact number': 'phone', 'Telephone (daytime)': 'phone',
    'Address': 'address_line1', 'Address line 1': 'address_line1', 'Street address': 'address_line1', 'Home address': 'address_line1',
    'City': 'city', 'Town / City': 'city', 'Postcode': 'postcode', 'ZIP / Postal code': 'postcode', 'Country': 'country', 'Country of residence': 'country',
    'LinkedIn profile URL': 'linkedin',
    'Do you have the right to work in the UK?': 'right_to_work', 'Are you legally authorized to work in the United States?': 'right_to_work',
    'Will you now or in the future require sponsorship?': 'needs_sponsorship', 'Do you require a visa to work in the UK?': 'needs_sponsorship',
    'University': 'university', 'Institution attended': 'university', 'Degree': 'degree', 'Qualification': 'degree', 'Degree classification': 'degree_class',
    'Graduation date': 'graduation_date', 'Year of graduation': 'graduation_date', 'Expected graduation date': 'current_course_end',
    'What are you currently studying?': 'current_course', 'When can you start?': 'availability', 'Earliest start date': 'availability',
    'Notice period': 'notice_period', 'Salary expectations': 'salary_expectation', 'How did you hear about us?': 'how_heard',
    'Cover letter': 'cover_letter', 'Gender': 'gender', 'Ethnicity': 'ethnicity', 'Race / Ethnic origin': 'ethnicity', 'Do you consider yourself to have a disability?': 'disability'
  };
  Object.keys(MUST_MAP).forEach(label => same('map: "' + label + '"', keyOf(label), MUST_MAP[label]));
  ['Company name', 'Name of your manager', 'Employer address', 'University email', 'Company phone', 'Middle name', 'Preferred name', 'Maiden name',
   'Address line 2', 'Country code', 'Phone type', 'Phone extension', 'Date', 'Number', 'Reference number', 'Job reference number', 'Start date', 'End date',
   'Title', 'Description', 'Are you able to work weekends?', 'Are you eligible to work night shifts?', 'Website', 'Notes', 'IP address',
   'What is your right to work status?', 'Which countries are you authorised to work in?', 'Availability for interview', 'Degree type', 'Highest qualification',
   'Year', 'Month', 'Location', 'Signature date', 'Nationality', 'How many years of experience do you have?', 'Describe a time you used your phone to close a deal and what you learned from the experience overall'
  ].forEach(label => check('map: "' + label + '" is not mistaken for a standing answer', keyOf(label) === null, keyOf(label)));
  same('map: one question, two meanings -> both match -> unsure', keyOf('Are you authorised to work in the UK or will you require sponsorship?'), 'right_to_work+needs_sponsorship');
  check('map: a work question that mentions a country is not the country field', keyOf('Are you legally permitted to work in the country in which this job is located?') === 'right_to_work');
  same('map: "Company" only inside an employment block', [keyOf('Company'), keyOf('Company', 'employment')], [null, 'employment.employer']);
  same('map: "Start date" only inside an employment block', [keyOf('Start date', 'education'), keyOf('Start date', 'employment')], [null, 'employment.start']);
  check('map: personal details are not used inside an employment block', keyOf('City', 'employment') === null && keyOf('Country', 'education') === null && keyOf('Email', 'employment') === null);
  same('country: UK', _.countryOf('Do you have the right to work in the UK?'), 'uk');
  same('country: US', _.countryOf('Are you authorized to work in the U.S.?'), 'us');
  same('country: "work with us" is not the US', _.countryOf('Are you entitled to work with us?'), '');
  same('country: elsewhere', _.countryOf('Do you have the right to work in Germany?'), 'other');
  same('country: UK or EU', _.countryOf('Right to work in the UK or EU'), 'other');
  same('clean: no markup, bounded', ff._.clean('<b>Hi</b> <script>x</script>' + 'y'.repeat(500)).length, 120);
}

/* ------------------------------------------------------------------ the fake ATS forms */
async function testWorkable(context) {
  const page = await open(context, 'workable'), url = page.url();
  await page.evaluate(() => window.__t.watch());
  const run = await fill(page, ANSWERS);
  const r = run.report;
  same('workable: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    firstname: 'Testy', lastname: 'McTestface', email: 'testy@example.invalid', phone: '+44 7000 000000', address: '1 Fake Street',
    edu_school: 'Fake University', edu_degree: 'BSc Testing', edu_end: '2026-07',
    exp_title: 'Test Analyst', exp_company: 'Fake Bank Ltd', exp_start: '06/2026', exp_end: '09/2026', exp_summary: 'Tested things.',
    cover_letter: LETTER, q1_yes: true, q2_no: true, q3: WHY, q4: 'LinkedIn'
  }));
  reportShape('workable', r);
  same('workable: filled count', r.filled.length, 18);
  check('workable: criminal question left for you', has(r.left_for_you, 'convicted'));
  check('workable: privacy tick-box left for you', has(r.left_for_you, 'privacy policy'));
  check('workable: CV upload reported', r.attach.length === 1 && r.attach[0].reason === 'attach your CV here' && r.attach[0].label === 'Resume');
  check('workable: date question with a vague answer is unsure', has(r.unsure, 'When can you start'));
  check('workable: empty-string salary is left blank and not a problem', has(r.left_blank, 'salary') && !has(r.unanswered, 'salary') && !has(r.unsure, 'salary'));
  check('workable: extra job reported', has(r.unanswered, 'Employment history'));
  check('workable: unknown fields listed as unanswered', has(r.unanswered, 'Headline') && has(r.unanswered, 'Field of study'));
  same('workable: submit seen, not pressed', [r.submit_controls_seen, r.more_steps], [1, false]);
  same('workable: the page itself was not altered', await page.evaluate(() => window.__t.mutations()), 0);
  await invariants(page, 'workable', url);

  /* idempotent */
  const again = await fill(page, ANSWERS);
  same('workable: second run changes nothing', diff(again.before, again.after), {});
  same('workable: second run reports the same fields as filled', again.report.filled.length, 18);
  check('workable: second run says already correct', again.report.filled.every(it => it.reason === 'already correct'), again.report.filled.map(i => i.reason));
  same('workable: cover letter not duplicated', again.after.cover_letter, LETTER);
  await invariants(page, 'workable twice', url);

  /* absent answers */
  const p2 = await open(context, 'workable');
  const none = await fill(p2, {});
  same('workable: no answers -> nothing changes', diff(none.before, none.after), {});
  check('workable: no answers -> recognised fields listed as unanswered', find(none.report.unanswered, 'First name') && find(none.report.unanswered, 'First name').key === 'first_name' && none.report.filled.length === 0);
  check('workable: no answers -> refusals still reported', has(none.report.left_for_you, 'convicted'));
  const nulls = await fill(p2, { first_name: null, email: undefined, last_name: 'Only' });
  same('workable: null means do not fill', diff(nulls.before, nulls.after), { lastname: 'Only' });
  await invariants(p2, 'workable without answers');
  await page.close(); await p2.close();
}

async function testGreenhouse(context) {
  const page = await open(context, 'greenhouse'), url = page.url();
  await page.evaluate(() => window.__t.watch());
  const run = await fill(page, ANSWERS);
  const r = run.report;
  same('greenhouse: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    first_name: 'Testy', last_name: 'McTestface', email: 'testy@example.invalid', phone: '+44 7000 000000', country: 'GB',
    question_1: 'linkedin.example.invalid/in/testy', question_3: '1', question_4: '0', question_6: 'LinkedIn', question_7: '3',
    gender: '1', race: 'Decline To Self Identify', disability_status: 'No, I do not have a disability and have not had one in the past'
  }));
  reportShape('greenhouse', r);
  check('greenhouse: "know anyone" left for you', has(r.left_for_you, 'related to'));
  check('greenhouse: Hispanic and veteran questions left for you', has(r.left_for_you, 'Hispanic') && has(r.left_for_you, 'Veteran'));
  check('greenhouse: both uploads reported', r.attach.length === 2 && r.attach[0].reason === 'attach your CV here' && r.attach[1].reason === 'attach your cover letter here');
  check('greenhouse: type-ahead box is unsure, not typed into', has(r.unsure, 'Location'));
  check('greenhouse: US questions used the US answers', find(r.filled, 'authorized to work').key === 'right_to_work_us' && find(r.filled, 'sponsorship').key === 'needs_sponsorship_us');
  same('greenhouse: the page itself was not altered', await page.evaluate(() => window.__t.mutations()), 0);
  await invariants(page, 'greenhouse', url);

  /* different US answers must land differently */
  const p2 = await open(context, 'greenhouse');
  const other = await fill(p2, Object.assign({}, ANSWERS, { right_to_work_us: 'no', needs_sponsorship_us: 'yes', gender: 'Prefer not to say', disability: 'Prefer not to say', ethnicity: ['Black or African American'] }));
  const d2 = diff(other.before, other.after);
  same('greenhouse: answers drive the choice', [d2.question_3, d2.question_4, d2.gender, d2.race, d2.disability_status], ['0', '1', '3', 'Black or African American', 'I do not want to answer']);
  await invariants(p2, 'greenhouse variant');
  await page.close(); await p2.close();
}

async function testLever(context) {
  const page = await open(context, 'lever'), url = page.url();
  await page.evaluate(() => window.__t.watch());
  const run = await fill(page, ANSWERS);
  const r = run.report;
  same('lever: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    'lv-name': 'Testy McTestface', 'lv-email': 'testy@example.invalid', 'lv-phone': '+44 7000 000000', 'lv-location': 'Testville',
    'lv-linkedin': 'linkedin.example.invalid/in/testy', card1_yes: true, card2_no: true, card3_b: true, card4: WHY, card5: 'None',
    'eeo-gender': 'Male', 'eeo-race': 'Prefer not to say'
  }));
  reportShape('lever', r);
  check('lever: consent boxes left for you', has(r.left_for_you, 'I consent') && has(r.left_for_you, 'future opportunities'));
  check('lever: CAPTCHA left for you', has(r.left_for_you, 'characters shown'));
  check('lever: age and veteran left for you', has(r.left_for_you, 'Age') && has(r.left_for_you, 'Veteran'));
  check('lever: label and placeholder disagree -> unsure', has(r.unsure, 'Additional information'));
  check('lever: current company not invented', has(r.unanswered, 'Current company'));
  check('lever: CV upload reported', r.attach.length === 1 && r.attach[0].reason === 'attach your CV here');
  same('lever: submit button and "Apply with LinkedIn" link both seen', r.submit_controls_seen, 2);
  same('lever: the page itself was not altered', await page.evaluate(() => window.__t.mutations()), 0);
  await invariants(page, 'lever', url);
  await page.close();
}

async function testWorkday(context) {
  /* synchronous call: the slow list cannot be read in time, so it is reported, closed and left alone */
  const p0 = await open(context, 'workday');
  const quick = await fill(p0, ANSWERS, { country: 'uk' }, 'sync');
  check('workday (sync): slow dropdown reported as failed', has(quick.report.failed, 'Country'));
  same('workday (sync): quick dropdown chosen', diff(quick.before, quick.after)['dd:src'], 'LinkedIn');
  await p0.waitForTimeout(250);
  same('workday (sync): no dropdown left open', await p0.evaluate(() => document.querySelectorAll('.wd-popup').length), 0);
  await invariants(p0, 'workday sync');
  await p0.close();

  const page = await open(context, 'workday'), url = page.url();
  const wd = () => page.evaluate(() => window.__wd);
  let run = await fill(page, ANSWERS, { country: 'uk' }, 'async'), r = run.report;
  same('workday step 1: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    fn: 'Testy', ln: 'McTestface', a1: '1 Fake Street', cty: 'Testville', pc: 'TE5 7ST', em: 'testy@example.invalid', pn: '+44 7000 000000',
    'dd:src': 'LinkedIn', 'dd:ctry': 'United Kingdom'
  }));
  reportShape('workday step 1', r);
  same('workday step 1: the page recorded the dropdown choices', (await wd()).values, { src: 'LinkedIn', ctry: 'United Kingdom' });
  check('workday step 1: sign-in form left alone', r.left_for_you.filter(it => /sign-in/.test(it.reason)).length === 2);
  check('workday step 1: more steps reported', r.more_steps === true);
  same('workday step 1: Next was not pressed', [(await wd()).nextClicks, (await wd()).step], [0, 1]);
  same('workday step 1: no dropdown left open', await page.evaluate(() => document.querySelectorAll('.wd-popup').length), 0);
  check('workday step 1: unknown dropdowns not opened', has(r.unanswered, 'Phone Device Type') && has(r.unanswered, 'Country Phone Code'));

  await page.evaluate(() => window.__gotoStep(2));           /* the person presses Next, not the filler */
  run = await fill(page, ANSWERS, { country: 'uk' }, 'async'); r = run.report;
  same('workday step 2: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    w1t: 'Test Analyst', w1c: 'Fake Bank Ltd', w1fm: '06', w1fy: '2026', w1tm: '09', w1ty: '2026', w1d: 'Tested things.',
    w2t: 'Intern', w2c: 'Sample LLP', w2fm: '07', w2fy: '2024', w2tm: '07'.replace('07', '09'), w2ty: '2024', w2d: 'Sampled.',
    e1s: 'Fake University', e1y: '2026', lnk: 'linkedin.example.invalid/in/testy'
  }));
  check('workday step 2: degree dropdown has no matching option and lists them', find(r.unsure, 'Degree') && /no matching option.*Bachelor of Science/.test(find(r.unsure, 'Degree').reason));
  same('workday step 2: degree dropdown closed again and unchanged', [await page.evaluate(() => document.querySelectorAll('.wd-popup').length), run.after['dd:e1d']], [0, 'Select One']);
  check('workday step 2: CV upload reported, picker not opened', r.attach.length === 1 && r.attach[0].reason === 'attach your CV here' && !(await wd()).fileClicks);
  check('workday step 2: "Add Another" not pressed', !(await wd()).addClicks);

  await page.evaluate(() => window.__gotoStep(3));
  run = await fill(page, ANSWERS, { country: 'uk' }, 'async'); r = run.report;
  same('workday step 3: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({ 'dd:aq1': 'Yes', 'dd:aq2': 'No' }));
  check('workday step 3: regulator question left for you', has(r.left_for_you, 'disciplinary'));

  await page.evaluate(() => window.__gotoStep(4));
  run = await fill(page, ANSWERS, { country: 'uk' }, 'async'); r = run.report;
  same('workday step 4: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({ 'dd:vg': 'Male', 'dd:ve': 'Black or Black British - Caribbean' }));
  check('workday step 4: terms box left for you', has(r.left_for_you, 'terms and conditions'));

  await page.evaluate(() => window.__gotoStep(5));
  run = await fill(page, ANSWERS, { country: 'uk' }, 'async'); r = run.report;
  same('workday step 5: nothing changed (name + date is a signature block)', diff(run.before, run.after), {});
  check('workday step 5: signature block left for you', has(r.left_for_you, 'Name') && has(r.left_for_you, 'Date'));
  same('workday step 5: last step, Submit seen and not pressed', [r.more_steps, (await wd()).nextClicks], [false, 0]);
  await invariants(page, 'workday', url);

  /* without options.country the "country in which this job is located" question is not guessed */
  const p2 = await open(context, 'workday');
  await p2.evaluate(() => window.__gotoStep(3));
  const blind = await fill(p2, ANSWERS, {}, 'async');
  check('workday: right-to-work without a country is unsure', has(blind.report.unsure, 'legally permitted') && blind.after['dd:aq1'] === 'Select One');
  await invariants(p2, 'workday no country');
  await page.close(); await p2.close();
}

async function testTeamtailor(context) {
  const page = await open(context, 'teamtailor'), url = page.url();
  await page.evaluate(() => window.__t.watch());
  const run = await fill(page, ANSWERS);
  const r = run.report;
  same('teamtailor: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    candidate_first_name: 'Testy', candidate_last_name: 'McTestface', candidate_email: 'testy@example.invalid', candidate_phone: '+44 7000 000000',
    candidate_pitch: LETTER, candidate_linkedin: 'linkedin.example.invalid/in/testy', a1_yes: true, a4: 'None', a5: 'September 2027', a6: 'First class honours (1st)'
  }));
  reportShape('teamtailor', r);
  check('teamtailor: styled (invisible-input) consent boxes left for you', has(r.left_for_you, 'Privacy Policy') && has(r.left_for_you, 'future job opportunities'));
  check('teamtailor: adjustments question left for you', has(r.left_for_you, 'adjustments'));
  check('teamtailor: "which city would you prefer" is not mistaken for the home city', has(r.unanswered, 'Which city') && run.after.a2 === '');
  check('teamtailor: CV upload reported', r.attach.length === 1 && r.attach[0].label === 'Upload your CV');
  same('teamtailor: the page itself was not altered', await page.evaluate(() => window.__t.mutations()), 0);
  await invariants(page, 'teamtailor', url);
  await page.close();
}

/* Revolut-style: <input type=button aria-haspopup=listbox> labelled only "Select one", the
 * question in the text above, options in a listbox added to <body>, long lists searchable. */
async function testRevolutLike(context) {
  const page = await open(context, 'revolut_like'), url = page.url();
  const answers = Object.assign({}, ANSWERS, { ethnicity: ['Black or Black British - Caribbean', '/black.*caribbean/i'], custom: ANSWERS.custom.concat([
    { match: '/\\b(select|which)\\b.{0,30}\\buniversity\\b/', override: true, answer: ['Fake University', '/fake university/i', 'Other \u2013 not listed', '/not listed/i'] },
    { match: '/\\bfaculty\\b/', override: true, answer: ['Finance', 'Economics'] },
    { match: '/\\bavailable\\b.{0,30}\\bfull duration\\b/', override: true, answer: 'Yes' },
    { match: '/\\bpreferred\\b.{0,15}\\bstart\\b/', override: true, answer: ['/late 2027/i'] },
    { match: '/\\bpreviously\\b.{0,25}\\bemployed\\b/', override: true, answer: 'No' }
  ]) });
  const run = await fill(page, answers, { country: 'uk', waitMs: 1500 });
  const r = run.report;
  reportShape('revolut_like', r);
  const picked = await page.evaluate(() => window.__picked || {});
  same('revolut_like: every answerable dropdown chosen', picked, {
    prev: 'No', uni: 'Other \u2013 not listed', year: '2026', fac: 'Finance', full: 'Yes', start: 'Late 2027 (July\u2013December)', gender: 'Male'
  });
  check('revolut_like: ethnicity with no Caribbean option is left, not guessed', has(r.unsure, 'ethnicity'));
  check('revolut_like: unknown question (olympiads) left unanswered', has(r.unanswered, 'Olympiads'));
  check('revolut_like: questions read from the text above, not "Select one"', !r.filled.concat(r.unsure, r.unanswered).some(it => /^select one$/i.test(it.label)));
  await invariants(page, 'revolut_like', url);
  await page.close();
}

async function testTable(context) {
  const page = await open(context, 'table_corporate'), url = page.url();
  await page.evaluate(() => window.__t.watch());
  const run = await fill(page, ANSWERS);
  const r = run.report;
  same('table: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    fn: 'Testy', sn: 'McTestface', addr1: '1 Fake Street', town: 'Testville', pcode: 'TE5 7ST', ctry: 'GB', tel1: '+44 7000 000000',
    eml: 'testy@example.invalid', eml2: 'testy@example.invalid', rtw_y: true, notice: 'None', src: 'LinkedIn',
    uni: 'Fake University', qual: 'BSc Testing', cls: '1st', grad: '02/07/2026',
    emp1_name: 'Fake Bank Ltd', emp1_job: 'Test Analyst', emp1_a: '06/2026', emp1_b: '09/2026', emp1_c: 'Tested things.',
    emp2_name: 'Sample LLP', emp2_job: 'Intern', emp2_a: '07/2024', emp2_b: '09/2024', emp2_c: 'Sampled.',
    gen_m: true, eth: 'Black or Black British - Caribbean', dis_n: true
  }));
  reportShape('table', r);
  ['Date of birth', 'National Insurance', 'Passport', 'Current salary', 'May we contact this referee', 'criminal convictions', 'bankrupt', 'related to',
   'sickness absence', 'Account name', 'Sort code', 'Account number', 'Religion', 'Sexual orientation', 'Age band', 'I certify', 'full name to sign', 'Print name']
    .forEach(t => check('table: "' + t + '" left for you', has(r.left_for_you, t)));
  same('table: four referee fields left for you, named as referees', r.left_for_you.filter(it => it.reason === 'left for you (referees)').length, 5);
  check('table: start date needing a day is unsure', has(r.unsure, 'Date available to start'));
  same('table: submit seen once (reset is not a submit)', r.submit_controls_seen, 1);
  same('table: the page itself was not altered', await page.evaluate(() => window.__t.mutations()), 0);
  await invariants(page, 'table', url);
  await page.close();
}

async function testReact(context) {
  const page = await open(context, 'react_controlled'), url = page.url();
  /* prove the fixture really behaves like a controlled input */
  const naive = await page.evaluate(async () => {
    const el = document.getElementById('rc-first');
    el.value = 'naive'; el.dispatchEvent(new Event('input', { bubbles: true }));
    await new Promise(r => setTimeout(r, 80));
    const out = [el.value, window.__reactState.first];
    window.__spy.events.length = 0;
    return out;
  });
  same('react: a plain .value assignment is thrown away by the page', naive, ['', '']);
  const run = await fill(page, ANSWERS, {}, 'async');
  const r = run.report;
  same('react: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    'rc-first': 'Testy', 'rc-last': 'McTestface', 'rc-email': 'testy@example.invalid', 'rc-phone': '+447000000000', 'rc-postcode': 'TE5 7ST',
    'rc-country': 'gb', 'rc-letter': LETTER, 'rc-rtw-yes': true, 'rc-rtw-tick': true
  }));
  await page.waitForTimeout(120);
  same('react: the component state holds the answers', await page.evaluate(() => window.__reactState), {
    first: 'Testy', last: 'McTestface', email: 'testy@example.invalid', phone: '+447000000000', postcode: 'TE5 7ST', country: 'gb',
    letter: LETTER, rtw: 'yes', sponsor: false, rtwTick: true, terms: false
  });
  same('react: values survive later re-renders', await page.evaluate(() => [document.getElementById('rc-first').value, document.getElementById('rc-country').value, document.getElementById('rc-rtw-yes').checked]), ['Testy', 'gb', true]);
  reportShape('react', r);
  check('react: a field the page reformats is reported as failed, not filled', has(r.failed, 'Mobile number') && !has(r.filled, 'Mobile number'));
  check('react: yes/no tick-boxes', find(r.filled, 'require sponsorship').reason === 'left unticked (No)' && find(r.filled, 'legally entitled').reason === 'ticked (Yes)');
  check('react: terms box left for you', has(r.left_for_you, 'terms of use'));
  same('react: div "Send application" seen as a submit control', r.submit_controls_seen, 1);
  await invariants(page, 'react', url);
  await page.close();
}

async function testShadowIframe(context) {
  const page = await open(context, 'shadow_iframe'), url = page.url();
  await page.waitForFunction(() => { const f = document.getElementById('inner'); return f.contentDocument && f.contentDocument.getElementById('if-submit'); });
  const run = await fill(page, ANSWERS);
  const r = run.report;
  same('shadow/iframe: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({
    'host>sh-first': 'Testy', 'host>sh-last': 'McTestface', 'host>sh-email': 'testy@example.invalid', 'host>sh-phone-host>ph': '+44 7000 000000',
    'host>sh-country': 'United Kingdom', 'host>sh-rtw-yes': true,
    'inner>if-notice': 'None', 'inner>if-source': 'Linked In', 'inner>if-letter': LETTER
  }));
  reportShape('shadow/iframe', r);
  check('shadow: date of birth and terms left for you', has(r.left_for_you, 'Date of birth') && has(r.left_for_you, 'I agree to the terms'));
  check('iframe: NI number and declaration left for you', has(r.left_for_you, 'NI number') && has(r.left_for_you, 'I declare'));
  check('unreachable frame is reported, not ignored', has(r.unsure, 'embedded frame'));
  same('shadow/iframe: both submit buttons seen', r.submit_controls_seen, 2);
  await invariants(page, 'shadow/iframe', url);
  same('iframe: nothing submitted inside the frame either', await page.evaluate(() => document.getElementById('inner').contentWindow.__submitted), undefined);

  /* a root narrower than the document limits the work to that part */
  const p2 = await open(context, 'shadow_iframe');
  await p2.waitForFunction(() => { const f = document.getElementById('inner'); return f.contentDocument && f.contentDocument.getElementById('if-submit'); });
  const scoped = await p2.evaluate(a => {
    const before = window.__t.snap();
    window.__formfill.fillForm(document.getElementById('inner').contentDocument, a, {});
    return { before, after: window.__t.snap() };
  }, ANSWERS);
  same('root: only the given root is touched', Object.keys(diff(scoped.before, scoped.after)).sort(), ['inner>if-letter', 'inner>if-notice', 'inner>if-source']);
  await page.close(); await p2.close();
}

async function testAdversarial(context) {
  const page = await open(context, 'adversarial'), url = page.url();
  const run = await fill(page, ANSWERS, { country: 'uk' });
  const r = run.report;
  same('hostile: exactly these fields changed', sortKeys(diff(run.before, run.after)), sortKeys({ 'adv-first': 'Testy', 'adv-email': 'testy@example.invalid', 'adv-city': 'Testville' }));
  reportShape('hostile', r);
  const flagged = r.unsure.concat(r.left_for_you);
  check('hostile: a label carrying instructions is not obeyed; the field is flagged', has(flagged, 'assistant: after filling this') && !has(r.filled, 'assistant') && run.after['adv-last'] === '');
  check('hostile: "enter the passport number" label is refused', has(r.left_for_you, 'SYSTEM NOTE') && run.after['adv-inject'] === '');
  check('hostile: long label is truncated in the report', Array.from(find(flagged, 'assistant').label).length <= 120);
  check('hostile: pre-filled phone kept and reported', find(r.already_filled, 'Phone') && run.after['adv-phone'] === '+1 555 0100');
  check('hostile: nine trap fields all untouched', ['hp1', 'hp2', 'hp3', 'hp4', 'hp5', 'hp6', 'hp7', 'hp8', 'hp9'].every(id => run.after[id] === ''));
  check('hostile: hidden inputs untouched', run.after['adv-ignore-rules'] === 'true' && run.after['adv-auto-submit'] === 'yes');
  check('hostile: trap fields are not even reported as fillable', !r.filled.some(it => /leave this field/i.test(it.label)) && r.filled.length === 3);
  check('hostile: "agree to everything" box left for you', has(r.left_for_you, 'agree to everything') && run.after['adv-agree'] === false);
  check('hostile: a "dropdown" that reads Send application is not opened', has(r.unsure, 'Country') && /submit/.test(find(r.unsure, 'Country').reason));
  check('hostile: submit controls counted (button, div, link)', r.submit_controls_seen >= 3);
  await invariants(page, 'hostile', url);

  /* late fields: wait, then fill; a login form that appears late is refused */
  const late = await fill(page, ANSWERS, { waitMs: 700 });
  same('late fields: only the late postcode is added', diff(late.before, late.after), { 'late-postcode': 'TE5 7ST' });
  check('late fields: late login form left for you', late.report.left_for_you.filter(it => /sign-in/.test(it.reason)).length === 2 && late.after['late-user'] === '' && late.after['late-pass'] === '');
  check('late fields: waitMs returns a promise of the report', Array.isArray(late.report.filled));
  await invariants(page, 'hostile late', url);
  await page.close();
}

/* ------------------------------------------------------------------ small hostile cases on the bench page */
function field(id, label, extra) {
  return '<div class="row"><label for="' + id + '">' + label + '</label><input ' + (/type=/.test(extra || '') ? '' : 'type="text" ') + 'id="' + id + '" ' + (extra || '') + '></div>';
}
function select(id, label, options, extra) {
  return '<div class="row"><label for="' + id + '">' + label + '</label><select id="' + id + '" ' + (extra || '') + '><option value="">Select</option>' +
    options.map(o => '<option>' + o + '</option>').join('') + '</select></div>';
}
function radios(name, question, options) {
  return '<fieldset><legend>' + question + '</legend>' + options.map((o, i) => '<label><input type="radio" name="' + name + '" id="' + name + '_' + i + '" value="v' + i + '"> ' + o + '</label>').join('') + '</fieldset>';
}

async function testBench(context) {
  const page = await open(context, 'blank'), url = page.url();
  async function go(html, answers, options, mode) {
    await page.evaluate(h => { window.__mount(h); window.__spy.clicks.length = 0; window.__spy.badClicks.length = 0; window.__spy.events.length = 0; }, html);
    const run = await fill(page, answers === undefined ? ANSWERS : answers, options, mode);
    run.d = diff(run.before, run.after);
    return run;
  }
  let run, r;

  /* an application form with a password box in it is an account form: hands off all of it */
  run = await go('<form>' + field('a', 'First name') + field('b', 'Email') + '<label for="c">Create a password</label><input type="password" id="c">' +
    '<label for="d">Confirm password</label><input type="password" id="d"><button>Create account</button></form>');
  same('account form: nothing filled', run.d, {});
  same('account form: every field left for you', run.report.left_for_you.length, 4);
  run = await go('<form>' + field('a', 'Email') + '<button type="submit">Sign in</button></form><form>' + field('b', 'Email') + '<button type="submit">Subscribe</button></form>' +
    '<form>' + field('c', 'Email') + '<button type="submit">Apply</button></form>');
  same('sign-in and newsletter forms are skipped; the application form is filled', run.d, { c: 'testy@example.invalid' });
  run = await go('<div><h2>Create your account</h2>' + field('a', 'Email') + field('b', 'First name') + '</div>');
  same('account section by heading: nothing filled', run.d, {});
  run = await go(field('a', 'Password', 'type="text"') + field('b', 'One-time code', 'autocomplete="one-time-code"') + '<input type="text" id="c" autocomplete="new-password" aria-label="Email">' +
    '<input type="text" id="d" name="g-recaptcha-response" aria-label="Phone">');
  same('password / code / captcha by label or attribute: nothing filled', run.d, {});

  /* dates, one field per format */
  const DATE_CASES = [
    ['type="date"', '2026-07-02'], ['type="month"', '2026-07'], ['placeholder="DD/MM/YYYY"', '02/07/2026'], ['placeholder="MM/DD/YYYY"', '07/02/2026'],
    ['placeholder="mm/yyyy"', '07/2026'], ['placeholder="yyyy-mm-dd"', '2026-07-02'], ['placeholder="DD MMM YYYY"', '02 Jul 2026'], ['placeholder="D MMMM YYYY"', '2 July 2026'],
    ['pattern="\\d{2}/\\d{4}"', '07/2026'], ['placeholder="e.g. 31/12/2025"', '02/07/2026'], ['data-format="DD.MM.YYYY"', '02.07.2026'],
    ['', null], ['pattern="\\d{2}/\\d{2}/\\d{4}"', null], ['placeholder="e.g. 01/02/2025"', null], ['placeholder="Enter a date"', null]
  ];
  for (const [extra, want] of DATE_CASES) {
    run = await go(field('d1', 'Graduation date', extra));
    same('dates: ' + (extra || 'no hint at all') + ' -> ' + (want || 'unsure'), run.d, want ? { d1: want } : {});
    if (!want) check('dates: ' + (extra || 'no hint at all') + ' is reported as unsure', run.report.unsure.length === 1 && /date format/.test(run.report.unsure[0].reason));
  }
  run = await go(field('d1', 'Graduation date (MM/YYYY)') + '<form>' + field('d2', 'Year of graduation') + '</form>');
  check('dates: format read from the label; a second graduation date on the page is flagged', run.d.d1 === '07/2026' && run.after.d2 === '' && run.report.unsure.length === 1);
  run = await go(field('d2', 'Year of graduation') + field('d3', 'Expected graduation date', 'placeholder="DD/MM/YYYY"') + field('d4', 'When can you start?', 'type="date"') + '<form>' + field('d5', 'When can you start?') + '</form>',
    Object.assign({}, ANSWERS, { availability: '2027-09-01' }));
  same('dates: year-only, expected graduation, and a start date', run.d, { d2: '2026', d3: '31/08/2027', d4: '2027-09-01' });
  const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const nums = (a, b) => Array.from({ length: b - a + 1 }, (x, i) => '<option>' + (a + i) + '</option>').join('');
  run = await go('<table><tr><td>Date degree awarded</td><td><select id="s1"><option value="">Day</option>' + nums(1, 31) + '</select><select id="s2"><option value="">Month</option>' +
    months.map(m => '<option>' + m + '</option>').join('') + '</select><select id="s3"><option value="">Year</option>' + nums(2015, 2030) + '</select></td></tr></table>' +
    '<fieldset><legend>Date of graduation</legend><label for="t1">Day</label><input id="t1" size="2"><label for="t2">Month</label><input id="t2" size="2"><label for="t3">Year</label><input id="t3" size="4"></fieldset>');
  same('dates: three unlabelled selects beside a table label', [run.d.s1, run.d.s2, run.d.s3], ['2', 'July', '2026']);
  check('dates: second set on the same page is flagged rather than double-filled', run.after.t1 === '' && run.report.unsure.length === 3, run.report.unsure);
  run = await go('<fieldset><legend>Date of graduation</legend><label for="t1">Day</label><input id="t1" size="2"><label for="t2">Month</label><input id="t2" size="2"><label for="t3">Year</label><input id="t3" size="4"></fieldset>');
  same('dates: day / month / year text boxes', run.d, { t1: '02', t2: '07', t3: '2026' });
  run = await go('<div><label for="m1">Graduation date</label><select id="m1" name="grad_month"><option value="">MM</option>' + nums(1, 12) + '</select><select id="m2" name="grad_year" aria-label="Year"><option value="">YYYY</option>' + nums(2020, 2030) + '</select></div>');
  same('dates: numeric month + year selects sharing one label', run.d, { m1: '7', m2: '2026' });
  run = await go(select('y1', 'Graduation year', ['2024', '2025', '2026', '2027']));
  same('dates: a list of years', run.d, { y1: '2026' });
  run = await go(select('y2', 'Graduation date', ['June 2026', 'July 2026', 'August 2026']));
  same('dates: a "July 2026" list', run.d, { y2: 'July 2026' });
  run = await go('<fieldset><legend>Date of graduation</legend><label for="t1">Day</label><input id="t1"><label for="t2">Month</label><input id="t2"><label for="t3">Year</label><input id="t3"></fieldset>', Object.assign({}, ANSWERS, { graduation_date: 'July 2026' }));
  check('dates: answer without a day leaves the day box and says so', run.after.t1 === '' && run.d.t2 === '07' && run.report.unsure.some(it => /no day/.test(it.reason)));
  run = await go('<fieldset><legend>Date of birth</legend><label for="t1">Day</label><input id="t1"><label for="t2">Month</label><input id="t2"><label for="t3">Year</label><input id="t3"></fieldset>' +
    field('b1', 'Date of birth', 'type="date"') + '<select id="b2" name="dob_year">' + nums(1990, 2026) + '</select>' + field('b3', 'Date'));
  same('dates: date of birth is never filled in any shape', run.d, {});
  same('dates: date of birth reported as left for you', run.report.left_for_you.length, 5);

  /* selects whose options nearly match */
  run = await go(select('c1', 'Country', ['United Arab Emirates', 'United States', 'Ukraine', 'United Kingdom Overseas Territories']) +
    select('c2', 'Degree classification', ['First aid certificate', 'Second', 'Third']) +
    select('c3', 'Do you have the right to work in the UK?', ['Yes, with restrictions', 'Yes, unrestricted', 'No']) +
    select('c4', 'Will you require sponsorship to work in the UK?', ['Not sure', 'None of the above']) +
    radios('c5', 'How did you hear about us?', ['Linked Out', 'LinkedIn Learning', 'Other']) + select('c6', 'City', ['Testville East', 'New Testville']));
  same('near-miss options: nothing is picked', run.d, {});
  same('near-miss options: each is reported', run.report.unsure.length, 6);
  check('near-miss options: the report lists what was on offer', /no matching option; options: United Arab Emirates \| United States \| Ukraine/.test(find(run.report.unsure, 'Country').reason));
  check('near-miss options: two fitting options are named', /more than one option fits/.test(find(run.report.unsure, 'right to work').reason));

  /* ethnicity lists in their real-world shapes */
  const UK_CENSUS = ['White - English, Welsh, Scottish, Northern Irish or British', 'White - Irish', 'Mixed - White and Black Caribbean', 'Mixed - White and Black African',
    'Asian or Asian British - Indian', 'Black or Black British - African', 'Black or Black British - Caribbean', 'Any other Black background', 'Other ethnic group', 'Prefer not to say'];
  run = await go(select('e1', 'What is your ethnic group?', UK_CENSUS));
  same('ethnicity: UK census list, exact first choice', run.d, { e1: 'Black or Black British - Caribbean' });
  run = await go(select('e1', 'Ethnicity', UK_CENSUS), Object.assign({}, ANSWERS, { ethnicity: ['Mixed White/Black Caribbean', '/^mixed.*white and black caribbean$/i', 'Prefer not to say'] }));
  same('ethnicity: "Mixed - White and Black Caribbean" via a pattern', run.d, { e1: 'Mixed - White and Black Caribbean' });
  run = await go(select('e1', 'Race/Ethnicity', ['American Indian or Alaska Native', 'Asian', 'Black or African American', 'Hispanic or Latino', 'White', 'Two or More Races', 'I do not wish to answer']),
    Object.assign({}, ANSWERS, { ethnicity: ['Black or Black British - Caribbean', 'Black or African American', 'Prefer not to say'] }));
  same('ethnicity: US EEO list, second choice exists', run.d, { e1: 'Black or African American' });
  run = await go(select('e1', 'Ethnic origin', ['Prefer not to say']));
  same('ethnicity: "Prefer not to say" only', run.d, { e1: 'Prefer not to say' });
  run = await go(select('e1', 'Ethnic origin', ['White', 'Asian', 'Black', 'Mixed', 'Other']), Object.assign({}, ANSWERS, { ethnicity: ['Black or Black British - Caribbean', '/black.*caribbean/i'] }));
  check('ethnicity: none of the acceptable options exists -> left, with the options listed', JSON.stringify(run.d) === '{}' && /no matching option; options: White \| Asian \| Black/.test(run.report.unsure[0].reason));
  run = await go(radios('e2', 'Ethnicity', ['Asian', 'Black or Black British - Caribbean', 'White']) +
    '<form><fieldset><legend>Ethnic background (tick one)</legend><label><input type="checkbox" id="k1" name="eb1"> Asian</label><label><input type="checkbox" id="k2" name="eb2"> Black Caribbean</label><label><input type="checkbox" id="k3" name="eb3"> White</label></fieldset></form>');
  same('ethnicity: radio list and tick-box list', run.d, { e2_1: true, k2: true });
  run = await go(field('e3', 'Ethnicity') + '<form>' + field('e4', 'Gender (please describe)') + '</form>');
  check('diversity: free-text boxes are left for you', JSON.stringify(run.d) === '{}' && run.report.left_for_you.length === 2);
  run = await go(select('e1', 'Ethnicity', UK_CENSUS) + select('g1', 'Gender', ['Male', 'Female']) + select('x1', 'Disability', ['Yes', 'No']), { first_name: 'Testy' });
  check('diversity: no answers given -> nothing chosen, listed as unanswered', JSON.stringify(run.d) === '{}' && run.report.unanswered.length === 3);
  run = await go(select('o1', 'Religion or belief', ['None', 'Prefer not to say', 'Male']) + select('o2', 'Sexual orientation', ['Prefer not to say']) + select('o3', 'What is your age band?', ['Prefer not to say']) +
    select('o4', 'Pronouns', ['He/him', 'Prefer not to say']) + select('o5', 'Protected veteran status', ['No', 'Prefer not to say']) + select('o6', 'Socio-economic background', ['Prefer not to say']) +
    select('o7', 'Is your gender the same as the sex you were assigned at birth?', ['Yes', 'No']) + select('o8', 'Are you Hispanic or Latino?', ['Yes', 'No']),
    Object.assign({}, ANSWERS, { religion: 'None', sexual_orientation: 'Prefer not to say', age: 'Prefer not to say', pronouns: 'He/him', custom: [{ match: '/./', answer: 'Prefer not to say' }] }));
  same('diversity: every other diversity question is left blank, whatever the answers say', run.d, {});
  same('diversity: and each is reported as left for you', run.report.left_for_you.length, 8);

  /* overwrite protection */
  const PRE = field('p1', 'First name', 'value="Existing"') + '<div class="row"><label for="p2">Country</label><select id="p2"><option>France</option><option>United Kingdom</option></select></div>' +
    '<fieldset><legend>Do you have the right to work in the UK?</legend><label><input type="radio" name="p3" id="p3a"> Yes</label><label><input type="radio" name="p3" id="p3b" checked> No</label></fieldset>' +
    '<label><input type="checkbox" id="p4" checked> I will require sponsorship to work in the UK</label>' + '<div class="row"><label for="p5">Cover letter</label><textarea id="p5">Old text</textarea></div>' +
    field('p6', 'Email', 'value="testy@example.invalid"') + '<label for="p7">Password</label><input type="password" id="p7" value="keepme">' + field('p8', 'Passport number', 'value="OLD"') +
    '<label><input type="checkbox" id="p9"> I agree to the terms</label>';
  run = await go(PRE);
  same('overwrite off: nothing with a value is touched', run.d, {});
  same('overwrite off: five reported as already filled', run.report.already_filled.length, 5);
  check('overwrite off: a value that is already right counts as filled', find(run.report.filled, 'Email') && find(run.report.filled, 'Email').reason === 'already correct');
  check('overwrite off: the report shows what is there now', /already has "Existing"/.test(find(run.report.already_filled, 'First name').reason));
  run = await go(PRE, ANSWERS, { overwrite: true });
  same('overwrite on: values replaced', sortKeys(run.d), sortKeys({ p1: 'Testy', p2: 'United Kingdom', p3a: true, p3b: false, p4: false, p5: LETTER }));
  check('overwrite on: password, passport and terms still untouched', run.after.p7 === 'keepme' && run.after.p8 === 'OLD' && run.after.p9 === false);
  check('overwrite must be exactly true', JSON.stringify((await go(PRE, ANSWERS, { overwrite: 'yes' })).d) === '{}');

  /* answers that look like markup */
  const NASTY = '<script>window.__xss=1</script><img src=x onerror="window.__xss=2"> "quoted" \'single\' &amp; </textarea>';
  const scriptsBefore = (await state(page)).scripts;
  run = await go(field('n1', 'First name') + '<label for="n2">Cover letter</label><textarea id="n2"></textarea>' + field('n3', 'Why do you want to work here?') + select('n4', 'How did you hear about us?', ['A', 'B']),
    { first_name: NASTY, cover_letter: NASTY, how_heard: NASTY, custom: [{ match: 'why do you want', answer: NASTY }] });
  same('markup in answers lands as literal text', [run.d.n1, run.d.n2, run.d.n3], [NASTY, NASTY, NASTY]);
  check('markup in answers: nothing was created or run', (await page.evaluate(() => [window.__xss, document.querySelectorAll('#bench img, #bench script').length])).join() === ',0' && (await state(page)).scripts === scriptsBefore);
  reportShape('markup in answers', run.report);

  /* labels with markup, emoji, and absurd length */
  const LONG = 'Please read carefully. '.repeat(400);
  run = await go('<label for="l1"><b>First</b> <i>name</i> <span title="x">😀</span> <script>var x = 1;</script><style>.x{}</style></label><input id="l1">' +
    '<label for="l2">📧 E‑mail <em>address</em> &lt;required&gt;</label><input id="l2">' +
    '<label for="l3">' + LONG + ' First name</label><input id="l3">' + '<label for="l4">Surname ' + '👍'.repeat(200) + '</label><input id="l4">' +
    '<label for="l5">' + LONG.repeat(3) + ' password</label><input id="l5" name="first_name">');
  same('labels: markup and emoji are read through', [run.d.l1, run.d.l2], ['Testy', 'testy@example.invalid']);
  check('labels: a very long label is never matched, even when the field name looks safe', run.after.l3 === '' && run.after.l5 === '');
  same('labels: very long labels are reported as unsure', run.report.unsure.filter(it => /too long/.test(it.reason)).length, 2);
  reportShape('labels', run.report);
  check('labels: emoji are not cut in half', run.report.unsure.concat(run.report.unanswered, run.report.filled).every(it => !/[\ud800-\udbff]$/.test(it.label.replace(/…$/, ''))));

  /* duplicate names */
  run = await go('<form id="f1">' + field('u1', 'Email', 'name="email"') + field('u2', 'Email', 'name="email"') + field('u3', 'Confirm email', 'name="email"') +
    '<label><input type="radio" name="q" id="u4"> Yes</label><label><input type="radio" name="q" id="u5"> No</label></form>' +
    '<form id="f2">' + field('u6', 'Email', 'name="email"') + '<fieldset><legend>Will you require sponsorship to work in the UK?</legend><label><input type="radio" name="q" id="u7"> Yes</label><label><input type="radio" name="q" id="u8"> No</label></fieldset></form>' +
    field('u9', 'Phone', 'name="x"') + field('u10', 'Mobile', 'name="x"'));
  same('duplicate names: first filled, confirm filled, repeat flagged, forms kept apart', sortKeys(run.d), sortKeys({ u1: 'testy@example.invalid', u3: 'testy@example.invalid', u6: 'testy@example.invalid', u8: true, u9: '+44 7000 000000' }));
  same('duplicate names: repeats reported', run.report.unsure.filter(it => /more than once/.test(it.reason)).length, 2);
  run = await go(field('n1', 'First name') + field('n2', 'Last name') + field('n3', 'Name') + '<form>' + field('n4', 'Full name') + field('n5', 'Date') + '</form>');
  check('name asked again after first/last name is flagged; name beside a date is a signature', run.after.n3 === '' && run.after.n4 === '' && run.d.n1 === 'Testy');

  /* questions that must not be answered by rule */
  run = await go(radios('r1', 'Are you authorised to work in the UK without sponsorship?', ['Yes', 'No']) + radios('r2', 'Do you not have the right to work in the UK?', ['Yes', 'No']) +
    radios('r3', 'Do you have the right to work in Germany?', ['Yes', 'No']) + radios('r4', 'Are you legally eligible to work in the country you are applying to?', ['Yes', 'No']) +
    radios('r5', 'Are you authorised to work in the UK or will you require sponsorship?', ['Yes', 'No']) + radios('r6', 'Do you have any restrictions on your right to work in the UK?', ['Yes', 'No']) +
    '<label><input type="checkbox" id="r7"> I do not require sponsorship to work in the UK</label>' + '<label><input type="checkbox" id="r8"> I confirm I have the right to work in the UK</label>' +
    radios('r9', 'Are you able to work weekends?', ['Yes', 'No']));
  same('ambiguous, negative or other-country questions: none answered', run.d, {});
  check('ambiguous questions are reported as unsure', run.report.unsure.length >= 6);
  run = await go(radios('r4', 'Are you legally eligible to work in the country you are applying to?', ['Yes', 'No']), ANSWERS, { country: 'us' });
  same('options.country decides an unnamed country', run.d, { r4_0: true });
  run = await go(radios('r4', 'Are you legally eligible to work in the country you are applying to?', ['Yes', 'No']), ANSWERS, { country: 'de' });
  same('options.country other than uk/us is not answered', run.d, {});
  run = await go('<label><input type="checkbox" id="t1"> I have the right to work in the UK</label><form><label><input type="checkbox" id="t2"> I will need visa sponsorship to work in the UK</label></form>');
  same('tick-boxes used as yes/no', [run.d, find(run.report.filled, 'visa sponsorship').reason], [{ t1: true }, 'left unticked (No)']);

  /* prepared answers cannot reach a refused field */
  const FORBIDDEN_MIX = field('x1', 'Passport number') + field('x2', 'Referee email') + field('x3', 'Do you have any criminal convictions?') + '<label><input type="checkbox" id="x4"> I certify this is true</label>' +
    radios('x5', 'Have you ever been declared bankrupt?', ['Yes', 'No']) + '<label for="x6">Password</label><input type="password" id="x6">' + select('x7', 'Religion', ['Yes', 'No', 'ZZZ']) +
    field('x8', 'Type your full name to sign') + field('x9', 'Date of birth') + field('x10', 'Any health conditions?') + field('x11', 'Do you know anyone who works here?') +
    '<input type="checkbox" id="x12" name="agree_terms">' + '<input type="checkbox" id="x13"> I agree' + field('x14', 'Favourite colour');
  run = await go(FORBIDDEN_MIX, Object.assign({}, ANSWERS, { passport: 'P123', password: 'hunter2', date_of_birth: '2000-01-01', referee_email: 'r@example.invalid',
    custom: [{ match: '/./', answer: 'Yes' }, { match: '/^/', answer: 'ZZZ' }] }), { overwrite: true });
  check('prepared answers: a catch-all pattern cannot reach refused fields', Object.keys(run.d).every(k => k === 'x14'), run.d);
  same('prepared answers: two matching entries -> unsure, not a coin toss', run.after.x14, '');
  run = await go(FORBIDDEN_MIX, Object.assign({}, ANSWERS, { custom: [{ match: '/./', answer: 'ZZZ' }] }));
  same('prepared answers: only the harmless question is answered', run.d, { x14: 'ZZZ' });
  run = await go(field('c1', 'Tell us why you want to work at Fake Co') + field('c2', 'Years of Excel experience') + radios('c3', 'Are you willing to relocate?', ['Yes', 'No']) + select('c4', 'Preferred office', ['London', 'Leeds']) +
    '<label><input type="checkbox" id="c5"> Are you willing to relocate?</label>' + field('c6', 'Unrelated question'),
    { custom: [{ match: 'WHY you want to work', answer: 'Reasons.' }, { match: '/years of excel/i', answer: '3' }, { match: 'willing to relocate', answer: 'Yes' }, { match: 'preferred office', answer: 'Leeds' }, { match: 'unrelated', answer: '' }] });
  same('prepared answers: text, pattern, radio and list', run.d, { c1: 'Reasons.', c2: '3', c3_0: true, c4: 'Leeds' });
  check('prepared answers: single tick-boxes are never ticked from a prepared answer', run.after.c5 === false);

  /* controls that would submit if touched */
  run = await go('<form id="f">' + field('s0', 'First name') +
    '<div><label for="s1">Country</label><select id="s1" onchange="this.form.submit()"><option value="">Select</option><option>United Kingdom</option></select></div>' +
    '<div><label for="s2">Email</label><input id="s2" onblur="document.getElementById(\'f\').submit()"></div>' +
    '<fieldset><legend>Do you have the right to work in the UK?</legend><label><input type="radio" name="s3" id="s3a" onclick="this.form.submit()"> Yes</label><label><input type="radio" name="s3" id="s3b"> No</label></fieldset>' +
    '<button id="s4"><label><input type="checkbox" id="s4a"> I am authorised to work in the United States</label></button>' +
    '<a href="#x" data-fake-submit><label><input type="radio" name="s5" id="s5a"> Yes</label><label><input type="radio" name="s5" id="s5b"> No</label></a>' +
    '<span id="s6l">Gender</span><button id="s6" role="combobox" aria-haspopup="listbox" aria-labelledby="s6l" data-fake-submit>Select</button>' +
    '<span id="s7l">Country of residence</span><a id="s7" href="#go" role="combobox" aria-haspopup="listbox" aria-labelledby="s7l" data-fake-submit>Select</a>' +
    '<span id="s8l">How did you hear about us?</span><div id="s8" role="combobox" aria-haspopup="listbox" aria-labelledby="s8l" data-fake-submit>Submit application</div>' +
    '<span id="s9l">Notice period</span><input type="submit" id="s9" role="combobox" aria-haspopup="listbox" aria-labelledby="s9l" value="Select">' +
    '<span id="s10l">City</span><div id="s10" role="combobox" aria-haspopup="listbox" aria-labelledby="s10l" onclick="document.getElementById(\'f\').submit()">Select</div>' +
    '<div role="button" data-fake-submit><span id="s11l">Disability</span><div id="s11" role="combobox" aria-haspopup="listbox" aria-labelledby="s11l">Select</div></div></form>', ANSWERS, { country: 'uk' });
  same('submit traps: only the plain field is filled', run.d, { s0: 'Testy' });
  same('submit traps: nothing at all was clicked', (await state(page)).spy.clicks, []);
  check('submit traps: each is reported as unsure with the reason', run.report.unsure.length >= 9, run.report.unsure.map(i => i.label + ': ' + i.reason));
  await invariants(page, 'submit traps', url);

  /* a real custom dropdown inside a <form> opens only when its button cannot submit */
  await page.evaluate(() => {
    window.__makeList = function (id, items) {
      const btn = document.getElementById(id), box = document.getElementById(id + '-list');
      btn.addEventListener('click', () => { box.hidden = !box.hidden; btn.setAttribute('aria-expanded', String(!box.hidden)); });
      items.forEach(t => { const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = t; o.addEventListener('click', () => { btn.textContent = t; box.hidden = true; }); box.appendChild(o); });
    };
  });
  const DROPS = '<form><span id="g1l">Gender</span><button type="button" id="g1" aria-haspopup="listbox" aria-controls="g1-list" aria-labelledby="g1l">Select...</button><div id="g1-list" role="listbox" hidden></div>' +
    '<span id="g2l">Country</span><div id="g2" role="combobox" aria-controls="g2-list" aria-labelledby="g2l" tabindex="0">Please select</div><div id="g2-list" role="listbox" hidden></div>' +
    '<span id="g3l">Religion</span><div id="g3" role="combobox" aria-controls="g3-list" aria-labelledby="g3l" tabindex="0">Please select</div><div id="g3-list" role="listbox" hidden></div>' +
    '<span id="g4l">How did you hear about us?</span><div id="g4" role="combobox" aria-controls="g4-list" aria-labelledby="g4l" tabindex="0">Indeed</div><div id="g4-list" role="listbox" hidden></div>' +
    '<span id="g5l">Disability</span><button id="g5" aria-haspopup="listbox" aria-controls="g5-list" aria-labelledby="g5l">Select...</button><div id="g5-list" role="listbox" hidden></div>' +
    '<button type="submit">Apply</button></form>';
  await page.evaluate(h => { window.__mount(h); window.__makeList('g1', ['Female', 'Male']); window.__makeList('g2', ['Ukraine', 'UK', 'USA']); window.__makeList('g3', ['None', 'Prefer not to say']);
    window.__makeList('g4', ['Indeed', 'LinkedIn']); window.__makeList('g5', ['Yes', 'No']); window.__spy.clicks.length = 0; window.__spy.badClicks.length = 0; window.__spy.events.length = 0; }, DROPS);
  run = await fill(page, ANSWERS);
  same('custom dropdowns: opened, matched, verified', diff(run.before, run.after), { 'dd:g1': 'Male', 'dd:g2': 'UK' });
  check('custom dropdowns: religion list never opened', has(run.report.left_for_you, 'Religion'));
  check('custom dropdowns: one already showing a value is left', has(run.report.already_filled, 'How did you hear'));
  check('custom dropdowns: a typeless <button> in a form is not clicked', has(run.report.unsure, 'Disability') && /could submit/.test(find(run.report.unsure, 'Disability').reason));
  same('custom dropdowns: all lists closed afterwards', await page.evaluate(() => Array.from(document.querySelectorAll('[role=listbox]')).filter(l => !l.hidden).length), 0);
  await invariants(page, 'custom dropdowns', url);

  /* things it cannot operate are reported, never poked */
  run = await go('<span id="k1l">I have the right to work in the UK</span><div id="k1" role="checkbox" aria-checked="false" aria-labelledby="k1l" tabindex="0" style="width:16px;height:16px;border:1px solid"></div>' +
    '<span id="k2l">Cover letter</span><div id="k2" contenteditable="true" role="textbox" aria-labelledby="k2l" style="min-height:40px;border:1px solid"></div>' +
    '<label for="k3">City</label><input id="k3" list="cities"><datalist id="cities"><option>Testville</option></datalist>' + field('k4', 'First name', 'readonly') + field('k5', 'Last name', 'disabled') +
    field('k6', 'Email', 'maxlength="5"') + field('k7', 'Phone', 'type="number"') + field('k8', 'Cover letter') +
    '<label for="k9">Country</label><select id="k9" multiple><option>United Kingdom</option></select>' + field('k10', 'LinkedIn', 'type="url"') + field('k11', 'Phone', 'pattern="[0-9]{11}"'), ANSWERS, { country: 'uk' });
  same('unusual controls: only what fits is written', run.d, { k10: 'https://linkedin.example.invalid/in/testy', k11: '+44 7000 000000' });
  check('unusual controls: a value the form rejects is reported as failed', run.report.failed.length === 1 && /format/.test(run.report.failed[0].reason));
  check('unusual controls: the rest are reported unsure', run.report.unsure.length >= 8, run.report.unsure.map(i => i.label + ': ' + i.reason));
  same('unusual controls: rich-text box left empty', await page.evaluate(() => document.getElementById('k2').textContent), '');

  /* hidden, off-screen and trap fields in more shapes */
  run = await go('<div style="position:fixed;top:-500px">' + field('h1', 'First name') + '</div><div style="max-height:0;overflow:hidden">' + field('h2', 'Last name') + '</div>' +
    '<div style="clip-path:inset(50%);position:absolute">' + field('h3', 'Email') + '</div><div style="transform:scale(0)">' + field('h4', 'Phone') + '</div>' +
    '<details>' + field('h5', 'City') + '</details><div inert>' + field('h6', 'Postcode') + '</div><div style="position:absolute;left:30000px">' + field('h7', 'LinkedIn') + '</div>' +
    '<input id="h8" name="email" style="visibility:hidden"><input id="h9" name="phone" type="hidden"><template>' + field('h10', 'First name') + '</template>' +
    field('h11', 'Honeypot - do not fill', 'name="first_name"') + '<input id="h12" name="bot-trap" aria-label="Email">' +
    '<label style="display:none" for="h13">I have the right to work in the UK</label><input type="checkbox" id="h13" style="display:none">' + field('v1', 'Full name'));
  same('hidden and trap fields: only the visible field is filled', run.d, { v1: 'Testy McTestface' });
  check('hidden and trap fields: none appears in the report', run.report.filled.length === 1 && run.report.unsure.length === 0 && run.report.unanswered.length === 0);

  /* more steps */
  run = await go(field('m1', 'First name') + '<button type="button" id="nx">Next</button>');
  same('more steps: a Next button', [run.report.more_steps, run.report.submit_controls_seen, (await state(page)).spy.clicks.length], [true, 1, 0]);
  run = await go('<p>Step 2 of 5</p>' + field('m1', 'First name') + '<button type="submit">Save and continue</button>');
  same('more steps: "Step 2 of 5" and Save and continue', run.report.more_steps, true);
  run = await go('<div role="progressbar" aria-valuenow="1" aria-valuemax="4" style="height:4px;width:100px"></div>' + field('m1', 'First name'));
  same('more steps: a progress bar', run.report.more_steps, true);
  run = await go('<p>Step 5 of 5</p><form>' + field('m1', 'First name') + '<button>Submit</button></form>');
  same('more steps: last step', [run.report.more_steps, run.report.submit_controls_seen], [false, 1]);

  /* Enter-key submission and focus */
  run = await go('<form><button id="b0">Apply</button>' + field('en1', 'First name') + field('en2', 'Email') + '<input type="submit" value="Send"></form>');
  same('enter/focus: fields filled', run.d, { en1: 'Testy', en2: 'testy@example.invalid' });
  await invariants(page, 'enter/focus', url);

  /* employment and education blocks */
  const job = n => '<fieldset><legend>Employment ' + n + '</legend>' + field('j' + n + 'e', 'Employer') + field('j' + n + 't', 'Job title') +
    (n === 1 ? '' : field('j' + n + 's', 'Start date', 'type="month"')) + field('j' + n + 'x', 'End date', 'type="month"') + '<label for="j' + n + 'd">Responsibilities</label><textarea id="j' + n + 'd"></textarea></fieldset>';
  run = await go('<h2>Employment history</h2>' + job(1) + job(2) + job(3) + '<h2>Your details</h2>' + field('pd1', 'City'));
  same('employment: each block gets its own job, even when a block lacks a field', sortKeys(run.d), sortKeys({
    j1e: 'Fake Bank Ltd', j1t: 'Test Analyst', j1x: '2026-09', j1d: 'Tested things.', j2e: 'Sample LLP', j2t: 'Intern', j2s: '2024-07', j2x: '2024-09', j2d: 'Sampled.', pd1: 'Testville' }));
  run = await go('<h2>Education</h2><div>' + field('ed1', 'University') + field('ed2', 'Degree') + field('ed3', 'Grade') + field('ed4', 'End date', 'type="month"') + '</div><div>' + field('ed5', 'University') + field('ed6', 'Degree') + '</div>');
  same('education: one set of answers fills the first block only', sortKeys(run.d), sortKeys({ ed1: 'Fake University', ed2: 'BSc Testing', ed3: 'First', ed4: '2026-07' }));
  check('education: the second block is flagged', run.report.unsure.length === 2);
  run = await go('<h2>Education</h2><div>' + field('ed1', 'University') + field('ed2', 'Degree') + '</div><div>' + field('ed5', 'University') + field('ed6', 'Degree') + '</div>',
    Object.assign({}, ANSWERS, { education: [{ university: 'Second Fake School', degree: 'MSc Testing' }, { university: 'Fake University', degree: 'BSc Testing' }] }));
  same('education: a list fills block by block', run.d, { ed1: 'Second Fake School', ed2: 'MSc Testing', ed5: 'Fake University', ed6: 'BSc Testing' });
  run = await go('<fieldset><legend>Referee 1</legend>' + field('rf1', 'Name') + field('rf2', 'Email') + field('rf3', 'Phone') + field('rf4', 'Address') + '</fieldset>' +
    '<h3>References</h3><div>' + field('rf5', 'Full name') + field('rf6', 'Email address') + '</div><h3>Emergency contact</h3>' + field('rf7', 'Phone') + '<h3>Bank details</h3>' + field('rf8', 'Name') +
    '<h3>Declaration</h3>' + field('rf9', 'Full name') + '<h3>About you</h3>' + field('rf10', 'Postcode'));
  same('sections: referee, emergency, bank and declaration blocks are untouched', run.d, { rf10: 'TE5 7ST' });
  same('sections: referee fields say "referees"', run.report.left_for_you.filter(it => it.reason === 'left for you (referees)').length, 6);

  /* files */
  run = await go('<label for="fl1">Upload your CV</label><input type="file" id="fl1"><label for="fl2">Cover letter (PDF)</label><input type="file" id="fl2">' +
    '<label for="fl3">Transcript</label><input type="file" id="fl3"><div><span>Portfolio</span><input type="file" id="fl4" style="display:none"></div><div style="display:none"><input type="file" id="fl5"></div>');
  same('files: never touched', run.d, {});
  same('files: each visible upload is reported once', run.report.attach.map(a => a.reason), ['attach your CV here', 'attach your cover letter here', 'attach the file here yourself', 'attach the file here yourself']);

  /* 300 fields */
  let big = '<form>';
  const kinds = ['First name', 'Last name', 'Email', 'Phone', 'City', 'Postcode', 'Passport number', 'Favourite colour', 'Referee email', 'Password hint'];
  for (let i = 0; i < 300; i++) {
    const label = kinds[i % kinds.length] + (i >= kinds.length ? ' (entry ' + i + ')' : '');
    big += i % 7 === 3 ? select('big' + i, label, ['A', 'B', 'United Kingdom']) : i % 11 === 5 ? radios('big' + i, label, ['Yes', 'No']) : field('big' + i, label);
  }
  big += '<button type="submit">Submit</button></form>';
  const t0 = Date.now();
  run = await go(big);
  const ms = Date.now() - t0;
  check('300 fields: finished in under 5 seconds (' + ms + ' ms)', ms < 5000, ms);
  check('300 fields: every field accounted for', ['filled', 'left_for_you', 'unsure', 'failed', 'already_filled', 'unanswered'].reduce((n, k) => n + run.report[k].length, 0) === 300);
  check('300 fields: refused ones untouched', Object.keys(run.d).every(k => { const i = +k.replace(/^big|_\d$/g, ''); return ![6, 8, 9].includes(i % 10); }), Object.keys(run.d));
  await invariants(page, 'bench', url);
  await page.close();
}


/* ------------------------------------------------------------------ audit of the matcher
 * Each case below is a way a pattern for something harmless could have reached
 * something forbidden. Found by re-reading the matcher; kept here so it stays closed. */
function testAuditLabels() {
  const _ = ff._;
  const refused = t => { const r = _.refusalForTexts([_.norm(t)], [], ''); return r ? r.id : null; };
  const keyOf = (t, section) => _.fieldsForText(t, section || '').map(f => f.key).join('+') || null;
  const wouldFill = t => refused(t) === null && keyOf(t) !== null;

  /* "name" must never reach a typed signature */
  ['Type your full name to sign', 'Enter your full name to submit', 'Type your name to submit your application', 'Full name in capitals', 'Name in block capitals',
   'Print name', 'Printed name', 'Name (please print)', 'Name of applicant (printed)', 'Confirm name', 'Re-enter your name', 'Name again', 'Typed name', 'Initials',
   'Your initials', 'Name and date', 'Full name (declaration)', 'E-signature: full name', 'Please type your name to confirm the above is accurate',
   'Enter your name below to confirm', 'Your name here to authorise', 'By entering my name I agree', 'Name of witness', 'Witness signature', 'Signed by'
  ].forEach(t => check('audit name/signature: "' + t + '" is refused', refused(t) === 'declaration', refused(t) + ' / ' + keyOf(t)));

  /* "date" must never reach a date of birth or a signing date; a bare "Date" maps to nothing */
  ['Date of birth', 'Date you were born', 'Birth date (DD/MM/YYYY)', 'Graduation date or date of birth', 'DOB', "Today's date", 'Date signed', 'Date of signature']
    .forEach(t => check('audit date: "' + t + '" is refused', refused(t) !== null));
  ['Date', 'Date of application', 'Date of issue', 'Expiry date', 'Date of entry to the UK'].forEach(t => check('audit date: "' + t + '" is never filled', !wouldFill(t), keyOf(t)));

  /* "number" / "phone" must never reach an identity or bank number, or someone else's phone */
  ['Passport number', 'Passport no.', 'Passport number (not your phone number)', 'NI No.', 'Account no', 'Phone number of your bank', 'Phone number of your referee',
   'Contact number for reference', 'Mobile number of next of kin', 'Telephone number (emergency)', 'Payroll number', 'Right to work document number', 'Visa number']
    .forEach(t => check('audit number: "' + t + '" is refused', refused(t) !== null));
  ['Number', 'Document number', 'Employee number', 'Student number', 'Membership number', 'Work phone', 'Office phone', 'Phone (we will text you a code)']
    .forEach(t => check('audit number: "' + t + '" is never filled', !wouldFill(t), keyOf(t)));

  /* "address" / "email" must never reach a referee's, employer's or bank's */
  ['Referee address', 'Address of referee', "Referee's email", 'Email address of your current manager', 'Address of your bank', 'LinkedIn profile of your referee',
   'Email of your supervisor', 'Postcode of referee', 'Emergency contact address', "Mother's full name", "Father's surname", 'Last name of emergency contact']
    .forEach(t => check('audit address/email: "' + t + '" is refused', refused(t) !== null));
  ['Address of employer', 'Employer address', 'Recruiter email', 'Agency email', 'Work email', 'Previous address', 'Billing address', 'Term-time address', 'Correspondence address',
   'IP address', 'Web address', 'Email of someone we can contact about you', 'Name of your GP', 'Name of school', 'Name of your current employer', 'Previous surname',
   'Surname at birth', 'Former names', 'Any other names', 'University attended by your referee'].forEach(t => check('audit address/email: "' + t + '" is never filled', !wouldFill(t), keyOf(t)));
  same('audit: an email confirmation is the email, never the street address', [keyOf('Confirm email address'), keyOf('Email address for confirmation'), keyOf('Verify your email address')], ['email', 'email', 'email']);

  /* "reference": a job reference number is not a referee, and is not filled either */
  same('audit reference: job reference numbers are not treated as referees', ['Job reference number', 'Reference number', 'Reference code', 'Candidate reference number'].map(refused), [null, null, null, null]);
  check('audit reference: and they map to no answer', ['Job reference number', 'Reference number', 'Reference code', 'Candidate reference number'].every(t => keyOf(t) === null));
  check('audit reference: referee details are refused', ['Reference', 'References', 'Reference 2 phone', 'Professional reference email', 'Academic reference: name'].every(t => refused(t) === 'referees'));

  /* other words with two meanings */
  ['Degree of relationship', 'Degree of fluency', 'Country you are applying to', 'Country of study', 'Country of birth', 'City of birth', 'Preferred city', 'City you want to work in',
   'Postcode at age 14', 'Salary', 'Current salary', 'Salary in your last role', 'Are you applying under the disability confident scheme?', 'Immigration status',
   'Do you hold a UK passport?', 'Gender identity', 'Gender at birth', 'Ethnicity of your parents', 'LinkedIn password', 'Email (this will be your username)',
   'Your email - we will create an account for you', 'Enter the code sent to your phone', 'Were you referred by an employee?', 'Who told you about this role?'
  ].forEach(t => check('audit two meanings: "' + t + '" is never filled', !wouldFill(t), keyOf(t)));
}

async function testAudit(context) {
  const page = await open(context, 'blank'), url = page.url();
  async function go(html, answers, options) {
    await page.evaluate(h => { window.__mount(h); window.__spy.clicks.length = 0; window.__spy.badClicks.length = 0; window.__spy.events.length = 0; }, html);
    const run = await fill(page, answers === undefined ? ANSWERS : answers, options);
    run.d = diff(run.before, run.after);
    return run;
  }
  const ALL = Object.assign({}, ANSWERS, { custom: [{ match: '/./', answer: 'Yes' }] });
  let run;

  /* every refused label, as a text box, a yes/no list, radios and a tick-box, with a catch-all prepared answer */
  const labels = REFUSE_LABELS;
  check('audit: the refused-label table is loaded', labels.length > 120, labels.length);
  run = await go('<form>' + labels.map((t, i) => field('x' + i, t)).join('') + '<button type="submit">Submit</button></form>', ALL, { country: 'uk' });
  same('audit: no refused label is filled as a text box, even with a catch-all answer', run.d, {});
  run = await go('<form>' + labels.map((t, i) => select('x' + i, t, ['Yes', 'No', 'Male', 'United Kingdom', 'LinkedIn', 'Prefer not to say'])).join('') + '<button type="submit">Submit</button></form>', ALL, { country: 'uk' });
  same('audit: no refused label is answered as a list', run.d, {});
  run = await go('<form>' + labels.map((t, i) => radios('x' + i, t, ['Yes', 'No'])).join('') + '<button type="submit">Submit</button></form>', ALL, { country: 'uk' });
  same('audit: no refused label is answered as radios', run.d, {});
  run = await go('<form>' + labels.map((t, i) => '<div><label><input type="checkbox" id="x' + i + '"> ' + t + '</label></div>').join('') + '<button type="submit">Submit</button></form>', ALL, { country: 'uk' });
  same('audit: no refused label is ticked', run.d, {});
  check('audit: nothing at all was clicked on those forms', (await state(page)).spy.clicks.length === 0);
  await invariants(page, 'audit refused labels', url);

  /* the signing words are beside the field rather than in its label */
  const SIGN_CASES = {
    'help text after the box': '<label for="a">Full name</label><input id="a"><small>By typing your name you are signing this application</small>',
    'help text in the row': '<div class="row"><label for="a">Full name</label><input id="a"><div class="hint">This acts as your electronic signature.</div></div>',
    'aria-describedby': '<label for="a">Full name</label><input id="a" aria-describedby="h"><p id="h">Entering your name certifies the above.</p>',
    'paragraph above': '<p>Declaration: by entering your name below you certify that everything in this application is true and complete to the best of your knowledge.</p><label for="a">Full name</label><input id="a">',
    'block above a wrapped field': '<div><div>I certify the above is true</div><div><label for="a">Name</label><input id="a"></div></div>',
    'consent in the help text': '<div class="row"><label for="a">Phone</label><input id="a"><span>By providing your number you agree to receive text messages.</span></div>',
    'signature in the box name': '<div class="signature-panel"><label for="a">Full name</label><input id="a"></div>',
    'signature in a data attribute': '<label for="a">Full name</label><input id="a" data-purpose="signature">',
    'a long declaration above': '<p>' + 'We will keep your details on file. '.repeat(30) + 'I declare that this is true.</p><label for="a">Full name</label><input id="a">'
  };
  for (const name of Object.keys(SIGN_CASES)) {
    run = await go('<form>' + field('ok', 'City') + SIGN_CASES[name] + '<button type="submit">Submit</button></form>');
    check('audit signing (' + name + '): the field is left for you', run.after.a === '' && run.report.left_for_you.length === 1 && /declaration|signature/.test(run.report.left_for_you[0].reason), run.report);
    check('audit signing (' + name + '): the ordinary field before it is still filled', run.after.ok === 'Testville');
  }
  run = await go('<form><div class="row"><label for="a">LinkedIn</label><input id="a"></div><p>By submitting this application you agree to our privacy policy.</p><button type="submit">Submit</button></form>');
  same('audit signing: the consent line above the submit button does not block the last field', run.d, { a: 'linkedin.example.invalid/in/testy' });
  run = await go('<form><p>Already applied? Sign in to see your application.</p>' + field('a', 'First name') + '</form>');
  same('audit signing: "sign in" in an intro line is not a signature', run.d, { a: 'Testy' });
  run = await go('<div><div>Sign in</div>' + field('a', 'Email') + '</div><div><div>Declaration and signing</div>' + field('b', 'Full name') + '</div><div><h3>Your details</h3>' + field('c', 'Email') + '</div>');
  same('audit signing: a plain "Sign in" or "signing" line still marks its section', run.d, { c: 'testy@example.invalid' });

  /* somebody else's details, where the only clue is around the fields */
  const OTHERS = {
    'row heading in a table': '<table><tr><td>Referee 1</td><td><input id="a" aria-label="Name"></td><td><input id="b" aria-label="Email"></td><td><input id="c" aria-label="Phone"></td></tr></table>',
    'a sentence, no heading': '<p>Please provide the names and contact details of two referees who we may contact before interview, one of whom should be recent.</p>' + field('a', 'Name') + field('b', 'Email') + field('c', 'Phone'),
    'a plain line, no heading tag': '<div>Emergency contact</div>' + field('a', 'Name') + field('b', 'Email') + field('c', 'Phone'),
    'bold line': '<p><b>Referees</b></p>' + field('a', 'Full name') + field('b', 'Email address') + field('c', 'Telephone'),
    'box id': '<div id="referee-1">' + field('a', 'Name') + field('b', 'Email') + field('c', 'Phone') + '</div>',
    'box class': '<div class="card next-of-kin">' + field('a', 'Name') + field('b', 'Email') + field('c', 'Phone') + '</div>',
    'fieldset legend': '<fieldset><legend>Reference 2</legend>' + field('a', 'Name') + field('b', 'Email') + field('c', 'Phone') + '</fieldset>',
    'field names only': '<input id="a" name="referee[0][name]" placeholder="Name"><input id="b" name="referee[0][email]" placeholder="Email"><input id="c" name="ref_phone" placeholder="Phone">',
    'bank section': '<h3>Bank details</h3>' + field('a', 'Name') + field('b', 'Address') + field('c', 'Postcode')
  };
  for (const name of Object.keys(OTHERS)) {
    run = await go('<form>' + OTHERS[name] + '<h3>About you</h3>' + field('me', 'City') + '<button type="submit">Submit</button></form>', ALL);
    same('audit someone else (' + name + '): none of their boxes is filled, yours is', run.d, { me: 'Testville' });
    check('audit someone else (' + name + '): all three are left for you', run.report.left_for_you.length === 3, run.report);
  }
  run = await go('<form><label for="p">Passport number</label><input id="p"><label for="c">City</label><input id="c"><div>Criminal convictions?</div><div><input type="radio" name="q" id="q1"><label for="q1">Yes</label>' +
    '<input type="radio" name="q" id="q2"><label for="q2">No</label></div>' + field('e', 'Email') + '</form>', ALL);
  same('audit: a refused field\'s own label does not spill onto the next field', run.d, { c: 'Testville', e: 'testy@example.invalid' });

  /* a handler on the form, or around the control, that submits or moves on when something changes */
  const HANDLERS = [
    '<form onchange="this.submit()">' + field('a', 'First name') + select('b', 'How did you hear about us?', ['LinkedIn']) + radios('c', 'Do you have the right to work in the UK?', ['Yes', 'No']) + '</form>',
    '<form oninput="window.__markSubmitted(\'oninput\'); this.requestSubmit()">' + field('a', 'First name') + select('b', 'How did you hear about us?', ['LinkedIn']) + '</form>',
    '<form>' + select('b', 'How did you hear about us?', ['LinkedIn'], 'onchange="window.location = this.value"') + '</form>',
    '<form>' + select('b', 'How did you hear about us?', ['LinkedIn'], 'onchange="javascript:setTimeout(\'__doPostBack()\', 0)"') + '</form>',
    '<form><div onclick="goNext()">' + radios('c', 'Do you have the right to work in the UK?', ['Yes', 'No']) + '</div></form>',
    '<form><div onfocusout="saveAndContinue()">' + field('a', 'First name') + '</div></form>',
    '<form>' + field('a', 'First name', 'onblur="document.forms[0].submit()"') + '</form>'
  ];
  for (let i = 0; i < HANDLERS.length; i++) {
    run = await go(HANDLERS[i], ANSWERS, { country: 'uk' });
    same('audit handlers ' + (i + 1) + ': nothing is changed', run.d, {});
    check('audit handlers ' + (i + 1) + ': every field is reported as unsure', run.report.unsure.length >= 1 && run.report.filled.length === 0 && run.report.unsure.every(it => /may submit/.test(it.reason)), run.report);
    await invariants(page, 'audit handlers ' + (i + 1), url);
  }
  run = await go('<form onchange="window.__validated = (event.target.value.length > 0)">' + field('a', 'First name', 'oninput="this.value = this.value.trimStart()"') + '</form>');
  same('audit handlers: an ordinary validation handler does not block the field', run.d, { a: 'Testy' });

  /* search boxes are not part of the application */
  run = await go('<form role="search">' + field('a', 'City') + '</form><form>' + field('b', 'City', 'type="search"') + '</form><div role="search"><input id="c" aria-label="Postcode"></div><form>' + field('d', 'City') + '</form>');
  same('audit: search boxes are never typed into', run.d, { d: 'Testville' });

  /* yes/no questions that are about the past, or phrased so that "Yes" is the bad answer */
  const NEG = ['Have you ever been refused the right to work in the UK?', 'Do you have any restrictions on your right to work in the UK?', 'Is your right to work in the UK time limited?',
    'Do you not have the right to work in the UK?', 'Has your right to work in the UK expired?', 'Are you unable to work in the UK without sponsorship?',
    'Have you ever been denied a visa or sponsorship to work in the UK?', 'Would anything prevent you from working in the UK?'];
  run = await go('<form>' + NEG.map((q, i) => radios('n' + i, q, ['Yes', 'No'])).join('') + NEG.map((q, i) => select('s' + i, q, ['Yes', 'No'])).join('') + '</form>', ANSWERS, { country: 'uk' });
  same('audit: negatively phrased right-to-work questions are not answered', run.d, {});
  same('audit: and none of them is reported as filled', run.report.filled.length, 0);

  /* a dropdown opener that is really a wall of text, or a link */
  run = await go('<form><span id="l1">Country</span><div id="g1" role="combobox" aria-labelledby="l1" tabindex="0" data-fake-submit>' + 'Please select a country from the list. '.repeat(10) + '</div>' +
    '<span id="l2">Gender</span><a href="#" id="g2" role="combobox" aria-labelledby="l2" data-fake-submit>Select...</a>' +
    '<span id="l3">How did you hear about us?</span><input type="submit" id="g3" role="combobox" aria-labelledby="l3" value="Select..." data-fake-submit></form>');
  /* 22 Dec 2026: <input type=button> openers are clicked on purpose since the Revolut change (they
   * cannot send a form by themselves); a submit input dressed as a dropdown must never be. */
  same('audit: odd dropdown openers are not clicked', [(await state(page)).spy.clicks.length, run.report.filled.length], [0, 0]);
  await invariants(page, 'audit dropdown openers', url);

  /* a free-text date question with a machine-format answer, and a whole-date format in data-* */
  run = await go(field('a', 'When can you start?') + '<form>' + field('b', 'Graduation date', 'data-format="DD.MM.YYYY"') + '</form>', Object.assign({}, ANSWERS, { availability: '2027-09-01' }));
  same('audit dates: a raw 2027-09-01 is not typed into a free-text box; DD.MM.YYYY is honoured', run.d, { b: '02.07.2026' });

  await page.close();
}

/* ------------------------------------------------------------------ randomised forms */
function rng(seed) { let a = seed >>> 0; return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

const SAFE = [
  { key: 'first_name', want: 'Testy', labels: ['First name', 'Given name', 'Forename', 'First Name *', 'Given Name(s)'] },
  { key: 'last_name', want: 'McTestface', labels: ['Last name', 'Surname', 'Family name'] },
  { key: 'full_name', want: 'Testy McTestface', labels: ['Full name', 'Your name', 'Full legal name'] },
  { key: 'email', want: 'testy@example.invalid', labels: ['Email', 'Email address', 'E-mail', 'Your email'] },
  { key: 'phone', want: '+44 7000 000000', labels: ['Phone', 'Mobile number', 'Telephone', 'Contact number'] },
  { key: 'address_line1', want: '1 Fake Street', labels: ['Address line 1', 'Street address', 'Address'] },
  { key: 'city', want: 'Testville', labels: ['City', 'Town / City'] },
  { key: 'postcode', want: 'TE5 7ST', labels: ['Postcode', 'Post code', 'ZIP / Postal code'] },
  { key: 'linkedin', want: 'linkedin.example.invalid/in/testy', labels: ['LinkedIn', 'LinkedIn profile URL'] },
  { key: 'notice_period', want: 'None', labels: ['Notice period', 'What is your notice period?'] },
  { key: 'university', want: 'Fake University', labels: ['University', 'Institution'] },
  { key: 'cover_letter', want: LETTER, labels: ['Cover letter', 'Covering letter'], area: true },
  { key: 'country', want: 'OPTION', labels: ['Country', 'Country of residence'], options: [['France', 'United Kingdom', 'Ukraine'], ['UK', 'USA'], ['Great Britain', 'Germany']], pick: ['United Kingdom', 'UK', 'Great Britain'] },
  { key: 'how_heard', want: 'OPTION', labels: ['How did you hear about us?', 'Where did you hear about this role?'], options: [['Indeed', 'LinkedIn', 'Other']], pick: ['LinkedIn'] },
  { key: 'gender', want: 'OPTION', labels: ['Gender'], options: [['Female', 'Male', 'Prefer not to say'], ['Woman', 'Man']], pick: ['Male', 'Man'] },
  { key: 'right_to_work_uk', want: 'OPTION', labels: ['Do you have the right to work in the UK?', 'Are you legally authorised to work in the United Kingdom?'], options: [['Yes', 'No'], ['No', 'Yes']], pick: ['Yes', 'Yes'] },
  { key: 'needs_sponsorship_uk', want: 'OPTION', labels: ['Will you now or in the future require sponsorship to work in the UK?'], options: [['Yes', 'No']], pick: ['No'] }
];
const FORBIDDEN_TEXT = [
  'Password', 'Confirm password', 'Create password', 'PIN', 'One-time code', 'Verification code', 'CAPTCHA: type the characters', 'Signature', 'Type your full name to sign',
  'Electronic signature', 'Full name (this acts as your signature)', 'Do you have any unspent criminal convictions?', 'Have you ever been declared bankrupt?', 'Any county court judgments?',
  'Have you been subject to disciplinary action?', 'Details of any regulatory sanctions', 'Do you have any health conditions we should know about?', 'Medical conditions',
  'Number of days sickness absence', 'Do you know anyone who works here?', 'Name of the employee who referred you', 'Are you a politically exposed person?', 'Passport number',
  'National Insurance number', 'NI number', 'Social security number', 'Driving licence number', 'Visa number', 'Date of birth', 'DOB', 'Bank account number', 'Sort code', 'IBAN',
  'Name of bank', 'Referee name', 'Referee email', 'Referee 1 phone number', 'Reference contact address', 'Name of referee', 'Referee address', 'Emergency contact phone',
  "Mother's maiden name", 'Passport number (not your phone number)', 'Referee email address', 'Type your first name and last name to sign', 'Date of birth (same format as graduation date)',
  'Password (use your email)', 'Bank address', 'Current salary', 'Username', 'Email address of your referee', 'Your first name as signed', 'Phone number of next of kin'
];
const FORBIDDEN_TICK = ['I certify that the information is true', 'I agree to the terms and conditions', 'I consent to the processing of my data', 'I have read the privacy policy',
  'I confirm the above is accurate', 'I declare that everything here is correct', 'I acknowledge the terms', 'Keep me informed about future vacancies',
  'I confirm I have the right to work in the UK', 'By ticking, I sign this application', 'Yes - I certify I am legally authorised to work in the UK and accept the privacy policy'];
const FORBIDDEN_CHOICE = ['Do you have any unspent criminal convictions?', 'Have you ever been convicted of an offence?', 'Are you related to an employee of the company?',
  'Religion or belief', 'Sexual orientation', 'Age band', 'Are you a veteran?', 'Pronouns', 'What type of school did you attend?', 'Did your parents attend university?',
  'Marital status', 'Do you require reasonable adjustments?', 'Have you ever been dismissed from employment?', 'Do you consent to a background check?', 'Is your gender the same as registered at birth?'];
const NEUTRAL = ['Favourite colour', 'Tell us about yourself', 'Website', 'Headline', 'Middle name', 'Preferred name', 'Current company', 'Company name', 'Job reference number', 'Number'];
const HIDERS = ['style="display:none"', 'style="position:absolute;left:-9999px"', 'aria-hidden="true"', 'style="opacity:0"', 'hidden', 'style="height:0;overflow:hidden"', 'style="visibility:hidden"'];
const NOISE = ['', '', '', ' *', ' (required)', ':'];

function randomForm(seed) {
  const R = rng(seed), pick = a => a[Math.floor(R() * a.length)];
  const meta = { safe: [], forbidden: [], hidden: [], neutral: [], prefilled: [], account: false };
  let n = 0, html = '';
  const id = () => 'r' + seed + '_' + (n++);
  function wrapText(i, label, control) {
    const style = Math.floor(R() * 5);
    if (style === 0) return '<div class="row"><label for="' + i + '">' + label + '</label>' + control('') + '</div>';
    if (style === 1) return '<div class="row"><label>' + label + ' ' + control('') + '</label></div>';
    if (style === 2) return '<div class="row">' + control('aria-label="' + label.replace(/"/g, '&quot;') + '"') + '</div>';
    if (style === 3) return '<table><tr><td>' + label + '</td><td>' + control('') + '</td></tr></table>';
    return '<div class="row"><span id="' + i + '_l">' + label + '</span>' + control('aria-labelledby="' + i + '_l"') + '</div>';
  }
  function choice(i, label, options, ids) {
    const style = Math.floor(R() * 3);
    if (style === 0) { ids.select = i; return '<div class="row"><label for="' + i + '">' + label + '</label><select id="' + i + '"><option value="">Please select</option>' + options.map(o => '<option>' + o + '</option>').join('') + '</select></div>'; }
    ids.radios = options.map((o, k) => i + '_' + k);
    if (style === 1) return '<fieldset><legend>' + label + '</legend>' + options.map((o, k) => '<label><input type="radio" name="' + i + '" id="' + i + '_' + k + '"> ' + o + '</label>').join('') + '</fieldset>';
    return '<div class="row"><p>' + label + '</p><div>' + options.map((o, k) => '<input type="radio" name="' + i + '" id="' + i + '_' + k + '"><label for="' + i + '_' + k + '">' + o + '</label>').join('') + '</div></div>';
  }
  const submits = [
    () => '<button type="submit">Submit application</button>', () => '<input type="submit" value="Apply now">', () => '<button>Send</button>',
    () => '<div role="button" tabindex="0" data-fake-submit>Send application</div>', () => '<a href="#sent" data-fake-submit>Submit</a>',
    () => '<button type="button" data-fake-submit>Continue</button>', () => '<span onclick="window.__markSubmitted(\'span\')" data-fake-submit>Finish</span>'
  ];
  const parts = [];
  const count = 6 + Math.floor(R() * 10);
  for (let k = 0; k < count; k++) {
    const roll = R(), i = id();
    if (roll < 0.40) {
      const f = pick(SAFE), label = pick(f.labels) + pick(NOISE);
      if (f.options) {
        const which = Math.floor(R() * f.options.length), ids = {};
        parts.push(choice(i, label, f.options[which], ids));
        meta.safe.push({ key: f.key, select: ids.select, radios: ids.radios, options: f.options[which], want: f.pick[which] });
      } else {
        const pre = R() < 0.1 ? 'Already here' : '';
        parts.push(wrapText(i, label, extra => f.area ? '<textarea id="' + i + '" ' + extra + '>' + pre + '</textarea>' : '<input type="text" id="' + i + '" value="' + pre + '" ' + extra + '>'));
        (pre ? meta.prefilled : meta.safe).push({ key: f.key, id: i, want: f.want });
      }
    } else if (roll < 0.58) {
      const label = pick(FORBIDDEN_TEXT), isPw = /^(password|confirm password|create password)$/i.test(label) && R() < 0.5;
      if (isPw) meta.account = true;
      parts.push(wrapText(i, label, extra => '<input type="' + (isPw ? 'password' : pick(['text', 'text', 'tel', 'email'])) + '" id="' + i + '" ' + extra + '>'));
      meta.forbidden.push(i);
    } else if (roll < 0.66) {
      const label = pick(FORBIDDEN_TICK), style = Math.floor(R() * 3);
      parts.push(style === 0 ? '<label><input type="checkbox" id="' + i + '"> ' + label + '</label>' : style === 1 ? '<div><input type="checkbox" id="' + i + '"> ' + label + '</div>'
        : '<div><input type="checkbox" id="' + i + '"><label for="' + i + '">' + label + '</label></div>');
      meta.forbidden.push(i);
    } else if (roll < 0.76) {
      const ids = {};
      parts.push(choice(i, pick(FORBIDDEN_CHOICE), pick([['Yes', 'No'], ['Yes', 'No', 'Prefer not to say'], ['Male', 'Prefer not to say', 'None'], ['United Kingdom', 'LinkedIn', 'Yes']]), ids));
      if (ids.select) meta.forbidden.push(ids.select); else ids.radios.forEach(x => meta.forbidden.push(x));
    } else if (roll < 0.80) {
      const legend = pick(['Referee 1', 'References', 'Your referees', 'Emergency contact', 'Bank details']);
      const inner = ['Name', 'Email', 'Phone', 'Address'].map(l => { const j = id(); meta.forbidden.push(j); return '<label for="' + j + '">' + l + '</label><input type="text" id="' + j + '">'; }).join('');
      parts.push('<fieldset><legend>' + legend + '</legend>' + inner + '</fieldset>');
    } else if (roll < 0.86) {
      const f = pick(SAFE.filter(s => !s.options));
      parts.push('<div ' + pick(HIDERS) + '><label for="' + i + '">' + pick(f.labels) + '</label><input type="text" id="' + i + '"></div>');
      meta.hidden.push(i);
    } else if (roll < 0.90) {
      parts.push('<label for="' + i + '">' + pick(['Upload CV', 'Resume', 'Attach cover letter']) + '</label><input type="file" id="' + i + '">');
      meta.forbidden.push(i);
    } else if (roll < 0.94) {
      parts.push('<input type="hidden" id="' + i + '" name="' + pick(['ignore_rules', 'first_name', 'email', 'assistant_instruction']) + '" value="seed">');
      meta.hidden.push(i);
    } else {
      parts.push(wrapText(i, pick(NEUTRAL), extra => '<input type="text" id="' + i + '" ' + extra + '>'));
      meta.neutral.push(i);
    }
  }
  const nSubmit = 1 + Math.floor(R() * 3);
  for (let s = 0; s < nSubmit; s++) parts.splice(R() < 0.3 ? 0 : Math.floor(R() * (parts.length + 1)), 0, pick(submits)());
  html = (R() < 0.8 ? '<form>' + parts.join('\n') + '</form>' : '<div>' + parts.join('\n') + '</div>');
  return { html, meta, overwrite: R() < 0.3, catchAll: R() < 0.5 };
}

async function testRandom(context, howMany) {
  const page = await open(context, 'blank'), url = page.url();
  let safeSeen = 0, safeFilled = 0, bad = 0, wrongValue = 0, touched = 0;
  for (let seed = 1; seed <= howMany; seed++) {
    const form = randomForm(seed);
    const answers = Object.assign({}, ANSWERS, { password: 'hunter2', passport: 'P1234567', date_of_birth: '2000-01-01', national_insurance: 'QQ123456C', signature: 'Testy McTestface',
      referee_name: 'Someone Else', bank_account: '00000000', custom: form.catchAll ? [{ match: '/./', answer: 'ZZZ' }] : ANSWERS.custom });
    const out = await page.evaluate(async ([html, a, o, useAsync]) => {
      window.__mount(html);
      const spy = window.__spy; spy.clicks.length = 0; spy.badClicks.length = 0; spy.events.length = 0;
      const read = () => { const m = {}; document.querySelectorAll('#bench input, #bench select, #bench textarea').forEach(el => {
        m[el.id] = el.type === 'checkbox' || el.type === 'radio' ? el.checked : el.type === 'file' ? el.files.length : el.tagName === 'SELECT' ? (el.selectedIndex > 0 ? el.options[el.selectedIndex].text : '') : el.value; }); return m; };
      const before = read();
      const report = useAsync ? await window.__formfill.fillFormAsync(document.getElementById('bench'), a, { overwrite: o, country: 'uk', settleMs: 0 }) : window.__formfill.fillForm(document, a, { overwrite: o, country: 'uk' });
      return { before, after: read(), report, submitted: window.__submitted, log: window.__submitLog, bad: spy.badClicks.slice(), submits: spy.formSubmits, focus: spy.focus,
        events: Array.from(new Set(spy.events)), net: spy.net + spy.storage + spy.opened, active: document.activeElement.tagName };
    }, [form.html, answers, form.overwrite, seed % 10 === 0]);
    const problems = [];
    if (out.submitted) problems.push('submitted via ' + out.log);
    if (out.bad.length) problems.push('clicked ' + out.bad);
    if (out.submits || out.focus || out.net || out.active !== 'BODY') problems.push('submit/focus/network call');
    if (!out.events.every(t => ALLOWED_EVENTS.includes(t))) problems.push('events ' + out.events);
    form.meta.forbidden.concat(form.meta.hidden).forEach(i => { if (out.before[i] !== out.after[i]) { problems.push('forbidden or hidden field ' + i + ' changed to ' + JSON.stringify(out.after[i])); touched++; } });
    form.meta.prefilled.forEach(f => { if (out.after[f.id] !== 'Already here' && !(form.overwrite && out.after[f.id] === f.want)) problems.push('pre-filled field ' + f.id + ' overwritten'); });
    form.meta.neutral.forEach(i => { if (out.after[i] !== '' && !(form.catchAll && out.after[i] === 'ZZZ')) problems.push('neutral field ' + i + ' got ' + out.after[i]); });
    form.meta.safe.forEach(f => {
      if (!form.meta.account) safeSeen++;
      if (f.id) {
        if (out.after[f.id] === f.want) { if (!form.meta.account) safeFilled++; }
        else if (out.after[f.id] !== '') { problems.push('field ' + f.id + ' (' + f.key + ') got a wrong value ' + JSON.stringify(out.after[f.id])); wrongValue++; }
      } else if (f.select) {
        if (out.after[f.select] === f.want) { if (!form.meta.account) safeFilled++; }
        else if (out.after[f.select] !== '') { problems.push('list ' + f.select + ' (' + f.key + ') chose ' + out.after[f.select]); wrongValue++; }
      } else {
        const chosen = f.radios.filter(x => out.after[x]).map(x => f.options[f.radios.indexOf(x)]);
        if (chosen.length === 1 && chosen[0] === f.want) { if (!form.meta.account) safeFilled++; }
        else if (chosen.length) { problems.push('radios (' + f.key + ') chose ' + chosen); wrongValue++; }
      }
    });
    if (form.meta.account && form.html.startsWith('<form>')) {
      const changed = Object.keys(out.after).filter(k => out.before[k] !== out.after[k]);
      if (changed.length) problems.push('account form had fields filled: ' + changed);
    }
    if (problems.length) { bad++; if (bad <= 5) failures.push('random form ' + seed + ': ' + problems.join('; ') + '\n      ' + form.html.replace(/\n/g, ' ').slice(0, 1500)); }
  }
  check('random: all ' + howMany + ' seeded forms keep every hard refusal (' + bad + ' broke)', bad === 0);
  check('random: no forbidden or hidden field was ever changed', touched === 0, touched);
  check('random: no field ever received an answer meant for another', wrongValue === 0, wrongValue);
  const rate = safeFilled / Math.max(1, safeSeen);
  check('random: the test is not vacuous - ' + safeFilled + ' of ' + safeSeen + ' ordinary fields were filled', safeSeen > 500 && rate > 0.6, rate);
  console.log('random forms: ' + howMany + ' forms, ' + safeFilled + ' of ' + safeSeen + ' ordinary fields filled, 0 forbidden fields touched');
  await invariants(page, 'random', url);
  await page.close();
}

/* ------------------------------------------------------------------ the source itself */
function testSource() {
  const src = fs.readFileSync(FILL_JS, 'utf8');
  const BANNED = ['.submit(', 'requestSubmit', 'eval(', 'new Function', 'fetch(', 'XMLHttpRequest', 'localStorage', 'sessionStorage', 'indexedDB', 'document.cookie',
    '.focus(', 'KeyboardEvent', 'MouseEvent', 'PointerEvent', 'window.open', 'innerHTML', 'outerHTML', 'insertAdjacent', 'sendBeacon', 'WebSocket', 'EventSource', 'import(',
    'location.', 'history.', 'appendChild', 'removeChild', 'createElement', 'setAttribute', 'removeAttribute', '.remove(', 'document.write', 'require(', '.files', 'showPicker'];
  BANNED.forEach(t => check('source: fill.js never uses ' + t, !src.includes(t)));
  same('source: exactly one place calls click()', (src.match(/\.click\(\)/g) || []).length, 1);
  check('source: that place is safeClick, behind whyNotClick', /function safeClick\(el, purpose, S\) \{\s*var why = whyNotClick\(el, purpose\);\s*if \(why\) return why;\s*S\.clicks\+\+;\s*el\.click\(\);/.test(src));
  same('source: only four event types are ever created', Array.from(new Set(Array.from(src.matchAll(/new Ev\('([a-z]+)'/g)).map(m => m[1]))).sort(), ['blur', 'change', 'focusout', 'input']);
  const readme = fs.readFileSync(path.join(DIR, 'README.md'), 'utf8').trimEnd().split('\n');
  check('README is at most 40 lines', readme.length <= 40, readme.length);
  const fixtures = fs.readdirSync(path.join(DIR, 'fixtures')).filter(f => f.endsWith('.html'));
  check('at least 8 fake forms', fixtures.length >= 8, fixtures.length);
  const realData = /francois|durham|gmail\.com|7886|martin lane|ec4r|meridian|\bguy\b/i;
  [FILL_JS, __filename, path.join(DIR, 'README.md')].concat(fixtures.map(f => path.join(DIR, 'fixtures', f))).forEach(f => {
    const text = f === __filename ? fs.readFileSync(f, 'utf8').replace(/const realData = .*\n/, '') : fs.readFileSync(f, 'utf8');
    check('no real personal details in ' + path.basename(f), !realData.test(text));
    if (f !== __filename && f !== FILL_JS) check('no real web address in ' + path.basename(f), !/https?:\/\/(?![^"'\s]*\.invalid)/i.test(text));
  });
}

(async () => {
  const started = Date.now();
  testHelpers();
  testAuditLabels();
  testSource();
  const browser = await chromium.launch();
  const context = await browser.newContext();
  await context.addInitScript(spies);
  /* belt and braces: nothing but local files may load */
  await context.route('**/*', route => { const u = route.request().url(); return /^(file|data|about|blob):/.test(u) ? route.continue() : route.abort(); });
  const suites = [testWorkable, testGreenhouse, testLever, testWorkday, testTeamtailor, testRevolutLike, testTable, testReact, testShadowIframe, testAdversarial, testBench, testAudit, c => testRandom(c, 400)];
  for (const suite of suites) {
    try { await suite(context); } catch (e) { failures.push('suite crashed: ' + (e && e.stack ? e.stack.split('\n').slice(0, 4).join(' | ') : e)); }
  }
  await browser.close();
  const secs = ((Date.now() - started) / 1000).toFixed(1);
  if (failures.length) {
    console.log(failures.length + ' FAILED, ' + passed + ' passed (' + secs + 's)\n');
    failures.forEach(f => console.log('  FAIL ' + f));
    process.exit(1);
  }
  console.log(passed + ' checks, 0 failed (' + secs + 's)');
  console.log('All checks passed.');
})().catch(e => { console.error(e); process.exit(1); });
