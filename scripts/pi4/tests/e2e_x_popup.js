/* Message PROPRE de X (role=status / role=alert, en bas au centre) contre le bandeau d'aide OpenTV (tests seulement,
   jamais installé). Chromium COMPLET réel, extension chargée telle quelle, pages x.com SYNTHÉTIQUES et ANONYMES
   servies par Playwright (aucun réseau, aucun compte, aucune API). Rien n'est lu d'un vrai X.

   HYPOTHÈSE non mesurée sur le vrai X : après un J'aime, X peut afficher son propre message (pastille fixe en bas au
   centre, role=status ou role=alert, posée dans #layers). La fixture le pose 150 ms après l'onPress natif, le retire
   après 4 s. Couleur MARQUEUR rgb(0,200,120) (pas celle de X) pour compter, sur une VRAIE capture d'écran décodée,
   la part de la pastille réellement visible. elementFromPoint est aussi relevé, mais le bandeau a pointer-events:none :
   le test de point l'ignore et ne peut PAS prouver la visibilité ; seuls les pixels le peuvent.
   Variantes ?pop= : none (contrôle négatif : aucun message), status (bas, b=0), alert (bas, b=24), anim (glisse depuis
   le bas par style en ligne), css (animation CSS seule, posée HORS écran puis glissée sans aucune mutation DOM), noop (alert + état affiché inchangé : message OpenTV « J’aime non confirmé » en haut),
   top (alert en haut : loin du bandeau), above (alert au-dessus du bandeau, b=120), sr (role=alert 1×1 masqué,
   permanent, DANS la bande : jamais une raison d'effacer l'aide).
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, ext_id, label}. Sortie : une ligne JSON. */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const zlib = require("zlib");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const MARK = [0, 200, 120];
const YEL = [255, 212, 0];        // <b> du bandeau d'aide (#ffd400)

const STYLE = "<style>html,body{margin:0;background:#000;color:#e7e9ea;font:15px/1.3 system-ui,sans-serif}" +
  ":where(#react-root) div,section,main{display:flex;flex-direction:column;flex-shrink:0;min-width:0;position:relative;" +
  "box-sizing:border-box}main{align-items:center}[data-testid=primaryColumn]{width:600px}" +
  "article{display:flex;flex-direction:column;padding:12px 16px;border-bottom:1px solid #2f3336;min-height:260px}" +
  "[data-testid=tweetText]{display:block}.row{flex-direction:row}" +
  "[role=group]{flex-direction:row;justify-content:space-between;max-width:425px;margin-top:12px}" +
  "[role=group] button{background:none;border:0;color:#71767b;height:34px;padding:0 8px}" +
  ":where(#layers) .pl{position:fixed;left:0;right:0;display:flex;flex-direction:column;align-items:center;" +
  "pointer-events:none;z-index:1}" +
  ":where(#layers) .pop{background:rgb(0,200,120);color:#fff;border-radius:4px;padding:12px 16px;width:440px;" +
  "height:52px;box-sizing:border-box;font:15px/28px system-ui,sans-serif;text-align:center;pointer-events:auto}" +
  ":where(#layers) .pop.css{animation:otvslide 300ms ease-out 200ms both}" +
  "@keyframes otvslide{from{transform:translateY(140px)}to{transform:none}}" +
  ".sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}</style>";
