/* Bout en bout « Fil salon » (tests seulement, jamais installé) : Chromium COMPLET réel, extension chargée telle
   qu'installée, pages x.com SYNTHÉTIQUES et ANONYMES servies par Playwright (aucun réseau, aucun compte, aucune API).

   Fixture : la MÊME que e2e_x_actions.js (vrais <button> imbriqués, délégation façon react-native-web, état affiché
   basculé par la page), relue depuis ce fichier et évaluée telle quelle (une seule source de vérité). Thème sombre
   (fond noir, « Lights out ») puis clair (fond blanc), colorScheme émulé en conséquence.
   Mesures : pseudo-élément ::before de l'aide, contour calculé ET pixel décodé de la capture autour du post choisi,
   identité des nœuds J'aime / Enregistrer, focus après →, journal de la page (aucun onPress avant OK), aide de l'action
   actualisée d'après le data-testid AFFICHÉ par la page (attente bornée, échantillons).
   argv[2] = module playwright ; argv[3] = JSON {chrome, ext, ext_id, label}. Sortie : une ligne JSON. */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const zlib = require("zlib");
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// fixture de e2e_x_actions.js : de « const STYLE = » jusqu'au lancement ; échec net si la forme change
const SRC = fs.readFileSync(path.join(__dirname, "e2e_x_actions.js"), "utf8");
const A = SRC.indexOf("const STYLE = "), B = SRC.indexOf("\n(async () => {");
if (A < 0 || B < A) { throw new Error("fixture e2e_x_actions.js introuvable"); }
const FIX = new Function(SRC.slice(A, B) + "\nreturn { page: page };")();
const LIGHT = "<style>html,body{background:#fff;color:#0f1419}article{border-bottom-color:#eff3f4}</style>";
const pageFor = (q) => {
  const html = FIX.page(q);
  return /[?&]theme=light/.test(q) ? html.replace("</head>", LIGHT + "</head>") : html;
};

// PNG 8 bits RGB/RGBA non entrelacé (capture Playwright) -> pixels
function png(buf) {
  let p = 8, w = 0, h = 0, ct = 0;
  const idat = [];
  while (p < buf.length) {
    const len = buf.readUInt32BE(p), type = buf.toString("ascii", p + 4, p + 8), d = buf.subarray(p + 8, p + 8 + len);
    if (type === "IHDR") {
      w = d.readUInt32BE(0); h = d.readUInt32BE(4); ct = d[9];
      if (d[8] !== 8 || d[12] !== 0 || (ct !== 2 && ct !== 6)) { throw new Error("PNG non géré"); }
    } else if (type === "IDAT") { idat.push(d); }
    p += 12 + len;
  }
  const bpp = ct === 6 ? 4 : 3, stride = w * bpp, raw = zlib.inflateSync(Buffer.concat(idat));
  const out = Buffer.alloc(h * stride);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], src = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let x = 0; x < stride; x++) {
      const a = x >= bpp ? out[y * stride + x - bpp] : 0, b = y ? out[(y - 1) * stride + x] : 0;
      const c = x >= bpp && y ? out[(y - 1) * stride + x - bpp] : 0;
      let v = src[x];
      if (f === 1) { v += a; } else if (f === 2) { v += b; } else if (f === 3) { v += (a + b) >> 1; }
      else if (f === 4) { const pp = a + b - c, pa = Math.abs(pp - a), pb = Math.abs(pp - b), pc = Math.abs(pp - c);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c; }
      out[y * stride + x] = v & 255;
    }
  }
  return { w: w, h: h, at: (x, y) => Array.from(out.subarray(y * stride + x * bpp, y * stride + x * bpp + 3)) };
}

