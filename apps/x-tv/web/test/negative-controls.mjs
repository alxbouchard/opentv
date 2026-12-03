// Negative controls for the assembled client: each mutation is applied to a DISPOSABLE copy of
// apps/x-tv/web (never to the checkout) and the unchanged e2e.mjs is run on it. Every mutant
// must make the e2e fail; the original copy must pass first.
//   PLAYWRIGHT=... CHROME=... node apps/x-tv/web/test/negative-controls.mjs [name-filter]
// Run under the shared Chromium lock (one e2e at a time).
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const MUTANTS = [
  ['media.mjs supprimé (module désactivé)', 'media.mjs', null, null],
  ['repli silencieux : contrôleur inerte à la place de media.mjs', 'app.mjs',
    'const newController = () => createMediaController({ window, document, onChange: queueRender, playOnSelect: true });',
    'const newController = () => ({ register: () => () => {}, select() {}, setBlocked() {}, refresh() {}, toggleSound() { return null; }, state: () => ({}), exit: () => ({}) });'],
  ['sélection jamais transmise au contrôleur', 'app.mjs',
    'if (sel !== mSel) { mSel = sel; media.select(sel); } else media.refresh();', 'media.refresh();'],
  ['lecteur seulement dans le détail (pas dans le fil)', 'app.mjs',
    'else if (!(detailSlot && rec.el.parentNode === detailSlot)) box.append(rec.el);', 'else if (false) box.append(rec.el);'],
  ['sélection sans démarrage (playOnSelect absent)', 'app.mjs', 'onChange: queueRender, playOnSelect: true });', 'onChange: queueRender });'],
  ['précédente coupée mais pas mise en pause', 'media.mjs',
    'if (!el.paused) { try { el.pause(); } catch (e) { /* élément détaché */ } emit(', 'if (false) { try { el.pause(); } catch (e) { /* élément détaché */ } emit('],
  ['redémarrage à chaque rendu (pause manuelle ignorée)', 'media.mjs',
    'if (playOnSelect && owed != null && owed === selected && d.track && f.video) {', 'if (playOnSelect && selected != null && d.track && f.video && f.video.paused) {'],
  ['refus : aucun nouvel essai au premier geste réel', 'media.mjs',
    'if (refused && refused.seq === selSeq && refused.post === selected) { refused = null; owed = selected; }', ''],
  ['refus : repli en lecture muette', 'media.mjs',
    'setMuted(v, true);\n      managed.delete(v);\n      refused = { post, seq };', 'setMuted(v, true); v.play();\n      managed.delete(v);\n      refused = { post, seq };'],
  ['sourdine volontaire ignorée au démarrage', 'media.mjs', 'const sound = !overrides.has(post);', 'const sound = true;'],
  ['Quitter X recrée des lecteurs', 'app.mjs', "if (closed) return { el: null, url: p.media.url, off: () => {}, closed: true };", ''],
  ['détail : autre élément que celui du fil', 'app.mjs',
    'else if (rec && rec.el) slot.append(rec.el); // synchronous move: no pause',
    "else if (rec && rec.el) { const c = document.createElement('video'); c.src = rec.url; c.muted = true; slot.append(c); }"],
  ['Actualiser recrée les lecteurs', 'app.mjs',
    'if (rec && rec.url !== p.media.url) { dropPlayer(p.id); rec = null; }', 'if (rec) { dropPlayer(p.id); rec = null; }'],
  ['sortie sans handoff', 'app.mjs', 'lastExit = media.exit({ handoff: true });', 'lastExit = media.exit();'],
  ['question de sortie : son non bloqué', 'app.mjs',
    'if (blocked !== mBlocked) { mBlocked = blocked; media.setBlocked(blocked); }', ''],
  ['bouton Son sans effet', 'app.mjs', '    media.toggleSound();\n', '\n'],
  ['maintien OK : répétitions acceptées', 'app.mjs', 'if (e.repeat || okHeld) return;', 'if (false) return;'],
  ['capacité : valeur « truthy » acceptée', 'model.mjs', "out[k] = v === true ? 'on'", "out[k] = v ? 'on'"],
  ['capacité ignorée à l’envoi', 'model.mjs', "if (cap !== 'on') return { go: false, reason: 'off' };", ''],
  ['aide annonce une action fermée', 'app.mjs',
    ".filter((c) => !KINDS.includes(c) || caps[c] === 'on')", '.filter(() => true)'],
];

function copyWeb(dir) {
  const dst = path.join(dir, 'apps', 'x-tv', 'web'); // same depth as the repo: SHOT_DIR check stays meaningful
  fs.cpSync(WEB, dst, { recursive: true });
  // the fixture mirrors the « X · Essai » route from these two pieces of scripts/pi4
  const pi4 = path.resolve(WEB, '../../../scripts/pi4');
  fs.cpSync(path.join(pi4, 'ui', 'x-trial'), path.join(dir, 'scripts', 'pi4', 'ui', 'x-trial'), { recursive: true });
  fs.mkdirSync(path.join(dir, 'scripts', 'pi4', 'opentv_pi'), { recursive: true });
  fs.copyFileSync(path.join(pi4, 'opentv_pi', 'xtrial.py'), path.join(dir, 'scripts', 'pi4', 'opentv_pi', 'xtrial.py'));
  return dst;
}

function runE2e(web) {
  const r = spawnSync(process.execPath, [path.join(web, 'test', 'e2e.mjs')], {
    encoding: 'utf8', env: process.env, timeout: 300000,
  });
  const out = `${r.stdout}\n${r.stderr}`;
  const first = out.split('\n').find((l) => /AssertionError|Error|Timeout|timeout:/.test(l)) || '';
  return { status: r.status, passed: (out.match(/ ✔ /g) || []).length, first: first.trim().slice(0, 200) };
}

const filter = process.argv[2] || '';
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'otx-neg-'));
let bad = 0;
try {
  const base = runE2e(copyWeb(path.join(root, 'base')));
  console.log(`${base.status === 0 ? 'ok    ' : 'ÉCHEC '} original (copie) : ${base.passed} vérifications`);
  if (base.status !== 0) { console.log(base.first); process.exit(2); }
  MUTANTS.forEach(([name, file, from, to], i) => {
    if (filter && !filter.split('|').some((f) => name.includes(f))) return; // `a|b` = several names
    const web = copyWeb(path.join(root, `m${i}`));
    const f = path.join(web, file);
    if (from === null) fs.rmSync(f);
    else {
      const src = fs.readFileSync(f, 'utf8');
      const n = src.split(from).length - 1;
      if (n !== 1) { console.log(`MUTANT INVALIDE (${n} occurrences) : ${name}`); bad += 1; return; }
      fs.writeFileSync(f, src.replace(from, to));
    }
    const r = runE2e(web);
    if (r.status === 0) bad += 1;
    console.log(`${r.status !== 0 ? 'tué  ' : 'SURVIT'} ${name} — après ${r.passed} vérifications ${r.first ? `· ${r.first}` : ''}`);
  });
} finally {
  fs.rmSync(root, { recursive: true, force: true });
}
console.log(bad ? `${bad} mutant(s) non tué(s) ou invalide(s)` : 'tous les mutants tués');
process.exit(bad ? 1 : 0);
