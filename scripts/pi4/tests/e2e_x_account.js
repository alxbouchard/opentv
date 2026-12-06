/* Bout en bout — tuile X en MODE COMPTE (OPENTV_X_ACCOUNT=1 ; tests seulement, jamais installé). Chromium COMPLET réel
   (politique de lecture par défaut, `--mute-audio`), fichiers INSTALLÉS par install.sh, VRAI service OpenTV ; aucun réseau,
   aucun compte : le compte est l'adaptateur fictif injecté par le test Python (test_x_account.TestXAccountTileBrowser).
   Médias : clips générés par le test, servis à l'URL de fixture `/fixture-media/*` par interception Playwright (le service
   TV ne les sert pas). Mesure (sonde passive, comme apps/x-tv/web/test/e2e.mjs) : play() comptés, chaque <video> relié à
   un analyseur NON relié à la sortie ; lectures CDP `userGesture:false`.
   Protocole ligne à ligne :
     node -> "UNLINKED <json>"  tuile X · Compte -> /x-account/ sans adaptateur : écran « aucun compte relié », Échap -> /tv
     py   -> "ACCOUNT"          adaptateur fictif injecté
     node -> "ACCOUNT <json>"   tuile X -> fil : ↑↓ (son, pause), → actions, OK tenu, détail, Retour clavier, Quitter X
     py   -> "DETAIL"
     node -> "X_DETAIL <json>"  remote.mjs retiré (témoin négatif) : tuile X -> ↓ vidéo -> OK détail ; Python envoie 174
     py   -> "RESTART"          relance simulée du kiosque (onglet fermé, /tv rouverte, même profil)
     node -> "TV <json>"
     py   -> "END"              dernière ligne JSON.
   argv[2] = module playwright ; argv[3] = JSON {chrome, tv, profile, clips:{name:path}}. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const readline = require("readline");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const AUDIBLE = 0.01, SILENT = 0.001;

const lines = readline.createInterface({ input: process.stdin });
const queue = [];
let waiter = null;
lines.on("line", (l) => { if (waiter) { const w = waiter; waiter = null; w(l.trim()); } else { queue.push(l.trim()); } });
const next = () => new Promise((r) => { if (queue.length) { r(queue.shift()); } else { waiter = r; } });
const say = (s) => process.stdout.write(s + "\n");
const expect = async (want) => { const c = await next(); if (c !== want) { throw new Error("commande inattendue " + c + " (attendu " + want + ")"); } };

const PROBE = () => {
  const P = (window.__probe = { plays: [], rejects: [], vids: [], clicks: 0 });
  window.addEventListener("click", () => { P.clicks += 1; }, true);
  const proto = HTMLMediaElement.prototype;
  const play = proto.play;
  proto.play = function () {
    const id = this.dataset.postId || "?";
    P.plays.push(id);
    const r = play.call(this);
    r.catch((e) => P.rejects.push(id + ":" + e.name));
    return r;
  };
  let ac = null;
  const an = new Map();
  const attach = (v) => {
    if (an.has(v)) { return; }
    if (!ac) { ac = new AudioContext(); window.addEventListener("keydown", (e) => { if (e.isTrusted && ac.state !== "running") { ac.resume(); } }, true); }
    const a = ac.createAnalyser();
    a.fftSize = 4096;
    ac.createMediaElementSource(v).connect(a);
    an.set(v, a);
    P.vids.push(v);
  };
  new MutationObserver((ms) => {
    for (const m of ms) {
      for (const n of m.addedNodes) {
        if (n.nodeName === "VIDEO") { attach(n); } else if (n.querySelectorAll) { n.querySelectorAll("video").forEach(attach); }
      }
    }
  }).observe(document, { childList: true, subtree: true });
  P.read = () => P.vids.map((v) => {
    const a = an.get(v);
    const t = new Float32Array(a.fftSize);
    a.getFloatTimeDomainData(t);
    let e = 0;
    for (const x of t) { e += x * x; }
    const f = new Float32Array(a.frequencyBinCount);
    a.getFloatFrequencyData(f);
    let k = 1;
    for (let j = 2; j < f.length; j++) { if (f[j] > f[k]) { k = j; } }
    return { post: v.dataset.postId, rms: Math.sqrt(e / t.length), hz: Math.round((k * ac.sampleRate) / a.fftSize),
      muted: v.muted, paused: v.paused, t: v.currentTime, connected: v.isConnected, inDetail: !!v.closest(".otx-detail") };
  });
};

(async () => {
  const ctx = await pw.chromium.launchPersistentContext(cfg.profile, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 },
    ignoreDefaultArgs: ["--autoplay-policy=user-gesture-required", "--autoplay-policy=no-user-gesture-required"],
    args: ["--mute-audio"]
  });
  const out = { requests: [] };
  try {
    const tv = new URL(cfg.tv);
    out.fromAccount = [];   // requêtes émises par un document /x-account/ hors loopback (attendu : aucune)
    ctx.on("request", (r) => {
      const u = new URL(r.url());
      if (u.protocol === "data:") { return; }
      out.requests.push((u.origin === tv.origin ? "" : u.origin) + u.pathname + "|" + r.method());
      let doc = "";
      try { doc = new URL(r.frame().url()).pathname; } catch (e) { doc = ""; }
      if (u.origin !== tv.origin && (doc.startsWith("/x-account") || r.isNavigationRequest())) { out.fromAccount.push(u.origin + u.pathname); }
    });
    await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());   // jamais hors loopback (x.com compris)
    await ctx.route(new RegExp("^" + tv.origin.replace(/\./g, "\\.") + "/fixture-media/"), (route) => {
      const name = new URL(route.request().url()).pathname.split("/").pop();
      const f = cfg.clips[name];
      if (!f) { return route.fulfill({ status: 404, body: "" }); }
      return route.fulfill({ status: 200, contentType: "video/webm", body: fs.readFileSync(f) });
    });
    await ctx.addInitScript(PROBE);
    const pageErrors = [];
    let page = ctx.pages()[0] || await ctx.newPage();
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
        try { v = await passive(expr); } catch (e) { v = false; }   // navigation en cours : nouvel essai borné
        if (v) { return; }
        if (Date.now() >= end) { throw new Error("délai dépassé : " + what); }
        await sleep(50);
      }
    };
    const focusTitle = () => passive("(() => { const f = document.querySelector('.card.focused .t'); return f ? f.textContent : null; })()");
    const home = async () => {
      await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv prête");
      for (let i = 0; i < 14 && (await focusTitle()) !== "X"; i++) { await page.keyboard.press("ArrowDown"); await sleep(150); }
      // 0.7.37 : « X » garde x.com ; le client compte est la tuile voisine « X · Compte »
      for (let i = 0; i < 4 && (await focusTitle()) !== "X · Compte"; i++) { await page.keyboard.press("ArrowRight"); await sleep(150); }
      return focusTitle();
    };
    const openTile = async () => {
      assert.strictEqual(await home(), "X · Compte", "tuile X · Compte au focus");
      await page.keyboard.press("Enter");                    // OK humain : /tv pose le témoin PUIS ouvre la route locale
      await until("location.pathname === '/x-account/' && document.documentElement.dataset.otxBooted === '1'", "client X démarré");
      return passive("location.href");
    };

    // ---------- 1. sans adaptateur : écran honnête, aucune démo, aucun fil demandé, retour clavier
    await page.goto(cfg.tv);
    const reqStart = out.requests.length;
    const u1 = await openTile();
    const s1 = {
      url: u1, state: await passive("document.documentElement.dataset.otxAccount"),
      text: await passive("document.querySelector('.otxa-panel').textContent"),
      focus: await passive("document.activeElement.dataset.choice || null"),
      videos: await passive("document.querySelectorAll('video').length"),
      posts: await passive("document.querySelectorAll('article').length"),
      demo: await passive("!!document.querySelector('[data-badge=\"demo\"]') || document.documentElement.dataset.otxTrial === '1' || /DÉMO/.test(document.body.textContent)"),
    };
    if (cfg.shots) { await page.screenshot({ path: cfg.shots + "/x-account-non-relie-1080p.png" }); }
    await page.keyboard.press("Escape");                     // Retour clavier : OpenTV
    await until("location.pathname === '/tv'", "Échap -> /tv");
    s1.after = await passive("location.pathname");
    s1.requests = out.requests.slice(reqStart).filter((r) => !r.startsWith("/tv|") && !r.startsWith("/static/") && !r.startsWith("/api/tv/"));
    say("UNLINKED " + JSON.stringify(s1));

    // ---------- 2. compte fictif injecté : chemin réel depuis la tuile
    await expect("ACCOUNT");
    const u2 = await openTile();
    await until("window.__probe.vids.length === 2 && window.__probe.vids.every((v) => v.readyState >= 1)", "deux lecteurs prêts");
    const vids = () => passive("window.__probe.read()");
    const levels = async () => {
      await sleep(700);
      const best = {};
      for (let n = 0; n < 6; n++) {
        for (const v of await vids()) { if (v.connected && (!best[v.post] || v.rms > best[v.post].rms)) { best[v.post] = v; } }
        await sleep(60);
      }
      return best;
    };
    const only = (lv, post, hz, msg) => {
      for (const [p, v] of Object.entries(lv)) {
        if (p === post) {
          assert.ok(!v.paused && !v.muted, msg + ": " + p + " joue avec le son");
          assert.ok(v.rms > AUDIBLE, msg + ": " + p + " audible (" + v.rms + ")");
          assert.ok(Math.abs(v.hz - hz) < 25, msg + ": " + p + " joue sa piste " + hz + " Hz (" + v.hz + ")");
        } else {
          assert.ok(v.rms < SILENT, msg + ": " + p + " silencieux (" + v.rms + ")");
          assert.ok(v.paused, msg + ": " + p + " en pause");
        }
      }
    };
    const none = (lv, msg) => { for (const [p, v] of Object.entries(lv)) { assert.ok(v.rms < SILENT && v.paused, msg + ": " + p); } };
    const sel = () => passive("document.querySelector('.otx-post.is-selected')?.dataset.postId ?? null");
    const focus = () => passive("(() => { const a = document.activeElement; return a.dataset.kind || a.dataset.ctrl || a.dataset.choice || a.dataset.postId || a.className; })()");
    const keys = [];
    const k = async (key) => { keys.push(key); await page.keyboard.press(key); };
    const s2 = { url: u2, badge: await passive("document.querySelector('.otx-badge')?.textContent ?? null"),
      state: await passive("document.documentElement.dataset.otxAccount"), first: await sel() };
    assert.deepStrictEqual(await passive("window.__probe.plays"), [], "post texte en premier : aucun play() au chargement");
    await k("ArrowDown");
    assert.strictEqual(await sel(), "m-a");
    only(await levels(), "m-a", 440, "↓ A");
    await k("ArrowDown");
    assert.strictEqual(await sel(), "m-b");
    let lv = await levels();
    only(lv, "m-b", 660, "↓ B (A coupée puis en pause)");
    const tA = lv["m-a"].t;
    await k("ArrowUp");
    lv = await levels();
    only(lv, "m-a", 440, "↑ A revient avec son");
    assert.ok(lv["m-a"].t >= tA, "A reprend");
    await k("ArrowDown"); await k("ArrowDown");
    assert.strictEqual(await sel(), "t-2");
    none(await levels(), "post texte : silence, tout en pause");
    for (let i = 0; i < 7; i++) { await page.keyboard.press(i % 2 ? "ArrowDown" : "ArrowUp"); }   // rafale sans attente
    await sleep(900);
    s2.burst_unpaused = (await vids()).filter((v) => !v.paused).map((v) => v.post);
    s2.burst_sel = await sel();
    s2.clicks_after_scroll = await passive("window.__probe.clicks");
    say("SCROLLED " + JSON.stringify({ sel: s2.burst_sel }));
    await expect("COUNT");
    // B sélectionnée : → contrôles du post, OK TENU sur J'aime (une seule écriture attendue)
    while ((await sel()) !== "m-b") { await k((await sel()) === "t-2" ? "ArrowUp" : "ArrowDown"); }
    only(await levels(), "m-b", 660, "B avant les actions");
    await k("ArrowRight"); await k("ArrowRight"); await k("ArrowRight");
    s2.action_focus = await focus();
    await page.keyboard.down("Enter");
    for (let i = 0; i < 5; i++) { await page.keyboard.down("Enter"); }   // répétitions automatiques de la touche tenue
    await page.keyboard.up("Enter");
    await until("document.querySelector('article[data-post-id=\"m-b\"] .otx-act[data-kind=\"like\"]')?.dataset.state === 'on'", "J'aime confirmé");
    only(await levels(), "m-b", 660, "B toujours audible après l'action");
    await k("ArrowLeft"); await k("ArrowLeft"); await k("ArrowLeft");
    s2.back_to_post = await focus();
    // OK : détail (même élément <video> déplacé, lecture conservée), Retour clavier : fil, même post
    await k("Enter");
    await until("!!document.querySelector('.otx-detail') && !document.querySelector('.otx-detail').hidden", "détail ouvert");
    lv = await levels();
    only(lv, "m-b", 660, "B dans le détail");
    if (cfg.shots) { await page.screenshot({ path: cfg.shots + "/x-account-detail-fixture-1080p.png" }); }
    s2.detail_video_in_detail = lv["m-b"].inDetail;
    await k("Escape");
    await until("!document.querySelector('.otx-detail') || document.querySelector('.otx-detail').hidden", "détail fermé");
    s2.after_detail_sel = await sel();
    lv = await levels();
    only(lv, "m-b", 660, "B de retour au fil");
    s2.video_back_in_card = !lv["m-b"].inDetail;
    // Retour clavier sur le fil : « Quitter X ? » (Rester au focus) ; → Quitter ; OK -> /tv
    await k("Escape");
    s2.exit_focus = await focus();
    const nBefore = await passive("window.__probe.vids.length");
    await k("ArrowRight");
    s2.plays = await passive("window.__probe.plays.slice()");
    s2.rejects = await passive("window.__probe.rejects.slice()");
    const reqBefore = out.requests.length;
    await k("Enter");
    await until("location.pathname === '/tv'", "Quitter X -> /tv");
    s2.after_exit = await passive("location.pathname");
    s2.videos_on_tv = await passive("document.querySelectorAll('video').length");
    s2.videos_before_exit = nBefore;
    s2.after_exit_requests = out.requests.slice(reqBefore).filter((r) => r.startsWith("/fixture-media/") || r.startsWith("/x-account/") || r.startsWith("/api/x/"));
    s2.keys = keys.filter((x) => x === "Enter").length;
    say("ACCOUNT " + JSON.stringify(s2));

    // ---------- 3. Retour PHYSIQUE (KEY_EXIT 174) depuis le détail : filet de relance du kiosque
    await expect("DETAIL");
    await openTile();
    await until("window.__probe.vids.length === 2", "lecteurs");
    await page.keyboard.press("ArrowDown"); await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await until("!!document.querySelector('.otx-detail') && !document.querySelector('.otx-detail').hidden", "détail ouvert");
    lv = await levels();
    only(lv, "m-b", 660, "détail avant 174");
    await until("document.documentElement.dataset.otxRemote === 'absent'", "remote.mjs absent (témoin négatif)");
    say("X_DETAIL " + JSON.stringify({ url: await passive("location.pathname"), sel: await sel(),
      remote: await passive("document.documentElement.dataset.otxRemote || null") }));
    await expect("RESTART");
    const s3 = { before_restart: await passive("location.pathname") };
    await page.close();                                      // kiosque relancé : onglet fermé, URL de démarrage /tv
    page = await ctx.newPage();
    page.on("pageerror", (e) => pageErrors.push(e.message));
    await page.goto(cfg.tv);
    await page.waitForSelector(".card.focused", { timeout: 10000 });
    s3.url = page.url();
    say("TV " + JSON.stringify(s3));
    await expect("END");
    out.pageErrors = pageErrors;
    out.offLoopback = out.requests.filter((r) => /^https?:\/\//.test(r) && !r.startsWith("https://img.example/"));   // affiches du catalogue de test de /tv
  } finally {
    lines.close();
    await ctx.close();
  }
  say(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