(async () => {
  const out = { label: cfg.label, themes: {} };
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvxsalon"));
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
      return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: pageFor(u.search) });
    });
    const pg = ctx.pages()[0] || await ctx.newPage();
    // lecture seule : aide, ::before, contour calculé, nœuds de référence (window.__salonRef posé par le test)
    const read = () => pg.evaluate(() => {
      const ae = document.activeElement, f = document.querySelector("article.otvx-focus");
      const h = document.querySelector(".otvx-help"), mark = document.querySelector("[data-otvx-act]");
      const ref = window.__salonRef || {};
      const hb = h ? getComputedStyle(h, "::before") : null, fs_ = f ? getComputedStyle(f) : null;
      const tid = (n) => n ? n.getAttribute("data-testid") : null;
      const after = (n) => n && n.isConnected ? getComputedStyle(n, "::after").content : null;
      const art = (n) => n && n.closest ? n.closest("article") : null;
      const r = f ? f.getBoundingClientRect() : null;
      return {
        post: f ? f.getAttribute("data-otv-id") : null, url: location.pathname,
        help: h ? h.textContent : "", help_yield: !!h && h.classList.contains("otvx-help-yield"),
        before: hb ? { content: hb.content, color: hb.color, bg: hb.backgroundColor, vis: hb.visibility,
                       display: hb.display } : null,
        outline: fs_ ? { color: fs_.outlineColor, style: fs_.outlineStyle, width: fs_.outlineWidth,
                         offset: fs_.outlineOffset } : null,
        rect: r ? { l: r.left, t: r.top, r: r.right, b: r.bottom } : null,
        acting: !!f && f.hasAttribute("data-otvx-acting"),
        active: ae ? (art(ae) ? art(ae).getAttribute("data-otv-id") + ":" : "") + (tid(ae) || ae.tagName) : null,
        mark: mark ? (art(mark) ? art(mark).getAttribute("data-otv-id") : "?") + ":" + tid(mark) : null,
        like_same: !!ref.like && ref.like.isConnected && ref.like === (art(ref.like) || document).querySelector(
          '[role=group] :is([data-testid="like"],[data-testid="unlike"])'),
        bm_same: !!ref.bm && ref.bm.isConnected && ref.bm === (art(ref.bm) || document).querySelector(
          '[role=group] :is([data-testid="bookmark"],[data-testid="removeBookmark"])'),
        active_is_like: !!ref.like && ae === ref.like, active_is_bm: !!ref.bm && ae === ref.bm,
        mark_is_like: !!ref.like && mark === ref.like, mark_is_bm: !!ref.bm && mark === ref.bm,
        like_tid: tid(ref.like), bm_tid: tid(ref.bm), like_label: ref.like ? ref.like.getAttribute("aria-label") : null,
        like_after: after(ref.like), bm_after: after(ref.bm),
        acts: window.__acts.slice(), open: window.__open.slice(), hot: window.__hot.slice()
      };
    });
    const key = async (k, ms) => { await pg.keyboard.press(k); await sleep(ms || 200); return read(); };
    const reset = () => pg.evaluate(() => { window.__acts.length = 0; window.__open.length = 0; window.__hot.length = 0;
      window.__keys.length = 0; });
    const pin = (id) => pg.evaluate((id) => {   // nœuds natifs du post AVANT toute touche d'action
      const a = document.querySelector('[data-otv-id="' + id + '"]');
      window.__salonRef = { like: a.querySelector('[data-testid="like"]'), bm: a.querySelector('[data-testid="bookmark"]') };
    }, id);
    // attente BORNÉE d'un texte d'aide : renvoie l'état lu et le délai (ou timeout) ; jamais une attente muette
    const until = async (want, ms) => {
      const t0 = Date.now();
      for (;;) {
        const s = await read();
        if (s.help.indexOf(want) >= 0) { s.waited_ms = Date.now() - t0; return s; }
        if (Date.now() - t0 > ms) { s.waited_ms = -1; return s; }
        await sleep(50);
      }
    };
    const samples = async (n, gap) => { const xs = []; for (let i = 0; i < n; i++) { await sleep(gap); xs.push(await read()); } return xs; };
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
    // pixels de la capture sur le contour gauche du post choisi (milieu vertical) : couleur RÉELLEMENT peinte
    const ring = async () => {
      const s = await read();
      if (!s.rect || !s.outline) { return null; }
      const w = parseFloat(s.outline.width), off = parseFloat(s.outline.offset);
      const x = Math.round(s.rect.l - off - w / 2), y = Math.round((s.rect.t + Math.min(s.rect.b, 900)) / 2);
      // colonne centrale du trait sur 48 px de haut (un pointillé alterne traits et creux)
      const img = png(await pg.screenshot({ clip: { x: x, y: y - 24, width: 1, height: 48 } }));
      const px = [];
      for (let i = 0; i < img.h; i++) { px.push(img.at(0, i)); }
      return px;
    };
    for (const theme of ["dark", "light"]) {
      await pg.emulateMedia({ colorScheme: theme });
      const r = {};
      await load(theme === "light" ? "?theme=light" : "");
      r.body_bg = await pg.evaluate(() => getComputedStyle(document.body).backgroundColor);
      // A1 : vrai <button> imbriqué, état basculé EN PLACE par la page (même nœud)
      await goPost("a1");
      await pin("a1");
      r.post = await read();
      r.post_ring = await ring();
      r.sel_like = await key("ArrowRight");
      r.sel_like_ring = await ring();
      await pg.keyboard.press("Enter");
      r.ok_like = await until("OK Retirer le J’aime", 2500);
      r.sel_bm = await key("ArrowRight");
      await pg.keyboard.press("Enter");
      r.ok_bm = await until("OK Retirer le signet", 2500);
      r.sel_like2 = await key("ArrowRight");   // retour à J'aime (état affiché « Aimé »)
      await key("ArrowLeft", 800);
      // A7 : la page reçoit le clic natif mais n'affiche rien de nouveau : l'aide ne doit rien inventer
      await goPost("a7");
      await pin("a7");
      r.a7_sel = await key("ArrowRight");
      await pg.keyboard.press("Enter");
      r.a7_after = await samples(4, 300);
      await key("ArrowLeft", 800);
      // A9 : la page REMPLACE le bouton (J'aime -> Aimé) : focus remis au remplaçant, aide d'après le nouveau nœud
      await goPost("a9");
      r.a9_sel = await key("ArrowRight");
      await pg.keyboard.press("Enter");
      r.a9_ok = await until("OK Retirer le J’aime", 2500);
      r.a9_ok.active_is_new = await pg.evaluate(() => { const a = document.querySelector('[data-otv-id="a9"]');
        return document.activeElement === a.querySelector('[data-testid="unlike"]'); });
      await key("ArrowLeft", 800);
      // A14 : AUCUNE touche ; la page change seule l'état affiché du bouton choisi -> l'aide suit la page
      await goPost("a14");
      await pin("a14");
      r.a14_sel = await key("ArrowRight");
      await pg.evaluate(() => { const b = window.__salonRef.like; b.setAttribute("data-testid", "unlike");
        b.classList.add("on"); b.setAttribute("aria-label", "262 J'aime. Aimé"); });
      r.a14_flip = await until("OK Retirer le J’aime", 2500);
      await pg.evaluate(() => { const b = window.__salonRef.like; b.setAttribute("data-testid", "like");
        b.classList.remove("on"); b.setAttribute("aria-label", "261 J'aime. J'aime"); });
      r.a14_unflip = await until("OK Aimer", 2500);
      // message propre de X sur la bande : le repère « Fil salon » s'efface avec elle (même boîte)
      await pg.evaluate(() => { const m = document.createElement("div"); m.id = "xmsg"; m.setAttribute("role", "status");
        m.style.cssText = "position:fixed;left:40%;width:20%;bottom:8px;height:44px;background:#1d9bf0";
        m.textContent = "Message de X"; document.getElementById("react-root").appendChild(m); });
      await pg.waitForFunction(() => document.querySelector(".otvx-help.otvx-help-yield"), null, { timeout: 3000 });
      r.yield_on = await read();
      await pg.evaluate(() => document.getElementById("xmsg").remove());
      await pg.waitForFunction(() => !document.querySelector(".otvx-help.otvx-help-yield"), null, { timeout: 3000 });
      r.yield_off = await read();
      out.themes[theme] = r;
    }
    out.ok = true;
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((e) => { process.stdout.write(JSON.stringify({ ok: false, error: String(e && e.stack || e) }) + "\n"); process.exit(1); });
