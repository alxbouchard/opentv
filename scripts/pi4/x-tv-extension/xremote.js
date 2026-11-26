/* OpenTV X TV Mode — touche Retour PHYSIQUE Samsung sur x.com (cadre principal).
 * Terrain : Retour = KEY_EXIT (174) sur l'entrée CEC vc4-hdmi, JAMAIS livrée en keydown par Chromium/Wayland. L'aide
 * opentv-x-escape lit l'appui et le relaie (fichier -> opentv.service -> attente bornée de background.js -> ici).
 * Appui COURT : on reste dans X quand c'est possible —
 *  - connexion/vérification, accueil déconnecté « / » : OpenTV (rien d'autre à retrouver) ;
 *  - fenêtre de X ROUTÉE (apparue avec l'entrée d'historique courante) : entrée précédente ; fenêtre NON routée
 *    (ouverte sans entrée : menu, invite) : jamais l'historique (on quitterait la page dessous) — focus sur SON bouton
 *    Fermer (OK d'Alex ferme ; jamais un clic) et bandeau ; un 2e Retour dans CONFIRM_MS : OpenTV ;
 *  - post, profil, explorer… : l'entrée précédente EXACTE (traverseTo de sa clé) si c'est une page https du MÊME hôte
 *    X hors connexion, sinon le fil /home ; filet : le fil si la traversée échoue ou n'aboutit pas ;
 *  - fil /home rendu : bandeau « Retour encore : OpenTV », 2e Retour dans CONFIRM_MS : OpenTV ; /home sans fil
 *    (chargement, colonne vide) : OpenTV tout de suite.
 * Retour MAINTENU (op « exit » de l'aide) : OpenTV.
 * Garde-fous : document VISIBLE seulement (onglet caché ou prérendu : ni attente, ni accusé, ni action) ; chaque
 * décision est accusée et n'est exécutée QUE si le service l'accepte (premier accusé de cet appui, par ce document qui
 * l'a reçu) dans ACK_ACT_MS, document toujours visible sur la MÊME entrée ; sinon rien (si l'accusé n'est pas parvenu,
 * l'aide relance le kiosque sur /tv : filet de l'appareil). Retour pendant une traversée non confirmée : « busy », rien.
 * Lu : chemin, entrées d'historique de même origine, fenêtre modale visible, fil rendu, libellé de Fermer. Jamais un
 * texte de post, une valeur ni un cookie ; aucune touche simulée, aucun clic, aucun événement forgé. */
