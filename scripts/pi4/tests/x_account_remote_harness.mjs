/* Harnais Node (sans navigateur) du Retour PHYSIQUE relayé dans le client X du mode compte : importe le VRAI
 * ui/x-account/remote.mjs (ou un mutant) et rejoue des scénarios DÉTERMINISTES — fetch, visibilité, horloge et
 * minuteries simulés ; client X simulé par son état {phase, nav, screen} (nav remplacé à chaque pas, comme le réducteur).
 * Aucun réseau. Usage : node x_account_remote_harness.mjs <remote.mjs> ; sortie : UNE ligne JSON. */
import { pathToFileURL } from 'node:url';

const mod = await import(pathToFileURL(process.argv[2]).href);
const flush = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };

function env(o = {}) {
  const c = { t: 1000, seq: 0, timers: [] };
  const later = (fn, ms) => { const id = ++c.seq; c.timers.push({ id, at: c.t + (ms || 0), fn }); return id; };
  const clear = (id) => { c.timers = c.timers.filter((x) => x.id !== id); };
  const advance = async (ms) => {
    const end = c.t + ms;
    for (;;) {
      await flush();
      c.timers.sort((a, b) => a.at - b.at || a.id - b.id);
      const n = c.timers[0];
      if (!n || n.at > end) break;
      c.t = n.at;
      c.timers.shift();
      n.fn();
    }
    c.t = end;
    await flush();
  };
  const listeners = {};
  const doc = { visibilityState: o.hidden ? 'hidden' : 'visible', prerendering: false, documentElement: { dataset: {} },
    addEventListener: (t, fn) => { (listeners['d:' + t] ||= []).push(fn); } };
  const win = { addEventListener: (t, fn) => { (listeners['w:' + t] ||= []).push(fn); } };
  const fire = (k, e) => { for (const fn of listeners[k] || []) fn(e || {}); };
  const st = { phase: o.phase || 'connected', view: o.view || 'feed', zone: o.zone || 'post', screen: o.screen || 'ready',
    account: o.account || null, busy: !!o.busy };
  st.nav = { view: st.view, zone: st.zone };
  const acts = [];
  const waits = [];
  const acks = [];
  const reqs = [];
  let ackMode = o.ack || 'ok';
  const reply = (status, body) => ({ status, json: async () => body });
  const fetch = (path, init) => {
    const body = JSON.parse(init.body);
    reqs.push({ path, method: init.method, headers: init.headers, credentials: init.credentials, redirect: init.redirect,
      keys: Object.keys(body).sort(), signal: !!init.signal });
    if (path === mod.WAIT_PATH) {
      return new Promise((res, rej) => {
        waits.push({ body, res: (s, b) => res(reply(s, b)), rej });
        if (init.signal) init.signal.addEventListener('abort', () => rej(new Error('abort')));
      });
    }
    acks.push(body.result);
    if (o.onAck) o.onAck(body, st, doc);
    if (ackMode === 'ok') return Promise.resolve(reply(200, { ok: true }));
    if (ackMode === 'refuse') return Promise.resolve(reply(409, { ok: false, error: 'duplicate' }));
    if (ackMode === 'okfalse') return Promise.resolve(reply(200, { ok: false }));
    if (ackMode === 'late') { c.t += mod.ACK_ACT_MS + 1; return Promise.resolve(reply(200, { ok: true })); }
    return new Promise((res, rej) => { if (init.signal) init.signal.addEventListener('abort', () => rej(new Error('abort'))); });   // silent
  };
  let n = 0;
  const crypto = { getRandomValues: (a) => { n++; a.fill(n); return a; } };
  const r = mod.startRemote({ key: 'k'.repeat(40), fetch, doc, win, later, clear, now: () => c.t, crypto,
    getState: () => ({ phase: st.phase, nav: st.nav, screen: st.screen, account: st.account, busy: st.busy }),
    back: () => { acts.push('back'); st.nav = { moved: acts.length }; },
    home: () => { acts.push('home'); } });
  const deliver = async (id, op = 'back') => { const w = waits[waits.length - 1]; w.res(200, { ok: true, id, op }); await advance(0); };
  return { c, r, st, doc, acts, waits, acks, reqs, advance, deliver, fire, set ack(m) { ackMode = m; } };
}

const ID = (i) => i.toString(16).padStart(16, '0');
const out = {};
const sum = (e) => ({ acks: e.acks.slice(), acts: e.acts.slice() });

