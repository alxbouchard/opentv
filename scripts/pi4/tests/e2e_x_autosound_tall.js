/* Bout en bout (tests seulement, jamais installé) : son automatique (xsound.js) sur une vidéo PORTRAIT plus haute que
   l'écran. Contraste 0.7.28 : dans la colonne élargie, un cadre 9:16 proportionnel à la LARGEUR (hypothèse du banc
   média, « comme X ») mesure ~2450 px pour un écran de 1080 : la part visible de la vidéo ne peut jamais atteindre
   la moitié et le post choisi joue sans son, même en défilant dedans.
   Chromium COMPLET réel, extension telle qu'installée (ou témoin), page x.com SYNTHÉTIQUE et ANONYME servie par
   Playwright (aucun réseau, aucun compte). Vidéos locales avec VRAIE piste audio (AAC 440 Hz), lancées MUETTES par la
   fixture (rôle de X), jamais par l'extension ; politique de lecture PAR DÉFAUT. Son rendu mesuré par AnalyserNode.
   États lus par CDP Runtime.evaluate SANS geste ; touches = clavier réel de Playwright.
   Posts : a (court, 16:9), p (portrait pleine largeur, texte court), q (portrait, texte LONG : à la sélection la
   vidéo couvre moins de la moitié de l'écran), z (fin, sans vidéo).
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, ext_id, label, video_dir}. Sortie : une ligne JSON. */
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
  ".media.wide{width:100%}" +
  ".ctl{position:absolute;left:0;right:0;bottom:0;flex-direction:row;height:44px;padding:0 10px}" +
  ".ctl button{background:#0008;border:0;color:#fff;height:32px;min-width:32px;margin-right:8px}</style>";
