/* Harnais Node (sans navigateur) de la décision PURE de xsound.js : exécute le VRAI bloc « // <gate> » (ou celui d'un
 * mutant) sur une table de faits. Aucun DOM, aucun réseau. Usage : node x_autosound_harness.js <xsound.js>
 * Sortie : une ligne JSON { cas: true|false } (true = décision attendue). */
"use strict";
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const a = src.indexOf("// <gate>"), b = src.indexOf("// </gate>");
if (a < 0 || b < a) { throw new Error("bloc <gate> absent"); }
const ctx = vm.createContext({});
vm.runInContext(src.slice(a, b) + "\nthis.decide = decide;", ctx, { filename: "xsound-gate.js" });
const decide = ctx.decide;
const BASE = { feed: true, dialog: false, hidden: false, selected: 1, post: {}, key: "/u/status/1", selKey: "/u/status/1",
               videos: 1, cited: false, visible: 1, tracked: false, muted: true, override: false, foreign: false,
               activated: true };
const f = (o) => Object.assign({}, BASE, o);
const CASES = {
  ok: [f({}), "ok", true, true],
  ok_half_visible: [f({ visible: 0.5 }), "ok", true, true],
  ok_implicit_initial: [f({ selected: 0 }), "ok", true, true],
  no_feed: [f({ feed: false }), "page", false, false],
  dialog: [f({ dialog: true }), "page", false, false],
  hidden: [f({ hidden: true }), "page", false, false],
  two_selected: [f({ selected: 2 }), "ambiguous-post", false, false],
  no_post: [f({ post: null }), "no-post", false, false],
  no_key: [f({ key: null, selKey: null }), "recycled", false, false],
  recycled: [f({ key: "/u/status/2" }), "recycled", false, false],
  no_video: [f({ videos: 0 }), "no-video", false, false],
  cited_only: [f({ videos: 0, cited: true }), "cited", false, false],
  two_videos: [f({ videos: 2 }), "ambiguous-video", false, false],
  two_videos_cited: [f({ videos: 2, cited: true }), "ambiguous-video", false, false],
  offscreen_new: [f({ visible: 0.49 }), "offscreen", false, false],
  offscreen_nan: [f({ visible: NaN }), "offscreen", false, false],
  tracked_partly_visible: [f({ visible: 0.1, tracked: true }), "ok", true, true],
  tracked_gone: [f({ visible: 0, tracked: true }), "offscreen", false, false],
  already_audible: [f({ muted: false }), "audible", true, false],
  override: [f({ override: true }), "override", true, false],
  background: [f({ foreign: true }), "background", true, false],
  no_activation: [f({ activated: false }), "policy", true, false],
  no_activation_page_first: [f({ activated: false, dialog: true }), "page", false, false]
};
const out = {};
for (const [name, [facts, why, track, unmute]] of Object.entries(CASES)) {
  const d = decide(facts);
  out[name] = !!d && d.why === why && d.track === track && d.unmute === unmute;
}
process.stdout.write(JSON.stringify(out) + "\n");
