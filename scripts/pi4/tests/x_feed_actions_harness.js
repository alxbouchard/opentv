/* Harnais Node (sans navigateur) de la SÉLECTION des actions J'aime / Enregistrer du fil : exécute les VRAIES
 * fonctions de x.js (extraites par nom, évaluées dans un contexte vm) sur un DOM factice minimal (arbre, sélecteurs
 * d'attributs simples, visibilité déclarée par attribut de test) et rend, pour chaque variante, la liste des boutons
 * atteignables par → (actions(post)), plus rowOf/splitRow pour les variantes qui les visent. Aucun réseau, aucun
 * navigateur, aucune touche : ne prouve NI l'activation native NI la géométrie (voir e2e_x_feed.js, mode « kinds »).
 * Usage : node x_feed_actions_harness.js <x.js>   Sortie : UNE ligne JSON { variante: [data-id…] }. */
"use strict";
const fs = require("fs");
const vm = require("vm");

const SRC = fs.readFileSync(process.argv[2], "utf8");
const FUNCS = ["ownerPost", "own", "rowOf", "shown", "usable", "actionBar", "nativeAction", "splitRow", "actions",
               "kindOf", "muteLabel", "quotedMedia", "soundTarget", "nativeMute"];
const CONSTS = ["ACTIONS_MAX", "POST_SEL", "ACTION_TESTIDS", "ACTION_SEL", "MUTE_RE"];
// absentes d'un x.js antérieur (témoin d9500d1) : sortie null pour ce qui en dépend, jamais un faux succès
const OPTIONAL = new Set(["nativeAction", "splitRow", "kindOf", "muteLabel", "quotedMedia", "soundTarget", "nativeMute",
                          "MUTE_RE"]);   // bouton son (variantes sans vidéo : aucun ajout attendu)

function extractFunction(name) {
  const m = new RegExp("\\n\\s*function " + name + "\\(").exec(SRC);
  if (!m) { if (OPTIONAL.has(name)) { return ""; } throw new Error("fonction absente : " + name); }
  let i = SRC.indexOf("{", m.index + m[0].length), depth = 0;
  const start = m.index;
  for (; i < SRC.length; i++) {
    if (SRC[i] === "{") { depth++; } else if (SRC[i] === "}" && --depth === 0) { return SRC.slice(start, i + 1); }
  }
  throw new Error("fonction non fermée : " + name);
}
function extractConst(name) {
  const m = new RegExp("\\n\\s*const " + name + " = [^\\n]*;").exec(SRC);
  if (!m) { if (OPTIONAL.has(name)) { return ""; } throw new Error("constante absente : " + name); }
  return m[0];
}

