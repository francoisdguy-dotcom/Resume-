/* A stand-in for the page's host, for tests only. Never shipped in the page.
 * It keeps documents in memory, calls listeners the way the real store does,
 * and records every call so a test can prove what was and was not done. */
(function () {
  var OPTS = window.__FAKE_OPTS || {};
  var SEG = /^[A-Za-z0-9_\-.~:@+]+$/;
  function clone(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
  function checkPath(path, wantEven) {
    if (typeof path !== "string" || !path) throw new TypeError("path must be a non-empty string");
    var segs = path.split("/");
    for (var i = 0; i < segs.length; i++) if (!SEG.test(segs[i]) || segs[i] === "." || segs[i] === "..") throw new TypeError("bad segment " + segs[i]);
    if ((segs.length % 2 === 0) !== wantEven) throw new TypeError("wrong segment count for " + path);
    return segs;
  }
  function merge(into, from) {
    for (var k in from) {
      var v = from[k];
      if (v && typeof v === "object" && !Array.isArray(v) && into[k] && typeof into[k] === "object" && !Array.isArray(into[k])) merge(into[k], v);
      else into[k] = clone(v);
    }
  }
  var F = window.__fake = {
    docs: {}, listeners: {}, calls: [], saves: [], fired: [], comments: [], clipboard: [],
    opts: OPTS,
    snapOf: function (col) {
      var docs = Object.keys(F.docs).filter(function (p) { return p.indexOf(col + "/") === 0 && p.split("/").length === col.split("/").length + 1; }).sort().map(F.docSnap);
      return { docs: docs, size: docs.length, empty: !docs.length, metadata: { fromCache: !!F.opts.cacheOnly, hasPendingWrites: false }, docChanges: function () { return []; } };
    },
    docSnap: function (path) {
      var d = F.docs[path];
      return { id: path.split("/").pop(), exists: d !== undefined, data: function () { return d === undefined ? undefined : Object.freeze(clone(d)); }, metadata: { fromCache: false, hasPendingWrites: false } };
    },
    notify: function (path) {
      var col = path.split("/").slice(0, -1).join("/");
      (F.listeners[col] || []).slice().forEach(function (l) { if (l.live) l.next(F.snapOf(col)); });
    },
    // What Claude would do from its side: write a document, then listeners hear it.
    put: function (path, data) { checkPath(path, true); F.docs[path] = clone(data); F.notify(path); },
    del: function (path) { delete F.docs[path]; F.notify(path); },
    fail: function (col, code) { (F.listeners[col] || []).forEach(function (l) { if (l.live && l.error) { l.live = false; l.error({ code: code || "revoked", message: "x" }); } }); }
  };
  function wait() { return new Promise(function (r) { setTimeout(r, F.opts.writeDelay || 0); }); }
  function docRef(path) {
    checkPath(path, true);
    return {
      id: path.split("/").pop(), path: path,
      get: function () { F.calls.push(["get", path]); return wait().then(function () { if (F.opts.failReads) throw { code: "unavailable", message: "x" }; return F.docSnap(path); }); },
      set: function (data) {
        F.calls.push(["set", path, clone(data)]);
        if (!data || typeof data !== "object" || Array.isArray(data)) return Promise.reject({ code: "invalid_argument", message: "body" });
        return wait().then(function () { if (F.opts.failWrites) throw { code: "unavailable", message: "x" }; F.docs[path] = clone(data); F.notify(path); });
      },
      update: function (data) {
        F.calls.push(["update", path, clone(data)]);
        return wait().then(function () {
          if (F.opts.failWrites) throw { code: "unavailable", message: "x" };
          if (F.docs[path] === undefined) throw { code: "invalid_argument", message: "missing" };
          merge(F.docs[path], data); F.notify(path);
        });
      },
      delete: function () { F.calls.push(["delete", path]); return wait().then(function () { delete F.docs[path]; F.notify(path); }); }
    };
  }
  var db = {
    doc: docRef,
    collection: function (col) {
      checkPath(col, false);
      return {
        path: col,
        doc: function (id) { return docRef(col + "/" + id); },
        onSnapshot: function (next, error) {
          var l = { next: next, error: error, live: true };
          (F.listeners[col] = F.listeners[col] || []).push(l);
          if (F.opts.snapError) setTimeout(function () { if (l.live && error) { l.live = false; error({ code: "unavailable", message: "x" }); } }, 0);
          else if (!F.opts.silentDb) setTimeout(function () { if (l.live) next(F.snapOf(col)); }, F.opts.snapDelay || 0);
          return function () { l.live = false; };
        }
      };
    }
  };
  var mcp = {
    callTool: function (server, tool, input) {
      F.fired.push({ server: server, tool: tool, input: clone(input) });
      if (F.opts.mcpError) return Promise.reject({ code: F.opts.mcpError, message: "x" });
      return Promise.resolve({ content: [], payload: { ok: true } });
    }
  };
  var comments = {
    canSendToClaude: function () { return Promise.resolve(F.opts.canSend || "available"); },
    anchorFor: function (el) { return Promise.resolve({ path: "p", x: 0, y: 0 }); },
    sendToClaude: function (t) { F.comments.push(clone(t)); if (F.opts.commentError) return Promise.reject({ code: F.opts.commentError, message: "x" }); return Promise.resolve({ threadId: "t", commentId: "c" }); }
  };
  var downloads = {
    save: function (req) {
      var bytes = req.data instanceof Uint8Array ? Array.prototype.slice.call(req.data) : null;
      F.saves.push({ filename: req.filename, bytes: bytes, size: bytes ? bytes.length : -1 });
      if (F.opts.saveError) return Promise.reject({ code: F.opts.saveError, message: "x" });
      return Promise.resolve({ status: "saved" });
    }
  };
  var caps = { db: db, mcp: mcp, comments: comments, downloads: downloads };
  if (OPTS.seed) for (var p in OPTS.seed) F.docs[p] = clone(OPTS.seed[p]);
  if (OPTS.noClaude) return;
  window.claude = {
    use: function (name) {
      var mode = (OPTS.use || {})[name];
      if (mode === "never") return new Promise(function () {});
      if (mode === "null") return Promise.resolve(null);
      if (mode === "throw") return Promise.reject(new Error("boom"));
      return Promise.resolve(caps[name] || null);
    }
  };
})();
