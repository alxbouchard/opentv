// OpenTV Pi — « X · Essai » (OPENTV_X_TRIAL) : le NOUVEAU client X (apps/x-tv/web, inchangé) en mode DÉMO seulement.
// Différences avec main.mjs, voulues : jamais de mode compte (aucune route /api/x/*, aucun fournisseur), sortie
// explicite vers /tv. La CSP de la route (opentv_pi/xtrial.py) interdit tout appel réseau (connect-src 'none').
// Retour Samsung (KEY_EXIT) n'atteint jamais la page : /tv a posé le témoin « X ouvert », opentv-x-escape ramène à /tv.
const HOME = '/tv';
const root = document.getElementById('app');
let leaving = false;
let app = null;

function goHome() {
  if (leaving) return;
  leaving = true;
  // destroy() : écouteurs retirés, contrôleur média sorti (handoff), lecteurs déchargés et retirés ; puis /tv.
  try { if (app) app.destroy(); } catch { /* la navigation suit quand même */ }
  location.replace(HOME);
}

// « Quitter X » confirmé par OK : intercepté AVANT app.mjs (capture sur window, avant son écouteur de document).
// Raison : handoffExit() de app.mjs reconstruit des cartes neuves (nouveaux <video> avec src) puis render() peut
// rouvrir le détail, AVANT onExit ; ici on détruit directement et on navigue : aucun lecteur recréé après Quitter.
// onExit reste branché sur goHome en filet si cette interception ne voit pas la touche.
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
  p.textContent = 'L’essai X n’a pas pu démarrer. Retour ramène à OpenTV.';
  root.append(p);
  document.documentElement.dataset.otxBootError = '1';
}

let mods = null;
try {
  mods = await Promise.all([import('./app.mjs'), import('./data.mjs'), import('./media.mjs'), import('./nav.mjs')]);
  if (typeof mods[2].createMediaController !== 'function' || typeof mods[1].createDemoData !== 'function' ||
      typeof mods[3].keyOf !== 'function') mods = null;
} catch {
  mods = null;
}
if (!mods) {
  bootError();
} else {
  const [{ createApp }, { createDemoData }, , { keyOf }] = mods;
  document.documentElement.dataset.otxTrial = '1';
  interceptExit(keyOf);
  app = createApp({ root, data: createDemoData(), mode: 'demo', mediaOrigins: [], onExit: goHome });
  await app.ready;
  document.documentElement.dataset.otxBooted = '1';
}
