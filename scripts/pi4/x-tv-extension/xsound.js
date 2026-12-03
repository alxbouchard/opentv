/* OpenTV X TV Mode — son AUTOMATIQUE de la vidéo courante (module autonome, cadre principal seulement).
 *
 * Exigence d'Alex (remplace l'activation post par post de 0.7.25) : en parcourant le fil à la télécommande, la vidéo
 * du post COURANT a le son, sans OK. Portée : UNE seule vidéo à la fois.
 *  - Post courant = l'UNIQUE post de premier niveau portant l'anneau de sélection de x.js (« otvx-focus », posé
 *    seulement sur une touche réelle) ; avant toute sélection de ce document : le premier post visible (celui que le
 *    premier ↓ choisira). Le mode actions (→ J'aime / Enregistrer / bouton son) garde le même post courant.
 *  - Vidéo courante = l'UNIQUE <video> propre du post (jamais celle d'un post cité), rendue, au moins à moitié dans
 *    l'écran (plus haute que l'écran : en couvrant au moins la moitié). Zéro ou plusieurs : rien (aucun choix au
 *    rang). Arrivée tardive (X charge le lecteur après la sélection) ou lecteur remplacé dans le MÊME post :
 *    réévaluée. Post recyclé par X (permalien changé sous l'anneau), fenêtre modale, page masquée, vidéo hors
 *    écran : refus, et la vidéo gérée est re-coupée.
 *  - Seule écriture : « muted » de CETTE vidéo. Jamais play(), pause(), volume, clic, événement forgé, API de compte,
 *    drapeau ni réglage global. Vidéo en pause : préparée (son actif) sans être lancée.
 *  - Politique de lecture automatique de Chromium respectée, jamais contournée : le son n'est activé que si le
 *    document a déjà reçu un geste réel (navigator.userActivation.hasBeenActive : les flèches de la télécommande en
 *    sont un). Sans geste : la vidéo reste muette (Chromium la mettrait en pause). Si Chromium met malgré tout la
 *    vidéo en pause au moment de l'activation, le son est re-coupé et rien d'autre n'est tenté (aucune relance).
 *  - Changement de post courant (↑ ↓) : la vidéo précédemment gérée est re-coupée AVANT que la suivante ait le son.
 *    Une autre vidéo déjà audible (son mis par X ou ailleurs) : refus, jamais deux sons.
 *  - Choix manuel : si le son de la vidéo gérée est coupé par autre chose que ce module (bouton son natif de X à OK,
 *    repli de x.js, ou X lui-même), ce post reste muet tant que la page vit (jamais de lutte) ; son remis à la main :
 *    de nouveau géré (re-coupé en quittant le post).
 */
