// Tests Node (node:test) du contrôleur média du nouveau client X — faux DOM déterministe (fake-dom.mjs).
// MEDIA_MODULE=<chemin> permet de rejouer la même suite sur un mutant (run-mutants.mjs).
import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";
import { createEnv } from "./fake-dom.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MOD = process.env.MEDIA_MODULE || path.join(HERE, "..", "web", "media.mjs");
const { createMediaController, decide, visibleFraction } = await import(pathToFileURL(MOD).href);

function setup(o = {}) {
  const env = createEnv(o);
  const states = [];
  const logs = [];
  const media = createMediaController({ window: env.win, document: env.doc, onChange: (s) => states.push(s), log: (e) => logs.push(e) });
  return { env, media, states, logs };
}
const writes = (env) => env.ops((j) => j.op === "mute" || j.op === "unmute");

test("lecture : sans geste réel, la vidéo en lecture du post sélectionné reste muette (politique de Chromium)", () => {
  const { env, media } = setup();
  const a = new env.Video("A");
  media.register("a", a, "own");
  media.select("a");
  env.flush(500);
  env.synthetic("keyup");   // un événement synthétique n'est pas un geste
  env.flush(500);
  assert.equal(a.muted, true);
  assert.equal(media.state().why, "policy");
  assert.deepEqual(writes(env), []);
});

test("lecture : après un geste réel, la vidéo DÉJÀ en lecture devient audible sans OK", () => {
  const { env, media, states } = setup();
  const a = new env.Video("A");
  media.register("a", a);
  media.select("a");
  env.flush(200);
  env.gesture();
  env.flush(200);
  assert.equal(a.muted, false);
  assert.equal(a.paused, false);
  assert.deepEqual(media.state(), { selected: "a", target: "a", why: "audible", audible: true, override: false, exited: false });
  assert.ok(states.some((s) => s.audible && s.target === "a"));
  assert.deepEqual(env.forbidden(), []);
});

test("bascule : la précédente est coupée AVANT que la suivante ait le son, dans la même tâche", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const b = new env.Video("B");
  media.register("a", a);
  media.register("b", b);
  media.select("a");
  env.flush(200);
  env.journal.length = 0;
  media.select("b");           // aucune attente : l'ordre est fixé de façon synchrone
  assert.deepEqual(writes(env), ["A:mute", "B:unmute"]);
  env.flush(500);
  assert.equal(a.muted, true);
  assert.equal(b.muted, false);
  assert.equal([a, b].filter((v) => !v.muted && !v.paused).length, 1);
});

test("retour : A -> B -> A rend A de nouveau audible ; sélection vide coupe tout", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const b = new env.Video("B");
  media.register("a", a);
  media.register("b", b);
  for (const p of ["a", "b", "a"]) { media.select(p); env.flush(100); }
  assert.equal(a.muted, false);
  assert.equal(b.muted, true);
  media.select(null);
  env.flush(100);
  assert.equal(a.muted, true);
  assert.equal(media.state().why, "no-selection");
  assert.deepEqual(env.forbidden(), []);
});

test("arrêt : une vidéo en pause n'est ni démarrée ni démutée ; elle le devient si elle se met à jouer", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A", { paused: true });
  media.register("a", a);
  media.select("a");
  env.flush(1000);
  assert.equal(a.muted, true);
  assert.equal(a.paused, true);
  assert.equal(media.state().why, "paused");
  a.startPlaying();            // l'UI ou l'utilisateur lance la lecture
  env.flush(200);
  assert.equal(a.muted, false);
  a.stopPlaying();             // arrêt : jamais relancée, son laissé tel quel pour la reprise
  env.flush(1000);
  assert.equal(a.paused, true);
  assert.deepEqual(env.forbidden(), []);
});

test("post cité et voisins : jamais rendus audibles", () => {
  const { env, media } = setup({ activated: true });
  const q = new env.Video("Q");
  const n = new env.Video("N", { rect: { top: 500, left: 100, width: 640, height: 360 } });
  media.register("a", q, "quoted");
  media.register("n", n, "own");
  media.select("a");
  env.flush(500);
  assert.equal(q.muted, true);
  assert.equal(n.muted, true);
  assert.equal(media.state().why, "quoted-only");
  const own = new env.Video("A");
  media.register("a", own, "own");
  env.flush(200);
  assert.equal(own.muted, false);
  assert.equal(q.muted, true);
  assert.equal(n.muted, true);
  assert.throws(() => media.register("a", new env.Video("X"), "neighbour"), TypeError);
});

