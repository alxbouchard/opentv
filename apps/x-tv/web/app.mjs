// OpenTV X living-room client: remote-only UI over an injected data source.
// createApp({ root, data, mode, onExit, mediaOrigins, menu? }) -> { ready, state, back, destroy }
//   data:  { feed(): Promise<{posts, capabilities?}>, setAction(postId, kind, desired): Promise<Reply> }
//   menu (optional, host-provided, e.g. the account host): { label, title, choices: [{id, label, danger?}], onChoose(id) }
//     A second header control (→ from « Actualiser », or from « Réessayer » on a status screen) opens a modal
//     with these choices, arrows + OK only. choices[0] closes the modal (no callback); any other choice calls
//     onChoose(id) once (the host decides: disconnect, leave…). Without `menu` nothing changes.
// Media: the shipped controller of ./media.mjs (createMediaController) is imported directly,
// with no fallback. Each allowed video is ONE real <video> element living in its post card
// in the feed; opening the post moves that same element into the detail (it keeps playing)
// and Retour moves it back. The UI declares every player (register), the selected post
// (select), modals (setBlocked), the manual sound control (toggleSound) and the exit
// (exit({handoff:true})). The controller runs with playOnSelect: a real ↑/↓ that selects a
// video post pauses the previous one and starts this one with sound (one play() per
// selection change, never on a re-render or a focus change). OK on ▶ pauses/resumes by hand.
import { KINDS, FIELD, normalizeFeed, planAction, applyReply, actionLabel, outcomeText, feedErrorText, FeedError, capabilitiesOf } from './model.mjs';
import { initialNav, syncNav, reduce, postCtrls, keyOf } from './nav.mjs';
import { createMediaController } from './media.mjs';

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

const HELP = {
  refresh: 'OK Actualiser le fil · ↓ Publications · Retour Quitter',
  detail: '← → Choisir · Retour Revenir au fil',
  exit: '← → Choisir · OK Valider · Retour Rester',
  menu: '← → Choisir · OK Valider · Retour Revenir au fil',
  status: 'OK Réessayer · Retour Quitter',
  loading: 'Chargement… · Retour Quitter',
};
const CTRL_NAMES = { media: 'Vidéo', sound: 'Son', like: 'J’aime', bookmark: 'Signet' };
const VIDEO_EVENTS = ['play', 'playing', 'pause', 'ended', 'error', 'loadedmetadata', 'volumechange', 'emptied'];

