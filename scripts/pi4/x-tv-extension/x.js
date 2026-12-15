/* OpenTV X TV Mode — script de contenu de x.com (cadre principal seulement).
 *
 * Fil X lisible à la télécommande, sans API X ni action automatique :
 *  ↑ ↓      post précédent / suivant (anneau vert clair, post placé dans la zone libre au-dessus du bandeau d'aide) ;
 *           post plus haut que l'écran : ↑ ↓ le font d'abord défiler (lecture), puis passent au post voisin ; en fin
 *           de liste, défilement pour que X charge la suite (aucun clic) ;
 *  →        (0.7.14) mode « actions » : le focus NATIF du navigateur passe au VRAI bouton J'aime de X du post au focus
 *           (sinon Enregistrer) ; → suivant circule entre J'aime et Enregistrer (signet) de CE post seulement (jamais
 *           un post cité/imbriqué, jamais un bouton masqué) ; anneau blanc/bleu distinct, libellé français tiré de
 *           l'état affiché par X (« Aimé · OK retire », « Enregistré · OK retire ») ;
 *  → (Son) après J'aime / Enregistrer : pour l'UNIQUE <video> propre et visible du post choisi (jamais un post cité,
 *           jamais une autre vidéo), focus NATIF sur le VRAI bouton son/muet de SON lecteur X (libellé exact) : OK =
 *           activation native de Chromium, comme J'aime (icône et état du lecteur de X restent cohérents). Repli SEULEMENT
 *           sans ce bouton : OK humain vérifié bascule le « muted » de cette vidéo. Jamais play(), volume ni autoplay ;
 *  OK       post : ouvre son permalien x.com ; bouton d'action au focus : RIEN ici — Chromium active lui-même le
 *           bouton au focus (geste humain réel). Jamais de click(), d'événement forgé, de raccourci X simulé ni
 *           d'API. Touche OK tenue (répétition) : bloquée (une activation par appui) ; bouton qui n'appartient plus au
 *           post choisi (DOM réutilisé par X) : bloqué, mode actions quitté ; OK sans clic natif sur le vrai <button>
 *           (touche Select/Accept, Entrée empêchée par la page, clic détourné) : message, jamais un clic de remplacement ;
 *  ←        post : partage à « Hermit ou Muse » SEULEMENT son texte visible (≤ 2400) et son auteur visible (≤ 120) —
 *           jamais une URL, un lien, un média, un cookie ni du HTML ; geste humain uniquement. En mode actions : revient
 *           au post SANS partager (répétition et second ← immédiat absorbés pendant LEFT_GUARD_MS) ;
 *  Retour / Accueil : nav.js (script autonome, toute page x.com dès document_start, connexion comprise) — jamais
 *           ici, pour qu'aucune page ne dépende du fil.
 * Fenêtre modale VISIBLE de X au-dessus du fil (0.7.8) : elle gagne — nav.js la parcourt (mode « contrôles »), ce
 * script n'agit plus (jamais de fil caché déplacé ni de post ouvert derrière) et masque son bandeau d'aide.
 * Champ autofocusé par X dans le fil (0.7.8) : ↑ ↓ en sortent (champ d'une ligne, ou zone où Alex n'a rien tapé) ;
 * ← → OK y restent natifs. Toute touche traitée ici est signalée à la sonde canari de nav.js (jamais sa valeur).
 * Colonne principale présente : classe html.otvx-tv (CSS TV, x.css) + largeur ; aide/touches seulement avec article rendu.
 * Largeur
 * réelle (0.7.14 : chaque ancêtre effectif main -> colonne -> post marqué data-otvx-lane, aucun plafond de X ne
 * survit). Page de connexion ou sans fil : rien n'est stylé ni rempli (Alex se connecte lui-même). DOM dynamique de
 * X : MutationObserver regroupé (une passe au plus toutes les REFRESH_MS). Aucun état de compte mémorisé : l'état
 * J'aime/Enregistré affiché est toujours celui du DOM courant de X. Jamais de clic, de repartage, de réponse ni de
 * publication par ce script.
 * 0.7.15 : ce script ne marque AUCUNE rangée et ne juge aucun groupe : x.css masque seulement, un par un, des
 * contrôles secondaires identifiés par eux-mêmes (data-testid / lien de statistiques), jamais un conteneur, une rangée
 * ni un post cité entier (aperçu, poster, carte, image ou lecteur différé, texte libre : rendu natif intact). → / OK
 * visent les vrais J'aime / Enregistrer de CE post (rangée = [role=group] le plus interne qui les contient tous ;
 * sans groupe commun, repli strict à deux vrais <button> propres de genres distincts ; jamais un post cité ;
 * restauration par GENRE, jamais par rang).
 * Bandeau d'aide (0.7.15) : bande opaque pleine largeur en bas (x.css) — aucun texte de post ne passe à côté ou
 * au travers ; la zone de lecture reste au-dessus (bottomLimit), aucun défilement ajouté.
 */