test("plusieurs vidéos propres : ambigu, rien", () => {
  const { env, media } = setup({ activated: true });
  media.register("a", new env.Video("A1"));
  media.register("a", new env.Video("A2"));
  media.select("a");
  env.flush(500);
  assert.equal(media.state().why, "ambiguous-video");
  assert.deepEqual(writes(env), []);
});

test("geste manuel (bouton son de l'UI) : respecté en restant, en partant et au retour", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const b = new env.Video("B");
  media.register("a", a);
  media.register("b", b);
  media.select("a");
  env.flush(100);
  assert.deepEqual(media.toggleSound(), { postId: "a", muted: true });
  env.flush(2000);
  assert.equal(a.muted, true, "jamais de lutte");
  assert.equal(media.state().why, "override");
  media.select("b");
  env.flush(100);
  media.select("a");
  env.flush(100);
  assert.equal(a.muted, true, "le choix survit au retour");
  assert.deepEqual(media.toggleSound(), { postId: "a", muted: false });
  env.flush(100);
  assert.equal(a.muted, false);
  assert.equal(media.toggleSound().muted, true);   // re-couper une 2e fois est aussi respecté
  env.flush(500);
  assert.equal(a.muted, true);
  media.select("b");
  env.flush(100);
  assert.equal(b.muted, false);
  assert.equal(a.muted, true);
});

test("geste manuel extérieur (contrôle natif) : détecté par volumechange, puis respecté", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  media.register("a", a);
  media.select("a");
  env.flush(100);
  a.externalMute(true);
  env.flush(1000);
  assert.equal(a.muted, true);
  assert.equal(media.state().override, true);
  a.externalMute(false);       // son remis à la main : de nouveau géré
  env.flush(100);
  assert.equal(media.state().override, false);
  const b = new env.Video("B");
  media.register("b", b);
  media.select("b");
  env.flush(100);
  assert.equal(a.muted, true, "re-coupée en quittant le post");
});

test("course : coupure manuelle puis départ AVANT le volumechange — le choix est retenu", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const b = new env.Video("B");
  media.register("a", a);
  media.register("b", b);
  media.select("a");
  env.flush(100);
  a.externalMute(true);
  media.select("b");           // volumechange de A encore en file
  env.flush(100);
  media.select("a");
  env.flush(500);
  assert.equal(a.muted, true);
  assert.equal(media.state().why, "override");
});

test("une autre vidéo déjà audible : refus, jamais deux sons", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const other = new env.Video("O", { muted: false });
  media.register("a", a);
  media.select("a");
  env.flush(500);
  assert.equal(a.muted, true);
  assert.equal(media.state().why, "foreign");
  other.externalMute(true);
  env.flush(200);
  assert.equal(a.muted, false);
});

test("page masquée, modale, pagehide : son coupé ; retour visible : rétabli", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  media.register("a", a);
  media.select("a");
  env.flush(100);
  env.setHidden(true);
  assert.equal(a.muted, true);
  env.setHidden(false);
  env.flush(200);
  assert.equal(a.muted, false);
  media.setBlocked(true);
  assert.equal(a.muted, true);
  media.setBlocked(false);
  assert.equal(a.muted, false);
  env.pagehide();
  assert.equal(a.muted, true);
  // cible déjà audible par un autre auteur (jamais démutée par ce module) : coupée aussi en quittant la page
  const { env: e2, media: m2 } = setup({ activated: true });
  const s = new e2.Video("S", { muted: false });
  m2.register("s", s);
  m2.select("s");
  e2.flush(100);
  assert.equal(m2.state().why, "audible");
  assert.deepEqual(e2.ops(), []);
  e2.pagehide();
  assert.equal(s.muted, true);
});

test("politique : Chromium met en pause à l'activation -> son re-coupé, aucune relance jusqu'au prochain geste", () => {
  const { env, media, logs } = setup({ activated: false });
  const a = new env.Video("A");
  media.register("a", a);
  media.select("a");
  env.flush(100);
  // activation annoncée par le navigateur mais refusée à l'écriture (simulé : on retire l'activation après lecture)
  env.win.navigator.userActivation = { get hasBeenActive() { return this._n++ < 2; }, _n: 0 };
  media.refresh();
  env.flush(1000);
  assert.equal(a.muted, true);
  assert.equal(a.paused, true);
  assert.ok(logs.some((l) => l.event === "media_policy_paused"));
  a.startPlaying();            // relancée par l'UI sans geste : pas de nouvel essai
  env.flush(1000);
  assert.equal(a.muted, true);
  assert.equal(media.state().why, "policy-paused");
  env.win.navigator.userActivation = { hasBeenActive: true };
  env.gesture();
  env.flush(200);
  assert.equal(a.muted, false);
  assert.deepEqual(env.forbidden(), []);
});

