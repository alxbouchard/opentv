/* Bout en bout du SON des vidéos X à la TV (tests seulement, jamais installé) : Chromium COMPLET réel, extension telle
   qu'installée (ou x.js d'un commit témoin), pages x.com SYNTHÉTIQUES et ANONYMES servies par Playwright (aucun
   réseau, aucun compte). Vidéo locale avec une VRAIE piste audio (H.264 + AAC 440 Hz, 4 s, première image bleue).
   Politique de lecture automatique PAR DÉFAUT de Chromium (aucun drapeau) : la page simule seulement ce que fait X —
   vidéos MUETTES au départ, lecture automatique muette de a1 (lancée par la FIXTURE, jamais par l'extension) et
   bouton son/muet NATIF du lecteur (aria-label « Activer le son » / « Couper le son ») dont le clic, comme chez X,
   bascule le son et le libellé (a8 : X REMPLACE le nœud ; a9 : aucun bouton -> repli « muted »). Le son réellement rendu
   est mesuré par un AnalyserNode (MediaElementSource) de la fixture : RMS du signal APRÈS le « muted » de l'élément.
   Touches : clavier réel de Playwright (événements de confiance) ; aucune touche synthétique ne doit agir.
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, ext_id, label, shots, video_dir}. Sortie : une ligne JSON. */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function decodePng(buf) {   // PNG 8 bits RVB/RVBA non entrelacé (captures de Chromium) -> px(x, y)
  const zlib = require("zlib");
  let pos = 8, w = 0, h = 0, ct = 0;
  const idat = [];
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos), type = buf.toString("ascii", pos + 4, pos + 8), data = buf.subarray(pos + 8, pos + 8 + len);
    if (type === "IHDR") { w = data.readUInt32BE(0); h = data.readUInt32BE(4); ct = data[9]; }
    else if (type === "IDAT") { idat.push(data); }
    pos += 12 + len;
  }
  const bpp = ct === 6 ? 4 : 3, stride = w * bpp, raw = zlib.inflateSync(Buffer.concat(idat)), px = Buffer.alloc(h * stride);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], src = y * (stride + 1) + 1, row = y * stride;
    for (let i = 0; i < stride; i++) {
      const a = i >= bpp ? px[row + i - bpp] : 0, b = y ? px[row - stride + i] : 0, c = i >= bpp && y ? px[row - stride + i - bpp] : 0;
      let v = raw[src + i];
      if (f === 1) { v += a; } else if (f === 2) { v += b; } else if (f === 3) { v += (a + b) >> 1; }
      else if (f === 4) { const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c; }
      px[row + i] = v & 255;
    }
  }
  return { px: (x, y) => { const o = y * stride + x * bpp; return [px[o], px[o + 1], px[o + 2]]; } };
}

const STYLE = "<style>html,body{margin:0;background:#000;color:#e7e9ea;font:15px/1.3 system-ui,sans-serif}" +
  ":where(#react-root) div,section,main{display:flex;flex-direction:column;flex-shrink:0;min-width:0;min-height:0;" +
  "position:relative;box-sizing:border-box;align-items:stretch}.row{flex-direction:row}" +
  "main[role=main]{flex-grow:1;align-items:flex-start}[data-testid=primaryColumn]{max-width:600px;width:100%}" +
  "article{display:flex;flex-direction:column;padding:12px 16px;border-bottom:1px solid #2f3336}" +
  "[data-testid=tweetText]{display:block}" +
  "[role=group].bar{flex-direction:row;justify-content:space-between;max-width:425px;margin-top:12px}" +
  ".bar button{background:none;border:0;color:#71767b;height:34px;padding:0 8px}.bar svg{width:19px;height:19px;fill:currentColor}" +
  ".media{margin-top:12px;border-radius:16px;overflow:hidden;border:1px solid #2f3336}" +
  ".ctl{position:absolute;left:0;right:0;bottom:0;flex-direction:row;height:44px;padding:0 10px}" +
  ".ctl button{background:#0008;border:0;color:#fff;height:32px;min-width:32px;margin-right:8px}" +
  ".quote{margin-top:12px;border:1px solid #2f3336;border-radius:16px;padding:8px}</style>";
