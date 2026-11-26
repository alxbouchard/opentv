/* Harnais Node (sans navigateur) du Retour PHYSIQUE Samsung : exécute le VRAI xremote.js (et le relais du VRAI
 * background.js) dans un contexte vm — DOM factice minimal, horloge et minuteries manuelles, API Navigation (entrées,
 * clés, traverseTo, transition), visibilité et chrome.runtime simulés — et rejoue des scénarios DÉTERMINISTES.
 * Aucun réseau. Usage : node x_return_harness.js <dossier extension> [xremote.js de remplacement (mutant)]
 * Sortie : UNE ligne JSON { <scénario>: observations }. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const extDir = process.argv[2];
const SRC = fs.readFileSync(process.argv[3] || path.join(extDir, "xremote.js"), "utf8");
const BG = fs.readFileSync(path.join(extDir, "background.js"), "utf8");
const flush = () => new Promise((r) => setImmediate(r));

function clockNew() {
  const c = { t: 5000, seq: 0, timers: [] };
  c.setTimeout = (fn, ms) => { const id = ++c.seq; c.timers.push({ id, at: c.t + Math.max(0, ms || 0), fn }); return id; };
  c.clearTimeout = (id) => { c.timers = c.timers.filter((x) => x.id !== id); };
  c.advance = (ms) => {
    const end = c.t + ms;
    for (;;) {
      c.timers.sort((a, b) => a.at - b.at || a.id - b.id);
      const n = c.timers[0];
      if (!n || n.at > end) { break; }
      c.t = n.at;
      c.timers.shift();
      n.fn();
    }
    c.t = end;
  };
  return c;
}

class El {
  constructor(doc, attrs) {
    this.doc = doc;
    this.attrs = Object.assign({}, attrs || {});
    this.kids = [];
    this.focused = 0;
    this.clicks = 0;
    this.dispatched = 0;
    this.style = { setProperty: () => undefined };
    this.isConnected = true;
    this.textContent = "";
  }
  getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attrs, n) ? this.attrs[n] : null; }
  setAttribute(n, v) { this.attrs[n] = String(v); }
  getBoundingClientRect() { return { width: 100, height: 40 }; }
  checkVisibility() { return true; }
  closest() { return null; }
  querySelectorAll() { return this.kids; }
  focus() { this.focused++; this.doc.active = this; }
  click() { this.clicks++; }
  dispatchEvent() { this.dispatched++; }
  remove() { this.isConnected = false; }
}

// opts : path, urls (entrées, la dernière courante), feed, ack ("ok" | "refuse" | "silent" | délai ms), traverse
// ("commit" | "reject" | "hang"), hidden
function env(opts) {
  const c = clockNew();
  const sent = [];
  const pending = [];
  const log = [];
  const doc = { active: null, dialogs: [], appended: [], listeners: {} };
  const urls = opts.urls || ["https://x.com" + opts.path];
  let entries = urls.map((u, i) => ({ url: u, key: "k" + i, index: i }));
  const nv = { cur: entries[entries.length - 1], transition: null, listeners: [] };
  const loc = { assigned: [] };
  Object.defineProperty(loc, "href", { get: () => nv.cur.url });
  Object.defineProperty(loc, "pathname", { get: () => new URL(nv.cur.url).pathname });
  Object.defineProperty(loc, "hostname", { get: () => new URL(nv.cur.url).hostname });
  loc.assign = (u) => { loc.assigned.push(u); log.push("assign:" + u); };
  const vis = { state: opts.hidden ? "hidden" : "visible" };
  const go = (key) => { nv.cur = entries.find((e) => e.key === key); for (const l of nv.listeners) { l(); } };
  const ctx = {
    console, Array, Object, String, Number, Set, Map, WeakSet, JSON, RegExp, Math, Error, URL, Promise, Uint8Array,
    setTimeout: c.setTimeout, clearTimeout: c.clearTimeout,
    performance: { now: () => c.t },
    crypto: { getRandomValues: (a) => { for (let i = 0; i < a.length; i++) { a[i] = (i * 37 + 11) & 255; } return a; } },
    location: loc,
    history: { back: () => log.push("history.back") },
    navigation: {
      get currentEntry() { return nv.cur; },
      get transition() { return nv.transition; },
      entries: () => entries.slice(),
      addEventListener: (t, fn) => { if (t === "currententrychange") { nv.listeners.push(fn); } },
      traverseTo: (key) => {
        log.push("traverse:" + key);
        const mode = opts.traverse || "commit";
        if (mode === "commit") { go(key); return { committed: Promise.resolve(), finished: Promise.resolve() }; }
        if (mode === "reject") { const p = Promise.reject(new Error("x")); p.catch(() => 0); return { committed: p, finished: p }; }
        return { committed: new Promise(() => 0), finished: new Promise(() => 0) };
      }
    },
    document: {
      get visibilityState() { return vis.state; },
      prerendering: false,
      querySelectorAll: () => doc.dialogs.filter((d) => d.isConnected),
      createElement: () => new El(doc),
      documentElement: { appendChild: (e) => { doc.appended.push(e); return e; } },
      addEventListener: (t, fn) => { (doc.listeners[t] = doc.listeners[t] || []).push(fn); }
    },
    chrome: { runtime: {
      lastError: undefined,
      sendMessage: (msg, cb) => {
        sent.push(JSON.parse(JSON.stringify(msg)));
        log.push("msg:" + msg.type + (msg.result ? ":" + msg.result : ""));
        if (msg.type === "xremote") { pending.push(cb); return; }
        if (msg.type === "xremote_ack") {
          const a = opts.ack === undefined ? "ok" : opts.ack;
          if (a === "silent") { return; }
          if (typeof a === "number") { c.setTimeout(() => cb({ ok: true }), a); return; }
          cb(a === "refuse" ? { ok: false } : { ok: true });
          return;
        }
        if (cb) { cb({ ok: true }); }
      }
    } }
  };
  ctx.window = ctx;
  ctx.top = ctx;
  ctx.__otvxNav = { feedReady: () => !!opts.feed };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx, { filename: "xremote.js" });
  const e = {
    c, sent, log, doc, loc,
    dialog(label) {
      const d = new El(doc, { role: "dialog", "aria-modal": "true" });
      if (label) { d.close = new El(doc, { "aria-label": label }); d.kids.push(d.close); }
      doc.dialogs.push(d);
      return d;
    },
    push(url) {   // navigation SPA (pushState) : nouvelle entrée courante
      const i = nv.cur.index + 1;
      entries = entries.filter((x) => x.index < i).concat([{ url, key: "k" + i + "_" + c.t, index: i }]);
      go(entries[entries.length - 1].key);
    },
    setTransition(v) { nv.transition = v; },
    setHidden(h) { vis.state = h ? "hidden" : "visible"; for (const fn of doc.listeners.visibilitychange || []) { fn(); } },
    async press(id, op) {
      const cb = pending.shift();
      if (!cb) { throw new Error("aucune attente en cours"); }
      cb({ ok: true, id, op });
      await flush();
      c.advance(0);
      await flush();
    },
    fail() { const cb = pending.shift(); if (cb) { cb({ ok: false }); } },
    idle() { const cb = pending.shift(); if (cb) { cb({ ok: true, id: null, op: null }); c.advance(0); } },
    waiting: () => pending.length,
    homes: () => sent.filter((m) => m.type === "home").length,
    acks: () => sent.filter((m) => m.type === "xremote_ack").map((m) => m.result),
    traverses: () => log.filter((l) => l.startsWith("traverse:")),
    acts: () => log.filter((l) => l.startsWith("traverse:") || l.startsWith("assign:") || l === "history.back"),
    hint: () => { const h = doc.appended.filter((x) => x.isConnected).pop(); return h ? h.textContent : null; },
    path: () => loc.pathname
  };
  return e;
}

const ID = (n) => ("000000000000000" + n.toString(16)).slice(-16);
const POST = "https://x.com/someone/status/1";
const HOME = "https://x.com/home";

async function scenarios() {
  const out = {};
  { // post avec entrée X précédente : traversée de SA clé, accusé accepté AVANT l'action
    const e = env({ urls: [HOME, POST] });
    await e.press(ID(1), "back");
    out.post_back = { acks: e.acks(), order: e.log.filter((l) => l.startsWith("msg:xremote_ack") || l.startsWith("traverse")),
                      path: e.path(), homes: e.homes(), assigned: e.loc.assigned,
                      since: e.sent.filter((m) => m.type === "xremote").map((m) => m.since),
                      pages: Array.from(new Set(e.sent.filter((m) => m.page).map((m) => m.page))) };
    e.c.advance(3000);
    out.post_back.assigned_after = e.loc.assigned;
  }
  { // entrée précédente hors d'X (autre hôte, http, connexion) : jamais traversée -> le fil
    const r = {};
    for (const [k, prev] of [["other_host", "https://twitter.com/home"], ["http", "http://x.com/home"],
      ["login", "https://x.com/i/flow/login"]]) {
      const e = env({ urls: [prev, POST] });
      await e.press(ID(2), "back");
      r[k] = { acks: e.acks(), acts: e.acts() };
    }
    out.prev_guard = r;
  }
  { // traversée refusée -> le fil ; traversée bloquée -> le fil à FAILSAFE_MS ; Retour pendant ce temps : busy
    const e = env({ urls: [HOME, POST], traverse: "reject" });
    await e.press(ID(3), "back");
    out.traverse_reject = { acts: e.acts() };
    const h = env({ urls: [HOME, POST], traverse: "hang" });
    await h.press(ID(4), "back");
    h.c.advance(500);
    await h.press(ID(5), "back");
    const mid = { acks: h.acks().slice(), acts: h.acts().slice() };
    h.c.advance(1600);
    out.traverse_hang = { mid, acts: h.acts() };
    const t = env({ urls: [HOME, POST] });
    t.setTransition({ navigationType: "push" });
    await t.press(ID(6), "back");
    out.transition_busy = { acks: t.acks(), acts: t.acts() };
  }
  { // aucun historique -> le fil
    const e = env({ urls: [POST] });
    await e.press(ID(7), "back");
    out.post_no_history = { acks: e.acks(), acts: e.acts() };
  }
  { // fil : bandeau puis OpenTV ; après 3 s : bandeau ; nouvelle entrée /home entre-temps : bandeau (jamais hérité)
    const e = env({ urls: [HOME], feed: true });
    await e.press(ID(8), "back");
    const first = { acks: e.acks().slice(), homes: e.homes(), hint: e.hint() };
    e.c.advance(500);
    await e.press(ID(9), "back");
    const second = { acks: e.acks().slice(), homes: e.homes() };
    const l = env({ urls: [HOME], feed: true });
    await l.press(ID(10), "back");
    l.c.advance(3100);
    const hintGone = l.hint();
    await l.press(ID(11), "back");
    const n = env({ urls: [HOME], feed: true });
    await n.press(ID(12), "back");
    n.push(HOME);
    await n.press(ID(13), "back");
    out.home_confirm = { first, second, late: { acks: l.acks(), homes: l.homes(), hintGone },
                         new_entry: { acks: n.acks(), homes: n.homes() } };
  }
  for (const [name, u, feed] of [["home_nofeed", HOME, false], ["landing", "https://x.com/", false],
    ["login", "https://x.com/i/flow/login", false], ["onboarding", "https://x.com/i/jf/onboarding/web", false]]) {
    const e = env({ urls: [HOME, u], feed });
    await e.press(ID(14), "back");
    out[name] = { acks: e.acks(), homes: e.homes(), acts: e.acts() };
  }
  { // fenêtre ROUTÉE (apparue avec l'entrée) : entrée précédente ; NON routée sur un post : focus Fermer, jamais l'historique
    const e = env({ urls: [HOME], feed: true });
    e.c.advance(5000);
    e.push("https://x.com/compose/post");
    e.dialog("Close");
    e.c.advance(200);
    await e.press(ID(15), "back");
    out.dialog_routed = { acks: e.acks(), acts: e.acts(), path: e.path() };
    const f = env({ urls: [HOME, POST], feed: true });
    f.c.advance(5000);
    const d = f.dialog("Fermer");   // menu ouvert sans entrée d'historique
    f.c.advance(3000);
    await f.press(ID(16), "back");
    const first = { acks: f.acks().slice(), focused: d.close.focused, clicks: d.close.clicks, hint: f.hint(),
                    active: f.doc.active === d.close, acts: f.acts().slice() };
    f.c.advance(500);
    await f.press(ID(17), "back");
    out.dialog_unrouted = { first, second: { acks: f.acks(), homes: f.homes(), clicks: d.close.clicks,
                                             dispatched: d.close.dispatched, acts: f.acts() } };
    const g = env({ urls: [HOME], feed: true });
    g.c.advance(5000);
    g.dialog("Share post");
    await g.press(ID(18), "back");
    out.dialog_noclose = { acks: g.acks(), hint: g.hint(), homes: g.homes() };
  }
  { // Retour maintenu : OpenTV, même sur un post
    const e = env({ urls: [HOME, POST] });
    await e.press(ID(19), "exit");
    out.hold_exit = { acks: e.acks(), homes: e.homes(), acts: e.acts() };
  }
  { // accusé refusé (doublon, autre document), perdu, ou tardif : AUCUNE action
    const r = {};
    for (const [k, ack] of [["refused", "refuse"], ["silent", "silent"], ["late", 1100]]) {
      const e = env({ urls: [HOME, POST], ack });
      await e.press(ID(20), "back");
      e.c.advance(1200);
      await flush();
      r[k] = { acks: e.acks(), acts: e.acts(), homes: e.homes() };
    }
    const x = env({ urls: [HOME], feed: true, ack: "refuse" });
    await x.press(ID(21), "exit");
    r.exit_refused = { homes: x.homes() };
    const m = env({ urls: [HOME, POST], ack: 300 });   // l'entrée change avant l'accusé : périmé
    await m.press(ID(22), "back");
    m.push("https://x.com/other/status/2");
    m.c.advance(400);
    await flush();
    r.moved = { acks: m.acks(), acts: m.acts() };
    out.ack_gate = r;
  }
  { // onglet caché : aucune attente ; événement reçu pendant qu'il devient caché : ni accusé ni action
    const e = env({ urls: [HOME, POST], hidden: true });
    const w0 = e.waiting();
    e.setHidden(false);
    const w1 = e.waiting();
    e.setHidden(true);
    await e.press(ID(23), "back");
    e.c.advance(10);
    out.hidden = { w0, w1, acks: e.acks(), acts: e.acts(), after: e.waiting() };
    e.setHidden(false);
    out.hidden.resumed = e.waiting();
  }
  { // même id deux fois, id hors format, op inconnue : ignorés
    const g = env({ urls: [HOME, POST] });
    await g.press(ID(24), "back");
    await g.press(ID(24), "back");
    await g.press("ZZ" + ID(25).slice(2), "back");
    await g.press(ID(26), "home");
    out.dedupe = { acks: g.acks(), traverses: g.traverses() };
  }
  { // relais indisponible : nouvelle attente après RETRY_MS seulement
    const e = env({ urls: [HOME], feed: true });
    e.fail();
    const n0 = e.waiting();
    e.c.advance(2999);
    const n1 = e.waiting();
    e.c.advance(2);
    out.retry = { n0, n1, n2: e.waiting() };
    e.idle();
    out.retry.after_idle = e.waiting();
  }
  return out;
}

// ------------------------------------------------------------------ relais du VRAI background.js
async function bgScenario() {
  const fetches = [];
  let reply = { status: 200, body: { ok: true, id: ID(20), op: "back" } };
  const store = { tvkey: "k".repeat(40), tvport: 8099 };
  let listener = null;
  const ctx = {
    console, URL, AbortController, setTimeout, clearTimeout, Date, JSON, Promise, Number, Set, Array, Object, String, Math,
    fetch: async (url, init) => {
      fetches.push({ url, method: init.method, headers: init.headers, body: JSON.parse(init.body), credentials: init.credentials,
                     redirect: init.redirect });
      return { status: reply.status, ok: reply.status >= 200 && reply.status < 300, json: async () => reply.body };
    },
    chrome: {
      runtime: { id: "ext", getManifest: () => ({ version: "0.0.0" }), onMessage: { addListener: (fn) => { listener = fn; } } },
      storage: { session: { get: async (keys) => { const o = {}; for (const k of keys) { if (k in store) { o[k] = store[k]; } } return o; },
                            set: async (o) => Object.assign(store, o), remove: async (ks) => { for (const k of ks) { delete store[k]; } } } },
      tabs: { update: async () => undefined }
    }
  };
  vm.createContext(ctx);
  vm.runInContext(BG, ctx, { filename: "background.js" });
  const xs = { id: "ext", frameId: 0, url: "https://x.com/home", tab: { id: 1, active: true } };
  const send = (msg, sender) => new Promise((res) => {
    const r = listener(msg, sender || xs, res);
    if (r !== true) { res("sync:" + r); }
  });
  const P = ID(99);
  const o = {};
  o.wait = await send({ type: "xremote", since: null, page: P });
  o.wait_req = fetches.pop();
  o.wait_since = (await send({ type: "xremote", since: ID(19), page: P, extra: "url" }), fetches.pop().body);
  o.wait_bad_since = (await send({ type: "xremote", since: "../x", page: P }), fetches.pop().body);
  reply = { status: 200, body: { ok: true, id: "not-hex", op: "back" } };
  o.wait_bad_id = await send({ type: "xremote", since: null, page: P });
  fetches.pop();
  reply = { status: 200, body: { ok: true } };
  o.ack = await send({ type: "xremote_ack", id: ID(20), result: "back", page: P, text: "secret" });
  o.ack_req = fetches.pop();
  reply = { status: 409, body: { ok: false, error: "duplicate" } };
  o.ack_dup = await send({ type: "xremote_ack", id: ID(20), result: "back", page: P });
  fetches.pop();
  const n = fetches.length;
  o.refused = [await send({ type: "xremote_ack", id: ID(20), result: "click", page: P }),
               await send({ type: "xremote_ack", id: ID(20), result: "stale", page: P }),
               await send({ type: "xremote_ack", id: "zz", result: "back", page: P }),
               await send({ type: "xremote", since: null }),
               await send({ type: "xremote", since: null, page: "x" })];
  o.refused_fetches = fetches.length - n;
  const m = fetches.length;
  o.tv_sender = await send({ type: "xremote", since: null, page: P }, { id: "ext", frameId: 0, url: "http://127.0.0.1:8099/tv", tab: { id: 1, active: true } });
  o.sub_frame = await send({ type: "xremote", since: null, page: P }, { id: "ext", frameId: 3, url: "https://x.com/home", tab: { id: 1, active: true } });
  o.other_ext = await send({ type: "xremote", since: null, page: P }, { id: "other", frameId: 0, url: "https://x.com/home", tab: { id: 1, active: true } });
  o.hidden_tab = await send({ type: "xremote", since: null, page: P }, { id: "ext", frameId: 0, url: "https://x.com/home", tab: { id: 2, active: false } });
  o.hidden_ack = await send({ type: "xremote_ack", id: ID(20), result: "back", page: P }, { id: "ext", frameId: 0, url: "https://x.com/home", tab: { id: 2, active: false } });
  o.no_tab = await send({ type: "xremote", since: null, page: P }, { id: "ext", frameId: 0, url: "https://x.com/home" });
  o.foreign_fetches = fetches.length - m;
  reply = { status: 403, body: { ok: false, error: "tv_key" } };
  o.stale_key = await send({ type: "xremote", since: null, page: P });
  o.key_after_stale = store.tvkey === undefined;
  o.no_key = await send({ type: "xremote", since: null, page: P });
  return o;
}

(async () => {
  const out = await scenarios();
  out.background = await bgScenario();
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((err) => { process.stderr.write(String(err && err.stack || err) + "\n"); process.exit(1); });
