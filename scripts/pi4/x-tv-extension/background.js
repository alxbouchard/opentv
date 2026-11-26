/* OpenTV X TV Mode — service de l'extension locale du kiosque (Manifest V3).
 *
 * Messages, chacun vérifié (expéditeur = CETTE extension, cadre principal, page attendue) :
 *  - tvkey : envoyé par tvkey.js depuis la page /tv de la boucle locale ; clé TV + port gardés dans
 *    chrome.storage.session (mémoire, jamais sur disque, jamais lisible par les pages ni les scripts de contenu) ;
 *    une clé déjà déclarée morte (403 « tv_key ») n'est jamais reprise ;
 *  - tvbeat : battement de tvkey.js sur /tv (deux booléens) ;
 *  - share : envoyé par x.js depuis x.com quand Alex appuie sur ← ; auteur et texte VISIBLES du post au focus, déjà
 *    bornés, re-bornés ici ; un seul appel réseau : POST /api/tv/x/context sur 127.0.0.1 avec la clé TV ;
 *  - home : envoyé par nav.js (toute page x.com) : retour explicite à la page OpenTV /tv (Accueil, ou Retour) ;
 *  - xremote / xremote_ack : xremote.js (x.com) — attente bornée du Retour PHYSIQUE Samsung relayé par le service, puis
 *    accusé de la décision de la page (champs fermés, voir plus bas) ;
 *  - probe (canari 0.7.8) : envoyé par nav.js (x.com) ; instantané reconstruit sur une liste FERMÉE (mode, compteurs
 *    move/ok/other/repeat/synthetic, doc_focus/visible, booléens de la dernière touche réelle), page source DÉDUITE de
 *    l'expéditeur (jamais du message) ; + instantané « tv » quand tvkey.js remet la clé, puis à chaque « tvbeat »
 *    (tvkey.js, toutes les 30 s < TTL 120 s du service). Au plus un envoi en vol (coalescé, le dernier instantané
 *    gagne), ≤ PROBE_MAX par PROBE_WINDOW_MS ; POST PROBE_PATH sur 127.0.0.1 avec la clé TV ; échec réseau ignoré.
 *    Service OpenTV redémarré pendant que X est ouvert : au PREMIER 403 « tv_key », la clé est retirée (si c'est
 *    toujours elle) et retenue comme morte (« tvdead » : les DEAD_MAX dernières clés mortes, en session seulement,
 *    jamais journalisées ni exposées ; le partage dit alors « OpenTV a redémarré ») ; plus AUCUN envoi
 *    — ni instantané ni battement — jusqu'à une clé NEUVE validée remise par tvkey.js sur /tv. Par conception, la clé
 *    n'est reprise QUE sur /tv, gardée en stockage de SESSION seulement, jamais persistée ni obtenue autrement.
 *    Écritures de la clé sérialisées (keyLocked) : un 403 tardif de l'ancienne clé n'efface jamais une clé neuve.
 *  - xentry (0.7.10, saisie de l'identifiant par téléphone, xentry.js sur x.com) : relais FERMÉ vers PREFIX
 *    XENTRY_PATH sur 127.0.0.1 avec la clé TV — « enabled » (drapeau du service relu sur /tv par tvkey.js), « start »
 *    (clé PUBLIQUE n/e seulement), « poll » (renvoie un chiffré de taille fixe), « done », « cancel ». Ce service ne
 *    voit jamais d'identifiant en clair, de clé privée, de secret ni d'empreinte du QR (gardés par xentry.js).
 * Une page x.com ne peut jamais forger ces messages : aucun externally_connectable, aucun écouteur postMessage ;
 * seuls les scripts de contenu de CETTE extension (monde isolé) atteignent ce service.
 * Aucune API X, aucun cookie, aucune lecture d'onglet, aucun autre hôte contacté, aucun envoi vers un agent.
 */
"use strict";