test("visibilité : moins de la moitié = refus ; portrait plus haut que l'écran = admis ; hystérésis", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A", { rect: { top: 900, left: 0, width: 600, height: 400 } });
  media.register("a", a);
  media.select("a");
  env.flush(200);
  assert.equal(media.state().why, "offscreen");
  a.setRect({ top: -200, left: 0, width: 1000, height: 1800 });
  media.refresh();
  assert.equal(a.muted, false);
  a.setRect({ top: 900, left: 0, width: 600, height: 400 });   // déjà suivie : reste tant qu'une partie est visible
  media.refresh();
  assert.equal(a.muted, false);
  a.setRect({ top: 1200, left: 0, width: 600, height: 400 });
  media.refresh();
  assert.equal(a.muted, true);
  assert.equal(visibleFraction({ top: 0, left: 0, width: 100, height: 100, right: 100, bottom: 100 }, 1920, 1080), 1);
});

test("recyclage par l'UI : vidéo re-déclarée sous un autre post ou retirée -> coupée", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const off = media.register("a", a);
  media.select("a");
  env.flush(100);
  media.register("z", a);       // même élément réutilisé pour un autre post
  assert.equal(a.muted, true);
  media.register("a", a);
  env.flush(100);
  assert.equal(a.muted, false);
  off();                        // désabonnement de la déclaration (même post, même rôle) : retirée et coupée
  env.flush(100);
  assert.equal(a.muted, true);
  assert.equal(media.state().why, "no-video");
  a.hidden = true;
  media.register("a", a);
  env.flush(100);
  assert.equal(a.muted, true, "vidéo masquée jamais choisie");
});

test("sortie simple : son coupé, écouteurs retirés, plus aucune écriture ensuite", () => {
  const { env, media, logs } = setup({ activated: true });
  const a = new env.Video("A");
  media.register("a", a);
  media.select("a");
  env.flush(100);
  const before = env.win.listenerCount() + env.doc.listenerCount();
  const r = media.exit();
  assert.equal(r.muted, 1);
  assert.equal(r.detached, 0);
  assert.equal(a.muted, true);
  assert.equal(a.paused, false, "sortie simple : pas de pause");
  assert.equal(env.win.listenerCount() + env.doc.listenerCount(), 0);
  assert.ok(before > 0);
  env.journal.length = 0;
  a.externalMute(false);
  env.gesture();
  media.select("a");
  media.refresh();
  env.flush(2000);
  assert.deepEqual(writes(env), ["A:unmute"], "seule l'écriture extérieure");
  assert.equal(media.exit().already, true);
  assert.ok(logs.some((l) => l.event === "media_exit"));
  assert.ok(logs.every((l) => Object.keys(l).every((k) => ["event", "post", "why", "handoff", "muted", "detached", "partial"].includes(k))));
});

test("sortie vers Regarder (handoff) : chaque vidéo déclarée arrêtée et déchargée, jamais relancée", () => {
  const { env, media } = setup({ activated: true });
  const a = new env.Video("A");
  const b = new env.Video("B");
  const c = new env.Video("C");
  c.sources = 1;
  media.register("a", a);
  media.register("b", b);
  media.register("c", c);
  media.select("a");
  env.flush(100);
  const r = media.exit({ handoff: true });
  assert.equal(r.muted, 1);
  assert.equal(r.detached, 2);
  assert.equal(r.partial, 1);
  for (const v of [a, b, c]) { assert.equal(v.muted, true); assert.equal(v.paused, true); assert.equal(v.src, ""); }
  assert.deepEqual(env.ops((j) => j.v === "A"), ["A:unmute", "A:mute", "A:pause", "A:unsrc", "A:load"]);
  assert.deepEqual(env.forbidden(), []);
});

