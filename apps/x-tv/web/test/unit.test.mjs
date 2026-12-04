// node --test apps/x-tv/web/test/unit.test.mjs  (no browser, no network)
import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeFeed, checkVideoUrl, planAction, applyReply, sanitizeReply, tri, actionLabel, FeedError, capabilitiesOf, capReason, feedErrorText, outcomeText } from '../model.mjs';
import { initialNav, reduce, syncNav, keyOf, postCtrls } from '../nav.mjs';
import { createGatewayData, createDemoData, DEMO_MEDIA } from '../data.mjs';
import { readFileSync } from 'node:fs';

const O = 'http://127.0.0.1:8080';

test('tri keeps only booleans', () => {
  assert.equal(tri(true), true);
  assert.equal(tri(false), false);
  for (const v of [null, undefined, 0, 1, 'true', {}]) assert.equal(tri(v), null);
});

test('feed: identity is unique and frozen, unknown states stay null', () => {
  const f = normalizeFeed([
    { id: 'a', author: { name: 'A', handle: 'a' }, text: 't', liked: true, bookmarked: 'yes' },
    { id: 'b', author: 'B', text: 5, liked: undefined, bookmarked: false, quote: { author: 'Q', text: 'q' } },
  ], { origin: O });
  assert.equal(f[0].author, 'A · @a');
  assert.equal(f[0].bookmarked, null);
  assert.equal(f[1].liked, null);
  assert.equal(f[1].text, '');
  assert.equal(f[1].quote.author, 'Q');
  assert.ok(Object.isFrozen(f) && Object.isFrozen(f[0]));
  assert.throws(() => normalizeFeed([{ id: 'a' }, { id: 'a' }], { origin: O }), (e) => e instanceof FeedError && e.kind === 'identity');
  assert.throws(() => normalizeFeed([{ id: '' }], { origin: O }), (e) => e.kind === 'identity');
  assert.throws(() => normalizeFeed([{ id: 3 }], { origin: O }), (e) => e.kind === 'identity');
  assert.throws(() => normalizeFeed({ posts: [] }, { origin: O }), (e) => e.kind === 'format');
});

test('media: only same-origin or listed https mp4/webm', () => {
  const L = ['https://video.twimg.com'];
  assert.deepEqual(checkVideoUrl('/m/a.webm', O, L), { url: `${O}/m/a.webm`, type: 'video/webm' });
  assert.deepEqual(checkVideoUrl('https://video.twimg.com/x/v.MP4?tag=1', O, L), { url: 'https://video.twimg.com/x/v.MP4?tag=1', type: 'video/mp4' });
  for (const bad of ['javascript:alert(1)', 'data:video/mp4;base64,AA', '/m/a.m3u8', '/m/a.mov', 'http://video.twimg.com/v.mp4',
    'https://evil.example/v.mp4', 'https://u:p@video.twimg.com/v.mp4', '/m/a.mp4.exe', '', 42]) {
    assert.equal(checkVideoUrl(bad, O, L), null, String(bad));
  }
  const [p] = normalizeFeed([{ id: 'x', videoUrl: 'https://evil.example/v.mp4' }], { origin: O, mediaOrigins: L });
  assert.deepEqual({ ...p.media }, { refused: true });
});

test('planAction never writes blind or twice', () => {
  assert.deepEqual(planAction({ value: false, pending: false }, 'like'), { go: true, desired: true });
  assert.deepEqual(planAction({ value: true, pending: false }, 'bookmark'), { go: true, desired: false });
  assert.equal(planAction({ value: null, pending: false }, 'like').reason, 'unknown');
  assert.equal(planAction({ value: false, pending: true }, 'like').reason, 'pending');
  assert.equal(planAction({ value: false, pending: false }, 'repost').reason, 'kind');
});

test('replies: only confirmed+boolean sets a value; accepted/unknown -> null; denied keeps', () => {
  assert.deepEqual(applyReply(false, { status: 'confirmed', value: true }), { value: true, outcome: 'confirmed' });
  assert.deepEqual(applyReply(false, { status: 'confirmed' }), { value: null, outcome: 'unknown' });
  assert.deepEqual(applyReply(false, { status: 'accepted' }), { value: null, outcome: 'accepted' });
  assert.deepEqual(applyReply(false, { status: 'denied' }), { value: false, outcome: 'denied' });
  assert.deepEqual(applyReply(true, { status: 'weird' }), { value: null, outcome: 'unknown' });
  assert.deepEqual(applyReply(true, null), { value: null, outcome: 'unknown' });
  assert.deepEqual(sanitizeReply({ status: 'denied', value: true }), { status: 'denied' });
});