const SHARE_PATH = "/api/tv/x/context";
const PROBE_PATH = "/api/tv/x/probe";
const PROBE_TIMEOUT_MS = 2000;
const PROBE_WINDOW_MS = 10000;
const PROBE_MAX = 30;
const COUNT_MAX = 1000000;
const PROBE_MODES = new Set(["feed", "controls", "dialog", "loading"]);
const PROBE_EVENTS = new Set(["load", "mode", "key", "beat"]);
const PROBE_CLASSES = new Set(["move", "ok", "other"]);
const STARTED = Date.now();
const TEXT_MAX = 2400;
const AUTHOR_MAX = 120;
const DEFAULT_PORT = 8080;
const FETCH_TIMEOUT_MS = 5000;
const KEY_RE = /^[A-Za-z0-9_-]{32,128}$/;
const DEAD_MAX = 8;   // clés mortes retenues (plusieurs redémarrages : une ancienne page /tv n'en reprend aucune)
const X_HOSTS = new Set(["x.com", "twitter.com"]);
// contrôles, bidi et largeur nulle : jamais transmis (le service OpenTV les retire aussi)
const STRIP_RE = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb]/g;
const MSG = {
  nokey: "Reviens une fois à l'accueil OpenTV (touche Accueil), puis réessaie.",
  stale: "OpenTV a redémarré : reviens à l'accueil OpenTV (touche Accueil), puis réessaie.",
  empty: "Ce post n'a pas de texte à partager.",
  fail: "Partage impossible pour l'instant. Rien n'a été envoyé."
};

function senderUrl(sender) {
  try { return new URL(sender && sender.url); } catch (e) { return null; }
}

function fromTv(sender) {
  const u = senderUrl(sender);
  return !!u && sender.frameId === 0 && u.protocol === "http:" && u.hostname === "127.0.0.1" && u.pathname === "/tv";
}

function fromX(sender) {
  const u = senderUrl(sender);
  return !!u && sender.frameId === 0 && u.protocol === "https:" && X_HOSTS.has(u.hostname);
}

function portOf(u) {
  const p = Number(u.port);
  return Number.isInteger(p) && p >= 1024 && p <= 65535 ? p : null;
}

function clean(s, cap) {
  if (typeof s !== "string") { return ""; }
  return Array.from(s.replace(STRIP_RE, "")).slice(0, cap).join("").trim();
}

function deadKeys(v) {   // liste bornée ; ancienne forme (une seule clé, chaîne) acceptée
  const a = Array.isArray(v) ? v : (typeof v === "string" ? [v] : []);
  return a.filter((k) => typeof k === "string").slice(-DEAD_MAX);
}

async function tvSession() {
  const s = await chrome.storage.session.get(["tvkey", "tvport", "tvdead"]);
  const port = Number.isInteger(s.tvport) && s.tvport >= 1024 && s.tvport <= 65535 ? s.tvport : DEFAULT_PORT;
  return { key: typeof s.tvkey === "string" && KEY_RE.test(s.tvkey) ? s.tvkey : null, port: port,
           dead: deadKeys(s.tvdead).length > 0 };
}

// Écritures de la clé TV sérialisées : capture (/tv) et retrait (403 « tv_key ») jamais entrelacés.
let keyOps = Promise.resolve();
function keyLocked(fn) {
  const p = keyOps.then(fn);
  keyOps = p.catch(() => undefined);
  return p;
}
// 403 « tv_key » : `key` est morte (service redémarré). Retirée SEULEMENT si c'est toujours la clé gardée (une clé
// neuve arrivée entre-temps reste) ; ajoutée aux DEAD_MAX dernières clés mortes pour ne jamais être reprise d'une
// ancienne page /tv, même après plusieurs redémarrages.
function markDead(key) {
  return keyLocked(async () => {
    const s = await chrome.storage.session.get(["tvkey", "tvdead"]);
    if (s.tvkey === key) { await chrome.storage.session.remove(["tvkey"]); }
    const dead = deadKeys(s.tvdead).filter((k) => k !== key);
    dead.push(key);
    await chrome.storage.session.set({ tvdead: dead.slice(-DEAD_MAX) });
  });
}

