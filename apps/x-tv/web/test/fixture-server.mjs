// Local fixture: serves the web client (including the REAL ./media.mjs, never a stand-in)
// plus a scripted stand-in for the same-origin gateway (GET /api/x/feed -> {posts,
// capabilities?}, POST /api/x/action). Fictitious posts and synthetic clips only, 127.0.0.1 only.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PI4 = path.resolve(WEB, '../../../scripts/pi4');
const STATIC = new Set(['index.html', 'main.mjs', 'app.mjs', 'model.mjs', 'nav.mjs', 'data.mjs', 'media.mjs', 'styles.css']);
const TYPES = { '.html': 'text/html; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.webm': 'video/webm' };

// « X · Essai » mirrored from the real route (scripts/pi4/opentv_pi/xtrial.py): the SAME closed file list and the
// SAME CSP, read from that module; host files from scripts/pi4/ui/x-trial, client modules and the ORIGINAL demo clips
// from apps/x-tv/web. /tv is a stand-in home page (the trial's exit target).
const XTRIAL_PY = fs.readFileSync(path.join(PI4, 'opentv_pi', 'xtrial.py'), 'utf8');
const XTRIAL_FILES = new Set([...XTRIAL_PY.slice(XTRIAL_PY.indexOf('FILES = {'), XTRIAL_PY.indexOf('CSP = ('))
  .matchAll(/"([^"]*)": \("/g)].map((m) => m[1]));
const XTRIAL_CSP = [...XTRIAL_PY.slice(XTRIAL_PY.indexOf('CSP = ('), XTRIAL_PY.indexOf('MAX_BYTES'))
  .matchAll(/"([^"]*)"/g)].map((m) => m[1]).join('');
const XTRIAL_HOST = new Set(['', 'index.html', 'trial.mjs']);

function sendFile(req, res, file, type, headers = {}) {
  const size = fs.statSync(file).size;
  const m = /bytes=(\d+)-(\d*)/.exec(req.headers.range || '');
  if (m) {
    const start = Number(m[1]);
    const end = m[2] ? Number(m[2]) : size - 1;
    res.writeHead(206, { ...headers, 'Content-Type': type, 'Content-Range': `bytes ${start}-${end}/${size}`, 'Accept-Ranges': 'bytes', 'Content-Length': end - start + 1 });
    return fs.createReadStream(file, { start, end }).pipe(res);
  }
  res.writeHead(200, { ...headers, 'Content-Type': type, 'Accept-Ranges': 'bytes', 'Content-Length': size });
  return fs.createReadStream(file).pipe(res);
}

export function fixturePosts() {
  return [
    { id: 'p-lac', author: { name: 'Lac du Nord', handle: 'lac_fixture' }, text: 'Brume sur le lac ce matin. Publication fictive de la fixture.', liked: false, bookmarked: false,
      quote: { author: 'Source citée', text: 'Ce texte cité ne doit recevoir aucune action.' } },
    { id: 'p-video', author: { name: 'Atelier Vidéo', handle: 'atelier_fixture' }, text: 'Une courte vidéo de test (mire locale).', liked: false, bookmarked: false, videoUrl: '/fixture-media/clip.webm' },
    { id: 'p-unknown', author: 'Météo Fixture', text: 'État du J’aime inconnu côté serveur.', liked: null, bookmarked: true },
    { id: 'p-badmedia', author: 'Média Refusé', text: 'Vidéo hors origine autorisée : ne doit jamais être chargée.', liked: false, bookmarked: false, videoUrl: 'https://evil.example/v.mp4' },
    { id: 'p-last', author: 'Dernière Publication', text: 'Fin du fil de fixture.', liked: true, bookmarked: false },
  ];
}

// Feed for the audio scenario: a video post FIRST (initial load without activation), three clips
// with distinct tones started by selection, a post without video, a refused origin.
export function mediaPosts() {
  return [
    { id: 'm-a', author: 'Piste A (fictive)', text: 'Mire + tonalité 440 Hz.', liked: false, bookmarked: false, videoUrl: '/fixture-media/a440.webm' },
    { id: 'm-b', author: 'Piste B (fictive)', text: 'Mire + tonalité 660 Hz.', liked: false, bookmarked: false, videoUrl: '/fixture-media/b660.webm',
      quote: { author: 'Citation (fictive)', text: 'Une citation sans aucun contrôle.' } },
    { id: 'm-c', author: 'Piste C (fictive)', text: 'Mire + tonalité 330 Hz.', liked: false, bookmarked: false, videoUrl: '/fixture-media/c330.webm' },
    { id: 'm-text', author: 'Texte seul (fictif)', text: 'Publication sans vidéo.', liked: false, bookmarked: false },
    { id: 'm-bad', author: 'Média refusé (fictif)', text: 'Origine non autorisée : jamais chargée.', liked: false, bookmarked: false, videoUrl: 'https://evil.example/v.webm' },
  ];
}

