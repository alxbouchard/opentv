/* OpenTV — nouveau client X : sous-système média (son automatique du post sélectionné).
 *
 * Module ES autonome, sans dépendance, pour le Chromium du kiosque (ES2022). Ce n'est PAS un patch de l'extension
 * x-tv-extension : le nouveau client possède son DOM et DÉCLARE ses vidéos au contrôleur.
 *
 * Contrat (ce que le contrôleur fait) :
 *  - La vidéo PROPRE du post sélectionné, déjà EN LECTURE, devient audible automatiquement (sans OK) : seule écriture
 *    = `muted = false` de CETTE vidéo. Une vidéo en pause n'est jamais démarrée ni démutée ; elle le sera si elle se
 *    met à jouer pendant qu'elle reste la cible.
 *  - Au changement de sélection, la vidéo précédemment rendue audible est re-coupée AVANT que la suivante ait le son
 *    (même tâche, ordre garanti) : jamais deux sons.
 *  - Jamais de vidéo d'un post voisin ni d'un post cité (rôle « quoted ») ; zéro ou plusieurs vidéos propres = rien.
 *  - Geste manuel respecté : un son coupé par l'utilisateur (bouton son de l'UI via `toggleSound()`, contrôle natif ou
 *    toute écriture extérieure) garde CE post muet pour la vie du contrôleur ; un son remis à la main lève ce choix.
 *  - Jamais play(), volume, autoplay, permission, drapeau ni réglage global. Le son n'est activé qu'après un geste réel
 *    reçu par le document (navigator.userActivation.hasBeenActive). Si Chromium met malgré tout la vidéo en pause à
 *    l'activation du son, le son est re-coupé et rien n'est relancé jusqu'au prochain geste réel.
 *  - Sortie sûre : `exit()` coupe tout son géré, détache les écouteurs, lâche les références ; `exit({handoff:true})`
 *    (sortie vers « Regarder ») arrête en plus et décharge chaque vidéo déclarée pour que Chromium ferme son flux audio
 *    au plus tôt. La disponibilité réelle de la sortie HDMI reste à vérifier côté lecteur
 *    (apps/x-tv/audio/hdmi_handoff.py) : une page ne peut pas savoir quand Chromium relâche le périphérique ALSA.
 *
 * Interface pour l'UI :
 *   const media = createMediaController({ window, document, onChange, log });
 *   const off = media.register(postId, videoEl, "own" | "quoted");  // déclaration (re-déclarer déplace) ; off() retire
 *   media.select(postId | null);       // sélection courante, à appeler sur chaque déplacement réel (↑ ↓, retour)
 *   media.setBlocked(bool);            // modale/détail/overlay qui doit couper le son du fil
 *   media.toggleSound();               // bouton son de l'UI (geste de l'utilisateur) -> { postId, muted } | null
 *   media.refresh();                   // après une mise en page (le contrôleur écoute déjà scroll/resize/lecture)
 *   media.state();                     // { selected, target, why, audible, override, exited }
 *   media.exit({ handoff });           // sortie : { muted, detached, partial, at } (at = performance.now())
 * `onChange(state)` est appelé quand `state()` change ; `log({event, ...})` ne reçoit que des identifiants de post
 * fournis par l'UI et des raisons, jamais de contenu.
 */

// <gate> — décision PURE (aucun DOM) : faits -> { why, track, unmute }.
// track : la vidéo est la cible courante (re-coupée quand elle cesse de l'être) ; unmute : écrire `muted=false` maintenant.
export const VISIBLE_MIN = 0.5;
export function decide(f) {
  if (f.exited) { return { why: "exited", track: false, unmute: false }; }
  if (f.hidden || f.blocked) { return { why: "page", track: false, unmute: false }; }
  if (f.selected == null) { return { why: "no-selection", track: false, unmute: false }; }
  if (f.own !== 1) {
    return { why: f.own > 1 ? "ambiguous-video" : f.quoted > 0 ? "quoted-only" : "no-video", track: false, unmute: false };
  }
  // hystérésis : la cible déjà suivie le reste tant qu'une partie est à l'écran ; une nouvelle cible doit être au
  // moins à moitié visible (part de ce que l'écran PEUT montrer : une vidéo plus haute que l'écran reste admissible)
  if (!(f.tracked ? f.visible > 0 : f.visible >= VISIBLE_MIN)) { return { why: "offscreen", track: false, unmute: false }; }
  if (!f.muted) { return { why: "audible", track: true, unmute: false }; }
  if (f.override) { return { why: "override", track: true, unmute: false }; }
  if (f.paused) { return { why: "paused", track: true, unmute: false }; }
  if (f.policyPaused) { return { why: "policy-paused", track: true, unmute: false }; }
  if (f.foreign) { return { why: "foreign", track: true, unmute: false }; }
  if (!f.activated) { return { why: "policy", track: true, unmute: false }; }
  return { why: "ok", track: true, unmute: true };
}
// </gate>