async function share(msg) {
  const text = clean(msg.text, TEXT_MAX);
  const author = clean(typeof msg.author === "string" ? msg.author.replace(/\s+/g, " ") : "", AUTHOR_MAX);
  if (!text) { return { ok: false, message: MSG.empty }; }
  const tv = await tvSession();
  if (!tv.key) { return { ok: false, message: tv.dead ? MSG.stale : MSG.nokey }; }
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), FETCH_TIMEOUT_MS);
  let r = null;
  let j = null;
  try {
    r = await fetch(`http://127.0.0.1:${tv.port}${SHARE_PATH}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-OpenTV-TV": tv.key },
      body: JSON.stringify({ author: author, text: text }),
      credentials: "omit",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      redirect: "error",
      signal: ctl.signal
    });
    try { j = await r.json(); } catch (e) { j = null; }
  } catch (e) {
    return { ok: false, message: MSG.fail };
  } finally {
    clearTimeout(timer);
  }
  if (r.ok && j && j.ok === true && typeof j.message === "string") { return { ok: true, message: j.message.slice(0, 200) }; }
  if (r.status === 403 && j && j.error === "tv_key") {   // service redémarré : clé périmée, jamais réessayée
    await markDead(tv.key);
    return { ok: false, message: MSG.stale };
  }
  if (j && j.error === "empty_text") { return { ok: false, message: MSG.empty }; }
  return { ok: false, message: MSG.fail };
}

// ---------------------------------------------------------------- sonde canari : liste fermée, débit borné
function count(v) { return Number.isInteger(v) && v >= 0 ? Math.min(v, COUNT_MAX) : 0; }
function probeBody(page, msg) {
  const mode = page === "tv" ? "tv" : (PROBE_MODES.has(msg.mode) ? msg.mode : null);
  const event = PROBE_EVENTS.has(msg.event) ? msg.event : null;
  if (!mode || !event) { return null; }
  const l = msg.last;
  const last = l && typeof l === "object" && PROBE_CLASSES.has(l.cls) ?
    { cls: l.cls, trusted: l.trusted === true, editable: l.editable === true, doc_focus: l.doc_focus === true,
      handled: l.handled === true } : null;
  return { v: 1, page: page, mode: mode, event: event, seq: count(msg.seq), move: count(msg.move), ok: count(msg.ok),
           other: count(msg.other), repeat: count(msg.repeat), synthetic: count(msg.synthetic),
           doc_focus: msg.doc_focus === true, visible: msg.visible === true, last: last,
           ext: chrome.runtime.getManifest().version, sw_s: count(Math.floor((Date.now() - STARTED) / 1000)) };
}
const probeQ = { pending: null, busy: false, sent: [] };
function queueProbe(body) {
  if (!body) { return; }
  probeQ.pending = body;   // coalescé : seul le dernier instantané attend (compteurs cumulatifs)
  if (!probeQ.busy) { pumpProbe().catch(() => undefined); }
}
async function pumpProbe() {
  probeQ.busy = true;
  try {
    while (probeQ.pending) {
      const tv = await tvSession();
      if (!tv.key) { probeQ.pending = null; break; }   // aucune clé (jamais reçue, ou morte) : rien n'est envoyé
      const now = Date.now();
      probeQ.sent = probeQ.sent.filter((t) => now - t < PROBE_WINDOW_MS);
      if (probeQ.sent.length >= PROBE_MAX) { probeQ.pending = null; break; }   // débit dépassé : abandonné
      const body = probeQ.pending;
      probeQ.pending = null;
      probeQ.sent.push(now);
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), PROBE_TIMEOUT_MS);
      let stale = false;
      try {
        const r = await fetch(`http://127.0.0.1:${tv.port}${PROBE_PATH}`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-OpenTV-TV": tv.key },
          body: JSON.stringify(body),
          credentials: "omit",
          referrerPolicy: "no-referrer",
          cache: "no-store",
          redirect: "error",
          signal: ctl.signal
        });
        if (r.status === 403) {
          let j = null;
          try { j = await r.json(); } catch (e) { j = null; }
          stale = !!j && j.error === "tv_key";
        }
      } catch (e) {
        /* service absent : cet instantané est perdu, rien d'autre ne change */
      } finally {
        clearTimeout(timer);
      }
      if (stale) { await markDead(tv.key); }   // plus aucun envoi avant une clé neuve (tvSession ci-dessus)
    }
  } finally {
    probeQ.busy = false;
  }
}

