/* Browser tests for the job search page.
 *
 *     node scripts/page/test_page.js
 *
 * Everything here runs against local files and a fake host (fake_claude.js).
 * No job site, no employer, no real saved data and no real mail is touched.
 */
"use strict";
const { chromium } = require("playwright");
const { execFileSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "jobpage-"));
const FAKE = fs.readFileSync(path.join(__dirname, "fake_claude.js"), "utf8");
const failures = [];
let checks = 0;

function check(name, cond, detail) {
  checks++;
  if (!cond) failures.push(name + (detail !== undefined ? "  [" + String(detail).slice(0, 300) + "]" : ""));
}
function iso(offsetDays, time) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const p = (n) => (n < 10 ? "0" + n : "" + n);
  const s = d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
  return time ? s + "T" + time : s;
}
function job(n, over) {
  return Object.assign({
    key: "k" + String(n).padStart(4, "0"), id: "src:" + n, role: "Analyst " + n, company: "Firm " + n,
    place: "London, UK", url: "https://example.invalid/job/" + n, why: "Real estate, investment",
    tier: "main", held_reason: "", score: 9 - n * 0.1, fresh: "Posted today", stale: false,
    status: "shortlisted", events: [], applied_on: ""
  }, over || {});
}
const BASE = {
  day: "2026-12-15", generated: "15 Dec, 07:12", apply_trigger: "trig_TEST", mail: "off",
  jobs: [job(1), job(2), job(3), job(4, { tier: "held", held_reason: "Starts now - your MSc runs to August 2027" }), job(5, { tier: "held", held_reason: "Needs CFA" })]
};

let pageCount = 0;
function buildPage(data) {
  const dataFile = path.join(TMP, "data" + ++pageCount + ".json");
  const out = path.join(TMP, "page" + pageCount + ".html");
  fs.writeFileSync(dataFile, JSON.stringify(data));
  execFileSync("python3", [path.join(ROOT, "scripts", "render_page.py"), "--data", dataFile, "--out", out]);
  return out;
}

async function open(browser, data, opts, ctxOpts) {
  const context = await browser.newContext(Object.assign({ viewport: { width: 390, height: 800 } }, ctxOpts || {}));
  await context.grantPermissions(["clipboard-read", "clipboard-write"]).catch(() => {});
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.g|net::ERR|Failed to load resource/.test(m.text())) errors.push("console: " + m.text()); });
  page.on("dialog", (d) => { errors.push("dialog: " + d.message()); d.dismiss().catch(() => {}); });
  // No test may reach the network: the page must work from the file alone.
  await context.route("**/*", (route) => {
    const u = route.request().url();
    if (u.startsWith("file:")) return route.continue();
    return route.abort();
  });
  await page.addInitScript("window.__FAKE_OPTS = " + JSON.stringify(opts || {}) + ";\n" + FAKE);
  await page.goto("file://" + buildPage(data));
  await page.waitForTimeout(60);
  return { page, context, errors };
}
const txt = (page, sel) => page.locator(sel).allInnerTexts();
const count = (page, sel) => page.locator(sel).count();
async function tab(page, t) { await page.click("#tab-" + t); }
async function close(h, name) {
  check(name + ": no script errors", h.errors.length === 0, h.errors.join(" | "));
  await h.context.close();
}
const fake = (page, fn, arg) => page.evaluate(fn, arg);
const settle = (page) => page.waitForTimeout(80);
// Two actions in a row are blocked for 700 ms on purpose (the double-tap guard).
const pastGuard = (page) => page.waitForTimeout(760);