// part visible de ce que l'écran peut montrer de la vidéo (0..1)
export function visibleFraction(r, vw, vh) {
  if (!r || !(r.width > 0) || !(r.height > 0)) { return 0; }
  const w = Math.min(r.right, vw) - Math.max(r.left, 0);
  const h = Math.min(r.bottom, vh) - Math.max(r.top, 0);
  const fit = Math.min(r.width, vw) * Math.min(r.height, vh);
  return w > 0 && h > 0 && fit > 0 ? Math.min(1, (w * h) / fit) : 0;
}

const MEDIA_EVENTS = ["play", "playing", "pause", "ended", "emptied", "loadedmetadata"];
const OVERRIDES_MAX = 500;
const SETTLE_MS = 80;

export function createMediaController(opts = {}) {
  const win = opts.window || globalThis.window;
  const doc = opts.document || win.document;
  const onChange = typeof opts.onChange === "function" ? opts.onChange : null;
  const log = typeof opts.log === "function" ? opts.log : null;
  const nav = win.navigator;

  const reg = new Map();             // video -> { post, role }
  const overrides = new Set();       // postIds rendus muets à la main (borné, ordre d'insertion)
  const managed = new Set();         // vidéos dont CE module a activé le son
  const policyPaused = new WeakSet(); // vidéos mises en pause par Chromium à l'activation du son (jusqu'au geste)
  let selected = null;
  let blocked = false;
  let exited = false;
  let cur = null;                    // { el, post, on } : cible suivie ; on = son vu actif pendant le suivi
  let lastWhy = "no-selection";
  let lastState = "";
  let timer = 0;

  const emit = (event, extra) => { if (log) { try { log({ event, ...extra }); } catch (e) { /* journal facultatif */ } } };

  function rendered(el) {
    if (!el.isConnected) { return false; }
    if (el.closest && el.closest("[hidden], [inert]")) { return false; }
    if (typeof el.checkVisibility === "function" && !el.checkVisibility({ visibilityProperty: true })) { return false; }
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  function audible(v) { return !v.muted && !v.paused && v.volume > 0; }
  function videosOf(post) {
    const own = [];
    let quoted = 0;
    for (const [el, m] of reg) {
      if (m.post !== post || !rendered(el)) { continue; }
      if (m.role === "own") { own.push(el); } else { quoted += 1; }
    }
    return { own, quoted };
  }

  function facts() {
    const f = { exited, blocked, hidden: doc.visibilityState !== "visible", selected, own: 0, quoted: 0,
                video: null, visible: 0, tracked: false, muted: true, paused: true, override: false,
                policyPaused: false, foreign: false,
                activated: !!(nav && nav.userActivation && nav.userActivation.hasBeenActive) };
    if (exited || selected == null) { return f; }
    const vs = videosOf(selected);
    f.own = vs.own.length;
    f.quoted = vs.quoted;
    if (f.own !== 1) { return f; }
    const v = vs.own[0];
    f.video = v;
    f.visible = visibleFraction(v.getBoundingClientRect(), win.innerWidth, win.innerHeight);
    f.tracked = !!cur && cur.el === v && cur.post === selected;
    f.muted = v.muted;
    f.paused = v.paused;
    f.override = overrides.has(selected);
    f.policyPaused = policyPaused.has(v);
    f.foreign = Array.from(doc.querySelectorAll("video")).some((o) => o !== v && audible(o));
    return f;
  }

  // Seule écriture de ce module sur une vidéo (hors exit) ; `cur.on` est mis à jour de façon SYNCHRONE à chaque
  // écriture, alors que volumechange arrive plus tard (tâche) : l'écart entre `cur.on` et `muted` identifie donc
  // toujours une écriture extérieure.
  function setMuted(v, m) { if (v.muted !== m) { v.muted = m; } }
  function release(why) {   // la cible cesse de l'être : son coupé (jamais de pause), puis oubliée
    const c = cur;
    cur = null;
    if (!c) { return; }
    // coupé de l'extérieur juste avant (volumechange pas encore traité) : choix manuel, à retenir avant d'oublier
    if (c.on && c.el.muted) { remember(c.post); emit("media_manual_mute", { post: c.post }); }
    if (!c.el.muted) { setMuted(c.el, true); emit("media_release", { post: c.post, why }); }
    managed.delete(c.el);
  }
  function remember(post) {
    if (post == null) { return; }
    overrides.delete(post);
    overrides.add(post);
    while (overrides.size > OVERRIDES_MAX) { overrides.delete(overrides.values().next().value); }
  }
  function state() {
    const t = cur ? cur.post : null;
    return { selected, target: t, why: lastWhy, audible: !!cur && audible(cur.el),
             override: selected != null && overrides.has(selected), exited };
  }
  function notify() {
    if (!onChange) { return; }
    const s = state();
    const k = JSON.stringify(s);
    if (k !== lastState) { lastState = k; try { onChange(s); } catch (e) { /* UI */ } }
  }

  function evaluate() {
    if (timer) { win.clearTimeout(timer); timer = 0; }
    if (exited) { return; }
    let f = facts();
    let d = decide(f);
    let cut = false;
    if (cur && (!d.track || cur.el !== f.video || cur.post !== selected)) { release(d.why); cut = true; }
    // vidéos rendues audibles par ce module qui sonnent encore hors de la cible (re-déclarées, recyclées) : coupées
    const keep = d.track ? f.video : null;
    for (const o of Array.from(managed)) {
      if (o === keep) { continue; }
      if (!o.muted) { setMuted(o, true); cut = true; }
      managed.delete(o);
    }
    if (cut) { f = facts(); d = decide(f); }   // la précédente coupée ne compte plus comme « autre son »
    lastWhy = d.why;
    if (d.track && !cur) { cur = { el: f.video, post: selected, on: !f.video.muted }; }
    if (d.unmute && decide(facts()).unmute) {   // faits relus juste avant l'unique écriture « son actif »
      const v = cur.el;
      setMuted(v, false);
      cur.on = true;
      managed.add(v);
      emit("media_unmute", { post: cur.post });
      // Chromium met en pause une vidéo lancée muette dont le son est activé sans geste valable : son re-coupé,
      // aucune relance ; nouvel essai seulement après un prochain geste réel
      if (v.paused) {
        cur.on = false;
        setMuted(v, true);
        managed.delete(v);
        policyPaused.add(v);
        lastWhy = "policy-paused";
        emit("media_policy_paused", { post: cur.post });
      }
    }
    notify();
  }
  function schedule() { if (!exited && !timer) { timer = win.setTimeout(evaluate, SETTLE_MS); } }

  // volumechange arrive après coup : on lit l'état courant. Tout passage son actif -> coupé de la cible suivie qui ne
  // vient pas de ce module est un choix extérieur (bouton natif, UI, site) : ce post reste muet, jamais de lutte.
  function onVolume(e) {
    const t = e.target;
    if (cur && t === cur.el) {
      if (t.muted && cur.on) { cur.on = false; managed.delete(t); remember(cur.post); emit("media_manual_mute", { post: cur.post }); }
      else if (!t.muted && !cur.on) { cur.on = true; overrides.delete(cur.post); managed.add(t); emit("media_manual_unmute", { post: cur.post }); }
    }
    schedule();
  }
  function onGesture(e) {
    if (!e.isTrusted) { return; }
    for (const el of reg.keys()) { policyPaused.delete(el); }
    schedule();
  }
  function onVisibility() { if (doc.visibilityState !== "visible") { evaluate(); } else { schedule(); } }
  function onPageHide() {
    if (timer) { win.clearTimeout(timer); timer = 0; }
    release("pagehide");
    for (const o of Array.from(managed)) { setMuted(o, true); managed.delete(o); }
    lastWhy = "page";
    notify();
  }

  const listeners = [
    [doc, "volumechange", onVolume, true],
    ...MEDIA_EVENTS.map((t) => [doc, t, schedule, true]),
    [win, "keyup", onGesture, true],
    [win, "pointerup", onGesture, true],
    [win, "scroll", schedule, { capture: true, passive: true }],
    [win, "resize", schedule, false],
    [doc, "visibilitychange", onVisibility, false],
    [win, "pagehide", onPageHide, true],
    [win, "pageshow", schedule, true],
  ];
  for (const [t, n, fn, o] of listeners) { t.addEventListener(n, fn, o); }

  const api = {
    register(post, el, role = "own") {
      if (exited || !el || String(el.tagName).toUpperCase() !== "VIDEO" || post == null) { return () => {}; }
      if (role !== "own" && role !== "quoted") { throw new TypeError("role must be 'own' or 'quoted'"); }
      const prev = reg.get(el);
      if (prev && (prev.post !== post || prev.role !== role) && cur && cur.el === el) { release("re-registered"); }
      reg.set(el, { post, role });
      if (post === selected) { evaluate(); } else { schedule(); }
      return () => {
        const m = reg.get(el);
        if (!m || m.post !== post || m.role !== role) { return; }
        if (cur && cur.el === el) { release("unregistered"); }
        if (managed.has(el)) { setMuted(el, true); managed.delete(el); }
        reg.delete(el);
        schedule();
      };
    },
    select(post) {
      if (exited) { return; }
      selected = post == null ? null : post;
      evaluate();   // tout de suite : la vidéo précédente est coupée dans la même tâche que la nouvelle sélection
    },
    setBlocked(b) { if (!exited) { blocked = !!b; evaluate(); } },
    refresh() { evaluate(); },
    toggleSound() {   // bouton son de l'UI : geste explicite de l'utilisateur sur le post sélectionné
      if (exited || selected == null) { return null; }
      const vs = videosOf(selected);
      if (vs.own.length !== 1) { return null; }
      const v = vs.own[0];
      if (!cur || cur.el !== v) { release("toggle"); cur = { el: v, post: selected, on: !v.muted }; }
      const muted = !v.muted;
      setMuted(v, muted);
      if (muted) { cur.on = false; managed.delete(v); remember(selected); emit("media_manual_mute", { post: selected }); }
      else { cur.on = true; managed.add(v); overrides.delete(selected); emit("media_manual_unmute", { post: selected }); }
      evaluate();
      return { postId: selected, muted: v.muted };
    },
    state,
    exit({ handoff = false } = {}) {
      if (exited) { return { muted: 0, detached: 0, partial: 0, at: win.performance.now(), already: true }; }
      exited = true;
      if (timer) { win.clearTimeout(timer); timer = 0; }
      for (const [t, n, fn, o] of listeners) { t.removeEventListener(n, fn, o); }
      let muted = 0;
      let detached = 0;
      let partial = 0;
      const els = new Set([...reg.keys(), ...managed]);
      if (cur) { els.add(cur.el); }
      for (const el of els) {
        if (!el.muted) { setMuted(el, true); muted += 1; }
        if (handoff) {
          // décharge le lecteur : Chromium ferme alors le flux audio (le périphérique reste tenu par son délai propre)
          try { el.pause(); } catch (e) { /* déjà arrêtée */ }
          el.removeAttribute("src");
          try { el.srcObject = null; } catch (e) { /* non pris en charge */ }
          if (el.querySelector && el.querySelector("source")) { partial += 1; } else { detached += 1; }
          try { el.load(); } catch (e) { /* élément détaché */ }
        }
      }
      cur = null;
      selected = null;
      reg.clear();
      managed.clear();
      overrides.clear();
      lastWhy = "exited";
      emit("media_exit", { handoff, muted, detached, partial });
      notify();
      return { muted, detached, partial, at: win.performance.now() };
    },
  };
  return api;
}