// ---------------------------------------------------------------- Retour physique Samsung (xremote.js, xescape)
// Attente du prochain Retour (op back/exit, id) pour UN document (jeton `page`), puis accusé de sa décision : la page
// n'agit que sur { ok: true }. Onglet ACTIF seulement ; champs fermés, aucune URL ni contenu de page envoyé.
const XREMOTE_PATH = "/api/tv/x/remote";
const XREMOTE_WAIT_MS = 12000;   // > attente du service (8 s), < 30 s (durée de vie d'un service MV3 inactif)
const XRID_RE = /^[0-9a-f]{16}$/;
const XREMOTE_RESULTS = new Set(["back", "feed", "modal", "confirm", "exit", "busy"]);
async function xremote(msg) {
  const ack = msg.type === "xremote_ack";
  const hex = (v) => (typeof v === "string" && XRID_RE.test(v) ? v : null);
  const id = hex(msg.id);
  const page = hex(msg.page);
  if (!page || (ack && (!id || !XREMOTE_RESULTS.has(msg.result)))) { return { ok: false }; }
  const tv = await tvSession();
  if (!tv.key) { return { ok: false }; }
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), ack ? FETCH_TIMEOUT_MS : XREMOTE_WAIT_MS);
  let r = null, j = null;
  try {
    r = await fetch(`http://127.0.0.1:${tv.port}${XREMOTE_PATH}${ack ? "/ack" : ""}`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-OpenTV-TV": tv.key },
      body: JSON.stringify(ack ? { id: id, result: msg.result, page: page } : { since: hex(msg.since), page: page }),
      credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store", redirect: "error", signal: ctl.signal
    });
    try { j = await r.json(); } catch (e) { j = null; }
  } catch (e) {
    return { ok: false };
  } finally {
    clearTimeout(timer);
  }
  if (r.status === 403 && j && j.error === "tv_key") { await markDead(tv.key); }
  if (!r.ok || !j || j.ok !== true) { return { ok: false }; }
  const ev = !ack && XRID_RE.test(j.id) && (j.op === "back" || j.op === "exit");
  return ack ? { ok: true } : { ok: true, id: ev ? j.id : null, op: ev ? j.op : null };
}

async function goTv(tabId) {
  const tv = await tvSession();
  await chrome.tabs.update(tabId, { url: `http://127.0.0.1:${tv.port}/tv` });
}

// ---------------------------------------------------------------- saisie de l'identifiant par téléphone (xentry)
const XENTRY_PATH = "/api/tv/x/entry/";
const XENTRY_OPS = new Set(["start", "poll", "done", "cancel"]);
const XB64K_RE = /^[A-Za-z0-9_-]{342}$/;   // 256 octets : module public ou chiffré (taille fixe)
const XSID_RE = /^[A-Za-z0-9_-]{22}$/;
const XURL_RE = /^http:\/\/[a-z0-9.-]{1,253}:[0-9]{2,5}\/r\/x\?s=([A-Za-z0-9_-]{22})$/;
const XSTATES = new Set(["waiting", "claimed", "submitted", "delivering", "delivered", "refused", "rejected", "cancelled",
                         "expired", "gone"]);