const ICON = "<svg viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"9\"/></svg>";
const VID = "https://video.twimg.com/otv/sound.mp4";
function bar(id, kinds) {
  return `<div role="group" class="bar" id="bar-${id}">` + kinds.map((t) => `<div><button data-testid="${t}" type="button" ` +
    `aria-label="${t}" data-otv-btn="${id}-${t}">${ICON}</button></div>`).join("") + "</div>";
}
// lecteur façon X : videoPlayer > videoComponent > video (muette, comme X), et ses propres commandes natives
function video(vid, o) {
  o = o || {};
  const mute = o.nomute ? "" : `<button type="button" aria-label="Activer le son" data-xmute="1" ` +
    `${o.xreplace ? 'data-xreplace="1" ' : ""}data-otv-btn="${vid}-mute">♪</button>`;
  return `<div class="media"><div data-testid="videoPlayer"><div style="padding-bottom:56.25%"></div>` +
    `<div data-testid="videoComponent" style="position:absolute;top:0;left:0;right:0;bottom:0">` +
    `<video id="v-${vid}" data-otv-vid="${vid}" preload="auto" playsinline muted crossorigin="anonymous" src="${VID}" ` +
    `${o.xauto ? 'data-xauto="1" loop ' : ""}style="width:100%;height:100%;object-fit:contain;background:#000"></video></div>` +
    `<div role="group" aria-label="Commandes vidéo" class="ctl"><button type="button" aria-label="Lire">▶</button>` +
    `${mute}</div></div></div>`;
}
function head(handle, n, id) {
  return `<div data-testid="User-Name" class="row"><span>${handle}</span>&nbsp;<a href="/${handle}"><span>@${handle}</span></a>` +
    `&nbsp;<a href="/${handle}/status/${n}" id="time-${id}"><time datetime="2026-11-05T10:00:00Z">2 h</time></a></div>`;
}
function post(id, n, text, extra, kinds) {
  return `<div data-testid="cellInnerDiv"><div><article data-testid="tweet" tabindex="0" role="article" data-otv-id="${id}">` +
    `<div class="cnt">${head("u" + id, n, id)}<div data-testid="tweetText" id="text-${id}">${text}</div>${extra || ""}` +
    `${kinds ? bar(id, kinds) : ""}</div></article></div></div>`;
}
// post cité façon X : carte role=link SANS article imbriqué (auteur propre) ; et variante article imbriqué
const QCARD = `<div class="quote" role="link" tabindex="0">${head("cite", 30, "q3")}<div data-testid="tweetText">Cité.</div>` +
  `${video("q3")}</div>`;
const QART = `<div class="quote" role="link" tabindex="0"><article data-testid="tweet" data-otv-id="q4" tabindex="-1">` +
  `<div class="cnt">${head("cite4", 40, "q4")}<div data-testid="tweetText">Cité (article).</div>${video("q4")}</div></article></div>`;