const ICON = "<svg viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"9\"/></svg>";
const VID = "https://video.twimg.com/otv/sound.mp4";
function bar() {
  return `<div role="group" class="bar">` + ["like", "bookmark"].map((t) => `<div><button data-testid="${t}" type="button" ` +
    `aria-label="${t}">${ICON}</button></div>`).join("") + "</div>";
}
// lecteur façon X : videoPlayer > espaceur d'aspect (proportionnel à la largeur) > videoComponent > video MUETTE
function video(vid, wide, pad) {
  return `<div class="media${wide ? " wide" : ""}" id="m-${vid}"><div data-testid="videoPlayer"><div style="padding-bottom:${pad}"></div>` +
    `<div data-testid="videoComponent" style="position:absolute;top:0;left:0;right:0;bottom:0">` +
    `<video id="v-${vid}" data-otv-vid="${vid}" preload="auto" playsinline muted crossorigin="anonymous" src="${VID}" loop ` +
    `style="width:100%;height:100%;object-fit:contain;background:#000"></video></div>` +
    `<div role="group" aria-label="Commandes vidéo" class="ctl"><button type="button" aria-label="Lire">▶</button>` +
    `<button type="button" aria-label="Activer le son" data-xmute="1">♪</button></div></div></div>`;
}
function post(id, n, text, extra) {
  return `<div data-testid="cellInnerDiv"><div><article data-testid="tweet" tabindex="0" role="article" data-otv-id="${id}">` +
    `<div class="cnt"><div data-testid="User-Name" class="row"><span>u${id}</span>&nbsp;<a href="/u${id}"><span>@u${id}</span></a>` +
    `&nbsp;<a href="/u${id}/status/${n}"><time datetime="2026-11-05T10:00:00Z">2 h</time></a></div>` +
    `<div data-testid="tweetText">${text}</div>${extra || ""}${bar()}</div></article></div></div>`;
}
const PORTRAIT = "177.78%";
const POSTS = [
  post("a", 1, "Post court : vidéo 16:9 qui joue déjà.", video("a", false, "56.25%")),
  post("p", 2, "Vidéo verticale qui joue déjà.", video("p", true, PORTRAIT)),
  post("q", 3, "Long texte avant une vidéo verticale. ".repeat(30), video("q", true, PORTRAIT)),
  post("z", 99, "Fin du fil.", "")
].join("");
const SCRIPT = `<script>(function(){window.__vol=[];window.__seq=0;
document.addEventListener("volumechange",function(e){var v=e.target;window.__vol.push({id:v.getAttribute("data-otv-vid"),
muted:v.muted,paused:v.paused,n:++window.__seq});},true);
window.addEventListener("keydown",function(e){if(window.__ac&&window.__ac.state!=="running"){window.__ac.resume();}},true);
window.__an={};window.__ac=new AudioContext();
function wire(v){var s=window.__ac.createMediaElementSource(v),an=window.__ac.createAnalyser();an.fftSize=2048;s.connect(an);
an.connect(window.__ac.destination);window.__an[v.getAttribute("data-otv-vid")]=an;}
Array.prototype.forEach.call(document.querySelectorAll("video"),function(v){wire(v);
v.play().catch(function(e){v.setAttribute("data-xauto-err",String(e&&e.name));});});
window.__rms=function(id){var an=window.__an[id];if(!an){return 0;}var b=new Float32Array(an.fftSize);an.getFloatTimeDomainData(b);
var s=0;for(var i=0;i<b.length;i++){s+=b[i]*b[i];}return Math.sqrt(s/b.length);};
})();</script>`;
const PAGE = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Accueil / X</title>${STYLE}</head><body>` +
  `<div id="react-root"><div class="row"><main role="main"><div data-testid="primaryColumn"><section role="region">` +
  `<div>${POSTS}</div></section></div></main></div></div>${SCRIPT}</body></html>`;

(async () => {
  const out = { label: cfg.label, steps: [] };
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvxastall"));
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
    const ev = async (expr) => {
      const r = await cdp.send("Runtime.evaluate", { expression: "(" + expr + ")", returnByValue: true, userGesture: false });
      if (r.exceptionDetails) { throw new Error("eval : " + JSON.stringify(r.exceptionDetails).slice(0, 400)); }
      return r.result.value;
    };
    const until = async (expr, what, ms) => {
      const end = Date.now() + (ms || 8000);
      for (;;) { if (await ev(expr)) { return; } if (Date.now() > end) { throw new Error("délai : " + what); } await sleep(50); }
    };
    // état + part de l'ÉCRAN couverte par chaque vidéo (hauteur visible / hauteur de l'écran)
    const ST = `(() => { const f = document.querySelector("article.otvx-focus"); const vids = {}; let aud = 0;
      for (const v of document.querySelectorAll("video")) { const id = v.getAttribute("data-otv-vid"); const r = v.getBoundingClientRect();
        const h = Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
        vids[id] = { muted: v.muted, paused: v.paused, height: Math.round(r.height), screen: Math.round(1000 * h / innerHeight) / 1000,
          err: v.getAttribute("data-xauto-err") };
        if (!v.muted && !v.paused) { aud++; } }
      return { post: f ? f.getAttribute("data-otv-id") : null, activated: navigator.userActivation.hasBeenActive,
        vids: vids, audible: aud, nvol: window.__vol.length }; })()`;
    const rms = async (ms) => {   // RMS maximal par vidéo sur une fenêtre bornée
      const m = {};
      for (let t = 0; t < ms; t += 60) {
        const r = await ev(`Object.fromEntries(Object.keys(window.__an).map((k) => [k, window.__rms(k)]))`);
        for (const k in r) { m[k] = Math.max(m[k] || 0, Math.round(r[k] * 10000) / 10000); }
        await sleep(60);
      }
      return m;
    };
    let maxAudible = 0;
    const watch = async (ms) => { const end = Date.now() + ms;
      while (Date.now() < end) { maxAudible = Math.max(maxAudible, (await ev(ST)).audible); await sleep(20); } };

    await page.goto("https://x.com/home");
    await until(`document.documentElement.classList.contains("otvx-tv") && !!document.querySelector(".otvx-help")`, "fil TV");
    await until(`Array.from(document.querySelectorAll("video")).every((v) => v.readyState >= 2 && !v.paused && v.currentTime > 0.2)`,
      "vidéos lancées (muettes) par la fixture", 15000);
    await sleep(800);
    out.initial = await ev(ST);
    // ↓ répété jusqu'au dernier post (borné) : chaque étape = état après stabilisation + RMS mesuré
    for (let i = 0; i < 14; i++) {
      await page.keyboard.press("ArrowDown");
      await watch(700);
      const s = await ev(ST);
      s.rms = await rms(480);
      out.steps.push(s);
      if (s.post === "z") { break; }
    }
    out.max_audible = maxAudible;
    out.vol = await ev(`window.__vol.slice()`);
    process.stdout.write(JSON.stringify(out) + "\n");
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
