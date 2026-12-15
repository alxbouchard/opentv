// Pure data rules of the OpenTV X living-room client. No DOM, no network.
// Imported by the browser app and by the Node tests (test/*.test.mjs).

export const KINDS = Object.freeze(['like', 'bookmark']);
export const FIELD = Object.freeze({ like: 'liked', bookmark: 'bookmarked' });
export const STATUSES = Object.freeze(['confirmed', 'accepted', 'unknown', 'denied']);

// Only these containers are handed to a media module. Anything else is refused.
export const VIDEO_TYPES = Object.freeze({ mp4: 'video/mp4', webm: 'video/webm' });

export class FeedError extends Error {
  constructor(kind, detail) {
    super(`feed:${kind}`);
    this.kind = kind; // 'auth' | 'http' | 'network' | 'timeout' | 'format' | 'identity'
    this.detail = detail;
  }
}

// true / false stay, everything else is "unknown" (null). Never guess.
export function tri(v) {
  return v === true || v === false ? v : null;
}

function cleanText(v, max) {
  return typeof v === 'string' ? v.slice(0, max) : '';
}

export function authorText(a) {
  if (typeof a === 'string') return cleanText(a, 120).trim() || 'Auteur inconnu';
  if (a && typeof a === 'object') {
    const name = cleanText(a.name, 80).trim();
    const handle = cleanText(a.handle || a.username, 40).trim().replace(/^@?/, '@');
    const out = [name, handle === '@' ? '' : handle].filter(Boolean).join(' · ');
    if (out) return out;
  }
  return 'Auteur inconnu';
}

// Returns {url, type} for an allowed video, or null. Allowed: same origin (http/https)
// or an https origin explicitly listed; path ending in .mp4 or .webm; no credentials.
export function checkVideoUrl(raw, origin, allowedOrigins = []) {
  if (typeof raw !== 'string' || !raw || raw.length > 2048) return null;
  let u;
  try { u = new URL(raw, origin); } catch { return null; }
  if (u.username || u.password) return null;
  const same = u.origin === origin && (u.protocol === 'http:' || u.protocol === 'https:');
  const listed = u.protocol === 'https:' && allowedOrigins.includes(u.origin);
  if (!same && !listed) return null;
  const m = /\.([a-z0-9]+)$/i.exec(u.pathname);
  const type = m && Object.hasOwn(VIDEO_TYPES, m[1].toLowerCase()) ? VIDEO_TYPES[m[1].toLowerCase()] : null;
  return type ? { url: u.href, type } : null;
}

function quoteOf(q) {
  if (!q || typeof q !== 'object') return null;
  return Object.freeze({ author: authorText(q.author), text: cleanText(q.text, 2000) });
}

// Validates the feed array and freezes each post. Duplicate or empty ids make the
// whole feed unusable: an action must never be able to target an ambiguous post.
function timestamp(s) {
  if (typeof s !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(s)) return null;
  const d = new Date(s);
  return Number.isFinite(d.getTime()) && d.toISOString().slice(0, 19) === s.slice(0, 19) ? s : null;
}

// Same small allowlist as the official adapter. Never accept arbitrary URL parameters.
function photoUrl(s) {
  if (typeof s !== 'string' || s.length > 320) return null;
  const parts = /^https:\/\/pbs\.twimg\.com\/media\/[A-Za-z0-9_-]{1,160}(?:\.(jpg|jpeg|png|webp))?(?:\?([A-Za-z0-9=&]+))?$/.exec(s);
  if (!parts) return null;
  const query = new URLSearchParams(parts[2]);
  if (new Set(query.keys()).size !== query.size) return null;
  for (const [key, value] of query) {
    if (key === 'name' && /^(thumb|small|medium|large|orig|4096x4096)$/.test(value)) continue;
    if (key === 'format' && /^(jpg|jpeg|png|webp)$/.test(value) && (!parts[1] || parts[1] === value)) continue;
    return null;
  }
  return (parts[1] || query.has('format')) ? s : null;
}

export function normalizeFeed(raw, { origin, mediaOrigins = [], allowPhotos = false } = {}) {
  if (!Array.isArray(raw)) throw new FeedError('format');
  const seen = new Set();
  return Object.freeze(raw.map((p) => {
    if (!p || typeof p !== 'object') throw new FeedError('format');
    const id = p.id;
    if (typeof id !== 'string' || !id || id.length > 200 || seen.has(id)) throw new FeedError('identity');
    seen.add(id);
    let media = null;
    if (p.videoUrl !== undefined && p.videoUrl !== null) {
      media = checkVideoUrl(p.videoUrl, origin, mediaOrigins) || { refused: true };
    }
    return Object.freeze({
      id,
      author: authorText(p.author),
      text: cleanText(p.text, 4000),
      liked: tri(p.liked),
      bookmarked: tri(p.bookmarked),
      media: media && Object.freeze(media),
      photo: !media && allowPhotos === true ? photoUrl(p.photoUrl) : null,
      createdAt: timestamp(p.createdAt),
      likeTarget: p.likeTarget === id && /^[1-9][0-9]{0,19}$/.test(id) ? id : null,
      quote: quoteOf(p.quote),
    });
  }));
}