(() => {
  "use strict";
  if (window.top !== window) { return; }
  const TEXT_MAX = 2400;
  const AUTHOR_MAX = 120;
  const POSTS_MAX = 200;
  const ACTIONS_MAX = 4;
  const LANE_DEPTH_MAX = 24;
  const REFRESH_MS = 250;
  const TOAST_MS = 6000;
  const LEFT_GUARD_MS = 700;   // ← juste après la sortie du mode actions : jamais un partage accidentel
  const TOP_GAP = 96;          // en-tête collant de X au-dessus du fil
  const HELP_GAP = 20;         // jamais un post/bouton au focus à moins de 20 px du bandeau d'aide
  const POST_SEL = 'article[data-testid="tweet"]';
  const COLUMN_SEL = '[data-testid="primaryColumn"]';
  // VRAIS boutons de X restaurés : J'aime / Je n'aime plus / Enregistrer (signet) / Retirer des signets — focus seulement
  const ACTION_TESTIDS = ["like", "unlike", "bookmark", "removeBookmark"];
  const ACTION_SEL = ACTION_TESTIDS.map((t) => '[data-testid="' + t + '"]').join(", ");
  // bouton son/muet NATIF du lecteur X : libellé accessible EXACT (hypothèse non mesurée sur le vrai X), genre 2
  const MUTE_RE = /^(mute|unmute|couper le son|activer le son|réactiver le son)$/i;
  const UNMUTE_RE = /^(unmute|activer le son|réactiver le son)$/i;
  const LANE_ATTR = "data-otvx-lane";
  const ACT_ATTR = "data-otvx-act";
  const ACTING_ATTR = "data-otvx-acting";
  const SND_ATTR = "data-otvx-snd";
  const KEYS = {
    ArrowUp: "up", Up: "up", ArrowDown: "down", Down: "down", ArrowLeft: "left", Left: "left",
    ArrowRight: "right", Right: "right", Enter: "ok", Accept: "ok", Select: "ok"
  };
  const KEYCODES = { 38: "up", 40: "down", 37: "left", 39: "right", 13: "ok" };   // Retour/Accueil : nav.js
  const STRIP_RE = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb]/g;
  const HANDLE_RE = /@[A-Za-z0-9_]{1,15}/;
  const PERMALINK_RE = /^\/[A-Za-z0-9_]{1,15}\/status\/[0-9]{1,25}$/;
  const HELP_POST = [["↑ ↓", "Post précédent / suivant"], ["→", "J'aime / Enregistrer"], ["OK", "Ouvrir"],
                     ["←", "Partager à Hermit ou Muse"], ["Retour", "Revenir"]];
  const HELP_ACT = [["→", "Bouton suivant"], ["OK", "Activer"], ["←", "Revenir au post"], ["↑ ↓", "Post voisin"],
                    ["Retour", "Revenir"]];
  const ACTION_HINTS = ["Aimer", "Retirer le J’aime", "Enregistrer", "Retirer le signet"];
  const HELP_POST_V = HELP_POST.map((h) => h[0] === "→" ? ["→", "J'aime / Enregistrer / Son"] : h);
  const HELP_MUTE = (lbl) => HELP_ACT.map((h) => h[0] === "OK" ? ["OK", UNMUTE_RE.test(lbl) ? "Activer le son" : "Couper le son"] : h);
  const HELP_SND = (on) => [["OK", on ? "Couper le son" : "Activer le son"]].concat(HELP_ACT.filter((h) => h[0] !== "OK"));
  const MSG_PICK = "Choisis d'abord un post avec ↑ ↓.";
  const MSG_FAIL = "Partage impossible pour l'instant. Rien n'a été envoyé.";
  const MSG_NOACT = "Ce post n'a pas de bouton J'aime ou Enregistrer visible.";
  const MSG_STALE = "Le fil a changé : choisis de nouveau le post avec ↑ ↓, puis →.";
  // OK laissé à Chromium sur un vrai <button> J'aime / Enregistrer sans clic natif : dit pourquoi, jamais remplacé
  const MSG_OK_KEY = "OK n'est pas arrivé comme Entrée : Chromium n'a pas activé le bouton.";
  const MSG_OK_PAGE = "OK reçu. Aucun clic natif observé ; vérifie l’état du bouton dans X.";
  const MSG_OK_NONE = "OK n'a pas activé le bouton (aucun clic natif vu par OpenTV).";
  // OK reçu par X (clic natif vu, ou [role=button] qui agit lui-même) mais état AFFICHÉ inchangé : constat d'écran,
  // jamais une panne du serveur supposée, jamais un succès annoncé
  const MSG_X_SAME = ["J’aime non confirmé. Vérifie le cœur avant de réappuyer.", "Enregistrement non confirmé. Vérifie tes signets avant de réappuyer."];
  const OK_HOLD_MS = 5000;   // perte du relâchement : abandon, jamais une autorisation au délai
  const STATE_MS = 1500;   // délai borné laissé à X pour afficher le nouvel état (mise à jour tardive comprise)
  const MSG_SND_PICK = ["Vidéo choisie : son coupé. OK active le son.", "Vidéo choisie : son actif. OK coupe le son."];
  const MSG_SND_ON = "Son activé pour cette vidéo seulement.";
  const MSG_SND_OFF = "Son coupé pour cette vidéo.";
  const MSG_SND_PAUSED = "Son activé ; la vidéo est en pause (OpenTV ne la lance pas).";
  const MSG_SND_ZERO = "Son activé, mais le volume de cette vidéo est à 0 dans X.";

  let focused = null;
  let focusedKey = null;   // snapshot on selection, not on OK after a recycled cell has lost action focus
  let help = null;
  let helpMode = "";
  let toastEl = null;
  let toastTimer = 0;
  let soundToast = false;
  let refreshTimer = 0;
  let sharing = false;
  // mode actions : bouton au focus, permalien du post au moment du choix (DOM réutilisé par X = refus), genre du bouton
  let actEl = null;
  // Reconnaissance pour le refus uniquement : X peut réutiliser un bouton après exitActions(),
  // sans son data-testid ni son anneau. Ne retient ni le nœud retiré, ni l'identité du post.
  const chosenButtons = new WeakSet();
  let actKey = null;
  // GENRE du bouton choisi (0 = J'aime/Aimé, 1 = Enregistrer/Enregistré), jamais son rang : X peut retirer le bouton
  // choisi et laisser l'autre au même rang. Seule la bascule du MÊME genre (J'aime -> Aimé) est restaurée.
  let actKind = -1;
  // OK après une sortie forcée (cible perdue ou bloquée) : consommé, jamais une ouverture du post, jusqu'à une flèche
  let staleOk = false;
  // OK humain laissé à Chromium (vrai <button> J'aime / Enregistrer vérifié) : { btn, ev, clicked } jusqu'au relâché
  let okWatch = null;
  let heldAction = null;   // touche physique + délai de sécurité, jamais une autorisation d'agir
  let warning = null;      // état local ayant produit l’avis, au plus jusqu’à sa disparition
  // état affiché du MÊME genre sur le MÊME post (permalien du choix) au moment de l'OK : { post, key, kind, before, timer }
  let stWatch = null;
  let lostOffer = false;   // une séquence →→ OK en cours ne doit jamais retirer un J’aime tardif
  let offer = null;   // alternative manuelle éphémère, attachée à cette sélection uniquement
  let leftGuardUntil = 0;
  // mode son : vidéo choisie (nœud) et permalien du post au moment du choix ; jamais une autre vidéo
  let sndEl = null;
  let sndKey = null;
  // nav.js (document_start, MÊME monde isolé de l'extension) : fenêtre modale, champs quittables, sonde
  const NAV = window.__otvxNav || null;
  function dialogOpen() { return !!NAV && NAV.dialog(); }

  function keyAction(e) {
    if (!e || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) { return null; }
    const k = typeof e.key === "string" && e.key !== "Unidentified" ? e.key : "";
    if (k) { return Object.prototype.hasOwnProperty.call(KEYS, k) ? KEYS[k] : (e.code === "NumpadEnter" ? "ok" : null); }
    return KEYCODES[e.keyCode] || null;
  }
  function editable(el) {
    return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
  }
  function control(el) {
    return !!el && (/^(A|BUTTON|INPUT|TEXTAREA|SELECT|SUMMARY)$/.test(el.tagName) || el.isContentEditable ||
                    /^(button|link|menuitem|tab|checkbox|switch|option)$/.test(el.getAttribute("role") || ""));
  }
  function inIntent() { return /^\/intent\/like\/?$/.test(location.pathname); }
  function feedMode() { return !inIntent() && !!document.querySelector(COLUMN_SEL); }
  function shown(el) {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  // post propriétaire d'un élément (le plus proche) ; post de premier niveau = jamais cité/imbriqué dans un autre
  function ownerPost(el) { return el && el.closest ? el.closest(POST_SEL) : null; }
  function topLevel(p) { return !p.parentElement || !p.parentElement.closest(POST_SEL); }
  function own(post, sel) { return Array.from(post.querySelectorAll(sel)).filter((x) => ownerPost(x) === post); }
  function allPosts() {
    const col = document.querySelector(COLUMN_SEL);
    if (!col) { return []; }
    return Array.from(col.querySelectorAll(POST_SEL)).filter(topLevel).slice(0, POSTS_MAX);
  }
  function posts() { return NAV ? allPosts().filter(NAV.renderedPost) : []; }
  function clean(s, cap) {
    return Array.from(String(s || "").replace(STRIP_RE, "")).slice(0, cap).join("").trim();
  }

  // ---- largeur réelle : ancêtres EFFECTIFS marqués (aucune supposition sur la profondeur ou les classes de X)
  function markLanes(on) {
    const want = new Map();
    const col = on ? document.querySelector(COLUMN_SEL) : null;
    if (col) {
      let d = 0;
      for (let e = col.parentElement; e && e !== document.body && e.tagName !== "MAIN" && d < LANE_DEPTH_MAX;
           e = e.parentElement, d++) { want.set(e, "shell"); }
      for (const p of allPosts()) {
        d = 0;
        for (let e = p.parentElement; e && e !== col && d < LANE_DEPTH_MAX; e = e.parentElement, d++) {
          if (!want.has(e)) { want.set(e, "post"); }
        }
      }
    }
    for (const e of Array.from(document.querySelectorAll("[" + LANE_ATTR + "]"))) {
      if (!want.has(e)) { e.removeAttribute(LANE_ATTR); }   // nœud réutilisé par X hors du chemin : rendu tel quel
    }
    for (const [e, v] of want) { if (e.getAttribute(LANE_ATTR) !== v) { e.setAttribute(LANE_ATTR, v); } }
  }

  // ---- rangée d'actions : [role=group] LE PLUS INTERNE de ce post qui contient TOUS ses boutons d'action visibles
  // (0.7.23+ : un J'aime seul dans un groupe imbriqué ne rend plus son voisin Enregistrer inatteignable ; jamais les
  // boutons d'un post cité ni un bouton masqué ; boutons hors de tout groupe ignorés ; aucun groupe commun : null,
  // repli strict splitRow). Lecture seule : aucun attribut posé, rien masqué ici (x.css ne vise que des contrôles identifiés)
  function rowOf(post) {
    const all = own(post, '[role="group"]');
    const bs = Array.from(post.querySelectorAll(ACTION_SEL)).filter((b) =>
      ownerPost(b) === post && usable(b) && all.some((g) => g.contains(b)));
    const gs = bs.length ? all.filter((g) => bs.every((b) => g.contains(b))) : [];
    return gs.find((g) => !gs.some((h) => h !== g && g.contains(h))) || null;
  }

  // ---- bandeau d'aide et message (textContent seulement)
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (text !== undefined) { e.textContent = text; }
    return e;
  }
  function ensureHelp(on) {
    const mode = on ? (sndEl ? (sndEl.muted ? "snd0" : "snd1") : actEl ? (kindOf(actEl) === 2 ? "m:" + muteLabel(actEl) : "act:" + ACTION_TESTIDS.indexOf(actEl.getAttribute("data-testid")))
      : soundTarget(focused) ? "postv" : "post") : "";
    const hint = !offer ? "" : offer.selected ? "via" : actEl === offer.last ? "→" : "→→";
    if (on && (!help || !help.isConnected)) {
      help = el("div", "otvx-help");
      help.setAttribute("aria-hidden", "true");
      document.documentElement.appendChild(help);
      helpMode = "";
    } else if (!on && help) {
      help.remove();
      help = null;
    }
    if (!help || helpMode === mode + hint) { return; }
    helpMode = mode + hint;
    help.textContent = "";
    help.classList.toggle("otvx-via", hint === "via");
    (hint === "via" ? [["Aimer via X", ""], ["OK", "Ouvrir la page de X"], ["←", "Annuler"], ["→", "Suivant"]]
      : mode.startsWith("act:") ? HELP_ACT.map((h) => hint && h[0] === "→" ? [hint, "Aimer via X"]
        : h[0] === "OK" ? ["OK", ACTION_HINTS[Number(mode.slice(4))] || "Vérifier le bouton"] : h)
      : mode === "postv" ? HELP_POST_V : mode === "post" ? HELP_POST :
      mode.startsWith("m:") ? HELP_MUTE(mode.slice(2)) : HELP_SND(mode === "snd1"))
      .forEach((h, i) => {
      if (i) { help.appendChild(document.createTextNode(" · ")); }
      help.appendChild(el("b", null, h[0]));
      help.appendChild(document.createTextNode(" " + h[1]));
    });
  }
  function clearWarning() {
    if (warning && toastEl && toastEl.textContent === MSG_X_SAME[warning.kind]) { toastEl.hidden = true; }
    warning = null;
  }
  function toast(text, forSound = false) {
    warning = null;
    soundToast = forSound;
    if (!toastEl || !toastEl.isConnected) {
      toastEl = el("div", "otvx-toast");
      toastEl.setAttribute("role", "status");
      document.documentElement.appendChild(toastEl);
    }
    toastEl.textContent = String(text || "").slice(0, 200);
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { warning = null; if (toastEl) { toastEl.hidden = true; } }, TOAST_MS);
  }

  // ---- message PROPRE de X (role=status/alert, toast) rendu sous le bandeau d'aide : l'aide s'efface (visibility, même
  // boîte : bottomLimit inchangé, aucun défilement) tant que le message la croise. Géométrie seulement, jamais son
  // texte ; aucun nouveau message OpenTV ; J'aime / Enregistrer / OK inchangés. Ne dit rien de l'état du compte.
  const PAGE_MSG_SEL = '[role="status"], [role="alert"], [data-testid="toast"]';
  function yieldHelp() {
    if (!help || !help.isConnected) { return; }
    const h = help.getBoundingClientRect();
    const hit = Array.prototype.some.call(document.querySelectorAll(PAGE_MSG_SEL), (m) => {
      if (m.closest(".otvx-help, .otvx-toast, .otvx-empty, .otvx-login-help, " + POST_SEL)) { return false; }
      const r = m.getBoundingClientRect();
      return r.width >= 24 && r.height >= 16 && r.left < h.right && r.right > h.left && r.top < h.bottom &&
        r.bottom > h.top && (typeof m.checkVisibility !== "function" ||
        m.checkVisibility({ opacityProperty: true, visibilityProperty: true }));
    });
    help.classList.toggle("otvx-help-yield", hit);
  }

  // ---- placement : zone libre = sous l'en-tête de X, au-dessus du bandeau d'aide (jamais un focus caché dessous)
  function bottomLimit() {
    const h = help && help.isConnected ? help.getBoundingClientRect() : null;
    return h && h.height > 0 ? h.top - HELP_GAP : window.innerHeight - HELP_GAP;
  }
  function place(post) {
    const r = post.getBoundingClientRect();
    const room = bottomLimit() - TOP_GAP;
    const target = r.height <= room ? TOP_GAP + (room - r.height) / 2 : TOP_GAP;   // trop haut : son début visible
    window.scrollBy(0, Math.round(r.top - target));
  }
  function reveal(node) {   // bouton d'un post long hors champ : ramené dans la zone libre
    const r = node.getBoundingClientRect();
    const lim = bottomLimit();
    if (r.bottom > lim) { window.scrollBy(0, Math.ceil(r.bottom - lim)); }
    else if (r.top < TOP_GAP) { window.scrollBy(0, Math.floor(r.top - TOP_GAP)); }
  }

  // ---- focus des posts
  function setFocus(post) {
    exitActions();
    staleOk = false;
    if (focused && focused !== post) { focused.classList.remove("otvx-focus"); }
    focused = post;
    focusedKey = post ? permalink(post) : null;
    if (post) {
      post.classList.add("otvx-focus");
      place(post);
    }
    ensureHelp(!!help);
  }
  function firstInView(list) {
    return list.find((p) => p.getBoundingClientRect().bottom > 80) || list[0] || null;
  }
  // post long : la touche fait d'abord défiler sa partie cachée (au plus 60 % de la zone libre), puis change de post
  function scrollInside(post, dir) {
    const r = post.getBoundingClientRect();
    const lim = bottomLimit();
    const step = Math.round((lim - TOP_GAP) * 0.6);
    if (dir > 0 && r.bottom > lim + 4) { window.scrollBy(0, Math.min(step, Math.ceil(r.bottom - lim))); return true; }
    if (dir < 0 && r.top < TOP_GAP - 4) { window.scrollBy(0, -Math.min(step, Math.ceil(TOP_GAP - r.top))); return true; }
    return false;
  }
  function move(dir) {
    const list = posts();
    if (!list.length) { return; }
    const i = focused && focused.isConnected ? list.indexOf(focused) : -1;
    if (i < 0) { setFocus(firstInView(list)); return; }
    if (scrollInside(focused, dir)) { return; }
    const j = i + dir;
    if (j >= 0 && j < list.length) { setFocus(list[j]); }
    else if (dir > 0) { window.scrollBy({ top: Math.round(window.innerHeight * 0.6) }); }   // X charge la suite
  }

  // ---- mode actions (→) : focus NATIF sur les vrais boutons J'aime / Enregistrer du post au focus
  function usable(b) {
    if (b.disabled || b.getAttribute("aria-disabled") === "true" || b.closest("[hidden], [inert], [aria-hidden='true']")) {
      return false;
    }
    if (!shown(b)) { return false; }
    return typeof b.checkVisibility !== "function" || b.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  }
  function actionBar(post) {
    return rowOf(post);   // même groupe mixte : seuls les boutons de CE post sont retenus (actions)
  }
  // ---- rangée SCINDÉE (aucun [role=group] propre ne contient tous les boutons) : repli STRICT, sinon rien.
  // Exactement deux éléments d'action propres et visibles dans tout le post (groupés ou non), de genres distincts
  // (un J'aime/Aimé + un Enregistrer/Enregistré), chacun VRAI <button> (activation native par OK) qui ne peut envoyer
  // aucun formulaire (type=button, ou hors de tout <form>), jamais un lien ni un rôle imité, dans un [role=group]
  // propre. Post cité, bouton masqué/désactivé, doublon, troisième élément ou contrôle non natif : liste vide.
  // Groupe commun : rowOf seul décide (jamais ce repli).
  function nativeAction(b) {
    return b.tagName === "BUTTON" && (b.type === "button" || !b.form);
  }
  function splitRow(post) {
    const groups = own(post, '[role="group"]');
    const bs = own(post, ACTION_SEL).filter(usable);
    if (bs.length !== 2 || kindOf(bs[0]) === kindOf(bs[1])) { return []; }
    if (!bs.every((b) => nativeAction(b) && groups.some((g) => g.contains(b)))) { return []; }
    if (groups.some((g) => bs.every((b) => g.contains(b)))) { return []; }
    return bs;
  }
  function actions(post) {
    if (!post || !post.isConnected) { return []; }
    const bar = actionBar(post);
    const list = bar ? Array.from(bar.querySelectorAll(ACTION_SEL)).filter((b) => ownerPost(b) === post && usable(b))
      : splitRow(post);
    const m = nativeMute(post);   // vrai bouton son du lecteur de la vidéo propre : dernier arrêt de →
    return list.slice(0, ACTIONS_MAX - 1).concat(m ? [m] : []);
  }
  function actionButton(node) {   // reconnaître le bouton même si sa cellule perd son marqueur ; actionValid vérifie le post
    return !!node && node.nodeType === 1 && (chosenButtons.has(node) || node.matches(ACTION_SEL));
  }
  // genre d'après le data-testid COURANT (paires de ACTION_TESTIDS) ; -1 : plus un bouton d'action reconnu
  function kindOf(node) {
    const i = node && node.nodeType === 1 ? ACTION_TESTIDS.indexOf(node.getAttribute("data-testid")) : -1;
    return i >= 0 ? i >> 1 : node && node.nodeType === 1 && MUTE_RE.test(muteLabel(node)) ? 2 : -1;
  }
  function muteLabel(node) { return (node.getAttribute("aria-label") || "").trim(); }
  // UNIQUE bouton son du lecteur (data-testid videoPlayer) de l'unique vidéo propre du post : vrai <button> ou
  // [role=button] focalisable, visible, propre au post ; aucun ou plusieurs : null (repli « muted »)
  function nativeMute(post) {
    const v = soundTarget(post);
    const pl = v ? v.closest('[data-testid="videoPlayer"]') : null;
    if (!pl || !post.contains(pl)) { return null; }
    const ms = Array.from(pl.querySelectorAll('button, [role="button"][tabindex]')).filter((b) =>
      ownerPost(b) === post && MUTE_RE.test(muteLabel(b)) && usable(b) && (b.tagName !== "BUTTON" || nativeAction(b)));
    return ms.length === 1 ? ms[0] : null;
  }
  function clearActMarks(keep) {   // anneau d'action : jamais sur un autre nœud (copie ou remplaçant posé par X)
    for (const n of Array.from(document.querySelectorAll("[" + ACT_ATTR + "]"))) {
      if (n !== keep) { n.removeAttribute(ACT_ATTR); }
    }
  }
  // Entrée sur un vrai bouton : Chromium génère le clic au keypress. Ne pas armer AUSSI
  // un gestionnaire délégué du parent au keydown : si le clic remplace le bouton, le keyup
  // arrive sur BODY et peut inverser l’action. Laisser le bouton, ses vétos, le clic natif
  // et sa propagation intacts. Aucun changement pour les rôles ARIA (activation au keyup).
  function nativeEnter(e) {
    const w = okWatch;
    if (!w || w.ev !== e || w.btn !== e.currentTarget || e.target !== w.btn ||
        e.key !== "Enter" || e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey ||
        e.metaKey || e.shiftKey || !nativeAction(w.btn)) { return; }
    e.stopPropagation();
  }
  function focusAction(btn) {
    clearWarning();
    exitSound();
    clearActMarks(btn);
    if (!chosenButtons.has(btn)) {
      chosenButtons.add(btn);
      if (nativeAction(btn)) { btn.addEventListener("keydown", nativeEnter); }
    }
    actEl = btn;
    actKind = kindOf(btn);
    btn.setAttribute(ACT_ATTR, "");
    focused.setAttribute(ACTING_ATTR, "");
    try { btn.focus({ preventScroll: true }); } catch (err) { /* retiré */ }
    reveal(btn);
    ensureHelp(true);
  }
  function exitActions() {
    clearWarning();
    if (heldAction) { endHold(); okWatch = null; stopState(); }
    const hadOffer = !!offer;
    offer = null;
    exitSound();
    if (actEl && document.activeElement === actEl) { actEl.blur(); }
    if (actEl) { clearActMarks(null); }
    if (focused) { focused.removeAttribute(ACTING_ATTR); }
    const was = !!actEl || hadOffer;
    actEl = null;
    actKey = null;
    actKind = -1;
    if (was) { ensureHelp(!!help); }
  }
  function leaveButton(node) {   // bouton d'action au focus (choisi ou non) : focus rendu au post, rien d'activé
    if (node !== actEl) { try { node.blur(); } catch (err) { /* retiré */ } }
    exitActions();
  }
  function quitActions() {   // sortie SANS cible vérifiable : ← immédiat absorbé (jamais un partage accidentel) et OK
    // consommé jusqu'à une flèche (jamais l'ouverture du post par un OK destiné au bouton perdu)
    exitActions();
    leftGuardUntil = performance.now() + LEFT_GUARD_MS;
    staleOk = true;
  }
  // X a remplacé le bouton choisi (J'aime -> Aimé) : focus remis à l'UNIQUE bouton du MÊME genre du MÊME post
  // (permalien inchangé) ; focus seulement, jamais une activation ; faux si la cible n'est plus vérifiable — genre
  // disparu (J'aime retiré, Enregistrer resté au même rang) ou ambigu : jamais un bouton d'un autre genre
  function restoreAct() {
    if (!actEl || actEl.isConnected || !focused || !focused.isConnected || actKey === null ||
        !document.hasFocus() || document.hidden || !topLevel(focused) || !NAV || !NAV.renderedPost(focused) ||
        !focused.closest(COLUMN_SEL) || focused.closest(COLUMN_SEL) !== document.querySelector(COLUMN_SEL) ||
        actKind < 0 || permalink(focused) !== actKey) { return false; }
    const same = actions(focused).filter((b) => kindOf(b) === actKind);
    if (same.length !== 1) { return false; }
    if (actKind < 2 && (same[0].closest('[role="link"]') || quotedMedia(focused, same[0]))) { return false; }
    // Si le bouton disparaît pendant OK, cibler le nouveau maintenant détournerait le keyup de la page.
    // Laisser le focus natif intact ; la sélection sera revérifiée au refresh après relâchement.
    if (heldAction) { clearActMarks(null); return true; }
    focusAction(same[0]);
    return true;
  }
  function enterActions() {
    if (!focused || !focused.isConnected) {
      const list = posts();
      if (!list.length) { toast(MSG_PICK); return; }
      setFocus(firstInView(list));
    }
    const key = permalink(focused);
    const list = actions(focused);
    const v = soundTarget(focused);
    if (!key || key !== focusedKey || (!list.length && !v)) { toast(MSG_NOACT); return; }
    if (!list.length) { enterSound(v); return; }   // vidéo sans J'aime / Enregistrer : → va droit au son
    actKey = key;
    focusAction(list[0]);
  }
  function cycleAction() {
    if (!focused || !focused.isConnected || permalink(focused) !== actKey) { exitActions(); toast(MSG_STALE); return; }
    const list = actions(focused);
    if (!list.length) { exitActions(); toast(MSG_NOACT); return; }
    if (offer) {
      if (!actionValid(actEl) || !offerValid()) { loseOffer(); return; }
      if (actEl === offer.last) {
        const picked = offer;
        exitActions();   // aucun vrai bouton ne reste au focus pour le prochain OK
        picked.selected = true;
        offer = picked;
        ensureHelp(true);
        if (toastEl && toastEl.textContent === MSG_X_SAME[0]) { toastEl.hidden = true; }
        return;
      }
    }
    const i = list.indexOf(actEl);
    const v = soundTarget(focused);
    if (v && i === list.length - 1 && kindOf(actEl) !== 2) { enterSound(v); return; }   // repli sans bouton son natif
    const j = i < 0 ? 0 : (i + 1) % list.length;
    focusAction(list[j]);
  }
  // OK sur un bouton d'action : laissé à Chromium SEULEMENT si c'est le bouton choisi, au focus réel, du post choisi,
  // toujours du même permalien, toujours dans sa rangée visible et toujours du MÊME genre (X peut muer le nœud sur place)
  function actionValid(node) {
    return !!actEl && node === actEl && actEl.isConnected && !!focused && focused.isConnected &&
           !!NAV && !!focused.closest(COLUMN_SEL) && NAV.renderedPost(focused) &&
           ownerPost(actEl) === focused && actKey !== null && permalink(focused) === actKey &&
           actKind >= 0 && kindOf(actEl) === actKind && actions(focused).indexOf(actEl) >= 0;
  }
  // Chromium n'active un <button> qu'avec Entrée (keypress « \r » -> clic natif de confiance) et seulement si la page
  // n'a pas empêché l'action par défaut du keydown. On OBSERVE ce clic, jamais on ne le remplace : sans lui, un message
  // dit pourquoi (touche, page, aucun clic) au lieu d'un « OK Activer » muet. [role=button] : la page agit elle-même
  // (keyup), aucun clic attendu. Ensuite (clic vu, ou [role=button]) : état AFFICHÉ du même genre relu après STATE_MS
  // après le RELÂCHEMENT. Ni le texte d’une notification ni un clic ne prouvent la persistance du compte.
  function endHold() {
    if (heldAction) { clearTimeout(heldAction.timer); heldAction = null; }
  }
  function watchOk(e, btn) {
    clearWarning();
    endHold();
    if (offer) { offer = null; ensureHelp(true); }
    okWatch = null;
    stopState();
    if (actKind > 1) { return; }
    heldAction = { code: e.code || e.key, timer: setTimeout(quitActions, OK_HOLD_MS) };
    if (btn.tagName === "BUTTON") {
      if (e.key === "Select" || e.key === "Accept") { toast(MSG_OK_KEY); return; }
      okWatch = { btn: btn, ev: e, clicked: false };
    }
    watchState();
  }
  function okReleased(e) {   // relâché du MÊME OK (tenu compris) : aucun clic natif vu -> dit, jamais un clic forgé
    if (!heldAction || !e.isTrusted || keyAction(e) !== "ok" || (e.code || e.key) !== heldAction.code) { return; }
    endHold();
    // Ne jamais refocaliser pendant la propagation du keyup ; le site peut encore changer sa rangée.
    if (actEl && !actEl.isConnected && !refreshTimer) { refreshTimer = setTimeout(refresh, REFRESH_MS); }
    const state = stWatch;
    if (state) { state.timer = setTimeout(() => judgeState(state), STATE_MS); }
    const w = okWatch;
    if (!w) { return; }
    okWatch = null;
    if (!w.clicked) { stopState(); toast(w.ev.defaultPrevented ? MSG_OK_PAGE : MSG_OK_NONE); }
  }
  // état AFFICHÉ de l'unique bouton visible de ce genre du post (data-testid courant + aria-pressed) ; null si ambigu
  function kindState(post, kind) {
    const bs = own(post, ACTION_SEL).filter((b) => kindOf(b) === kind && usable(b));
    return bs.length === 1 ? bs[0].getAttribute("data-testid") + "|" + (bs[0].getAttribute("aria-pressed") || "") : null;
  }
  function stopState() {
    if (stWatch) { clearTimeout(stWatch.timer); stWatch = null; }
  }
  function watchState() {   // lecture seule ; un nouvel OK remplace le suivi précédent (double OK)
    const before = focused ? kindState(focused, actKind) : null;
    if (before === null) { okWatch = null; return; }
    const w = { post: focused, key: actKey, kind: actKind, before: before, timer: 0 };
    stWatch = w;
  }
  function judgeState(w) {
    if (stWatch !== w) { return; }
    stWatch = null;
    const p = w.post;
    // post, sélection ou permalien changés, fenêtre modale : rien n'est reproché à X
    if (focused !== p || !p.isConnected || focusedKey !== w.key || permalink(p) !== w.key || dialogOpen() ||
        actKey !== w.key || actKind !== w.kind || !NAV || !NAV.renderedPost(p)) { return; }
    if (kindState(p, w.kind) === w.before) {
      toast(MSG_X_SAME[w.kind]);
      warning = w;
      if (w.kind === 0 && actionValid(document.activeElement)) { offerIntent(w); }
    }
  }

  // ---- son (→ après le dernier bouton) : l'UNIQUE <video> propre, visible, hors post cité, du post choisi. Post cité
  // = article imbriqué (ownerPost) OU bloc portant son propre auteur (User-Name) sans celui du post. Zéro ou plusieurs
  // vidéos : aucune cible (jamais un choix au rang). Lecture seule ici ; seul toggleSound modifie, sur un OK vérifié.
  function quotedMedia(post, node) {
    const head = post.querySelector('[data-testid="User-Name"]');
    for (let e = node.parentElement; e && e !== post; e = e.parentElement) {
      if (!(head && e.contains(head)) && e.querySelector('[data-testid="User-Name"]')) { return true; }
    }
    return false;
  }
  function soundTarget(post) {
    if (!post || !post.isConnected) { return null; }
    const vs = own(post, "video").filter((v) => shown(v) && !v.closest("[hidden], [inert]") && !quotedMedia(post, v) &&
      (typeof v.checkVisibility !== "function" || v.checkVisibility({ visibilityProperty: true })));
    return vs.length === 1 ? vs[0] : null;
  }
  // cible encore vérifiable : même nœud vidéo, toujours l'unique vidéo du MÊME post (permalien du choix), rendu
  function soundValid() {
    return !!sndEl && sndEl.isConnected && !!focused && focused.isConnected && !!NAV && !!focused.closest(COLUMN_SEL) &&
           NAV.renderedPost(focused) && sndKey !== null && focusedKey === sndKey && permalink(focused) === sndKey &&
           soundTarget(focused) === sndEl && !dialogOpen();
  }
  function enterSound(v) {
    const key = focusedKey;
    exitActions();
    sndEl = v;
    sndKey = key;
    v.setAttribute(SND_ATTR, "");
    focused.setAttribute(ACTING_ATTR, "");
    reveal(v);
    toast(MSG_SND_PICK[v.muted ? 0 : 1], true);
    ensureHelp(true);
  }
  function exitSound() {
    for (const n of Array.from(document.querySelectorAll("[" + SND_ATTR + "]"))) { n.removeAttribute(SND_ATTR); }
    const was = !!sndEl;
    sndEl = null;
    sndKey = null;
    // Le prochain OK vise désormais un autre contrôle : retirer seulement l'ancienne consigne audio.
    if (was && soundToast && toastEl) { clearTimeout(toastTimer); toastEl.hidden = true; soundToast = false; }
    if (was && focused) { focused.removeAttribute(ACTING_ATTR); }
    if (was) { ensureHelp(!!help); }
  }
  function toggleSound() {   // REPLI sans bouton son natif ; OK humain vérifié : CETTE vidéo seulement, jamais lancée
    const v = sndEl;
    v.muted = !v.muted;
    toast(v.muted ? MSG_SND_OFF : v.paused ? MSG_SND_PAUSED : v.volume === 0 ? MSG_SND_ZERO : MSG_SND_ON, true);
    ensureHelp(true);   // si X recoupe ensuite le son, « volumechange » remet l'aide à « Activer le son »
  }
  // mode son : ← revient au post (jamais un partage, garde de sortie), OK bascule, → revient au premier bouton
  function soundKey(a) {
    if (a === "left") { exitSound(); leftGuardUntil = performance.now() + LEFT_GUARD_MS; return; }
    if (!soundValid()) { quitActions(); toast(MSG_STALE); return; }   // vidéo ou post changé : rien basculé
    if (a === "ok") { toggleSound(); return; }
    const list = actions(focused);
    if (list.length) { actKey = sndKey; focusAction(list[0]); }
  }

  // Web Intent officiel : uniquement le permalien horodaté de l'auteur, jamais une citation ni le texte.
  // On garde l'identifiant en chaîne : les identifiants X dépassent la précision des Number.
  function ownId(post, key) {
    const links = own(post, 'a[href*="/status/"]').filter(a => a.querySelector("time") &&
      !a.parentElement.closest('[role="link"]') && !quotedMedia(post, a));
    if (links.length !== 1 || !usable(links[0]) || !PERMALINK_RE.test(key)) { return null; }
    const raw = links[0].getAttribute("href"), id = key.split("/")[3];
    return (raw === key || raw === "https://x.com" + key) && /^[1-9][0-9]{0,19}$/.test(id) ? id : null;
  }
  function offerIntent(w) {
    const buttons = actions(w.post).filter(b => kindOf(b) < 2);
    if (buttons.length < 1 || buttons.length > 2 || buttons[0] !== actEl ||
        (buttons.length === 2 && kindOf(buttons[1]) !== 1)) { return; }
    offer = { post: w.post, key: w.key, heart: actEl, last: buttons[buttons.length - 1], selected: false };
    if (!offerValid()) { offer = null; return; }
    ensureHelp(true);
  }
  function offerValid() {
    const o = offer, p = focused;
    if (!o || !p || p !== o.post || !p.isConnected || !topLevel(p) || p.closest(COLUMN_SEL) !== document.querySelector(COLUMN_SEL) ||
        !p.closest(COLUMN_SEL) || inIntent() ||
        location.origin !== "https://x.com" || document.hidden || !document.hasFocus() || dialogOpen() ||
        !NAV || !NAV.renderedPost(p) || focusedKey !== o.key || permalink(p) !== o.key || !ownId(p, o.key)) { return false; }
    const heartBox = o.heart.getBoundingClientRect();
    if (heartBox.bottom <= 0 || heartBox.top >= innerHeight || heartBox.left >= innerWidth || heartBox.right <= 0) { return false; }
    const state = kindState(p, 0), bs = actions(p).filter(b => kindOf(b) < 2);
    return (state === ACTION_TESTIDS[0] + "|" || state === ACTION_TESTIDS[0] + "|false") &&
      !o.heart.closest('[role="link"]') && !quotedMedia(p, o.heart) &&
      (o.last === o.heart || (kindOf(o.last) === 1 && !o.last.closest('[role="link"]') && !quotedMedia(p, o.last))) &&
      bs[0] === o.heart && bs.length === (o.last === o.heart ? 1 : 2) && bs[bs.length - 1] === o.last;
  }
  function loseOffer() {
    // Une bascule tardive du cœur invalide l’offre sans inventer un changement de fil.
    const changed = offer && !offer.selected && focused && offer.post === focused && offer.heart === actEl &&
      actionValid(document.activeElement) && (actEl.getAttribute("data-testid") === ACTION_TESTIDS[1] ||
        actEl.getAttribute("aria-pressed") === "true");
    quitActions();
    lostOffer = true;
    if (!changed) { toast(MSG_STALE); }
  }
  function intentKey(a, e) {
    const ae = document.activeElement;
    if (e.repeat) { return; }
    if (a === "left") { exitActions(); leftGuardUntil = performance.now() + LEFT_GUARD_MS; return; }
    if ((ae !== document.body && ae !== document.documentElement) || !offerValid()) {
      loseOffer(); return;
    }
    if (a === "ok") {
      if (!e.isTrusted || e.defaultPrevented || !help || !help.isConnected || !shown(help) ||
          !help.checkVisibility({ opacityProperty: true, visibilityProperty: true }) ||
          !help.classList.contains("otvx-via")) { quitActions(); return; }
      const id = ownId(focused, offer.key);
      quitActions();
      if (id) { location.assign("https://x.com/intent/like?tweet_id=" + id); }
      return;
    }
    exitActions();
    if (a === "right") {
      const mute = nativeMute(focused), v = soundTarget(focused);
      if (mute) { actKey = focusedKey; focusAction(mute); }
      else if (v) { enterSound(v); }
      else { enterActions(); }
    } else { move(a === "up" ? -1 : 1); }
  }

  // ---- OK : permalien du post au focus (même origine, format exact)
  function permalink(post) {
    const a = own(post, 'a[href*="/status/"]').find((x) => x.querySelector("time")) || null;
    if (!a) { return null; }
    let u = null;
    try { u = new URL(a.getAttribute("href"), location.origin); } catch (e) { return null; }
    return u.origin === location.origin && PERMALINK_RE.test(u.pathname) ? u.pathname : null;
  }
  function open() {
    const ae = document.activeElement;
    const onPost = !ae || ae === document.body || ae === document.documentElement || ae === focused ||
                   (focused && focused.contains(ae) && !control(ae));
    if (!focused || !focused.isConnected || !onPost) { return false; }   // bouton/lien/champ au focus : natif
    if (staleOk) { toast(MSG_STALE); return true; }   // OK destiné à un bouton perdu : rien d'ouvert
    const p = permalink(focused);
    if (!p || p !== focusedKey || !NAV || !NAV.renderedPost(focused)) { return true; }   // consume stale OK
    location.assign(p);
    return true;
  }

  // ---- ← : partage du post au focus (texte et auteur VISIBLES du post lui-même, jamais du post cité)
  function extract(post) {
    const t = own(post, '[data-testid="tweetText"]')[0] || null;
    const u = own(post, '[data-testid="User-Name"]')[0] || null;
    const text = clean(t ? t.innerText : "", TEXT_MAX);
    let author = "";
    if (u) {
      const raw = u.innerText || "";
      const name = (raw.split("\n").map((s) => s.trim()).filter(Boolean)[0] || "").replace(HANDLE_RE, "").replace(/[·•]/g, "").trim();
      const handle = (raw.match(HANDLE_RE) || [""])[0];
      author = clean([name, handle].filter(Boolean).join(" "), AUTHOR_MAX);
    }
    return { author: author, text: text };
  }
  function shareFocused() {
    if (sharing) { return; }
    // A connected cell can now represent a different post. Verify the selection
    // against the current rendered feed BEFORE reading any author or message.
    if (!focusedKey || !posts().includes(focused) || permalink(focused) !== focusedKey) {
      setFocus(null); toast(MSG_PICK); return;
    }
    const p = extract(focused);
    sharing = true;
    try {
      chrome.runtime.sendMessage({ type: "share", author: p.author, text: p.text }, (r) => {
        sharing = false;
        void chrome.runtime.lastError;
        toast(r && typeof r.message === "string" ? r.message : MSG_FAIL);
      });
    } catch (e) {
      sharing = false;
      toast(MSG_FAIL);
    }
  }

  function onKey(e) {
    if (!e.isTrusted) { return; }   // touche synthétique d'une page (script de X ou injecté) : jamais d'action OpenTV
    if (inIntent()) { return; }   // la décision est laissée à la page de X
    const a = keyAction(e);
    if (!a) { return; }
    const ae = document.activeElement;
    if (offer && !offerValid()) { loseOffer(); }
    if (lostOffer && !dialogOpen() && !editable(ae) && feedMode() && NAV.feedReady()) {
      if (a === "up" || a === "down") { lostOffer = false; }
      else {
        e.preventDefault(); e.stopImmediatePropagation(); NAV.markHandled(e);
        if (a === "left") { lostOffer = false; leftGuardUntil = performance.now() + LEFT_GUARD_MS; }
        else if (!e.repeat) { toast(MSG_STALE); }
        return;
      }
    }
    if (offer && offer.selected) {
      if (editable(ae)) { quitActions(); return; }
      intentKey(a, e);
      e.preventDefault(); e.stopImmediatePropagation(); NAV.markHandled(e);
      return;
    }
    // Une répétition après retrait du nœud ne vaut pas une nouvelle sélection ; pas de transfert vers →.
    if (heldAction && actEl && (a === "right" || (a === "ok" && e.repeat && ae !== actEl)) &&
        !dialogOpen() && (ae === actEl || ae === document.body || ae === document.documentElement)) {
      e.preventDefault(); e.stopImmediatePropagation(); NAV.markHandled(e);
      return;
    }
    const acting = actionButton(ae) || (!!actEl && ae === actEl);
    // Chromium retains native focus through recycling, even at opacity:0. Validate OK before
    // yielding to recovery (including a focus restored by the site AFTER refresh). Controls
    // inside the current modal keep their own navigation; the feed behind it cannot activate.
    if (a === "ok" && acting) {
      if (e.repeat || !actionValid(ae) || dialogOpen()) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (NAV) { NAV.markHandled(e); }
        if (!e.repeat) { okWatch = null; leaveButton(ae); staleOk = true; toast(MSG_STALE); }
      } else { watchOk(e, ae); }   // verified native button: Chromium activates, observed only, never substituted
      return;
    }
    const feed = feedMode();
    if (!feed || dialogOpen() || (NAV && !NAV.feedReady())) { return; }   // vide : contrôles natifs, nav.js
    // Mode son : toutes les touches sauf ↑ ↓ consommées ici (jamais l'ouverture du post, un partage ni un contrôle
    // natif) ; une touche tenue ne rebascule jamais ; ↑ ↓ quittent le mode et naviguent normalement ci-dessous.
    if (sndEl) {
      if (editable(ae) || a === "up" || a === "down") { exitSound(); }
      else {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (NAV) { NAV.markHandled(e); }
        if (!e.repeat) { soundKey(a); }
        return;
      }
    }
    if (editable(ae)) {   // saisie : touches natives, sauf ↑ ↓ qui quittent un champ autofocusé / d'une ligne
      if (!((a === "up" || a === "down") && NAV && NAV.leaveField(ae))) { return; }
      ae.blur();
    }
    // Intention « actions » sans cible vérifiable (X a remplacé le bouton juste après OK : focus retombé sur la page ou
    // le post AVANT le prochain refresh) : ← sort SANS partager, OK n'ouvre ni n'active rien (focus remis au bouton du
    // même genre s'il est vérifiable), → idem, ↑ ↓ normaux. Contrôle DISTINCT au focus : mode quitté, sa commande native reste.
    if (actEl && ae !== actEl && !actionButton(ae)) {
      const onPage = !ae || ae === document.body || ae === document.documentElement || (!!focused && focused.contains(ae));
      if (onPage && a !== "up" && a !== "down") {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (NAV) { NAV.markHandled(e); }
        if (a === "left") { quitActions(); staleOk = false; }   // retour explicite au post : OK l'ouvrira ensuite
        else if (e.repeat || !restoreAct()) { quitActions(); if (a === "ok" && !e.repeat) { toast(MSG_STALE); } }
        return;
      }
      quitActions();
    }
    if (a !== "ok") { staleOk = false; }   // une flèche = nouvelle sélection explicite
    let used = false;
    if (a === "ok") {
      used = !e.repeat && open();
    } else if (a === "right") {
      used = true;
      if (!e.repeat) { if (acting && actEl === ae) { cycleAction(); } else { enterActions(); } }
    } else if (a === "left") {
      used = true;
      if (acting) {   // retour au post, JAMAIS un partage (répétitions et ← immédiat absorbés ensuite)
        leaveButton(ae);
        leftGuardUntil = performance.now() + LEFT_GUARD_MS;
      } else if (!e.repeat && performance.now() >= leftGuardUntil) { shareFocused(); }
    } else {   // ↑ ↓ : navigation normale entre posts (le mode actions est quitté)
      used = true;
      if (acting) { leaveButton(ae); }
      move(a === "up" ? -1 : 1);
    }
    if (used) {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (NAV) { NAV.markHandled(e); }
    }
  }

  function refresh() {
    refreshTimer = 0;
    const on = feedMode();
    document.documentElement.classList.toggle("otvx-tv", on);
    markLanes(on);
    // Retirer l’avis devenu faux après une mise à jour tardive, sans annoncer un succès.
    if (warning && (!on || dialogOpen() || focused !== warning.post || !focused.isConnected ||
        permalink(focused) !== warning.key || actKind !== warning.kind || kindState(focused, actKind) !== warning.before)) {
      clearWarning();
    }
    if (focused && !focused.isConnected) { focused = null; focusedKey = null; }
    if (offer && !offerValid()) { loseOffer(); }
    if (actEl && document.activeElement !== actEl) {
      // X a remplacé le bouton (J'aime -> Aimé) dans le MÊME post : focus remis au bouton du même genre ; sinon mode
      // quitté, ← immédiat absorbé (garde de sortie) et OK consommé jusqu'à une flèche
      const ae = document.activeElement;
      const keep = on && !dialogOpen() && (!ae || ae === document.body || ae === document.documentElement);
      if (!(keep && restoreAct())) { quitActions(); }
    } else if (actEl && (!focused || permalink(focused) !== actKey || kindOf(actEl) !== actKind)) {
      quitActions();   // DOM réutilisé par X pour un autre post, ou bouton muté en un autre genre : jamais d'action
      toast(MSG_STALE);
    } else if (sndEl && !soundValid()) {
      quitActions();   // vidéo remplacée, post recyclé, fenêtre modale : mode son quitté, OK consommé jusqu'à une flèche
      toast(MSG_STALE);
    }
    ensureHelp(on && !dialogOpen() && (!NAV || NAV.feedReady()));
    yieldHelp();
  }
  const observer = new MutationObserver((records) => {
    if (records.length && records.every((r) => r.type === "characterData"
        ? !r.target.parentElement?.closest(POST_SEL) : r.target.nodeType === 1 &&
        r.target.closest('.otvx-empty, .otvx-login-help, .otvx-help, .otvx-toast'))) { return; }
    if (!refreshTimer) { refreshTimer = setTimeout(refresh, REFRESH_MS); }
  });
  observer.observe(document.documentElement, { childList: true, characterData: true, subtree: true, attributes: true,
    attributeFilter: ["hidden", "inert", "aria-hidden", "aria-busy", "data-testid", "role", "style", "class",
                    "aria-label", "aria-pressed", "href"] });
  window.addEventListener("keydown", onKey, true);
  // message de X glissé par animation/transition CSS (aucune mutation DOM) : géométrie relue à la fin du mouvement
  document.addEventListener("animationend", yieldHelp, true);
  document.addEventListener("transitionend", yieldHelp, true);
  // libellé de l'aide = état « muted » COURANT de la vidéo choisie (X peut le changer lui-même) ; lecture seule
  document.addEventListener("volumechange", (e) => { if (sndEl && e.target === sndEl) { ensureHelp(!!help); } }, true);
  // A site keydown handler can recycle the cell AFTER our capture and BEFORE Chromium's
  // native keyboard click. Veto that default action too; never dispatch or replace it. A veto is visible: the mode
  // is left (ring and « OK Activer » removed) and OK is consumed until an arrow, never a silent dead button.
  window.addEventListener("click", (e) => {
    if (inIntent() || !e.isTrusted || e.detail !== 0 || !(actionButton(e.target) || e.target === actEl)) { return; }
    if (e.target !== document.activeElement || !actionValid(e.target) || dialogOpen()) {
      e.preventDefault();
      e.stopImmediatePropagation();
      okWatch = null;
      stopState();
      quitActions();
      toast(MSG_STALE);
      return;
    }
    if (okWatch && okWatch.btn === e.target) { okWatch.clicked = true; }
  }, true);
  window.addEventListener("keyup", okReleased, true);
  function clearOffer() {
    okWatch = null;
    stopState();
    clearWarning();
    if (offer) { quitActions(); lostOffer = true; }
    else if (heldAction || (actEl && !actEl.isConnected)) { quitActions(); }
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) { clearOffer(); } });
  window.addEventListener("blur", clearOffer);
  window.addEventListener("pagehide", clearOffer, true);
  refresh();
})();
