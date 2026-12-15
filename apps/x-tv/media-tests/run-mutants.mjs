// Mutants de media.mjs : chaque garde doit être porteuse. Chaque mutant est écrit dans un dossier temporaire et la
// suite Node (media.test.mjs) est rejouée dessus ; elle DOIT échouer. Avec --browser, les mutants marqués `browser`
// sont aussi rejoués dans le vrai Chromium (browser.test.mjs), qui doit échouer lui aussi.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC = path.join(HERE, "..", "web", "media.mjs");
const original = fs.readFileSync(SRC, "utf8");

const MUTANTS = [
  ["bascule : précédente jamais coupée", "if (cur && (!d.track || cur.el !== f.video || cur.post !== selected)) { release(d.why); cut = true; }", "if (false) { cut = true; }", true],
  ["bascule : faits non relus après la coupure", "if (cut) { f = facts(); d = decide(f); }", "", false],
  ["politique : activation ignorée", 'if (!f.activated) { return { why: "policy"', 'if (false) { return { why: "policy"', false],
  ["geste manuel : choix ignoré par decide", 'if (f.override) { return { why: "override"', 'if (false) { return { why: "override"', true],
  ["arrêt : vidéo en pause démutée", 'if (f.paused) { return { why: "paused"', 'if (false) { return { why: "paused"', true],
  ["ambiguïté : plusieurs vidéos propres admises", "if (f.own !== 1) {\n    return", "if (f.own < 1) {\n    return", false],
  ["citation : vidéo citée traitée comme propre", 'if (m.role === "own") { own.push(el); }', "own.push(el);", true],
  ["geste manuel extérieur non retenu", 'if (t.muted && cur.on) { cur.on = false; managed.delete(t); remember(cur.post);', 'if (t.muted && cur.on) { cur.on = false; managed.delete(t);', true],
  ["course : coupure manuelle avant départ oubliée", "if (c.on && c.el.muted) { remember(c.post);", "if (c.on && c.el.muted) { (c.post);", false],
  ["politique : pas de re-coupure si Chromium met en pause", "if (v.paused) {\n        cur.on = false;", "if (false) {\n        cur.on = false;", false],
  ["politique : geste réel ne réarme pas", "for (const el of reg.keys()) { policyPaused.delete(el); }", "", false],
  ["visibilité : seuil ignoré", "f.visible >= VISIBLE_MIN", "f.visible >= 0", false],
  ["autre son : refus ignoré", 'if (f.foreign) { return { why: "foreign"', 'if (false) { return { why: "foreign"', false],
  ["page masquée ignorée", "if (f.hidden || f.blocked) { return", "if (f.blocked) { return", false],
  ["modale ignorée", "if (f.hidden || f.blocked) { return", "if (f.hidden) { return", false],
  ["recyclage : re-déclaration ne coupe pas", 'if (prev && (prev.post !== post || prev.role !== role) && cur && cur.el === el) { release("re-registered"); }', "", false],
  ["pagehide sans effet", 'release("pagehide");', "", false],
  ["bouton son : choix non retenu", "if (muted) { cur.on = false; managed.delete(v); remember(selected);", "if (muted) { cur.on = false; managed.delete(v);", true],
  ["sortie : écouteurs laissés", "for (const [t, n, fn, o] of listeners) { t.removeEventListener(n, fn, o); }", "", false],
  ["sortie Regarder : vidéos non déchargées", 'el.removeAttribute("src");', "", true],
  // node seulement : dans un vrai navigateur, load() met déjà l'élément en pause (mutant équivalent, mesuré)
  ["sortie Regarder : pas de pause", `try { el.pause(); } catch (e) { /* déjà arrêtée */ }\n          el.removeAttribute`, "el.removeAttribute", false],
  ["sortie : son laissé actif", "if (!el.muted) { setMuted(el, true); muted += 1; }", "", true],
  ["force la lecture", "setMuted(v, false);\n      cur.on = true;", "setMuted(v, false); v.play();\n      cur.on = true;", false],
  // mode playOnSelect (client X autonome)
  ["playOnSelect : mode actif par défaut", "const playOnSelect = opts.playOnSelect === true;", "const playOnSelect = opts.playOnSelect !== false;", false],
  ["playOnSelect : précédente non mise en pause", "if (!el.paused) { try { el.pause(); } catch (e) { /* élément détaché */ } emit(", "if (false) { try { el.pause(); } catch (e) { /* élément détaché */ } emit(", false],
  // Removing select's cut alone is equivalent now: evaluate and start both guard it too.
  // Force an actual premature start and require the ordered event journal to catch it.
  ["playOnSelect : nouvelle démarrée avant la coupure", 'silenceAll(vs && vs.own.length === 1 ? vs.own[0] : null, "select");',
    'if (vs && vs.own.length === 1 && cur && !cur.el.paused) { vs.own[0].play().catch(() => {}); } silenceAll(vs && vs.own.length === 1 ? vs.own[0] : null, "select");', false],
  ["playOnSelect : blur enfant traité comme une sortie de fenêtre", "if (e.target === win && playOnSelect)", "if (playOnSelect)", false],
  ["playOnSelect : redémarrage sur rendu", "if (playOnSelect && owed != null && owed === selected && d.track && f.video) {", "if (playOnSelect && selected != null && d.track && f.video && f.video.paused) {", false],
  ["playOnSelect : refus non signalé", "refused = { post, seq };\n      lastWhy = \"play-refused\";", "lastWhy = \"paused\";", false],
  ["playOnSelect : pas de nouvel essai au geste", "if (refused && refused.seq === selSeq && refused.post === selected) { refused = null; owed = selected; }", "", false],
  ["playOnSelect : geste synthétique accepté", "function onGesture(e) {\n    if (!e.isTrusted) { return; }", "function onGesture(e) {", false],
  ["playOnSelect : abandon pris pour un refus", "if (exited || seq !== selSeq || selected !== post || reg.get(v)?.post !== post || !cur || cur.el !== v) { return; }", "if (exited) { return; }", false],
  ["playOnSelect : sourdine volontaire ignorée", "const sound = !overrides.has(post);", "const sound = true;", false],
  ["playOnSelect : pagehide sans pause", "if (playOnSelect) { owed = null; silenceAll(null, \"pagehide\"); }", "", false],
];