function post(id, n) {
  return `<div data-testid="cellInnerDiv"><article role="article" tabindex="0" data-testid="tweet" data-otv-id="${id}">` +
    `<div data-testid="User-Name" class="row"><span>Auteur ${id}</span>&nbsp;<a href="/u${id}" role="link">@u${id}</a>` +
    `&nbsp;<a href="/u${id}/status/${n}" role="link"><time datetime="2026-11-05T10:00:00Z">2 h</time></a></div>` +
    `<div data-testid="tweetText" lang="fr">Post ${id} synthétique.</div><div role="group" aria-label="actions">` +
    `<button type="button" role="button" data-x-press="" data-testid="like" aria-label="J'aime">♥</button>` +
    `<button type="button" role="button" data-x-press="" data-testid="bookmark" aria-label="Enregistrer">⚑</button>` +
    `</div></article></div>`;
}
const POSTS = [post("p1", 301), post("p2", 302), post("p3", 303)].join("");
const SCRIPT = `<script>(function(){
window.__acts=[];var q=new URLSearchParams(location.search),POP=q.get("pop")||"none";
var NEXT={like:"unlike",unlike:"like",bookmark:"removeBookmark",removeBookmark:"bookmark"};
var layers=document.getElementById("layers");
if(POP==="sr"){var s=document.createElement("div");s.className="sr";s.setAttribute("role","alert");s.textContent="fixture";
var w=document.createElement("div");w.className="pl";w.style.bottom="30px";w.appendChild(s);layers.appendChild(w);}
function show(){if(POP==="none"||POP==="sr"){return;}var w=document.createElement("div");w.className="pl";
var p=document.createElement("div");p.className="pop";p.setAttribute("data-testid","toast");
p.setAttribute("role",POP==="status"?"status":"alert");if(POP==="css"){p.classList.add("css");}p.textContent="Fixture : message de la page";
if(POP==="top"){w.style.top="40px";}else{w.style.bottom=(POP==="status"?0:POP==="above"?120:24)+"px";}
w.appendChild(p);layers.appendChild(w);
if(POP==="anim"){var k=0;p.style.transform="translateY(120px)";var t=setInterval(function(){k++;
p.style.transform="translateY("+Math.max(0,120-k*20)+"px)";if(k>=6){clearInterval(t);}},50);}
setTimeout(function(){w.remove();},4000);}
document.getElementById("react-root").addEventListener("click",function(e){var el=e.target.closest&&e.target.closest("[data-x-press]");
if(!el){return;}e.stopPropagation();var a=el.closest("article"),t=el.getAttribute("data-testid");
window.__acts.push({post:a.getAttribute("data-otv-id"),action:t,trusted:e.isTrusted,detail:e.detail});
if(POP!=="noop"){el.setAttribute("data-testid",NEXT[t]);}setTimeout(show,150);},false);
document.getElementById("react-root").addEventListener("keydown",function(e){if(e.target.closest&&e.target.closest("[data-x-press]")&&
e.key==="Enter"){e.stopPropagation();}},false);
})();</script>`;
function page() {
  return `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Accueil / X</title>${STYLE}</head><body>` +
    `<div id="react-root"><div id="app"><main role="main"><div data-testid="primaryColumn"><section role="region">` +
    `<div aria-label="Fil d'actualités"><div>${POSTS}</div></div></section></div></main></div></div>` +
    `<div id="layers"></div>${SCRIPT}</body></html>`;
}

// ---- PNG (capture Chromium : 8 bits, RGB ou RGBA, non entrelacé) -> pixels
function decodePng(buf) {
  let p = 8, w = 0, h = 0, ct = 0;
  const idat = [];
  while (p < buf.length) {
    const len = buf.readUInt32BE(p), type = buf.toString("ascii", p + 4, p + 8), d = buf.subarray(p + 8, p + 8 + len);
    if (type === "IHDR") {
      w = d.readUInt32BE(0); h = d.readUInt32BE(4); ct = d[9];
      if (d[8] !== 8 || d[12] !== 0 || (ct !== 2 && ct !== 6)) { throw new Error("PNG non géré"); }
    } else if (type === "IDAT") { idat.push(d); } else if (type === "IEND") { break; }
    p += 12 + len;
  }
  const bpp = ct === 6 ? 4 : 3, stride = w * bpp, raw = zlib.inflateSync(Buffer.concat(idat)), out = Buffer.alloc(h * stride);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], src = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let x = 0; x < stride; x++) {
      const a = x >= bpp ? out[y * stride + x - bpp] : 0, b = y ? out[(y - 1) * stride + x] : 0;
      const c = x >= bpp && y ? out[(y - 1) * stride + x - bpp] : 0;
      let v = src[x];
      if (f === 1) { v += a; } else if (f === 2) { v += b; } else if (f === 3) { v += (a + b) >> 1; } else if (f === 4) {
        const pp = a + b - c, pa = Math.abs(pp - a), pb = Math.abs(pp - b), pc = Math.abs(pp - c);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
      }
      out[y * stride + x] = v & 255;
    }
  }
  return { w, h, bpp, px: out };
}
function count(img, rect, rgb, tol) {   // pixels de couleur rgb (±tol) dans rect (coordonnées viewport, entières)
  let n = 0, tot = 0;
  const x0 = Math.max(0, Math.round(rect.left)), x1 = Math.min(img.w, Math.round(rect.right));
  const y0 = Math.max(0, Math.round(rect.top)), y1 = Math.min(img.h, Math.round(rect.bottom));
  for (let y = y0; y < y1; y++) {
    for (let x = x0; x < x1; x++) {
      const i = (y * img.w + x) * img.bpp;
      tot++;
      if (Math.abs(img.px[i] - rgb[0]) <= tol && Math.abs(img.px[i + 1] - rgb[1]) <= tol &&
          Math.abs(img.px[i + 2] - rgb[2]) <= tol) { n++; }
    }
  }
  return { n, tot };
}

