/* Bout en bout — 0.7.37 : DEUX destinations X depuis /tv (tests seulement, jamais installé). Chromium COMPLET réel,
   fichiers INSTALLÉS par install.sh, VRAI service OpenTV (OPENTV_X_ACCOUNT=1, OPENTV_X_TRIAL=1, aucun adaptateur de
   compte). AUCUN réseau : https://x.com/* est servi par Playwright depuis une page fixture locale (comptée), toute autre
   origine hors loopback est refusée et comptée. Aucun compte, aucun cookie, aucune extension : on vérifie seulement
   quelle destination chaque tuile ouvre et ce que /tv présente au focus.
   Protocole ligne à ligne :
     node -> "ROW <json>"      titres rendus de la rangée Applications + présentation (héros, marque) de chaque tuile
     node -> "XCOM <json>"     OK humain sur « X » -> https://x.com/home (fixture)
     py   -> "BACK"            témoin « X ouvert » vérifié côté Python
     node -> "ACCOUNT <json>"  /tv rouverte, → puis OK sur « X · Compte » -> /x-account/ (compte non configuré)
     py   -> "END"             dernière ligne : JSON {xcom, refused} (requêtes x.com simulées, origines refusées)
   argv[2] = module playwright ; argv[3] = JSON {chrome, tv, profile}. */
"use strict";
const assert = require("assert");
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

const XHOME = "<!doctype html><html lang=\"fr\"><head><meta charset=\"utf-8\"><title>Accueil / X</title></head>" +
  "<body><main id=\"otv-fixture-xcom\">fixture locale de x.com (aucun réseau)</main></body></html>";

(async () => {
  const ctx = await pw.chromium.launchPersistentContext(cfg.profile, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 }, args: ["--mute-audio"]
  });
  const out = { xcom: [], refused: [] };
  try {
    const tv = new URL(cfg.tv);
    await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => {   // jamais hors loopback
      out.refused.push(new URL(route.request().url()).origin);
      return route.abort();
    });
    await ctx.route(/^https:\/\/x\.com\//, (route) => {             // x.com SIMULÉ (enregistré après : prioritaire)
      const r = route.request();
      out.xcom.push(new URL(r.url()).pathname + "|" + r.method() + "|" + (r.isNavigationRequest() ? "nav" : "sub"));
      return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: XHOME });
    });
    const page = ctx.pages()[0] || await ctx.newPage();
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
    const key = async (k) => { await page.keyboard.press(k); await sleep(150); };
    const toX = async () => {
      await until("location.pathname === '/tv' && !!document.querySelector('.card.focused')", "/tv prête", 15000);
      for (let i = 0; i < 14 && (await focusTitle()) !== "X"; i++) { await key("ArrowDown"); }
      assert.strictEqual(await focusTitle(), "X", "tuile X au focus");
    };
    // présentation RENDUE de la tuile au focus : titre de carte, marque dessinée, étiquette, héros (titre/méta/texte)
    const SHOW = "(() => { const c = document.querySelector('.card.focused'); const q = (s) => { const n = c.querySelector(s); " +
      "return n ? n.textContent : null; }; const t = (id) => document.getElementById(id).textContent; return { card: q('.t'), " +
      "letter: q('.art.app .letter'), tag: q('.art.app .apptag'), kind: q('.y'), htitle: t('htitle'), hmeta: t('hmeta'), " +
      "hdesc: t('hdesc'), row: Array.from(c.parentNode.querySelectorAll('.card .t')).map((n) => n.textContent) }; })()";

    // ---------- présentation des trois tuiles, flèches seulement
    await page.goto(cfg.tv);
    await toX();
    const row = [];
    row.push(await passive(SHOW));
    for (const want of ["X · Compte", "X · Essai"]) {
      await key("ArrowRight");
      await until("document.querySelector('.card.focused .t')?.textContent === " + JSON.stringify(want) +
                  " && document.getElementById('htitle').textContent === " + JSON.stringify(want), "focus " + want);
      row.push(await passive(SHOW));
    }
    await key("ArrowLeft"); await key("ArrowLeft");
    assert.strictEqual(await focusTitle(), "X", "retour sur X à la flèche");
    say("ROW " + JSON.stringify(row));

    // ---------- « X » -> x.com/home (fixture)
    let x0 = out.xcom.length;
    await key("Enter");
    await until("location.href === 'https://x.com/home' && !!document.getElementById('otv-fixture-xcom')", "x.com/home (fixture)");
    say("XCOM " + JSON.stringify({ url: await passive("location.href"), title: await passive("document.title"),
                                   xcom: out.xcom.slice(x0) }));
    await expect("BACK");

    // ---------- /tv rouverte -> « X · Compte » -> /x-account/
    x0 = out.xcom.length;
    await page.goto(cfg.tv);
    await toX();
    await key("ArrowRight");
    assert.strictEqual(await focusTitle(), "X · Compte", "tuile X · Compte au focus");
    await key("Enter");
    await until("location.pathname === '/x-account/' && document.documentElement.dataset.otxBooted === '1' && " +
                "!!document.documentElement.dataset.otxAccount", "client X · Compte démarré", 15000);
    say("ACCOUNT " + JSON.stringify({ url: await passive("location.href"), origin: tv.origin,
                                      state: await passive("document.documentElement.dataset.otxAccount"),
                                      xcom: out.xcom.slice(x0) }));
    await expect("END");
    say(JSON.stringify({ xcom: out.xcom, refused: out.refused }));
  } catch (e) {
    say("ERROR " + JSON.stringify(String(e && e.stack || e)));
  } finally {
    await ctx.close().catch(() => {});
    process.exit(0);
  }
})();
