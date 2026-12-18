/* Job search page.
 *
 * What is baked in at publish: the jobs (role, company, link, why).
 * What lives in the saved data: what he did with each one (status, dates),
 * and the pack Claude builds when he presses Apply.
 *
 * Rules this file keeps:
 *  - Nothing here sends anything to an employer. Apply asks Claude to build a
 *    pack. "I sent it" only records that HE pressed submit on their site.
 *  - Every value from the jobs data or the saved data is set as text, never
 *    as markup. Links are used only when they start with https://.
 *  - No button writes until the saved data has answered once, so a slow
 *    connection can never overwrite what is already stored.
 */
(function () {
  "use strict";
  var MCP_WAIT_MS = 6000;   // how long Apply waits for the connection before falling back

  var DATA;
  try {
    DATA = JSON.parse(document.getElementById("data").textContent);
  } catch (e) {
    DATA = { jobs: [], day: "", generated: "", apply_trigger: "", mail: "off" };
  }
  if (!DATA || typeof DATA !== "object") DATA = { jobs: [] };
  if (!Array.isArray(DATA.jobs)) DATA.jobs = [];
  // Drop anything that is not a job with a usable key; one bad row must not take the page down.
  (function () {
    var seen = {};
    DATA.jobs = DATA.jobs.filter(function (j) {
      if (!j || typeof j !== "object" || typeof j.key !== "string" || !j.key || seen[j.key]) return false;
      seen[j.key] = true;
      return true;
    });
  })();

  var STATUS_LABEL = {
    shortlisted: "New",
    preparing: "Getting ready",
    tailored: "Ready to send",
    filled: "Filled in Chrome",
    submitted: "Sent",
    acknowledged: "They replied",
    test: "Test",
    interview: "Interview",
    offer: "Offer",
    rejected: "No",
    skipped: "Passed"
  };
  var DOING = ["preparing", "tailored", "filled", "submitted", "acknowledged", "test", "interview"];
  var DONE = ["offer", "rejected", "skipped"];
  var EVENT_LABEL = { interview: "Interview", test: "Test", deadline: "Deadline" };
  var CHASE_DAYS = 14;
  var TRIGGER_SERVER = "Claude Code Remote";

  var S = {
    tab: "todo",
    q: "",                // search text
    country: "uk",        // "uk" or "us": the two are shown apart
    db: null,
    dbLive: false,        // a confirmed (not cached) answer has arrived
    dbOff: false,         // saved data is not available in this view
    overlay: {},          // key -> saved state doc
    packs: {},            // key -> pack doc
    caps: { mcp: undefined, comments: undefined, downloads: undefined },
    chains: {},           // key -> promise, one write at a time per job
    pending: {},          // key -> how many of his writes are still on their way
    saved: {},            // key -> the last copy the store itself confirmed
    adding: {},           // key -> true while the "add a date" form is open
    openAnswers: {},      // key -> true while answers are expanded
    openCv: {},           // key -> true while the CV picture is open
    cvImages: {},         // key -> {built, url} once loaded
    dirty: {},            // key -> card needs a redraw once focus leaves it
    toastTimer: null,
    lastMove: 0,          // when a card last left a list
    loadTimer: null
  };

  // ------------------------------------------------------------------ helpers
  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    if (attrs) {
      for (var k in attrs) {
        if (!Object.prototype.hasOwnProperty.call(attrs, k)) continue;
        var v = attrs[k];
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") el.className = v;
        else if (k === "text") el.textContent = String(v);
        else if (k.slice(0, 2) === "on" && typeof v === "function") el.addEventListener(k.slice(2), v);
        else if (v === true) el.setAttribute(k, "");
        else el.setAttribute(k, String(v));
      }
    }
    if (children) {
      for (var i = 0; i < children.length; i++) {
        var c = children[i];
        if (c === null || c === undefined || c === false) continue;
        el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
      }
    }
    return el;
  }
  function str(v, max) {
    if (v === null || v === undefined) return "";
    var s = String(v);
    if (max && s.length > max) s = s.slice(0, max - 1) + "…";
    return s;
  }
  function safeUrl(u) {
    return typeof u === "string" && /^https:\/\//i.test(u) ? u : "";
  }
  function pad(n) { return n < 10 ? "0" + n : "" + n; }
  function todayIso() {
    var d = new Date();
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }
  // "2026-12-18" or "2026-12-18T14:00" -> {date: Date at local midnight, time: "14:00"|""}
  function parseWhen(when) {
    if (typeof when !== "string") return null;
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(when.trim());
    if (!m) return null;
    var y = +m[1], mo = +m[2], d = +m[3];
    if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
    var date = new Date(y, mo - 1, d);
    if (date.getMonth() !== mo - 1 || date.getDate() !== d) return null;
    var time = "";
    if (m[4] !== undefined) {
      if (+m[4] > 23 || +m[5] > 59) return null;
      time = m[4] + ":" + m[5];
    }
    return { date: date, time: time };
  }
  function daysFromToday(date) {
    var now = new Date();
    var a = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    return Math.round((date.getTime() - a.getTime()) / 86400000);
  }
  var DAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function niceDate(date) {
    var n = daysFromToday(date);
    if (n === 0) return "Today";
    if (n === 1) return "Tomorrow";
    return DAY[date.getDay()] + " " + date.getDate() + " " + MON[date.getMonth()];
  }
  function ago(iso) {
    var p = parseWhen(iso);
    if (!p) return "";
    var n = -daysFromToday(p.date);
    return n <= 0 ? "today" : n === 1 ? "yesterday" : n + " days ago";
  }
  function shortDate(iso) {
    var p = parseWhen(iso);
    return p ? p.date.getDate() + " " + MON[p.date.getMonth()] : "";
  }
  function cleanEvents(list) {
    var out = [];
    if (!Array.isArray(list)) return out;
    for (var i = 0; i < list.length; i++) {
      var ev = list[i];
      if (!ev || typeof ev !== "object") continue;
      if (!EVENT_LABEL[ev.kind] || !parseWhen(ev.when)) continue;
      out.push({ kind: ev.kind, when: String(ev.when).trim().slice(0, 16), detail: str(ev.detail, 140), source: str(ev.source, 40) });
    }
    out.sort(function (a, b) { return a.when < b.when ? -1 : a.when > b.when ? 1 : 0; });
    return out;
  }

  // The job as it stands now: baked facts, with the saved state on top.
  function eff(job) {
    var o = S.overlay[job.key];
    var status = job.status, events = job.events, applied = job.applied_on || "", signal = "", at = "";
    var note = typeof job.note === "string" ? job.note : "", formUrl = "", hidden = false, from = "", mailOn = typeof job.mail_on === "string" ? job.mail_on : "";
    if (o && typeof o === "object") {
      if (typeof o.form_url === "string") formUrl = o.form_url;
      if (typeof o.status === "string" && STATUS_LABEL[o.status]) status = o.status;
      if (Array.isArray(o.events)) events = o.events;
      if (typeof o.applied_on === "string") applied = o.applied_on;
      if (typeof o.signal === "string") signal = o.signal;
      if (typeof o.at === "string") at = o.at;
      if (typeof o.note === "string") note = o.note;
      if (o.hidden === true) hidden = true;
      if (typeof o.mail_on === "string") mailOn = o.mail_on;
      if (typeof o.skipped_from === "string" && STATUS_LABEL[o.skipped_from]) from = o.skipped_from;
    }
    if (!STATUS_LABEL[status]) status = "shortlisted";
    var pack = S.packs[job.key] || null;
    // A pack that has arrived means it is ready, even if the status has not caught up.
    if (pack && status === "preparing") status = "tailored";
    return { job: job, status: status, events: cleanEvents(events), applied_on: applied, signal: signal, at: at, pack: pack, note: str(note, 140), form_url: formUrl, hidden: hidden, from: from, mail_on: parseWhen(mailOn) ? mailOn.slice(0, 10) : "" };
  }
  var APPLIED = ["submitted", "acknowledged", "test", "interview", "offer", "rejected"];
  var TABS = ["todo", "doing", "applied", "done"];
  function tabOf(e) {
    if (APPLIED.indexOf(e.status) >= 0) return "applied";
    if (DONE.indexOf(e.status) >= 0) return "done";
    if (DOING.indexOf(e.status) >= 0) return "doing";
    return "todo";
  }
  function canWrite() { return !!S.db && S.dbLive && !S.dbOff; }

  // -------------------------------------------------------------------- toast
  function toast(message, undoLabel, undoFn) {
    var box = document.getElementById("toast");
    if (!box) return;
    box.textContent = "";
    box.appendChild(h("span", { text: message }));
    if (undoLabel && undoFn) {
      box.appendChild(h("button", { type: "button", text: undoLabel, onclick: function () { hideToast(); undoFn(); } }));
    }
    box.hidden = false;
    if (S.toastTimer) clearTimeout(S.toastTimer);
    S.toastTimer = setTimeout(hideToast, undoFn ? 7000 : 4000);
  }
  function hideToast() {
    var box = document.getElementById("toast");
    if (box) box.hidden = true;
    if (S.toastTimer) { clearTimeout(S.toastTimer); S.toastTimer = null; }
  }
  function setNote(text) {
    var n = document.getElementById("note");
    if (!n) return;
    n.textContent = text || "";
    n.hidden = !text;
  }

  // ------------------------------------------------------------------- writes
  // One write at a time per job. Returns a promise of true/false.
  function writeState(job, fields, okMessage) {
    if (!canWrite()) {
      toast(S.dbOff ? "Can't save here. Open this page in Claude." : "Still loading. Try again in a moment.");
      return Promise.resolve(false);
    }
    var key = job.key;
    var before = S.overlay[key];
    var stamp = new Date().toISOString();
    var next = {};
    var k;
    if (before) for (k in before) if (Object.prototype.hasOwnProperty.call(before, k)) next[k] = before[k];
    for (k in fields) if (Object.prototype.hasOwnProperty.call(fields, k)) next[k] = fields[k];
    next.id = job.id; next.at = stamp; next.by = "you";
    S.overlay[key] = next;           // show it straight away
    S.pending[key] = (S.pending[key] || 0) + 1;
    renderAll();

    var patch = {};
    for (var f in fields) if (Object.prototype.hasOwnProperty.call(fields, f)) patch[f] = fields[f];
    patch.id = job.id; patch.at = stamp; patch.by = "you";
    var run = function () {
      // Decided when the write actually goes, from what the store has confirmed.
      var ref = S.db.doc("state/" + key);
      return S.saved[key] ? ref.update(patch) : ref.set(patch);
    };
    var settleKey = function () {
      S.pending[key] = Math.max(0, (S.pending[key] || 1) - 1);
      if (!S.pending[key]) delete S.pending[key];
    };
    var chain = (S.chains[key] || Promise.resolve()).then(run, run);
    S.chains[key] = chain.then(function () {}, function () {});
    return chain.then(function () {
      settleKey();
      var conf = S.saved[key], merged = {}, m;
      if (conf && typeof conf.at === "string" && conf.at >= stamp) merged = conf;   // the store already has it, or newer
      else {
        if (conf) for (m in conf) if (Object.prototype.hasOwnProperty.call(conf, m)) merged[m] = conf[m];
        for (m in patch) if (Object.prototype.hasOwnProperty.call(patch, m)) merged[m] = patch[m];
        S.saved[key] = merged;
      }
      if (!S.pending[key]) { S.overlay[key] = merged; renderAll(); }
      if (okMessage) toast(okMessage);
      return true;
    }, function () {
      settleKey();
      // Go back to what the store last confirmed - never to an earlier tap that
      // did not save either. If more of his writes are on their way, leave them.
      if (!S.pending[key]) {
        if (S.saved[key]) S.overlay[key] = S.saved[key]; else delete S.overlay[key];
      }
      renderAll();
      toast("That didn't save. Try again.");
      return false;
    });
  }

  function setStatus(job, status, extra, okMessage) {
    var fields = { status: status };
    if (extra) for (var k in extra) if (Object.prototype.hasOwnProperty.call(extra, k)) fields[k] = extra[k];
    return writeState(job, fields, okMessage);
  }

  // Tell Claude to start. Three routes, best first. Returns "fired", "commented" or "queued".
  function signalClaude(job, cardEl) {
    var text = "APPLY " + job.key + " | " + str(job.company, 80) + " | " + str(job.role, 120);
    var mcp = S.caps.mcp, comments = S.caps.comments;
    var tryComments = function () {
      if (!comments || typeof comments.canSendToClaude !== "function") return Promise.resolve("queued");
      return Promise.resolve()
        .then(function () { return comments.canSendToClaude(); })
        .then(function (can) {
          if (can !== "available") return "queued";
          return comments.anchorFor(cardEl).then(function (anchor) {
            return comments.sendToClaude({ anchor: anchor, text: "Apply to this job. " + text });
          }).then(function () { return "commented"; });
        })
        .then(null, function () { return "queued"; });
    };
    // The connection may still be loading when he taps: wait for it rather than give up.
    // At most MCP_WAIT_MS though: if it never answers, fall back rather than leave him waiting.
    var ready = mcp ? Promise.resolve(mcp) : Promise.race([
      S.mcpReady || Promise.resolve(null),
      new Promise(function (r) { setTimeout(function () { r(null); }, MCP_WAIT_MS); })
    ]);
    return ready.then(function (m) {
      if (!(m && DATA.apply_trigger && typeof m.callTool === "function")) {
        S.lastSignalError = m ? "no_trigger" : "mcp_unavailable";
        return tryComments();
      }
      return Promise.resolve()
        .then(function () { return m.callTool(TRIGGER_SERVER, "fire_trigger", { trigger_id: DATA.apply_trigger, text: text }); })
        .then(function () { S.lastSignalError = ""; return "fired"; }, function (err) {
          var code = err && err.code;
          S.lastSignalError = String(code || (err && err.message) || "error").slice(0, 80);
          // These two mean the request may have gone through. Do not send it a second way.
          if (code === "server_unavailable" || code === "upstream_error") return "fired";
          return tryComments();
        });
    });
  }

  // When a card leaves the list the next one slides under his finger. A second
  // tap in that moment must not land on a different job.
  function tooSoon() {
    var now = Date.now();
    if (S.lastMove && now - S.lastMove < 700) return true;
    S.lastMove = now;
    return false;
  }

  function onApply(job, cardEl) {
    if (tooSoon()) return;
    setStatus(job, "preparing", { signal: "sending", requested_at: new Date().toISOString() }).then(function (ok) {
      if (!ok) return;
      signalClaude(job, cardEl).then(function (how) {
        writeState(job, { signal: how, signal_error: S.lastSignalError || "" });
        toast(how === "queued" ? "Saved. Claude starts at the next check." : "On it. You'll get an alert when it's ready.");
      });
    });
  }

  // ---------------------------------------------------------------- clipboard
  function copyText(text, btn) {
    var done = function () {
      if (!btn) return;
      var was = btn.textContent;
      btn.textContent = "Copied";
      setTimeout(function () { btn.textContent = was; }, 1500);
    };
    var fallback = function () {
      try {
        var ta = h("textarea", { readonly: true, "aria-hidden": "true", style: "position:fixed;top:0;left:0;opacity:0;" });
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        var ok = document.execCommand && document.execCommand("copy");
        document.body.removeChild(ta);
        if (ok) done(); else toast("Couldn't copy. Press and hold the text to copy it.");
      } catch (e) {
        toast("Couldn't copy. Press and hold the text to copy it.");
      }
    };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, fallback);
      } else fallback();
    } catch (e) { fallback(); }
  }

  // ---------------------------------------------------------------- downloads
  function b64ToBytes(b64) {
    var bin = atob(b64);
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  // Stitch a file back together from its pieces. Every piece must belong to
  // this build: a piece left from an older one is refused.
  function fetchParts(job, kind, parts, built, size) {
    var n = Math.max(1, Math.min(20, parts | 0));
    var gets = [];
    for (var i = 0; i < n; i++) gets.push(S.db.doc("files/" + job.key + "-" + kind + "-" + i).get());
    return Promise.all(gets).then(function (snaps) {
      var chunks = [], total = 0;
      for (var j = 0; j < snaps.length; j++) {
        var d = snaps[j] && snaps[j].exists ? snaps[j].data() : null;
        if (!d || typeof d.b64 !== "string") throw new Error("missing");
        if (typeof d.n === "number" && d.n !== n) throw new Error("mixed");
        if (typeof d.i === "number" && d.i !== j) throw new Error("mixed");
        if (built && typeof d.built_at === "string" && d.built_at !== built) throw new Error("mixed");
        var bytes = b64ToBytes(d.b64);
        chunks.push(bytes); total += bytes.length;
      }
      if (typeof size === "number" && size > 0 && total !== size) throw new Error("mixed");
      var all = new Uint8Array(total), at = 0;
      for (var c = 0; c < chunks.length; c++) { all.set(chunks[c], at); at += chunks[c].length; }
      return all;
    });
  }
  function downloadFile(job, kind, filename, parts, btn, built, size) {
    var dl = S.caps.downloads;
    if (!dl || !S.db) { toast("Downloads don't work here. Open this page in Claude."); return; }
    var was = btn.textContent;
    btn.disabled = true; btn.textContent = "Getting file…";
    fetchParts(job, kind, parts, built, size).then(function (all) {
      return dl.save({ filename: filename, data: all });
    }).then(function () {
      btn.disabled = false; btn.textContent = was;
    }, function (err) {
      btn.disabled = false; btn.textContent = was;
      var code = err && err.code;
      if (code === "declined") return;
      toast(code === "host_unavailable" ? "This app can't save files. Open the page in a browser."
        : err && err.message === "missing" ? "The file isn't there yet. It will appear after the next check."
        : err && err.message === "mixed" ? "The file isn't complete. Try again in a minute."
        : "Couldn't save the file. Try again.");
    });
  }
  // The CV as a picture, loaded the first time it is opened and kept after.
  function cvPreview(e) {
    var j = e.job, p = e.pack;
    var box = h("div", { class: "cvview", text: "Loading your CV…" });
    var det = h("details", { class: "cvdetails", open: !!S.openCv[j.key] }, [h("summary", { text: "See CV" }), box]);
    function load() {
      if (!S.db) { box.textContent = "Open this page in Claude to see the CV."; return; }
      var cached = S.cvImages[j.key];
      if (cached && cached.built === p.built_at) { show(cached.url); return; }
      fetchParts(j, "cvimg", p.cv_preview_parts, p.built_at, p.cv_preview_bytes).then(function (all) {
        var url = "data:image/jpeg;base64," + bytesToB64(all);
        S.cvImages[j.key] = { built: p.built_at, url: url };
        show(url);
      }, function (err) {
        box.textContent = err && err.message === "missing" ? "The CV picture isn't there yet. Use Download CV."
          : "Couldn't show the CV. Use Download CV.";
      });
    }
    function show(url) {
      box.textContent = "";
      box.appendChild(h("img", { class: "cvimg", src: url, alt: "Your tailored CV for " + str(j.company, 100) }));
    }
    det.addEventListener("toggle", function () {
      if (det.open) { S.openCv[j.key] = true; load(); } else delete S.openCv[j.key];
    });
    if (det.open) load();
    return det;
  }
  function bytesToB64(bytes) {
    var bin = "", step = 0x8000;
    for (var i = 0; i < bytes.length; i += step) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + step));
    return btoa(bin);
  }
  function fileName(base, ext) {
    var s = str(base, 80).replace(/[^A-Za-z0-9 _.-]+/g, " ").replace(/\s+/g, " ").trim().replace(/ /g, "_");
    return (s || "file") + "." + ext;
  }

  // -------------------------------------------------------------------- cards
  function chipsFor(e) {
    var j = e.job, out = [];
    if (j.score !== undefined && j.score !== null && isFinite(+j.score)) out.push(h("span", { class: "chip", text: "Match " + (+j.score).toFixed(1) }));
    if (j.fresh) out.push(h("span", { class: "chip plain", text: str(j.fresh, 24) }));
    if (j.stale) out.push(h("span", { class: "chip warn", text: "May be filled" }));
    return out;
  }
  function viewLink(j) {
    var url = safeUrl(j.url);
    return url ? h("a", { class: "link", href: url, target: "_blank", rel: "noopener noreferrer", text: "View job" }) : null;
  }
  function head(e) {
    var j = e.job;
    var kids = [
      h("h3", { text: str(j.role, 160) || "Untitled role" }),
      h("div", { class: "where", text: [str(j.company, 100), str(j.place, 100)].filter(Boolean).join(" · ") })
    ];
    // Once it is sent, the old preparing/filling note is history: the stage bar says where it stands.
    if (e.note && APPLIED.indexOf(e.status) < 0) kids.push(h("div", { class: "jobnote", text: e.note }));
    return kids;
  }

  // Where a sent application stands: Sent > Replied > Test > Interview > Offer (or No).
  var STAGES = [["submitted", "Sent"], ["acknowledged", "Replied"], ["test", "Test"], ["interview", "Interview"], ["offer", "Offer"]];
  function stageBar(e) {
    if (APPLIED.indexOf(e.status) < 0) return null;
    var at = -1;
    STAGES.forEach(function (st, i) { if (st[0] === e.status) at = i; });
    var no = e.status === "rejected";
    var steps = STAGES.map(function (st, i) {
      var cls = i === at ? "stage now" : i < at ? "stage done" : "stage";
      return h("li", { class: cls, text: st[1] });
    });
    if (no) steps = [h("li", { class: "stage done", text: "Sent" }), h("li", { class: "stage now no", text: "They said no" })];
    var kids = [h("ol", { class: "stages", "aria-label": "Stage: " + STATUS_LABEL[e.status] }, steps)];
    if (e.mail_on) kids.push(h("div", { class: "frommail", text: "Moved here by your email, " + shortDate(e.mail_on) }));
    else if (/^mail:/i.test(e.note || "")) kids.push(h("div", { class: "frommail", text: "Moved here by your email" }));
    return h("div", { class: "stagewrap" }, kids);
  }

  // The x in a card's corner, on every card, one tap, with Undo.
  // A job still open or in progress goes to Done (Passed); one already in Done is hidden.
  function removeX(e) {
    var j = e.job, finished = DONE.indexOf(e.status) >= 0, was = e.status;
    return h("button", {
      type: "button", class: "xbtn", text: "\u00d7", disabled: !canWrite(),
      "aria-label": (finished ? "Hide " : "Remove ") + str(j.company, 60),
      title: finished ? "Hide from the page" : "Remove (moves to Done)",
      onclick: function () {
        if (tooSoon()) return;
        if (finished) {
          writeState(j, { hidden: true }).then(function (ok) {
            if (ok) toast("Hidden.", "Undo", function () { writeState(j, { hidden: false }); });
          });
          return;
        }
        setStatus(j, "skipped", { skipped_from: was }).then(function (ok) {
          if (ok) toast("Removed.", "Undo", function () { setStatus(j, was === "skipped" ? "shortlisted" : was); });
        });
      }
    });
  }
  // Where "Put it back" sends a passed job: the stage it was at, if that meant anything.
  function backFrom(e) {
    var keep = ["tailored", "filled", "submitted", "acknowledged", "test", "interview"];
    return keep.indexOf(e.from) >= 0 ? e.from : "shortlisted";
  }
  // One line of dates: when it was sent, when it closes, when it last changed.
  function trackLine(e) {
    var bits = [], j = e.job;
    var sent = ["submitted", "acknowledged", "test", "interview", "offer", "rejected"].indexOf(e.status) >= 0;
    if (sent && e.applied_on && parseWhen(e.applied_on)) bits.push("Sent " + shortDate(e.applied_on) + " (" + ago(e.applied_on) + ")");
    var c = parseWhen(j.closes);
    if (!sent && c && DONE.indexOf(e.status) < 0 && e.status !== "shortlisted") {
      var n = daysFromToday(c.date);
      bits.push(n < 0 ? "Closed " + shortDate(j.closes) : "Closes " + niceDate(c.date) + (n > 1 ? " (" + n + " days)" : ""));
    }
    if (e.at && parseWhen(e.at)) bits.push("Updated " + ago(e.at));
    return bits.length ? h("div", { class: "track", text: bits.join(" · ") }) : null;
  }

  function todoCard(e, held) {
    var j = e.job, kids = head(e);
    var card;
    if (held && j.held_reason) kids.push(h("div", { class: "chips" }, [h("span", { class: "chip warn", text: str(j.held_reason, 90) })]));
    else {
      if (j.why) kids.push(h("div", { class: "why", text: str(j.why, 140) }));
      var chips = chipsFor(e);
      if (chips.length) kids.push(h("div", { class: "chips" }, chips));
    }
    var ready = canWrite();
    var apply = h("button", {
      type: "button", class: "btn " + (held ? "" : "primary"), text: held ? "Apply anyway" : "Apply",
      disabled: !ready, onclick: function () { onApply(j, card); }
    });
    var pass = h("button", {
      type: "button", class: "btn quiet", text: "Not for me", disabled: !ready,
      onclick: function () {
        if (tooSoon()) return;
        setStatus(j, "skipped").then(function (ok) {
          if (ok) toast("Moved to Done.", "Undo", function () { setStatus(j, "shortlisted"); });
        });
      }
    });
    kids.push(h("div", { class: "row" }, [apply, held ? null : pass, viewLink(j)]));
    var t = trackLine(e);
    if (t) kids.splice(2, 0, t);
    kids.unshift(removeX(e));
    card = h("article", { class: "card", "data-key": j.key }, kids);
    return card;
  }

  // Nothing confirms this job is open to apply to yet, so it has no Apply button.
  function notOpenCard(e) {
    var j = e.job, kids = head(e);
    kids.push(h("div", { class: "chips" }, [
      h("span", { class: "chip warn", text: "Not open yet" }),
      j.held_reason ? h("span", { class: "chip", text: str(j.held_reason, 90) }) : null
    ]));
    kids.push(h("div", { class: "row" }, [viewLink(j)]));
    kids.unshift(removeX(e));
    return h("article", { class: "card", "data-key": j.key }, kids);
  }

  function eventsBlock(e) {
    var j = e.job;
    var items = e.events.map(function (ev, idx) {
      var p = parseWhen(ev.when);
      var label = EVENT_LABEL[ev.kind] + " · " + niceDate(p.date) + (p.time ? ", " + p.time : "");
      return h("li", null, [
        h("span", { text: label }),
        ev.detail ? h("span", { class: "meta", text: ev.detail }) : null,
        h("button", {
          type: "button", class: "btn quiet small", text: "Remove", disabled: !canWrite(), "aria-label": "Remove " + label,
          onclick: function () {
            // Take this one date out of the list as it stands now, not as it was drawn.
            var now = eff(j).events, cut = -1;
            for (var i = 0; i < now.length; i++) {
              if (now[i].kind === ev.kind && now[i].when === ev.when && now[i].detail === ev.detail) { cut = i; break; }
            }
            if (cut < 0) { renderAll(true); return; }
            writeState(j, { events: now.filter(function (_, n) { return n !== cut; }) });
          }
        })
      ]);
    });
    var block = [];
    if (items.length) block.push(h("ul", { class: "events" }, items));
    if (S.adding[j.key]) {
      var kindId = "kind-" + j.key, dateId = "date-" + j.key, timeId = "time-" + j.key;
      var kindSel = h("select", { id: kindId, "aria-label": "What is it" }, [
        h("option", { value: "interview", text: "Interview" }),
        h("option", { value: "test", text: "Test" }),
        h("option", { value: "deadline", text: "Deadline" })
      ]);
      var dateIn = h("input", { id: dateId, type: "date", "aria-label": "Date", min: todayIso() });
      var timeIn = h("input", { id: timeId, type: "time", "aria-label": "Time, if known" });
      block.push(h("form", {
        class: "addform",
        onsubmit: function (evt) {
          evt.preventDefault();
          var d = dateIn.value, t = timeIn.value;
          var when = d ? (t ? d + "T" + t : d) : "";
          if (!parseWhen(when)) { toast("Pick a date first."); return; }
          var cur = eff(j);                      // as it stands now: Claude may have added a date meanwhile
          var next = cur.events.concat([{ kind: kindSel.value, when: when, detail: "", source: "you" }]);
          delete S.adding[j.key];
          var fields = { events: cleanEvents(next) };
          // A date for a test or interview moves the job to that stage if it is behind it.
          var order = ["preparing", "tailored", "filled", "submitted", "acknowledged", "test", "interview"];
          if ((kindSel.value === "test" || kindSel.value === "interview") &&
              order.indexOf(cur.status) >= 0 && order.indexOf(cur.status) < order.indexOf(kindSel.value)) {
            fields.status = kindSel.value;
          }
          writeState(j, fields, "Date saved.");
          redrawCard(j.key, "button");
        }
      }, [kindSel, dateIn, timeIn,
        h("button", { type: "submit", class: "btn small", text: "Save" }),
        h("button", { type: "button", class: "btn quiet small", text: "Cancel", onclick: function () { delete S.adding[j.key]; delete S.dirty[j.key]; renderAll(true); } })
      ]));
    } else {
      block.push(h("button", {
        type: "button", class: "btn quiet small", text: "Add a date", disabled: !canWrite(),
        onclick: function () { S.adding[j.key] = true; renderAll(); var f = document.getElementById("date-" + j.key); if (f) f.focus(); }
      }));
    }
    return block;
  }

  function packBlock(e) {
    var j = e.job, p = e.pack, steps = [], n = 1;
    var canDl = !!S.caps.downloads && !!S.db;
    if (p.cv_parts) {
      var cvBtn = h("button", { type: "button", class: "btn small", text: "Download CV", disabled: !canDl });
      cvBtn.addEventListener("click", function () { downloadFile(j, "cv", fileName(p.cv_name || ("Francois Guy CV " + j.company), "pdf"), p.cv_parts, cvBtn, p.built_at, p.cv_bytes); });
      steps.push(h("div", { class: "step" }, [h("span", { class: "n", text: String(n++) }), cvBtn]));
      if (p.cv_preview_parts) steps.push(cvPreview(e));
    }
    if (typeof p.letter_text === "string" && p.letter_text) {
      var copyBtn = h("button", { type: "button", class: "btn small", text: "Copy cover letter" });
      copyBtn.addEventListener("click", function () { copyText(p.letter_text, copyBtn); });
      var row = [h("span", { class: "n", text: String(n++) }), copyBtn];
      if (p.letter_parts) {
        var lBtn = h("button", { type: "button", class: "btn small", text: "Download letter", disabled: !canDl });
        lBtn.addEventListener("click", function () { downloadFile(j, "letter", fileName(p.letter_name || ("Francois Guy Cover Letter " + j.company), "pdf"), p.letter_parts, lBtn, p.built_at, p.letter_bytes); });
        row.push(lBtn);
      }
      steps.push(h("div", { class: "step" }, row));
      steps.push(h("details", null, [h("summary", { text: "Read the letter" }), h("div", { class: "letter", text: str(p.letter_text, 8000) })]));
    }
    var answers = Array.isArray(p.answers) ? p.answers.filter(function (a) { return a && typeof a === "object" && a.q; }).slice(0, 80) : [];
    if (answers.length) {
      var det = h("details", { open: !!S.openAnswers[j.key] }, [
        h("summary", { text: "Form answers (" + answers.length + ")" }),
        h("div", { class: "answers" }, answers.map(function (a) {
          var val = str(a.a, 4000);
          var b = h("button", { type: "button", class: "btn small", text: "Copy" });
          b.addEventListener("click", function () { copyText(val, b); });
          return h("div", { class: "qa" }, [h("div", { class: "q", text: str(a.q, 200) }), h("div", { class: "a", text: val }), b]);
        }))
      ]);
      det.addEventListener("toggle", function () { if (det.open) S.openAnswers[j.key] = true; else delete S.openAnswers[j.key]; });
      steps.push(h("div", { class: "step" }, [h("span", { class: "n", text: String(n++) }), det]));
    }
    var flags = Array.isArray(p.flags) ? p.flags.filter(function (f) { return typeof f === "string" && f; }).slice(0, 12) : [];
    if (flags.length) {
      steps.push(h("div", null, [h("div", { class: "status", text: "Left for you" }), h("ul", { class: "flags" }, flags.map(function (f) { return h("li", { text: str(f, 160) }); }))]));
    }
    var link = safeUrl(p.link) || safeUrl(j.url);
    if (link) {
      steps.push(h("div", { class: "step" }, [h("span", { class: "n", text: String(n++) }),
        h("a", { class: "btn small", href: link, target: "_blank", rel: "noopener noreferrer", text: "Open the application" })]));
    }
    return h("div", { class: "steps" }, steps);
  }

  function doingCard(e) {
    var j = e.job, kids = head(e), card;
    var line = STATUS_LABEL[e.status];
    if (e.status === "submitted" && e.applied_on) {
      var p = parseWhen(e.applied_on);
      if (p && -daysFromToday(p.date) >= CHASE_DAYS) kids.push(h("div", { class: "chips" }, [h("span", { class: "chip warn", text: "No reply in " + (-daysFromToday(p.date)) + " days. Chase?" })]));
    }
    var sb = stageBar(e);
    if (!sb) kids.splice(0, 0, h("div", { class: "status live", text: line }));
    var tl = trackLine(e);
    if (tl) kids.splice(sb ? 2 : 3, 0, tl);
    if (sb) kids.push(sb);

    if (e.status === "preparing") {
      var msg = e.signal === "queued" ? "Saved. Claude picks it up at its next check; nothing else for you to do."
        : e.signal === "sending" ? "Asking Claude…"
        : "Building your CV, letter and answers. You'll get an alert.";
      kids.push(h("div", { class: "why", text: msg }));
      var row = [];
      row.push(h("button", { type: "button", class: "btn quiet small", text: "Cancel", disabled: !canWrite(), onclick: function () { if (tooSoon()) return; setStatus(j, "shortlisted", { signal: "" }); } }));
      row.push(viewLink(j));
      kids.push(h("div", { class: "row" }, row));
    } else if (e.status === "filled") {
      kids.push(h("div", { class: "why", text: "Your form is filled in and waiting in a Chrome tab (" + str(j.company, 60) + "). Check it there and press Submit." }));
      var formAt = safeUrl(e.form_url) || (e.pack && safeUrl(e.pack.link)) || safeUrl(j.url);
      if (formAt) kids.push(h("div", { class: "row" }, [h("a", {
        class: "btn primary", href: "http://127.0.0.1:8771/focus?u=" + encodeURIComponent(formAt),
        target: "_blank", rel: "noopener noreferrer", text: "Go to the filled form"
      })]));
      if (e.pack) kids.push(packBlock(e));
      kids.push(h("div", { class: "meta", text: "After you press Submit in Chrome, press “I sent it” here." }));
      kids.push(h("div", { class: "row" }, [
        h("button", {
          type: "button", class: "btn primary", text: "I sent it", disabled: !canWrite(),
          onclick: function () {
            if (tooSoon()) return;
            setStatus(j, "submitted", { applied_on: todayIso() }).then(function (ok) {
              if (ok) toast("Marked as sent.", "Undo", function () { setStatus(j, "filled", { applied_on: "" }); });
            });
          }
        }),
        h("button", { type: "button", class: "btn quiet", text: "Not for me", disabled: !canWrite(), onclick: function () { if (tooSoon()) return; var w = eff(j).status; setStatus(j, "skipped", { skipped_from: w }).then(function (ok) { if (ok) toast("Moved to Done.", "Undo", function () { setStatus(j, w); }); }); } })
      ]));
    } else if (e.status === "tailored") {
      if (e.pack) kids.push(packBlock(e));
      else kids.push(h("div", { class: "why", text: "Pack is ready. Your form gets filled in Chrome at the next check." }));
      kids.push(h("div", { class: "row" }, [
        h("button", {
          type: "button", class: "btn primary", text: "I sent it", disabled: !canWrite(),
          onclick: function () {
            if (tooSoon()) return;
            setStatus(j, "submitted", { applied_on: todayIso() }).then(function (ok) {
              if (ok) toast("Marked as sent.", "Undo", function () { setStatus(j, "tailored", { applied_on: "" }); });
            });
          }
        }),
        h("button", { type: "button", class: "btn quiet", text: "Not for me", disabled: !canWrite(), onclick: function () { if (tooSoon()) return; var w = eff(j).status; setStatus(j, "skipped", { skipped_from: w }).then(function (ok) { if (ok) toast("Moved to Done.", "Undo", function () { setStatus(j, w); }); }); } })
      ]));
    } else {
      var sel = h("select", { id: "move-" + j.key, "aria-label": "Update " + str(j.company, 60), disabled: !canWrite() }, [
        h("option", { value: "", text: "Update…" }),
        h("option", { value: "acknowledged", text: "They replied" }),
        h("option", { value: "test", text: "Test" }),
        h("option", { value: "interview", text: "Interview" }),
        h("option", { value: "offer", text: "Offer" }),
        h("option", { value: "rejected", text: "They said no" }),
        h("option", { value: "submitted", text: "Back to Sent" })
      ]);
      sel.addEventListener("change", function () {
        var v = sel.value; sel.value = "";
        var was = eff(j).status;               // as it stands now, not as it was drawn
        if (!v || v === was) return;
        setStatus(j, v).then(function (ok) { if (ok) toast("Updated.", "Undo", function () { setStatus(j, was); }); });
        redrawCard(j.key, "select");
      });
      kids.push.apply(kids, eventsBlock(e));
      kids.push(h("div", { class: "row" }, [sel, e.pack ? null : viewLink(j)]));
      if (e.pack) {
        kids.push(h("details", null, [h("summary", { text: "What I sent" }), packBlock(e)]));
      }
    }
    kids.unshift(removeX(e));
    card = h("article", { class: "card", "data-key": j.key }, kids);
    return card;
  }

  function doneCard(e) {
    var j = e.job, kids = head(e);
    var cls = e.status === "offer" ? "status live" : e.status === "rejected" ? "status bad" : "status";
    var sb = stageBar(e);
    if (!sb) kids.splice(0, 0, h("div", { class: cls, text: STATUS_LABEL[e.status] }));
    var back = e.status === "skipped" ? backFrom(e) : "submitted";
    var tl = trackLine(e);
    if (tl) kids.splice(sb ? 2 : 3, 0, tl);
    if (sb) kids.push(sb);
    kids.push(h("div", { class: "row" }, [
      h("button", { type: "button", class: "btn quiet small", text: e.status === "skipped" ? "Put it back" : "Back to waiting", disabled: !canWrite(), onclick: function () { if (tooSoon()) return; setStatus(j, back); } }),
      viewLink(j)
    ]));
    kids.unshift(removeX(e));
    return h("article", { class: "card", "data-key": j.key }, kids);
  }

  // A hidden job: only reachable from the Hidden list at the bottom of Done.
  function hiddenCard(e) {
    var j = e.job;
    return h("article", { class: "card slim", "data-key": j.key }, [
      h("div", { class: "where", text: [str(j.role, 120), str(j.company, 80)].filter(Boolean).join(" · ") }),
      h("div", { class: "row" }, [h("button", {
        type: "button", class: "btn quiet small", text: "Show again", disabled: !canWrite(),
        onclick: function () { if (tooSoon()) return; writeState(j, { hidden: false }, "Back in Done."); }
      })])
    ]);
  }

  // After a card's own field saved: redraw it even though it holds focus, then
  // give focus back so the keyboard is not left nowhere.
  function redrawCard(key, focusTag) {
    renderAll(true);
    var cards = document.querySelectorAll("article.card");
    for (var i = 0; i < cards.length; i++) {
      if (cards[i].getAttribute("data-key") !== key) continue;
      if (cards[i].offsetParent === null) continue;      // on a tab that is not showing
      var t = cards[i].querySelector(focusTag + ":not([disabled])");
      if (t) { try { t.focus(); } catch (err) { /* fine */ } }
      return;
    }
  }

  // What a card shows, as a string: if it has not changed, the card is left alone.
  function sig(e, kind) {
    return JSON.stringify([kind, e.status, e.events, e.applied_on, e.signal, e.note, e.mail_on, e.form_url, e.hidden, e.from, e.at, e.pack ? [e.pack.built_at, e.pack.cv_parts, e.pack.letter_parts, e.pack.cv_preview_parts, e.pack.cv_preview_bytes, (e.pack.answers || []).length] : 0,
      canWrite(), !!S.caps.downloads, !!S.adding[e.job.key], todayIso()]);
  }
  function holdsFocus(el) {
    var a = document.activeElement;
    return !!a && el.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName);
  }
  // Bring a list's children in line with `items`, keeping cards that have not changed
  // and never rebuilding one that holds a field he is typing in.
  function reconcile(box, items, force) {
    var have = {};
    var kids = Array.prototype.slice.call(box.children);
    for (var i = 0; i < kids.length; i++) {
      var k = kids[i].getAttribute("data-key");
      if (k) have[k] = kids[i]; else box.removeChild(kids[i]);
    }
    var prev = null;
    for (var n = 0; n < items.length; n++) {
      var it = items[n], key = it.e.job.key, old = have[key], el = old;
      delete have[key];
      var s = sig(it.e, it.kind);
      if (!old || old._sig !== s) {
        if (old && !force && holdsFocus(old)) {
          S.dirty[key] = true;
        } else {
          el = it.build(it.e);
          el._sig = s;
          if (old) box.replaceChild(el, old); else box.appendChild(el);
          delete S.dirty[key];
        }
      }
      var want = prev ? prev.nextSibling : box.firstChild;
      if (el !== want) box.insertBefore(el, want);
      prev = el;
    }
    for (var gone in have) if (Object.prototype.hasOwnProperty.call(have, gone)) box.removeChild(have[gone]);
  }

  function renderNext(all) {
    var box = document.getElementById("next"), list = document.getElementById("next-list");
    if (!box || !list) return;
    var rows = [];
    all.forEach(function (e) {
      if (DONE.indexOf(e.status) >= 0) return;
      var seenDeadline = {};
      e.events.forEach(function (ev) {
        var p = parseWhen(ev.when);
        var n = daysFromToday(p.date);
        if (ev.kind === "deadline") seenDeadline[ev.when.slice(0, 10)] = true;
        if (n >= 0 && n <= 14) rows.push({ when: ev.when, n: n, p: p, label: EVENT_LABEL[ev.kind], e: e });
      });
      // The posting's own closing date, while he has not sent it yet.
      var c = parseWhen(e.job.closes);
      var unsent = ["preparing", "tailored", "filled"].indexOf(e.status) >= 0 ||
        (e.status === "shortlisted" && e.job.tier === "main" && e.job.listed !== false);
      if (c && unsent && !seenDeadline[e.job.closes.slice(0, 10)]) {
        var n2 = daysFromToday(c.date);
        if (n2 >= 0 && n2 <= 14) rows.push({ when: e.job.closes.slice(0, 10), n: n2, p: c, label: "Closes", e: e });
      }
    });
    rows.sort(function (a, b) { return a.when < b.when ? -1 : a.when > b.when ? 1 : 0; });
    list.textContent = "";
    rows.slice(0, 8).forEach(function (r) {
      list.appendChild(h("li", { class: r.n === 0 ? "today" : "" }, [
        h("span", { class: "when", text: niceDate(r.p.date) + (r.p.time ? " " + r.p.time : "") }),
        h("span", { class: "what", text: r.label + " · " + str(r.e.job.company, 40) + " · " + str(r.e.job.role, 50) })
      ]));
    });
    box.hidden = rows.length === 0;
  }

  // The numbers across the top. Each one opens the tab it counts.
  function renderStats(all) {
    var box = document.getElementById("stats");
    if (!box) return;
    var n = function (list) { return all.filter(function (e) { return list.indexOf(e.status) >= 0; }).length; };
    var sent = n(["submitted", "acknowledged", "test", "interview", "offer", "rejected"]);
    var heard = n(["acknowledged", "test", "interview", "offer", "rejected"]);
    var tiles = [
      { label: "Needs you", v: n(["tailored", "filled"]), tab: "doing", hot: true },
      { label: "Applied", v: sent, tab: "applied" },
      { label: "Waiting", v: n(["submitted", "acknowledged"]), tab: "applied" },
      { label: "Tests & interviews", v: n(["test", "interview"]), tab: "applied" },
      { label: "Offers", v: n(["offer"]), tab: "applied" }
    ];
    box.textContent = "";
    tiles.forEach(function (t) {
      box.appendChild(h("button", {
        type: "button", class: "stat" + (t.hot && t.v ? " hot" : ""),
        onclick: function () { selectTab(t.tab); }
      }, [h("span", { class: "v", text: String(t.v) }), h("span", { class: "l", text: t.label })]));
    });
    var line = document.getElementById("stats-line");
    if (line) {
      line.textContent = sent ? "Heard back from " + heard + " of " + sent + " sent" + (n(["rejected"]) ? " · " + n(["rejected"]) + " said no" : "") : "";
      line.hidden = !sent;
    }
  }

  function countryOf(j) {
    if (j.country === "us" || j.country === "uk") return j.country;
    return /(,\s*(US|USA|U\.S\.)\s*$)|United States|\bUSA\b/i.test(j.place || "") ? "us" : "uk";
  }
  function inCountry(e) { return countryOf(e.job) === S.country; }

  function matches(e) {
    if (!S.q) return true;
    var j = e.job;
    var hay = [j.role, j.company, j.place, e.note, STATUS_LABEL[e.status]].join(" ").toLowerCase();
    return S.q.split(/\s+/).every(function (w) { return !w || hay.indexOf(w) >= 0; });
  }

  // A group is a heading plus a list. It hides itself when it has nothing in it.
  function fillGroup(id, items, kind, build, force) {
    reconcile(document.getElementById("list-" + id), items.map(function (e) { return { e: e, kind: kind, build: build }; }), force);
    var g = document.getElementById("g-" + id);
    if (g) {
      g.hidden = items.length === 0;
      var c = g.querySelector(".gcount");
      if (c) c.textContent = String(items.length);
    }
  }

  function renderAll(force) {
    var every = DATA.jobs.map(eff);
    // How many are waiting to do in each country, shown on the switch.
    ["uk", "us"].forEach(function (c) {
      var b = document.getElementById("c-" + c);
      if (!b) return;
      b.setAttribute("aria-pressed", S.country === c ? "true" : "false");
      var n = every.filter(function (e) { return countryOf(e.job) === c && !e.hidden && tabOf(e) === "todo" && e.job.tier === "main" && e.job.listed !== false; }).length;
      var cnt = b.querySelector(".count");
      if (cnt) cnt.textContent = String(n);
    });
    var everything = every.filter(inCountry);
    var all = everything.filter(function (e) { return !(e.hidden && DONE.indexOf(e.status) >= 0); });
    var hiddenJobs = everything.filter(function (e) { return e.hidden && DONE.indexOf(e.status) >= 0; });
    var shown = all.filter(matches);
    var todo = [], held = [], notopen = [], act = [], prep = [], interview = [], test = [], heard = [], wait = [], offer = [], no = [], passed = [];
    shown.forEach(function (e) {
      var s = e.status;
      if (s === "tailored" || s === "filled") act.push(e);
      else if (s === "preparing") prep.push(e);
      else if (s === "interview") interview.push(e);
      else if (s === "test") test.push(e);
      else if (s === "acknowledged") heard.push(e);
      else if (s === "submitted") wait.push(e);
      else if (s === "offer") offer.push(e);
      else if (s === "rejected") no.push(e);
      else if (s === "skipped") passed.push(e);
      else if (e.job.tier === "notopen") notopen.push(e);
      else if (e.job.tier === "held") held.push(e);
      else if (e.job.listed !== false) todo.push(e);
    });
    var rank = function (a, b) { return (+b.job.score || 0) - (+a.job.score || 0); };
    // Closing within two weeks goes first, soonest first; then best match.
    var soon = function (e) {
      var c = parseWhen(e.job.closes);
      if (!c) return Infinity;
      var d = daysFromToday(c.date);
      return d >= 0 && d <= 14 ? d : Infinity;
    };
    var urgent = function (a, b) { var x = soon(a), y = soon(b); return x !== y ? (x < y ? -1 : 1) : rank(a, b); };
    todo.sort(urgent); held.sort(rank); notopen.sort(rank); act.sort(urgent); prep.sort(rank);
    var byEvent = function (a, b) {
      var x = a.events.length ? a.events[0].when : "9", y = b.events.length ? b.events[0].when : "9";
      return x < y ? -1 : x > y ? 1 : rank(a, b);
    };
    interview.sort(byEvent); test.sort(byEvent);
    var oldest = function (a, b) { return (a.applied_on || "9") < (b.applied_on || "9") ? -1 : (a.applied_on || "9") > (b.applied_on || "9") ? 1 : rank(a, b); };
    wait.sort(oldest); heard.sort(oldest);
    var newest = function (a, b) { return (a.at || "") > (b.at || "") ? -1 : (a.at || "") < (b.at || "") ? 1 : 0; };
    offer.sort(newest); no.sort(newest); passed.sort(newest);
    hiddenJobs.sort(newest);

    renderNext(all);
    renderStats(everything);      // hiding a finished job tidies the list; it still counts
    var counts = { todo: todo.length, doing: act.length + prep.length, applied: interview.length + test.length + heard.length + wait.length + offer.length + no.length, done: passed.length };
    TABS.forEach(function (t) {
      var b = document.getElementById("tab-" + t);
      if (!b) return;
      b.setAttribute("aria-selected", S.tab === t ? "true" : "false");
      b.tabIndex = S.tab === t ? 0 : -1;
      var c = b.querySelector(".count");
      if (c) c.textContent = String(counts[t]);
      var panel = document.getElementById("panel-" + t);
      if (panel) panel.hidden = S.tab !== t;
    });

    reconcile(document.getElementById("list-todo"), todo.map(function (e) { return { e: e, kind: "todo", build: function (x) { return todoCard(x, false); } }; }), force);
    reconcile(document.getElementById("list-held"), held.map(function (e) { return { e: e, kind: "held", build: function (x) { return todoCard(x, true); } }; }), force);
    reconcile(document.getElementById("list-notopen"), notopen.map(function (e) { return { e: e, kind: "notopen", build: notOpenCard }; }), force);
    fillGroup("act", act, "doing", doingCard, force);
    fillGroup("interview", interview, "applied", doingCard, force);
    fillGroup("test", test, "applied", doingCard, force);
    fillGroup("heard", heard, "applied", doingCard, force);
    fillGroup("wait", wait, "applied", doingCard, force);
    fillGroup("prep", prep, "doing", doingCard, force);
    fillGroup("offer", offer, "applied", doneCard, force);
    fillGroup("no", no, "applied", doneCard, force);
    fillGroup("passed", passed, "done", doneCard, force);
    fillGroup("hidden", S.q ? hiddenJobs.filter(matches) : hiddenJobs, "hidden", hiddenCard, force);

    var heldBox = document.getElementById("held");
    if (heldBox) {
      heldBox.hidden = held.length === 0;
      var hs = document.getElementById("held-count");
      if (hs) hs.textContent = "Held back · " + held.length;
    }
    var noBox = document.getElementById("notopen");
    if (noBox) {
      noBox.hidden = notopen.length === 0;
      var ns = document.getElementById("notopen-count");
      if (ns) ns.textContent = "Not open yet · " + notopen.length;
    }
    var show = function (id, on) { var el = document.getElementById(id); if (el) el.hidden = !on; };
    var searching = S.q ? "Nothing matches “" + S.q + "”." : "";
    var empty = function (id, n, text) {
      var el = document.getElementById(id);
      if (!el) return;
      el.hidden = n !== 0;
      el.textContent = searching || text;
    };
    empty("empty-todo", todo.length, "Nothing new today.");
    empty("empty-doing", counts.doing, "Nothing in progress. Press Apply on a job.");
    empty("empty-applied", counts.applied, "Nothing sent yet. After you press Submit on a form, press “I sent it” and it shows here.");
    empty("empty-done", counts.done + hiddenJobs.length, "Nothing here yet.");
    show("search-clear", !!S.q);
  }

  // --------------------------------------------------------------------- tabs
  function selectTab(t, focus) {
    if (TABS.indexOf(t) < 0) t = "todo";
    S.tab = t;
    try { localStorage.setItem("jobsearch.tab", t); } catch (e) { /* fine without it */ }
    renderAll();
    if (focus) { var b = document.getElementById("tab-" + t); if (b) b.focus(); }
  }
  function wireTabs() {
    var names = TABS;
    names.forEach(function (t, i) {
      var b = document.getElementById("tab-" + t);
      if (!b) return;
      b.addEventListener("click", function () { selectTab(t); });
      b.addEventListener("keydown", function (evt) {
        if (evt.key === "ArrowRight") { evt.preventDefault(); selectTab(names[(i + 1) % names.length], true); }
        if (evt.key === "ArrowLeft") { evt.preventDefault(); selectTab(names[(i + names.length - 1) % names.length], true); }
      });
    });
    try { var saved = localStorage.getItem("jobsearch.tab"); if (names.indexOf(saved) >= 0) S.tab = saved; } catch (e) { /* fine */ }
  }

  // ---------------------------------------------------------------- saved data
  function settle(p, ms) {
    // Resolve to the capability, or null if it does not answer in time or throws.
    return new Promise(function (resolve) {
      var done = false;
      var t = setTimeout(function () { if (!done) { done = true; resolve(null); } }, ms);
      Promise.resolve().then(function () { return p(); }).then(function (v) {
        if (!done) { done = true; clearTimeout(t); resolve(v || null); }
      }, function () {
        if (!done) { done = true; clearTimeout(t); resolve(null); }
      });
    });
  }
  function use(name) {
    return function () {
      if (!window.claude || typeof window.claude.use !== "function") return null;
      return window.claude.use(name);
    };
  }
  function takeDocs(snap, into) {
    var seen = {};
    var docs = snap && Array.isArray(snap.docs) ? snap.docs : [];
    for (var i = 0; i < docs.length; i++) {
      var d = docs[i];
      if (!d || !d.exists || typeof d.id !== "string") continue;
      var body = d.data();
      if (body && typeof body === "object") { into[d.id] = body; seen[d.id] = true; }
    }
    return seen;
  }
  function startDb(db) {
    S.db = db;
    S.loadTimer = setTimeout(function () {
      if (!S.dbLive) setNote("Can't reach your saved data yet. Buttons switch on when it loads.");
    }, 10000);
    var onLive = function (snap) {
      if (snap && snap.metadata && snap.metadata.fromCache === false && !S.dbLive) {
        S.dbLive = true;
        if (S.loadTimer) { clearTimeout(S.loadTimer); S.loadTimer = null; }
        setNote("");
      }
    };
    var onDead = function () {
      S.dbOff = true;
      if (S.loadTimer) { clearTimeout(S.loadTimer); S.loadTimer = null; }
      setNote("Saved data isn't available right now. You can still read the list.");
      renderAll();
    };
    try {
      db.collection("state").onSnapshot(function (snap) {
        var fresh = {};
        takeDocs(snap, fresh);
        var confirmed = {}, k;
        for (k in fresh) if (Object.prototype.hasOwnProperty.call(fresh, k)) confirmed[k] = fresh[k];
        S.saved = confirmed;
        // A tap that is still being saved stays on screen, whatever else arrives.
        for (k in S.pending) {
          if (!Object.prototype.hasOwnProperty.call(S.pending, k) || !S.pending[k]) continue;
          if (S.overlay[k]) fresh[k] = S.overlay[k];
        }
        S.overlay = fresh;
        onLive(snap);
        renderAll();
      }, onDead);
      db.collection("packs").onSnapshot(function (snap) {
        var fresh = {};
        takeDocs(snap, fresh);
        S.packs = fresh;
        renderAll();
      }, function () { /* the list still works without packs */ });
    } catch (e) { onDead(); }
  }

  function wireCountry() {
    try { var saved = localStorage.getItem("jobsearch.country"); if (saved === "uk" || saved === "us") S.country = saved; } catch (e) { /* fine */ }
    ["uk", "us"].forEach(function (c) {
      var b = document.getElementById("c-" + c);
      if (!b) return;
      b.addEventListener("click", function () {
        S.country = c;
        try { localStorage.setItem("jobsearch.country", c); } catch (e) { /* fine without it */ }
        renderAll(true);
      });
    });
  }

  function wireSearch() {
    var box = document.getElementById("search"), clear = document.getElementById("search-clear");
    if (!box) return;
    box.addEventListener("input", function () { S.q = box.value.trim().toLowerCase().slice(0, 60); renderAll(); });
    if (clear) clear.addEventListener("click", function () { box.value = ""; S.q = ""; renderAll(); box.focus(); });
  }

  function boot() {
    wireTabs();
    wireCountry();
    wireSearch();
    var meta = document.getElementById("meta");
    if (meta) {
      var bits = [];
      if (DATA.generated) bits.push("Updated " + str(DATA.generated, 40));
      bits.push(DATA.mail === "on" ? "Mail watch on" : "Mail watch off");
      meta.textContent = bits.join(" · ");
    }
    renderAll();
    document.addEventListener("focusout", function () {
      // A card that changed while he was typing in it is redrawn once he leaves it.
      setTimeout(function () { for (var k in S.dirty) { if (Object.prototype.hasOwnProperty.call(S.dirty, k)) { renderAll(); break; } } }, 0);
    });
    settle(use("db"), 75000).then(function (db) {
      if (db && typeof db.collection === "function") startDb(db);
      else { S.dbOff = true; setNote("Changes can't be saved in this view. Open the page in Claude to use the buttons."); renderAll(); }
    });
    S.mcpReady = settle(use("mcp"), 75000).then(function (v) { S.caps.mcp = v; return v; });
    settle(use("comments"), 75000).then(function (v) { S.caps.comments = v; });
    settle(use("downloads"), 75000).then(function (v) { S.caps.downloads = v; renderAll(); });
    // Dates roll over at midnight; "Today" and "Tomorrow" must follow.
    setInterval(function () { renderAll(); }, 10 * 60 * 1000);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
