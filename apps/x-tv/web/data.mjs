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
        if (r.status === 401 || r.status === 403) throw new FeedError('auth', r.status);
        if (!r.ok) throw new FeedError('http', r.status);
        const body = await r.json();
        if (!body || typeof body !== 'object' || !Array.isArray(body.posts)) throw new FeedError('format');
        return { posts: body.posts, capabilities: Object.hasOwn(body, 'capabilities') ? body.capabilities : undefined };
      } catch (e) {
        if (e instanceof FeedError) throw e;
        if (t.signal.aborted || e?.name === 'AbortError') throw new FeedError('timeout');
        throw new FeedError(r ? 'format' : 'network');
      } finally { t.done(); }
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
        if (!r.ok) return { status: 'unknown' };
        const reply = sanitizeReply(await r.json());
        return reply.status === 'confirmed' && reply.value !== desired ? { status: 'unknown' } : reply;
      } catch {
        return { status: 'unknown' }; // Never retry an uncertain write.
      } finally { t.done(); }
    },
  });
}

// Fictitious posts, local state only, reset on reload. No API call, no account.
// Two posts carry an original, generated short clip (VP9/Opus, 20 s, 640×360, distinct
// low-level tones: A ≈ 440 Hz, B ≈ 660 Hz, peak ≈ −21 dBFS) shipped next to this module.
// The paths are RELATIVE to this module (`import.meta.url`), so the demo works whether
// web/ is mounted at `/` or under a prefix such as `/x-trial/`. Selecting a clip post with
// ↑/↓ starts it with sound (the previous one is muted and paused); no HTML autoplay.
export const DEMO_MEDIA = Object.freeze({
  'demo-clip-a': './demo-media/clip-a-aurore.webm',
  'demo-clip-b': './demo-media/clip-b-lac.webm',
});
const DEMO_POSTS = [
  { id: 'demo-1', author: { name: 'Atelier Démo', handle: 'atelier_demo' }, text: 'Publication fictive de démonstration. Rien de ce que vous faites ici n’est envoyé à un compte.', liked: false, bookmarked: false },
  { id: 'demo-clip-a', author: { name: 'Clip A · Aurore (fictif)', handle: 'clip_a_demo' }, text: 'Clip de démonstration original (20 s) : couleurs mouvantes et tonalité douce grave (≈ 440 Hz). Il démarre avec le son dès qu’il est sélectionné.', liked: false, bookmarked: false },
  { id: 'demo-clip-b', author: { name: 'Clip B · Lac (fictif)', handle: 'clip_b_demo' }, text: 'Clip de démonstration original (20 s) : anneaux bleus et tonalité douce pulsée plus aiguë (≈ 660 Hz). ↑ ↓ : seule la vidéo sélectionnée joue, avec le son.', liked: false, bookmarked: false },
  { id: 'demo-2', author: { name: 'Lac du Nord (fictif)', handle: 'lac_demo' }, text: 'Brume sur le lac ce matin. Cette publication cite une autre publication, qui ne peut pas recevoir d’action.', liked: true, bookmarked: false, quote: { author: 'Source citée (fictive)', text: 'Le texte cité est affiché seulement.' } },
  { id: 'demo-3', author: { name: 'Météo Démo', handle: 'meteo_demo' }, text: 'Ici l’état du J’aime est inconnu : OK n’envoie rien tant que le fil n’est pas actualisé.', liked: null, bookmarked: true },
  { id: 'demo-4', author: 'Cuisine Démo', text: 'Dernière publication fictive du fil.', liked: false, bookmarked: false },
];

// `mediaBase`: URL the relative clip paths resolve against (default: this module's URL).
export function createDemoData({ delayMs = 350, mediaBase = import.meta.url } = {}) {
  const state = new Map(DEMO_POSTS.map((p) => [p.id, { liked: p.liked, bookmarked: p.bookmarked }]));
  const media = new Map(Object.entries(DEMO_MEDIA).map(([id, rel]) => [id, new URL(rel, mediaBase).href]));
  const wait = () => new Promise((res) => setTimeout(res, delayMs));
  return Object.freeze({
    mode: 'demo',
    async feed() {
      await wait();
      return {
        posts: DEMO_POSTS.map((p) => (media.has(p.id) ? { ...p, ...state.get(p.id), videoUrl: media.get(p.id) } : { ...p, ...state.get(p.id) })),
        capabilities: { like: true, bookmark: true },
      };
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