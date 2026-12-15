// OpenTV Pi — tuile X en MODE COMPTE (OPENTV_X_ACCOUNT=1) : l'application X d'OpenTV (client apps/x-tv/web, modules
// tels quels) reliée au compte X officiel par le service TV (opentv_pi/xaccount.py + xaccountlink.py).
// Parcours, télécommande seule (← → OK ; Échap/Retour arrière du clavier = sortie de l'écran, jamais nécessaire) :
//   « Connecter » -> QR LOCAL (qrcode.js livré, aucun service externe) de l'URL officielle x.com/i/oauth2/authorize
//   générée par le service -> le téléphone approuve chez X -> callback HTTPS du service -> compte relié -> fil.
//   « Annuler » (QR) et « Déconnecter le compte X » (menu « Compte X » du fil, puis confirmation) sont des boutons.
// Jamais de démo (createDemoData non importé, ?mode=demo ignoré), jamais de jeton ni de code dans cette page (le
// service ne renvoie que l'URL d'autorisation, sans secret ni verifier), aucun stockage, aucun cookie, aucune
// navigation vers x.com : le profil du kiosque n'est pas touché. Budget API à zéro tant que le propriétaire n'a rien
// autorisé : la page le dit et ne demande même pas le fil.
// La touche Retour Samsung (KEY_EXIT 174) n'atteint jamais la page en keydown : remote.mjs reçoit l'appui relayé par le
// service (un pas du client, tenue = /tv) ; sans accusé de la page (figée, module absent), le filet d'opentv-x-escape
// relance le kiosque vers /tv ; un QR en cours est alors annulé par le service (plus interrogé depuis 15 s).
const HOME = '/tv';
const ACCOUNT = '/api/x/account';
const API = Object.freeze([ACCOUNT, ACCOUNT + '/connect', ACCOUNT + '/cancel', ACCOUNT + '/disconnect',
  '/api/x/status', '/api/x/feed', '/api/x/action']);
const AUTHORIZE = 'https://x.com/i/oauth2/authorize?';
const MEDIA_ORIGINS = Object.freeze(['https://video.twimg.com']); // = media-src de la CSP (xaccount.CSP)
const POLL_MS = 2000;
const TV_KEY = document.querySelector('meta[name="opentv-tv-key"]')?.getAttribute('content') || '';
const root = document.getElementById('app');
let leaving = false;
let app = null;        // client X (fil) quand il est monté
let screen = null;     // écran de compte : { kind, buttons:[{id,label,danger?}], nodes, focus, onBack }
let busy = false;      // une opération de compte à la fois (OK tenu, double OK)
let pollTimer = 0;
let tickTimer = 0;
let lastView = null;
let mods = null;
let phase = 'boot';   // boot | account (écrans de compte) | error | connected (fil) — Retour relayé : remote.mjs

// Transport : seulement les chemins du contrat, même origine, clé TV en en-tête. Clé périmée (service redémarré) :
// la page est rechargée UNE fois si elle a plus de 5 s ; la requête refusée n'a rien écrit (portes avant tout appel).
export function keyedFetch(base = globalThis.fetch.bind(globalThis)) {
  return async (url, init = {}) => {
    const u = new URL(url, location.href);
    if (u.origin !== location.origin || !API.includes(u.pathname) || u.search || u.hash) throw new TypeError('chemin refusé');
    const headers = new Headers(init.headers || {});
    headers.set('X-OpenTV-TV', TV_KEY);
    const r = await base(u.pathname, { ...init, headers, credentials: 'same-origin', redirect: 'error', cache: 'no-store' });
    if (r.status === 403 && !leaving && performance.now() > 5000) {
      let body = null;
      try { body = await r.clone().json(); } catch { /* corps inattendu : rien */ }
      if (body && body.error === 'tv_key') { leaving = true; location.reload(); }
    }
    return r;
  };
}
const f = keyedFetch();

