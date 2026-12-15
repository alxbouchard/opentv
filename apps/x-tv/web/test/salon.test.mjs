import { test } from 'node:test';
import assert from 'node:assert/strict';
import { normalizeFeed } from '../model.mjs';
import { initialNav, syncNav, reduce, postCtrls } from '../nav.mjs';
import { createGatewayData } from '../data.mjs';

const id = '19999999999999999991';
const photoUrl = 'https://pbs.twimg.com/media/Salut-1_A.jpg';
const sample = { id, likeTarget: id, photoUrl, createdAt: '2026-04-21T13:45:10.000Z' };
const card = (change = {}, allowPhotos = true) => normalizeFeed([{ ...sample, ...change }], { allowPhotos })[0];
test('only a verified, own, exact decimal string can offer a manual X handoff', () => {
  assert.equal(card().likeTarget, id);
  for (const likeTarget of [null, 1, '', '1', '2', undefined]) assert.equal(card({ likeTarget }).likeTarget, null);
  for (const bad of ['0', '01', '4\n', id + '1', '2?x=1']) assert.equal(card({ id: bad, likeTarget: bad }).likeTarget, null);
  assert.equal(card({ likeTarget: null, quote: sample }).likeTarget, null);
});
test('photo CDN opt-in, date validity, no extra fetch for a video', () => {
  assert.equal(card().photo, photoUrl);
  assert.equal(card().createdAt, sample.createdAt);
  assert.equal(card({ createdAt: '2026-02-30T00:00:00.000Z' }).createdAt, null);
  assert.equal(card({}, false).photo, null);
  assert.equal(card({ videoUrl: 'no' }).photo, null);
  for (const url of [photoUrl + '?x', photoUrl + '#', photoUrl + '\n', photoUrl.replace('pbs.', 'pbs.@'), photoUrl.replace('media/', 'media/../'), photoUrl.replace('jpg', 'svg')]) assert.equal(card({ photoUrl: url }).photo, null);
});
test('left is focus only, never a write; another post cancels action focus', () => {
  const ids = [id, '1'];
  const ctx = { ids, screen: 'ready', hasMedia: () => true, quickLike: true };
  const s = syncNav(initialNav(), ids);
  const first = reduce(s, 'left', ctx);
  assert.equal(first.effect, null);
  assert.equal(postCtrls(true)[first.s.action], 'like');
  assert.deepEqual(reduce(first.s, 'ok', ctx).effect, { type: 'act', postId: id, kind: 'like' });
  assert.equal(reduce(first.s, 'down', ctx).s.zone, 'post');
  assert.equal(reduce(s, 'left', { ...ctx, quickLike: false }).s.zone, 'post');
});
test('deadline covers slow JSON body; no replay or unverified confirmation', async () => {
  let n = 0;
  const slow = createGatewayData({ timeoutMs: 15, fetch: async (_, { signal }) => ({ ok: true, json() {
    n++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => resolve({ posts: [], status: 'confirmed', value: true }), 90);
      signal.addEventListener('abort', () => { clearTimeout(timer); reject(signal.reason); });
    });
  } }) });
  await assert.rejects(slow.feed(), e => e.kind === 'timeout');
  assert.deepEqual(await slow.setAction(id, 'like', true), { status: 'unknown' });
  assert.equal(n, 2);
  const wrong = createGatewayData({ fetch: async () => ({ ok: true, json: async () => ({ status: 'confirmed', value: false }) }) });
  assert.deepEqual(await wrong.setAction(id, 'like', true), { status: 'unknown' });
});