async function main() {
  const browser = await chromium.launch();
  let h, page;

  // ------------------------------------------------------------ 1. first paint
  h = await open(browser, BASE); page = h.page;
  check("title", (await page.title()) === "Job search");
  check("to do shows main jobs", (await count(page, "#list-todo .card")) === 3);
  check("held section counts", (await page.innerText("#held-count")) === "Held back · 2");
  check("held is collapsed at rest", !(await page.locator("#held").evaluate((d) => d.open)));
  check("tab counts", (await txt(page, ".tabs .count")).join(",") === "3,0,0");
  check("best match first", (await page.locator("#list-todo .card h3").first().innerText()) === "Analyst 1");
  check("meta line", /Updated 15 Dec, 07:12 . Mail watch off/.test(await page.innerText("#meta")));
  check("apply enabled once data is live", await page.locator("#list-todo .card .btn.primary").first().isEnabled());
  check("note hidden when all is well", await page.locator("#note").isHidden());
  check("next-up hidden with no dates", await page.locator("#next").isHidden());
  check("view link is https and opens outside", (await page.locator("#list-todo a.link").first().getAttribute("href")) === "https://example.invalid/job/1" &&
    (await page.locator("#list-todo a.link").first().getAttribute("rel")) === "noopener noreferrer");
  check("no sideways scroll at phone width", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

  // --------------------------------------------------------------- 2. apply ok
  await page.locator("#list-todo .card .btn.primary").first().click();
  await settle(page);
  let f = await fake(page, () => ({ docs: __fake.docs, fired: __fake.fired, comments: __fake.comments }));
  check("apply writes one state doc", Object.keys(f.docs).join() === "state/k0001");
  check("apply records preparing", f.docs["state/k0001"].status === "preparing" && f.docs["state/k0001"].id === "src:1" && f.docs["state/k0001"].by === "you");
  check("apply fires the task once", f.fired.length === 1 && f.fired[0].tool === "fire_trigger" && f.fired[0].server === "Claude Code Remote");
  check("fire carries the task id and the job key", f.fired[0].input.trigger_id === "trig_TEST" && /^APPLY k0001 \| Firm 1 \| Analyst 1$/.test(f.fired[0].input.text));
  check("signal saved as fired", f.docs["state/k0001"].signal === "fired");
  check("no comment sent when the task fired", f.comments.length === 0);
  check("card left To do", (await count(page, "#list-todo .card")) === 2);
  check("counts follow", (await txt(page, ".tabs .count")).join(",") === "2,1,0");
  check("toast says on it", /On it/.test(await page.innerText("#toast")));
  await tab(page, "doing");
  check("doing shows getting ready", /Getting ready/.test(await page.innerText("#list-doing .card")));
  check("doing explains the wait in a line", /You'll get an alert/.test(await page.innerText("#list-doing .card")));

  // ---------------------------------------------------- 3. the pack arrives
  const pdfBytes = []; for (let i = 0; i < 700; i++) pdfBytes.push((i * 7) % 256);
  const b64 = Buffer.from(pdfBytes).toString("base64");
  await fake(page, (a) => {
    __fake.put("files/k0001-cv-0", { i: 0, n: 2, b64: a.b64.slice(0, 400) });
    __fake.put("files/k0001-cv-1", { i: 1, n: 2, b64: a.b64.slice(400) });
    __fake.put("packs/k0001", {
      id: "src:1", built_at: "2026-12-15T08:00:00Z", cv_name: "Francois Guy CV - Firm 1", cv_parts: 2,
      letter_text: "Dear Hiring Team,\n\nI am writing <b>plainly</b>.\n\nFrancois Guy", letter_parts: 0,
      answers: [{ q: "Phone", a: "+44 0000 000000" }, { q: "Right to work in the UK?", a: "Yes" }, { q: "<i>odd</i>", a: "<script>window.__xss=1</script>" }],
      flags: ["Referees: add two yourself", "Tick the declaration yourself"], link: "https://example.invalid/apply/1"
    });
  }, { b64 });
  await settle(page);
  let cardText = await page.innerText("#list-doing .card");
  check("pack flips the card to ready", /Ready to send/.test(cardText));
  check("pack shows numbered steps", (await count(page, "#list-doing .steps .n")) === 4);
  check("flags are listed for him", /Referees: add two yourself/.test(cardText) && /Left for you/.test(cardText));
  check("open application link is the pack link", (await page.locator("#list-doing .steps a.btn").getAttribute("href")) === "https://example.invalid/apply/1");
  await page.locator("#list-doing .steps details summary", { hasText: "Form answers (3)" }).click();
  check("answers render as text, not markup", (await count(page, "#list-doing .answers i")) === 0 && (await page.evaluate(() => window.__xss)) === undefined);
  check("letter markup is shown literally", (await count(page, "#list-doing .letter b")) === 0);
  await page.locator("#list-doing .answers .btn").first().click();
  await settle(page);
  check("copy puts the answer on the clipboard", (await page.evaluate(() => navigator.clipboard.readText()).catch(() => "ERR")) === "+44 0000 000000");
  await page.locator("#list-doing .btn", { hasText: "Copy cover letter" }).click();
  await settle(page);
  check("copy letter copies the whole letter", /^Dear Hiring Team,\n\nI am writing <b>plainly<\/b>\.\n\nFrancois Guy$/.test(await page.evaluate(() => navigator.clipboard.readText()).catch(() => "ERR")));
  await page.locator("#list-doing .btn", { hasText: "Download CV" }).click();
  await settle(page);
  f = await fake(page, () => __fake.saves);
  check("download saves one pdf", f.length === 1 && f[0].filename === "Francois_Guy_CV_-_Firm_1.pdf", f[0] && f[0].filename);
  check("download joins the parts byte for byte", f[0] && f[0].size === 700 && f[0].bytes.every((b, i) => b === pdfBytes[i]));
  check("answers stay open after another change", await page.locator("#list-doing .steps details", { hasText: "Form answers" }).evaluate((d) => d.open));
  check("no CV picture in the pack: no See CV", (await count(page, "#list-doing .cvdetails")) === 0);

  // ------------------------------------------------- 3b. see the CV on the page
  const jpg = "/9j/4AAQSkZJRgABAQEABAAEAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAvACIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD1/UvF1hpt/LZT2+pPJHjJg025lU5AIw6RlT17Gqa+MtLlYbrbxBleyaPe/riIVY1a48Qx6lItjpukzWw27HuNSkiduBnKiFgOc/xH19hCt94oYcaDoZ9f+JzN/wDI1AEq+K9KXpD4h/HRL4/+0qmt/F2mT3MNslvrIeVxGpl0e7Rck45ZowFHuSAO9Vvtvikn/kAaH/4Opf8A5GqW2ufEjXcIn0PRo4i6iR49XkdlXPJCm3G4gdBkZ9RQB0dFFFAFK4H+kHOTwOADTMoMZEmfXJ5/SnzKftW4ALgDDlc1KHkYgCRSfp/9agCBTGCMCTk9yf8ACpl2Fxt2gZ96dmX+/wD+O/8A1qT5vMXO88jnZgUAWKKKKAOF8QXxi165i/tnxLbfd/dWWiieIfIPuv8AZX3e/wAxwcjjGBTj1Zjw/ibxuD/s+Hh/8hV30lu8kjN5pUcYAA4oFs4/5bZ+qCgDhP7UGf8AkbPG2PT/AIRz/wC4qs2GpK+o2qDxL4xm3SoPLn0Hy435HDt9jXap7ncMDPI612YgI/jB+qCnLEQRllOPRQKAJaKKKAP/2Q==";
  await fake(page, (a) => {
    __fake.put("files/k0001-cvimg-0", { i: 0, n: 2, built_at: "2026-12-15T08:00:00Z", b64: a.jpg.slice(0, 600) });
    __fake.put("files/k0001-cvimg-1", { i: 1, n: 2, built_at: "2026-12-15T08:00:00Z", b64: a.jpg.slice(600) });
    __fake.put("packs/k0001", Object.assign({}, __fake.docs["packs/k0001"], { cv_preview_parts: 2, cv_preview_bytes: a.size }));
  }, { jpg, size: Buffer.from(jpg, "base64").length });
  await settle(page);
  check("See CV appears once the pack has a picture", (await count(page, "#list-doing .cvdetails summary")) === 1);
  check("the picture is not fetched until asked", (await count(page, "#list-doing .cvimg")) === 0);
  await page.locator("#list-doing .cvdetails summary", { hasText: "See CV" }).click();
  await page.waitForSelector("#list-doing .cvimg", { timeout: 5000 }).catch(() => {});
  check("See CV shows the picture", (await count(page, "#list-doing .cvimg")) === 1);
  check("the picture decodes", await page.locator("#list-doing .cvimg").evaluate((im) => im.complete && im.naturalWidth > 0).catch(() => false));
  check("the picture is a data image, not a link out", /^data:image\/jpeg;base64,/.test(await page.locator("#list-doing .cvimg").getAttribute("src") || ""));
  await fake(page, () => __fake.put("state/k0001", Object.assign({}, __fake.docs["state/k0001"], { at: "2026-12-15T09:00:00Z" })));
  await settle(page);
  check("the CV stays open after another change", (await count(page, "#list-doing .cvimg")) === 1);
  await page.locator("#list-doing .cvdetails").evaluate((d) => { if (d.open) d.querySelector("summary").click(); });
  await fake(page, (a) => {
    __fake.put("files/k0001-cvimg-1", { i: 1, n: 2, built_at: "OLD", b64: a.jpg.slice(600) });
    __fake.put("packs/k0001", Object.assign({}, __fake.docs["packs/k0001"], { built_at: "B9", cv_preview_parts: 2, cv_preview_bytes: a.size }));
  }, { jpg, size: Buffer.from(jpg, "base64").length });
  await settle(page);
  await page.locator("#list-doing .cvdetails").evaluate((d) => { if (!d.open) d.querySelector("summary").click(); });
  await settle(page);
  check("pieces from an older build are not shown", (await count(page, "#list-doing .cvimg")) === 0 && /Couldn.t show the CV/.test(await page.innerText("#list-doing .cvview")), await page.innerText("#list-doing .cvdetails").catch(() => "none") + " open=" + await page.locator("#list-doing .cvdetails").evaluate((d) => d.open).catch(() => "?"));
  await page.locator("#list-doing .cvdetails").evaluate((d) => { if (d.open) d.querySelector("summary").click(); });
  await fake(page, (a) => {
    __fake.put("files/k0001-cvimg-0", { i: 0, n: 2, built_at: "B10", b64: a.jpg.slice(0, 600) });
    __fake.del("files/k0001-cvimg-1");
    __fake.put("packs/k0001", Object.assign({}, __fake.docs["packs/k0001"], { built_at: "B10", cv_preview_parts: 2 }));
  }, { jpg });
  await settle(page);
  await page.locator("#list-doing .cvdetails").evaluate((d) => { if (!d.open) d.querySelector("summary").click(); });
  await settle(page);
  check("a missing piece says so", /isn't there yet/.test(await page.innerText("#list-doing .cvview")), await page.innerText("#list-doing .cvdetails").catch(() => "none"));
  await page.locator("#list-doing .cvdetails").evaluate((d) => { if (d.open) d.querySelector("summary").click(); });
  await fake(page, () => { const p = Object.assign({}, __fake.docs["packs/k0001"]); delete p.cv_preview_parts; delete p.cv_preview_bytes; __fake.put("packs/k0001", p); });
  await settle(page);

  // ------------------------------------------------------------ 4. I sent it
  await pastGuard(page);
  await page.locator("#list-doing .btn.primary", { hasText: "I sent it" }).click();
  await settle(page);
  f = await fake(page, () => __fake.docs["state/k0001"]);
  check("sent is recorded with today's date", f.status === "submitted" && f.applied_on === iso(0));
  check("sent card says Sent", /Sent \d+ \w{3}/.test(await page.innerText("#list-doing .card")));
  check("undo offered", /Undo/.test(await page.innerText("#toast")));
  await page.click("#toast button");
  await settle(page);
  f = await fake(page, () => __fake.docs["state/k0001"]);
  check("undo puts it back to ready", f.status === "tailored" && f.applied_on === "");
  await pastGuard(page);
  await page.locator("#list-doing .btn.primary", { hasText: "I sent it" }).click();
  await settle(page);

  // ------------------------------------------------- 5. updates, dates, next up
  await page.selectOption("#move-k0001", "acknowledged");
  await settle(page);
  check("update select moves the stage", (await fake(page, () => __fake.docs["state/k0001"].status)) === "acknowledged");
  await page.locator("#list-doing .btn", { hasText: "Add a date" }).click();
  check("date field takes focus", await page.evaluate(() => document.activeElement && document.activeElement.id === "date-k0001"));
  await page.locator("#list-doing form .btn", { hasText: "Save" }).click();
  check("no date, no save", /Pick a date first/.test(await page.innerText("#toast")));
  await page.fill("#date-k0001", iso(1));
  await page.fill("#time-k0001", "14:00");
  // Something arrives from Claude while he is typing: the form must not be torn down.
  await fake(page, () => __fake.put("state/k0002", { id: "src:2", status: "skipped", at: "x", by: "claude" }));
  await settle(page);
  check("typing survives an outside change", (await page.inputValue("#date-k0001")) === iso(1) && (await page.inputValue("#time-k0001")) === "14:00");
  await page.locator("#list-doing form .btn", { hasText: "Save" }).click();
  await settle(page);
  f = await fake(page, () => __fake.docs["state/k0001"]);
  check("event saved", f.events.length === 1 && f.events[0].kind === "interview" && f.events[0].when === iso(1, "14:00"));
  check("an interview date moves the stage to interview", f.status === "interview");
  check("next up appears", !(await page.locator("#next").isHidden()) && /Tomorrow 14:00/.test(await page.innerText("#next")) && /Interview . Firm 1/.test(await page.innerText("#next")));
  await fake(page, (d) => __fake.put("state/k0003", { id: "src:3", status: "test", at: "x", by: "claude", events: [
    { kind: "test", when: d.today, detail: "Do it by then", source: "mail" },
    { kind: "interview", when: d.past, detail: "", source: "mail" },
    { kind: "interview", when: d.far, detail: "", source: "mail" },
    { kind: "interview", when: "2026-02-31", detail: "", source: "mail" },
    { kind: "party", when: d.today, detail: "", source: "mail" },
    "nonsense", null
  ] }), { today: iso(0), past: iso(-2), far: iso(40) });
  await settle(page);
  let next = await txt(page, "#next-list li");
  check("next up: today first, past, far-off and invalid dates left out", next.length === 2 && /^Today/.test(next[0]) && /Test . Firm 3/.test(next[0]) && /^Tomorrow/.test(next[1]), next.join(" / "));
  check("today is marked", (await count(page, "#next-list li.today")) === 1);
  check("claude's change to job 2 moved it to done", (await txt(page, ".tabs .count")).join(",") === "0,2,1");
  await page.locator('#list-doing .card[data-key="k0001"] .events .btn', { hasText: "Remove" }).click();
  await settle(page);
  check("event removed", (await fake(page, () => __fake.docs["state/k0001"].events.length)) === 0);

  // ----------------------------------------------------------------- 6. done
  await tab(page, "done");
  check("done lists the passed job", /Passed/.test(await page.innerText("#list-done .card")));
  await pastGuard(page);
  await page.locator("#list-done .btn", { hasText: "Put it back" }).click();
  await settle(page);
  check("put it back returns it to to do", (await fake(page, () => __fake.docs["state/k0002"].status)) === "shortlisted" && (await txt(page, ".tabs .count")).join(",") === "1,2,0");
  check("empty done says so", !(await page.locator("#empty-done").isHidden()));
  await tab(page, "doing");
  await page.selectOption("#move-k0001", "rejected");
  await settle(page);
  await tab(page, "done");
  check("a no is shown plainly", /^No\b/.test(await page.innerText("#list-done .card")));
  await close(h, "main flow");

  // ----------------------------------------------- 7. signal fallbacks, one each
  for (const c of [
    { name: "connector missing -> comment", opts: { mcpError: "server_not_connected" }, want: "commented", comments: 1 },
    { name: "not in manifest -> comment", opts: { mcpError: "not_in_manifest" }, want: "commented", comments: 1 },
    { name: "tool error -> comment", opts: { mcpError: "tool_error" }, want: "commented", comments: 1 },
    { name: "maybe delivered -> not sent twice", opts: { mcpError: "server_unavailable" }, want: "fired", comments: 0 },
    { name: "maybe delivered (upstream) -> not sent twice", opts: { mcpError: "upstream_error" }, want: "fired", comments: 0 },
    { name: "no connector, no session -> queued", opts: { use: { mcp: "null" }, canSend: "no_session" }, want: "queued", comments: 0 },
    { name: "nothing available -> queued", opts: { use: { mcp: "null", comments: "null" } }, want: "queued", comments: 0 },
    { name: "comment fails too -> queued", opts: { mcpError: "blocked_by_policy", commentError: "claude_unavailable" }, want: "queued", comments: 1 },
    { name: "capabilities never answer -> queued", opts: { use: { mcp: "never", comments: "never", downloads: "never" } }, want: "queued", comments: 0 },
    { name: "capabilities throw -> queued", opts: { use: { mcp: "throw", comments: "throw", downloads: "throw" } }, want: "queued", comments: 0 }
  ]) {
    h = await open(browser, BASE, c.opts); page = h.page;
    await page.locator("#list-todo .card .btn.primary").first().click();
    await settle(page);
    // A connection that never answers is waited for, briefly, before falling back.
    if (c.opts.use && c.opts.use.mcp === "never") await page.waitForTimeout(6300);
    f = await fake(page, () => ({ s: __fake.docs["state/k0001"], comments: __fake.comments.length }));
    check(c.name + ": signal", f.s && f.s.signal === c.want, f.s && f.s.signal);
    check(c.name + ": status still preparing", f.s && f.s.status === "preparing");
    check(c.name + ": comments sent", f.comments === c.comments, f.comments);
    if (c.want === "queued") {
      await tab(page, "doing");
      const t = await page.innerText("#list-doing .card");
      check(c.name + ": tells him when and how", /next check/.test(t) && /apply Firm 1/.test(t));
      await page.locator("#list-doing .btn", { hasText: "Copy:" }).click();
      await settle(page);
      check(c.name + ": copies the chat line", (await page.evaluate(() => navigator.clipboard.readText()).catch(() => "ERR")) === "apply Firm 1");
      await pastGuard(page);
      await page.locator("#list-doing .btn", { hasText: "Cancel" }).click();
      await settle(page);
      check(c.name + ": cancel returns it", (await fake(page, () => __fake.docs["state/k0001"].status)) === "shortlisted");
    }
    await close(h, c.name);
  }

  // ------------------------------------------------ 8. no trigger id baked in
  h = await open(browser, Object.assign({}, BASE, { apply_trigger: "" })); page = h.page;
  await page.locator("#list-todo .card .btn.primary").first().click();
  await settle(page);
  f = await fake(page, () => ({ fired: __fake.fired.length, comments: __fake.comments.length, s: __fake.docs["state/k0001"] }));
  check("no task id: nothing fired blind, comment used", f.fired === 0 && f.comments === 1 && f.s.signal === "commented");
  await close(h, "no trigger id");

  // --------------------------------------------------- 9. double tap protection
  h = await open(browser, BASE); page = h.page;
  await page.locator("#list-todo .card .btn.primary").first().dblclick();
  await settle(page);
  f = await fake(page, () => ({ keys: Object.keys(__fake.docs), fired: __fake.fired.length }));
  check("double tap applies to one job only", f.keys.join() === "state/k0001" && f.fired === 1, f.keys.join());
  await pastGuard(page);
  await page.locator("#list-todo .card .btn.quiet", { hasText: "Not for me" }).first().dblclick();
  await settle(page);
  f = await fake(page, () => Object.keys(__fake.docs).sort());
  check("double tap on Not for me passes on one job only", f.join() === "state/k0001,state/k0002", f.join());
  await pastGuard(page);
  await page.click("#held summary");
  await page.locator("#list-held .card .btn", { hasText: "Apply anyway" }).first().click();
  await settle(page);
  check("held job can still be applied to", (await fake(page, () => __fake.docs["state/k0004"] && __fake.docs["state/k0004"].status)) === "preparing");
  check("held count drops", (await page.innerText("#held-count")) === "Held back · 1");
  check("held reason shown short", /Needs CFA/.test(await page.innerText("#list-held .card")));
  await close(h, "double tap");

  // ------------------------------------------------------ 10. save failures
  h = await open(browser, BASE, { failWrites: true }); page = h.page;
  await page.locator("#list-todo .card .btn.primary").first().click();
  await settle(page);
  f = await fake(page, () => ({ docs: Object.keys(__fake.docs).length, fired: __fake.fired.length }));
  check("failed save: nothing stored, Claude not signalled", f.docs === 0 && f.fired === 0);
  check("failed save: card returns to To do", (await count(page, "#list-todo .card")) === 3 && (await txt(page, ".tabs .count")).join(",") === "3,0,0");
  check("failed save: says so", /didn't save/.test(await page.innerText("#toast")));
  await close(h, "failed save");

  // ------------------------------------------------- 11. views with no saved data
  h = await open(browser, BASE, { noClaude: true }); page = h.page;
  check("no host: list still readable", (await count(page, "#list-todo .card")) === 3);
  check("no host: buttons off", await page.locator("#list-todo .card .btn.primary").first().isDisabled());
  check("no host: note explains", /can't be saved in this view/.test(await page.innerText("#note")));
  check("no host: links still work", (await count(page, "#list-todo a.link")) === 3);
  await close(h, "no host");

  h = await open(browser, BASE, { use: { db: "null" } }); page = h.page;
  check("db unavailable: buttons off and note shown", (await page.locator("#list-todo .card .btn.primary").first().isDisabled()) && !(await page.locator("#note").isHidden()));
  await close(h, "db null");

  h = await open(browser, BASE, { cacheOnly: true }); page = h.page;
  check("cached answer only: buttons stay off", await page.locator("#list-todo .card .btn.primary").first().isDisabled());
  await fake(page, () => { __fake.opts.cacheOnly = false; __fake.put("state/k0003", { id: "src:3", status: "skipped", at: "x", by: "claude" }); });
  await settle(page);
  check("live answer: buttons switch on", await page.locator("#list-todo .card .btn.primary").first().isEnabled());
  await close(h, "cache only");

  h = await open(browser, BASE, { snapError: true }); page = h.page;
  check("listener error: buttons off, note shown, list readable", (await page.locator("#list-todo .card .btn.primary").first().isDisabled()) && /isn't available/.test(await page.innerText("#note")) && (await count(page, "#list-todo .card")) === 3);
  await close(h, "snap error");

  // Slow store: the ten-second note, then recovery. Uses a controlled clock.
  {
    const context = await browser.newContext({ viewport: { width: 390, height: 800 } });
    const p = await context.newPage();
    const errs = []; p.on("pageerror", (e) => errs.push(e.message));
    await context.route("**/*", (r) => (r.request().url().startsWith("file:") ? r.continue() : r.abort()));
    await p.clock.install();
    await p.addInitScript("window.__FAKE_OPTS = " + JSON.stringify({ silentDb: true }) + ";\n" + FAKE);
    await p.goto("file://" + buildPage(BASE));
    await p.clock.runFor(500);
    check("slow store: quiet at first", await p.locator("#note").isHidden());
    check("slow store: buttons off while loading", await p.locator("#list-todo .card .btn.primary").first().isDisabled());
    await p.clock.runFor(10500);
    check("slow store: says so after ten seconds", /Can't reach your saved data yet/.test(await p.innerText("#note")));
    await p.evaluate(() => { __fake.opts.silentDb = false; __fake.put("state/k0003", { id: "src:3", status: "shortlisted", at: "x", by: "claude" }); });
    await p.clock.runFor(100);
    check("slow store: recovers by itself", (await p.locator("#note").isHidden()) && (await p.locator("#list-todo .card .btn.primary").first().isEnabled()));
    check("slow store: no script errors", errs.length === 0, errs.join("|"));
    await context.close();
  }
  // Store that never answers at all: the page says so and stays readable.
  {
    const context = await browser.newContext({ viewport: { width: 390, height: 800 } });
    const p = await context.newPage();
    await context.route("**/*", (r) => (r.request().url().startsWith("file:") ? r.continue() : r.abort()));
    await p.clock.install();
    await p.addInitScript("window.__FAKE_OPTS = " + JSON.stringify({ use: { db: "never" } }) + ";\n" + FAKE);
    await p.goto("file://" + buildPage(BASE));
    await p.clock.runFor(76000);
    check("no answer at all: says so, buttons off", /can't be saved/.test(await p.innerText("#note")) && (await p.locator("#list-todo .card .btn.primary").first().isDisabled()));
    await context.close();
  }

  // ----------------------------------------- 12. state already saved on arrival
  const applied20 = iso(-20);
  h = await open(browser, BASE, { seed: {
    "state/k0001": { id: "src:1", status: "submitted", applied_on: applied20, at: "x", by: "you" },
    "state/k0002": { id: "src:2", status: "banana", events: "nope", applied_on: 7 },
    "state/k0003": { id: "src:3", status: "offer" },
    "state/zzzz": { id: "gone", status: "interview" },
    "packs/k0003": "not an object",
    "packs/k0002": { answers: "x", flags: 3, letter_text: 9, cv_parts: "many", link: "javascript:alert(1)" }
  } }); page = h.page;
  check("saved state is laid over the baked list", (await txt(page, ".tabs .count")).join(",") === "1,1,1");
  check("garbage status falls back to the baked one", (await page.locator("#list-todo .card h3").innerText()) === "Analyst 2");
  await tab(page, "doing");
  check("chase prompt after two weeks", /No reply in 20 days\. Chase\?/.test(await page.innerText("#list-doing .card")));
  await tab(page, "done");
  check("offer shows in done", /^Offer/.test(await page.innerText("#list-done .card")));
  await fake(page, () => __fake.put("state/k0003", { id: "src:3", status: "skipped", note: "<b>Closed</b> before we applied" }));
  await settle(page);
  check("a note Claude leaves shows on the card, as text", /<b>Closed<\/b> before we applied/.test(await page.innerText("#list-done .card .jobnote")) && (await count(page, "#list-done .jobnote b")) === 0);
  await close(h, "saved state on arrival");

  h = await open(browser, BASE, { seed: { "state/k0001": { id: "src:1", status: "tailored" }, "packs/k0001": { cv_parts: 1, letter_text: "Hi", link: "javascript:alert(1)", answers: [null, 4, { q: "Q", a: null }, { a: "no q" }] } } }); page = h.page;
  await tab(page, "doing");
  check("pack link that is not https falls back to the job link", (await page.locator("#list-doing .steps a.btn").getAttribute("href")) === "https://example.invalid/job/1");
  check("malformed answers are dropped, not shown broken", /Form answers \(1\)/.test(await page.innerText("#list-doing .card")));
  await page.locator("#list-doing .btn", { hasText: "Download CV" }).click();
  await settle(page);
  check("missing file part: says so, saves nothing", (await fake(page, () => __fake.saves.length)) === 0 && /isn't there yet/.test(await page.innerText("#toast")));
  await close(h, "malformed pack");

  h = await open(browser, BASE, { use: { downloads: "null" }, seed: { "state/k0001": { id: "src:1", status: "tailored" }, "packs/k0001": { cv_parts: 1, letter_text: "Hi" } } }); page = h.page;
  await tab(page, "doing");
  check("no downloads here: button is off, copy still works", (await page.locator("#list-doing .btn", { hasText: "Download CV" }).isDisabled()) && (await page.locator("#list-doing .btn", { hasText: "Copy cover letter" }).isEnabled()));
  await close(h, "no downloads");

  h = await open(browser, BASE, { saveError: "declined", seed: { "state/k0001": { id: "src:1", status: "tailored" }, "packs/k0001": { cv_parts: 1 }, "files/k0001-cv-0": { b64: "QUJD" } } }); page = h.page;
  await tab(page, "doing");
  await page.locator("#list-doing .btn", { hasText: "Download CV" }).click();
  await settle(page);
  check("declined download: quiet, button back on", (await page.locator("#toast").isHidden()) && (await page.locator("#list-doing .btn", { hasText: "Download CV" }).isEnabled()));
  await close(h, "declined download");

  // ---------------------------------------------------------- 13. hostile data
  const evil = '<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>';
  const hostile = {
    day: "2026-12-15", generated: evil, apply_trigger: "trig_TEST", mail: "<b>on</b>",
    jobs: [
      job(1, { role: evil, company: "</script><script>window.__xss=3</script>", place: "‮London", why: evil, url: "javascript:window.__xss=4", fresh: evil }),
      job(2, { role: "", company: "", place: "", why: "", url: "", fresh: "", score: "NaN" }),
      job(3, { role: "R".repeat(5000), company: "C".repeat(5000), why: "W".repeat(5000), url: "http://insecure.invalid/x" }),
      job(4, { tier: "held", held_reason: evil, role: "🏠 Surveyor   line   sep" }),
      job(5, { key: "k0005", role: "Data: /*__DATA__*/ /*__JS__*/ /*__CSS__*/ <!-- -->", events: [{ kind: "interview", when: iso(2, "09:30"), detail: evil }], status: "interview" }),
      job(6, { url: "https://example.invalid/\" onclick=\"window.__xss=5", score: null })
    ]
  };
  h = await open(browser, hostile); page = h.page;
  check("hostile: nothing executed", (await page.evaluate(() => window.__xss)) === undefined);
  check("hostile: no injected elements", (await count(page, "main img")) === 0 && (await count(page, "main script")) === 0);
  check("hostile: script-url link is not rendered", (await count(page, '#list-todo .card[data-key="k0001"] a.link')) === 0);
  check("hostile: http link is not rendered", (await count(page, '#list-todo .card[data-key="k0003"] a.link')) === 0);
  check("hostile: role text is shown literally", (await page.locator('#list-todo .card[data-key="k0001"] h3').innerText()).includes("<img src=x"));
  check("hostile: empty role gets a name", (await page.locator('#list-todo .card[data-key="k0002"] h3').innerText()) === "Untitled role");
  check("hostile: long text is cut, page does not scroll sideways", (await page.locator('#list-todo .card[data-key="k0003"] h3').innerText()).length <= 160 && await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  check("hostile: placeholder text in a posting stays text", (await page.evaluate(() => window.__fake !== undefined && document.querySelectorAll("style").length === 1)));
  check("hostile: quoted url stays one attribute", (await page.locator('#list-todo .card[data-key="k0006"] a.link').getAttribute("onclick")) === null);
  check("hostile: meta is text", (await count(page, "#meta img")) === 0 && /Mail watch off/.test(await page.innerText("#meta")));
  await tab(page, "doing");
  check("hostile: event detail is text", (await count(page, "#list-doing img")) === 0);
  await page.locator("#list-todo .card .btn.primary").first().click({ force: true }).catch(() => {});
  await tab(page, "todo");
  await page.locator('#list-todo .card[data-key="k0001"] .btn.primary').click();
  await settle(page);
  f = await fake(page, () => __fake.fired[0]);
  check("hostile: the signal text is plain and bounded", f && f.input.text.length < 260 && f.input.text.startsWith("APPLY k0001 | "));
  check("hostile: still nothing executed after use", (await page.evaluate(() => window.__xss)) === undefined);
  await close(h, "hostile data");

  // Keys the store would refuse must never be written.
  h = await open(browser, { day: "d", generated: "", apply_trigger: "t", mail: "off", jobs: [job(1, { key: "../../etc" }), job(2, { key: "a b" })] }); page = h.page;
  await page.locator("#list-todo .card .btn.primary").first().click();
  await settle(page);
  check("bad key: nothing written, page survives", (await fake(page, () => Object.keys(__fake.docs).length)) === 0 && (await count(page, "#list-todo .card")) >= 1);
  await h.context.close();   // a thrown path error is expected here; the page must simply survive it

  // ---------------------------------------------------------- 14. empty and big
  h = await open(browser, { day: "2026-12-15", generated: "", apply_trigger: "", mail: "on", jobs: [] }); page = h.page;
  check("empty: says nothing new", !(await page.locator("#empty-todo").isHidden()) && /Nothing new today/.test(await page.innerText("#empty-todo")));
  check("empty: held hidden", await page.locator("#held").isHidden());
  check("empty: mail on shows", /Mail watch on/.test(await page.innerText("#meta")));
  await tab(page, "doing");
  check("empty doing tells him what to do", /Press Apply/.test(await page.innerText("#empty-doing")));
  await close(h, "empty");

  for (const bad of ["null", "[]", "{\"jobs\": \"x\"}", "{\"jobs\": [null, 3, \"x\"]}"]) {
    const out = path.join(TMP, "bad" + ++pageCount + ".html");
    const tpl = fs.readFileSync(buildPage(BASE), "utf8").replace(/(<script type="application\/json" id="data">)[\s\S]*?(<\/script>)/, (m, a, b) => a + bad + b);
    fs.writeFileSync(out, tpl);
    const context = await browser.newContext(); const p = await context.newPage();
    const errs = []; p.on("pageerror", (e) => errs.push(e.message));
    await p.addInitScript("window.__FAKE_OPTS = {};\n" + FAKE);
    await p.goto("file://" + out); await p.waitForTimeout(60);
    check("broken data (" + bad + "): page still stands", errs.length === 0 && (await p.locator("#tab-todo").isVisible()), errs.join("|"));
    await context.close();
  }

  const many = { day: "2026-12-15", generated: "", apply_trigger: "t", mail: "off", jobs: [] };
  for (let i = 1; i <= 600; i++) many.jobs.push(job(i, { tier: i % 3 === 0 ? "held" : "main", score: 600 - i }));
  h = await open(browser, many); page = h.page;
  const t0 = Date.now();
  await page.locator("#list-todo .card .btn.primary").first().click();
  await settle(page);
  check("600 jobs: renders and responds quickly", (await count(page, "#list-todo .card")) === 399 && Date.now() - t0 < 4000, Date.now() - t0);
  await close(h, "600 jobs");

  // --------------------------------------------------- 15. keyboard, themes, sizes
  h = await open(browser, BASE, {}, { viewport: { width: 320, height: 640 }, colorScheme: "dark" }); page = h.page;
  await page.focus("#tab-todo");
  await page.keyboard.press("ArrowRight");
  check("arrow keys move between tabs", await page.evaluate(() => document.activeElement.id === "tab-doing" && document.getElementById("tab-doing").getAttribute("aria-selected") === "true"));
  await page.keyboard.press("ArrowLeft");
  check("and back", await page.evaluate(() => document.activeElement.id === "tab-todo"));
  check("320px: no sideways scroll", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  const colors = await page.evaluate(() => { const b = getComputedStyle(document.body); return [b.backgroundColor, b.color]; });
  check("dark theme applies its own palette", colors[0] === "rgb(15, 21, 19)" && colors[1] === "rgb(233, 239, 235)", colors.join(" "));
  await page.screenshot({ path: path.join(TMP, "dark-320.png"), fullPage: true });
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
  const light = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  check("data-theme=light overrides a dark system", light === "rgb(243, 245, 241)", light);
  await close(h, "dark 320");

  h = await open(browser, BASE, {}, { viewport: { width: 1280, height: 800 } }); page = h.page;
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
  check("data-theme=dark overrides a light system", (await page.evaluate(() => getComputedStyle(document.body).backgroundColor)) === "rgb(15, 21, 19)");
  await close(h, "desktop");

  // the remembered tab is a convenience only
  h = await open(browser, BASE); page = h.page;
  await tab(page, "done");
  await page.reload(); await page.waitForTimeout(60);
  check("tab is remembered across a reload", (await page.locator("#tab-done").getAttribute("aria-selected")) === "true");
  await page.evaluate(() => localStorage.setItem("jobsearch.tab", "<x>"));
  await page.reload(); await page.waitForTimeout(60);
  check("a nonsense remembered tab falls back to To do", (await page.locator("#tab-todo").getAttribute("aria-selected")) === "true");
  await close(h, "remembered tab");

  // ------------------------------------------------------ 16. the real page
  const real = path.join(TMP, "real.html");
  execFileSync("python3", [path.join(ROOT, "scripts", "render_page.py"), "--out", real]);
  {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
    const p = await context.newPage();
    const errs = []; p.on("pageerror", (e) => errs.push(e.message));
    await context.route("**/*", (r) => (r.request().url().startsWith("file:") ? r.continue() : r.abort()));
    await p.addInitScript("window.__FAKE_OPTS = {};\n" + FAKE);
    await p.goto("file://" + real); await p.waitForTimeout(80);
    const n = await p.locator("#list-todo .card").count();
    const data = await p.evaluate(() => JSON.parse(document.getElementById("data").textContent));
    const expected = data.jobs.filter((j) => j.tier === "main" && j.status === "shortlisted").length;
    check("today's real page: cards match the data", n === expected, n + " vs " + expected);
    check("today's real page: every key is safe for the store", data.jobs.every((j) => /^[a-f0-9]{16}$/.test(j.key)));
    check("today's real page: keys are unique", new Set(data.jobs.map((j) => j.key)).size === data.jobs.length);
    check("today's real page: every link is https", data.jobs.every((j) => !j.url || /^https:\/\//.test(j.url)));
    check("today's real page: no script errors", errs.length === 0, errs.join("|"));
    await p.screenshot({ path: path.join(TMP, "real-390.png"), fullPage: false });
    await context.close();
  }

  // ------------------------------------------- findings of the independent review
  // A. A double tap in Doing or Done must never act on the card that slides up.
  h = await open(browser, BASE); page = h.page;
  await fake(page, () => { ["1", "2", "3"].forEach((n) => __fake.put("state/k000" + n, { id: "src:" + n, status: "tailored" })); });
  await settle(page);
  await tab(page, "doing");
  await pastGuard(page);
  await page.locator("#list-doing .btn.primary", { hasText: "I sent it" }).first().dblclick();
  await settle(page);
  let st = await fake(page, () => ["1", "2", "3"].map((n) => __fake.docs["state/k000" + n].status));
  check("double tap on I sent it marks one job only", st.filter((x) => x === "submitted").length === 1 && st.filter((x) => x === "tailored").length === 2, st.join());
  await pastGuard(page);
  await page.locator("#list-doing .btn", { hasText: "Not for me" }).first().dblclick();
  await settle(page);
  st = await fake(page, () => ["1", "2", "3"].map((n) => __fake.docs["state/k000" + n].status));
  check("double tap on Not for me in Doing passes on one job only", st.filter((x) => x === "skipped").length === 1 && st.filter((x) => x === "tailored").length === 1, st.join());
  await pastGuard(page);
  await page.locator("#list-doing .btn", { hasText: "Not for me" }).first().click();
  await settle(page);
  await tab(page, "done");
  await pastGuard(page);
  await page.locator("#list-done .btn", { hasText: "Put it back" }).first().dblclick();
  await settle(page);
  st = await fake(page, () => ["1", "2", "3"].map((n) => __fake.docs["state/k000" + n].status));
  check("double tap on Put it back returns one job only", st.filter((x) => x === "shortlisted").length === 1 && st.filter((x) => x === "skipped").length === 1, st.join());
  await close(h, "double tap elsewhere");

  h = await open(browser, BASE); page = h.page;
  await fake(page, () => { ["1", "2"].forEach((n) => __fake.put("state/k000" + n, { id: "src:" + n, status: "preparing", signal: "queued" })); });
  await settle(page);
  await tab(page, "doing");
  await pastGuard(page);
  await page.locator("#list-doing .btn", { hasText: "Cancel" }).first().dblclick();
  await settle(page);
  st = await fake(page, () => ["1", "2"].map((n) => __fake.docs["state/k000" + n].status));
  check("double tap on Cancel cancels one job only", st.slice().sort().join() === "preparing,shortlisted", st.join());
  await close(h, "double tap cancel");

  // B. Something else arriving while his tap is still saving must not undo the tap.
  h = await open(browser, BASE); page = h.page;
  await fake(page, () => { __fake.opts.writeDelay = 1500; });
  await page.locator('#list-todo .card[data-key="k0001"] .btn.primary').click();
  await page.waitForTimeout(100);
  await fake(page, () => __fake.put("state/k0003", { id: "src:3", status: "skipped", by: "claude" }));
  await page.waitForTimeout(100);
  check("in-flight tap survives an unrelated change: card stays out of To do", (await count(page, '#list-todo .card[data-key="k0001"]')) === 0);
  check("in-flight tap survives an unrelated change: it is in Doing", (await count(page, '#list-doing .card[data-key="k0001"]')) === 1);
  await page.waitForTimeout(3600);
  f = await fake(page, () => ({ sets: __fake.calls.filter((c) => c[0] === "set" && c[1] === "state/k0001").length, fired: __fake.fired.length, s: __fake.docs["state/k0001"] }));
  check("in-flight tap: saved once, Claude asked once", f.sets === 1 && f.fired === 1 && f.s && f.s.status === "preparing" && f.s.signal === "fired", JSON.stringify(f));
  await close(h, "snapshot during a save");

  // C. A card he is typing in acts on the job as it is now, not as it was drawn.
  h = await open(browser, BASE); page = h.page;
  await fake(page, (d) => __fake.put("state/k0001", { id: "src:1", status: "submitted", applied_on: d }), iso(-1));
  await settle(page);
  await tab(page, "doing");
  await page.locator("#list-doing .btn", { hasText: "Add a date" }).click();
  await page.fill("#date-k0001", iso(5));
  await fake(page, (d) => __fake.put("state/k0001", { id: "src:1", status: "submitted", applied_on: d.sent, by: "claude",
    events: [{ kind: "interview", when: d.when, detail: "From their email", source: "mail" }] }), { sent: iso(-1), when: iso(3, "14:00") });
  await settle(page);
  check("the form he is filling in is not torn down by an update", (await count(page, "#list-doing .addform")) === 1 && (await page.inputValue("#date-k0001")) === iso(5));
  await page.selectOption("#kind-k0001", "deadline");
  await page.locator("#list-doing .addform .btn", { hasText: "Save" }).click();
  await settle(page);
  f = await fake(page, () => __fake.docs["state/k0001"]);
  check("saving his date keeps the interview Claude added meanwhile", f.events.length === 2 && f.events.some((e) => e.kind === "interview") && f.events.some((e) => e.kind === "deadline"), JSON.stringify(f.events));
  check("a date for an interview already there keeps the stage", f.status === "interview" || f.status === "submitted");
  check("the form closes after saving", (await count(page, "#list-doing .addform")) === 0);
  await page.locator("#list-doing .btn", { hasText: "Add a date" }).click();
  await page.fill("#date-k0001", iso(7));
  await page.selectOption("#kind-k0001", "test");
  await page.focus("#date-k0001");
  await page.keyboard.press("Enter");
  await settle(page);
  check("Enter saves and closes the form too", (await count(page, "#list-doing .addform")) === 0);
  await page.locator("#list-doing .btn", { hasText: "Add a date" }).click();
  await page.fill("#date-k0001", iso(9));
  await page.selectOption("#kind-k0001", "deadline");
  await page.focus("#date-k0001");
  await page.keyboard.press("Enter");
  await settle(page);
  f = await fake(page, () => __fake.docs["state/k0001"]);
  check("a second date adds to the first, never replaces it", f.events.length === 4, JSON.stringify(f.events));
  await page.focus("#move-k0001");
  await page.selectOption("#move-k0001", "offer");
  await settle(page);
  await tab(page, "done");
  check("Update... redraws the card at once", /Offer/.test(await page.innerText('#list-done .card[data-key="k0001"]')));
  await pastGuard(page);
  await page.locator("#list-done .btn", { hasText: "Undo" }).click();
  await settle(page);
  await tab(page, "doing");
  await page.focus("#move-k0001");
  await page.selectOption("#move-k0001", "interview");
  await settle(page);
  check("the card shows the new stage while the menu holds focus", /^Interview/.test(await page.innerText('#list-doing .card[data-key="k0001"]')));
  check("focus goes back to the menu after the redraw", (await page.evaluate(() => document.activeElement && document.activeElement.id)) === "move-k0001");
  await page.selectOption("#move-k0001", "submitted");
  await settle(page);
  check("Back to Sent works straight after", (await fake(page, () => __fake.docs["state/k0001"].status)) === "submitted");
  await page.locator('#list-doing .card[data-key="k0001"] .events .btn', { hasText: "Remove" }).first().click();
  await settle(page);
  check("removing a date takes out one only", (await fake(page, () => __fake.docs["state/k0001"].events.length)) === 3);
  await close(h, "stale card");

  // D. Two failed saves in a row must not leave a job stuck on "Getting ready".
  h = await open(browser, BASE); page = h.page;
  await fake(page, () => { __fake.opts.writeDelay = 1500; __fake.opts.failWrites = true; });
  await page.locator('#list-todo .card[data-key="k0001"] .btn.primary').click();
  await tab(page, "doing");
  await pastGuard(page);
  await page.locator("#list-doing .btn", { hasText: "Cancel" }).click();
  await page.waitForTimeout(3600);
  f = await fake(page, () => ({ docs: Object.keys(__fake.docs).length, fired: __fake.fired.length }));
  check("failed Apply then Cancel: nothing stored, Claude not asked", f.docs === 0 && f.fired === 0, JSON.stringify(f));
  check("failed Apply then Cancel: no phantom card in Doing", (await count(page, "#list-doing .card")) === 0 && (await txt(page, ".tabs .count")).join(",") === "3,0,0", (await txt(page, ".tabs .count")).join(","));
  await fake(page, () => { __fake.opts.writeDelay = 0; __fake.opts.failWrites = false; });
  await tab(page, "todo");
  await pastGuard(page);
  await page.locator('#list-todo .card[data-key="k0001"] .btn.primary').click();
  await settle(page);
  check("after the failures, Apply works again and creates the record", (await fake(page, () => __fake.docs["state/k0001"] && __fake.docs["state/k0001"].status)) === "preparing");
  await close(h, "two failed saves");

  // E. A download is refused unless every piece belongs to the same build.
  h = await open(browser, BASE); page = h.page;
  await fake(page, () => {
    __fake.put("files/k0001-cv-0", { i: 0, n: 2, built_at: "B2", b64: btoa("NEWNEW") });
    __fake.put("files/k0001-cv-1", { i: 1, n: 3, built_at: "B1", b64: btoa("oldold") });
    __fake.put("packs/k0001", { id: "src:1", built_at: "B2", cv_name: "CV", cv_parts: 2, cv_bytes: 12, letter_text: "Dear Hiring Team,", answers: [], flags: [], link: "https://example.invalid/a" });
    __fake.put("state/k0001", { id: "src:1", status: "tailored" });
  });
  await settle(page);
  await tab(page, "doing");
  await page.locator("#list-doing .btn", { hasText: "Download CV" }).click();
  await settle(page);
  check("a piece left from an older build is refused", (await fake(page, () => __fake.saves.length)) === 0 && /isn't complete/.test(await page.innerText("#toast")), await page.innerText("#toast"));
  await fake(page, () => __fake.put("files/k0001-cv-1", { i: 1, n: 2, built_at: "B2", b64: btoa("NEW") }));
  await page.locator("#list-doing .btn", { hasText: "Download CV" }).click();
  await settle(page);
  check("a file of the wrong size is refused", (await fake(page, () => __fake.saves.length)) === 0);
  await fake(page, () => __fake.put("files/k0001-cv-1", { i: 1, n: 2, built_at: "B2", b64: btoa("NEWNEW") }));
  await page.locator("#list-doing .btn", { hasText: "Download CV" }).click();
  await settle(page);
  f = await fake(page, () => __fake.saves.map((x) => x.size));
  check("the whole file from one build downloads", f.length === 1 && f[0] === 12, JSON.stringify(f));
  await close(h, "download completeness");

  // ---------------------------------------- not open yet: no Apply until it is confirmed open
  h = await open(browser, Object.assign({}, BASE, { jobs: BASE.jobs.concat([
    job(6, { tier: "notopen", held_reason: "Not checked yet: a link you pasted", score: 9.9 }),
    job(7, { tier: "notopen", held_reason: "Board not read lately" })
  ]) })); page = h.page;
  check("not-open jobs stay off To do", (await count(page, "#list-todo .card")) === 3 && (await txt(page, ".tabs .count"))[0] === "3");
  check("not-open pile counts", (await page.innerText("#notopen-count")) === "Not open yet · 2");
  check("not-open pile is collapsed at rest", !(await page.locator("#notopen").evaluate((d) => d.open)));
  await page.click("#notopen summary");
  check("not-open card says so, with the reason", /Not open yet/.test(await page.innerText("#list-notopen .card")) && /a link you pasted/.test(await page.innerText("#list-notopen")));
  check("not-open card has no Apply button", (await count(page, "#list-notopen button")) === 0);
  check("not-open card still links to the job", (await count(page, "#list-notopen .card a")) === 2);
  await close(h, "not open yet");
  h = await open(browser, BASE); page = h.page;
  check("no not-open pile when every job is open", await page.locator("#notopen").isHidden());
  await close(h, "not open yet hidden");

  await browser.close();
  console.log("screenshots: " + TMP);
  if (failures.length) {
    console.log("\nFAILED (" + failures.length + " of " + checks + "):");
    failures.forEach((x) => console.log("  - " + x));
    process.exit(1);
  }
  console.log(checks + " checks. All checks passed.");
}

main().catch((e) => { console.error(e); process.exit(1); });