// Optional `capabilities` of GET /api/x/feed: {like: bool, bookmark: bool}.
// Account mode: ONLY a boolean true opens an action; false -> 'off', anything else
// (absent, null, "true", 1) -> 'absent'. Demo mode keeps its local toggles open.
export function capabilitiesOf(raw, mode) {
  const out = {};
  for (const k of KINDS) {
    if (mode === 'demo') { out[k] = 'on'; continue; }
    const v = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw[k] : undefined;
    out[k] = v === true ? 'on' : v === false ? 'off' : 'absent';
  }
  return Object.freeze(out);
}

const NAMES = { like: "J’aime", bookmark: 'Signet' };

// One simple reason shown when an action is closed.
export function capReason(kind, cap) {
  if (cap === 'on') return '';
  return cap === 'off'
    ? `${NAMES[kind]} indisponible : le service X connecté ne le permet pas.`
    : `${NAMES[kind]} indisponible : non activé par le service X connecté.`;
}

// Decide what one OK on an action control does. Never write blind: a closed
// capability, an unknown state or a request already in flight sends nothing.
export function planAction(st, kind, cap = 'on') {
  if (!KINDS.includes(kind) || !st) return { go: false, reason: 'kind' };
  if (cap !== 'on') return { go: false, reason: 'off' };
  if (st.pending) return { go: false, reason: 'pending' };
  if (st.value !== true && st.value !== false) return { go: false, reason: 'unknown' };
  return { go: true, desired: !st.value };
}

// Only the server's reply moves the displayed state.
export function sanitizeReply(r) {
  if (!r || typeof r !== 'object' || !STATUSES.includes(r.status)) return { status: 'unknown' };
  if (r.status === 'confirmed') {
    return typeof r.value === 'boolean' ? { status: 'confirmed', value: r.value } : { status: 'unknown' };
  }
  return { status: r.status };
}

export function applyReply(prev, reply) {
  const r = sanitizeReply(reply);
  if (r.status === 'confirmed') return { value: r.value, outcome: 'confirmed' };
  if (r.status === 'denied') return { value: tri(prev), outcome: 'denied' };
  // accepted: the server took it but did not confirm the final state -> unknown.
  return { value: null, outcome: r.status };
}

// Text for an action control: current state and what OK would do next.
export function actionLabel(kind, st, cap = 'on') {
  if (cap !== 'on') return { icon: '⊘', label: `${NAMES[kind]} indisponible`, next: capReason(kind, cap) };
  if (st.pending) return { icon: '…', label: 'Envoi en cours', next: 'Patientez' };
  if (kind === 'like') {
    if (st.value === true) return { icon: '♥', label: 'Aimé', next: "OK retire le J’aime" };
    if (st.value === false) return { icon: '♡', label: "J’aime", next: 'OK aime cette publication' };
    return { icon: '?', label: "J’aime : état inconnu", next: 'Actualisez le fil pour vérifier' };
  }
  if (st.value === true) return { icon: '★', label: 'Dans les signets', next: 'OK retire des signets' };
  if (st.value === false) return { icon: '☆', label: 'Signet', next: 'OK ajoute aux signets' };
  return { icon: '?', label: 'Signet : état inconnu', next: 'Actualisez le fil pour vérifier' };
}

export function outcomeText(kind, st) {
  const n = NAMES[kind];
  switch (st.outcome) {
    case 'pending': return `${n} : envoi en cours…`;
    case 'confirmed':
      if (kind === 'like') return st.value ? "J’aime confirmé." : "J’aime retiré, confirmé.";
      return st.value ? 'Ajouté aux signets, confirmé.' : 'Retiré des signets, confirmé.';
    case 'accepted': return `${n} : demande acceptée, confirmation en attente. Actualisez le fil pour vérifier.`;
    case 'denied': return `${n} : refusé, rien n’a changé.`;
    case 'unknown': return `${n} : résultat indéterminé. Actualisez le fil avant de réessayer.`;
    case 'blocked': return `${n} : état inconnu, rien n’a été envoyé. Actualisez le fil.`;
    case 'off': return `${n} indisponible : rien n’a été envoyé.`;
    default: return '';
  }
}

export function feedErrorText(err) {
  switch (err && err.kind) {
    case 'auth': return 'Compte X non connecté sur cette TV. Aucune publication à afficher.';
    case 'timeout': return 'Le fil met trop de temps à répondre.';
    case 'format':
    case 'identity': return 'Le fil reçu est illisible. Aucune publication affichée.';
    default: return 'Fil indisponible pour le moment.';
  }
}