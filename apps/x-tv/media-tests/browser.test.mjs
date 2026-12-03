// Bout en bout dans un VRAI Chromium (Chrome for Testing, profil neuf, hors ligne) : vraies touches (CDP, isTrusted),
// vraies <video> en lecture avec des tonalités synthétiques distinctes par post, niveau audio mesuré par élément.
// Variables : OPENTV_TEST_PLAYWRIGHT=<dossier playwright-core>, OPENTV_TEST_CHROME=<binaire Chromium>.
// Sans elles (ni chemins par défaut présents), la suite est SAUTÉE et le dit : un saut ne prouve rien.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { startServer } from "./serve.mjs";

const HOME = os.homedir();
const PW = process.env.OPENTV_TEST_PLAYWRIGHT || path.join(HOME, "openclaw/node_modules/playwright-core");
const CHROME = process.env.OPENTV_TEST_CHROME || path.join(HOME,
  "Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
const ready = fs.existsSync(PW) && fs.existsSync(CHROME);
const AUDIBLE = 0.01;   // sinus d'amplitude 0,05 : RMS ≈ 0,035
const SILENT = 0.001;

test("navigateur réel : lecture, bascule, arrêt, retour, geste manuel, sortie vers Regarder", { skip: !ready && "playwright-core/Chromium absents" }, async () => {
  const { chromium } = await import(pathToFileURL(path.join(PW, "index.mjs")).href);
  const { srv, url } = await startServer();
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otvx-media-"));
  const ctx = await chromium.launchPersistentContext(prof, {
    executablePath: CHROME, headless: true, viewport: { width: 1920, height: 1080 },
    // politique de lecture PAR DÉFAUT de Chromium : on retire tout --autoplay-policy ajouté par Playwright
    ignoreDefaultArgs: ["--autoplay-policy=user-gesture-required", "--autoplay-policy=no-user-gesture-required"],
    args: ["--mute-audio", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"],
  });
  try {
    const ps = execFileSync("ps", ["-axww", "-o", "args="]).toString().split("\n").filter((l) => l.includes(prof) && !l.includes("--type="));
    assert.equal(ps.length, 1, "un seul processus navigateur pour ce profil");
    assert.doesNotMatch(ps[0], /autoplay-policy/);
    const page = ctx.pages()[0] || await ctx.newPage();
    const foreign = [];
    page.on("request", (r) => { if (!r.url().startsWith(url) && !r.url().startsWith("data:")) { foreign.push(r.url()); } });
    await page.goto(url + "/");
    const cdp = await ctx.newCDPSession(page);
    // lecture SANS geste (userGesture:false) : une lecture Playwright ordinaire pourrait activer la page
    const passive = async (expr) => (await cdp.send("Runtime.evaluate", { expression: expr, returnByValue: true, userGesture: false })).result.value;
    const deadline = Date.now() + 10000;
    // Chromium ne lance une lecture automatique muette qu'à l'écran : A et B au départ (cité, C, D : plus bas)
    while (!(await passive("!!(window.__t && __t.ready && __t.videos().filter(v => !v.paused).length >= 2)"))) {
      assert.ok(Date.now() < deadline, "vidéos visibles en lecture automatique muette : " +
        JSON.stringify(await passive("window.__t && __t.ready && __t.videos()")));
      await new Promise((r) => setTimeout(r, 100));
    }
    // l'état se stabilise après l'évaluation différée (80 ms) qui suit l'événement « playing »
    let pre = null;
    for (const end = Date.now() + 3000; Date.now() < end; await new Promise((r) => setTimeout(r, 50))) {
      pre = await passive("({ act: navigator.userActivation.hasBeenActive, st: __t.state(), v: __t.videos() })");
      assert.ok(pre.v.every((v) => v.muted), "sans geste : aucune vidéo démutée");
      if (pre.st.why === "policy") { break; }
    }
    assert.equal(pre.act, false);
    assert.equal(pre.st.why, "policy", "sans geste : refus par la politique, pas un autre motif");

    const levels = async () => {   // maximum sur plusieurs échantillons, après stabilisation
      await page.waitForTimeout(700);
      const out = {};
      for (let k = 0; k < 6; k += 1) {
        const r = await passive("__t.rms()");
        for (const [s, x] of Object.entries(r)) { out[s] = Math.max(out[s] || 0, x); }
        await page.waitForTimeout(60);
      }
      return out;
    };
    const only = (lv, src, msg) => {
      for (const [s, x] of Object.entries(lv)) {
        if (s === src) { assert.ok(x > AUDIBLE, `${msg} : ${s} audible (${x})`); }
        else { assert.ok(x < SILENT, `${msg} : ${s} silencieuse (${x})`); }
      }
    };
    const none = (lv, msg) => { for (const [s, x] of Object.entries(lv)) { assert.ok(x < SILENT, `${msg} : ${s} (${x})`); } };
    const st = () => passive("__t.state()");
    const vids = () => passive("Object.fromEntries(__t.videos().map(v => [v.src, v]))");

    await page.keyboard.press("ArrowUp");            // 1er geste réel, sélection inchangée (A)
    only(await levels(), "/tone/440.wav", "lecture A");
    await page.keyboard.press("ArrowDown");          // bascule vers B (B a aussi un post cité en lecture)
    only(await levels(), "/tone/660.wav", "bascule B, cité muet");
    assert.equal((await vids())["/tone/880.wav"].paused, false, "le post cité JOUE (muet) : témoin du refus");
    await page.keyboard.press("ArrowDown");          // C : vidéo en pause, jamais démarrée
    none(await levels(), "C en pause");
    let v = await vids();
    assert.equal(v["/tone/330.wav"].paused, true);
    assert.equal(v["/tone/330.wav"].muted, true);
    assert.equal((await st()).why, "paused");
    await page.keyboard.press("ArrowDown");          // D
    only(await levels(), "/tone/550.wav", "D");
    assert.equal((await vids())["/tone/440.wav"].paused, false, "A, voisin hors sélection, joue toujours muet");
    await page.keyboard.press("ArrowUp");
    await page.keyboard.press("ArrowUp");            // retour sur B
    only(await levels(), "/tone/660.wav", "retour B");
    await page.keyboard.press("m");                  // bouton son de l'UI : coupe B
    none(await levels(), "B coupé à la main");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowUp");            // départ puis retour : le choix manuel tient
    none(await levels(), "B reste muet au retour");
    assert.equal((await st()).why, "override");
    await page.keyboard.press("m");                  // son remis à la main
    only(await levels(), "/tone/660.wav", "B remis");
    await page.keyboard.press("ArrowUp");            // A
    only(await levels(), "/tone/440.wav", "A");
    await page.keyboard.press("n");                  // coupure par une écriture extérieure (contrôle natif)
    none(await levels(), "A coupé de l'extérieur");
    assert.equal((await st()).override, true);
    await page.keyboard.press("ArrowDown");          // B audible, A reste muet
    only(await levels(), "/tone/660.wav", "B après coupure extérieure de A");
    await page.keyboard.press("x");                  // sortie vers Regarder
    none(await levels(), "après sortie");
    v = await vids();
    assert.equal(Object.keys(v).length, 5, "les 5 vidéos relues séparément");
    for (const x of Object.values(v)) { assert.ok(x.muted && x.paused && !x.hasSrc, JSON.stringify(x)); }
    const t = await passive("({ exit: __t.exit, play: __t.playCalls, vol: __t.volumeWrites, st: __t.state() })");
    assert.deepEqual([t.exit.detached, t.exit.partial, t.play, t.vol, t.st.exited], [5, 0, 0, 0, true]);
    await page.keyboard.press("ArrowUp");            // plus aucune action après la sortie
    v = await vids();
    assert.equal(Object.keys(v).length, 5);
    assert.ok(Object.values(v).every((x) => x.muted && x.paused));
    assert.deepEqual(foreign, []);
  } finally {
    await ctx.close();
    srv.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
});
