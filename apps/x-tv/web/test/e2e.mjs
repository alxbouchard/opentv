// Real Chromium on the local fixture only. Keys are sent to the fixture page; no live site.
//   PLAYWRIGHT=/path/to/node_modules/playwright [CHROME=/path/to/chrome] SHOT_DIR=/outside/repo \
//   node apps/x-tv/web/test/e2e.mjs
// The page is the ASSEMBLED client (index.html -> main.mjs -> app.mjs -> the shipped media.mjs);
// nothing is replaced by a stand-in and there is no fallback player. Chromium keeps its DEFAULT
// autoplay policy (checked on the browser command line). Audio is measured per <video> element
// through an analyser that is not connected to the output (and --mute-audio on the host).
// Needs ffmpeg (VP9/Opus clips generated in a temp dir). Screenshots go to SHOT_DIR (refused inside the repo).
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { startFixture, fixturePosts, mediaPosts } from './fixture-server.mjs';

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const shotDir = path.resolve(process.env.SHOT_DIR || fs.mkdtempSync(path.join(os.tmpdir(), 'otx-ui-shots-')));
assert.ok(!shotDir.startsWith(REPO + path.sep), 'SHOT_DIR must be outside the repository');
fs.mkdirSync(shotDir, { recursive: true });

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'otx-ui-e2e-'));
const clip = (name, hz, seconds, size) => {
  const out = path.join(tmp, name);
  execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', `testsrc2=size=${size}:rate=25`, '-f', 'lavfi', '-i', `sine=frequency=${hz}:sample_rate=48000`,
    '-t', String(seconds), '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-b:v', '300k', '-c:a', 'libopus', '-shortest', out]);
  return out;
};
const clips = {
  'clip.webm': clip('clip.webm', 440, 30, '640x360'),
  'a440.webm': clip('a440.webm', 440, 60, '320x180'),
  'b660.webm': clip('b660.webm', 660, 60, '320x180'),
  'c330.webm': clip('c330.webm', 330, 60, '320x180'),
};
const AUDIBLE = 0.01; // sine 1/8 full scale: RMS ≈ 0.088
const SILENT = 0.001;

const passed = [];
const ok = (name) => { passed.push(name); console.log(`  ✔ ${name}`); };

// PNG width/height straight from the IHDR chunk.
const pngSize = (f) => { const b = fs.readFileSync(f); return [b.readUInt32BE(16), b.readUInt32BE(20)]; };

