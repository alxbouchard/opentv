// Banc audio isolé — exécuté DANS le conteneur (VM colima dédiée, carte snd-dummy à une sous-voie, exclusive comme
// vc4hdmi). Mesure, avec le vrai media.mjs dans un vrai Chromium Linux (ALSA direct) :
//  - l'ouverture de la PCM au démutage automatique après un vrai geste (CDP, isTrusted) ;
//  - la durée de rétention de la PCM après : sourdine sur place, pause sur place, navigation, media.exit({handoff}) ;
//  - la contention : un « lecteur » (aplay -N) lancé tout de suite échoue EBUSY ; via hdmi_handoff.py wait, il attend
//    la libération (échéance bornée) puis joue ; échéance trop courte = verdict « busy » nommant Chromium, aplay jamais
//    lancé ; carte absente = « unavailable » immédiat.
// Sorties : JSON sur stdout. Aucune donnée personnelle : tonalité synthétique locale, profil neuf, réseau coupé.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { startServer } from "/x-tv/media-tests/serve.mjs";

const { chromium } = createRequire(import.meta.url)("/pw/node_modules/playwright-core");
const CARD = process.env.BENCH_CARD || "Dummy";
const STATUS = `/proc/asound/${CARD}/pcm0p/sub0/status`;
const HANDOFF = "/x-tv/audio/hdmi_handoff.py";
const PLAYER = ["aplay", "-q", "-N", "-D", `hw:${CARD},0`, "-t", "raw", "-f", "S16_LE", "-r", "48000", "-c", "2", "-d", "1", "/dev/zero"];
const REPEAT = Number(process.env.BENCH_REPEAT || 3);
const now = () => performance.now();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const pcm = () => { const s = fs.readFileSync(STATUS, "utf8"); return s.trim() === "closed" ? "closed" : (/state:\s*(\w+)/.exec(s) || [])[1] || "open"; };
const owner = () => { const m = /owner_pid\s*:\s*(\d+)/.exec(fs.readFileSync(STATUS, "utf8")); if (!m) { return null; }
  let comm = null; try { comm = fs.readFileSync(`/proc/${m[1]}/comm`, "utf8").trim(); } catch (e) { /* parti */ }
  let audio = false; try { audio = fs.readFileSync(`/proc/${m[1]}/cmdline`, "utf8").includes("audio.mojom.AudioService"); } catch (e) { /* parti */ }
  return { comm, audioService: audio }; };
async function until(pred, ms, step = 20) { const t0 = now(); while (now() - t0 < ms) { if (pred()) { return now() - t0; } await sleep(step); } return null; }

const results = { card: CARD, chromium: null, runs: [] };
const { srv, url } = await startServer();

async function session(fn) {
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "bench-prof-"));
  const ctx = await chromium.launchPersistentContext(prof, {
    executablePath: "/usr/lib/chromium/chromium", headless: true, viewport: { width: 1280, height: 720 },
    ignoreDefaultArgs: ["--mute-audio", "--autoplay-policy=user-gesture-required", "--autoplay-policy=no-user-gesture-required"],
    args: ["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "--disable-gpu", "--no-sandbox"],
  });
  try {
    results.chromium = results.chromium || ctx.browser()?.version() || null;
    const page = ctx.pages()[0] || await ctx.newPage();
    await page.goto(url + "/bench.html");
    const cdp = await ctx.newCDPSession(page);
    const passive = async (e) => (await cdp.send("Runtime.evaluate", { expression: e, returnByValue: true, userGesture: false })).result.value;
    await until(() => true, 0);
    for (let i = 0; i < 100 && !(await passive("!!(window.__t && !__t.st().paused)")); i += 1) { await sleep(50); }
    const pre = { pcm: pcm(), st: await passive("__t.st()") };
    await page.keyboard.press("ArrowUp");            // vrai geste : media.mjs démute la vidéo déjà en lecture
    const openMs = await until(() => pcm() !== "closed", 3000);
    await sleep(1500);                               // lecture audible établie
    const during = { pcm: pcm(), owner: owner(), st: await passive("__t.st()") };
    return await fn({ page, passive, pre, openMs, during });
  } finally {
    await ctx.close();
    fs.rmSync(prof, { recursive: true, force: true });
  }
}

async function hold(kind) {
  return session(async ({ page, passive, pre, openMs, during }) => {
    const t0 = now();
    if (kind === "navigate") { await page.goto(url + "/absent.html"); }
    else { await page.keyboard.press({ mute: "m", pause: "p", exit: "x" }[kind]); }
    const actMs = now() - t0;
    const closedMs = await until(() => pcm() === "closed", 30000, 50);
    const after = kind === "navigate" ? null : await passive("__t.st()");
    return { kind, preGesture: pre, openMs, during, actMs, releasedAfterMs: closedMs == null ? null : Math.round(closedMs + actMs), after };
  });
}

function run(cmd) { const t0 = now(); const r = spawnSync(cmd[0], cmd.slice(1), { encoding: "utf8", timeout: 30000 });
  return { code: r.status, ms: Math.round(now() - t0), out: (r.stdout || "").trim().slice(0, 400), err: (r.stderr || "").trim().slice(0, 200) }; }

async function contention(mode, deadline) {
  return session(async ({ page, openMs, during }) => {
    await page.keyboard.press(mode === "mute" ? "m" : "x");
    const r = { mode, deadline, openMs, during };
    if (deadline == null) { r.playerImmediate = run(PLAYER); }
    else {
      r.wait = run(["python3", "-I", HANDOFF, "wait", "--card", CARD, "--deadline", String(deadline), "--poll", "0.05"]);
      r.player = r.wait.code === 0 ? run(PLAYER) : null;   // lecteur lancé SEULEMENT si la carte est libre
    }
    return r;
  });
}

for (let i = 0; i < REPEAT; i += 1) {
  for (const k of ["mute", "pause", "navigate", "exit"]) { results.runs.push({ test: "hold", ...(await hold(k)) }); }
}
results.runs.push({ test: "contention", ...(await contention("exit", null)) });     // témoin : sans attente -> EBUSY
for (let i = 0; i < REPEAT; i += 1) { results.runs.push({ test: "contention", ...(await contention("exit", 8)) }); }
results.runs.push({ test: "contention", ...(await contention("mute", 1)) });        // échéance trop courte -> busy
results.runs.push({ test: "unavailable", wait: run(["python3", "-I", HANDOFF, "wait", "--card", "Missing", "--deadline", "8"]) });
results.idle = { pcm: pcm() };
srv.close();
process.stdout.write(JSON.stringify(results, null, 1) + "\n");