const POSTS = [
  post("a1", 1, "Vidéo avec son, lancée MUETTE par X (lecture auto simulée).", video("a1", { xauto: true }), ["like", "bookmark"]),
  post("a2", 2, "Vidéo avec son, en pause (jamais lancée).", video("a2"), ["like"]),
  post("a3", 3, "Je cite une vidéo (carte).", QCARD, ["like", "bookmark"]),
  post("a4", 4, "Je cite une vidéo (article).", QART, ["like", "bookmark"]),
  post("a5", 5, "Deux vidéos propres.", video("a5x") + video("a5y"), ["like", "bookmark"]),
  post("a6", 6, "Vidéo seule, sans J'aime ni Enregistrer (recyclée ensuite).", video("a6")),
  post("a7", 7, "Vidéo : post recyclé au moment du OK.", video("a7"), ["like"]),
  post("a8", 8, "Vidéo : X remplace son bouton son au clic.", video("a8", { xreplace: true }), ["like"]),
  post("a9", 9, "Vidéo SANS bouton son natif (repli).", video("a9", { nomute: true }), ["like"])
].join("");
const SCRIPT = `<script>(function(){window.__acts=[];window.__vol={};window.__kf=[];
document.addEventListener("click",function(e){var m=e.target.closest&&e.target.closest("[data-xmute]");if(m){
var v=m.closest('[data-testid="videoPlayer"]').querySelector("video");v.muted=!v.muted;
window.__acts.push({post:m.closest("article").getAttribute("data-otv-id"),action:"xmute:"+v.getAttribute("data-otv-vid"),trusted:e.isTrusted});
var l=v.muted?"Activer le son":"Couper le son";if(m.getAttribute("data-xreplace")){var c=m.cloneNode(true);c.setAttribute("aria-label",l);m.replaceWith(c);}
else{m.setAttribute("aria-label",l);}return;}
var b=e.target.closest&&e.target.closest("[data-testid]");if(!b){return;}
var t=b.getAttribute("data-testid");if(["like","unlike","bookmark","removeBookmark"].indexOf(t)<0){return;}
window.__acts.push({post:b.closest("article").getAttribute("data-otv-id"),action:t,trusted:e.isTrusted});
b.setAttribute("data-testid",{like:"unlike",unlike:"like",bookmark:"removeBookmark",removeBookmark:"bookmark"}[t]);},false);
document.addEventListener("volumechange",function(e){var v=e.target,id=v.getAttribute("data-otv-vid");
(window.__vol[id]=window.__vol[id]||[]).push(v.muted);},true);
window.addEventListener("keydown",function(e){window.__kf.push(e.key+":"+e.isTrusted);
if(e.key==="Enter"&&window.__atOK){var f=window.__atOK;window.__atOK=null;f();}
if(window.__ac&&window.__ac.state!=="running"){window.__ac.resume();}},true);
window.__recycle=function(id){var a=document.querySelector('[data-otv-id="'+id+'"]');
a.querySelector("#time-"+id).setAttribute("href","/zoe/status/9"+id.slice(1));
a.querySelector("#text-"+id).textContent="Autre post (DOM réutilisé par X).";};
window.__swap=function(id){var v=document.getElementById("v-"+id),c=v.cloneNode(true);c.id="v-"+id+"b";
c.setAttribute("data-otv-vid",id+"b");v.replaceWith(c);};
window.__an={};var AC=window.AudioContext;window.__ac=new AC();
Array.prototype.forEach.call(document.querySelectorAll("video"),function(v){
var src=window.__ac.createMediaElementSource(v),an=window.__ac.createAnalyser();an.fftSize=2048;src.connect(an);
an.connect(window.__ac.destination);window.__an[v.getAttribute("data-otv-vid")]=an;});
window.__rms=function(id){var an=window.__an[id],b=new Float32Array(an.fftSize);an.getFloatTimeDomainData(b);
var s=0;for(var i=0;i<b.length;i++){s+=b[i]*b[i];}return Math.sqrt(s/b.length);};
Array.prototype.forEach.call(document.querySelectorAll("video[data-xauto]"),function(v){
v.play().catch(function(e){v.setAttribute("data-xauto-err",String(e&&e.name));});});
})();</script>`;
const PAGE = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Accueil / X</title>${STYLE}</head><body>` +
  `<div id="react-root"><div class="row"><main role="main"><div data-testid="primaryColumn"><section role="region">` +
  `<div>${POSTS}</div></section></div></main></div></div>${SCRIPT}</body></html>`;
const STATUS = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Post / X</title>${STYLE}</head><body>` +
  `<div id="react-root"><main role="main"><div data-testid="primaryColumn">${post("s1", 1, "Vue du post.", "", ["like"])}` +
  `</div></main></div></body></html>`;

