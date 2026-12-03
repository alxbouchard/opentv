// Standalone entry. Mode is explicit: ?mode=demo shows labelled fictitious posts;
// anything else is account mode through the same-origin gateway, with no fallback.
// Media: app.mjs imports the shipped controller ./media.mjs. There is no built-in
// substitute: if any module is missing or invalid, the client says so and shows nothing.
export const MEDIA_ORIGINS = Object.freeze(['https://video.twimg.com']); // keep in sync with media-src in index.html

function bootError(root) {
  root.textContent = '';
  const p = document.createElement('p');
  p.className = 'otx-boot otx-boot-error';
  p.setAttribute('role', 'alert');
  p.textContent = 'Le client X n’a pas pu démarrer : un fichier du client est absent ou invalide. Aucune publication n’est affichée.';
  root.append(p);
  document.documentElement.dataset.otxBootError = '1';
}

function defaultExit() {
  const ev = new CustomEvent('opentv:x-exit', { cancelable: true });
  if (!window.dispatchEvent(ev)) return; // host handled the exit
  if (history.length > 1) history.back();
  else location.replace('/');
}

const root = document.getElementById('app');
let mods = null;
try {
  mods = await Promise.all([import('./app.mjs'), import('./data.mjs'), import('./media.mjs')]);
  if (typeof mods[2].createMediaController !== 'function') mods = null;
} catch {
  mods = null;
}
if (!mods) {
  bootError(root);
} else {
  const [{ createApp }, { createGatewayData, createDemoData }] = mods;
  const params = new URLSearchParams(location.search);
  const mode = params.get('mode') === 'demo' ? 'demo' : 'compte';
  document.documentElement.dataset.otxMedia = 'media.mjs#createMediaController';
  const app = createApp({
    root,
    data: mode === 'demo' ? createDemoData() : createGatewayData(),
    mode,
    mediaOrigins: MEDIA_ORIGINS,
    onExit: defaultExit,
  });
  await app.ready;
  document.documentElement.dataset.otxBooted = '1';
}