test("decide : table de vérité des refus", () => {
  const ok = { exited: false, hidden: false, blocked: false, selected: "a", own: 1, quoted: 0, visible: 1, tracked: false,
               muted: true, paused: false, override: false, policyPaused: false, foreign: false, activated: true };
  assert.deepEqual(decide(ok), { why: "ok", track: true, unmute: true });
  const cases = [["exited", true, "exited"], ["hidden", true, "page"], ["blocked", true, "page"], ["selected", null, "no-selection"],
    ["own", 0, "no-video"], ["own", 2, "ambiguous-video"], ["visible", 0.49, "offscreen"], ["muted", false, "audible"],
    ["override", true, "override"], ["paused", true, "paused"], ["policyPaused", true, "policy-paused"],
    ["foreign", true, "foreign"], ["activated", false, "policy"]];
  for (const [k, v, why] of cases) {
    const d = decide({ ...ok, [k]: v });
    assert.equal(d.why, why, k);
    assert.equal(d.unmute, false, k);
  }
  assert.equal(decide({ ...ok, own: 0, quoted: 1 }).why, "quoted-only");
  assert.equal(decide({ ...ok, tracked: true, visible: 0.1 }).why, "ok");
});

// ---- mode playOnSelect (client X autonome) : la sélection démarre la vidéo avec le son, exclusivement
function setupPlay(o = {}) {
  const env = createEnv(o);
  const logs = [];
  const media = createMediaController({ window: env.win, document: env.doc, log: (e) => logs.push(e), playOnSelect: true });
  return { env, media, logs };
}
const tick = () => new Promise((r) => setImmediate(r));   // laisse passer les réactions de promesse de play()
const plays = (env) => env.ops((j) => j.op === "play");

test("sélection : la vidéo du post sélectionné démarre son actif ; la précédente coupée PUIS en pause AVANT la nouvelle", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  const b = new env.Video("B", { paused: true });
  const q = new env.Video("Q", { paused: true });
  media.register("a", a);
  media.register("b", b);
  media.register("b", q, "quoted");
  media.select("t");                        // post texte : rien ne démarre
  assert.deepEqual(env.ops(), []);
  media.select("a");
  assert.deepEqual(env.ops(), ["A:unmute", "A:play"], "démarrage synchrone, dans la tâche de la touche");
  env.flush(200);
  await tick();
  assert.deepEqual([a.paused, a.muted, media.state().why, media.state().audible], [false, false, "audible", true]);
  env.journal.length = 0;
  media.select("b");
  assert.deepEqual(env.ops(), ["A:mute", "A:pause", "B:unmute", "B:play"], "ordre : coupe, pause, puis la nouvelle");
  env.flush(200);
  await tick();
  assert.deepEqual([a.paused, a.muted, b.paused, b.muted, q.paused, q.muted], [true, true, false, false, true, true]);
  env.journal.length = 0;
  media.select("a");                        // retour : A reprend, son et image
  assert.deepEqual(env.ops(), ["B:mute", "B:pause", "A:unmute", "A:play"]);
  env.journal.length = 0;
  media.select("t");                        // post texte : silence et pause
  assert.deepEqual(env.ops(), ["A:mute", "A:pause"]);
  env.journal.length = 0;
  media.select("b");
  media.select(null);                       // zone Actualiser / désélection : silence
  assert.deepEqual(env.ops(), ["B:unmute", "B:play", "B:mute", "B:pause"]);
  assert.ok([a, b, q].every((v) => v.paused && v.muted));
});

test("sélection : un seul démarrage par changement ; rendu, même post, geste et pause manuelle ne relancent pas", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  const b = new env.Video("B", { paused: true });
  media.register("a", a);
  media.register("b", b);
  media.select("a");
  env.flush(200);
  await tick();
  a.pause();                                // OK sur ❚❚ : pause manuelle
  env.flush(200);
  env.journal.length = 0;
  media.refresh();
  media.select("a");                        // re-rendu / focus des contrôles : même sélection
  media.setBlocked(true);
  media.setBlocked(false);
  env.gesture();
  env.flush(2000);
  await tick();
  assert.deepEqual(plays(env), [], "aucun play() tant que la sélection ne change pas");
  assert.equal(a.paused, true);
  media.select("b");
  media.select("a");
  assert.deepEqual(plays(env), ["B:play", "A:play"], "nouvelle sélection : nouveau démarrage");
});