async function getView() {
  try {
    const r = await f(ACCOUNT, { method: 'GET', headers: { Accept: 'application/json' } });
    if (!r.ok) return null;
    const v = await r.json();
    return v && v.ok === true && v.mode === 'compte' ? v : null;
  } catch { return null; }
}

async function post(path) {
  try {
    const r = await f(path, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: '{}' });
    let b = null;
    try { b = await r.json(); } catch { /* rien */ }
    return { status: r.status, body: b };
  } catch { return { status: 0, body: null }; }
}

// ---------------------------------------------------------------------------------------------------------- textes
const REASONS = {
  cancelled: 'Connexion annulée : rien n’a été envoyé à X.',
  expired: 'Le QR a expiré : rien n’a été relié. Tu peux recommencer.',
  denied: 'Autorisation refusée sur le téléphone : OpenTV n’a reçu aucun accès.',
  failed: 'La connexion n’a pas abouti : rien n’a été conservé.',
  insufficient_scope: 'Autorisation incomplète (droits de lecture manquants) : rien n’a été conservé.',
  reconnect_required: 'X demande une nouvelle autorisation (jeton expiré ou révoqué) : reconnecte le compte.',
  disconnected: 'Compte déconnecté : les jetons ont été effacés de la boîte.',
};
const HOWTO = 'OK sur « Connecter » affiche un QR. Scanne-le avec l’appareil photo du téléphone : la page officielle ' +
  'de X s’ouvre, tu t’y connectes si besoin et tu acceptes. Rien n’est tapé sur la télé ; OpenTV ne voit jamais ton ' +
  'mot de passe.';
const FEED_REFUSED = {
  api_disabled: 'Compte relié. Lecture du fil désactivée : aucun budget d’API n’est autorisé sur cette boîte. ' +
    'Aucune requête n’est envoyée à X, donc aucun coût. Pour ton fil actuel, reviens à OpenTV et choisis la tuile X.',
  budget_exhausted: 'Plafond quotidien de requêtes atteint sur cette boîte. Rien n’est envoyé à X avant minuit UTC.',
  credits: 'X refuse la lecture : crédits d’API épuisés ou plafond de dépense atteint dans la console X. OpenTV ne ' +
    'facture rien et ne réessaie pas tout seul.',
  rate_limited: 'X limite temporairement les lectures. Réessaie dans quelques minutes.',
  forbidden: 'X refuse l’accès au fil pour cette application (droits ou offre insuffisants).',
  auth: 'X n’accepte plus l’autorisation de ce compte. Déconnecte-le puis reconnecte-le.',
  upstream: 'Fil X indisponible pour le moment. Aucune autre publication n’est affichée.',
};

// ---------------------------------------------------------------------------------------------------------- écrans
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

function stopTimers() {
  clearTimeout(pollTimer); pollTimer = 0;
  clearInterval(tickTimer); tickTimer = 0;
}

function unmountApp() {
  if (!app) return;
  const a = app;
  app = null;
  try { a.destroy(); } catch { /* lecteurs déjà rendus */ }
}

// Un écran = titre, paragraphes, rangée de boutons (← →, OK). `onBack` : Échap/Retour arrière du clavier.
function show(kind, { title, lines = [], buttons, focus = 0, extra = null, onBack = null }) {
  unmountApp();
  stopTimers();
  root.textContent = '';
  const box = el('section', 'otxa-panel');
  box.setAttribute('role', 'alert');
  box.append(el('h1', '', title));
  for (const l of lines) if (l) box.append(el('p', l.cls || '', l.text || l));
  if (extra) box.append(extra);
  const row = el('div', 'otxa-row');
  const nodes = buttons.map((b) => {
    const n = el('button', b.danger ? 'otxa-btn otxa-danger' : 'otxa-btn', b.label);
    n.type = 'button';
    n.tabIndex = -1;
    n.dataset.choice = b.id;
    row.append(n);
    return n;
  });
  box.append(row);
  const help = el('div', 'otxa-help', buttons.length > 1 ? '← → Choisir · OK Valider' : buttons.length ? 'OK Valider' : 'Patiente…');
  root.append(box, help);
  screen = { kind, buttons, nodes, row, focus: Math.min(focus, buttons.length - 1), onBack };
  phase = 'account';
  document.documentElement.dataset.otxAccount = kind;
  paintFocus();
}