// ---- sélecteurs : listes de composés « tag[attr=val][attr] » (les seuls que ces fonctions emploient)
function parseSel(sel) {
  return sel.split(",").map((s) => s.trim()).filter(Boolean).map((s) => {
    const m = /^([a-z]+)?((?:\[[^\]]+\])*)$/i.exec(s);
    if (!m) { throw new Error("sélecteur non géré : " + s); }
    const parts = [], re = /\[([a-z-]+)(?:=["']?([^"'\]]*)["']?)?\]/gi;
    let p;
    while ((p = re.exec(m[2]))) { parts.push({ name: p[1], value: p[2] }); }
    return { tag: m[1] ? m[1].toUpperCase() : null, parts };
  });
}
function matchOne(el, c) {
  if (c.tag && el.tagName !== c.tag) { return false; }
  return c.parts.every((p) => el.attrs.has(p.name) && (p.value === undefined || el.attrs.get(p.name) === p.value));
}
class El {
  constructor(tag, attrs, kids) {
    this.tagName = tag.toUpperCase();
    this.attrs = new Map(Object.entries(attrs || {}));
    this.children = [];
    this.parentElement = null;
    this.nodeType = 1;
    for (const k of kids || []) { k.parentElement = this; this.children.push(k); }
  }
  getAttribute(n) { return this.attrs.has(n) ? this.attrs.get(n) : null; }
  hasAttribute(n) { return this.attrs.has(n); }
  matches(sel) { return parseSel(sel).some((c) => matchOne(this, c)); }
  closest(sel) { for (let e = this; e; e = e.parentElement) { if (e.matches(sel)) { return e; } } return null; }
  descendants() { const out = []; const walk = (e) => { for (const k of e.children) { out.push(k); walk(k); } }; walk(this); return out; }
  querySelectorAll(sel) { return this.descendants().filter((e) => e.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  contains(o) { for (let e = o; e; e = e.parentElement) { if (e === this) { return true; } } return false; }
  get isConnected() { let e = this; while (e.parentElement) { e = e.parentElement; } return e.tagName === "HTML"; }
  get disabled() { return this.tagName === "BUTTON" && this.attrs.has("disabled"); }
  get type() {
    if (this.tagName !== "BUTTON") { return undefined; }
    const t = (this.getAttribute("type") || "").toLowerCase();
    return t === "button" || t === "reset" ? t : "submit";
  }
  get form() { const f = this.parentElement && this.parentElement.closest("form"); return this.tagName === "BUTTON" ? f : undefined; }
  // visibilité DÉCLARÉE par la fixture : data-box="0" (aucune boîte : display:none), data-vis="0" (opacity 0 /
  // visibility:hidden : boîte présente mais invisible) ; héritées des ancêtres comme dans Chromium
  getBoundingClientRect() {
    for (let e = this; e; e = e.parentElement) { if (e.getAttribute("data-box") === "0") { return { width: 0, height: 0 }; } }
    return { width: 40, height: 30 };
  }
  checkVisibility() {
    for (let e = this; e; e = e.parentElement) { if (e.getAttribute("data-vis") === "0") { return false; } }
    return true;
  }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs, kids);
const btn = (id, testid, extra) => h("button", Object.assign({ "data-id": id, "data-testid": testid, type: "button" }, extra || {}));
const group = (attrs, ...kids) => h("div", Object.assign({ role: "group" }, attrs || {}), ...kids);
const article = (id, ...kids) => h("article", { "data-testid": "tweet", "data-id": id }, ...kids);
const quoted = (id, ...kids) => h("div", { role: "link" }, article(id, ...kids));

const variants = {
  flat: () => article("p", group({}, btn("like", "like"), h("div", {}, btn("bm", "bookmark")))),
  nested: () => article("p", group({}, group({}, btn("like", "like")), quoted("q", group({}, btn("qlike", "like"))),
                                     btn("bm", "bookmark"))),
  media_flat: () => article("p", group({}, h("video", {}), btn("like", "like"), btn("bm", "bookmark"))),
  split: () => article("p", group({}, btn("like", "like")), group({}, btn("bm", "bookmark"))),
  split_states: () => article("p", group({}, btn("bm", "removeBookmark")), group({}, btn("like", "unlike"))),
  split_quoted: () => article("p", group({}, btn("like", "like")),
                              group({}, btn("bm", "bookmark"), quoted("q", group({}, btn("qbm", "bookmark"))))),
  split_quoted_only: () => article("p", group({}, btn("like", "like")), quoted("q", group({}, btn("qbm", "bookmark")))),
  // post cité DANS un groupe propre, sans Enregistrer propre : jamais son bouton à la place
  split_quoted_in_group: () => article("p", group({}, btn("like", "like")),
                                       group({}, quoted("q", group({}, btn("qbm", "bookmark"))))),
  split_same_kind: () => article("p", group({}, btn("like", "like")), group({}, btn("like2", "unlike"))),
  split_three: () => article("p", group({}, btn("like", "like")), group({}, btn("bm", "bookmark")),
                             group({}, btn("like2", "like"))),
  split_ungrouped_third: () => article("p", group({}, btn("like", "like")), group({}, btn("bm", "bookmark")),
                                       btn("like2", "like")),
  split_div: () => article("p", group({}, h("div", { role: "button", tabindex: "0", "data-testid": "like", "data-id": "like" })),
                           group({}, btn("bm", "bookmark"))),
  split_link: () => article("p", group({}, h("a", { href: "/i/like", "data-testid": "like", "data-id": "like" })),
                            group({}, btn("bm", "bookmark"))),
  split_submit: () => article("p", h("form", {}, group({}, btn("like", "like", { type: "submit" }))),
                              group({}, btn("bm", "bookmark"))),
  split_notype: () => article("p", group({}, btn("like", "like", { type: null })), group({}, btn("bm", "bookmark"))),
  split_hidden_third: () => article("p", group({}, btn("like", "like")), group({}, btn("bm", "bookmark")),
                                    group({ "aria-hidden": "true" }, btn("like2", "like"))),
  split_hidden_pair: () => article("p", group({}, btn("like", "like")), group({ hidden: "" }, btn("bm", "bookmark")),
                                   group({ "data-vis": "0" }, btn("bm2", "bookmark")),
                                   group({ "data-box": "0" }, btn("bm3", "bookmark"))),
  split_disabled: () => article("p", group({}, btn("like", "like")), group({}, btn("bm", "bookmark", { disabled: "" }))),
  split_inert: () => article("p", group({}, btn("like", "like")), group({ inert: "" }, btn("bm", "bookmark"))),
  ungrouped_pair: () => article("p", btn("like", "like"), btn("bm", "bookmark")),
};

const ctx = { console };
vm.createContext(ctx);
const prelude = CONSTS.map(extractConst).join("\n") + "\n" + FUNCS.map(extractFunction).join("\n") +
  "\nthis.__f = { " + FUNCS.map((n) => n + ": typeof " + n + " === \"function\" ? " + n + " : null").join(", ") + " };";
vm.runInContext(prelude, ctx);
const F = ctx.__f;
const ids = (list) => list.map((b) => b.getAttribute("data-id"));
const out = {};
for (const [name, make] of Object.entries(variants)) {
  const post = make();
  h("html", {}, h("body", {}, h("div", { "data-testid": "primaryColumn" }, post)));
  const row = F.rowOf(post);
  out[name] = { actions: ids(F.actions(post)), row: !!row, split: F.splitRow ? ids(F.splitRow(post)) : null };
}
// splitRow n'est JAMAIS un repli quand un groupe commun existe, même si rowOf est court-circuité (défense en
// profondeur contre une régression de la rangée : les boutons d'un groupe mixte restent l'affaire de rowOf)
out.common_direct = { split: F.splitRow ? ids(F.splitRow(variants.flat())) : null };
const det = variants.split();
h("html", {}, h("body", {}, det));
det.parentElement.children = [];   // post détaché : rien
det.parentElement = null;
out.detached = { actions: ids(F.actions(det)) };
process.stdout.write(JSON.stringify(out) + "\n");
