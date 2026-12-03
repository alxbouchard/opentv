/* Diagnostic du retour de « Regarder » (tests seulement, jamais installé) : vrai service + vraie page /tv 1920×1080 dans
   Chromium headless, contrôleur simulé côté Python (révélation puis Retour CEC/HID 1 s plus tard, à chaque lecture).
   Trois retours : lancement nominal ; lancement puis nouvel appui Quitter (« Close ») après la garde ; page rechargée
   pendant la lecture (reprise). Témoins : POST /api/tv/play et navigations du cadre principal comptés.
   argv[2] = module playwright ; argv[3] = JSON {chromium, tv}. Sortie : une ligne JSON. */
"use strict";
const pw = require(process.argv[2]);
const cfg = JSON.parse(process.argv[3]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const out = { steps: [], plays: 0, navs: 0, acks: [] };
  const browser = await pw.chromium.launch({ executablePath: cfg.chromium, headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    page.on("request", (r) => {
      if (r.method() !== "POST") { return; }
      const u = new URL(r.url()).pathname;
      if (u === "/api/tv/play") { out.plays += 1; }
      if (u === "/api/tv/play/ack") { out.acks.push(JSON.parse(r.postData() || "{}")); }
    });
    page.on("framenavigated", (f) => { if (f === page.mainFrame()) { out.navs += 1; } });
    const snap = async (label) => {
      const s = await page.evaluate(() => {
        const q = (id) => document.getElementById(id);
        const f = document.querySelector(".card.focused .t");
        return { focus: f ? f.textContent : null, panel: !q("panel").hidden, ptitle: q("ptitle").textContent,
                 overlay: !q("playov").hidden, url: location.pathname };
      });
      s.s = label;
      out.steps.push(s);
      return s;
    };
    const api = (p) => page.evaluate((p) => fetch(p, { headers: { "X-OpenTV-TV":
      document.querySelector('meta[name="opentv-key"]').content }, cache: "no-store" }).then((r) => r.json()), p);
    const waitApi = async (states, ms) => {
      for (let i = 0; i < ms / 20; i++) {
        const v = await api("/api/tv/play");
        if (states.indexOf(v.state) >= 0) { return v.state; }
        await sleep(20);
      }
      return null;
    };
    const settle = () => sleep(3600);   // observation différée (3 s) partie avant la lecture suivante
    await page.goto(cfg.tv);
    await page.waitForSelector(".card.focused", { timeout: 10000 });
    await page.keyboard.press("ArrowRight");
    await sleep(200);
    await snap("card");
    // 1) lancement nominal : Retour vu par le contrôleur, aucune touche sur /tv
    await page.keyboard.press("Enter");
    await sleep(250);
    await snap("item");
    await page.keyboard.press("Enter");
    out.s1_playing = await waitApi(["playing"], 8000);
    out.s1_idle = await waitApi(["idle"], 15000);
    await settle();
    await snap("s1");
    // 2) même fiche rouverte : nouvelle lecture, puis un SECOND appui Quitter arrive sur /tv après la garde (600 ms)
    await page.keyboard.press("Enter");
    out.s2_playing = await waitApi(["playing"], 8000);
    out.s2_idle = await waitApi(["idle"], 15000);
    await sleep(1000);
    // CEC Exit -> XF86Close -> key « Close » (inconnue de Playwright : événement DOM équivalent) -> back
    await page.evaluate(() => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Close", bubbles: true,
                                                                                   cancelable: true })));
    await settle();
    await snap("s2");
    // 3) page /tv rechargée pendant la lecture (reprise) : aucune carte connue de la nouvelle page
    await page.keyboard.press("Enter");
    await sleep(250);
    await page.keyboard.press("Enter");
    out.s3_playing = await waitApi(["playing"], 8000);
    await page.reload();
    await page.waitForSelector(".card.focused", { timeout: 10000 });
    out.s3_idle = await waitApi(["idle"], 15000);
    await settle();
    await snap("s3");
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(out) + "\n");
})().catch((e) => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
