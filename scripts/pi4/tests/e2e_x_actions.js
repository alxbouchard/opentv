/* Bout en bout J'aime / Enregistrer à la télécommande (tests seulement, jamais installé) : Chromium COMPLET réel,
   extension chargée telle quelle, pages x.com SYNTHÉTIQUES et ANONYMES servies par Playwright (aucun réseau, aucun
   compte, aucune session, aucune API). Rien n'est lu d'un vrai X.

   Fixture « façon X » (forme du DOM servi par x.com pour la rangée d'actions, non mesurée sur la session d'Alex) :
   <button role="button" type="button" data-testid="like" aria-label="261 J'aime. J'aime"> avec <div>/<svg
   aria-hidden>/<path> et un compteur <span> imbriqués ; [role=group] de la rangée ; post tabindex=0. Gestionnaires de
   page DÉLÉGUÉS à la racine (comme React) imitant le PressResponder de react-native-web : keydown Entrée sur un
   « pressable » -> stopPropagation (jamais preventDefault pour Entrée), onPress au CLIC natif pour un vrai <button>,
   au keyup pour un [role=button] non natif ; clic sur le corps du post -> ouverture ; raccourcis globaux de X
   (document, remontée : Entrée sur le post lui-même, l, b) journalisés. Chaque onPress est journalisé par post AU
   MOMENT du clic (__acts : voie, isTrusted, detail, cible). L'état affiché bascule comme X (like <-> unlike, compteur,
   libellé) : c'est l'état AFFICHÉ, jamais une persistance de compte.
   Variante ?xpd=1 (contrôle négatif, HYPOTHÈSE non observée) : la page empêche l'action par défaut d'Entrée dans un post.
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, ext_id, label}. Sortie : une ligne JSON. */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const STYLE = "<style>html,body{margin:0;background:#000;color:#e7e9ea;font:15px/1.3 system-ui,sans-serif}" +
  ":where(#react-root) div,section,main{display:flex;flex-direction:column;flex-shrink:0;min-width:0;position:relative;" +
  "box-sizing:border-box}main{align-items:center}[data-testid=primaryColumn]{width:600px}" +
  "article{display:flex;flex-direction:column;padding:12px 16px;border-bottom:1px solid #2f3336}" +
  "[data-testid=tweetText]{display:block}.row{flex-direction:row}" +
  "[role=group]{flex-direction:row;justify-content:space-between;max-width:425px;margin-top:12px}" +
  "[role=group] button,[role=group] a,[role=group] [role=button]{background:none;border:0;color:#71767b;" +
  "display:flex;flex-direction:row;align-items:center;height:34px;padding:0 8px;cursor:pointer}" +
  "svg{width:19px;height:19px;fill:currentColor}.on{color:#f91880}</style>";
const PATH = "<path d=\"M12 21l-1.5-1.4C5 15 2 12 2 8.5 2 5.4 4.4 3 7.5 3c1.7 0 3.4.8 4.5 2.1C13.1 3.8 14.8 3 16.5 3 " +
  "19.6 3 22 5.4 22 8.5c0 3.5-3 6.5-8.5 11.1z\"></path>";