export function createApp({ root, data, mode, onExit = () => {}, mediaOrigins = [], origin = location.origin, menu = null }) {
  if (!data || typeof data.feed !== 'function' || typeof data.setAction !== 'function') throw new TypeError('data source');
  if (menu !== null && (!menu || typeof menu.onChoose !== 'function' || !Array.isArray(menu.choices) || menu.choices.length < 2)) throw new TypeError('menu');
  const menuSize = menu ? menu.choices.length : 0;
  if (mode !== 'demo' && mode !== 'compte') throw new TypeError('mode');
  if (typeof createMediaController !== 'function') throw new TypeError('media controller');

  let posts = [];
  const byId = new Map();
  const acts = new Map(); // postId -> { like: st, bookmark: st }, st = {value, pending, outcome}
  let caps = capabilitiesOf(undefined, mode);
  let nav = initialNav();
  let screen = { kind: 'loading', message: '' };
  let loadSeq = 0;
  let okHeld = false;
  let detailFor = null;
  let detailSlot = null;
  let lastExit = null;
  let closed = false; // after « Quitter X »: no player is ever created again in this page
  const cards = new Map();
  const vids = new Map(); // postId -> { el: HTMLVideoElement|null, url, off }

  // ---- media controller (one per app life; a new one after an exit handoff)
  let renderQueued = false;
  function queueRender() {
    if (renderQueued) return;
    renderQueued = true;
    queueMicrotask(() => { renderQueued = false; render(); });
  }
  const newController = () => createMediaController({ window, document, onChange: queueRender, playOnSelect: true });
  const media = newController();
  let mSel; // last selection given to the controller (undefined = never)
  let mBlocked = false;

  // ---- static shell
  root.textContent = '';
  const app = el('div', 'otx');
  app.dataset.mode = mode;
  const header = el('header', 'otx-head');
  const title = el('h1', 'otx-title', 'X');
  const badge = el('span', 'otx-badge', mode === 'demo' ? 'DÉMO · publications fictives, rien n’est envoyé' : 'Compte');
  badge.dataset.badge = mode;
  const refresh = el('div', 'otx-refresh', '⟳ Actualiser le fil');
  refresh.setAttribute('role', 'button');
  refresh.tabIndex = -1;
  const headMenu = el('div', 'otx-refresh otx-head-menu', menu ? String(menu.label || 'Compte') : '');
  headMenu.setAttribute('role', 'button');
  headMenu.tabIndex = -1;
  headMenu.dataset.choice = 'menu';
  header.append(title, badge, refresh);
  if (menu) header.append(headMenu);
  const feedBox = el('main', 'otx-feed');
  const lane = el('div', 'otx-lane');
  feedBox.append(lane);
  const status = el('section', 'otx-status');
  status.setAttribute('role', 'status');
  status.tabIndex = -1;
  const statusMsg = el('p', 'otx-status-msg');
  const statusBtn = el('div', 'otx-btn otx-retry', 'Réessayer');
  statusBtn.setAttribute('role', 'button');
  statusBtn.tabIndex = -1;
  const statusMenu = el('div', 'otx-btn otx-status-menu', menu ? String(menu.label || 'Compte') : '');
  statusMenu.setAttribute('role', 'button');
  statusMenu.tabIndex = -1;
  statusMenu.dataset.choice = 'menu';
  const statusRow = el('div', 'otx-row');
  statusRow.append(statusBtn);
  if (menu) statusRow.append(statusMenu);
  status.append(statusMsg, statusRow);
  const detail = el('section', 'otx-detail');
  detail.setAttribute('role', 'dialog');
  detail.setAttribute('aria-label', 'Publication');
  const exit = el('section', 'otx-exit');
  exit.setAttribute('role', 'alertdialog');
  const exitQ = el('p', 'otx-exit-q', 'Quitter X et revenir à OpenTV ?');
  const exitRow = el('div', 'otx-row');
  const stay = el('div', 'otx-btn', 'Rester');
  const leave = el('div', 'otx-btn otx-danger', 'Quitter X');
  for (const b of [stay, leave]) { b.setAttribute('role', 'button'); b.tabIndex = -1; }
  stay.dataset.choice = 'stay';
  leave.dataset.choice = 'leave';
  exitRow.append(stay, leave);
  exit.append(exitQ, exitRow);
  const menuBox = el('section', 'otx-menu');
  menuBox.setAttribute('role', 'dialog');
  const menuBtns = [];
  if (menu) {
    const q = el('p', 'otx-menu-q', String(menu.title || menu.label || 'Compte'));
    const row = el('div', 'otx-row');
    for (const c of menu.choices) {
      const b = el('div', c.danger ? 'otx-btn otx-danger' : 'otx-btn', String(c.label));
      b.setAttribute('role', 'button');
      b.tabIndex = -1;
      b.dataset.choice = String(c.id);
      menuBtns.push(b);
      row.append(b);
    }
    menuBox.append(q, row);
  }
  menuBox.hidden = true;
  const help = el('footer', 'otx-help');
  app.append(header, feedBox, status, detail, exit, menuBox, help);
  root.append(app);

  // ---- state helpers
  function actState(id) {
    let a = acts.get(id);
    if (!a) { a = {}; for (const k of KINDS) a[k] = { value: null, pending: false, outcome: '' }; acts.set(id, a); }
    return a;
  }

  // A post "has media" for navigation when it carries an allowed video URL.
  function hasMedia(id) {
    const p = byId.get(id);
    return !!(p && p.media && p.media.url);
  }

  // ---- players: one real <video> per allowed post, created once and kept by identity
  function makePlayer(p) {
    if (closed) return { el: null, url: p.media.url, off: () => {}, closed: true };
    const v = document.createElement('video');
    if (!v.canPlayType(p.media.type)) return { el: null, url: p.media.url, off: () => {} };
    v.className = 'otx-video';
    v.preload = 'metadata';
    v.playsInline = true;
    v.controls = false;
    v.autoplay = false; // no HTML autoplay: the controller starts the SELECTED post's video only
    v.defaultMuted = true;
    v.muted = true; // sound comes from the controller (selection) or the Son control
    v.dataset.postId = p.id;
    for (const ev of VIDEO_EVENTS) v.addEventListener(ev, queueRender);
    v.src = p.media.url;
    const off = media.register(p.id, v, 'own');
    return { el: v, url: p.media.url, off };
  }

  function dropPlayer(id) {
    const rec = vids.get(id);
    vids.delete(id);
    if (!rec) return;
    try { rec.off(); } catch { /* controller already gone */ }
    const v = rec.el;
    if (!v) return;
    v.muted = true;
    v.pause();
    v.removeAttribute('src');
    v.load();
    v.remove();
  }

  function mediaBoxOf(id) {
    const art = cards.get(id);
    return art ? art.querySelector('.otx-media-box') : null;
  }

  // ---- feed loading
  async function load() {
    const seq = ++loadSeq;
    screen = { kind: 'loading', message: 'Chargement du fil…' };
    render();
    let list;
    let capsRaw;
    try {
      const got = await data.feed();
      const raw = Array.isArray(got) ? got : got && got.posts;
      capsRaw = Array.isArray(got) ? undefined : got && got.capabilities;
      list = normalizeFeed(raw, { origin, mediaOrigins });
    } catch (e) {
      if (seq !== loadSeq) return;
      // Never substitute other content: the account feed is shown or nothing is.
      posts = []; byId.clear();
      closeDetail();
      buildCards(); // drops every player
      screen = { kind: 'error', message: feedErrorText(e instanceof FeedError ? e : new FeedError('network')) };
      nav = syncNav(nav, []);
      render();
      return;
    }
    if (seq !== loadSeq) return;
    caps = capabilitiesOf(capsRaw, mode);
    posts = list;
    byId.clear();
    for (const p of posts) byId.set(p.id, p);
    for (const id of [...acts.keys()]) {
      const a = acts.get(id);
      if (!byId.has(id) && !KINDS.some((k) => a[k].pending)) acts.delete(id);
    }
    for (const p of posts) {
      const a = actState(p.id);
      for (const k of KINDS) {
        if (a[k].pending) continue; // the in-flight reply decides
        a[k].value = p[FIELD[k]];
        a[k].outcome = '';
      }
    }
    const before = nav;
    nav = syncNav(nav, posts.map((p) => p.id));
    if (before.view === 'detail' && nav.view !== 'detail') closeDetail();
    screen = posts.length ? { kind: 'ready', message: '' } : { kind: 'empty', message: 'Aucune publication dans le fil.' };
    buildCards();
    render();
  }

  // ---- actions (identity frozen at the keypress: postId + kind travel with the effect)
  async function act(postId, kind) {
    if (!byId.has(postId)) return;
    const st = actState(postId)[kind];
    const plan = planAction(st, kind, caps[kind]);
    if (!plan.go) {
      if (plan.reason === 'unknown') { st.outcome = 'blocked'; render(); }
      else if (plan.reason === 'off') { st.outcome = 'off'; render(); }
      return;
    }
    st.pending = true;
    st.outcome = 'pending';
    render();
    let reply;
    try { reply = await data.setAction(postId, kind, plan.desired); } catch { reply = { status: 'unknown' }; }
    const r = applyReply(st.value, reply);
    st.value = r.value;
    st.outcome = r.outcome;
    st.pending = false;
    render();
  }

  // ---- player controls (explicit OK only)
  function togglePlay(postId) {
    const rec = vids.get(postId);
    const v = rec && rec.el;
    if (!v || v.error) return;
    if (v.paused) {
      const pr = v.play();
      if (pr && typeof pr.catch === 'function') pr.catch(() => queueRender());
    } else v.pause();
  }

  function toggleSound(postId) {
    if (mSel !== postId) return; // the controller acts on its selection only
    media.toggleSound();
  }

  // ---- detail: the post's own player is MOVED here (same element, keeps playing)
  function openDetail(postId) {
    closeDetail();
    detailFor = postId;
    const p = byId.get(postId);
    detail.textContent = '';
    const body = el('div', 'otx-detail-body');
    const text = el('div', 'otx-detail-text');
    text.append(el('div', 'otx-author', p.author), el('p', 'otx-text', p.text));
    if (p.quote) text.append(quoteNode(p.quote));
    body.append(text);
    if (p.media) {
      const slot = el('div', 'otx-media-slot');
      const rec = vids.get(postId);
      if (p.media.refused) slot.append(el('p', 'otx-media-msg', 'Média non pris en charge.'));
      else if (rec && rec.el) slot.append(rec.el); // synchronous move: no pause
      else slot.append(el('p', 'otx-media-msg', 'Vidéo illisible sur cette TV.'));
      detailSlot = slot;
      body.append(slot);
    }
    const row = el('div', 'otx-row otx-detail-ctrls');
    for (const c of postCtrls(hasMedia(postId))) row.append(ctrlButton(c, 'otx-ctrl'));
    const note = el('p', 'otx-note');
    note.setAttribute('aria-live', 'polite');
    detail.append(body, row, note);
  }

  function closeDetail() {
    const id = detailFor;
    const rec = id != null ? vids.get(id) : null;
    if (rec && rec.el && detailSlot && rec.el.parentNode === detailSlot) {
      const box = mediaBoxOf(id);
      if (box) box.prepend(rec.el); // back into its card, same element, same playback
      else dropPlayer(id);
    }
    detailFor = null;
    detailSlot = null;
    detail.textContent = '';
  }

  // ---- rendering
  function quoteNode(q) {
    const b = el('blockquote', 'otx-quote');
    b.inert = true;
    b.setAttribute('aria-disabled', 'true');
    b.append(el('span', 'otx-quote-tag', 'Citation · lecture seule'), el('div', 'otx-author', q.author), el('p', 'otx-text', q.text));
    return b;
  }

  function ctrlButton(c, cls) {
    const b = el('div', `otx-btn ${cls}`);
    b.setAttribute('role', 'button');
    b.tabIndex = -1;
    b.dataset.ctrl = c;
    if (KINDS.includes(c)) b.dataset.kind = c;
    return b;
  }

  // Cards are rebuilt on each load, players are not: an existing element for the same
  // post and URL is re-parented in the same task, so a playing video keeps playing.
  function buildCards() {
    const fresh = [];
    const keep = new Set();
    cards.clear();
    for (const p of posts) {
      const art = el('article', 'otx-post');
      art.tabIndex = -1;
      art.dataset.postId = p.id;
      art.append(el('div', 'otx-author', p.author), el('p', 'otx-text', p.text));
      if (p.quote) art.append(quoteNode(p.quote));
      if (p.media) {
        const box = el('div', 'otx-media-box');
        if (p.media.refused) {
          box.classList.add('is-refused');
          box.append(el('p', 'otx-media-msg', 'Média non pris en charge'));
        } else {
          let rec = vids.get(p.id);
          if (rec && rec.url !== p.media.url) { dropPlayer(p.id); rec = null; }
          if (!rec) { rec = makePlayer(p); vids.set(p.id, rec); }
          keep.add(p.id);
          if (!rec.el) box.append(el('p', 'otx-media-msg', rec.closed ? 'Lecture arrêtée (X quitté)' : 'Vidéo illisible sur cette TV'));
          else if (!(detailSlot && rec.el.parentNode === detailSlot)) box.append(rec.el);
          box.append(el('div', 'otx-media-state'));
        }
        art.append(box);
      }
      const row = el('div', 'otx-row otx-actions');
      for (const c of postCtrls(hasMedia(p.id))) row.append(ctrlButton(c, 'otx-act'));
      const note = el('p', 'otx-note');
      note.setAttribute('aria-live', 'polite');
      art.append(row, note);
      fresh.push(art);
      cards.set(p.id, art);
    }
    for (const id of [...vids.keys()]) if (!keep.has(id)) dropPlayer(id);
    lane.replaceChildren(...fresh);
  }

  function playerLabel(id) {
    const v = vids.get(id) && vids.get(id).el;
    if (!v || v.error) return { icon: '!', label: 'Vidéo illisible', next: 'Vidéo illisible sur cette TV', state: 'error' };
    if (!v.paused) return { icon: '❚❚', label: 'Pause', next: 'OK met la vidéo en pause', state: 'playing' };
    const st = media.state();
    if (st.selected === id && st.why === 'play-refused') {
      return { icon: '▶', label: 'Lecture refusée', next: 'Lecture refusée par le navigateur : une touche la relance', state: 'refused' };
    }
    const started = v.currentTime > 0;
    return { icon: '▶', label: started ? 'Reprendre' : 'Lire la vidéo', next: 'OK lance la vidéo', state: started ? 'paused' : 'ready' };
  }

  function soundLabel(id) {
    const v = vids.get(id) && vids.get(id).el;
    if (!v) return { icon: '×', label: 'Son indisponible', next: 'Pas de son pour cette vidéo', state: 'error' };
    const st = media.state();
    if (!v.muted) return { icon: '♪', label: 'Son activé', next: 'OK coupe le son de cette vidéo', state: 'on' };
    if (st.override && st.selected === id) return { icon: '×', label: 'Son coupé', next: 'OK remet le son de cette vidéo', state: 'off' };
    return { icon: '×', label: 'Son coupé', next: v.paused ? 'Le son suit la vidéo sélectionnée' : 'OK active le son de cette vidéo', state: 'off' };
  }

  function paintCtrl(b, id) {
    const c = b.dataset.ctrl;
    if (c === 'media' || c === 'sound') {
      const l = c === 'media' ? playerLabel(id) : soundLabel(id);
      b.textContent = '';
      b.append(el('span', 'otx-icon', l.icon), el('span', 'otx-label', l.label));
      b.dataset.state = l.state;
      b.dataset.next = l.next;
      return;
    }
    const st = actState(id)[c];
    const cap = caps[c];
    const l = actionLabel(c, st, cap);
    b.textContent = '';
    b.append(el('span', 'otx-icon', l.icon), el('span', 'otx-label', l.label));
    b.dataset.state = cap !== 'on' ? 'disabled' : st.pending ? 'pending' : st.value === true ? 'on' : st.value === false ? 'off' : 'unknown';
    b.setAttribute('aria-disabled', cap !== 'on' ? 'true' : 'false');
    b.setAttribute('aria-pressed', st.value === true ? 'true' : st.value === false ? 'false' : 'mixed');
    b.setAttribute('aria-busy', st.pending ? 'true' : 'false');
    b.dataset.next = l.next;
  }

  function noteFor(id) {
    const a = acts.get(id);
    if (!a) return '';
    return KINDS.map((k) => outcomeText(k, a[k])).filter(Boolean).join(' ');
  }

  // Help lists only what → actually offers; a closed action is not advertised.
  function postHelp(id) {
    const open = postCtrls(hasMedia(id)).filter((c) => !KINDS.includes(c) || caps[c] === 'on').map((c) => CTRL_NAMES[c]);
    return `↑ ↓ Publications · ${open.length ? `→ ${open.join(', ')} · ` : ''}OK Ouvrir · Retour Quitter`;
  }

  // Tell the controller what is selected/blocked, after layout (rects are read synchronously).
  // The refresh zone deselects (sound off); the exit question blocks (sound off) but keeps
  // the selection so « Rester » gives the sound back without another key.
  function syncMedia() {
    const modal = nav.view === 'exit' || nav.view === 'menu';
    const onRefresh = nav.zone === 'refresh' && (nav.view === 'feed' || (modal && nav.back === 'feed'));
    const sel = screen.kind === 'ready' && !onRefresh ? nav.postId : null;
    const blocked = modal;
    if (blocked !== mBlocked) { mBlocked = blocked; media.setBlocked(blocked); }
    if (sel !== mSel) { mSel = sel; media.select(sel); } else media.refresh();
  }

  let focusTarget = null;
  function render() {
    const ready = screen.kind === 'ready';
    app.dataset.screen = screen.kind;
    app.dataset.view = nav.view;
    status.hidden = ready;
    statusMsg.textContent = screen.message;
    statusBtn.hidden = screen.kind === 'loading';
    feedBox.hidden = !ready;
    refresh.hidden = !ready;
    headMenu.hidden = !ready || !menu;
    menuBox.hidden = nav.view !== 'menu';
    detail.hidden = !(ready && (nav.view === 'detail' || (nav.view === 'exit' && nav.back === 'detail')));
    exit.hidden = nav.view !== 'exit';

    if (ready && nav.view === 'detail' && detailFor !== nav.postId) openDetail(nav.postId);

    for (const [id, art] of cards) {
      const sel = id === nav.postId;
      art.classList.toggle('is-selected', sel);
      art.setAttribute('aria-current', sel ? 'true' : 'false');
      const ctrls = postCtrls(hasMedia(id));
      const focusCtrl = sel && nav.view === 'feed' && nav.zone === 'action' ? ctrls[Math.min(nav.action, ctrls.length - 1)] : null;
      for (const b of art.querySelectorAll('.otx-act')) {
        paintCtrl(b, id);
        b.classList.toggle('is-focus', b.dataset.ctrl === focusCtrl);
      }
      const ms = art.querySelector('.otx-media-state');
      if (ms) {
        const pl = playerLabel(id);
        const so = soundLabel(id);
        ms.textContent = pl.state === 'refused' ? '! Lecture refusée · une touche la relance'
          : `${pl.state === 'playing' ? '▶ Lecture' : pl.state === 'error' ? '! Illisible' : '❚❚ En pause'} · ${so.state === 'on' ? '♪ Son' : '× Muet'}`;
        ms.dataset.play = pl.state;
        ms.dataset.sound = so.state;
      }
      art.querySelector('.otx-note').textContent = noteFor(id);
    }

    if (!detail.hidden && detailFor) {
      const ctrls = detail.querySelectorAll('.otx-ctrl');
      ctrls.forEach((b, i) => {
        paintCtrl(b, detailFor);
        b.classList.toggle('is-focus', nav.view === 'detail' && i === Math.min(nav.ctrl, ctrls.length - 1));
      });
      const n = detail.querySelector('.otx-note');
      if (n) n.textContent = noteFor(detailFor);
    }

    const headSel = menu ? nav.head : 0;
    refresh.classList.toggle('is-focus', nav.view === 'feed' && nav.zone === 'refresh' && !headSel);
    headMenu.classList.toggle('is-focus', nav.view === 'feed' && nav.zone === 'refresh' && !!headSel);
    statusBtn.classList.toggle('is-focus', !ready && screen.kind !== 'loading' && nav.view === 'feed' && !headSel);
    statusMenu.classList.toggle('is-focus', !ready && screen.kind !== 'loading' && nav.view === 'feed' && !!headSel);
    statusMenu.hidden = !menu || screen.kind === 'loading';
    menuBtns.forEach((b, i) => b.classList.toggle('is-focus', nav.view === 'menu' && nav.menuChoice === i));
    stay.classList.toggle('is-focus', nav.view === 'exit' && nav.exitChoice === 0);
    leave.classList.toggle('is-focus', nav.view === 'exit' && nav.exitChoice === 1);

    // focus + help text
    let target = null;
    let hint = '';
    if (nav.view === 'exit') { target = nav.exitChoice ? leave : stay; hint = HELP.exit; }
    else if (nav.view === 'menu') { target = menuBtns[nav.menuChoice] || null; hint = HELP.menu; }
    else if (!ready) {
      target = screen.kind === 'loading' ? status : (headSel ? statusMenu : statusBtn);
      hint = screen.kind === 'loading' ? HELP.loading
        : menu ? `OK ${headSel ? menu.label || 'Compte' : 'Réessayer'} · ← → Choisir · Retour Quitter` : HELP.status;
    } else if (nav.view === 'detail') {
      target = detail.querySelector('.otx-ctrl.is-focus');
      hint = target ? `${target.dataset.next} · ${HELP.detail}` : HELP.detail;
    } else if (nav.zone === 'refresh') {
      target = headSel ? headMenu : refresh;
      hint = !menu ? HELP.refresh : headSel ? `OK ${menu.label || 'Compte'} · ← Actualiser · ↓ Publications · Retour Quitter`
        : `OK Actualiser le fil · → ${menu.label || 'Compte'} · ↓ Publications · Retour Quitter`;
    }
    else {
      const art = cards.get(nav.postId);
      if (nav.zone === 'action' && art) {
        target = art.querySelector('.otx-act.is-focus');
        hint = `${target ? target.dataset.next : ''} · ← Publication · Retour Publication`;
      } else { target = art; hint = postHelp(nav.postId); }
    }
    help.textContent = hint;
    if (target) {
      if (document.activeElement !== target) target.focus({ preventScroll: true });
    }
    focusTarget = target;
    placeLane();
    syncMedia();
  }

  function placeLane() {
    const art = cards.get(nav.postId);
    if (!art || feedBox.hidden) return;
    const y = Math.max(0, art.offsetTop - 24);
    lane.style.transform = `translateY(${-y}px)`;
  }

  // ---- exit: hand the audio device back (Regarder). No player is created afterwards, even
  // if the host keeps this page (no new <video>, no media request after « Quitter X »).
  function handoffExit() {
    closeDetail();
    closed = true;
    lastExit = media.exit({ handoff: true });
    for (const rec of vids.values()) if (rec.el) rec.el.remove();
    vids.clear();
    buildCards(); // cards without players
  }

  // ---- input: trusted keys only, one OK per physical press (hold = one)
  function run(effect) {
    if (!effect) return;
    switch (effect.type) {
      case 'reload': load(); break;
      case 'open': break; // render() mounts the detail
      case 'close': closeDetail(); break;
      case 'act': act(effect.postId, effect.kind); break;
      case 'media': togglePlay(effect.postId); break;
      case 'sound': toggleSound(effect.postId); break;
      case 'exit': handoffExit(); onExit(); break;
      case 'menu': { // host choice (choice 0 never gets here): called once, after this key's render
        const c = menu && menu.choices[effect.choice];
        if (c) queueMicrotask(() => menu.onChoose(String(c.id)));
        break;
      }
      default: break;
    }
  }

  function onKeyDown(e) {
    const k = keyOf(e);
    if (!k) return;
    e.preventDefault();
    e.stopPropagation();
    if (!e.isTrusted) return;
    if (k === 'ok') {
      if (e.repeat || okHeld) return;
      okHeld = true;
    } else if (k === 'back' && e.repeat) return;
    const ctx = { screen: screen.kind, ids: posts.map((p) => p.id), hasMedia, menu: menuSize };
    const r = reduce(nav, k, ctx);
    nav = r.s;
    run(r.effect);
    render();
  }
  function onKeyUp(e) {
    if (keyOf(e) === 'ok') okHeld = false;
    if (keyOf(e)) { e.preventDefault(); e.stopPropagation(); }
  }
  function onBlur() { okHeld = false; }
  // No pointer path to an action: TV remote only.
  function onClick(e) { if (app.contains(e.target)) { e.preventDefault(); e.stopPropagation(); } }

  document.addEventListener('keydown', onKeyDown, true);
  document.addEventListener('keyup', onKeyUp, true);
  window.addEventListener('blur', onBlur);
  document.addEventListener('click', onClick, true);
  window.addEventListener('resize', placeLane);

  render();
  const ready = load();

  return {
    ready,
    get state() {
      return {
        nav, screen: screen.kind, caps, media: media.state(), lastExit,
        focus: focusTarget && (focusTarget.dataset.kind || focusTarget.dataset.ctrl || focusTarget.dataset.choice || focusTarget.className),
      };
    },
    // Return relayed by the host (OpenTV Pi /x-account/ remote.mjs: physical Samsung Return, never a DOM key): the
    // same reducer step as a trusted 'back' key. Return only, never OK or an arrow, so never an account action, a
    // play or a reload; nothing after « Quitter X ».
    back() {
      if (closed) return false;
      const r = reduce(nav, 'back', { screen: screen.kind, ids: posts.map((p) => p.id), hasMedia, menu: menuSize });
      nav = r.s;
      if (r.effect && r.effect.type === 'close') run(r.effect);
      render();
      return true;
    },
    destroy() {
      document.removeEventListener('keydown', onKeyDown, true);
      document.removeEventListener('keyup', onKeyUp, true);
      window.removeEventListener('blur', onBlur);
      document.removeEventListener('click', onClick, true);
      window.removeEventListener('resize', placeLane);
      closeDetail();
      media.exit({ handoff: true });
      for (const rec of vids.values()) if (rec.el) rec.el.remove();
      vids.clear();
      root.textContent = '';
    },
  };
}
