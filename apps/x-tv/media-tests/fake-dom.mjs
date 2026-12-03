// Faux DOM minimal et déterministe pour les tests Node de media.mjs.
// - volumechange/play/pause sont mis en file comme des tâches (comme dans un navigateur) et livrés par flush() ;
// - toute écriture de `volume`, tout appel à play() est journalisé (mode par défaut : le contrôleur n'en fait jamais ;
//   mode playOnSelect : un seul play() par changement de sélection) ;
// - `policy` simule Chromium : démuter une vidéo en lecture sans activation du document la met en pause, et play()
//   d'une vidéo NON muette sans activation est refusé (NotAllowedError, vidéo laissée en pause).

export class Target {
  constructor() { this._l = []; }
  addEventListener(type, fn, opts) {
    const capture = typeof opts === "boolean" ? opts : !!(opts && opts.capture);
    if (!this._l.some((l) => l.type === type && l.fn === fn && l.capture === capture)) { this._l.push({ type, fn, capture }); }
  }
  removeEventListener(type, fn, opts) {
    const capture = typeof opts === "boolean" ? opts : !!(opts && opts.capture);
    this._l = this._l.filter((l) => !(l.type === type && l.fn === fn && l.capture === capture));
  }
  _fire(ev) { for (const l of this._l.slice()) { if (l.type === ev.type) { l.fn(ev); } } }
  listenerCount() { return this._l.length; }
}

export function createEnv({ width = 1920, height = 1080, activated = false } = {}) {
  const queue = [];
  const timers = [];
  const journal = [];
  let now = 0;
  let tid = 0;
  const win = new Target();
  const doc = new Target();
  const videos = [];
  win.innerWidth = width;
  win.innerHeight = height;
  win.navigator = { userActivation: { hasBeenActive: activated } };
  win.performance = { now: () => now };
  win.setTimeout = (fn, ms) => { tid += 1; timers.push({ id: tid, at: now + (ms || 0), fn }); return tid; };
  win.clearTimeout = (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) { timers.splice(i, 1); } };
  win.document = doc;
  doc.visibilityState = "visible";
  doc.querySelectorAll = (sel) => (sel === "video" ? videos.filter((v) => v.isConnected) : []);

  function task(target, type, extra) { queue.push(() => doc._fire({ type, target, isTrusted: true, ...extra })); }

  class Video extends Target {
    constructor(name, { paused = false, muted = true, rect = { top: 100, left: 100, width: 640, height: 360 } } = {}) {
      super();
      this.name = name;
      this.tagName = "VIDEO";
      this.isConnected = true;
      this.hidden = false;
      this._muted = muted;
      this._volume = 1;
      this.paused = paused;
      this.src = "local:" + name;
      this.srcObject = null;
      this.sources = 0;
      this.setRect(rect);
      videos.push(this);
    }
    setRect(r) { this.rect = { ...r, right: r.left + r.width, bottom: r.top + r.height }; }
    getBoundingClientRect() { return this.rect; }
    closest() { return this.hidden ? this : null; }
    checkVisibility() { return !this.hidden; }
    querySelector(sel) { return sel === "source" && this.sources > 0 ? {} : null; }
    get muted() { return this._muted; }
    set muted(m) {
      m = !!m;
      if (m === this._muted) { return; }
      this._muted = m;
      journal.push({ v: this.name, op: m ? "mute" : "unmute" });
      if (!m && !this.paused && !win.navigator.userActivation.hasBeenActive) {   // politique de lecture de Chromium
        this.paused = true;
        journal.push({ v: this.name, op: "policy-pause" });
        task(this, "pause");
      }
      task(this, "volumechange");
    }
    get volume() { return this._volume; }
    set volume(x) { journal.push({ v: this.name, op: "volume" }); this._volume = x; task(this, "volumechange"); }
    play() {
      journal.push({ v: this.name, op: "play" });
      if (!this._muted && !win.navigator.userActivation.hasBeenActive) {
        journal.push({ v: this.name, op: "play-refused" });
        const e = new Error("play() refusé sans activation");
        e.name = "NotAllowedError";
        return Promise.reject(e);
      }
      if (this.paused) { this.paused = false; task(this, "play"); }
      return Promise.resolve();
    }
    pause() { journal.push({ v: this.name, op: "pause" }); if (!this.paused) { this.paused = true; task(this, "pause"); } }
    load() { journal.push({ v: this.name, op: "load" }); task(this, "emptied"); }
    removeAttribute(a) { if (a === "src") { journal.push({ v: this.name, op: "unsrc" }); this.src = ""; } }
    // gestes et événements extérieurs (UI, contrôle natif, site)
    externalMute(m) { this.muted = m; }
    startPlaying() { this.paused = false; task(this, "play"); }
    stopPlaying() { this.paused = true; task(this, "pause"); }
  }

  return {
    win, doc, journal, Video,
    flush(ms = 0) {   // livre les tâches en file puis avance l'horloge en déclenchant les minuteries échues
      const end = now + ms;
      for (let guard = 0; guard < 10000; guard += 1) {
        if (queue.length) { queue.shift()(); continue; }
        timers.sort((a, b) => a.at - b.at || a.id - b.id);
        if (timers.length && timers[0].at <= end) { const t = timers.shift(); now = Math.max(now, t.at); t.fn(); continue; }
        break;
      }
      now = end;
    },
    gesture(type = "keyup") {   // geste réel : active le document (comme une touche de la télécommande)
      win.navigator.userActivation.hasBeenActive = true;
      win._fire({ type, isTrusted: true, target: win });
    },
    synthetic(type = "keyup") { win._fire({ type, isTrusted: false, target: win }); },
    setHidden(h) { doc.visibilityState = h ? "hidden" : "visible"; doc._fire({ type: "visibilitychange", target: doc }); },
    pagehide() { win._fire({ type: "pagehide", target: win, persisted: true }); },
    ops(filter) { return journal.filter((j) => !filter || filter(j)).map((j) => j.v + ":" + j.op); },
    forbidden() { return journal.filter((j) => j.op === "play" || j.op === "volume"); },
  };
}