test('capabilities: in account mode only a boolean true opens an action', () => {
  assert.deepEqual({ ...capabilitiesOf({ like: false, bookmark: true }, 'compte') }, { like: 'off', bookmark: 'on' });
  for (const raw of [undefined, null, [], 'all', { like: 'true', bookmark: 1 }, { like: {}, bookmark: null }]) {
    assert.deepEqual({ ...capabilitiesOf(raw, 'compte') }, { like: 'absent', bookmark: 'absent' }, JSON.stringify(raw));
  }
  assert.deepEqual({ ...capabilitiesOf({ like: false }, 'demo') }, { like: 'on', bookmark: 'on' });
  assert.deepEqual(planAction({ value: false, pending: false }, 'like', 'off'), { go: false, reason: 'off' });
  assert.deepEqual(planAction({ value: false, pending: false }, 'like', 'absent'), { go: false, reason: 'off' });
  assert.deepEqual(planAction({ value: false, pending: false }, 'bookmark', 'on'), { go: true, desired: true });
  const l = actionLabel('like', { value: false }, 'off');
  assert.match(l.label, /indisponible/);
  assert.doesNotMatch(l.next, /OK/);
  assert.equal(l.next, capReason('like', 'off'));
  assert.match(capReason('bookmark', 'absent'), /non activé/);
  assert.match(outcomeText('like', { outcome: 'off' }), /rien n’a été envoyé/);
});

test('no false promise: not connected does not invite a connection flow', () => {
  const t = feedErrorText(new FeedError('auth'));
  assert.match(t, /non connecté/);
  assert.doesNotMatch(t, /Connectez|connectez|depuis OpenTV/);
});

test('labels announce the next gesture', () => {
  assert.match(actionLabel('like', { value: true }).next, /retire/);
  assert.match(actionLabel('like', { value: false }).next, /aime/);
  assert.match(actionLabel('bookmark', { value: null }).label, /inconnu/);
});

const ctx = (ids, media = []) => ({ screen: 'ready', ids, hasMedia: (id) => media.includes(id) });
const press = (s, keys, c) => { const fx = []; for (const k of keys) { const r = reduce(s, k, c); s = r.s; if (r.effect) fx.push(r.effect); } return { s, fx }; };

test('nav: arrows move identity, → reaches like then bookmark, OK acts on the frozen id', () => {
  const c = ctx(['a', 'b', 'c']);
  let s = syncNav(initialNav(), c.ids);
  assert.equal(s.postId, 'a');
  let r = press(s, ['down', 'right', 'right', 'right', 'ok'], c);
  assert.equal(r.s.postId, 'b');
  assert.deepEqual(r.fx, [{ type: 'act', postId: 'b', kind: 'bookmark' }]);
  r = press(r.s, ['left', 'ok'], c);
  assert.deepEqual(r.fx, [{ type: 'act', postId: 'b', kind: 'like' }]);
  r = press(r.s, ['back'], c);
  assert.equal(r.s.zone, 'post');
  assert.equal(r.s.postId, 'b');
  r = press(r.s, ['up', 'up'], c);
  assert.equal(r.s.zone, 'refresh');
  r = press(r.s, ['ok'], c);
  assert.deepEqual(r.fx, [{ type: 'reload' }]);
});

test('nav: a video post offers player, sound, J’aime, Signet in the feed and the detail', () => {
  assert.deepEqual(postCtrls(true), ['media', 'sound', 'like', 'bookmark']);
  assert.deepEqual(postCtrls(false), ['like', 'bookmark']);
  const c = ctx(['a', 'b'], ['b']);
  let s = syncNav(initialNav(), c.ids);
  let r = press(s, ['down', 'right', 'ok', 'right', 'ok', 'right', 'right', 'right', 'ok', 'left', 'left', 'left', 'left'], c);
  assert.deepEqual(r.fx, [{ type: 'media', postId: 'b' }, { type: 'sound', postId: 'b' }, { type: 'act', postId: 'b', kind: 'bookmark' }]);
  assert.equal(r.s.zone, 'post');
  r = press(r.s, ['up', 'right', 'right', 'right', 'ok'], c); // a: no media, → stops at Signet
  assert.deepEqual(r.fx, [{ type: 'act', postId: 'a', kind: 'bookmark' }]);
});

test('nav: detail returns to the same post; exit needs an explicit choice', () => {
  const c = ctx(['a', 'b'], ['b']);
  let s = syncNav(initialNav(), c.ids);
  let r = press(s, ['down', 'ok'], c);
  assert.equal(r.s.view, 'detail');
  r = press(r.s, ['ok', 'right', 'ok', 'right', 'ok', 'right', 'ok'], c);
  assert.deepEqual(r.fx, [{ type: 'media', postId: 'b' }, { type: 'sound', postId: 'b' }, { type: 'act', postId: 'b', kind: 'like' }, { type: 'act', postId: 'b', kind: 'bookmark' }]);
  r = press(r.s, ['back'], c);
  assert.equal(r.s.view, 'feed');
  assert.equal(r.s.postId, 'b');
  r = press(r.s, ['back'], c);
  assert.equal(r.s.view, 'exit');
  r = press(r.s, ['ok'], c); // default choice is "Rester"
  assert.equal(r.fx.length, 0);
  assert.equal(r.s.view, 'feed');
  r = press(r.s, ['back', 'right', 'ok'], c);
  assert.deepEqual(r.fx, [{ type: 'exit' }]);
});

