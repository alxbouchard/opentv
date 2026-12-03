// Data sources injected into the app: { feed(), setAction(postId, kind, desired) }.
// feed() -> { posts: [...], capabilities?: {like, bookmark} } (capabilities passed raw;
// the app decides, see capabilitiesOf in model.mjs).
// Account mode talks ONLY to the same-origin gateway. Demo mode is a separate,
// explicitly labelled in-memory source; it is never used as a fallback.
import { FeedError, KINDS, sanitizeReply } from './model.mjs';

export const FEED_PATH = '/api/x/feed';
export const ACTION_PATH = '/api/x/action';

function withTimeout(ms) {
  const ac = new AbortController();
  const t = setTimeout(() => ac.abort(), ms);
  return { signal: ac.signal, done: () => clearTimeout(t) };
}

export function createGatewayData({ fetch: f = globalThis.fetch.bind(globalThis), timeoutMs = 15000 } = {}) {
  return Object.freeze({
    mode: 'compte',
    async feed() {
      const t = withTimeout(timeoutMs);
      let r;
      try {
        r = await f(FEED_PATH, {
          method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
          headers: { Accept: 'application/json' }, signal: t.signal,
        });
      } catch (e) {
        throw new FeedError(e && e.name === 'AbortError' ? 'timeout' : 'network');
      } finally { t.done(); }
      if (r.status === 401 || r.status === 403) throw new FeedError('auth', r.status);
      if (!r.ok) throw new FeedError('http', r.status);
      let body;
      try { body = await r.json(); } catch { throw new FeedError('format'); }
      if (!body || typeof body !== 'object' || !Array.isArray(body.posts)) throw new FeedError('format');
      // `capabilities` is optional; it is never trusted beyond `=== true` (model.mjs).
      return { posts: body.posts, capabilities: Object.hasOwn(body, 'capabilities') ? body.capabilities : undefined };
    },
    async setAction(postId, kind, desired) {
      // Malformed requests never leave the TV.
      if (typeof postId !== 'string' || !postId || !KINDS.includes(kind) || typeof desired !== 'boolean') {
        return { status: 'denied' };
      }
      const t = withTimeout(timeoutMs);
      let r;
      try {
        r = await f(ACTION_PATH, {
          method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ postId, kind, desired }), signal: t.signal,
        });
      } catch {
        return { status: 'unknown' }; // may or may not have reached the server
      } finally { t.done(); }
      if (!r.ok) return { status: 'unknown' };
      try { return sanitizeReply(await r.json()); } catch { return { status: 'unknown' }; }
    },
  });
}

// Fictitious posts, local state only, reset on reload. No network, no media.
const DEMO_POSTS = [
  { id: 'demo-1', author: { name: 'Atelier Démo', handle: 'atelier_demo' }, text: 'Publication fictive de démonstration. Rien de ce que vous faites ici n’est envoyé à un compte.', liked: false, bookmarked: false },
  { id: 'demo-2', author: { name: 'Lac du Nord (fictif)', handle: 'lac_demo' }, text: 'Brume sur le lac ce matin. Cette publication cite une autre publication, qui ne peut pas recevoir d’action.', liked: true, bookmarked: false, quote: { author: 'Source citée (fictive)', text: 'Le texte cité est affiché seulement.' } },
  { id: 'demo-3', author: { name: 'Météo Démo', handle: 'meteo_demo' }, text: 'Ici l’état du J’aime est inconnu : OK n’envoie rien tant que le fil n’est pas actualisé.', liked: null, bookmarked: true },
  { id: 'demo-4', author: 'Cuisine Démo', text: 'Dernière publication fictive du fil.', liked: false, bookmarked: false },
];

export function createDemoData({ delayMs = 350 } = {}) {
  const state = new Map(DEMO_POSTS.map((p) => [p.id, { liked: p.liked, bookmarked: p.bookmarked }]));
  const wait = () => new Promise((res) => setTimeout(res, delayMs));
  return Object.freeze({
    mode: 'demo',
    async feed() {
      await wait();
      return { posts: DEMO_POSTS.map((p) => ({ ...p, ...state.get(p.id) })), capabilities: { like: true, bookmark: true } };
    },
    async setAction(postId, kind, desired) {
      await wait();
      const s = state.get(postId);
      const field = kind === 'like' ? 'liked' : kind === 'bookmark' ? 'bookmarked' : null;
      if (!s || !field || typeof desired !== 'boolean' || s[field] !== !desired) return { status: 'denied' };
      s[field] = desired;
      return { status: 'confirmed', value: desired };
    },
  });
}
