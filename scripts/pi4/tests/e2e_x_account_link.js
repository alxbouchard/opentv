/* Bout en bout — tuile X RACCORDÉE au compte X officiel (tests seulement, jamais installé). Chromium COMPLET réel,
   fichiers INSTALLÉS par install.sh --root, service OpenTV lancé depuis l'arborescence installée (fabrique de
   production) ; X = faux X TLS sur 127.0.0.1 (test_x_account_link.TestXAccountLinkBrowser). Télécommande seule :
   flèches + OK (aucune touche Échap/Retour), aucun clic, aucun événement synthétique dans la page.
   Protocole ligne à ligne (node -> py « ÉTAPE <json> », py -> node commande) :
     DISCONNECTED  tuile X -> /x-account/ : « Connecter » au focus, aucun fil demandé
     CONNECT -> QR1        OK sur Connecter : QR local dessiné (capture plein écran 1920×1080 décodée par Python)
     CANCEL  -> CANCELLED  OK sur Annuler
     CONNECT -> QR2        nouveau QR ; Python joue le téléphone (consentement fixture chez le faux X, callback TLS)
     LINKED  -> LINKED     écran « compte relié » (budget à zéro : fil jamais demandé) + 2e connexion refusée (409)
     BUDGET  -> FEED       Python écrit le budget du propriétaire ; ← OK Réessayer : fil réel du faux X, vidéo
     DISCONNECT -> GONE    ↑ Actualiser, → Compte X, OK, → Déconnecter, OK, → Déconnecter (confirmation), OK
     HOME    -> HOME       → Revenir à OpenTV, OK -> /tv
     END     -> {json}     requêtes, corps /api/x/*, textes affichés, erreurs de page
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
const say = (s) => process.stdout.write(s + "\n");
const expect = async (want) => { const c = await next(); if (c !== want) { throw new Error("commande inattendue " + c + " (attendu " + want + ")"); } };

(async () => {
  const ctx = await pw.chromium.launchPersistentContext(cfg.profile, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 },
    ignoreDefaultArgs: ["--autoplay-policy=user-gesture-required", "--autoplay-policy=no-user-gesture-required"],
    args: ["--mute-audio"]
  });
  const out = { requests: [], apiBodies: [], texts: [], twimg: [], aborted: [] };
  try {
    const tv = new URL(cfg.tv);
    ctx.on("request", (r) => {
      const u = new URL(r.url());
      if (u.protocol === "data:") { return; }
      out.requests.push((u.origin === tv.origin ? "" : u.origin) + u.pathname + (u.search ? "?" + u.search.slice(1) : "") + "|" + r.method());
    });
    ctx.on("response", async (r) => {
      const u = new URL(r.url());
      if (u.origin === tv.origin && u.pathname.startsWith("/api/x/")) {
        let body = "";
        try { body = await r.text(); } catch (e) { body = ""; }
        out.apiBodies.push(u.pathname + " " + r.status() + " " + body);
      }
    });
    // Jamais hors boucle locale : tout est refusé, sauf les vidéos du CDN de X servies par un clip LOCAL (aucun réseau)
    await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => {
      const u = new URL(route.request().url());
      if (u.origin === "https://video.twimg.com") {
        out.twimg.push(u.pathname);
        return route.fulfill({ status: 200, contentType: "video/mp4", body: fs.readFileSync(cfg.clip) });
      }
      out.aborted.push(u.origin + u.pathname);
      return route.abort();
    });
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
        if (Date.now() >= end) { throw new Error("délai dépassé : " + what + " (état " + (await passive("document.documentElement.dataset.otxAccount || location.pathname").catch(() => "?")) + ")"); }
        await sleep(50);
      }
    };
    const state = () => passive("document.documentElement.dataset.otxAccount || null");
    const focus = () => passive("(() => { const a = document.activeElement; return a ? (a.dataset.choice || a.dataset.kind || a.dataset.postId || a.className) : null; })()");
    const text = async () => { const t = await passive("(document.querySelector('.otxa-panel') || document.body).innerText"); out.texts.push(t); return t; };
    const help = () => passive("document.querySelector('.otxa-help, .otx-help')?.textContent ?? null");
    const press = async (key, settle) => { await page.keyboard.press(key); await sleep(settle || 120); };
    // attente bornée du Retour physique relayé (remote.mjs, /api/x/remote*) : ni compte ni fil, comptée à part
    const apiReqs = (from) => out.requests.slice(from).filter((r) => r.startsWith("/api/x/") && !r.startsWith("/api/x/remote"));
    const focusTitle = () => passive("(() => { const f = document.querySelector('.card.focused .t'); return f ? f.textContent : null; })()");

    // ---------- tuile X -> /x-account/ : compte non relié, « Connecter » au focus
    await page.goto(cfg.tv);
    await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv prête");
    for (let i = 0; i < 14 && (await focusTitle()) !== "X"; i++) { await press("ArrowDown", 150); }
    for (let i = 0; i < 4 && (await focusTitle()) !== "X · Compte"; i++) { await press("ArrowRight", 150); }   // 0.7.37
    assert.strictEqual(await focusTitle(), "X · Compte", "tuile X · Compte au focus");
    let r0 = out.requests.length;
    await press("Enter");
    await until("location.pathname === '/x-account/' && document.documentElement.dataset.otxBooted === '1'", "client X démarré");
    await until("document.documentElement.dataset.otxAccount === 'disconnected'", "écran Connecter");
    say("DISCONNECTED " + JSON.stringify({ text: await text(), focus: await focus(), help: await help(),
      buttons: await passive("[...document.querySelectorAll('.otxa-btn')].map((b) => b.dataset.choice)"), api: apiReqs(r0),
      videos: await passive("document.querySelectorAll('video').length") }));

    const qr = async (name) => {
      await until("document.documentElement.dataset.otxAccount === 'pending' && document.querySelector('canvas.otxa-qr')?.dataset.qr === 'ok'", "QR dessiné");
      await sleep(300);
      const full = cfg.shots + "/" + name + "-1080p.png";
      await page.screenshot({ path: full });
      const box = await passive("(() => { const r = document.querySelector('canvas.otxa-qr').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()");
      return { full, box, focus: await focus(), text: await text(), help: await help(),
        modules: await passive("Number(document.querySelector('canvas.otxa-qr').dataset.modules)"),
        cell: await passive("document.querySelector('canvas.otxa-qr').width / (Number(document.querySelector('canvas.otxa-qr').dataset.modules) + 8)") };
    };

    // ---------- OK Connecter -> QR local ; OK Annuler
    await expect("CONNECT");
    r0 = out.requests.length;
    await press("Enter");
    const q1 = await qr("qr1");
    q1.api = apiReqs(r0);
    say("QR1 " + JSON.stringify(q1));
    await expect("CANCEL");
    r0 = out.requests.length;
    await press("Enter");
    await until("document.documentElement.dataset.otxAccount === 'disconnected'", "annulé");
    say("CANCELLED " + JSON.stringify({ text: await text(), focus: await focus(), api: apiReqs(r0) }));

    // ---------- OK Connecter -> nouveau QR ; le téléphone (Python) approuve
    await expect("CONNECT");
    await press("Enter");
    const q2 = await qr("qr2");
    say("QR2 " + JSON.stringify(q2));
    await expect("LINKED");
    r0 = out.requests.length;
    await until("document.documentElement.dataset.otxAccount === 'blocked'", "compte relié (budget à zéro)", 15000);
    const linked = { text: await text(), focus: await focus(), help: await help(),
      buttons: await passive("[...document.querySelectorAll('.otxa-btn')].map((b) => b.dataset.choice)") };
    linked.second = await page.evaluate(async () => {   // pas de second compte : le service refuse (contrôle serveur)
      const k = document.querySelector("meta[name=opentv-tv-key]").content;
      const r = await fetch("/api/x/account/connect", { method: "POST", headers: { "Content-Type": "application/json", "X-OpenTV-TV": k }, body: "{}" });
      return [r.status, await r.text()];
    });
    linked.api = apiReqs(r0);
    if (cfg.shots) { await page.screenshot({ path: cfg.shots + "/linked-budget0-1080p.png" }); }
    say("LINKED " + JSON.stringify(linked));

    // ---------- budget du propriétaire écrit par Python : ← OK « Réessayer » -> fil réel
    await expect("BUDGET");
    r0 = out.requests.length;
    await press("ArrowLeft");
    const retryFocus = await focus();
    await press("Enter");
    await until("document.documentElement.dataset.otxAccount === 'connected' && document.querySelector('.otx')?.dataset.screen === 'ready'", "fil prêt", 15000);
    await until("[...document.querySelectorAll('video')].some((v) => v.readyState >= 2)", "vidéo X chargée", 15000);
    const feed = { retryFocus, badge: await passive("document.querySelector('.otx-badge')?.textContent ?? null"),
      posts: await passive("[...document.querySelectorAll('article[data-post-id]')].map((a) => a.dataset.postId)"),
      authors: await passive("[...document.querySelectorAll('article .otx-author')].map((a) => a.textContent)"),
      menu: await passive("document.querySelector('.otx-head-menu')?.textContent ?? null"),
      videos: await passive("[...document.querySelectorAll('video')].map((v) => ({ post: v.dataset.postId, src: v.currentSrc, rs: v.readyState, err: v.error && v.error.code }))"),
      caps: await passive("[...document.querySelectorAll('article.is-selected .otx-act[data-kind]')].map((b) => b.dataset.kind + ':' + b.dataset.state)"),
      clicks: 0 };
    feed.api = apiReqs(r0);
    if (cfg.shots) { await page.screenshot({ path: cfg.shots + "/feed-1080p.png" }); }
    await press("ArrowLeft");
    feed.shortcut = await passive("document.activeElement.dataset.state");
    await page.keyboard.down("Enter");
    for (let i = 0; i < 3; i++) await page.keyboard.down("Enter");
    await page.keyboard.up("Enter");
    await until("document.querySelector('.otx-handoff:not([hidden]) canvas[data-qr=ok]') !== null", "QR de l’intention");
    feed.phone = cfg.shots + "/like-phone.png";
    await page.screenshot({ path: feed.phone });
    await press("ArrowDown");
    await press("Escape");
    feed.returned = await passive("[document.querySelector('.otx-post.is-selected')?.dataset.postId, document.activeElement.dataset.state, document.querySelectorAll('canvas').length]");
    feed.phoneRequests = apiReqs(r0).filter(e => e.includes('action'));
    say("FEED " + JSON.stringify(feed));

    // ---------- Déconnecter, flèches + OK seulement, avec confirmation
    await expect("DISCONNECT");
    r0 = out.requests.length;
    const steps = [];
    for (let i = 0; i < 6 && !(await passive("document.activeElement?.classList.contains('otx-refresh') && !document.activeElement.classList.contains('otx-head-menu')")); i++) { await press("ArrowUp"); }
    steps.push(await focus());
    steps.push(await help());
    await press("ArrowRight"); steps.push(await focus());
    await press("Enter"); steps.push(await focus());
    steps.push(await passive("document.querySelector('.otx-menu .otx-menu-q')?.textContent ?? null"));
    await press("ArrowRight"); steps.push(await focus());
    await press("Enter");
    await until("document.documentElement.dataset.otxAccount === 'confirm'", "confirmation");
    steps.push(await focus());
    const confirmText = await text();
    if (cfg.shots) { await page.screenshot({ path: cfg.shots + "/confirm-disconnect-1080p.png" }); }
    const midApi = apiReqs(r0);
    await press("ArrowRight"); steps.push(await focus());
    await press("Enter");
    await until("document.documentElement.dataset.otxAccount === 'disconnected'", "déconnecté", 15000);
    say("GONE " + JSON.stringify({ steps, confirmText, midApi, text: await text(), focus: await focus(), api: apiReqs(r0),
      videos: await passive("document.querySelectorAll('video').length") }));

    await expect("HOME");
    await press("ArrowRight");
    const hf = await focus();
    await press("Enter");
    await until("location.pathname === '/tv'", "-> /tv");
    say("HOME " + JSON.stringify({ focus: hf, url: await passive("location.pathname") }));

    await expect("END");
    out.pageErrors = pageErrors;
  } finally {
    lines.close();
    await ctx.close();
  }
  say(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });