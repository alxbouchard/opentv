/* Bout en bout X TV — Retour Samsung COURT (tests seulement, jamais installé). Chromium COMPLET réel + extension
   installée + vrai service OpenTV ; pages X SYNTHÉTIQUES servies par route (aucun réseau, aucun compte). Piloté ligne
   à ligne par test_x_return.TestXReturnBrowser, qui écrit les VRAIS octets evdev KEY_EXIT 174 sur un périphérique
   vc4-hdmi simulé lu par la VRAIE aide (aucune touche n'est envoyée à la page : terrain Chromium/Wayland). Chaque
   « PRESS » de Python suit un appui evdev ; node attend l'état attendu (jamais une pause fixe) puis répond :
     POST    /tv -> OK humain -> /home -> lien (pushState) -> /someone/status/1
     HOME    1er Retour : entrée précédente (/home), même document
     TABS    onglet B ouvert sur un post (historique), A remis au premier plan ; Retour : bandeau sur A, B intact
     MODAL   post AVEC entrée précédente + fenêtre NON routée (aucune entrée) : focus sur Fermer, URL inchangée,
             jamais l'historique ; BACK2 : fenêtre retirée, Retour -> /home
     ROUTED  fenêtre routée (/compose/post, pushState) : Retour -> /home, fenêtre fermée par le site
     HINT    Retour au fil : bandeau ; TV : 2e Retour -> /tv rechargée par l'extension
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, tv, profile}. */
"use strict";
const fs = require("fs");
const readline = require("readline");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// fil minimal : posts rendus (texte mesurable) ; liens routés côté page (pushState, comme l'appli X) ; la fenêtre
// /compose/post vit avec son entrée (rendue au push, retirée au popstate)
const FEED = "<!doctype html><html><head><meta charset=utf-8><title>Home / X</title></head><body><main>" +
  "<div data-testid=primaryColumn>" +
  "<article data-testid=tweet tabindex=0><div data-testid=tweetText>Premier post</div>" +
  "<a id=open href='/someone/status/1'>ouvrir</a> <a id=compose href='/compose/post'>écrire</a></article>" +
  "<article data-testid=tweet tabindex=0><div data-testid=tweetText>Second post</div></article></div></main>" +
  "<script>" +
  "function sync() { const d = document.getElementById('cmp'); if (location.pathname === '/compose/post') {" +
  " if (!d) { const x = document.createElement('div'); x.id = 'cmp'; x.setAttribute('role', 'dialog');" +
  " x.setAttribute('aria-modal', 'true'); x.style.cssText = 'position:fixed;top:100px;left:100px;width:600px;height:300px;background:#fff';" +
  " const b = document.createElement('button'); b.setAttribute('aria-label', 'Close'); b.textContent = 'x'; x.appendChild(b);" +
  " document.body.appendChild(x); } } else if (d) { d.remove(); } }" +
  "document.addEventListener('click', (e) => { const a = e.target.closest('a#open, a#compose'); if (!a) { return; }" +
  " e.preventDefault(); history.pushState({}, '', a.getAttribute('href')); sync(); }, true);" +
  "addEventListener('popstate', sync); sync();" +
  "</script></body></html>";

const lines = readline.createInterface({ input: process.stdin });
const queue = [];
let waiter = null;
lines.on("line", (l) => { if (waiter) { const w = waiter; waiter = null; w(l.trim()); } else { queue.push(l.trim()); } });
lines.on("close", () => { if (waiter) { waiter("EOF"); } else { queue.push("EOF"); } });
const next = () => new Promise((r) => { if (queue.length) { r(queue.shift()); } else { waiter = r; } });
const say = (s) => process.stdout.write(s + "\n");
async function expect(cmd) { const c = await next(); if (c !== cmd) { throw new Error("commande inattendue " + c); } }