test("sélection : sourdine volontaire respectée (démarre muette), le son revient seulement à la main", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  const b = new env.Video("B", { paused: true });
  media.register("a", a);
  media.register("b", b);
  media.select("a");
  env.flush(100);
  assert.deepEqual(media.toggleSound(), { postId: "a", muted: true });
  env.flush(200);
  media.select("b");
  env.journal.length = 0;
  media.select("a");
  env.flush(500);
  await tick();
  assert.deepEqual(env.ops(), ["B:mute", "B:pause", "A:play"], "A démarre sans démutage");
  assert.deepEqual([a.paused, a.muted, media.state().why], [false, true, "override"]);
  assert.deepEqual(media.toggleSound(), { postId: "a", muted: false });
  assert.equal(a.muted, false);
});

test("refus honnête : sans activation, play() refusé -> en pause, muet, aucun geste fabriqué ; un essai au premier vrai geste", async () => {
  const { env, media, logs } = setupPlay({ activated: false });
  const a = new env.Video("A", { paused: true });
  media.register("a", a);
  media.select("a");                        // chargement initial d'un fil vidéo
  await tick();
  env.flush(200);
  assert.deepEqual(env.ops(), ["A:unmute", "A:play", "A:play-refused", "A:mute"]);
  assert.deepEqual([a.paused, a.muted, media.state().why, media.state().audible], [true, true, "play-refused", false]);
  assert.ok(logs.some((l) => l.event === "media_play_refused" && l.why === "policy"));
  env.synthetic("keyup");                   // événement non fiable : pas de nouvel essai
  media.refresh();
  env.flush(1000);
  await tick();
  assert.equal(plays(env).length, 1);
  assert.equal(media.state().why, "play-refused");
  env.gesture("keyup");                     // premier geste légitime
  env.flush(200);
  await tick();
  assert.deepEqual(plays(env), ["A:play", "A:play"]);
  assert.deepEqual([a.paused, a.muted, media.state().why], [false, false, "audible"]);
  env.gesture("keyup");
  env.flush(200);
  await tick();
  assert.equal(plays(env).length, 2, "un seul nouvel essai");
});

test("défilement rapide : un play() interrompu par une sélection plus récente n'est pas un refus ; seule la dernière joue", async () => {
  const { env, media, logs } = setupPlay({ activated: true });
  const vs = ["A", "B", "C"].map((n) => new env.Video(n, { paused: true }));
  const rejects = [];
  for (const v of vs) {
    const real = v.play.bind(v);
    v.play = () => { real(); return new Promise((res, rej) => rejects.push(() => { const e = new Error("abort"); e.name = "AbortError"; rej(e); })); };
  }
  vs.forEach((v, i) => media.register("p" + i, v));
  media.select("p0");
  media.select("p1");
  media.select("p2");
  media.select("p1");
  for (const r of rejects.slice(0, 3)) { r(); }
  await tick();
  env.flush(300);
  assert.deepEqual(plays(env), ["A:play", "B:play", "C:play", "B:play"]);
  assert.deepEqual(vs.map((v) => [v.paused, v.muted]), [[true, true], [false, false], [true, true]]);
  assert.equal(media.state().why, "audible");
  assert.ok(!logs.some((l) => l.event === "media_play_refused"));
});

test("pagehide (playOnSelect) : chaque vidéo déclarée coupée et en pause, rien ne redémarre", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  media.register("a", a);
  media.select("a");
  env.flush(100);
  env.pagehide();
  assert.deepEqual([a.paused, a.muted], [true, true]);
  env.flush(1000);
  await tick();
  assert.equal(plays(env).length, 1);
});

test("sélection tardive : l'ancienne vidéo qui démarre après B est immédiatement remise en pause", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  const b = new env.Video("B", { paused: true });
  let finish;
  a.play = () => new Promise((resolve) => { finish = () => { a.startPlaying(); resolve(); }; });
  media.register("a", a);
  media.register("b", b);
  media.select("a");
  media.select("b");
  finish();
  await tick();
  env.flush(200);
  assert.deepEqual([a.paused, a.muted, b.paused, b.muted], [true, true, false, false]);
  assert.equal(media.state().selected, "b");
  a.startPlaying(); // événement retardé indépendant de la promesse
  env.flush();
  assert.equal(a.paused, true);
});