const fx = await startFixture({ clips });
const { sc, origin } = fx;
const prof = fs.mkdtempSync(path.join(os.tmpdir(), 'otx-ui-prof-'));
const ctx = await chromium.launchPersistentContext(prof, {
  headless: true, executablePath: process.env.CHROME || undefined, viewport: { width: 1920, height: 1080 },
  // Chromium's DEFAULT autoplay policy: drop any autoplay switch a harness might add.
  ignoreDefaultArgs: ['--autoplay-policy=user-gesture-required', '--autoplay-policy=no-user-gesture-required'],
  args: ['--mute-audio', '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1'],
});
let failed = false;
try {
  const cmd = execFileSync('ps', ['-axww', '-o', 'args=']).toString().split('\n').filter((l) => l.includes(prof) && !l.includes('--type='));
  assert.equal(cmd.length, 1, 'one browser process for this profile');
  assert.doesNotMatch(cmd[0], /autoplay-policy/);
  await ctx.addInitScript(() => {
    window.__exits = 0;
    window.addEventListener('opentv:x-exit', (e) => { window.__exits++; e.preventDefault(); });
  });
  const offOrigin = [];
  const pageErrors = [];
  ctx.on('request', (r) => { const u = new URL(r.url()); if (u.protocol !== 'data:' && u.origin !== origin) offOrigin.push(r.url()); });

  async function open(q = '') {
    const page = await ctx.newPage();
    page.on('pageerror', (e) => pageErrors.push(e.message));
    await page.goto(`${origin}/${q}`);
    await page.waitForFunction(() => document.documentElement.dataset.otxBooted === '1');
    return page;
  }
  const H = (page) => ({
    key: (k) => page.keyboard.press(k),
    sel: () => page.evaluate(() => document.querySelector('.otx-post.is-selected')?.dataset.postId ?? null),
    focus: () => page.evaluate(() => { const a = document.activeElement; return a.dataset.kind || a.dataset.ctrl || a.dataset.choice || a.dataset.postId || a.className; }),
    focusPost: () => page.evaluate(() => document.activeElement.closest('[data-post-id]')?.dataset.postId ?? null),
    state: (post, kind) => page.getAttribute(`article[data-post-id="${post}"] .otx-act[data-kind="${kind}"]`, 'data-state'),
    note: (post) => page.textContent(`article[data-post-id="${post}"] .otx-note`),
    waitState: (post, kind, v) => page.waitForFunction(([p, k, w]) => document.querySelector(`article[data-post-id="${p}"] .otx-act[data-kind="${k}"]`)?.dataset.state === w, [post, kind, v]),
    help: () => page.textContent('.otx-help'),
    // The selected post must be fully on screen, between the header and the help band.
    visible: async () => {
      const r = await page.evaluate(() => {
        const a = document.querySelector('.otx-post.is-selected').getBoundingClientRect();
        const head = document.querySelector('.otx-head').getBoundingClientRect();
        const help = document.querySelector('.otx-help').getBoundingClientRect();
        return { top: a.top, bottom: a.bottom, min: head.bottom, max: help.top };
      });
      assert.ok(r.top >= r.min - 1 && r.bottom <= r.max + 1, `selected post off screen ${JSON.stringify(r)}`);
    },
  });
  const posts = (k) => sc.actions.filter((a) => a.body && `${a.body.postId}:${a.body.kind}` === k);

  // ---------- account mode
  let page = await open();
  let h = H(page);
  assert.equal(await page.textContent('.otx-badge'), 'Compte');
  assert.equal(await page.locator('article.otx-post').count(), 5);
  assert.equal(await h.sel(), 'p-lac');
  assert.equal(await h.focus(), 'p-lac');
  assert.equal(await page.evaluate(() => document.documentElement.dataset.otxMedia), 'media.mjs#createMediaController');
  assert.equal(await page.locator('article[data-post-id="p-video"] .otx-media-box video').count(), 1);
  assert.equal(await page.locator('video').count(), 1);
  assert.ok(sc.log.some((l) => l.path === '/media.mjs'), 'the shipped media.mjs was fetched');
  ok('account mode: same-origin feed rendered, first post selected and focused, shipped media.mjs, real player in the feed card');

  await page.evaluate(() => {
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  });
  assert.equal(await h.sel(), 'p-lac');
  assert.equal(await page.locator('.otx-detail').isHidden(), true);
  ok('untrusted page key events are ignored');

  const q = await page.evaluate(() => {
    const b = document.querySelector('article[data-post-id="p-lac"] .otx-quote');
    return { inert: b.inert, focusables: b.querySelectorAll('[tabindex],[role=button],button,a,[data-kind]').length };
  });
  assert.deepEqual(q, { inert: true, focusables: 0 });
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'like');
  assert.equal(await h.focusPost(), 'p-lac');
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'bookmark');
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'bookmark');
  assert.equal(await h.focusPost(), 'p-lac');
  await h.key('ArrowLeft');
  assert.equal(await h.focus(), 'like');
  assert.match(await h.help(), /OK aime cette publication/);
  ok('→ reaches only the outer post’s J’aime then Signet; the quote is inert with no control');

  sc.scripts.set('p-lac:like', [{ status: 'confirmed', value: true, delay: 700 }]);
  await page.keyboard.down('Enter');
  for (let i = 0; i < 4; i++) await page.keyboard.down('Enter'); // auto-repeat while held
  await page.waitForFunction(() => document.querySelector('article[data-post-id="p-lac"] .otx-act[data-kind="like"]').getAttribute('aria-busy') === 'true');
  assert.equal(await h.state('p-lac', 'like'), 'pending');
  assert.match(await h.note('p-lac'), /envoi en cours/);
  await page.keyboard.up('Enter');
  await h.key('Enter'); // second press while pending: nothing sent
  await h.key('ArrowDown'); // leave before the reply
  assert.equal(await h.sel(), 'p-video');
  await h.waitState('p-lac', 'like', 'on');
  assert.deepEqual(posts('p-lac:like').map((a) => a.body), [{ postId: 'p-lac', kind: 'like', desired: true }]);
  assert.equal(posts('p-lac:like')[0].contentType, 'application/json');
  assert.equal(await h.state('p-video', 'like'), 'off');
  assert.match(await h.note('p-lac'), /J’aime confirmé/);
  ok('held OK + repeat + press while pending = exactly one POST; reply lands on the frozen post after moving away');

  sc.scripts.set('p-video:bookmark', [{ status: 'denied' }, { status: 'confirmed', value: true }]);
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'media'); // video post: ▶, Son, J’aime, Signet
  await h.key('ArrowRight'); await h.key('ArrowRight'); await h.key('ArrowRight');
  assert.equal(await h.focus(), 'bookmark');
  await h.key('Enter');
  await page.waitForFunction(() => /refusé/.test(document.querySelector('article[data-post-id="p-video"] .otx-note').textContent));
  assert.equal(await h.state('p-video', 'bookmark'), 'off');
  await h.key('Enter');
  await h.waitState('p-video', 'bookmark', 'on');
  assert.deepEqual(posts('p-video:bookmark').map((a) => a.body.desired), [true, true]);
  ok('denied: state unchanged and message shown; a later OK may retry from the known state');

  await h.key('ArrowDown');
  assert.equal(await h.sel(), 'p-unknown');
  assert.equal(await h.focus(), 'p-unknown');
  await h.key('ArrowRight');
  assert.equal(await h.state('p-unknown', 'like'), 'unknown');
  assert.match(await h.help(), /Actualisez/);
  await h.key('Enter');
  await page.waitForFunction(() => /rien n’a été envoyé/.test(document.querySelector('article[data-post-id="p-unknown"] .otx-note').textContent));
  assert.equal(posts('p-unknown:like').length, 0);
  sc.scripts.set('p-unknown:bookmark', [{ status: 'accepted', delay: 200 }]);
  await h.key('ArrowRight');
  await h.key('Enter');
  await page.waitForFunction(() => /acceptée/.test(document.querySelector('article[data-post-id="p-unknown"] .otx-note').textContent));
  assert.equal(await h.state('p-unknown', 'bookmark'), 'unknown');
  await h.key('Enter');
  await page.waitForTimeout(300);
  assert.deepEqual(posts('p-unknown:bookmark').map((a) => a.body.desired), [false]);
  ok('unknown state: OK sends nothing; accepted -> unknown and no blind second write');

  sc.scripts.set('p-badmedia:like', [{ http: 500 }]);
  await h.key('ArrowDown');
  await h.key('ArrowRight');
  await h.key('Enter');
  await page.waitForFunction(() => /indéterminé/.test(document.querySelector('article[data-post-id="p-badmedia"] .otx-note').textContent));
  assert.equal(await h.state('p-badmedia', 'like'), 'unknown');
  await h.key('Enter');
  await page.waitForTimeout(300);
  assert.equal(posts('p-badmedia:like').length, 1);
  ok('gateway failure -> indeterminate state, no retry on stale state');

  await h.key('ArrowLeft');
  assert.equal(await h.focus(), 'p-badmedia');
  await h.key('Enter');
  await page.waitForSelector('.otx-detail:not([hidden])');
  assert.match(await page.textContent('.otx-detail .otx-media-slot'), /Média non pris en charge/);
  assert.deepEqual(await page.$$eval('.otx-detail .otx-ctrl', (b) => b.map((x) => x.dataset.ctrl)), ['like', 'bookmark']);
  assert.equal(await page.locator('.otx-detail video').count(), 0);
  assert.deepEqual(await page.$$eval('video', (v) => v.map((x) => x.dataset.postId)), ['p-video']);
  assert.match(await page.textContent('article[data-post-id="p-badmedia"] .otx-media-box'), /Média non pris en charge/);
  await h.key('Escape');
  assert.equal(await h.sel(), 'p-badmedia');
  assert.equal(await h.focus(), 'p-badmedia');
  ok('disallowed media origin is never loaded; detail → Retour returns to the same post');

  await h.key('ArrowDown');
  assert.equal(await h.sel(), 'p-last');
  await h.visible();
  await h.key('ArrowUp'); await h.key('ArrowUp'); await h.key('ArrowUp');
  assert.equal(await h.sel(), 'p-video');
  await h.visible();
  await page.screenshot({ path: path.join(shotDir, 'otx-feed.png') });
  await page.evaluate(() => { window.__feedVideo = document.querySelector('article[data-post-id="p-video"] video'); });
  // Selecting the video post with ↑ started it, with sound, without any OK.
  await page.waitForFunction(() => !window.__feedVideo.paused && !window.__feedVideo.muted && window.__feedVideo.currentTime > 0.3);
  await page.keyboard.down('Enter'); // held OK on the post: opens the detail once, never presses the player
  for (let i = 0; i < 3; i++) await page.keyboard.down('Enter'); // odd count: toggles would end in "pause"
  await page.waitForSelector('.otx-detail:not([hidden]) video');
  assert.equal(await page.evaluate(() => document.querySelector('.otx-detail video') === window.__feedVideo), true, 'detail shows the SAME player element');
  await page.waitForTimeout(300);
  await page.keyboard.up('Enter');
  assert.equal(await h.focus(), 'media');
  assert.equal(await page.evaluate(() => document.querySelector('.otx-detail video').paused), false, 'held OK on the post never toggled the player');
  await page.waitForFunction(() => /Pause/.test(document.querySelector('.otx-ctrl[data-ctrl="media"]').textContent));
  const luma = await page.evaluate(() => {
    const v = document.querySelector('.otx-detail video');
    const c = document.createElement('canvas');
    c.width = 64; c.height = 36;
    const g = c.getContext('2d');
    g.drawImage(v, 0, 0, 64, 36);
    const d = g.getImageData(0, 0, 64, 36).data;
    let s = 0;
    for (let i = 0; i < d.length; i += 4) s += d[i] + d[i + 1] + d[i + 2];
    return s / (d.length / 4) / 3;
  });
  assert.ok(luma > 20, `decoded frame luma ${luma}`);
  await page.screenshot({ path: path.join(shotDir, 'otx-detail-video.png') });
  await h.key('Enter');
  await page.waitForFunction(() => document.querySelector('.otx-detail video').paused);
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'sound');
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'like');
  await h.key('Enter');
  await page.waitForFunction(() => document.querySelector('.otx-detail .otx-ctrl[data-kind="like"]').dataset.state === 'on');
  assert.deepEqual(posts('p-video:like').map((a) => a.body), [{ postId: 'p-video', kind: 'like', desired: true }]);
  await h.key('ArrowLeft'); await h.key('ArrowLeft'); // back to the media control, play again, then leave while playing
  assert.equal(await h.focus(), 'media');
  await h.key('Enter');
  await page.waitForFunction(() => !document.querySelector('.otx-detail video').paused);
  await page.keyboard.down('Escape');
  await page.keyboard.down('Escape'); // held Retour: one step only
  await page.keyboard.up('Escape');
  assert.equal(await page.locator('.otx-exit').isHidden(), true);
  assert.equal(await page.locator('.otx-detail video').count(), 0);
  assert.equal(await page.evaluate(() => document.querySelector('article[data-post-id="p-video"] .otx-media-box video') === window.__feedVideo), true);
  await page.waitForTimeout(300);
  assert.equal(await page.evaluate(() => window.__feedVideo.paused), false, 'the player keeps playing back in the feed');
  assert.equal(await h.sel(), 'p-video');
  assert.equal(await h.focus(), 'p-video');
  assert.equal(await h.state('p-video', 'like'), 'on');
  ok('selection starts the video with sound (no OK); detail: same element, keeps playing, decoded frame, OK pause/resume, J’aime; held Retour = one step back, player moved back and still playing');

  sc.posts = fixturePosts().reverse().map((p) => (p.id === 'p-unknown' ? { ...p, liked: false, bookmarked: true } : p.id === 'p-lac' ? { ...p, liked: true } : p.id === 'p-video' ? { ...p, liked: true, bookmarked: true } : p));
  await h.key('ArrowUp');
  assert.equal(await h.sel(), 'p-lac');
  assert.deepEqual(await page.evaluate(() => [window.__feedVideo.paused, window.__feedVideo.muted]), [true, true], 'leaving the video post mutes and pauses it');
  await h.key('ArrowUp');
  assert.equal(await h.focus(), 'otx-refresh is-focus');
  await h.key('Enter');
  await page.waitForFunction(() => document.querySelector('.otx-lane article').dataset.postId === 'p-last');
  assert.equal(await h.sel(), 'p-lac');
  assert.equal(await page.evaluate(() => document.querySelector('article[data-post-id="p-video"] video') === window.__feedVideo && window.__feedVideo.paused), true, 'reload keeps the element and never restarts it');
  assert.equal(await h.state('p-unknown', 'like'), 'off');
  assert.equal(await h.state('p-unknown', 'bookmark'), 'on');
  ok('Actualiser re-reads the feed; selection follows identity across a reorder; unknown states resolved by the server');

  await h.key('ArrowDown');
  await h.key('Escape');
  assert.equal(await page.locator('.otx-exit').isVisible(), true);
  assert.equal(await h.focus(), 'stay');
  await h.key('Enter');
  assert.equal(await page.locator('.otx-exit').isHidden(), true);
  assert.equal(await h.sel(), 'p-lac');
  await h.key('Escape');
  await h.key('Escape');
  assert.equal(await page.locator('.otx-exit').isHidden(), true);
  assert.equal(await page.evaluate(() => window.__exits), 0);
  await h.key('Escape');
  await h.key('ArrowRight');
  assert.equal(await h.focus(), 'leave');
  await h.visible();
  await page.screenshot({ path: path.join(shotDir, 'otx-exit.png') });
  await h.key('Enter');
  assert.equal(await page.evaluate(() => window.__exits), 1);
  assert.deepEqual(await page.evaluate(() => { const v = window.__feedVideo; return [v.muted, v.paused, v.hasAttribute('src'), v.isConnected]; }), [true, true, false, false]);
  assert.equal(await page.evaluate(() => document.querySelectorAll('video').length), 0, 'no new player after Quitter X');
  ok('exit is explicit: Retour on the feed asks, default Rester, only Quitter X emits the exit after the handoff unloads the player; no new player');
  await page.close();

  // ---------- account errors: no substitute feed
  sc.posts = fixturePosts();
  const demoBefore = sc.log.length;
  sc.feedFail = 500;
  page = await open();
  h = H(page);
  await page.waitForFunction(() => document.querySelector('.otx').dataset.screen === 'error');
  assert.match(await page.textContent('.otx-status-msg'), /Fil indisponible/);
  assert.equal(await h.focus(), 'otx-btn otx-retry is-focus');
  assert.equal(await page.locator('article').count(), 0);
  assert.equal(await page.textContent('.otx-badge'), 'Compte');
  assert.doesNotMatch(await page.textContent('body'), /DÉMO|demo-|fictive/i);
  await page.screenshot({ path: path.join(shotDir, 'otx-error.png') });
  sc.feedFail = 401;
  await h.key('Enter');
  await page.waitForFunction(() => /non connecté/.test(document.querySelector('.otx-status-msg').textContent));
  sc.feedFail = null;
  await h.key('Enter');
  await page.waitForFunction(() => document.querySelectorAll('article').length === 5);
  assert.ok(sc.log.slice(demoBefore).every((l) => !l.path.includes('demo')));
  ok('feed error / not connected: message + Réessayer, zero posts, no demo fallback; retry recovers');
  await page.close();

  // ---------- demo mode: explicit and local
  const apiBefore = sc.log.filter((l) => l.path.startsWith('/api/')).length;
  const actBefore = sc.actions.length;
  page = await open('?mode=demo');
  h = H(page);
  assert.match(await page.textContent('.otx-badge'), /DÉMO/);
  assert.equal(await h.sel(), 'demo-1');
  await h.key('ArrowRight');
  await h.key('Enter');
  await h.waitState('demo-1', 'like', 'on');
  await h.visible();
  await page.screenshot({ path: path.join(shotDir, 'otx-demo.png') });
  assert.equal(sc.log.filter((l) => l.path.startsWith('/api/')).length, apiBefore);
  assert.equal(sc.actions.length, actBefore);
  ok('demo mode: labelled DÉMO, local toggles, zero gateway requests');
  await page.close();

  // ---------- no fallback: a missing or invalid media.mjs stops the client, visibly
  for (const variant of ['missing', 'broken']) {
    sc.mediaModule = variant;
    const feedBefore = sc.log.filter((l) => l.path === '/api/x/feed').length;
    page = await ctx.newPage();
    page.on('pageerror', (e) => pageErrors.push(e.message));
    await page.goto(`${origin}/`);
    await page.waitForFunction(() => document.documentElement.dataset.otxBootError === '1');
    assert.match(await page.textContent('.otx-boot-error'), /n’a pas pu démarrer/);
    assert.equal(await page.locator('article').count(), 0);
    assert.equal(await page.locator('video').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.dataset.otxMedia || null), null);
    assert.equal(sc.log.filter((l) => l.path === '/api/x/feed').length, feedBefore, 'no feed without the media controller');
    await page.close();
  }
  sc.mediaModule = 'real';
  ok('media.mjs missing or without createMediaController: explicit boot error, no feed, no player, no fallback');

  // ---------- capabilities: only a boolean true opens an action in account mode
  for (const [capsRaw, why] of [[undefined, /non activé/], [{ like: 'true', bookmark: 1 }, /non activé/], [{ like: false, bookmark: false }, /ne le permet pas/]]) {
    sc.capabilities = capsRaw;
    sc.posts = fixturePosts();
    const before = sc.actions.length;
    page = await open();
    h = H(page);
    assert.doesNotMatch(await h.help(), /J’aime|Signet/, 'help advertises no closed action');
    await h.key('ArrowRight');
    assert.equal(await h.focus(), 'like');
    assert.equal(await h.state('p-lac', 'like'), 'disabled');
    assert.match(await h.help(), why);
    await h.key('Enter');
    await page.waitForFunction(() => /rien n’a été envoyé/.test(document.querySelector('article[data-post-id="p-lac"] .otx-note').textContent));
    await h.key('ArrowRight');
    assert.equal(await h.state('p-lac', 'bookmark'), 'disabled');
    await h.key('Enter');
    await page.waitForTimeout(250);
    assert.equal(sc.actions.length, before, `zero POST with capabilities ${JSON.stringify(capsRaw)}`);
    await page.close();
  }
  ok('capabilities absent, non-boolean or false: actions shown as unavailable with a simple reason, OK sends nothing');

  // ---------- feed audio: assembled client; SELECTION starts the video with sound, exclusively.
  // Clips are at rest at load (nothing pre-played), no artificial initial gesture, default autoplay policy.
  sc.posts = mediaPosts();
  sc.capabilities = { like: false, bookmark: true };
  page = await ctx.newPage();
  page.on('pageerror', (e) => pageErrors.push(e.message));
  // Measurement only: count play() calls (pass-through) and tap each <video> into an analyser
  // that is NOT connected to the output. The client and media.mjs are untouched.
  const PROBE = () => {
    const P = (window.__probe = { plays: [], rejects: [], vids: [] });
    const proto = HTMLMediaElement.prototype;
    const play = proto.play;
    proto.play = function () {
      const id = this.dataset.postId || '?';
      P.plays.push(id);
      const r = play.call(this);
      r.catch((e) => P.rejects.push(`${id}:${e.name}`)); // observation only; the client handles its own promise
      return r;
    };
    const ac = new AudioContext();
    P.ac = ac;
    window.addEventListener('keydown', (e) => { if (e.isTrusted && ac.state !== 'running') ac.resume(); }, true);
    const an = new Map();
    const attach = (v) => {
      if (an.has(v)) return;
      const a = ac.createAnalyser();
      a.fftSize = 4096;
      ac.createMediaElementSource(v).connect(a);
      an.set(v, a);
      P.vids.push(v);
    };
    new MutationObserver((ms) => {
      for (const m of ms) for (const n of m.addedNodes) {
        if (n.nodeName === 'VIDEO') attach(n);
        else if (n.querySelectorAll) n.querySelectorAll('video').forEach(attach);
      }
    }).observe(document, { childList: true, subtree: true });
    P.read = () => P.vids.map((v, i) => {
      const a = an.get(v);
      const t = new Float32Array(a.fftSize);
      a.getFloatTimeDomainData(t);
      let e = 0;
      for (const x of t) e += x * x;
      const f = new Float32Array(a.frequencyBinCount);
      a.getFloatFrequencyData(f);
      let k = 1;
      for (let j = 2; j < f.length; j++) if (f[j] > f[k]) k = j;
      return { i, post: v.dataset.postId, rms: Math.sqrt(e / t.length), hz: Math.round((k * ac.sampleRate) / a.fftSize),
        muted: v.muted, paused: v.paused, t: v.currentTime, hasSrc: v.hasAttribute('src'), net: v.networkState,
        connected: v.isConnected, inDetail: !!v.closest('.otx-detail'), inCard: v.closest('article')?.dataset.postId ?? null };
    });
    P.luma = (post) => {
      const v = document.querySelector(`article[data-post-id="${post}"] video`);
      const c = document.createElement('canvas');
      c.width = 32; c.height = 18;
      const g = c.getContext('2d');
      g.drawImage(v, 0, 0, 32, 18);
      const d = g.getImageData(0, 0, 32, 18).data;
      let s = 0;
      for (let i = 0; i < d.length; i += 4) s += d[i] + d[i + 1] + d[i + 2];
      return s / (d.length / 4) / 3;
    };
  };
  await page.addInitScript(PROBE);
  const cdpOf = async (p) => {
    const cdp = await ctx.newCDPSession(p);
    // Reads WITHOUT user activation (a Playwright evaluate could itself activate the page).
    const passive = async (expr) => {
      const r = await cdp.send('Runtime.evaluate', { expression: expr, returnByValue: true, userGesture: false, awaitPromise: true });
      if (r.exceptionDetails) throw new Error(`${expr}: ${r.exceptionDetails.text} ${r.exceptionDetails.exception?.description ?? ''}`);
      return r.result.value;
    };
    const until = async (expr, what, ms = 10000) => {
      const end = Date.now() + ms;
      for (;;) {
        if (await passive(expr)) return;
        assert.ok(Date.now() < end, `timeout: ${what}`);
        await new Promise((r) => setTimeout(r, 50));
      }
    };
    return { passive, until };
  };
  let { passive, until } = await cdpOf(page);
  await page.goto(`${origin}/`);
  await until("document.documentElement.dataset.otxBooted === '1'", 'boot');
  await until("window.__probe.vids.length === 3 && window.__probe.vids.every((v) => v.readyState >= 1)", 'three players with metadata');
  let vids = () => passive('window.__probe.read()');
  let byPost = async () => Object.fromEntries((await vids()).filter((v) => v.connected).map((v) => [v.post, v]));
  let v0 = await byPost();
  assert.deepEqual(Object.keys(v0).sort(), ['m-a', 'm-b', 'm-c']);
  for (const [post, v] of Object.entries(v0)) assert.equal(v.inCard, post, 'each player lives in its own feed card');
  assert.equal(await passive("document.documentElement.dataset.otxMedia"), 'media.mjs#createMediaController');
  assert.equal(await passive("document.querySelector('.otx-post.is-selected').dataset.postId"), 'm-a');
  assert.equal(await passive("document.querySelector('article[data-post-id=\\\"m-bad\\\"] video')"), null);
  assert.match(await passive("document.querySelector('article[data-post-id=\\\"m-bad\\\"]').textContent"), /Média non pris en charge/);
  const helpText = () => passive("document.querySelector('.otx-help').textContent");
  assert.match(await helpText(), /→ Vidéo, Son, Signet/);
  assert.doesNotMatch(await helpText(), /J’aime/);
  // Honest refusal: the first post is a video, the document has no activation; the controller tried play()
  // once with sound, Chromium refused it (default policy), nothing is faked, the card says so.
  await until("/Lecture refusée/.test(document.querySelector('article[data-post-id=\\\"m-a\\\"] .otx-media-state').textContent)", 'refusal shown');
  assert.equal(await passive('navigator.userActivation.hasBeenActive'), false);
  assert.deepEqual(await passive('window.__probe.plays'), ['m-a'], 'one play() attempt at load');
  assert.deepEqual(await passive('window.__probe.rejects'), ['m-a:NotAllowedError'], 'refused by Chromium itself (autoplay policy)');
  await new Promise((r) => setTimeout(r, 700));
  v0 = await byPost();
  assert.ok(Object.values(v0).every((v) => v.paused && v.muted && v.t === 0), `refused: nothing plays or sounds ${JSON.stringify(v0)}`);
  assert.deepEqual(await passive('window.__probe.plays'), ['m-a'], 'no retry without a gesture');
  await page.screenshot({ path: path.join(shotDir, 'otx-play-refused.png') });
  ok('initial load of a video feed without activation: one play() refused by Chromium, paused + muted + shown, no retry, no faked gesture');

  const k = (key) => page.keyboard.press(key);
  const levels = async () => {
    await page.waitForTimeout(700);
    const best = {};
    for (let n = 0; n < 6; n++) {
      for (const v of await vids()) if (v.connected && (!best[v.post] || v.rms > best[v.post].rms)) best[v.post] = v;
      await page.waitForTimeout(60);
    }
    return best;
  };
  // Exactly one element plays and is audible with its own tone; every other one is paused AND silent.
  const only = (lv, post, hz, msg) => {
    for (const [p, v] of Object.entries(lv)) {
      if (p === post) {
        assert.ok(!v.paused && !v.muted, `${msg}: ${p} playing with sound`);
        assert.ok(v.rms > AUDIBLE, `${msg}: ${p} audible (${v.rms})`);
        assert.ok(Math.abs(v.hz - hz) < 25, `${msg}: ${p} plays its own ${hz} Hz track (${v.hz})`);
      } else {
        assert.ok(v.rms < SILENT, `${msg}: ${p} silent (${v.rms})`);
        assert.ok(v.paused, `${msg}: ${p} paused`);
      }
    }
  };
  const none = (lv, msg) => { for (const [p, v] of Object.entries(lv)) { assert.ok(v.rms < SILENT, `${msg}: ${p} (${v.rms})`); assert.ok(v.paused, `${msg}: ${p} paused`); } };
  const advancing = async (post, msg) => {
    const t1 = (await byPost())[post].t;
    await page.waitForTimeout(500);
    const t2 = (await byPost())[post].t;
    assert.ok(t2 > t1 + 0.2, `${msg}: ${post} playback advances (${t1} -> ${t2})`);
    return t2;
  };
  const focus = () => passive('(() => { const a = document.activeElement; return a.dataset.ctrl || a.dataset.choice || a.dataset.postId || a.className; })()');
  const plays = () => passive('window.__probe.plays.slice()');

  // First legitimate gesture: → (selection unchanged) -> exactly one retry on its keyup, with sound.
  await k('ArrowRight');
  assert.equal(await focus(), 'media');
  await until("!document.querySelector('article[data-post-id=\\\"m-a\\\"] video').paused", 'A playing after the first real key');
  only(await levels(), 'm-a', 440, 'first real key: A starts audible');
  await advancing('m-a', 'A');
  assert.deepEqual(await plays(), ['m-a', 'm-a'], 'one retry');
  await k('ArrowLeft'); // focus post <-> controls: same selection, no restart
  only(await levels(), 'm-a', 440, 'A after ← (focus back on the post)');
  assert.deepEqual(await plays(), ['m-a', 'm-a']);
  ok('refusal: the first real key retries once (no faked gesture); A starts with sound, advances; a focus change never calls play()');

  // ↓ / ↑ with no OK: the selected clip starts with sound; the previous one is muted and paused.
  await k('ArrowDown');
  let lv = await levels();
  only(lv, 'm-b', 660, 'one ↓: B starts audible');
  const tA = lv['m-a'].t;
  await advancing('m-b', 'B');
  await k('ArrowUp');
  lv = await levels();
  only(lv, 'm-a', 440, 'one ↑: A back with its sound');
  assert.ok(lv['m-a'].t >= tA, `A resumes where it was paused (${tA} -> ${lv['m-a'].t})`);
  await advancing('m-a', 'A again');
  const lumaA = await passive("window.__probe.luma('m-a')");
  assert.ok(lumaA > 20, `decoded frame in A's card (luma ${lumaA})`);
  await k('ArrowDown'); await k('ArrowDown');
  only(await levels(), 'm-c', 330, 'C selected: C starts audible');
  await k('ArrowDown');
  none(await levels(), 'text post: silence, every video paused');
  await k('ArrowDown');
  none(await levels(), 'refused-origin post: silence');
  assert.deepEqual(await plays(), ['m-a', 'm-a', 'm-b', 'm-a', 'm-b', 'm-c'], 'exactly one play() per selection of a video post');
  ok('↓ ↑ only, zero OK: the selected clip starts with sound (440/660/330 Hz per element), the previous is muted and paused; text post = silence');

  // Fast scrolling: back-to-back keys, no wait between them; only the final selection plays.
  for (const key of ['ArrowUp', 'ArrowUp', 'ArrowUp', 'ArrowUp', 'ArrowDown', 'ArrowUp', 'ArrowDown']) await k(key);
  assert.equal(await passive("document.querySelector('.otx-post.is-selected').dataset.postId"), 'm-b');
  lv = await levels();
  only(lv, 'm-b', 660, 'after fast scrolling');
  assert.equal(Object.values(lv).filter((v) => !v.paused).length, 1, 'one element playing');
  assert.doesNotMatch(await passive("document.querySelector('.otx-lane').textContent"), /Lecture refusée/, 'an interrupted play() is not reported as a refusal');
  await page.screenshot({ path: path.join(shotDir, 'otx-feed-selection-play-1080p.png') });
  assert.deepEqual(pngSize(path.join(shotDir, 'otx-feed-selection-play-1080p.png')), [1920, 1080]);
  ok('fast scrolling (7 back-to-back arrows): exactly one element plays, the final selection, with its own sound');

  // Manual pause holds while the selection is unchanged (controls focus, re-render), not across a new selection.
  await k('ArrowRight');
  assert.equal(await focus(), 'media');
  await k('Enter');
  await until("document.querySelector('article[data-post-id=\\\"m-b\\\"] video').paused", 'B paused by OK');
  const nPlays = (await plays()).length;
  await k('ArrowRight'); await k('ArrowRight'); await k('ArrowLeft'); await k('ArrowLeft'); await k('ArrowLeft');
  assert.equal(await focus(), 'm-b');
  lv = await levels();
  none(lv, 'manual pause kept across focus changes');
  assert.equal((await plays()).length, nPlays, 'no play() after a manual pause while selected');
  await k('ArrowUp'); await k('ArrowDown');
  only(await levels(), 'm-b', 660, 'reselected: B starts again');
  ok('manual pause (OK on ❚❚) holds while B stays selected (focus moves, re-renders); a new selection starts it again');

  // Voluntary mute with the Son control, kept for that post across navigation.
  await k('ArrowRight'); await k('ArrowRight');
  assert.equal(await focus(), 'sound');
  await k('Enter');
  lv = await levels();
  for (const v of Object.values(lv)) assert.ok(v.rms < SILENT, `B muted by the viewer: ${v.post} silent`);
  assert.equal(lv['m-b'].paused, false, 'muting keeps the picture playing');
  assert.match(await passive("document.querySelector('article[data-post-id=\\\"m-b\\\"] .otx-act[data-ctrl=\\\"sound\\\"]').textContent"), /Son coupé/);
  await k('ArrowLeft'); await k('ArrowLeft'); await k('ArrowUp');
  only(await levels(), 'm-a', 440, 'A after B was muted by hand');
  await k('ArrowDown');
  lv = await levels();
  for (const v of Object.values(lv)) assert.ok(v.rms < SILENT, `B stays muted when coming back: ${v.post} silent`);
  assert.deepEqual([lv['m-b'].paused, lv['m-b'].muted, lv['m-a'].paused], [false, true, true], 'B plays muted, A paused');
  await k('ArrowRight'); await k('ArrowRight'); await k('Enter');
  only(await levels(), 'm-b', 660, 'B sound given back by hand');
  await k('ArrowLeft'); await k('ArrowLeft');
  ok('voluntary mute: Son mutes the selected track, the choice survives ↑ ↓ (B restarts muted), a second OK gives it back');

  // J’aime closed by capabilities (like:false), Signet open (bookmark:true).
  await k('ArrowRight'); await k('ArrowRight'); await k('ArrowRight');
  assert.equal(await focus(), 'like');
  assert.match(await helpText(), /J’aime indisponible : le service X connecté ne le permet pas/);
  const likeBefore = sc.actions.length;
  await k('Enter');
  await until("/rien n’a été envoyé/.test(document.querySelector('article[data-post-id=\\\"m-b\\\"] .otx-note').textContent)", 'like refused locally');
  await k('ArrowRight');
  await k('Enter');
  await until("document.querySelector('article[data-post-id=\\\"m-b\\\"] .otx-act[data-kind=\\\"bookmark\\\"]').dataset.state === 'on'", 'bookmark on');
  assert.deepEqual(sc.actions.slice(likeBefore).map((a) => a.body), [{ postId: 'm-b', kind: 'bookmark', desired: true }]);
  for (let n = 0; n < 4; n++) await k('ArrowLeft');
  assert.equal(await focus(), 'm-b');
  only(await levels(), 'm-b', 660, 'B still audible after the action controls');
  ok('capabilities {like:false, bookmark:true}: J’aime shows its reason and sends nothing, Signet sends exactly one POST; no account action from selection');

  // Detail: the SAME element moves in, keeps playing and its sound; held OK = one toggle.
  const idxB = (await vids()).find((v) => v.post === 'm-b' && v.connected).i;
  const playsBeforeDetail = (await plays()).length;
  await k('Enter');
  await until('!!document.querySelector(".otx-detail:not([hidden]) video")', 'detail open');
  lv = await levels();
  assert.equal((await vids()).length, 3, 'no new element');
  assert.equal((await vids())[idxB].inDetail, true, 'the feed element is the one in the detail');
  only(lv, 'm-b', 660, 'B in the detail');
  assert.equal(await focus(), 'media');
  await page.keyboard.down('Enter');
  for (let n = 0; n < 3; n++) await page.keyboard.down('Enter'); // odd repeat count
  await page.keyboard.up('Enter');
  await until(`window.__probe.vids[${idxB}].paused`, 'B paused by one OK');
  await page.waitForTimeout(300);
  assert.equal(await passive(`window.__probe.vids[${idxB}].paused`), true, 'held OK toggled exactly once');
  await k('Enter');
  await until(`!window.__probe.vids[${idxB}].paused`, 'B resumed');
  only(await levels(), 'm-b', 660, 'B resumed in the detail');
  assert.equal((await plays()).length, playsBeforeDetail + 1, 'only the explicit OK called play() in the detail');
  await page.keyboard.down('Escape');
  await page.keyboard.down('Escape');
  await page.keyboard.up('Escape');
  lv = await levels();
  const back = (await vids())[idxB];
  assert.deepEqual([back.inDetail, back.inCard, back.paused], [false, 'm-b', false], 'moved back into its card, still playing');
  assert.equal(await focus(), 'm-b');
  only(lv, 'm-b', 660, 'B back in the feed');
  assert.equal((await plays()).length, playsBeforeDetail + 1, 'opening/closing the detail never restarts');
  ok('detail ↔ feed: one element persists across the switch, keeps playing and its sound; held OK = one toggle; Retour = one step');

  // Actualiser: the refresh zone deselects (silence + pause); cards rebuilt around the same elements.
  await k('ArrowUp');
  only(await levels(), 'm-a', 440, 'A');
  await k('ArrowUp');
  assert.equal(await focus(), 'otx-refresh is-focus');
  none(await levels(), 'refresh zone: no post selected');
  const feeds = sc.log.filter((l) => l.path === '/api/x/feed').length;
  const playsBeforeReload = (await plays()).length;
  await k('Enter');
  for (const end = Date.now() + 5000; sc.log.filter((l) => l.path === '/api/x/feed').length < feeds + 1;) {
    assert.ok(Date.now() < end, 'Actualiser requested the feed');
    await new Promise((r) => setTimeout(r, 25));
  }
  await until('document.querySelector(".otx").dataset.screen === "ready"', 'ready after reload');
  assert.equal(sc.log.filter((l) => l.path === '/api/x/feed').length, feeds + 1);
  assert.equal((await vids()).length, 3, 'reload created no new element');
  none(await levels(), 'after the reload, still on Actualiser');
  assert.equal((await plays()).length, playsBeforeReload, 'reload never starts a video');
  await k('ArrowDown');
  only(await levels(), 'm-a', 440, 'A after Actualiser');
  ok('Actualiser: silence while on the refresh zone, same elements kept, no restart; ↓ starts the selected clip again');

  // Exit question mutes; Rester restores; Quitter X = handoff, and NO new player afterwards.
  await k('Escape');
  assert.equal(await focus(), 'stay');
  lv = await levels();
  for (const v of Object.values(lv)) assert.ok(v.rms < SILENT, `exit question: ${v.post} silent`);
  await k('Enter');
  only(await levels(), 'm-a', 440, 'Rester: A audible again');
  const playsBeforeExit = (await plays()).length;
  await k('Escape'); await k('ArrowRight');
  assert.equal(await focus(), 'leave');
  const mediaReqBefore = sc.log.filter((l) => l.path.startsWith('/fixture-media/')).length;
  await k('Enter');
  assert.equal(await passive('window.__exits'), 1);
  // networkState reaches EMPTY at the next stable state after load(): bounded wait, then exact check
  await until('window.__probe.vids.every((v) => v.networkState === 0)',
    `unloaded players reach NETWORK_EMPTY ${JSON.stringify(await vids())}`, 3000);
  const all = await vids();
  assert.equal(all.length, 3, 'no new <video> element after Quitter X');
  for (const v of all) assert.deepEqual([v.muted, v.paused, v.hasSrc, v.net, v.connected], [true, true, false, 0, false], `handoff unloads ${v.post}`);
  assert.equal(await passive("document.querySelectorAll('video').length"), 0);
  await page.waitForTimeout(800);
  assert.equal(sc.log.filter((l) => l.path.startsWith('/fixture-media/')).length, mediaReqBefore, 'no media request after Quitter X');
  assert.equal((await plays()).length, playsBeforeExit, 'no play() at exit');
  ok('exit: question mutes, Rester restores, Quitter X mutes + pauses + unloads every player; no new player, no media request afterwards');
  await page.close();

  // ---------- « X · Essai » (/x-trial/): the installable demo with its ORIGINAL shipped clips, at rest.
  // Path: first post = text (silence) -> ↓ Aurore audible -> ↓ Lac audible -> ↑ Aurore back, sound and picture. Zero OK.
  page = await ctx.newPage();
  page.on('pageerror', (e) => pageErrors.push(e.message));
  await page.addInitScript(PROBE);
  ({ passive, until } = await cdpOf(page));
  const reqBefore = sc.log.length;
  await page.goto(`${origin}/x-trial/`);
  await until("document.documentElement.dataset.otxBooted === '1' && document.documentElement.dataset.otxTrial === '1'", 'trial boot');
  await until("window.__probe.vids.length === 2 && window.__probe.vids.every((v) => v.readyState >= 1)", 'two shipped clips with metadata');
  vids = () => passive('window.__probe.read()');
  byPost = async () => Object.fromEntries((await vids()).filter((v) => v.connected).map((v) => [v.post, v]));
  assert.match(await passive("document.querySelector('.otx-badge').textContent"), /DÉMO/);
  assert.equal(await passive("document.querySelector('.otx-post.is-selected').dataset.postId"), 'demo-1');
  assert.equal(await passive('navigator.userActivation.hasBeenActive'), false);
  v0 = await byPost();
  assert.deepEqual(Object.keys(v0).sort(), ['demo-clip-a', 'demo-clip-b']);
  assert.ok(Object.values(v0).every((v) => v.paused && v.muted && v.t === 0), 'clips at rest');
  assert.deepEqual(await passive('window.__probe.plays'), [], 'text post first: no play() at load');
  const clipReqs = sc.log.slice(reqBefore).filter((l) => l.path.startsWith('/x-trial/demo-media/')).map((l) => l.path);
  assert.ok(clipReqs.includes('/x-trial/demo-media/clip-a-aurore.webm') && clipReqs.includes('/x-trial/demo-media/clip-b-lac.webm'), 'the shipped clips are served by the trial route');
  // Track/signal check on the exact shipped files (no generated stand-in).
  for (const f of ['clip-a-aurore.webm', 'clip-b-lac.webm']) {
    const pr = JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_type,codec_name,channels', '-of', 'json', path.join(REPO, 'apps/x-tv/web/demo-media', f)]).toString());
    assert.deepEqual(pr.streams.map((s) => s.codec_type).sort(), ['audio', 'video'], `${f}: one audio + one video track`);
  }
  let keys = [];
  const tk = async (key) => { keys.push(key); await page.keyboard.press(key); };
  await tk('ArrowDown');
  lv = await levels();
  only(lv, 'demo-clip-a', 440, 'trial ↓ Aurore');
  await advancing('demo-clip-a', 'Aurore');
  await tk('ArrowDown');
  lv = await levels();
  only(lv, 'demo-clip-b', 660, 'trial ↓ Lac (Aurore cut and paused first)');
  const tAur = lv['demo-clip-a'].t;
  await advancing('demo-clip-b', 'Lac');
  await tk('ArrowUp');
  lv = await levels();
  only(lv, 'demo-clip-a', 440, 'trial ↑ Aurore back with its sound');
  assert.ok(lv['demo-clip-a'].t >= tAur, 'Aurore resumes');
  await advancing('demo-clip-a', 'Aurore again');
  const lumaAur = await passive("window.__probe.luma('demo-clip-a')");
  assert.ok(lumaAur > 20, `Aurore picture decoded (luma ${lumaAur})`);
  await page.screenshot({ path: path.join(shotDir, 'otx-trial-aurore-1080p-DEMO.png') });
  assert.deepEqual(keys, ['ArrowDown', 'ArrowDown', 'ArrowUp'], 'zero OK');
  assert.deepEqual(await passive('window.__probe.plays'), ['demo-clip-a', 'demo-clip-b', 'demo-clip-a']);
  assert.deepEqual(await passive('window.__probe.rejects'), [], 'no play() refused after real keys');
  await tk('ArrowUp');
  none(await levels(), 'trial ↑ to the text post: silence');
  ok('X · Essai with the original clips: text first = silence; ↓ Aurore audible, ↓ Lac audible (Aurore paused), ↑ Aurore back with sound and picture; zero OK');

  // Quitter X in the trial: the page goes to /tv; no player created, no clip requested after the exit.
  await tk('ArrowDown');
  only(await levels(), 'demo-clip-a', 440, 'Aurore before leaving');
  await tk('Escape'); await tk('ArrowRight');
  const nVideosBefore = await passive('window.__probe.vids.length');
  const logBefore = sc.log.length;
  await page.keyboard.press('Enter');
  await page.waitForURL(`${origin}/tv`);
  await page.waitForSelector('#tv-home');
  await page.waitForTimeout(500);
  const after = sc.log.slice(logBefore).map((l) => l.path);
  assert.deepEqual(after.filter((p) => p.startsWith('/x-trial/')), [], `no trial request after Quitter X: ${JSON.stringify(after)}`);
  assert.equal(nVideosBefore, 2);
  ok('X · Essai: Quitter X goes to /tv with no new player and no clip request');
  await page.close();
  assert.deepEqual(offOrigin, []);
  assert.ok(!sc.log.some((l) => l.path.includes('evil')));
  assert.ok(!sc.log.some((l) => l.path.includes('media-builtin')), 'no built-in fallback is ever requested');
  assert.deepEqual(pageErrors, []);
  assert.ok(sc.actions.every((a) => a.origin === null || a.origin === origin));
  ok('no off-origin request, no page error');
  console.log(`PASS ${passed.length} checks. Screenshots: ${shotDir}`);
} catch (e) {
  failed = true;
  console.error(e);
} finally {
  await ctx.close();
  await fx.close();
  fs.rmSync(tmp, { recursive: true, force: true });
  fs.rmSync(prof, { recursive: true, force: true });
}
process.exitCode = failed ? 1 : 0;