(() => {
  "use strict";
  if (window.top !== window) { return; }
  const POST_SEL = 'article[data-testid="tweet"]';
  const COLUMN_SEL = '[data-testid="primaryColumn"]';
  const FOCUS_CLASS = "otvx-focus";
  const PERMALINK_RE = /^\/[A-Za-z0-9_]{1,15}\/status\/[0-9]{1,25}$/;
  const POSTS_MAX = 200;
  const OVERRIDES_MAX = 200;
  const SETTLE_MS = 120;
  const NAV = window.__otvxNav || null;

  // <gate> — décision PURE (aucun DOM) : faits -> { why, track, unmute }. track : vidéo retenue comme courante
  // (re-coupée à la transition) ; unmute : activer son son maintenant.
  const VISIBLE_MIN = 0.5;
  function decide(f) {
    if (!f.feed || f.dialog || f.hidden) { return { why: "page", track: false, unmute: false }; }
    if (f.selected > 1) { return { why: "ambiguous-post", track: false, unmute: false }; }
    if (!f.post) { return { why: "no-post", track: false, unmute: false }; }
    if (!f.key || f.key !== f.selKey) { return { why: "recycled", track: false, unmute: false }; }
    if (f.videos !== 1) {
      return { why: f.videos > 1 ? "ambiguous-video" : f.cited ? "cited" : "no-video", track: false, unmute: false };
    }
    // hystérésis : la vidéo déjà gérée garde son statut tant qu'une partie reste à l'écran (→ vers une rangée
    // d'actions plus bas, lecture d'un post long) ; une nouvelle vidéo doit être au moins à moitié visible
    if (!(f.tracked ? f.visible > 0 : f.visible >= VISIBLE_MIN)) { return { why: "offscreen", track: false, unmute: false }; }
    if (!f.muted) { return { why: "audible", track: true, unmute: false }; }
    if (f.override) { return { why: "override", track: true, unmute: false }; }
    if (f.foreign) { return { why: "background", track: true, unmute: false }; }
    if (!f.activated) { return { why: "policy", track: true, unmute: false }; }
    return { why: "ok", track: true, unmute: true };
  }
  // </gate>

  let cur = null;                  // { el, key, on } : vidéo courante gérée ; on = son vu actif pendant le suivi
  let everSelected = false;        // une sélection x.js a existé dans ce document : plus de « premier post visible »
  let timer = 0;
  const selKeys = new WeakMap();   // post -> permalien au moment où il est devenu courant (recyclage = refus)
  const managed = new WeakSet();   // vidéos dont ce module a activé le son (re-coupées si elles sonnent ailleurs)
  const overrides = new Set();     // permaliens rendus muets à la main (borné, ordre d'insertion)

  function ownerPost(el) { return el && el.closest ? el.closest(POST_SEL) : null; }
  function topLevel(p) { return !p.parentElement || !p.parentElement.closest(POST_SEL); }
  function own(post, sel) { return Array.from(post.querySelectorAll(sel)).filter((x) => ownerPost(x) === post); }
  function shown(el) { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; }
  function permalink(post) {   // même règle que x.js : lien horodaté propre au post, même origine, format exact
    const a = own(post, 'a[href*="/status/"]').find((x) => x.querySelector("time")) || null;
    if (!a) { return null; }
    let u = null;
    try { u = new URL(a.getAttribute("href"), location.origin); } catch (e) { return null; }
    return u.origin === location.origin && PERMALINK_RE.test(u.pathname) ? u.pathname : null;
  }
  function quotedMedia(post, node) {   // même règle que x.js : bloc portant son propre auteur = post cité
    const head = post.querySelector('[data-testid="User-Name"]');
    for (let e = node.parentElement; e && e !== post; e = e.parentElement) {
      if (!(head && e.contains(head)) && e.querySelector('[data-testid="User-Name"]')) { return true; }
    }
    return false;
  }
  function ownVideos(post) {   // mêmes filtres que soundTarget de x.js (vidéo propre, rendue, hors post cité)
    const all = own(post, "video").filter((v) => shown(v) && !v.closest("[hidden], [inert]") &&
      (typeof v.checkVisibility !== "function" || v.checkVisibility({ visibilityProperty: true })));
    const mine = all.filter((v) => !quotedMedia(post, v));
    return { mine: mine, cited: all.length > mine.length || post.querySelectorAll(POST_SEL + " video").length > 0 };
  }
  // part visible de ce que l'écran PEUT montrer de la vidéo : une vidéo plus haute (ou large) que l'écran — portrait
  // 9:16 dans la colonne élargie — est rapportée à l'écran, sinon elle n'atteindrait jamais la moitié (aucun son)
  function visibleFraction(el) {
    const r = el.getBoundingClientRect();
    const w = Math.min(r.right, innerWidth) - Math.max(r.left, 0);
    const h = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
    const fit = Math.min(r.width, innerWidth) * Math.min(r.height, innerHeight);
    return r.width > 0 && r.height > 0 && w > 0 && h > 0 && fit > 0 ? (w * h) / fit : 0;
  }
  function posts(col) {
    return Array.from(col.querySelectorAll(POST_SEL)).filter(topLevel).slice(0, POSTS_MAX)
      .filter((p) => !NAV || NAV.renderedPost(p));
  }
  function audible(v) { return !v.muted && !v.paused && v.volume > 0; }

  function facts() {
    const col = document.querySelector(COLUMN_SEL);
    const f = { feed: !!col && !!NAV && NAV.feedReady(), dialog: !!NAV && NAV.dialog(),
                hidden: document.visibilityState !== "visible", selected: 0, post: null, key: null, selKey: null,
                videos: 0, cited: false, video: null, visible: 0, tracked: false, muted: true, override: false, foreign: false,
                activated: !!navigator.userActivation && navigator.userActivation.hasBeenActive };
    if (!f.feed) { return f; }
    const sel = Array.from(col.querySelectorAll(POST_SEL + "." + FOCUS_CLASS)).filter(topLevel);
    f.selected = sel.length;
    if (sel.length) { everSelected = true; }
    let post = sel.length === 1 ? sel[0] : null;
    if (!post && !sel.length && !everSelected) {   // avant toute sélection : le post que le premier ↓ choisira
      const list = posts(col);
      post = list.find((p) => p.getBoundingClientRect().bottom > 80) || list[0] || null;
    }
    if (!post || (NAV && !NAV.renderedPost(post))) { return f; }
    f.post = post;
    f.key = permalink(post);
    if (!selKeys.has(post)) { selKeys.set(post, f.key); }
    f.selKey = selKeys.get(post);
    const vs = ownVideos(post);
    f.videos = vs.mine.length;
    f.cited = vs.cited;
    if (f.videos !== 1) { return f; }
    const v = vs.mine[0];
    f.video = v;
    f.visible = visibleFraction(v);
    f.tracked = !!cur && cur.el === v && cur.key === f.key;
    f.muted = v.muted;
    f.override = !!f.key && overrides.has(f.key);
    f.foreign = Array.from(document.querySelectorAll("video")).some((o) => o !== v && audible(o));
    return f;
  }

  function release() {   // la vidéo gérée n'est plus la vidéo courante : son coupé (jamais mise en pause)
    const c = cur;
    cur = null;
    if (c && !c.el.muted) { c.el.muted = true; }
  }
  function remember(key) {
    if (!key) { return; }
    overrides.delete(key);
    overrides.add(key);
    while (overrides.size > OVERRIDES_MAX) { overrides.delete(overrides.values().next().value); }
  }
  function evaluate() {
    clearTimeout(timer);
    timer = 0;
    const f = facts();
    const d = decide(f);
    if (cur && (!d.track || cur.el !== f.video || cur.key !== f.key)) { release(); }
    // vidéos déjà gérées qui sonnent encore hors de la position courante (nœud recyclé, réinséré) : re-coupées
    const keep = d.track ? f.video : null;
    for (const o of Array.from(document.querySelectorAll("video"))) {
      if (managed.has(o) && o !== keep && audible(o)) { o.muted = true; }
    }
    if (!d.track) { return; }
    if (!cur) { cur = { el: f.video, key: f.key, on: !f.video.muted }; }
    if (d.unmute && decide(facts()).unmute) {   // faits relus juste avant l'unique écriture « son actif »
      const v = cur.el;
      const wasPlaying = !v.paused;
      v.muted = false;
      cur.on = true;
      managed.add(v);
      // Chromium met en pause une vidéo lancée muette dont on active le son sans geste reçu : son re-coupé
      // aussitôt, aucune relance (la lecture reste à X ou à Alex)
      if (wasPlaying && v.paused) { cur.on = false; v.muted = true; remember(cur.key); }
    }
  }
  function schedule() { if (!timer) { timer = setTimeout(evaluate, SETTLE_MS); } }

  // Ce module ne coupe JAMAIS la vidéo courante suivie (release() l'oublie avant d'écrire) : si son son passe d'actif à
  // coupé pendant le suivi, c'est un choix extérieur (bouton son natif à OK, repli de x.js, ou X lui-même) -> CE post
  // reste muet (jamais de lutte), même après un son remis puis recoupé à la main ; son remis à la main -> de nouveau
  // géré (re-coupé en quittant le post). « volumechange » arrive après coup : on lit l'état courant.
  document.addEventListener("volumechange", (e) => {
    if (cur && e.target === cur.el) {
      if (cur.el.muted && cur.on) { cur.on = false; remember(cur.key); }
      else if (!cur.el.muted && !cur.on) { cur.on = true; overrides.delete(cur.key); managed.add(cur.el); }
    }
    schedule();
  }, true);
  for (const t of ["play", "playing", "pause", "loadedmetadata", "emptied"]) { document.addEventListener(t, schedule, true); }
  // anneau de sélection déplacé par x.js (touche réelle) : évalué tout de suite (vidéo précédente re-coupée d'abord) ;
  // post qui DEVIENT courant : son permalien est relevé maintenant (recyclage ultérieur = refus)
  new MutationObserver((records) => {
    let now = false;
    for (const r of records) {
      if (r.type === "attributes" && r.attributeName === "class" && r.target.matches && r.target.matches(POST_SEL)) {
        const had = (r.oldValue || "").split(/\s+/).indexOf(FOCUS_CLASS) >= 0;
        const has = r.target.classList.contains(FOCUS_CLASS);
        if (has && !had) { selKeys.set(r.target, permalink(r.target)); }
        if (has !== had) { now = true; }
      }
    }
    if (now) { evaluate(); } else { schedule(); }
  }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeOldValue: true,
    attributeFilter: ["class", "hidden", "inert", "aria-hidden", "style", "href", "src", "data-testid"] });
  window.addEventListener("scroll", schedule, { capture: true, passive: true });
  window.addEventListener("resize", schedule);
  window.addEventListener("keyup", (e) => { if (e.isTrusted) { schedule(); } }, true);   // geste reçu : réévalué
  window.addEventListener("pointerup", (e) => { if (e.isTrusted) { schedule(); } }, true);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState !== "visible") { release(); } else { schedule(); } });
  window.addEventListener("pagehide", release, true);
  window.addEventListener("pageshow", schedule, true);
  schedule();
})();