(() => {
  "use strict";
  if (window.top !== window) { return; }
  const CONFIRM_MS = 3000;
  const FAILSAFE_MS = 2000;
  const RETRY_MS = 3000;
  const ACK_ACT_MS = 1000;
  const ENTRY_DIALOG_MS = [150, 400, 800, 1500, 2500];   // fenêtre apparue avec l'entrée courante = routée
  const ID_RE = /^[0-9a-f]{16}$/;
  const DIALOG_SEL = '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"], dialog[open]';
  const CLOSE_SEL = 'button[aria-label], [role="button"][aria-label], [data-testid="app-bar-close"]';
  const CLOSE_RE = /^(close|fermer|dismiss|not now|pas maintenant|plus tard|back|retour)$/i;
  const HINTS = { confirm: "Retour encore : OpenTV", modal: "OK : fermer la fenêtre · Retour encore : OpenTV" };
  // <decide>
  const AUTH_RE = /^\/(i\/flow\/|login(\/|$)|logout(\/|$)|signup(\/|$)|account\/|i\/oauth2?\/|i\/web\/login|i\/jf\/)/;
  // s = { path, dialog, routed, close, canBack, feed, confirm, busy } -> back | feed | modal | confirm | exit | busy
  function decide(op, s) {
    if (op !== "back") { return "exit"; }
    if (s.busy) { return "busy"; }
    const p = String(s.path || "/").replace(/\/+$/, "") || "/";
    if (p === "/" || AUTH_RE.test(p + "/")) { return "exit"; }
    if (s.dialog) { return s.routed && s.canBack ? "back" : s.confirm ? "exit" : s.close ? "modal" : "confirm"; }
    if (p === "/home") { return s.feed && !s.confirm ? "confirm" : "exit"; }
    return s.canBack ? "back" : "feed";
  }
  // </decide>
  const page = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
  let since = null;
  let waiting = false;
  let confirm = { until: 0, key: null };
  let inflight = null;   // traversée lancée : { key, until } jusqu'à confirmation ou filet
  let hint = null;
  let hintTimer = 0;
  let entryTimers = [];
  const entryDialogs = new WeakSet();

  function live() { return document.visibilityState === "visible" && document.prerendering !== true; }
  function nav() {
    const n = window.navigation;
    return n && typeof n.entries === "function" && n.currentEntry ? n : null;
  }
  function entryKey() { const n = nav(); return n ? n.currentEntry.key : location.href; }
  // entrée IMMÉDIATEMENT précédente, https, même hôte X, hors connexion ; sinon null (jamais hors d'X)
  function prevEntry() {
    const n = nav();
    const i = n ? n.currentEntry.index : -1;
    const e = i > 0 ? n.entries().find((x) => x.index === i - 1) : null;
    let u = null;
    try { u = e && new URL(e.url); } catch (err) { return null; }
    if (!u || u.protocol !== "https:" || u.hostname !== location.hostname) { return null; }
    return AUTH_RE.test((u.pathname.replace(/\/+$/, "") || "/") + "/") ? null : e;
  }
  function busy() {
    const n = nav();
    return !!(n && n.transition) || (!!inflight && inflight.key === entryKey() && performance.now() < inflight.until);
  }
  function shown(el) {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && !el.closest('[hidden], [inert], [aria-hidden="true"]') &&
      (typeof el.checkVisibility !== "function" || el.checkVisibility({ opacityProperty: true, visibilityProperty: true }));
  }
  function dialog() {
    const all = Array.from(document.querySelectorAll(DIALOG_SEL)).slice(-20);
    for (let i = all.length - 1; i >= 0; i--) { if (shown(all[i])) { return all[i]; } }
    return null;
  }
  // fenêtres apparues dans les ENTRY_DIALOG_MS qui suivent un changement d'entrée : routées (X les ferme par l'historique)
  function markEntry() {
    for (const t of entryTimers) { clearTimeout(t); }
    const before = dialog();
    entryTimers = ENTRY_DIALOG_MS.map((ms) => setTimeout(() => {
      const d = dialog();
      if (d && d !== before) { entryDialogs.add(d); }
    }, ms));
  }
  function closeControl(d) {
    for (const el of d ? d.querySelectorAll(CLOSE_SEL) : []) {
      const t = (el.getAttribute("aria-label") || "").trim();
      if ((el.getAttribute("data-testid") === "app-bar-close" || CLOSE_RE.test(t)) && shown(el)) { return el; }
    }
    return null;
  }
  function feedShown() {
    const n = window.__otvxNav;
    try { return !!(n && n.feedReady()); } catch (e) { return false; }
  }
  function showHint(kind) {
    clearTimeout(hintTimer);
    if (!hint || !hint.isConnected) {
      hint = document.createElement("div");
      hint.className = "otvx-return-hint";
      hint.setAttribute("aria-hidden", "true");
      for (const [k, v] of [["position", "fixed"], ["top", "32px"], ["left", "50%"], ["transform", "translateX(-50%)"],
        ["z-index", "2147483647"], ["pointer-events", "none"], ["background", "#000"], ["color", "#fff"],
        ["border", "3px solid #ffd400"], ["border-radius", "14px"], ["padding", "12px 28px"],
        ["font", "600 28px/1.3 system-ui,sans-serif"], ["white-space", "nowrap"]]) { hint.style.setProperty(k, v, "important"); }
      document.documentElement.appendChild(hint);
    }
    hint.textContent = HINTS[kind];
    hintTimer = setTimeout(() => { if (hint) { hint.remove(); hint = null; } }, CONFIRM_MS);
  }
  function act(d, ctx) {
    if (d === "exit") {
      try { chrome.runtime.sendMessage({ type: "home" }, () => void chrome.runtime.lastError); } catch (e) { /* rechargée */ }
    } else if (d === "back") {
      const key = ctx.key;
      let once = false;
      const fail = () => {   // traversée refusée ou sans effet : le fil, si l'on est toujours sur la même entrée
        if (once) { return; }
        once = true;
        inflight = null;
        if (entryKey() === key && live()) { location.assign("/home"); }
      };
      inflight = { key: key, until: performance.now() + FAILSAFE_MS };
      let r = null;
      try { r = nav().traverseTo(ctx.prev.key); } catch (e) { fail(); return; }
      if (r && r.committed) { r.committed.then(() => { once = true; inflight = null; }, fail); }
      setTimeout(fail, FAILSAFE_MS);
    } else if (d === "feed") {
      location.assign("/home");
    } else if (d === "modal" || d === "confirm") {
      if (d === "modal" && ctx.close) { try { ctx.close.focus({ preventScroll: true }); } catch (e) { /* retiré */ } }
      showHint(d);
    }
  }
  function handle(id, op) {
    if (!live()) { return; }   // onglet caché : ni accusé ni action (l'onglet visible décide)
    const d0 = dialog();
    const prev = prevEntry();
    const key = entryKey();
    const href = location.href;
    const ctx = { path: location.pathname, dialog: !!d0, routed: !!d0 && entryDialogs.has(d0), close: closeControl(d0),
                  canBack: !!prev, prev: prev, feed: feedShown(), key: key, busy: busy(),
                  confirm: confirm.key === key && performance.now() < confirm.until };
    const d = decide(op, ctx);
    const t0 = performance.now();
    try {
      chrome.runtime.sendMessage({ type: "xremote_ack", id: id, result: d, page: page }, (r) => {
        if (chrome.runtime.lastError || !r || r.ok !== true) { return; }   // refusé, déjà décidé ou perdu : rien
        if (performance.now() - t0 > ACK_ACT_MS || !live() || location.href !== href || entryKey() !== key) { return; }
        confirm = d === "confirm" || d === "modal" ? { until: performance.now() + CONFIRM_MS, key: key } : { until: 0, key: null };
        act(d, ctx);
      });
    } catch (e) { /* extension rechargée : rien (filet de l'aide) */ }
  }
  function wait() {
    if (waiting || !live()) { return; }
    waiting = true;
    try {
      chrome.runtime.sendMessage({ type: "xremote", since: since, page: page }, (r) => {
        waiting = false;
        const ok = !chrome.runtime.lastError && !!r && r.ok === true;
        if (ok && typeof r.id === "string" && ID_RE.test(r.id) && r.id !== since && (r.op === "back" || r.op === "exit")) {
          since = r.id;
          handle(r.id, r.op);
        }
        setTimeout(wait, ok ? 0 : RETRY_MS);
      });
    } catch (e) { waiting = false; /* extension rechargée : plus d'attente (le filet de l'aide reste) */ }
  }
  const n0 = nav();
  if (n0 && typeof n0.addEventListener === "function") { n0.addEventListener("currententrychange", markEntry); }
  markEntry();
  document.addEventListener("visibilitychange", wait);
  wait();
})();