function paintFocus() {
  if (!screen) return;
  screen.nodes.forEach((n, i) => {
    n.classList.toggle('is-focus', i === screen.focus);
    n.disabled = busy;
  });
  const n = screen.nodes[screen.focus];
  if (n && document.activeElement !== n) n.focus({ preventScroll: true });
}

function reasonLine(r) { return r && REASONS[r] ? { text: REASONS[r], cls: 'otxa-reason' } : null; }

function showUnconfigured(reason) {
  show('not_configured', {
    title: 'X · compte non configuré sur cette boîte',
    lines: [reason === 'config_refused'
      ? 'La configuration du compte X existe mais a été refusée (droits, propriétaire ou contenu inexacts). Rien ' +
        'n’est affiché et aucun port n’est ouvert. Voir X-ACCOUNT.md, section « Prérequis ».'
      : 'Aucune application X du propriétaire n’est configurée sur cette boîte : rien n’est affiché, aucune démo ne ' +
        'le remplace, aucune requête n’est envoyée.',
    { text: 'La tuile X ouvre toujours x.com avec ta session actuelle, qui n’a pas été touchée. OPENTV_X_ACCOUNT=0 retire cette tuile.', cls: 'otxa-note' }],
    buttons: [{ id: 'home', label: 'Revenir à OpenTV' }],
    onBack: goHome,
  });
}

function showDisconnected(v, extraLine) {
  show('disconnected', {
    title: 'X · connecter ton compte',
    lines: [reasonLine(v && v.account && v.account.reason), extraLine, { text: HOWTO, cls: 'otxa-howto' }],
    buttons: [{ id: 'connect', label: 'Connecter' }, { id: 'home', label: 'Revenir à OpenTV' }],
    onBack: goHome,
  });
}

// QR local : modules entiers, zone calme de 4 modules, 1 px canvas = 1 px CSS (net à 3 m, jamais flou).
function drawQR(text, size) {
  const canvas = el('canvas', 'otxa-qr');
  if (typeof globalThis.qrcode !== 'function') { canvas.dataset.qr = 'missing'; return canvas; }
  const q = globalThis.qrcode(0, 'M');
  q.addData(text);
  q.make();
  const n = q.getModuleCount();
  const cell = Math.max(4, Math.floor(size / (n + 8)));
  const dim = cell * (n + 8);
  const pad = cell * 4;
  canvas.width = canvas.height = dim;
  canvas.style.width = canvas.style.height = dim + 'px';
  const g = canvas.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, dim, dim);
  g.fillStyle = '#000';
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c)) g.fillRect(pad + c * cell, pad + r * cell, cell, cell);
  canvas.dataset.qr = 'ok';
  canvas.dataset.modules = String(n);
  return canvas;
}

function fmt(s) { const m = Math.floor(s / 60); return `${m}:${String(s % 60).padStart(2, '0')}`; }

