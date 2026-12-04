// OpenTV Pi — tuile X en MODE COMPTE (OPENTV_X_ACCOUNT, défaut 0) : le client X autonome (apps/x-tv/web, inchangé)
// relié au transport local /api/x/* du service TV (opentv_pi/xaccount.py). JAMAIS de démo : createDemoData n'est pas
// importé, `?mode=demo` est ignoré. Aucun stockage, aucun cookie, aucune navigation vers x.com : le profil du kiosque
// n'est pas touché (retour arrière = drapeau à 0, la tuile X rouvre x.com sur la session intacte).
// Sortie : « Quitter X » (OK) ou, sur l'écran « non relié », OK / Échap -> /tv. La touche Retour Samsung (KEY_EXIT 174)
// n'atteint jamais la page en keydown : remote.mjs reçoit l'appui relayé par le service (un pas du client, tenue = /tv) ;
// sans accusé de la page (figée, module absent), le filet d'opentv-x-escape relance le kiosque vers /tv.
const HOME = '/tv';
const API = Object.freeze(['/api/x/status', '/api/x/feed', '/api/x/action']);
const MEDIA_ORIGINS = Object.freeze(['https://video.twimg.com']); // = media-src de la CSP (xaccount.CSP)
const TV_KEY = document.querySelector('meta[name="opentv-tv-key"]')?.getAttribute('content') || '';
const root = document.getElementById('app');
let leaving = false;
let app = null;
let phase = 'boot';   // boot | unlinked | error | connected (Retour physique relayé : remote.mjs)

function goHome() {
  if (leaving) return;
  leaving = true;
  try { if (app) app.destroy(); } catch { /* la navigation suit quand même */ }
  location.replace(HOME);
}

// Transport injecté dans createGatewayData : seulement les trois chemins du contrat, même origine, clé TV en en-tête.
// Clé périmée (service redémarré) : la page est rechargée UNE fois si elle a plus de 5 s (sinon erreur affichée) ;
// la requête refusée n'a rien écrit (portes du service avant tout appel au compte).
export function keyedFetch(base = globalThis.fetch.bind(globalThis)) {
  return async (url, init = {}) => {
    const u = new URL(url, location.href);
    if (u.origin !== location.origin || !API.includes(u.pathname) || u.search || u.hash) throw new TypeError('chemin refusé');
    const headers = new Headers(init.headers || {});
    headers.set('X-OpenTV-TV', TV_KEY);
    const r = await base(u.pathname, { ...init, headers, credentials: 'same-origin', redirect: 'error' });
    if (r.status === 403 && !leaving && performance.now() > 5000) {
      let body = null;
      try { body = await r.clone().json(); } catch { /* corps inattendu : rien */ }
      if (body && body.error === 'tv_key') { leaving = true; location.reload(); }
    }
    return r;
  };
}

const TEXT = {
  not_configured: {
    title: 'X · mode compte : aucun compte relié',
    lead: 'Ce client X d’OpenTV n’est relié à aucun compte X. Rien n’est affiché, et aucune démo ne le remplace.',
  },
  disconnected: {
    title: 'X · mode compte : compte non autorisé',
    lead: 'Le connecteur X est présent, mais aucun compte X ne l’autorise pour l’instant. Rien n’est affiché.',
  },
  error: {
    title: 'X · mode compte indisponible',
    lead: 'Le service OpenTV n’a pas répondu pour X. Rien n’est affiché.',
  },
};
const HOWTO = 'Se connecter sans clavier : ce mode passera par l’autorisation officielle de X, approuvée sur ton téléphone ' +
  '(déverrouillage du téléphone), sans rien taper sur la télé et sans jamais donner de mot de passe à OpenTV. ' +
  'Ce parcours d’autorisation n’est pas encore installé sur cette boîte.';
const NOTE = 'En attendant, ton fil X habituel reste disponible : l’installateur remet OPENTV_X_ACCOUNT=0 et la tuile X ' +
  'rouvre x.com avec ta session actuelle, qui n’a pas été touchée (si elle a expiré : passkey X, Chromium affiche son QR ' +
  'et ton téléphone approuve).';

