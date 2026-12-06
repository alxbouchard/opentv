/* Bout en bout — Retour PHYSIQUE Samsung relayé dans la tuile X en MODE COMPTE (tests seulement, jamais installé).
   Chromium COMPLET réel, fichiers INSTALLÉS par install.sh, VRAI service ; le test Python écrit les octets KEY_EXIT 174
   sur un vc4-hdmi SIMULÉ lu par la VRAIE aide (xescape.Helper), qui pose l'appui ; le VRAI service le relaie à
   ui/x-account/remote.mjs. Ici : AUCUNE touche Retour/Échap envoyée à la page (seuls ↓, → et OK au clavier, comme les
   flèches/OK CEC qui atteignent Chromium) ; lectures CDP `userGesture:false`.
   Protocole (py -> node : commande ; node -> py : ligne « NOM <json> ») :
     node UNLINKED_READY        py appuie (court)          py WAIT_TV    -> node AT_TV
     py ACCOUNT -> node DETAIL_READY (fil -> ↓↓ m-b -> OK détail)
     py STATE   -> node STATE <json> (après chaque appui)
     py QUIT    -> node AT_TV (→ Quitter + OK, après un Retour qui a ouvert « Quitter X ? »)
     py OPEN    -> node FEED_READY (tuile -> fil)            py WAIT_TV -> node AT_TV (après l'appui tenu)
     py STALE   -> node STALE_HELD (rechargement, 1re attente retenue)  py RELEASE -> node STATE
     py HIDE    -> node HIDDEN (document masqué, simulé)     py RESTART -> node AT_TV (kiosque relancé)
     py FREEZE  -> node FROZEN (fil principal bloqué FREEZE_MS) py THAWED? -> node STATE (après dégel)
     py END     -> dernière ligne JSON.
   argv[2] = module playwright ; argv[3] = JSON {chrome, tv, profile, clips:{name:path}}. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const readline = require("readline");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const FREEZE_MS = 6000;

const lines = readline.createInterface({ input: process.stdin });
const queue = [];
let waiter = null;
lines.on("line", (l) => { if (waiter) { const w = waiter; waiter = null; w(l.trim()); } else { queue.push(l.trim()); } });
const next = () => new Promise((r) => { if (queue.length) { r(queue.shift()); } else { waiter = r; } });
const say = (s, o) => process.stdout.write(s + " " + JSON.stringify(o === undefined ? null : o) + "\n");
const expect = async (want) => { const c = await next(); if (c !== want) { throw new Error("commande inattendue " + c + " (attendu " + want + ")"); } };

(async () => {
  const ctx = await pw.chromium.launchPersistentContext(cfg.profile, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 },
    ignoreDefaultArgs: ["--autoplay-policy=user-gesture-required", "--autoplay-policy=no-user-gesture-required"],
    args: ["--mute-audio"]
  });
  const out = { requests: [], keys: [] };
  try {
    const tv = new URL(cfg.tv);
    ctx.on("request", (r) => { const u = new URL(r.url()); if (u.protocol !== "data:") { out.requests.push((u.origin === tv.origin ? "" : u.origin) + u.pathname); } });
    await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());   // jamais hors loopback (x.com compris)
    await ctx.route(new RegExp("^" + tv.origin.replace(/\./g, "\\.") + "/fixture-media/"), (route) => {
      const f = cfg.clips[new URL(route.request().url()).pathname.split("/").pop()];
      return f ? route.fulfill({ status: 200, contentType: "video/webm", body: fs.readFileSync(f) }) : route.fulfill({ status: 404, body: "" });
    });
    let hold = false;
    const held = [];
    await ctx.route(new RegExp("^" + tv.origin.replace(/\./g, "\\.") + "/api/x/remote$"), (route) => {
      if (hold) { held.push(route); return undefined; }
      return route.continue();
    });
    await ctx.addInitScript(() => { window.__doc = Math.random().toString(36).slice(2); window.__clicks = 0; window.addEventListener("click", () => { window.__clicks += 1; }, true); });
    const pageErrors = [];
    let page = ctx.pages()[0] || await ctx.newPage();
    let cdp = null;
    const attach = async (p) => { page = p; p.on("pageerror", (e) => pageErrors.push(e.message)); cdp = await ctx.newCDPSession(p); };
    await attach(page);
    const passive = async (expr) => {
      const r = await cdp.send("Runtime.evaluate", { expression: expr, returnByValue: true, userGesture: false, awaitPromise: true });
      if (r.exceptionDetails) { throw new Error(expr + ": " + r.exceptionDetails.text); }
      return r.result.value;
    };
    const until = async (expr, what, ms) => {
      const end = Date.now() + (ms || 10000);
      for (;;) {
        let v = false;
        try { v = await passive(expr); } catch (e) { v = false; }
        if (v) { return; }
        if (Date.now() >= end) { throw new Error("délai dépassé : " + what); }
        await sleep(50);
      }
    };
    const key = async (k) => { out.keys.push(k); await page.keyboard.press(k); };
    const focusTitle = () => passive("(() => { const f = document.querySelector('.card.focused .t'); return f ? f.textContent : null; })()");
    const openTile = async () => {
      await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv prête");
      for (let i = 0; i < 14 && (await focusTitle()) !== "X"; i++) { await key("ArrowDown"); await sleep(150); }
      for (let i = 0; i < 4 && (await focusTitle()) !== "X · Compte"; i++) { await key("ArrowRight"); await sleep(150); }   // 0.7.37
      assert.strictEqual(await focusTitle(), "X · Compte", "tuile X · Compte au focus");
      await key("Enter");                                    // OK humain : /tv pose le témoin PUIS ouvre la route locale
      await until("location.pathname === '/x-account/' && document.documentElement.dataset.otxBooted === '1' && document.documentElement.dataset.otxRemote === 'on'", "client X + Retour relayé");
    };
    const STATE = `(() => {
      const a = document.querySelector('[data-view]');
      const d = document.querySelector('.otx-detail');
      const v = document.querySelector('video[data-post-id="m-b"]');
      const f = document.activeElement;
      return { url: location.pathname, doc: window.__doc, view: a ? a.dataset.view : null, screen: a ? a.dataset.screen : null,
        sel: document.querySelector('.otx-post.is-selected')?.dataset.postId ?? null, detailOpen: !!d && !d.hidden,
        focus: f ? (f.dataset.choice || f.dataset.kind || f.dataset.ctrl || f.dataset.postId || null) : null,
        account: document.documentElement.dataset.otxAccount || null, remote: document.documentElement.dataset.otxRemote || null,
        vb: v ? { inDetail: !!v.closest('.otx-detail'), inCard: !!v.closest('article[data-post-id="m-b"]'), paused: v.paused, t: v.currentTime } : null,
        clicks: window.__clicks, visibility: document.visibilityState };
    })()`;
    const state = () => passive(STATE);
    const toTv = async () => { await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv", 15000); return { url: await passive("location.href"), focus: await focusTitle() }; };

    // ---------- A. sans compte : écran « non relié » ; Retour physique court -> OpenTV
    await page.goto(cfg.tv);
    await openTile();
    say("UNLINKED_READY", await state());
    await expect("WAIT_TV");
    say("AT_TV", await toTv());

    // ---------- B. compte fictif : détail -> fil (même post) -> « Quitter X ? » -> Rester -> « Quitter X ? » -> Quitter
    await expect("ACCOUNT");
    await openTile();
    await until("document.querySelectorAll('video').length === 2 && [...document.querySelectorAll('video')].every((v) => v.readyState >= 1)", "lecteurs");
    await key("ArrowDown"); await key("ArrowDown");
    await until("document.querySelector('.otx-post.is-selected')?.dataset.postId === 'm-b'", "m-b");
    await key("Enter");
    await until("!document.querySelector('.otx-detail').hidden && !!document.querySelector('.otx-detail video[data-post-id=\"m-b\"]')", "détail m-b");
    await until("(() => { const v = document.querySelector('video[data-post-id=\"m-b\"]'); return !v.paused && v.currentTime > 0.3; })()", "m-b joue dans le détail");
    say("DETAIL_READY", await state());
    for (;;) {
      const c = await next();
      if (c === "STATE") { await sleep(250); say("STATE", await state()); continue; }
      if (c === "QUIT") {
        await until("document.querySelector('[data-view]').dataset.view === 'exit'", "« Quitter X ? »");
        await key("ArrowRight");                             // choix explicite : Quitter X
        await key("Enter");
        say("AT_TV", await toTv());
        break;
      }
      throw new Error("commande inattendue " + c);
    }

    // ---------- C. appui TENU depuis le fil : OpenTV
    await expect("OPEN");
    await openTile();
    await until("document.querySelectorAll('video').length === 2", "lecteurs");
    say("FEED_READY", await state());
    await expect("WAIT_TV");
    say("AT_TV", await toTv());

    // ---------- D. appui ANTÉRIEUR au document (rechargement, 1re attente retenue) : jamais rejoué
    await expect("OPEN");
    await openTile();
    say("FEED_READY", await state());
    await expect("STALE");
    hold = true;
    const before = await state();
    await page.reload({ waitUntil: "commit" });
    await until("document.documentElement.dataset.otxBooted === '1'", "rechargé");
    const end = Date.now() + 10000;
    while (!held.length && Date.now() < end) { await sleep(20); }
    assert.ok(held.length >= 1, "1re attente du nouveau document retenue");
    say("STALE_HELD", { before: before.doc, after: (await state()).doc, held: held.length });
    await expect("RELEASE");
    hold = false;
    for (const r of held.splice(0)) { await r.continue(); }
    await expect("STATE");
    await sleep(300);
    say("STATE", await state());

    // ---------- E. document MASQUÉ : ni accusé ni action ; filet de relance. Chromium headless garde tout onglet
    // « visible » (2e onglet au premier plan, fenêtre réduite : mesuré) : visibilité SIMULÉE dans la vraie page (getter
    // de Document + événement visibilitychange), seul point non natif de ce scénario ; module, relais et aide réels.
    await expect("HIDE");
    await passive("Object.defineProperty(Document.prototype, 'visibilityState', { configurable: true, get() { return 'hidden'; } }); document.dispatchEvent(new Event('visibilitychange')); true");
    await until("document.visibilityState === 'hidden'", "document X masqué");
    say("HIDDEN", await state());
    await expect("STATE");
    say("STATE", await state());
    await expect("RESTART");
    for (const p of ctx.pages()) { await p.close(); }      // kiosque relancé : onglets fermés, /tv rouverte
    await attach(await ctx.newPage());
    await page.goto(cfg.tv);
    say("AT_TV", await toTv());

    // ---------- F. page FIGÉE (fil principal bloqué) depuis le détail : filet ; aucune action tardive au dégel
    await expect("OPEN");
    await openTile();
    await until("document.querySelectorAll('video').length === 2", "lecteurs");
    await key("ArrowDown"); await key("ArrowDown");
    await until("document.querySelector('.otx-post.is-selected')?.dataset.postId === 'm-b'", "m-b");
    await key("Enter");
    await until("!document.querySelector('.otx-detail').hidden", "détail");
    say("FEED_READY", await state());
    await expect("FREEZE");
    await passive(`setTimeout(() => { const t = performance.now(); while (performance.now() - t < ${FREEZE_MS}) {} }, 0); true`);
    await sleep(100);
    say("FROZEN", { ms: FREEZE_MS });
    await expect("STATE");
    await sleep(Math.max(0, FREEZE_MS - 100));
    await until("true", "dégel", 15000);
    await sleep(1500);                                       // la réponse retardée est traitée, son accusé refusé
    say("STATE", await state());
    await expect("RESTART");
    for (const p of ctx.pages()) { await p.close(); }
    await attach(await ctx.newPage());
    await page.goto(cfg.tv);
    say("AT_TV", await toTv());

    await expect("END");
    out.pageErrors = pageErrors;
    out.offLoopback = out.requests.filter((r) => /^https?:\/\//.test(r) && !r.startsWith("https://img.example/"));
    out.escapes = out.keys.filter((k) => !["ArrowDown", "ArrowRight", "Enter"].includes(k));
  } finally {
    lines.close();
    await ctx.close();
  }
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