for (const [name, o] of Object.entries({
  detail: { view: 'detail' }, feed: {}, refresh: { zone: 'refresh' }, action: { zone: 'action' }, exitview: { view: 'exit' },
  loading: { screen: 'loading' }, error_screen: { screen: 'error' }, unlinked: { phase: 'unlinked' }, boot: { phase: 'boot' },
  booterror: { phase: 'error' }, leaving: { phase: 'leaving' },
  menu: { view: 'menu' }, menu_status: { view: 'menu', screen: 'error' },
  acct_pending: { phase: 'account', account: 'pending' }, acct_confirm: { phase: 'account', account: 'confirm' },
  acct_exchanging: { phase: 'account', account: 'exchanging' }, acct_busy: { phase: 'account', account: 'pending', busy: true },
  acct_disconnected: { phase: 'account', account: 'disconnected' }, acct_blocked: { phase: 'account', account: 'blocked' },
  acct_not_configured: { phase: 'account', account: 'not_configured' }, acct_error: { phase: 'account', account: 'error' },
})) {
  const e = env(o);
  await e.advance(0);
  await e.deliver(ID(1));
  out[name] = sum(e);
}
{ const e = env({ view: 'detail' }); await e.advance(0); await e.deliver(ID(2), 'exit'); out.hold = sum(e); }
// accusé refusé, ok:false, silencieux (borné), tardif : jamais d'action ; l'attente reprend
for (const m of ['refuse', 'okfalse', 'silent', 'late']) {
  const e = env({ view: 'detail', ack: m });
  await e.advance(0);
  await e.deliver(ID(3));
  await e.advance(2 * 1000 + 50);
  out['ack_' + m] = { ...sum(e), waits: e.waits.length };
}
// état du client changé pendant l'accusé (touche clavier, rechargement du fil) : rien
{ const e = env({ view: 'detail', onAck: (b, st) => { st.nav = { other: 1 }; } }); await e.advance(0); await e.deliver(ID(4)); out.moved = sum(e); }
{ const e = env({ view: 'detail', onAck: (b, st) => { st.phase = 'leaving'; } }); await e.advance(0); await e.deliver(ID(4)); out.phase_moved = sum(e); }
// masqué pendant l'accusé : rien
{ const e = env({ view: 'detail', onAck: (b, st, doc) => { doc.visibilityState = 'hidden'; } }); await e.advance(0); await e.deliver(ID(5)); out.hidden_mid = sum(e); }
// masqué : aucune attente ; reçu puis masqué : ni accusé ni action ; visible : l'attente reprend
{
  const e = env({ hidden: true, view: 'detail' });
  await e.advance(0);
  const w0 = e.waits.length;
  e.doc.visibilityState = 'visible'; e.fire('d:visibilitychange'); await e.advance(0);
  const w1 = e.waits.length;
  e.doc.visibilityState = 'hidden';
  await e.deliver(ID(6));
  await e.advance(5000);
  out.hidden = { w0, w1, ...sum(e), after: e.waits.length };
}
// un appui à la fois : pas de 2e attente pendant l'accusé ; dédoublonnage ; charges invalides
{
  const e = env({ view: 'detail', ack: 'silent' });
  await e.advance(0);
  await e.deliver(ID(7));
  const during = e.waits.length;
  await e.advance(2050);
  out.serial = { during, after: e.waits.length, since: e.waits.map((w) => w.body.since) };
}
{
  const e = env({ view: 'detail' });
  await e.advance(0);
  await e.deliver(ID(8));
  await e.deliver(ID(8));
  for (const bad of [{ ok: true, id: 'zz', op: 'back' }, { ok: true, id: ID(9), op: 'click' }, { ok: false, id: ID(9), op: 'back' }]) {
    e.waits[e.waits.length - 1].res(200, bad); await e.advance(mod.RETRY_MS + 10);
  }
  out.dedupe = { ...sum(e), since: e.waits.map((w) => w.body.since) };
}
// requêtes : corps et en-têtes fermés ; jeton par document, nouveau jeton après restauration du cache
{
  const e = env({ view: 'detail' });
  await e.advance(0);
  await e.deliver(ID(10));
  const p0 = e.waits[0].body.page;
  e.fire('w:pageshow', { persisted: false }); await e.advance(0);
  e.fire('w:pageshow', { persisted: true }); await e.advance(0);
  e.waits[e.waits.length - 1].res(200, { ok: true, id: null, op: null }); await e.advance(0);
  out.reqs = { wait: e.reqs[0], ack: e.reqs[1], page0: p0, pages: [...new Set(e.waits.map((w) => w.body.page))].length,
    dataset: e.doc.documentElement.dataset.otxRemote };
}
// 403 (clé tournée) / 404 (drapeau coupé) : plus d'attente ; panne réseau : nouvel essai après RETRY_MS seulement
for (const code of [403, 404]) {
  const e = env();
  await e.advance(0);
  e.waits[0].res(code, { ok: false }); await e.advance(10000);
  out['stop' + code] = { waits: e.waits.length, dataset: e.doc.documentElement.dataset.otxRemote };
}
{
  const e = env();
  await e.advance(0);
  e.waits[0].rej(new Error('net')); await e.advance(mod.RETRY_MS - 10);
  const early = e.waits.length;
  await e.advance(20);
  out.retry = { early, late: e.waits.length };
}
// attente bornée côté page (service muet) : abandonnée après WAIT_TIMEOUT_MS puis reprise
{
  const e = env();
  await e.advance(mod.WAIT_TIMEOUT_MS + mod.RETRY_MS + 10);
  out.wait_timeout = { waits: e.waits.length };
}
process.stdout.write(JSON.stringify(out) + '\n');