const browser = process.argv.includes("--browser");
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "otvx-mut-"));
let bad = 0;
try {
  const base = spawnSync(process.execPath, ["--test", path.join(HERE, "media.test.mjs")], { encoding: "utf8" });
  if (base.status !== 0) { console.log("ÉCHEC : la suite échoue sur l'original"); process.exit(2); }
  for (const [name, from, to, inBrowser] of MUTANTS) {
    const n = original.split(from).length - 1;
    if (n !== 1) { console.log(`MUTANT INVALIDE (${n} occurrences) : ${name}`); bad += 1; continue; }
    const f = path.join(dir, "media.mjs");
    fs.writeFileSync(f, original.replace(from, to));
    const env = { ...process.env, MEDIA_MODULE: f };
    const r = spawnSync(process.execPath, ["--test", path.join(HERE, "media.test.mjs")], { encoding: "utf8", env });
    let line = `${r.status !== 0 ? "tué " : "SURVIT"} node    : ${name}`;
    if (r.status === 0) { bad += 1; }
    if (browser && inBrowser) {
      const b = spawnSync(process.execPath, ["--test", path.join(HERE, "browser.test.mjs")], { encoding: "utf8", env, timeout: 180000 });
      const skipped = /# skipped 1|ℹ skipped 1/.test(b.stdout);
      line += ` | navigateur : ${skipped ? "SAUTÉ" : b.status !== 0 ? "tué" : "SURVIT"}`;
      if (b.status === 0 || skipped) { bad += 1; }
    }
    console.log(line);
  }
} finally {
  fs.rmSync(dir, { recursive: true, force: true });
}
console.log(bad ? `${bad} mutant(s) non tué(s) ou invalide(s)` : `tous les mutants tués (${MUTANTS.length})`);
process.exit(bad ? 1 : 0);