// Serveur local de test (127.0.0.1, port éphémère) : media.mjs, la fixture et des tonalités WAV synthétiques.
// Utilisé par browser.test.mjs (Mac) et par le banc audio isolé (apps/x-tv/audio/bench).
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.join(HERE, "..", "web");

// WAV PCM 16 bits stéréo 48 kHz : sinus de `hz` à faible amplitude (ou zéros si hz = 0), `seconds` secondes
export function tone(hz, seconds = 2, amp = 0.05, rate = 48000) {
  const n = Math.round(seconds * rate);
  const data = Buffer.alloc(n * 4);
  for (let i = 0; i < n; i += 1) {
    const s = hz > 0 ? Math.round(Math.sin((2 * Math.PI * hz * i) / rate) * amp * 32767) : 0;
    data.writeInt16LE(s, i * 4);
    data.writeInt16LE(s, i * 4 + 2);
  }
  const h = Buffer.alloc(44);
  h.write("RIFF", 0); h.writeUInt32LE(36 + data.length, 4); h.write("WAVE", 8); h.write("fmt ", 12);
  h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(2, 22); h.writeUInt32LE(rate, 24);
  h.writeUInt32LE(rate * 4, 28); h.writeUInt16LE(4, 32); h.writeUInt16LE(16, 34); h.write("data", 36);
  h.writeUInt32LE(data.length, 40);
  return Buffer.concat([h, data]);
}

export function startServer({ fixture = path.join(HERE, "fixture"), host = "127.0.0.1", extra = null } = {}) {
  const hits = [];
  const srv = http.createServer((req, res) => {
    const u = new URL(req.url, "http://x");
    hits.push(u.pathname);
    const send = (code, type, body) => {
      res.writeHead(code, { "content-type": type, "cache-control": "no-store", "access-control-allow-origin": "*" });
      res.end(body);
    };
    if (extra) { const r = extra(u); if (r) { return send(r.code || 200, r.type || "text/plain", r.body); } }
    let m = /^\/tone\/([0-9]{1,4})\.wav$/.exec(u.pathname);
    if (m) { return send(200, "audio/wav", tone(Number(m[1]))); }
    m = /^\/web\/([a-z]+\.mjs)$/.exec(u.pathname);
    if (m) {   // MEDIA_MODULE : rejouer la même fixture sur un mutant (run-mutants.mjs)
      const f = m[1] === "media.mjs" && process.env.MEDIA_MODULE ? process.env.MEDIA_MODULE : path.join(WEB, m[1]);
      return send(200, "text/javascript", fs.readFileSync(f));
    }
    m = /^\/(?:([a-z-]+\.html))?$/.exec(u.pathname);
    const page = m && path.join(fixture, m[1] || "index.html");
    if (page && fs.existsSync(page)) { return send(200, "text/html; charset=utf-8", fs.readFileSync(page)); }
    send(404, "text/plain", "absent");
  });
  return new Promise((resolve) => srv.listen(0, host, () => resolve({ srv, hits, url: `http://${host}:${srv.address().port}` })));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { url } = await startServer({ host: process.env.HOST || "127.0.0.1" });
  process.stdout.write(url + "\n");
}
