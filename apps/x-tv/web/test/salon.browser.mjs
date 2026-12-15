// A synthetic 100-post timeline. All player bytes are self-hosted; no credentials, CDN or external request.
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { startFixture } from './fixture-server.mjs';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright');
const clip = name => fileURLToPath(new URL(`../demo-media/clip-${name}.webm`, import.meta.url));
const { origin, sc, close } = await startFixture({ clips: { 'a.webm': clip('a-aurore'), 'b.webm': clip('b-lac') } });
sc.capabilities = { like: true, bookmark: false };
sc.posts = Array.from({ length: 100 }, (_, i) => ({
  id: String(i + 1), author: `Atelier ${i + 1} · @fixture`, text: 'Parcours fictif. '.repeat(150),
  quote: { author: 'Citation', text: 'Lecture seulement. '.repeat(50) },
  createdAt: '2026-06-25T10:20:00Z', videoUrl: `/fixture-media/${i % 2 ? 'a' : 'b'}.webm`, liked: false, bookmarked: false,
}));
const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined, headless: true, args: ['--mute-audio'] });
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, serviceWorkers: 'block' });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', r => {
    if (new URL(r.request().url()).origin === origin) return r.continue();
    errors.push('egress'); return r.abort();
  });
  await page.addInitScript(() => {
    window.samples = [];
    window.addEventListener('keydown', e => {
      if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
      const start = performance.now();
      requestAnimationFrame(() => {
        const a = document.querySelector('.otx-post.is-selected');
        const vs = [...document.querySelectorAll('video')];
        const rect = a.getBoundingClientRect();
        const top = document.querySelector('.otx-head').getBoundingClientRect().bottom;
        const bottom = document.querySelector('.otx-help').getBoundingClientRect().top;
        const controls = a.querySelector('.otx-actions').getBoundingClientRect();
        const quote = a.querySelector('.otx-quote').getBoundingClientRect();
        window.samples.push({ dt: performance.now() - start, count: vs.length, id: a.dataset.postId,
          visible: rect.top >= top && rect.bottom <= bottom && controls.top >= quote.bottom,
          exclusive: vs.every(v => a.contains(v) || (v.muted && v.paused)) });
      });
    }, true);
  });
  await page.goto(origin + '/');
  await page.waitForSelector('article.is-selected');
  const press = k => page.keyboard.press(k);
  const video = (id, muted) => page.waitForFunction(([id, mute]) => {
    const v = document.querySelector('article.is-selected video');
    return v?.dataset.postId === id && !v.paused && v.muted === mute && v.currentTime > .08;
  }, [id, muted], { timeout: 5000 });
  await press('ArrowDown'); await video('2', false);
  await press('ArrowRight'); await press('ArrowRight'); await press('Enter');
  await video('2', true);
  for (let i = 0; i < 24; i++) await press('ArrowDown');
  await video('26', false);
  for (let i = 0; i < 24; i++) await press('ArrowUp');
  await video('2', true);  // prior decoder was evicted, user intent persisted
  await press('ArrowLeft');
  assert.equal(await page.evaluate(() => document.activeElement.dataset.kind), 'like');
  assert.equal(sc.actions.length, 0);
  await page.keyboard.down('Enter');
  for (let i = 0; i < 3; i++) await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await page.waitForSelector('article.is-selected [data-kind=like][data-state=on]');
  assert.deepEqual(sc.actions.map(a => a.body), [{ postId: '2', kind: 'like', desired: true }]);
  await press('Escape');
  for (let i = 0; i < 40; i++) {
    await press('ArrowDown');
    await page.waitForFunction(k => window.samples.length === k, 50 + i, { timeout: 2000 });
  }
  await video('42', false);
  const samples = await page.evaluate(() => window.samples);
  assert.equal(samples.length, 89);
  for (const item of samples) assert.ok(item.visible && item.exclusive && item.count <= 3, JSON.stringify(item));
  const timed = samples.slice(-40);
  assert.deepEqual(timed.map(s => Number(s.id)), Array.from({ length: 40 }, (_, i) => i + 3));
  const sorted = timed.map(s => s.dt).sort((a, b) => a - b);
  console.log(JSON.stringify({ keys: samples.length, maxPlayers: Math.max(...samples.map(s => s.count)), writesToFixture: sc.actions.length,
    metric: 'keydown to next rAF + layout, ms (not decoded playback)', n: sorted.length,
    p50: sorted[19], p95: sorted[37], max: sorted.at(-1) }));
  assert.deepEqual(errors, []);
  if (process.env.SHOT_DIR) {
    await page.screenshot({ path: `${process.env.SHOT_DIR}/long-feed.png` });
    await page.goto(origin + '/x-trial/');
    await page.waitForSelector('article.is-selected');
    await press('ArrowDown'); await video('demo-clip-a', false);
    await press('ArrowLeft');
    await page.screenshot({ path: `${process.env.SHOT_DIR}/demo-salon.png` });
  }
} finally { await browser.close(); await close(); }