function showPending(v) {
  const url = v.account.authorizeUrl;
  if (typeof url !== 'string' || !url.startsWith(AUTHORIZE)) { showFailure('Adresse d’autorisation inattendue : aucun QR affiché.'); return; }
  const wrap = el('div', 'otxa-qrwrap');
  const qr = drawQR(url, 600);
  const side = el('div', 'otxa-steps');
  side.append(el('p', '', '1. Ouvre l’appareil photo du téléphone et vise ce QR.'),
    el('p', '', '2. La page officielle de X s’ouvre (x.com) : connecte-toi si besoin, puis accepte.'),
    el('p', '', '3. Le téléphone revient sur OpenTV et la télé affiche ton fil.'),
    el('p', 'otxa-note', 'OpenTV ne demande que la lecture de ton fil (Abonnements). Rien n’est tapé sur la télé.'));
  const left = el('p', 'otxa-countdown');
  side.append(left);
  wrap.append(qr, side);
  show('pending', {
    title: 'X · scanne avec ton téléphone',
    extra: wrap,
    buttons: [{ id: 'cancel', label: 'Annuler' }],
    onBack: () => act('cancel'),
  });
  const deadline = performance.now() + Math.max(0, Number(v.account.expiresIn) || 0) * 1000;
  const tick = () => { left.textContent = `Expire dans ${fmt(Math.max(0, Math.ceil((deadline - performance.now()) / 1000)))}`; };
  tick();
  tickTimer = setInterval(tick, 1000);
  schedulePoll();
}

function showExchanging() {
  show('exchanging', { title: 'X · connexion en cours…', lines: ['Le téléphone a répondu ; OpenTV termine la liaison avec X.'], buttons: [] });
  schedulePoll();
}

function apiLine(api) {
  if (!api || api.enabled !== true) return null;
  return { text: `Budget de la boîte : ${api.used}/${api.limit} requêtes aujourd’hui (UTC).`, cls: 'otxa-note' };
}

function showConnectedBlocked(v, code) {
  show('blocked', {
    title: 'X · compte relié',
    lines: [FEED_REFUSED[code] || FEED_REFUSED.upstream, apiLine(v && v.api),
      { text: 'Fil « Abonnements » (ordre chronologique), lu par l’API officielle de X.', cls: 'otxa-note' }],
    buttons: [{ id: 'retry', label: 'Réessayer' }, { id: 'home', label: 'Revenir à OpenTV' },
      { id: 'disconnect', label: 'Déconnecter le compte X', danger: true }],
    focus: code === 'api_disabled' ? 1 : 0,
    onBack: goHome,
  });
}

function showConfirmDisconnect() {
  show('confirm', {
    title: 'Déconnecter le compte X de cette télé ?',
    lines: ['Les jetons sont effacés de la boîte, puis révoqués chez X. Pour revenir, il faudra scanner un nouveau QR.'],
    buttons: [{ id: 'back', label: 'Annuler' }, { id: 'confirm', label: 'Déconnecter', danger: true }],
    onBack: () => route(),
  });
}

function showFailure(msg) {
  show('error', {
    title: 'X · mode compte indisponible',
    lines: [msg || 'Le service OpenTV n’a pas répondu pour X. Rien n’est affiché.'],
    buttons: [{ id: 'retry', label: 'Réessayer' }, { id: 'home', label: 'Revenir à OpenTV' }],
    onBack: goHome,
  });
}

// ---------------------------------------------------------------------------------------------------------- fil
// Refus du fil (budget, crédits, limite, droits) : le client est démonté et l'écran de compte l'explique.
function feedFetch(onRefused) {
  return async (url, init) => {
    const r = await f(url, init);
    if (new URL(url, location.href).pathname === '/api/x/feed' && !r.ok) {
      let code = 'upstream';
      try { const b = await r.clone().json(); if (b && typeof b.error === 'string') code = b.error; } catch { /* rien */ }
      queueMicrotask(() => onRefused(code));
    }
    return r;
  };
}

