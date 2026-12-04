// OpenTV Pi — Retour PHYSIQUE Samsung (KEY_EXIT 174) dans le client X du MODE COMPTE (/x-account/).
// Terrain : Chromium/Wayland ne livre JAMAIS cette touche à la page. L'aide opentv-x-escape (evdev vc4-hdmi, armée par
// le témoin « X ouvert ») pose l'appui ; opentv.service le relaie (même RemoteRelay que l'extension x.com) à l'attente
// bornée de CE document : POST /api/x/remote (même origine, clé TV, portes de xaccount.py). Aucun accès evdev ici.
// Appui COURT (op « back ») = exactement une touche Retour du client (createApp().back(), même réducteur) :
//   détail -> fil sur le même post ; contrôles du post -> le post ; fil (ou écran d'état) -> « Quitter X ? » (Rester au
//   focus) ; « Quitter X ? » -> Rester. Quitter reste un choix explicite (→ Quitter + OK). Jamais OK ni flèche : jamais
//   une action de compte, une lecture ni un rechargement.
//   Menu « Compte X » du fil : refermé (jamais un choix : ni déconnexion ni sortie).
//   Écrans de COMPTE (account.mjs, client X non monté) : QR en cours -> Annuler (demande invalidée, port refermé, on
//   reste dans X) ; confirmation « Déconnecter ? » -> Annuler (rien validé, retour au fil) ; échange OAuth en cours ou
//   opération de compte en vol -> accusé « busy », rien fait (tenu = OpenTV) ; Connecter, relié sans budget,
//   non configuré, erreur -> OpenTV (jamais « Connecter » : aucune autorisation lancée par Retour).
//   Démarrage, erreur de chargement : OpenTV (rien d'autre à retrouver).
// Appui TENU (op « exit » de l'aide) : OpenTV.
// Garde-fous : document VISIBLE seulement (masqué/prérendu : ni attente, ni accusé, ni action) ; chaque décision est
// accusée (POST /api/x/remote/ack) et exécutée SEULEMENT si le service l'accepte (premier accusé de cet appui, par CE
// document qui l'a reçu) dans ACK_ACT_MS, document toujours visible et client dans le MÊME état ; sinon rien. Un appui
// antérieur au document n'est jamais rejoué (service : « stale »). Un appui à la fois (attente reprise après la
// décision). Sans accusé (page figée, module absent, service en panne) : l'aide relance le kiosque sur /tv (filet).
// Rien de la page n'est envoyé : {since, page} et {id, result, page} seulement (jeton aléatoire par document).
export const WAIT_PATH = '/api/x/remote';
export const ACK_PATH = '/api/x/remote/ack';
export const ACK_ACT_MS = 1000;
export const RETRY_MS = 1000;
export const WAIT_TIMEOUT_MS = 12000;   // > attente bornée du service (xescape.REMOTE_WAIT_S = 8 s)
const ID_RE = /^[0-9a-f]{16}$/;

// <decide>
// s = { phase: 'boot'|'account'|'error'|'connected'|'leaving', nav: {view, zone}, screen, account?, busy? }
//   -> back|feed|confirm|exit|busy
export function decide(op, s) {
  if (op !== 'back') return 'exit';
  if (s.phase === 'account') {
    if (s.busy || s.account === 'exchanging') return 'busy';               // opération en vol : rien
    if (s.account === 'pending' || s.account === 'confirm') return 'back'; // QR / confirmation : Annuler
    return 'exit';
  }
  if (s.phase !== 'connected' || !s.nav) return 'exit';
  if (s.nav.view === 'exit') return 'feed';          // « Quitter X ? » : Retour = Rester, jamais Quitter
  if (s.nav.view === 'menu') return 'back';          // menu « Compte X » : refermé, jamais un choix
  if (s.screen !== 'ready') return 'confirm';
  if (s.nav.view === 'detail' || s.nav.zone === 'action') return 'back';
  return 'confirm';
}
// </decide>

function token(c) {
  return Array.from(c.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, '0')).join('');
}

// getState() -> { phase, nav, screen } (nav : objet figé du client, comparé par identité) ; back() : un pas du client ;
// home() : OpenTV. Retourne { page, stop }.
export function startRemote({ key, getState, back, home, fetch: f = globalThis.fetch.bind(globalThis), doc = document,
  win = window, now = () => performance.now(), later = (fn, ms) => setTimeout(fn, ms), clear = (t) => clearTimeout(t),
  crypto: c = globalThis.crypto }) {
  const r = { page: token(c), since: null, waiting: false, stopped: false, ctl: null };
  const live = () => !r.stopped && doc.visibilityState === 'visible' && doc.prerendering !== true;
  const mark = (v) => { try { doc.documentElement.dataset.otxRemote = v; } catch { /* rien */ } };
  const post = (path, body, signal) => f(path, {
    method: 'POST', body: JSON.stringify(body), credentials: 'same-origin', redirect: 'error', cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-OpenTV-TV': key }, signal });

  async function handle(id, op) {
    if (!live()) return;                               // masqué : ni accusé ni action (filet de l'aide)
    const s0 = getState();
    const d = decide(op, s0);
    const page = r.page;
    const t0 = now();
    let ok = false;
    const ctl = new AbortController();
    const cut = later(() => ctl.abort(), 2 * ACK_ACT_MS);   // accusé borné : l'attente suivante n'est jamais bloquée
    try {
      const res = await post(ACK_PATH, { id, result: d, page }, ctl.signal);
      const b = res.status === 200 ? await res.json() : null;
      ok = !!b && b.ok === true;
    } catch { ok = false; } finally { clear(cut); }
    if (!ok || now() - t0 > ACK_ACT_MS || !live() || r.page !== page) return;   // refusé, tardif, masqué : rien
    const s1 = getState();
    if (s1.phase !== s0.phase || s1.nav !== s0.nav || s1.screen !== s0.screen) return;   // état changé : rien
    if (d === 'busy') return;                          // accusé (pas de relance), aucune action
    if (d === 'exit') home(); else back();
  }

  async function loop() {
    if (r.waiting || !live()) return;
    r.waiting = true;
    let delay = 0;
    const ctl = r.ctl = new AbortController();
    const cut = later(() => ctl.abort(), WAIT_TIMEOUT_MS);
    try {
      const res = await post(WAIT_PATH, { since: r.since, page: r.page }, ctl.signal);
      if (res.status === 403 || res.status === 404) {   // clé tournée ou drapeau coupé : plus d'attente (filet)
        r.stopped = true;
        mark('off');
      }
      const b = res.status === 200 ? await res.json() : null;
      if (b && b.ok === true && typeof b.id === 'string' && ID_RE.test(b.id) && b.id !== r.since &&
          (b.op === 'back' || b.op === 'exit')) {
        r.since = b.id;
        await handle(b.id, b.op);
      } else if (!b || b.ok !== true) {
        delay = RETRY_MS;
      }
    } catch {
      delay = RETRY_MS;
    } finally {
      clear(cut);
      r.waiting = false;
    }
    if (!r.stopped) later(loop, delay);
  }

  doc.addEventListener('visibilitychange', () => { loop(); });
  win.addEventListener('pagehide', () => { if (r.ctl) r.ctl.abort(); });
  // document restauré du cache : nouveau jeton (né maintenant), jamais un appui d'avant rejoué
  win.addEventListener('pageshow', (e) => { if (e.persisted) { r.page = token(c); loop(); } });
  mark('on');
  loop();
  return { get page() { return r.page; }, stop() { r.stopped = true; if (r.ctl) r.ctl.abort(); mark('off'); } };
}