(async () => {
  const out = { label: cfg.label };
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvxsound"));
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
      contentType: "text/html; charset=utf-8", body: /\/status\//.test(new URL(route.request().url()).pathname) ? STATUS : PAGE }));
    await ctx.route(/^https?:\/\/(?!(x|twitter)\.com\/|video\.twimg\.com\/otv\/)/, (route) => route.abort());
    const page = ctx.pages()[0] || await ctx.newPage();
    // Lectures et préparations du banc SANS geste (CDP, userGesture:false) : page.evaluate/waitForFunction de Playwright
    // donnent une activation utilisateur à la page, ce qui fausserait la politique de lecture automatique (xsound.js)
    const cdp = await ctx.newCDPSession(page);
    const pe = async (fn, arg) => {
      const r = await cdp.send("Runtime.evaluate", { expression: "(" + fn.toString() + ")(" +
        (arg === undefined ? "" : JSON.stringify(arg)) + ")", returnByValue: true, userGesture: false });
      if (r.exceptionDetails) { throw new Error("eval : " + JSON.stringify(r.exceptionDetails).slice(0, 400)); }
      return r.result.value;
    };
    const until = async (fn, what, ms, arg) => {
      const end = Date.now() + (ms || 8000);
      for (;;) { if (await pe(fn, arg)) { return; } if (Date.now() > end) { throw new Error(what + " — délai dépassé"); } await sleep(50); }
    };

    await page.goto("https://x.com/home");
    await until(() => document.documentElement.classList.contains("otvx-tv") && !!document.querySelector(".otvx-help"), "fil TV");
    await until(() => Array.from(document.querySelectorAll("video")).every((v) => v.readyState >= 2 || v.error), "vidéos prêtes", 15000);
    await until(() => { const v = document.getElementById("v-a1"); return !v.paused && v.currentTime > 0.2; },
      "lecture auto MUETTE de X (fixture) non démarrée", 8000);

    const st = () => pe(() => {
      const ae = document.activeElement, f = document.querySelector("article.otvx-focus");
      const act = document.querySelector("[data-otvx-act]"), snd = document.querySelector("[data-otvx-snd]");
      const help = document.querySelector(".otvx-help"), toast = document.querySelector(".otvx-toast");
      const vids = {};
      for (const v of document.querySelectorAll("video")) {
        vids[v.getAttribute("data-otv-vid")] = { muted: v.muted, paused: v.paused, t: Math.round(v.currentTime * 100) / 100,
          volume: v.volume, ev: (window.__vol[v.getAttribute("data-otv-vid")] || []).length };
      }
      let ring = null;
      const rg = snd || act;
      if (rg) { const c = getComputedStyle(rg); ring = c.outlineStyle + " " + c.outlineWidth + " " + c.outlineColor; }
      return { post: f ? f.getAttribute("data-otv-id") : null, act: act ? act.getAttribute("data-otv-btn") : null,
               act_is_active: !!act && act === ae, act_label: act ? act.getAttribute("aria-label") : null,
               act_new_node: !!act && act.__orig === undefined, snd: snd ? snd.getAttribute("data-otv-vid") : null,
               snd_count: document.querySelectorAll("[data-otvx-snd]").length, ring: ring,
               acting: !!(f && f.hasAttribute("data-otvx-acting")),
               active: ae && (ae.getAttribute("data-otv-btn") || ae.tagName), help: help ? help.textContent : "",
               toast: toast && !toast.hidden ? toast.textContent : "", acts: window.__acts.slice(), url: location.pathname,
               vids: vids, ac: window.__ac.state };
    });
    const rms = async (id, ms) => {   // RMS maximal du signal rendu (après « muted ») sur une fenêtre bornée
      let m = 0;
      for (let t = 0; t < (ms || 600); t += 60) { m = Math.max(m, await pe((i) => window.__rms(i), id)); await sleep(60); }
      return Math.round(m * 10000) / 10000;
    };
    const clearToast = () => pe(() => { const t = document.querySelector(".otvx-toast"); if (t) { t.hidden = true; t.textContent = ""; } });
    const key = async (k, ms) => { await page.keyboard.press(k); await sleep(ms || 150); return st(); };
    const goPost = async (id) => {
      for (let i = 0; i < 14 && (await st()).post !== id; i++) { await page.keyboard.press("ArrowDown"); await sleep(150); }
      await sleep(800);   // garde de ← et refresh écoulés
      await clearToast();
      return st();
    };
    const shot = async (name) => cfg.shots ? (await page.screenshot({ path: path.join(cfg.shots, name) }), path.join(cfg.shots, name)) : null;
    const s = {};
    s.initial = await st();
    s.rms_initial = await rms("a1");
    // A. a1 : ↓, → J'aime, → Enregistrer, → VRAI bouton son du lecteur X (focus natif seul : aucun son)
    s.sel_a1 = await key("ArrowDown", 300);
    s.r1 = await key("ArrowRight");
    s.r2 = await key("ArrowRight");
    s.r3 = await key("ArrowRight", 300);
    s.rms_before = await rms("a1");
    s.shot_selected = await shot("x-sound-selected-" + cfg.label + ".png");
    // B. touches SYNTHÉTIQUES de la page : rien
    await pe(() => { for (const k of ["Enter", "ArrowRight", "ArrowLeft"]) {
      (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })); } });
    await sleep(300);
    s.synthetic = await st();
    // C. OK réel : activation NATIVE du bouton de X (clic de confiance) -> son de a1 seulement ; lecture continue
    s.ok1 = await key("Enter", 400);
    s.rms_after = await rms("a1", 900);
    s.shot_unmuted = await shot("x-sound-unmuted-" + cfg.label + ".png");
    // D. OK tenu : une activation par appui (re-coupe) ; E. OK : son de nouveau
    await page.keyboard.down("Enter"); await page.keyboard.down("Enter"); await page.keyboard.down("Enter");
    await page.keyboard.up("Enter"); await sleep(400);
    s.ok_held = await st();
    s.rms_held = await rms("a1", 400);
    s.ok2 = await key("Enter", 400);
    // F. → depuis le bouton son : J'aime ; → → : de nouveau le bouton son
    s.right_back = await key("ArrowRight");
    s.right_cycle = [(await key("ArrowRight")).act, (await key("ArrowRight")).act];
    // G. ← : retour au post SANS partage ; ← immédiat absorbé
    await clearToast();
    s.left_exit = await key("ArrowLeft", 60);
    s.left_quick = await key("ArrowLeft", 400);
    // H. a2 en pause : → J'aime, → son, OK : son activé, la vidéo RESTE en pause
    s.sel_a2 = await goPost("a2");
    s.a2_seq = [(await key("ArrowRight")).act, (await key("ArrowRight")).act];
    s.a2_ok = await key("Enter", 400);
    await key("ArrowLeft", 800);
    // I. a3 (carte citée) / a4 (article cité) / a5 (deux vidéos) : jamais de son
    for (const id of ["a3", "a4", "a5"]) {
      s["sel_" + id] = await goPost(id);
      const seq = [];
      for (let i = 0; i < 3; i++) { const r = await key("ArrowRight"); seq.push(r.act || (r.snd ? "snd:" + r.snd : null)); }
      s[id + "_seq"] = seq;
      await key("ArrowLeft", 800);
    }
    // J. a6 sans J'aime : → va droit au bouton son ; X RECYCLE le post sur place ; refresh : mode quitté ; OK, OK : rien
    s.sel_a6 = await goPost("a6");
    s.a6_right = await key("ArrowRight", 200);
    await clearToast();
    await pe(() => window.__recycle("a6"));
    await sleep(700);
    s.a6_refresh = await st();
    s.a6_ok1 = await key("Enter", 300);
    s.a6_ok2 = await key("Enter", 300);
    // K. a7 : post recyclé À LA CAPTURE de l'OK (avant x.js) : aucune activation
    s.sel_a7 = await goPost("a7");
    s.a7_seq = [(await key("ArrowRight")).act, (await key("ArrowRight")).act];
    await clearToast();
    await pe(() => { window.__atOK = () => window.__recycle("a7"); });
    s.a7_ok1 = await key("Enter", 300);
    s.a7_ok2 = await key("Enter", 300);
    // L. a8 : X REMPLACE le bouton son au clic : focus remis au nouveau nœud du même genre ; OK re-coupe
    s.sel_a8 = await goPost("a8");
    s.a8_seq = [(await key("ArrowRight")).act, (await key("ArrowRight")).act];
    await pe(() => { document.activeElement.__orig = 1; });
    s.a8_ok1 = await key("Enter", 700);
    s.a8_ok2 = await key("Enter", 700);
    await key("ArrowLeft", 800);
    // M'. a9 SANS bouton son natif : repli « Son » (muted) ; OK, OK tenu, OK, puis post recyclé à la capture : rien
    s.sel_a9 = await goPost("a9");
    s.a9_seq = [(await key("ArrowRight")).act, (await key("ArrowRight")).snd];
    s.a9_ok1 = await key("Enter", 300);
    await page.keyboard.down("Enter"); await page.keyboard.down("Enter"); await page.keyboard.down("Enter");
    await page.keyboard.up("Enter"); await sleep(300);
    s.a9_held = await st();
    s.a9_ok2 = await key("Enter", 300);
    await clearToast();
    await pe(() => { window.__atOK = () => window.__recycle("a9"); });
    s.a9_stale = await key("Enter", 300);
    await key("ArrowUp", 200);
    // M. J'aime de a1 toujours natif (une activation), son de a1 inchangé ; OK sur le post l'ouvre toujours
    await pe(() => window.scrollTo(0, 0)); await sleep(200);
    for (let i = 0; i < 12 && (await st()).post !== "a1"; i++) { await page.keyboard.press("ArrowUp"); await sleep(150); }
    await sleep(800);
    s.like_sel = await key("ArrowRight");
    s.like_ok = await key("Enter", 300);
    await key("ArrowLeft", 800);
    s.final = await st();
    await page.keyboard.press("Enter");
    // résultat lu (jamais rattrapé) : l'assertion côté Python distingue « resté sur le fil » d'une autre page
    s.open = { reached: await page.waitForURL("**/ua1/status/1", { timeout: 8000 }).then(() => true, () => false),
               url: new URL(page.url()).pathname };
    out.s = s;
    process.stdout.write(JSON.stringify(out) + "\n");
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