function mountFeed() {
  stopTimers();
  screen = null;
  root.textContent = '';
  const [{ createApp }, { createGatewayData }, , { keyOf }] = mods;
  document.documentElement.dataset.otxAccount = 'connected';
  document.documentElement.dataset.otxMedia = 'media.mjs#createMediaController';
  interceptExit(keyOf);
  const mine = createApp({
    root, mode: 'compte', mediaOrigins: MEDIA_ORIGINS, onExit: goHome, allowPhotos: true,
    drawLikeQR(id) {
      if (typeof id !== 'string' || !/^[1-9][0-9]{0,19}$/.test(id)) return null;
      const qr = drawQR('https://x.com/intent/like?tweet_id=' + id, 510);
      return qr.dataset.qr === 'ok' ? qr : null;
    },
    data: createGatewayData({ fetch: feedFetch((code) => { if (app === mine) route(code); }) }),
    menu: {
      label: 'Compte X',
      title: 'Compte X relié à cette télé · fil « Abonnements »',
      choices: [{ id: 'stay', label: 'Revenir au fil' }, { id: 'disconnect', label: 'Déconnecter le compte X', danger: true },
        { id: 'leave', label: 'Quitter X' }],
      onChoose: (id) => { if (app !== mine) return; if (id === 'disconnect') showConfirmDisconnect(); else if (id === 'leave') goHome(); },
    },
  });
  app = mine;
  phase = 'connected';
  return mine.ready;
}

// ---------------------------------------------------------------------------------------------------------- routage
// Lit l'état du compte et choisit l'écran. `feedCode` : refus du fil reçu par le client (qui est alors démonté).
async function route(feedCode) {
  const v = await getView();
  if (leaving) return;
  lastView = v;
  if (!v) { showFailure(); return; }
  if (!v.configured) { showUnconfigured(v.reason); return; }
  const st = v.account && v.account.state;
  if (st === 'pending') { showPending(v); return; }
  if (st === 'exchanging') { showExchanging(); return; }
  if (st !== 'connected') { showDisconnected(v); return; }
  if (!v.api || v.api.enabled !== true) { showConnectedBlocked(v, 'api_disabled'); return; }
  if (!(v.api.remaining >= 1)) { showConnectedBlocked(v, 'budget_exhausted'); return; }
  if (feedCode) { showConnectedBlocked(v, feedCode === 'auth' || FEED_REFUSED[feedCode] ? feedCode : 'upstream'); return; }
  if (!app) await mountFeed();
}

function schedulePoll() {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(async () => {
    if (leaving || !screen || !['pending', 'exchanging'].includes(screen.kind)) return;
    const v = await getView();
    if (leaving || !screen || !['pending', 'exchanging'].includes(screen.kind)) return;
    const st = v && v.account && v.account.state;
    if (st === screen.kind) { schedulePoll(); return; }    // QR inchangé ; le compte à rebours continue
    route();
  }, POLL_MS);
}

async function act(id) {
  if (busy || leaving) return;
  if (id === 'home') { goHome(); return; }
  if (id === 'retry' || id === 'back') { route(); return; }
  if (id === 'disconnect') { showConfirmDisconnect(); return; }
  busy = true;
  paintFocus();
  let note = null;
  try {
    if (id === 'connect') {
      const r = await post(ACCOUNT + '/connect');
      if (r.status === 503) note = 'Le retour HTTPS du téléphone n’a pas pu s’ouvrir sur la boîte : rien n’a été envoyé.';
    } else if (id === 'cancel') {
      await post(ACCOUNT + '/cancel');
    } else if (id === 'confirm') {
      const r = await post(ACCOUNT + '/disconnect');
      if (r.body && r.body.remoteRevoked === false) {
        note = 'X n’a pas confirmé la révocation : retire aussi OpenTV dans x.com › Paramètres › Applications connectées.';
      }
    }
  } finally {
    busy = false;
  }
  await route();
  if (note && screen && screen.kind === 'disconnected') screen.row.before(el('p', 'otxa-reason', note));
}

function goHome() {
  if (leaving) return;
  const pending = !!screen && screen.kind === 'pending';
  leaving = true;
  stopTimers();
  unmountApp();
  const go = () => location.replace(HOME);
  if (!pending) { go(); return; }
  // ne jamais laisser le retour HTTPS ouvert derrière soi : annulation explicite, bornée
  const t = setTimeout(go, 1500);
  post(ACCOUNT + '/cancel').finally(() => { clearTimeout(t); go(); });
}