function showUnlinked(state) {
  const t = TEXT[state] || TEXT.error;
  root.textContent = '';
  const box = document.createElement('section');
  box.className = 'otxa-panel';
  box.setAttribute('role', 'alert');
  const h = document.createElement('h1');
  h.textContent = t.title;
  const lead = document.createElement('p');
  lead.textContent = t.lead;
  const how = document.createElement('p');
  how.className = 'otxa-howto';
  how.textContent = HOWTO;
  const note = document.createElement('p');
  note.className = 'otxa-note';
  note.textContent = NOTE;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'otxa-home';
  btn.dataset.choice = 'home';
  btn.textContent = 'Revenir à OpenTV';
  box.append(h, lead, how, note, btn);
  const help = document.createElement('div');
  help.className = 'otxa-help';
  help.textContent = 'OK : revenir à OpenTV · Retour : OpenTV';
  root.append(box, help);
  document.documentElement.dataset.otxAccount = state;
  phase = 'unlinked';
  btn.focus();
  // Touches de confiance seulement ; la souris et les événements de page ne font rien.
  window.addEventListener('keydown', (e) => {
    if (!e.isTrusted) return;
    if (e.key === 'Enter' || e.key === 'Escape' || e.key === 'Backspace' || e.key === 'BrowserBack' || e.key === 'GoBack') {
      e.preventDefault();
      if (!e.repeat) goHome();
    }
  }, true);
  document.addEventListener('click', (e) => { e.preventDefault(); e.stopImmediatePropagation(); }, true);
}

// « Quitter X » confirmé par OK : intercepté AVANT app.mjs (même raison que ui/x-trial/trial.mjs : aucun lecteur recréé
// après Quitter) ; onExit reste branché sur goHome en filet.
function interceptExit(keyOf) {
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

function bootError() {
  root.textContent = '';
  const p = document.createElement('p');
  p.className = 'otx-boot otx-boot-error';
  p.setAttribute('role', 'alert');
  p.textContent = 'Le client X n’a pas pu démarrer : un fichier est absent ou invalide. Aucune publication n’est affichée. Retour ramène à OpenTV.';
  root.append(p);
  document.documentElement.dataset.otxBootError = '1';
  phase = 'error';
}

async function readStatus(f) {
  try {
    const r = await f('/api/x/status', { method: 'GET', cache: 'no-store', headers: { Accept: 'application/json' } });
    if (!r.ok) return 'error';
    const b = await r.json();
    return b && b.mode === 'compte' && ['not_configured', 'disconnected', 'connected'].includes(b.state) ? b.state : 'error';
  } catch {
    return 'error';
  }
}

// Retour physique : module isolé, chargé à part (absent ou invalide : le client marche, filet de relance seul).
import('./remote.mjs').then((m) => m.startRemote({
  key: TV_KEY, home: goHome, back: () => { if (app && typeof app.back === 'function') app.back(); },
  getState: () => ({ phase: leaving ? 'leaving' : phase, nav: app ? app.state.nav : null, screen: app ? app.state.screen : null }),
})).catch(() => { document.documentElement.dataset.otxRemote = 'absent'; });

let mods = null;
try {
  mods = await Promise.all([import('./app.mjs'), import('./data.mjs'), import('./media.mjs'), import('./nav.mjs')]);
  if (typeof mods[2].createMediaController !== 'function' || typeof mods[1].createGatewayData !== 'function' ||
      typeof mods[3].keyOf !== 'function') mods = null;
} catch {
  mods = null;
}
if (!mods) {
  bootError();
} else {
  const [{ createApp }, { createGatewayData }, , { keyOf }] = mods;
  const f = keyedFetch();
  const state = await readStatus(f);
  if (state !== 'connected') {
    showUnlinked(state);
  } else {
    document.documentElement.dataset.otxAccount = 'connected';
    document.documentElement.dataset.otxMedia = 'media.mjs#createMediaController';
    interceptExit(keyOf);
    app = createApp({ root, data: createGatewayData({ fetch: f }), mode: 'compte', mediaOrigins: MEDIA_ORIGINS, onExit: goHome });
    phase = 'connected';
    await app.ready;
  }
  document.documentElement.dataset.otxBooted = '1';
}
