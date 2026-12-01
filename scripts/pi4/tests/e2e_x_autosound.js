/* Bout en bout du SON AUTOMATIQUE de la vidéo courante (xsound.js ; tests seulement, jamais installé) : Chromium COMPLET
   réel, extension telle qu'installée (ou mutant/témoin), pages x.com SYNTHÉTIQUES et ANONYMES servies par Playwright
   (aucun réseau, aucun compte). Vidéos locales avec une VRAIE piste audio (H.264 + AAC 440 Hz). Politique de lecture
   automatique PAR DÉFAUT de Chromium (aucun drapeau) ; la fixture joue le rôle de X : vidéos MUETTES au départ,
   lecture automatique muette lancée par la FIXTURE (jamais par l'extension), lecteur chargé en retard, nœud vidéo
   remplacé, post recyclé, bouton son natif dont le libellé suit l'état, lecteur « collant » qui re-coupe le son.
   Son rendu mesuré par AnalyserNode (signal APRÈS « muted »). États lus par CDP Runtime.evaluate SANS geste
   (userGesture:false) : jamais d'activation donnée par le banc ; touches = clavier réel de Playwright.
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, ext_id, label, shots, video_dir}. Sortie : une ligne JSON. */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const STYLE = "<style>html,body{margin:0;background:#000;color:#e7e9ea;font:15px/1.3 system-ui,sans-serif}" +
  ":where(#react-root) div,section,main{display:flex;flex-direction:column;flex-shrink:0;min-width:0;min-height:0;" +
  "position:relative;box-sizing:border-box;align-items:stretch}.row{flex-direction:row}" +
  "main[role=main]{flex-grow:1;align-items:flex-start}[data-testid=primaryColumn]{max-width:600px;width:100%}" +
  "article{display:flex;flex-direction:column;padding:12px 16px;border-bottom:1px solid #2f3336}" +
  "[data-testid=tweetText]{display:block}" +
  "[role=group].bar{flex-direction:row;justify-content:space-between;max-width:425px;margin-top:12px}" +
  ".bar button{background:none;border:0;color:#71767b;height:34px;padding:0 8px}.bar svg{width:19px;height:19px;fill:currentColor}" +
  ".media{margin-top:12px;border-radius:16px;overflow:hidden;border:1px solid #2f3336;width:560px;max-width:100%}" +
  ".ctl{position:absolute;left:0;right:0;bottom:0;flex-direction:row;height:44px;padding:0 10px}" +
  ".ctl button{background:#0008;border:0;color:#fff;height:32px;min-width:32px;margin-right:8px}" +
  ".quote{margin-top:12px;border:1px solid #2f3336;border-radius:16px;padding:8px}" +
  "#dlg{position:fixed;left:30%;top:30%;width:40%;height:30%;background:#222;z-index:9}</style>";
const ICON = "<svg viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"9\"/></svg>";
const VID = "https://video.twimg.com/otv/sound.mp4";
function bar(id) {
  return `<div role="group" class="bar">` + ["like", "bookmark"].map((t) => `<div><button data-testid="${t}" type="button" ` +
    `aria-label="${t}" data-otv-btn="${id}-${t}">${ICON}</button></div>`).join("") + "</div>";
}
// lecteur façon X : videoPlayer > videoComponent > video MUETTE ; bouton son natif (libellé = état courant)
function player(vid, o) {
  o = o || {};
  return `<div data-testid="videoPlayer"><div style="padding-bottom:56.25%"></div>` +
    `<div data-testid="videoComponent" style="position:absolute;top:0;left:0;right:0;bottom:0">` +
    `<video id="v-${vid}" data-otv-vid="${vid}" preload="auto" playsinline muted crossorigin="anonymous" src="${VID}" loop ` +
    `${o.xauto ? 'data-xauto="1" ' : ""}${o.sticky ? 'data-sticky="1" ' : ""}` +
    `style="width:100%;height:100%;object-fit:contain;background:#000"></video></div>` +
    `<div role="group" aria-label="Commandes vidéo" class="ctl"><button type="button" aria-label="Lire">▶</button>` +
    `<button type="button" aria-label="Activer le son" data-xmute="1" data-otv-btn="${vid}-mute">♪</button></div></div>`;
}
const video = (vid, o) => `<div class="media" id="m-${vid}">${player(vid, o)}</div>`;
function head(handle, n, id) {
  return `<div data-testid="User-Name" class="row"><span>${handle}</span>&nbsp;<a href="/${handle}"><span>@${handle}</span></a>` +
    `&nbsp;<a href="/${handle}/status/${n}" id="time-${id}"><time datetime="2026-11-05T10:00:00Z">2 h</time></a></div>`;
}
function post(id, n, text, extra) {
  return `<div data-testid="cellInnerDiv"><div><article data-testid="tweet" tabindex="0" role="article" data-otv-id="${id}">` +
    `<div class="cnt">${head("u" + id, n, id)}<div data-testid="tweetText" id="text-${id}">${text}</div>${extra || ""}` +
    `${bar(id)}</div></article></div></div>`;
}
const QCARD = `<div class="quote" role="link" tabindex="0">${head("cite", 60, "q6")}<div data-testid="tweetText">Cité.</div>` +
  `${video("q6", { xauto: true })}</div>`;