// « Quitter X » du fil confirmé par OK : intercepté AVANT app.mjs (aucun lecteur recréé après Quitter).
let exitHooked = false;
function interceptExit(keyOf) {
  if (exitHooked) return;
  exitHooked = true;
  window.addEventListener('keydown', (e) => {
    if (leaving) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    if (!app || !e.isTrusted || e.repeat || keyOf(e) !== 'ok') return;
    const nav = app.state.nav;
    if (!nav || nav.view !== 'exit' || nav.exitChoice !== 1) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    goHome();
  }, true);
}

// Écrans de compte : touches de confiance seulement, un OK par appui (OK tenu = un), la souris ne fait rien.
const SCREEN_KEYS = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Enter', 'Escape', 'Backspace', 'BrowserBack', 'GoBack'];
let okHeld = false;
window.addEventListener('keydown', (e) => {
  if (app || !screen || !SCREEN_KEYS.includes(e.key)) return;   // le fil gère ses propres touches
  e.preventDefault();
  e.stopImmediatePropagation();
  if (!e.isTrusted || leaving || busy) return;
  const k = e.key;
  if (k === 'ArrowLeft') { if (screen.focus > 0) { screen.focus -= 1; paintFocus(); } return; }
  if (k === 'ArrowRight') { if (screen.focus < screen.buttons.length - 1) { screen.focus += 1; paintFocus(); } return; }
  if (k === 'ArrowUp' || k === 'ArrowDown') return;
  if (k === 'Enter') {
    if (e.repeat || okHeld) return;
    okHeld = true;
    const b = screen.buttons[screen.focus];
    if (b) act(b.id);
    return;
  }
  if (!e.repeat && screen.onBack) screen.onBack();
}, true);
window.addEventListener('keyup', (e) => { if (e.key === 'Enter') okHeld = false; }, true);
window.addEventListener('blur', () => { okHeld = false; });
document.addEventListener('click', (e) => { if (!app) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);

function bootError() {
  root.textContent = '';
  const p = el('p', 'otx-boot otx-boot-error',
    'Le client X n’a pas pu démarrer : un fichier est absent ou invalide. Aucune publication n’est affichée. Retour ramène à OpenTV.');
  p.setAttribute('role', 'alert');
  root.append(p);
  document.documentElement.dataset.otxBootError = '1';
  phase = 'error';
}

// Retour physique : module isolé, chargé à part (absent ou invalide : le client marche, filet de relance seul).
// Écran de compte : Retour court = « Annuler » du QR (demande invalidée) ou de la confirmation (rien validé) SEULEMENT ;
// jamais Connecter ni Déconnecter (remote.mjs décide ; tout autre écran de compte -> OpenTV).
import('./remote.mjs').then((m) => m.startRemote({
  key: TV_KEY, home: goHome,
  back: () => {
    if (app) { if (typeof app.back === 'function') app.back(); return; }
    if (screen && (screen.kind === 'pending' || screen.kind === 'confirm') && screen.onBack) screen.onBack();
  },
  getState: () => ({ phase: leaving ? 'leaving' : phase, nav: app ? app.state.nav : null,
    screen: app ? app.state.screen : screen, account: !app && screen ? screen.kind : null, busy }),
})).catch(() => { document.documentElement.dataset.otxRemote = 'absent'; });

try {
  mods = await Promise.all([import('./app.mjs'), import('./data.mjs'), import('./media.mjs'), import('./nav.mjs')]);
  if (typeof mods[2].createMediaController !== 'function' || typeof mods[1].createGatewayData !== 'function' ||
      typeof mods[3].keyOf !== 'function') mods = null;
} catch {
  mods = null;
}
if (!mods) bootError();
else await route();
document.documentElement.dataset.otxBooted = '1';