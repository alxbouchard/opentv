/* Bout en bout — intégration X · Compte officiel × Retour Samsung relayé (tests seulement, jamais installé).
   Chromium COMPLET réel, fichiers INSTALLÉS (install.sh --root), vrai service + fabrique de production, faux X TLS
   loopback, VRAIE aide (KEY_EXIT 174 écrit par Python sur un vc4-hdmi simulé). Ici : flèches + OK seulement, AUCUNE
   touche Retour/Échap envoyée à la page ; lectures CDP `userGesture:false`.
   Protocole (py -> node commande ; node -> py « NOM <json> ») :
     node DISCONNECTED                 tuile X -> /x-account/ (« Connecter » au focus, Retour relayé prêt)
     CONNECT  -> QR                    OK Connecter ; capture 1080p (QR décodé par Python)
     SCREEN k -> ACCOUNT_SCREEN        attend l'écran de compte k (après un Retour, le téléphone…)
     WAIT_TV  -> AT_TV                 attend /tv
     OPEN     -> DISCONNECTED          tuile X depuis /tv
     FEED     -> DETAIL_READY          ← OK Réessayer -> fil -> post vidéo -> OK détail
     STATE    -> STATE                 état du client
     MENU     -> MENU_OPEN             ↑ Actualiser, → Compte X, OK
     CONFIRM  -> ACCOUNT_SCREEN        menu -> → Déconnecter -> OK (confirmation, rien validé)
     BACK_TO_FEED -> FEED_AGAIN        attend le fil remonté
     END      -> {json}
   argv[2] = module playwright ; argv[3] = JSON {chrome, tv, profile, shots, clip}. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const readline = require("readline");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const lines = readline.createInterface({ input: process.stdin });
const queue = [];
let waiter = null;
lines.on("line", (l) => { if (waiter) { const w = waiter; waiter = null; w(l.trim()); } else { queue.push(l.trim()); } });
const next = () => new Promise((r) => { if (queue.length) { r(queue.shift()); } else { waiter = r; } });
const expect = async (want) => { const c = await next(); if (c !== want) { throw new Error("commande inattendue " + c + " (attendu " + want + ")"); } };

(async () => {
  const ctx = await pw.chromium.launchPersistentContext(cfg.profile, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 },
    ignoreDefaultArgs: ["--autoplay-policy=user-gesture-required", "--autoplay-policy=no-user-gesture-required"],
    args: ["--mute-audio"]
  });
  const out = { requests: [], aborted: [], keys: [] };
  let mark = 0;
  const say = (s, o) => { process.stdout.write(s + " " + JSON.stringify(o === undefined ? null : o) + "\n"); mark = out.requests.length; };
  try {
    const tv = new URL(cfg.tv);
    ctx.on("request", (r) => {
      const u = new URL(r.url());
      if (u.protocol === "data:") { return; }
      out.requests.push((u.origin === tv.origin ? "" : u.origin) + u.pathname + "|" + r.method());
    });
    await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => {
      const u = new URL(route.request().url());
      if (u.origin === "https://video.twimg.com") {          // CDN de X : clip LOCAL, aucun réseau
        return route.fulfill({ status: 200, contentType: "video/mp4", body: fs.readFileSync(cfg.clip) });
      }
      out.aborted.push(u.origin + u.pathname);
      return route.abort();
    });
    await ctx.addInitScript(() => { window.__doc = Math.random().toString(36).slice(2); });
    const pageErrors = [];
    const page = ctx.pages()[0] || await ctx.newPage();
    page.on("pageerror", (e) => pageErrors.push(e.message));
    const cdp = await ctx.newCDPSession(page);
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
    const key = async (k, settle) => { out.keys.push(k); await page.keyboard.press(k); await sleep(settle || 150); };
    const since = () => out.requests.slice(mark).filter((r) => r.startsWith("/api/x/") && !r.startsWith("/api/x/remote"));
    const posts = () => since().filter((r) => r.endsWith("|POST"));
    const count = (re) => out.requests.filter((r) => re.test(r)).length;
    const focusTitle = () => passive("(() => { const f = document.querySelector('.card.focused .t'); return f ? f.textContent : null; })()");
    const STATE = `(() => {
      const a = document.querySelector('.otx[data-view]') || document.querySelector('[data-view]');
      const d = document.querySelector('.otx-detail');
      const sel = document.querySelector('.otx-post.is-selected')?.dataset.postId ?? null;
      const v = sel ? document.querySelector('video[data-post-id="' + sel + '"]') : null;
      const f = document.activeElement;
      return { url: location.pathname, doc: window.__doc, view: a ? a.dataset.view : null, screen: a ? a.dataset.screen : null,
        sel, detailOpen: !!d && !d.hidden, account: document.documentElement.dataset.otxAccount || null,
        remote: document.documentElement.dataset.otxRemote || null,
        focus: f ? (f.dataset.choice || f.dataset.kind || f.dataset.ctrl || f.dataset.postId || null) : null,
        text: ((document.querySelector('.otxa-panel') || {}).innerText || ''),
        vb: v ? { post: v.dataset.postId, inCard: !!v.closest('article[data-post-id="' + sel + '"]'), inDetail: !!v.closest('.otx-detail'), paused: v.paused } : null };
    })()`;
    const state = async () => Object.assign(await passive(STATE), {
      feedGets: count(/^\/api\/x\/feed\|GET$/), accountPosts: count(/^\/api\/x\/account\/\w+\|POST$/) });
    const openTile = async () => {
      await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv prête", 15000);
      for (let i = 0; i < 14 && (await focusTitle()) !== "X"; i++) { await key("ArrowDown"); }
      for (let i = 0; i < 4 && (await focusTitle()) !== "X · Compte"; i++) { await key("ArrowRight"); }   // 0.7.37
      assert.strictEqual(await focusTitle(), "X · Compte", "tuile X · Compte au focus");
      await key("Enter");
      await until("location.pathname === '/x-account/' && document.documentElement.dataset.otxBooted === '1' && document.documentElement.dataset.otxRemote === 'on' && document.documentElement.dataset.otxAccount === 'disconnected'", "Connecter + Retour relayé", 15000);
      say("DISCONNECTED", await state());
    };
    const toTv = async () => { await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv", 15000); return { url: await passive("location.pathname"), posts: posts() }; };
    const toRefresh = async () => {
      for (let i = 0; i < 8 && !(await passive("document.activeElement?.classList.contains('otx-refresh') && !document.activeElement.classList.contains('otx-head-menu')")); i++) { await key("ArrowUp"); }
    };

    await page.goto(cfg.tv);
    await openTile();
    for (;;) {
      const c = await next();
      if (c === "END") { break; }
      if (c === "CONNECT") {
        await key("Enter");
        await until("document.documentElement.dataset.otxAccount === 'pending' && document.querySelector('canvas.otxa-qr')?.dataset.qr === 'ok'", "QR dessiné");
        await sleep(300);
        const full = cfg.shots + "/qr-" + Date.now() + "-1080p.png";
        await page.screenshot({ path: full });
        say("QR", Object.assign(await state(), { full }));
      } else if (c.startsWith("SCREEN ")) {
        const k = c.slice(7);
        await until(`document.documentElement.dataset.otxAccount === '${k}'`, "écran " + k, 20000);
        await sleep(200);
        say("ACCOUNT_SCREEN", Object.assign(await state(), { api: since(), posts: posts() }));
      } else if (c === "LINKED") {
        await until("document.documentElement.dataset.otxAccount === 'blocked'", "compte relié (budget à zéro)", 15000);
        say("ACCOUNT_SCREEN", Object.assign(await state(), { api: since(), posts: posts() }));
      } else if (c === "WAIT_TV") {
        say("AT_TV", await toTv());
      } else if (c === "OPEN") {
        await openTile();
      } else if (c === "FEED") {
        await key("ArrowLeft");
        await key("Enter");                                    // « Réessayer »
        await until("document.documentElement.dataset.otxAccount === 'connected' && document.querySelector('.otx')?.dataset.screen === 'ready'", "fil prêt", 15000);
        await until("[...document.querySelectorAll('article[data-post-id] video')].some((v) => v.readyState >= 2)", "vidéo chargée", 15000);
        const target = await passive("[...document.querySelectorAll('article[data-post-id]')].find((a) => a.querySelector('video'))?.dataset.postId ?? null");
        assert.ok(target, "post vidéo");
        for (let i = 0; i < 8 && (await passive("document.querySelector('.otx-post.is-selected')?.dataset.postId ?? null")) !== target; i++) { await key("ArrowDown"); }
        await until(`document.querySelector('.otx-post.is-selected')?.dataset.postId === '${target}'`, "post vidéo sélectionné");
        await key("Enter");
        await until(`!document.querySelector('.otx-detail').hidden && !!document.querySelector('.otx-detail video[data-post-id="${target}"]')`, "détail");
        say("DETAIL_READY", await state());
      } else if (c === "STATE") {
        await sleep(250);
        say("STATE", await state());
      } else if (c === "MENU") {
        await toRefresh();
        await key("ArrowRight");
        await key("Enter");
        await until("document.querySelector('.otx')?.dataset.view === 'menu'", "menu Compte X");
        say("MENU_OPEN", await state());
      } else if (c === "CONFIRM") {
        await toRefresh();
        await key("ArrowRight");
        await key("Enter");
        await until("document.querySelector('.otx')?.dataset.view === 'menu'", "menu Compte X");
        await key("ArrowRight");                               // « Déconnecter le compte X »
        await key("Enter");
        await until("document.documentElement.dataset.otxAccount === 'confirm'", "confirmation");
        say("ACCOUNT_SCREEN", Object.assign(await state(), { api: since(), posts: posts() }));
      } else if (c === "BACK_TO_FEED") {
        await until("document.documentElement.dataset.otxAccount === 'connected' && document.querySelector('.otx')?.dataset.screen === 'ready'", "fil remonté", 15000);
        say("FEED_AGAIN", Object.assign(await state(), { api: since(), posts: posts() }));
      } else {
        throw new Error("commande inattendue " + c);
      }
    }
    out.pageErrors = pageErrors;
    out.escapes = out.keys.filter((k) => !["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Enter"].includes(k));
  } finally {
    lines.close();
    await ctx.close();
  }
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