const POSTS = [
  post("b1", 1, "Premier post visible : vidéo lancée MUETTE par X.", video("b1", { xauto: true })),
  post("b2", 2, "Vidéo suivante (lecture auto muette).", video("b2", { xauto: true })),
  post("b3", 3, "Troisième vidéo (lecture auto muette).", video("b3", { xauto: true })),
  post("b4", 4, "Vidéo en PAUSE (jamais lancée).", video("b4")),
  post("b5", 5, "Lecteur chargé juste APRÈS la sélection.", `<div class="media" id="m-b5"><div style="height:315px"></div></div>`),
  post("c5", 15, "Lecteur chargé 2 s après la sélection.", `<div class="media" id="m-c5"><div style="height:315px"></div></div>`),
  post("b6", 6, "Je cite une vidéo.", QCARD),
  post("b7", 7, "Deux vidéos propres.", video("b7x", { xauto: true }) + video("b7y", { xauto: true })),
  post("b8", 8, "Vidéo : post recyclé par X ensuite.", video("b8", { xauto: true })),
  post("b9", 9, "Vidéo : fenêtre modale puis hors écran.", video("b9", { xauto: true })),
  post("b10", 10, "Lecteur qui re-coupe lui-même le son.", video("b10", { xauto: true, sticky: true })),
  post("b11", 11, "Dernier post.", "")
].join("");
const SCRIPT = `<script>(function(){window.__acts=[];window.__vol=[];window.__seq=0;
function lab(v){var b=v.closest('[data-testid="videoPlayer"]');b=b&&b.querySelector("[data-xmute]");
if(b){b.setAttribute("aria-label",v.muted?"Activer le son":"Couper le son");}}
document.addEventListener("click",function(e){var m=e.target.closest&&e.target.closest("[data-xmute]");if(m){
var v=m.closest('[data-testid="videoPlayer"]').querySelector("video");v.muted=!v.muted;
window.__acts.push({post:m.closest("article").getAttribute("data-otv-id"),action:"xmute:"+v.getAttribute("data-otv-vid"),trusted:e.isTrusted});return;}
var b=e.target.closest&&e.target.closest("[data-testid]");if(!b){return;}var t=b.getAttribute("data-testid");
if(["like","unlike","bookmark","removeBookmark"].indexOf(t)>=0){window.__acts.push({post:b.closest("article").getAttribute("data-otv-id"),action:t,trusted:e.isTrusted});}},false);
document.addEventListener("volumechange",function(e){var v=e.target;window.__vol.push({id:v.getAttribute("data-otv-vid"),muted:v.muted,
paused:v.paused,n:++window.__seq});lab(v);
if(v.getAttribute("data-sticky")&&!v.muted){setTimeout(function(){v.muted=true;},0);}},true);
window.addEventListener("keydown",function(e){if(window.__ac&&window.__ac.state!=="running"){window.__ac.resume();}
if(e.key==="ArrowDown"&&window.__onDown){var f=window.__onDown;window.__onDown=null;setTimeout(f,0);}},true);
window.__an={};var AC=window.AudioContext;window.__ac=new AC();
function wire(v){var s=window.__ac.createMediaElementSource(v),an=window.__ac.createAnalyser();an.fftSize=2048;s.connect(an);
an.connect(window.__ac.destination);window.__an[v.getAttribute("data-otv-vid")]=an;}
function xauto(v){v.play().catch(function(e){v.setAttribute("data-xauto-err",String(e&&e.name));});}
Array.prototype.forEach.call(document.querySelectorAll("video"),function(v){wire(v);if(v.hasAttribute("data-xauto")){xauto(v);}});
window.__rms=function(id){var an=window.__an[id];if(!an){return 0;}var b=new Float32Array(an.fftSize);an.getFloatTimeDomainData(b);
var s=0;for(var i=0;i<b.length;i++){s+=b[i]*b[i];}return Math.sqrt(s/b.length);};
window.__arrive=function(id){var m=document.getElementById("m-"+id),t=document.createElement("div");
t.innerHTML=${JSON.stringify(player("ID", { xauto: true }))}.split("ID").join(id);var p=t.firstChild,v=p.querySelector("video");
v.muted=true;m.replaceChildren(p);wire(v);xauto(v);};
window.__swap=function(id){var v=document.getElementById("v-"+id),c=v.cloneNode(true);window.__old=v;c.id="v-"+id+"n";
c.setAttribute("data-otv-vid",id+"n");c.muted=true;v.replaceWith(c);wire(c);xauto(c);};
window.__recycle=function(id){var a=document.querySelector('[data-otv-id="'+id+'"]');
a.querySelector("#time-"+id).setAttribute("href","/zoe/status/9"+id.slice(1));
a.querySelector("#text-"+id).textContent="Autre post (DOM réutilisé par X).";};
window.__dialog=function(on){var d=document.getElementById("dlg");if(on&&!d){d=document.createElement("div");d.id="dlg";
d.setAttribute("role","dialog");d.setAttribute("aria-modal","true");d.innerHTML="<button type=button>Fermer</button>";
document.body.appendChild(d);}else if(!on&&d){d.remove();}};
})();</script>`;
const PAGE = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Accueil / X</title>${STYLE}</head><body>` +
  `<div id="react-root"><div class="row"><main role="main"><div data-testid="primaryColumn"><section role="region">` +
  `<div>${POSTS}</div></section></div></main></div></div>${SCRIPT}</body></html>`;

(async () => {
  const out = { label: cfg.label };
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvxautosnd"));
  const ctx = await pw.chromium.launchPersistentContext(prof, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 }, colorScheme: "dark",
    ignoreDefaultArgs: ["--disable-extensions", "--mute-audio"],
    args: ["--disable-extensions-except=" + cfg.ext, "--load-extension=" + cfg.ext]   // lecture auto : politique PAR DÉFAUT
  });
  try {
    let sw = ctx.serviceWorkers()[0];
    if (!sw) { sw = await ctx.waitForEvent("serviceworker", { timeout: 15000 }); }
    if (sw.url().indexOf("chrome-extension://" + cfg.ext_id + "/") !== 0) { throw new Error("ID inattendu " + sw.url()); }
    await ctx.route(/^https:\/\/video\.twimg\.com\/otv\//, (route) => route.fulfill({ status: 200,
      body: fs.readFileSync(path.join(cfg.video_dir, "sound.mp4")),
      headers: { "Content-Type": "video/mp4", "Access-Control-Allow-Origin": "*", "Accept-Ranges": "none" } }));
    await ctx.route(/^https:\/\/(x|twitter)\.com\//, (route) => route.fulfill({ status: 200,
      contentType: "text/html; charset=utf-8", body: PAGE }));
    await ctx.route(/^https?:\/\/(?!(x|twitter)\.com\/|video\.twimg\.com\/otv\/)/, (route) => route.abort());
    const page = ctx.pages()[0] || await ctx.newPage();
    const cdp = await ctx.newCDPSession(page);
    // lecture SANS geste (userGesture:false) : le banc ne donne jamais d'activation à la page
    const ev = async (expr) => {
      const r = await cdp.send("Runtime.evaluate", { expression: "(" + expr + ")", returnByValue: true, userGesture: false });
      if (r.exceptionDetails) { throw new Error("eval : " + JSON.stringify(r.exceptionDetails).slice(0, 400)); }
      return r.result.value;
    };
    const until = async (expr, what, ms) => {
      const end = Date.now() + (ms || 8000);
      for (;;) { if (await ev(expr)) { return; } if (Date.now() > end) { throw new Error("délai : " + what); } await sleep(50); }
    };
    const ST = `(() => { const f = document.querySelector("article.otvx-focus"), act = document.querySelector("[data-otvx-act]");
      const vids = {}; let aud = 0;
      for (const v of document.querySelectorAll("video")) { const id = v.getAttribute("data-otv-vid");
        vids[id] = { muted: v.muted, paused: v.paused, t: Math.round(v.currentTime * 100) / 100, conn: v.isConnected,
          err: v.getAttribute("data-xauto-err") }; if (!v.muted && !v.paused) { aud++; } }
      return { post: f ? f.getAttribute("data-otv-id") : null, act: act ? act.getAttribute("data-otv-btn") : null,
        act_label: act ? act.getAttribute("aria-label") : null, activated: navigator.userActivation.hasBeenActive,
        old: window.__old ? { muted: window.__old.muted, conn: window.__old.isConnected } : null,
        vids: vids, audible: aud, acts: window.__acts.slice(), vol: window.__vol.slice(), url: location.pathname }; })()`;
    let maxAudible = 0;
    const st = async () => { const r = await ev(ST); maxAudible = Math.max(maxAudible, r.audible); return r; };
    const rms = async (ids, ms) => {   // RMS maximal par vidéo sur une fenêtre bornée
      const m = {};
      for (let t = 0; t < (ms || 600); t += 60) {
        const r = await ev(`(${JSON.stringify(ids)}).map((i) => window.__rms(i))`);
        ids.forEach((id, i) => { m[id] = Math.max(m[id] || 0, Math.round(r[i] * 10000) / 10000); });
        await sleep(60);
      }
      return m;
    };
    // pendant une transition : audibles simultanées échantillonnées toutes les ~20 ms
    const watch = async (ms) => { let mx = 0; const end = Date.now() + ms;
      while (Date.now() < end) { mx = Math.max(mx, (await st()).audible); await sleep(20); } return mx; };
    const key = async (k, ms) => { await page.keyboard.press(k); await sleep(ms || 250); return st(); };
    const shot = async (name) => cfg.shots ? (await page.screenshot({ path: path.join(cfg.shots, name) }), path.join(cfg.shots, name)) : null;
    const s = {};

    await page.goto("https://x.com/home");
    await until(`document.documentElement.classList.contains("otvx-tv") && !!document.querySelector(".otvx-help")`, "fil TV");
    await until(`Array.from(document.querySelectorAll("video")).every((v) => v.readyState >= 2)`, "vidéos prêtes", 15000);
    // résultat LU et vérifié (« sans geste ») : un son activé sans geste ferait refuser/arrêter cette lecture par Chromium
    s.b1_started = await until(`(() => { const v = document.getElementById("v-b1"); return !v.paused && v.currentTime > 0.3; })()`,
      "lecture auto muette b1").then(() => true, () => false);
    await sleep(1200);   // xsound a eu le temps d'évaluer le premier post visible
    // A. aucun geste reçu : le premier post visible reste MUET et continue de jouer (politique de Chromium respectée)
    s.initial = await st();
    // A'. premier geste réel SANS sélection (OK sur la page : x.js n'ouvre rien) : le premier post visible a le son
    s.ok_nosel = await key("Enter", 700);
    s.rms_ok_nosel = await rms(["b1"]);
    // B. ↓ (geste réel) : b1 (premier visible) devient courant -> son conservé, aucune bascule, lecture intacte
    s.sel_b1 = await key("ArrowDown", 700);
    s.rms_b1 = await rms(["b1"]);
    s.shot_b1 = await shot("x-autosound-b1-" + cfg.label + ".png");
    // C. ↓ -> b2 : b1 re-coupé AVANT le son de b2 ; jamais deux audibles
    await page.keyboard.press("ArrowDown");
    s.max_aud_b1b2 = await watch(800);
    s.sel_b2 = await st();
    s.rms_b1b2 = await rms(["b1", "b2"]);
    // D. choix manuel sur b2 : → J'aime, → Enregistrer, → bouton son natif, OK (clic natif de confiance) -> muet, sans lutte
    s.b2_seq = [(await key("ArrowRight")).act, (await key("ArrowRight")).act, (await key("ArrowRight")).act];
    s.b2_label_before = (await st()).act_label;
    s.b2_ok = await key("Enter", 400);
    await sleep(1200);
    s.b2_after = await st();
    s.rms_b2_muted = await rms(["b2"]);
    await key("ArrowLeft", 800);
    // E. ↓ -> b3 : son ; focus horizontal TENU (→ répété) : b3 garde le son, aucun changement
    s.sel_b3 = await key("ArrowDown", 700);
    await page.keyboard.down("ArrowRight"); await page.keyboard.down("ArrowRight"); await page.keyboard.down("ArrowRight");
    await page.keyboard.up("ArrowRight"); await sleep(600);
    s.b3_held = await st();
    s.rms_b3_held = await rms(["b3"]);
    await key("ArrowLeft", 800);
    // F. ↑ -> b2 : reste muet (choix manuel pour CE post) ; b3 re-coupé
    s.back_b2 = await key("ArrowUp", 900);
    // G. son remis à la main sur b2 (→ → → OK) puis ↓ -> b3 : b2 re-coupé (géré), b3 son
    for (let i = 0; i < 3; i++) { await key("ArrowRight"); }
    s.b2_label_manual = (await st()).act_label;
    s.b2_unmute = await key("Enter", 500);
    // G'. recoupé à la main APRÈS un son remis à la main : reste muet (jamais réactivé) ; puis son remis de nouveau
    s.b2_mute_again = await key("Enter", 1200);
    s.b2_unmute2 = await key("Enter", 500);
    await key("ArrowLeft", 800);
    await page.keyboard.press("ArrowDown");
    s.max_aud_b2b3 = await watch(800);
    s.sel_b3b = await st();
    // H. ↓ -> b4 en pause : son préparé, JAMAIS lancée
    s.sel_b4 = await key("ArrowDown", 900);
    // I. ↓ -> b5 : lecteur inséré juste après la sélection (lecture auto muette de la fixture) -> son
    await ev(`(window.__onDown = () => window.__arrive("b5"), true)`);
    s.sel_b5_now = await key("ArrowDown", 60);
    await until(`(() => { const v = document.getElementById("v-b5"); return !!v && !v.paused && v.currentTime > 0.2; })()`, "b5 arrivée", 8000);
    await sleep(500);
    s.b5 = await st();
    s.rms_b5 = await rms(["b5", "b4"]);
    // I'. X remplace le nœud vidéo de b5 dans le MÊME post : ancien re-coupé, nouveau son
    await ev(`(window.__swap("b5"), true)`);
    await until(`(() => { const v = document.getElementById("v-b5n"); return !!v && !v.paused && v.currentTime > 0.2; })()`, "b5 remplacée", 8000);
    await sleep(500);
    s.b5_swap = await st();
    // J. ↓ -> c5 : lecteur chargé 2 s après la sélection : rien avant, son après
    s.sel_c5 = await key("ArrowDown", 600);
    s.c5_before = await st();
    await sleep(1400);
    await ev(`(window.__arrive("c5"), true)`);
    await until(`(() => { const v = document.getElementById("v-c5"); return !!v && !v.paused && v.currentTime > 0.2; })()`, "c5 arrivée", 8000);
    await sleep(500);
    s.c5_after = await st();
    s.rms_c5 = await rms(["c5"]);
    // K. ↓ -> b6 (vidéo citée, jouée muette) : jamais de son ; ↓ -> b7 (deux vidéos) : jamais de son
    s.sel_b6 = await key("ArrowDown", 900);
    s.sel_b7 = await key("ArrowDown", 900);
    // L. ↓ -> b8 : son ; X recycle le post sous l'anneau -> re-coupé, et reste muet
    s.sel_b8 = await key("ArrowDown", 800);
    await ev(`(window.__recycle("b8"), true)`);
    await sleep(900);
    s.b8_recycled = await st();
    await sleep(800);
    s.b8_later = await st();
    // L'. ↑ puis ↓ : nouvelle sélection RÉELLE du même nœud (contenu recyclé) -> son de nouveau
    await key("ArrowUp", 600);
    s.b8_reselect = await key("ArrowDown", 900);
    // M. ↓ -> b9 : son ; fenêtre modale -> re-coupé ; fermée -> son ; hors écran -> re-coupé ; revenue -> son
    s.sel_b9 = await key("ArrowDown", 800);
    await ev(`(window.__dialog(true), true)`); await sleep(700);
    s.b9_dialog = await st();
    await ev(`(window.__dialog(false), true)`); await sleep(700);
    s.b9_back = await st();
    await ev(`(window.scrollTo(0, 0), true)`); await sleep(700);
    s.b9_off = await st();
    await ev(`(document.querySelector('[data-otv-id="b9"]').scrollIntoView({ block: "center" }), true)`); await sleep(700);
    s.b9_on = await st();
    // N. ↓ -> b10 : lecteur qui re-coupe lui-même le son -> jamais de lutte (événements bornés), muet
    s.sel_b10 = await key("ArrowDown", 1500);
    // O. touches SYNTHÉTIQUES de la page : rien
    await ev(`(() => { for (const t of ["keydown", "keyup"]) { document.body.dispatchEvent(new KeyboardEvent(t, { key: "ArrowUp", bubbles: true })); } return true; })()`);
    await sleep(600);
    s.synthetic = await st();
    // P. ↓ -> b11 (sans vidéo) : tout muet
    s.sel_b11 = await key("ArrowDown", 900);
    s.final = await st();
    s.max_audible = maxAudible;
    out.s = s;
    process.stdout.write(JSON.stringify(out) + "\n");
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