test('nav: reload keeps the selected identity, falls back if it vanished', () => {
  let s = syncNav(initialNav(), ['a', 'b', 'c']);
  s = press(s, ['down', 'down'], ctx(['a', 'b', 'c'])).s;
  assert.equal(syncNav(s, ['c', 'a']).postId, 'c');
  assert.equal(syncNav({ ...s, view: 'detail' }, ['a']).view, 'feed');
  assert.equal(syncNav(s, []).zone, 'refresh');
});

test('nav: status screens only retry or exit', () => {
  const s = initialNav();
  assert.deepEqual(reduce(s, 'ok', { screen: 'error', ids: [], hasMedia: () => false }).effect, { type: 'reload' });
  assert.equal(reduce(s, 'ok', { screen: 'loading', ids: [], hasMedia: () => false }).effect, null);
  assert.equal(reduce(s, 'back', { screen: 'loading', ids: [], hasMedia: () => false }).s.view, 'exit');
});

test('nav: host menu (account) is reached with ↑ → OK only; choice 0 closes; others emit once', () => {
  const c = { ...ctx(['a', 'b']), menu: 3 };
  let s = syncNav(initialNav(), c.ids);
  let r = press(s, ['down', 'up', 'up'], c);
  assert.equal(r.s.zone, 'refresh');
  assert.equal(r.s.head, 0);
  r = press(r.s, ['right', 'right'], c); // stays on the menu control
  assert.equal(r.s.head, 1);
  r = press(r.s, ['ok'], c);
  assert.equal(r.s.view, 'menu');
  assert.equal(r.s.menuChoice, 0);
  assert.equal(r.fx.length, 0);
  r = press(r.s, ['ok'], c); // « Revenir au fil »: closes, no effect
  assert.deepEqual([r.s.view, r.fx.length], ['feed', 0]);
  r = press(r.s, ['ok', 'right', 'right', 'right', 'ok'], c); // menu still selected in the header
  assert.deepEqual(r.fx, [{ type: 'menu', choice: 2 }]);
  assert.equal(r.s.view, 'feed');
  r = press(r.s, ['ok', 'right', 'back'], c); // Retour closes without choosing
  assert.deepEqual([r.s.view, r.fx.length], ['feed', 0]);
  r = press(r.s, ['left', 'ok'], c); // ← back to « Actualiser »
  assert.deepEqual(r.fx, [{ type: 'reload' }]);
  r = press(r.s, ['right', 'down', 'up'], c); // leaving the header resets to « Actualiser »
  assert.equal(r.s.head, 0);
  // status screen: → reaches the menu next to « Réessayer »; loading ignores it
  const e = { screen: 'error', ids: [], hasMedia: () => false, menu: 3 };
  r = press(initialNav(), ['right', 'ok', 'right', 'ok'], e);
  assert.deepEqual(r.fx, [{ type: 'menu', choice: 1 }]);
  r = press(initialNav(), ['right', 'ok'], { ...e, screen: 'loading' });
  assert.deepEqual([r.s.view, r.fx.length], ['feed', 0]);
});

test('nav: without a host menu, → in the header and on status screens does nothing', () => {
  const c = ctx(['a']);
  const r = press(syncNav(initialNav(), c.ids), ['up', 'right', 'ok'], c);
  assert.deepEqual([r.s.head, r.fx], [0, [{ type: 'reload' }]]);
  const e = press(initialNav(), ['right', 'ok'], { screen: 'error', ids: [], hasMedia: () => false });
  assert.deepEqual(e.fx, [{ type: 'reload' }]);
});

test('keyOf maps Samsung Return', () => {
  assert.equal(keyOf({ key: 'Unidentified', keyCode: 10009 }), 'back');
  assert.equal(keyOf({ key: 'Escape' }), 'back');
  assert.equal(keyOf({ key: 'Enter' }), 'ok');
  assert.equal(keyOf({ key: 'a', keyCode: 65 }), null);
});

function fakeFetch(handler) {
  const calls = [];
  const f = async (url, init) => { calls.push({ url, init }); return handler(url, init); };
  return { f, calls };
}
const resp = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => (typeof body === 'string' ? JSON.parse(body) : body) });