// A media.mjs that loads but lacks the controller: the client must refuse to start.
const BROKEN_MEDIA = 'export function createMedia() { return {}; }\n';

export async function startFixture({ clips = {} }) {
  const sc = {
    posts: fixturePosts(),
    capabilities: { like: true, bookmark: true }, // undefined -> field omitted
    feedFail: null, // HTTP status to return instead of the feed
    mediaModule: 'real', // 'real' | 'missing' | 'broken'
    scripts: new Map(), // `${postId}:${kind}` -> [{status?, value?, http?, delay?}]
    log: [],
    actions: [],
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const json = (res, code, body) => { res.writeHead(code, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(body)); };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://fixture');
    sc.log.push({ method: req.method, path: url.pathname, search: url.search });
    if (url.pathname === '/api/x/feed' && req.method === 'GET') {
      if (sc.feedFail) return json(res, sc.feedFail, { error: 'fixture' });
      return json(res, 200, sc.capabilities === undefined ? { posts: sc.posts } : { posts: sc.posts, capabilities: sc.capabilities });
    }
    if (url.pathname === '/api/x/action' && req.method === 'POST') {
      let raw = '';
      for await (const c of req) raw += c;
      let body = null;
      try { body = JSON.parse(raw); } catch { /* recorded as null */ }
      sc.actions.push({ body, contentType: req.headers['content-type'], origin: req.headers.origin || null });
      const key = body && `${body.postId}:${body.kind}`;
      const step = (sc.scripts.get(key) || []).shift() || { status: 'confirmed', value: body && body.desired };
      if (step.delay) await sleep(step.delay);
      if (step.http) return json(res, step.http, { error: 'fixture' });
      const out = { status: step.status };
      if ('value' in step) out.value = step.value;
      return json(res, 200, out);
    }
    if (req.method !== 'GET') { res.writeHead(405); return res.end(); }
    if (url.pathname === '/tv') {
      res.writeHead(200, { 'Content-Type': TYPES['.html'], 'Cache-Control': 'no-store' });
      return res.end('<!doctype html><title>OpenTV</title><p id="tv-home">Accueil OpenTV (fixture)</p>');
    }
    if (url.pathname === '/x-trial') { res.writeHead(308, { Location: '/x-trial/' }); return res.end(); }
    if (url.pathname.startsWith('/x-trial/')) {
      const rel = url.pathname.slice('/x-trial/'.length);
      if (!XTRIAL_FILES.has(rel)) { res.writeHead(404); return res.end(); }
      const file = XTRIAL_HOST.has(rel) ? path.join(PI4, 'ui', 'x-trial', rel || 'index.html') : path.join(WEB, rel);
      if (!fs.existsSync(file)) { res.writeHead(404); return res.end(); }
      return sendFile(req, res, file, TYPES[path.extname(file)], { 'Content-Security-Policy': XTRIAL_CSP, 'Cache-Control': 'no-store' });
    }
    if (url.pathname === '/media.mjs' && sc.mediaModule !== 'real') {
      if (sc.mediaModule === 'missing') { res.writeHead(404); return res.end(); }
      res.writeHead(200, { 'Content-Type': TYPES['.mjs'], 'Cache-Control': 'no-store' });
      return res.end(BROKEN_MEDIA);
    }
    const clip = /^\/fixture-media\/([a-z0-9]+\.webm)$/.exec(url.pathname);
    const clipPath = clip && Object.hasOwn(clips, clip[1]) ? clips[clip[1]] : null;
    if (clipPath) return sendFile(req, res, clipPath, TYPES['.webm']);
    const name = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
    if (!STATIC.has(name) || !fs.existsSync(path.join(WEB, name))) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(name)], 'Cache-Control': 'no-store' });
    return fs.createReadStream(path.join(WEB, name)).pipe(res);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const origin = `http://127.0.0.1:${server.address().port}`;
  return { sc, origin, close: () => new Promise((r) => { server.closeAllConnections(); server.close(r); }) };
}