(async () => {
  fs.mkdirSync(cfg.profile, { recursive: true });
  const ctx = await pw.chromium.launchPersistentContext(cfg.profile, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 },
    ignoreDefaultArgs: ["--disable-extensions"],
    args: ["--disable-extensions-except=" + cfg.ext, "--load-extension=" + cfg.ext]
  });
  const out = {};
  try {
    let sw = ctx.serviceWorkers()[0];
    if (!sw) { sw = await ctx.waitForEvent("serviceworker", { timeout: 15000 }); }
    await ctx.route(/^https:\/\/(x|twitter)\.com\//, (route) =>
      route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: FEED }));
    const A = ctx.pages()[0] || await ctx.newPage();
    const until = async (pred, ms) => {
      for (let i = 0; i < (ms || 8000) / 50; i++) { try { if (await pred()) { return true; } } catch (e) { /* navigation */ } await sleep(50); }
      return false;
    };
    const hintOf = (p) => p.evaluate(() => { const h = document.querySelector(".otvx-return-hint"); return h ? h.textContent : null; });
    const focusTitle = () => A.evaluate(() => { const f = document.querySelector(".card.focused .t"); return f ? f.textContent : null; });
    await A.goto(cfg.tv);
    await A.waitForSelector(".card.focused", { timeout: 10000 });
    for (let i = 0; i < 14 && (await focusTitle()) !== "X"; i++) { await A.keyboard.press("ArrowDown"); await sleep(150); }
    await A.keyboard.press("Enter");                         // OK humain : /tv pose le témoin PUIS ouvre X
    out.opened = await until(async () => A.url().startsWith("https://x.com/home"));
    await A.waitForSelector("a#open");
    await A.evaluate(() => { window.__sameDoc = 1; });
    await A.click("a#open");                                  // geste du TEST (simule l'OK d'Alex sur un post)
    out.post = await until(async () => A.url() === "https://x.com/someone/status/1");
    say("POST " + JSON.stringify({ url: A.url(), post: out.post }));

    await expect("PRESS");                                    // Retour court sur le post : entrée précédente
    out.home = await until(async () => A.url() === "https://x.com/home", 6000);
    out.same_document = await A.evaluate(() => window.__sameDoc === 1);
    say("HOME " + JSON.stringify({ url: A.url(), ok: out.home, same: out.same_document }));

    const B = await ctx.newPage();                            // onglet B : post avec historique
    await B.goto("https://x.com/home");
    await B.waitForSelector("a#open");
    await B.click("a#open");
    await until(async () => B.url() === "https://x.com/someone/status/1");
    await A.bringToFront();
    await sleep(500);
    out.vis = { a: await A.evaluate(() => document.visibilityState), b: await B.evaluate(() => document.visibilityState) };
    say("TABS_READY " + JSON.stringify(out.vis));
    await expect("PRESS");                                    // Retour : l'onglet ACTIF seulement
    out.tabs_hint_a = await until(async () => (await hintOf(A)) === "Retour encore : OpenTV", 6000);
    await sleep(800);                                         // laisse une éventuelle action fautive de B se produire
    out.tabs = { a: A.url(), b: B.url(), hint_a: out.tabs_hint_a, hint_b: await hintOf(B) };
    await B.close();
    say("TABS " + JSON.stringify(out.tabs));

    await until(async () => (await hintOf(A)) === null, 5000); // fenêtre de confirmation écoulée
    await A.click("a#open");                                  // post AVEC entrée précédente (/home)
    await until(async () => A.url() === "https://x.com/someone/status/1");
    await sleep(2800);                                        // menu ouvert APRÈS la fenêtre « routée » (2,5 s) : limite
    await A.evaluate(() => {                                  // fenêtre NON routée (menu de X : aucune entrée)
      const x = document.createElement("div");
      x.id = "menu"; x.setAttribute("role", "dialog"); x.setAttribute("aria-modal", "true");
      x.style.cssText = "position:fixed;top:200px;left:200px;width:400px;height:200px;background:#fff";
      const b = document.createElement("button"); b.setAttribute("aria-label", "Close"); b.textContent = "x";
      x.appendChild(b); document.body.appendChild(x);
    });
    await sleep(300);
    say("MODAL_READY {}");
    await expect("PRESS");
    out.modal_focus = await until(async () => A.evaluate(() => document.activeElement &&
      document.activeElement.getAttribute("aria-label") === "Close" && !!document.activeElement.closest("#menu")), 6000);
    out.modal = { url: A.url(), focus: out.modal_focus, hint: await hintOf(A) };
    await A.evaluate(() => document.getElementById("menu").remove());
    say("MODAL " + JSON.stringify(out.modal));
    await until(async () => (await hintOf(A)) === null, 5000);
    await expect("PRESS");                                    // menu fermé : Retour -> entrée précédente
    out.back2 = await until(async () => A.url() === "https://x.com/home", 6000);
    say("BACK2 " + JSON.stringify({ url: A.url() }));

    await until(async () => (await hintOf(A)) === null, 5000);
    await A.click("a#compose");                               // fenêtre ROUTÉE : nouvelle entrée + fenêtre
    await until(async () => A.url() === "https://x.com/compose/post");
    await sleep(600);
    say("ROUTED_READY {}");
    await expect("PRESS");
    out.routed_home = await until(async () => A.url() === "https://x.com/home", 6000);
    out.routed = { url: A.url(), dialog: await A.evaluate(() => !!document.getElementById("cmp")) };
    say("ROUTED " + JSON.stringify(out.routed));

    await expect("PRESS");                                    // au fil : bandeau, on reste
    out.hint = await until(async () => (await hintOf(A)) === "Retour encore : OpenTV", 6000);
    out.still_home = A.url() === "https://x.com/home";
    say("HINT " + JSON.stringify({ hint: out.hint, url: A.url() }));
    await expect("PRESS");                                    // 2e Retour dans 3 s : OpenTV
    out.tv = await until(async () => A.url() === cfg.tv, 8000);
    await A.waitForSelector(".card.focused", { timeout: 10000 });
    out.tv_focus = await focusTitle();
    say("TV " + JSON.stringify({ url: A.url(), focus: out.tv_focus }));
    await expect("END");
  } finally {
    lines.close();
    await ctx.close().catch(() => undefined);
    fs.rmSync(cfg.profile, { recursive: true, force: true });
  }
  say(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