test('gateway: exact same-origin paths and JSON body', async () => {
  const { f, calls } = fakeFetch((url) => (url === '/api/x/feed' ? resp(200, { posts: [{ id: 'a' }], capabilities: { like: false, bookmark: true } }) : resp(200, { status: 'confirmed', value: true })));
  const g = createGatewayData({ fetch: f });
  assert.deepEqual(await g.feed(), { posts: [{ id: 'a' }], capabilities: { like: false, bookmark: true } });
  assert.deepEqual(await createGatewayData({ fetch: async () => resp(200, { posts: [] }) }).feed(), { posts: [], capabilities: undefined });
  assert.deepEqual(await g.setAction('a', 'like', true), { status: 'confirmed', value: true });
  assert.equal(calls[0].init.method, 'GET');
  assert.equal(calls[0].init.credentials, 'same-origin');
  assert.equal(calls[1].url, '/api/x/action');
  assert.equal(calls[1].init.method, 'POST');
  assert.equal(calls[1].init.redirect, 'error');
  assert.deepEqual(JSON.parse(calls[1].init.body), { postId: 'a', kind: 'like', desired: true });
});

test('gateway: malformed requests never leave, failures are unknown, feed errors are typed', async () => {
  const { f, calls } = fakeFetch(() => { throw new TypeError('net'); });
  const g = createGatewayData({ fetch: f });
  assert.deepEqual(await g.setAction('a', 'repost', true), { status: 'denied' });
  assert.deepEqual(await g.setAction('a', 'like', 'yes'), { status: 'denied' });
  assert.equal(calls.length, 0);
  assert.deepEqual(await g.setAction('a', 'like', true), { status: 'unknown' });
  await assert.rejects(g.feed(), (e) => e.kind === 'network');
  const g2 = createGatewayData({ fetch: async () => resp(500, {}) });
  assert.deepEqual(await g2.setAction('a', 'like', true), { status: 'unknown' });
  await assert.rejects(g2.feed(), (e) => e.kind === 'http');
  await assert.rejects(createGatewayData({ fetch: async () => resp(401, {}) }).feed(), (e) => e.kind === 'auth');
  await assert.rejects(createGatewayData({ fetch: async () => resp(200, '{"items":[]}') }).feed(), (e) => e.kind === 'format');
  assert.deepEqual(await createGatewayData({ fetch: async () => resp(200, 'not json') }).setAction('a', 'like', true), { status: 'unknown' });
});

test('demo: local only, refuses stale desired state', async () => {
  const d = createDemoData({ delayMs: 0 });
  const { posts, capabilities } = await d.feed();
  assert.ok(posts.every((p) => p.id.startsWith('demo-')));
  assert.equal(posts[0].id, 'demo-1');
  assert.deepEqual(posts.filter((p) => p.videoUrl).map((p) => p.id), ['demo-clip-a', 'demo-clip-b'], 'exactly two adjacent demo clips');
  assert.deepEqual(capabilities, { like: true, bookmark: true });
  assert.deepEqual(await d.setAction('demo-1', 'like', true), { status: 'confirmed', value: true });
  assert.deepEqual(await d.setAction('demo-1', 'like', true), { status: 'denied' });
  assert.deepEqual(await d.setAction('demo-3', 'like', true), { status: 'denied' });
  assert.deepEqual(await d.setAction('demo-clip-a', 'bookmark', true), { status: 'confirmed', value: true });
});

test('demo clips: relative to the module, same-origin at / and /x-trial/, files shipped', async () => {
  for (const [base, origin, prefix] of [
    ['https://tv.example/data.mjs', 'https://tv.example', '/'],
    ['http://127.0.0.1:8080/x-trial/data.mjs', 'http://127.0.0.1:8080', '/x-trial/'],
  ]) {
    const { posts } = await createDemoData({ delayMs: 0, mediaBase: base }).feed();
    const urls = posts.filter((p) => p.videoUrl).map((p) => p.videoUrl);
    assert.deepEqual(urls, [`${origin}${prefix}demo-media/clip-a-aurore.webm`, `${origin}${prefix}demo-media/clip-b-lac.webm`]);
    // accepted by the app's own media gate as same-origin WebM, with no extra allowed origin
    const feed = normalizeFeed(posts, { origin, mediaOrigins: [] });
    assert.deepEqual(feed.filter((p) => p.media).map((p) => [p.id, p.media.type, !!p.media.refused]),
      [['demo-clip-a', 'video/webm', false], ['demo-clip-b', 'video/webm', false]]);
  }
  for (const rel of Object.values(DEMO_MEDIA)) {
    assert.match(rel, /^\.\/demo-media\/[a-z0-9-]+\.webm$/, 'relative path, no origin, no leading slash');
    const buf = readFileSync(new URL(`../${rel}`, import.meta.url));
    assert.ok(buf.length > 1000 && buf.length < 2_000_000, `${rel} present and short`);
    assert.equal(buf.readUInt32BE(0), 0x1a45dfa3, `${rel} is EBML/WebM`);
  }
});