const XRESULTS = new Set(["filled", "refused", "rejected"]);
function xentryBody(msg) {   // champs FERMÉS ; jamais de clair, de secret ni d'empreinte (inconnus ici)
  if (msg.op === "start") { return XB64K_RE.test(msg.n) && msg.e === "AQAB" ? { n: msg.n, e: "AQAB" } : null; }
  if (typeof msg.sid !== "string" || !XSID_RE.test(msg.sid)) { return null; }
  if (msg.op !== "done") { return { sid: msg.sid }; }
  return XRESULTS.has(msg.result) ? { sid: msg.sid, result: msg.result } : null;
}
async function xentry(msg) {
  const s = await chrome.storage.session.get(["xentry"]);
  if (s.xentry !== true) { return { ok: false }; }   // drapeau du service relu sur /tv : désactivé = rien
  if (msg.op === "enabled") { return { ok: true }; }
  const body = XENTRY_OPS.has(msg.op) ? xentryBody(msg) : null;
  const tv = body ? await tvSession() : null;
  if (!tv || !tv.key) { return { ok: false }; }
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), FETCH_TIMEOUT_MS);
  let r = null;
  let j = null;
  try {
    r = await fetch(`http://127.0.0.1:${tv.port}${XENTRY_PATH}${msg.op}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-OpenTV-TV": tv.key },
      body: JSON.stringify(body),
      credentials: "omit",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      redirect: "error",
      signal: ctl.signal
    });
    try { j = await r.json(); } catch (e) { j = null; }
  } catch (e) {
    return { ok: false };
  } finally {
    clearTimeout(timer);
  }
  if (r.status === 403 && j && j.error === "tv_key") { await markDead(tv.key); }
  if (!r.ok || !j || j.ok !== true) { return { ok: false }; }
  if (msg.op === "start") {
    const m = typeof j.url === "string" ? XURL_RE.exec(j.url) : null;
    if (m && m[1] === j.sid) { return { ok: true, sid: j.sid, url: j.url }; }
    // réponse écartée APRÈS création de la séance au service : annulation au mieux (identifiant seulement)
    if (typeof j.sid === "string" && XSID_RE.test(j.sid)) { await xentry({ op: "cancel", sid: j.sid }).catch(() => null); }
    return { ok: false };
  }
  if (msg.op === "poll") {
    return XSTATES.has(j.state) ? { ok: true, state: j.state, ct: XB64K_RE.test(j.ct) ? j.ct : null } : { ok: false };
  }
  return { ok: true };
}

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (!sender || sender.id !== chrome.runtime.id || !msg || typeof msg !== "object") { return false; }
  if (msg.type === "tvkey" && fromTv(sender)) {
    const port = portOf(senderUrl(sender));
    if (typeof msg.key === "string" && KEY_RE.test(msg.key) && port) {
      // port épinglé pour la session du navigateur : le kiosque démarre toujours sur le vrai /tv ; une autre page
      // « /tv » d'un autre port local ne peut jamais détourner la clé ni le retour à OpenTV
      // clé morte (403 « tv_key », ancienne page /tv) : jamais reprise ; seule une clé NEUVE rouvre la sonde
      keyLocked(async () => {
        const s = await chrome.storage.session.get(["tvport", "tvdead"]);
        if (!(s.tvport === undefined || s.tvport === port) || deadKeys(s.tvdead).includes(msg.key)) { return false; }
        await chrome.storage.session.set({ tvkey: msg.key, tvport: port, xentry: msg.entry === true });
        return true;
      }).then((fresh) => {
        if (fresh) { queueProbe(probeBody("tv", { event: "load", doc_focus: msg.doc_focus, visible: msg.visible })); }
      }).catch(() => undefined);
    }
    return false;
  }
  if (msg.type === "tvbeat" && fromTv(sender)) {   // battement /tv : seulement avec la clé déjà capturée (pumpProbe)
    queueProbe(probeBody("tv", { event: "beat", doc_focus: msg.doc_focus, visible: msg.visible }));
    return false;
  }
  if (msg.type === "share" && fromX(sender)) {
    share(msg).then(respond, () => respond({ ok: false, message: MSG.fail }));
    return true;
  }
  if (msg.type === "xentry" && fromX(sender)) {   // saisie de l'identifiant par téléphone : relais fermé
    xentry(msg).then(respond, () => respond({ ok: false }));
    return true;
  }
  if ((msg.type === "xremote" || msg.type === "xremote_ack") && fromX(sender)) {   // Retour physique : relais fermé
    if (!sender.tab || sender.tab.active !== true) { respond({ ok: false }); return false; }   // onglet caché : jamais
    xremote(msg).then(respond, () => respond({ ok: false }));
    return true;
  }
  if (msg.type === "probe" && fromX(sender)) {
    queueProbe(probeBody("x", msg));
    return false;
  }
  if (msg.type === "home" && fromX(sender) && sender.tab && Number.isInteger(sender.tab.id)) {
    goTv(sender.tab.id).catch(() => undefined);
    return false;
  }
  return false;
});