for (const mode of ["hidden", "blocked", "blur", "pagehide", "exit", "off"]) {
  test(`suspension ${mode} : pause, mute et rejet tardif sans altérer la sélection`, async () => {
    const { env, media, logs } = setupPlay({ activated: true });
    const a = new env.Video("A", { paused: true });
    let reject;
    const real = a.play.bind(a);
    a.play = () => { real(); return new Promise((_, r) => { reject = r; }); };
    const off = media.register("a", a);
    media.select("a");
    if (mode === "hidden") { env.setHidden(true); }
    if (mode === "blocked") { media.setBlocked(true); }
    if (mode === "blur") { env.win._fire({ type: "blur", target: env.win }); }
    if (mode === "pagehide") { env.pagehide(); }
    if (mode === "exit") { media.exit(); }
    if (mode === "off") { off(); }
    assert.deepEqual([a.paused, a.muted], [true, true]);
    const before = media.state();
    reject(Object.assign(new Error("late"), { name: "NotAllowedError" }));
    await tick();
    assert.deepEqual(media.state(), before);
    assert.equal(logs.some((e) => e.event === "media_play_refused"), false);
    if (mode === "hidden") { env.setHidden(false); }
    if (mode === "blocked") { media.setBlocked(false); }
    if (mode === "blur") { env.win._fire({ type: "focus", target: env.win }); }
    if (mode === "pagehide") { env.win._fire({ type: "pageshow", target: env.win }); }
    media.refresh();
    env.gesture();
    env.flush(500);
    assert.equal(a.paused, true, "retour et rendu ne relancent jamais la vidéo");
    assert.equal(plays(env).length, 1);
  });
}

test("retour visible : une résolution antérieure au masquage ne redémarre pas le lecteur", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  let finish;
  a.play = () => new Promise((resolve) => { finish = () => { a.startPlaying(); resolve(); }; });
  media.register("a", a);
  media.select("a");
  env.setHidden(true);
  env.setHidden(false);
  env.flush(100);
  finish();
  await tick();
  env.flush(200);
  assert.deepEqual([a.paused, a.muted], [true, true]);
});

test("pause manuelle : un rejet tardif ne devient pas un refus à réessayer", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  let reject;
  const real = a.play.bind(a);
  a.play = () => { real(); return new Promise((_, r) => { reject = r; }); };
  media.register("a", a);
  media.select("a");
  a.pause();
  env.flush(200);
  reject(new Error("aborted by pause"));
  await tick();
  assert.notEqual(media.state().why, "play-refused");
  env.gesture();
  env.flush(200);
  assert.equal(plays(env).length, 1);
});

test("fenêtre DOM : sourdine explicite conservée après off puis nouveau lecteur", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  const b = new env.Video("B", { paused: true });
  const off = media.register("a", a);
  media.register("b", b);
  media.select("a");
  a.externalMute(true); // retrait avant livraison de volumechange
  off();
  media.select("b");
  const replacement = new env.Video("A2", { paused: true });
  media.register("a", replacement);
  media.select("a");
  env.flush(200);
  await tick();
  assert.deepEqual([a.paused, a.muted, replacement.paused, replacement.muted], [true, true, false, true]);
  assert.equal(media.state().override, true);
  media.toggleSound();
  assert.equal(replacement.muted, false);
});

test("source : aucune écriture de volume, autoplay, permission ni réglage global ; un seul play(), dans start()", async () => {
  const fs = await import("node:fs");
  const code = fs.readFileSync(MOD, "utf8").split("\n").filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join("\n");
  for (const bad of [/\.volume\s*=[^=]/, /autoplay/i, /permissions/, /requestFullscreen/, /AudioContext/,
                     /\.click\(/, /dispatchEvent/, /localStorage/, /fetch\(/, /XMLHttpRequest/, /setSinkId/]) {
    assert.doesNotMatch(code, bad, String(bad));
  }
  assert.equal(code.split(".play(").length - 1, 1, "un seul appel play()");
  const startFn = code.slice(code.indexOf("function start("), code.indexOf("function onVolume("));
  assert.match(startFn, /v\.play\(\)/, "play() seulement dans start()");
  assert.match(code, /const playOnSelect = opts\.playOnSelect === true;/, "mode opt-in strict");
});
test("changer le focus de la carte au détail ne masque pas la fenêtre", async () => {
  const { env, media } = setupPlay({ activated: true });
  const a = new env.Video("A", { paused: true });
  media.register("a", a);
  media.select("a");
  await tick();
  env.win._fire({ type: "blur", target: a });
  env.win._fire({ type: "focus", target: {} });
  env.flush(200);
  assert.deepEqual([a.paused, a.muted], [false, false]);
  assert.deepEqual(plays(env), ["A:play"]);
});