(async () => {
  const out = { label: cfg.label };
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvxpop"));
  const ctx = await pw.chromium.launchPersistentContext(prof, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 }, colorScheme: "dark",
    deviceScaleFactor: 1, ignoreDefaultArgs: ["--disable-extensions"],
    args: ["--disable-extensions-except=" + cfg.ext, "--load-extension=" + cfg.ext]
  });
  try {
    let sw = ctx.serviceWorkers()[0];
    if (!sw) { sw = await ctx.waitForEvent("serviceworker", { timeout: 15000 }); }
    if (sw.url().indexOf("chrome-extension://" + cfg.ext_id + "/") !== 0) { throw new Error("ID inattendu " + sw.url()); }
    await ctx.route(/^https:\/\/(x|twitter)\.com\//, (route) =>
      route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: page() }));
    const pg = ctx.pages()[0] || await ctx.newPage();
    // géométrie + test de point (jamais le texte d'un message de la page : rectangles et nœuds seulement)
    const geo = () => pg.evaluate(() => {
      const R = (n) => { if (!n) { return null; } const r = n.getBoundingClientRect();
        return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height }; };
      const pop = document.querySelector("#layers .pop"), h = document.querySelector(".otvx-help");
      const t = document.querySelector(".otvx-toast"), pr = R(pop), hr = R(h);
      const tr = t && !t.hidden ? R(t) : null;
      const inter = (a, b) => a && b ? Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
        Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)) : 0;
      let efp = null;
      if (pr) {
        const pts = [[0.5, 0.5], [0.1, 0.5], [0.9, 0.5], [0.5, 0.15], [0.5, 0.85]];
        efp = pts.map(([fx, fy]) => { const e = document.elementFromPoint(pr.left + pr.width * fx, pr.top + pr.height * fy);
          return !e ? "none" : pop.contains(e) ? "pop" : e.closest(".otvx-help") ? "help" : e.closest(".otvx-toast") ? "otv-toast" :
            "other"; });
      }
      const hs = h ? getComputedStyle(h) : null;
      return { pop: pr, help: hr, help_vis: hs ? hs.visibility : null, help_z: hs ? hs.zIndex : null, otv_toast: tr,
               toast_text: t && !t.hidden ? t.textContent : "", inter_help: inter(pr, hr), inter_toast: inter(pr, tr),
               efp, acts: window.__acts.slice(), act: (document.querySelector("[data-otvx-act]") || {}).getAttribute ?
                 document.querySelector("[data-otvx-act]").getAttribute("data-testid") : null,
               post: (document.querySelector("article.otvx-focus") || { getAttribute: () => null }).getAttribute("data-otv-id"),
               url: location.pathname };
    });
    const shot = async (g) => {
      const img = decodePng(await pg.screenshot({ type: "png" }));
      const r = { help_yellow_total: 0, help_yellow_away: 0, pop_mark: null };
      if (g.help) {
        r.help_yellow_total = count(img, g.help, YEL, 40).n;
        // aide LOIN du message : bande à gauche (x < 600), jamais sous la pastille centrale (x ≈ 740..1180)
        r.help_yellow_away = count(img, { left: 0, right: 600, top: g.help.top, bottom: g.help.bottom }, YEL, 40).n;
      }
      if (g.pop) {
        const c = count(img, g.pop, MARK, 12);
        r.pop_mark = { n: c.n, tot: c.tot, frac: c.tot ? +(c.n / c.tot).toFixed(3) : 0 };
      }
      return r;
    };
    const snap = async () => { const g = await geo(); return Object.assign(g, await shot(g)); };
    const res = {};
    for (const pop of ["none", "status", "alert", "anim", "css", "noop", "top", "above", "sr"]) {
      await pg.goto("https://x.com/home?pop=" + pop);
      await pg.waitForFunction(() => document.documentElement.classList.contains("otvx-tv") &&
        !!document.querySelector(".otvx-help"), null, { timeout: 8000 });
      await sleep(400);
      for (let i = 0; i < 6 && (await geo()).post !== "p1"; i++) { await pg.keyboard.press("ArrowDown"); await sleep(200); }
      await sleep(800);
      const s = {};
      s.before = await snap();                       // aide normale, aucun message
      await pg.keyboard.press("ArrowRight"); await sleep(250);
      s.sel = await geo();
      await pg.keyboard.press("Enter");
      // Synchroniser sur la page de test, jamais sur la réponse de l'extension : un mutant doit rester mesurable.
      const hasPopup = pop !== "none" && pop !== "sr";
      if (hasPopup) {
        await pg.waitForFunction(() => {
          const n = document.querySelector("#layers .pop");
          if (!n) { return false; }
          const tr = getComputedStyle(n).transform;
          return tr === "none" || new DOMMatrix(tr).isIdentity;
        }, null, { timeout: 2500 });
      }
      await sleep(500); // laisser passer un REFRESH_MS après stabilisation de la géométrie
      s.during = await snap();
      if (pop === "noop") { await sleep(1300); s.during2 = await snap(); }  // > STATE_MS
      if (hasPopup) {
        await pg.waitForFunction(() => !document.querySelector("#layers .pop"), null, { timeout: 5000 });
        await sleep(500); // la disparition, et non la touche, déclenche le rafraîchissement
      } else { await sleep(4000); } // même fenêtre de contrôle sans message
      s.after = await snap();
      res[pop] = s;
    }
    out.r = res;
    out.ok = true;
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((e) => { process.stdout.write(JSON.stringify({ ok: false, error: String(e && e.stack || e) }) + "\n"); process.exit(1); });