// vrai <button> de X : role=button explicite, type=button, contenu imbriqué (div, svg aria-hidden, path, compteur)
function xbtn(t, label, n, tag) {
  const inner = `<div dir="ltr" class="ic"><div class="ic"><div class="hl"></div><svg viewBox="0 0 24 24" ` +
    `aria-hidden="true"><g>${PATH}</g></svg></div>${n === undefined ? "" : `<div class="ic"><span ` +
    `data-testid="app-text-transition-container"><span><span data-x-count="">${n}</span></span></span></div>`}</div>`;
  if (tag === "div") {   // ancien pressable non natif de react-native-web
    return `<div class="cell"><div role="button" tabindex="0" data-x-press="" data-testid="${t}" aria-label="${label}">` +
      `${inner}</div></div>`;
  }
  return `<div class="cell"><button aria-label="${label}" role="button" data-x-press="" data-testid="${t}" ` +
    `type="button">${inner}</button></div>`;
}
function row(id, likeTag) {
  return `<div aria-label="2 réponses, 3 republications, 261 J'aime, 40 vues" role="group" id="row-${id}">` +
    xbtn("reply", "2 réponses. Répondre", 2) + xbtn("retweet", "3 republications. Republier", 3) +
    xbtn("like", "261 J'aime. J'aime", 261, likeTag) +
    `<div class="cell"><a href="/u${id}/status/${id.length}${id.charCodeAt(1)}/analytics" aria-label="40 vues" ` +
    `role="link">40</a></div><div class="cell"><div class="row">${xbtn("bookmark", "Enregistrer", undefined)}` +
    `<div class="cell"><button aria-label="Partager le post" role="button" data-x-press="" type="button" ` +
    `aria-haspopup="menu"><svg viewBox="0 0 24 24" aria-hidden="true"><g>${PATH}</g></svg></button></div></div></div></div>`;
}
function post(id, n, text, likeTag, x) {
  return `<div data-testid="cellInnerDiv"><div><div><article aria-labelledby="l-${id}" role="article" tabindex="0" ` +
    `data-testid="tweet" data-otv-id="${id}" ${x ? `data-x="${x}"` : ""}><div class="row"><div style="width:40px;height:40px;margin-right:8px;` +
    `border-radius:50%;background:#556"></div><div style="flex:1 1 0px"><div data-testid="User-Name" class="row">` +
    `<span>Auteur ${id}</span>&nbsp;<a href="/u${id}" role="link"><span>@u${id}</span></a>&nbsp;<a ` +
    `href="/u${id}/status/${n}" role="link" id="time-${id}"><time datetime="2026-11-05T10:00:00Z">2 h</time></a></div>` +
    `<div data-testid="tweetText" lang="fr" id="text-${id}">${text}</div>${row(id, likeTag)}</div></div></article>` +
    `</div></div></div>`;
}
const POSTS = [
  post("a1", 201, "Post A1 : vrai bouton imbriqué (div, svg, compteur)."),
  post("a2", 202, "Post A2 : J'aime en [role=button] non natif (ancien pressable).", "div"),
  post("a3", 203, "Post A3 : cellule recyclée pendant le choix."),
  post("a4", 204, "Post A4 : OK tenu."),
  post("a5", 205, "Post A5 : touche Select."),
  post("a6", 206, "Post A6 : la page déplace le focus entre le keydown et le clic natif."),
  // état affiché après OK (X simulé) : noop = clic reçu, aucun changement ; replace = nœud remplacé ; late = 700 ms
  post("a7", 207, "Post A7 : clic natif reçu, X ne change rien.", undefined, "noop"),
  post("a8", 208, "Post A8 : [role=button] sans effet.", "div", "noop"),
  post("a9", 209, "Post A9 : X remplace le bouton au changement d'état.", undefined, "replace"),
  post("a10", 210, "Post A10 : X change l'état tard (700 ms).", undefined, "late"),
  post("a11", 211, "Post A11 : cellule recyclée pendant l'attente.", undefined, "noop"),
  post("a12", 212, "Post A12 : double OK rapide."),
  post("a13", 213, "Post A13 : ↓ vers un autre post pendant l'attente.", undefined, "noop"),
  post("a14", 214, "Post A14 : voisin.")
].join("");
// mini react-native-web : délégation à la racine (bulle), PressResponder (Entrée : stopPropagation, onPress au clic
// natif d'un vrai <button>, au keyup d'un pressable non natif), clic du corps d'un post = ouverture, raccourcis globaux.
const SCRIPT = `<script>(function(){
window.__acts=[];window.__open=[];window.__hot=[];window.__keys=[];
var root=document.getElementById("react-root");var NEXT={like:"unlike",unlike:"like",bookmark:"removeBookmark",removeBookmark:"bookmark"};
var XPD=/[?&]xpd=1/.test(location.search),XKP=/[?&]xkp=1/.test(location.search);
function press(t){return t&&t.closest?t.closest("[data-x-press]"):null;}
function permalink(a){var l=a.querySelector('a[href*="/status/"] time');return l?l.parentElement.getAttribute("href"):null;}
function onPress(el,via,e){var a=el.closest("article"),t=el.getAttribute("data-testid");
window.__acts.push({post:a?a.getAttribute("data-otv-id"):null,href:a?permalink(a):null,action:t,via:via,trusted:e.isTrusted,
detail:typeof e.detail==="number"?e.detail:null,target:e.target===el?"self":String(e.target.tagName||"").toLowerCase()});
var n=NEXT[t];if(!n){return;}var x=a?a.getAttribute("data-x"):"";if(x==="noop"){return;}
if(x==="late"){setTimeout(function(){flip(el,t,n);},700);return;}
if(x==="replace"){var c2=el.cloneNode(true);el.replaceWith(c2);flip(c2,t,n);return;}flip(el,t,n);}
function flip(el,t,n){el.setAttribute("data-testid",n);var on=(n==="unlike"||n==="removeBookmark");el.classList.toggle("on",on);
var c=el.querySelector("[data-x-count]");if(c){c.textContent=String(Number(c.textContent)+(on?1:-1));}
el.setAttribute("aria-label",t.indexOf("ike")>=0?(c?c.textContent+" J'aime. ":"")+(on?"Aimé":"J'aime"):(on?"Enregistré":"Enregistrer"));}
if(XPD){window.addEventListener("keydown",function(e){var x=document.activeElement;if(e.key==="Enter"&&x&&x.closest&&x.closest("article")&&x.tagName!=="ARTICLE"){e.preventDefault();}},true);}
if(XKP){window.addEventListener("keypress",function(e){var x=document.activeElement;if(e.key==="Enter"&&x&&x.closest&&x.closest("article")){e.preventDefault();}},true);}
var resp=null;
function keyup(e){if(!resp){return;}var k=e.key;var t=e.target;var bt=t.tagName==="BUTTON"||t.getAttribute("role")==="button";
if(!(k==="Enter"||((k===" "||k==="Spacebar")&&bt))){return;}document.removeEventListener("keyup",keyup);var r=resp;resp=null;
var role=t.getAttribute("role"),tag=t.tagName;var nat=role==="link"||/^(A|BUTTON|INPUT|SELECT|TEXTAREA)$/.test(tag);
if(!nat&&r.target===t){onPress(r.el,"keyup",e);}}
root.addEventListener("keydown",function(e){window.__keys.push(e.key+(e.repeat?"*":"")+(e.defaultPrevented?"!":""));var el=press(e.target);
if(!el){var a=e.target.closest&&e.target.closest("article");if(a&&e.target===a&&e.key==="Enter"){e.preventDefault();window.__open.push(a.getAttribute("data-otv-id"));}return;}
var k=e.key,t=e.target,bt=t.tagName==="BUTTON"||t.getAttribute("role")==="button";
if(k==="Enter"||((k===" "||k==="Spacebar")&&bt)){if(!resp){resp={el:el,target:t};document.addEventListener("keyup",keyup);}
if((k===" "||k==="Spacebar")&&t.getAttribute("role")==="button"&&t.tagName!=="BUTTON"){e.preventDefault();}e.stopPropagation();}},false);
root.addEventListener("click",function(e){var el=press(e.target);if(el){e.stopPropagation();onPress(el,"click",e);return;}
var a=e.target.closest&&e.target.closest("article");if(a&&!(e.target.closest("a,button,[role=button]"))){window.__open.push(a.getAttribute("data-otv-id"));}},false);
document.addEventListener("keydown",function(e){var x=document.activeElement;if(!x||!x.closest){return;}var a=x.closest("article");if(!a){return;}
if(e.key==="Enter"&&x===a){window.__hot.push("open:"+a.getAttribute("data-otv-id"));}
else if(e.key==="l"||e.key==="b"){window.__hot.push(e.key+":"+a.getAttribute("data-otv-id"));}},false);
window.__recycle=function(id){var a=document.querySelector('[data-otv-id="'+id+'"]');a.querySelector("#time-"+id).setAttribute("href","/zoe/status/999");
a.querySelector("#text-"+id).textContent="Autre post (cellule réutilisée).";a.setAttribute("data-otv-id",id+"b");};
})();</script>`;
function page(q) {
  return `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Accueil / X</title>${STYLE}</head><body>` +
    `<div id="react-root"><div id="app"><main role="main"><div data-testid="primaryColumn"><section role="region">` +
    `<div aria-label="Fil d'actualités"><div>${POSTS}</div></div></section></div></main></div></div>${SCRIPT}</body></html>`;
}

(async () => {
  const out = { label: cfg.label };
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvxacts"));
  const ctx = await pw.chromium.launchPersistentContext(prof, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 }, colorScheme: "dark",
    ignoreDefaultArgs: ["--disable-extensions"],
    args: ["--disable-extensions-except=" + cfg.ext, "--load-extension=" + cfg.ext]
  });
  try {
    let sw = ctx.serviceWorkers()[0];
    if (!sw) { sw = await ctx.waitForEvent("serviceworker", { timeout: 15000 }); }
    if (sw.url().indexOf("chrome-extension://" + cfg.ext_id + "/") !== 0) { throw new Error("ID inattendu " + sw.url()); }
    await ctx.route(/^https:\/\/(x|twitter)\.com\//, (route) => {
      const u = new URL(route.request().url());
      return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: page(u.search) });
    });
    const pg = ctx.pages()[0] || await ctx.newPage();
    const cdp = await ctx.newCDPSession(pg);
    const read = () => pg.evaluate(() => {
      const ae = document.activeElement, f = document.querySelector("article.otvx-focus");
      const act = document.querySelector("[data-otvx-act]"), t = document.querySelector(".otvx-toast");
      const h = document.querySelector(".otvx-help");
      const art = (n) => n && n.closest ? n.closest("article") : null;
      return { post: f ? f.getAttribute("data-otv-id") : null,
               act: act ? (art(act) ? art(act).getAttribute("data-otv-id") : "?") + ":" + act.getAttribute("data-testid") : null,
               act_is_active: !!act && act === ae,
               active: ae ? (art(ae) ? art(ae).getAttribute("data-otv-id") + ":" : "") + (ae.getAttribute("data-testid") || ae.tagName) : null,
               help: h ? h.textContent : "", toast: t && !t.hidden ? t.textContent : "", acts: window.__acts.slice(),
               open: window.__open.slice(), hot: window.__hot.slice(), keys: window.__keys.slice(), url: location.pathname };
    });
    const key = async (k, ms) => { await pg.keyboard.press(k); await sleep(ms || 200); return read(); };
    const reset = () => pg.evaluate(() => { window.__acts.length = 0; window.__open.length = 0; window.__hot.length = 0;
      window.__keys.length = 0; const t = document.querySelector(".otvx-toast"); if (t) { t.hidden = true; t.textContent = ""; } });
    const load = async (q) => {
      await pg.goto("https://x.com/home" + (q || ""));
      await pg.waitForFunction(() => document.documentElement.classList.contains("otvx-tv") &&
        !!document.querySelector(".otvx-help"), null, { timeout: 8000 });
      await sleep(400);
    };
    const goPost = async (id) => {
      for (let i = 0; i < 16 && (await read()).post !== id; i++) { await pg.keyboard.press("ArrowDown"); await sleep(150); }
      await sleep(800);   // garde de ← et refresh écoulés
      await reset();
      return read();
    };
    // touche CEC hors Entrée (KEY_SELECT -> « Select ») : CDP, événement de confiance
    const cdpKey = async (k) => {
      await cdp.send("Input.dispatchKeyEvent", { type: "rawKeyDown", key: k, code: "", windowsVirtualKeyCode: 0 });
      await cdp.send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code: "", windowsVirtualKeyCode: 0 });
      await sleep(250);
      return read();
    };
    const settle = async () => { await sleep(1700); return read(); };   // > STATE_MS (1500) après l'OK
    const r = {};
    await load("");
    // A1 : → J'aime (vrai <button> imbriqué) ; OK ; → Enregistrer ; OK ; → J'aime (Aimé) ; OK (retrait)
    await goPost("a1");
    r.a1_sel = await key("ArrowRight");
    r.a1_ok = await key("Enter", 400);
    r.a1_sel2 = await key("ArrowRight");
    r.a1_ok2 = await key("Enter", 400);
    r.a1_sel3 = await key("ArrowRight");
    r.a1_ok3 = await key("Enter", 400);
    r.a1_settle = await settle();
    // A2 : J'aime [role=button] non natif : Chromium ne clique pas, la page agit au keyup (jamais OpenTV)
    await key("ArrowLeft", 800);
    await goPost("a2");
    r.a2_sel = await key("ArrowRight");
    r.a2_ok = await key("Enter", 400);
    r.a2_settle = await settle();
    // A3 : cellule recyclée (autre permalien, même nœud) entre → et OK : aucune activation
    await key("ArrowLeft", 800);
    await goPost("a3");
    r.a3_sel = await key("ArrowRight");
    await pg.evaluate(() => window.__recycle("a3"));
    r.a3_ok = await key("Enter", 400);
    // A4 : OK tenu (appui + répétitions + relâché) : une seule activation
    await key("ArrowDown", 800);
    await goPost("a4");
    r.a4_sel = await key("ArrowRight");
    await pg.keyboard.down("Enter"); await pg.keyboard.down("Enter"); await pg.keyboard.down("Enter");
    await pg.keyboard.up("Enter"); await sleep(400);
    r.a4_held = await read();
    r.a4_settle = await settle();
    // A5 : touche « Select » (KEY_SELECT non remappé) sur le bouton choisi : jamais un clic forgé
    await key("ArrowDown", 800);
    await goPost("a5");
    r.a5_sel = await key("ArrowRight");
    r.a5_select = await cdpKey("Select");
    r.a5_accept = await cdpKey("Accept");
    // A6 : le gestionnaire du bouton (après la capture de x.js) déplace le focus vers Enregistrer : le clic natif vise
    // un autre bouton que celui choisi -> veto ; aucune activation, et jamais un « OK Activer » muet
    await key("ArrowDown", 800);
    await goPost("a6");
    r.a6_sel = await key("ArrowRight");
    await pg.evaluate(() => { const a = document.querySelector('[data-otv-id="a6"]');
      const l = a.querySelector('[data-testid="like"]'), b = a.querySelector('[data-testid="bookmark"]');
      l.addEventListener("keydown", function f(e) { if (e.key === "Enter") { l.removeEventListener("keydown", f); b.focus(); } }); });
    r.a6_ok = await key("Enter", 100);
    r.a6_ok2 = await key("Enter", 300);
    // A7 : clic natif reçu, état affiché inchangé (J'aime puis Enregistrer)
    await goPost("a7");
    r.a7_sel = await key("ArrowRight");
    r.a7_ok = await key("Enter", 300);
    r.a7_settle = await settle();
    await key("ArrowRight"); await reset();
    r.a7_ok_bm = await key("Enter", 300);
    r.a7_settle_bm = await settle();
    // A8 : [role=button] qui reçoit l'OK au keyup mais ne change rien
    await goPost("a8");
    r.a8_sel = await key("ArrowRight");
    r.a8_ok = await key("Enter", 300);
    r.a8_settle = await settle();
    // A9 : X remplace le nœud (J'aime -> Aimé) ; A10 : changement tardif (700 ms)
    await goPost("a9");
    r.a9_sel = await key("ArrowRight");
    r.a9_ok = await key("Enter", 300);
    r.a9_settle = await settle();
    await goPost("a10");
    r.a10_sel = await key("ArrowRight");
    r.a10_ok = await key("Enter", 300);
    r.a10_settle = await settle();
    // A11 : cellule recyclée (autre permalien) pendant l'attente : jamais un reproche à X
    await goPost("a11");
    r.a11_sel = await key("ArrowRight");
    r.a11_ok = await key("Enter", 300);
    await pg.evaluate(() => window.__recycle("a11"));
    r.a11_settle = await settle();
    // A12 : double OK rapide (aime puis retire) : le second suivi remplace le premier
    await goPost("a12");
    r.a12_sel = await key("ArrowRight");
    await pg.keyboard.press("Enter"); await sleep(120); await pg.keyboard.press("Enter");
    r.a12_settle = await settle();
    // A13 : ↓ vers le post voisin pendant l'attente : sélection changée, rien reproché
    await goPost("a13");
    r.a13_sel = await key("ArrowRight");
    r.a13_ok = await key("Enter", 300);
    r.a13_down = await key("ArrowDown", 100);
    r.a13_settle = await settle();
    // contrôle négatif ?xpd=1 : la page empêche l'action par défaut d'Entrée dans un post
    await load("?xpd=1");
    await goPost("a1");
    r.x_sel = await key("ArrowRight");
    r.x_ok = await key("Enter", 400);
    r.x_settle = await settle();
    // contrôle négatif ?xkp=1 : la page empêche l'action par défaut du keypress (aucun clic natif)
    await load("?xkp=1");
    await goPost("a1");
    r.k_sel = await key("ArrowRight");
    r.k_ok = await key("Enter", 400);
    r.k_settle = await settle();
    out.r = r;
    out.ok = true;
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((e) => { process.stdout.write(JSON.stringify({ ok: false, error: String(e && e.stack || e) }) + "\n"); process.exit(1); });
