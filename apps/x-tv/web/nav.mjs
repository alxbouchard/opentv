// Pure D-pad navigation reducer. Keys: up, down, left, right, ok, back.
// Selection is a post id (identity), never a position on screen.
import { KINDS } from './model.mjs';

export function initialNav() {
  return Object.freeze({ view: 'feed', zone: 'post', postId: null, action: 0, ctrl: 0, exitChoice: 0, back: null, head: 0, menuChoice: 0 });
}

// Controls of a post, in → order, identical in the feed (action zone) and the detail.
// 'media' = play/pause of the post's own player, 'sound' = manual mute/unmute.
export function postCtrls(hasMedia) {
  return hasMedia ? ['media', 'sound', ...KINDS] : [...KINDS];
}
export const detailCtrls = postCtrls;

function ctrlEffect(what, postId) {
  if (what === 'media' || what === 'sound') return { type: what, postId };
  return { type: 'act', postId, kind: what };
}

// Re-anchor the selection after a feed (re)load, by identity.
export function syncNav(s, ids) {
  const kept = ids.includes(s.postId);
  const postId = kept ? s.postId : (ids[0] ?? null);
  const next = { ...s, postId };
  if (!kept) {
    if (s.view === 'detail') { next.view = 'feed'; next.ctrl = 0; }
    if (s.back === 'detail') next.back = 'feed';
    if (next.zone === 'action') next.zone = 'post';
    next.action = 0;
  }
  if (!ids.length) next.zone = 'refresh';
  else if (next.zone === 'refresh' && !kept) next.zone = 'post';
  return Object.freeze(next);
}

const out = (s, effect = null) => ({ s: Object.freeze(s), effect });

// ctx: { screen: 'ready'|'loading'|'error'|'empty', ids: string[], hasMedia(id), menu?: number }
// `menu` (optional, host account menu): number of choices. When > 0, a second header control
// (head = 1) sits right of « Actualiser » (and of « Réessayer » on a status screen); OK on it opens
// the menu modal. Choice 0 always closes the menu; OK on another choice emits {type:'menu', choice}.
// Reached with arrows and OK only (no Retour needed).
export function reduce(s, key, ctx) {
  const same = { s, effect: null };
  const menu = ctx.menu > 0 ? ctx.menu : 0;
  if (s.view === 'menu') {
    if (key === 'left') return out({ ...s, menuChoice: Math.max(0, s.menuChoice - 1) });
    if (key === 'right') return out({ ...s, menuChoice: Math.min(Math.max(0, menu - 1), s.menuChoice + 1) });
    if (key === 'back' || (key === 'ok' && s.menuChoice === 0)) return out({ ...s, view: s.back || 'feed', menuChoice: 0, back: null });
    if (key === 'ok') return out({ ...s, view: s.back || 'feed', menuChoice: 0, back: null }, { type: 'menu', choice: s.menuChoice });
    return same;
  }
  if (s.view === 'exit') {
    if (key === 'left') return out({ ...s, exitChoice: 0 });
    if (key === 'right') return out({ ...s, exitChoice: 1 });
    if (key === 'back' || (key === 'ok' && s.exitChoice === 0)) {
      return out({ ...s, view: s.back || 'feed', exitChoice: 0, back: null });
    }
    if (key === 'ok') return out({ ...s, view: s.back || 'feed', exitChoice: 0, back: null }, { type: 'exit' });
    return same;
  }
  const toExit = () => out({ ...s, view: 'exit', exitChoice: 0, back: s.view });
  const toMenu = () => out({ ...s, view: 'menu', menuChoice: 0, back: s.view });
  const head = menu ? s.head : 0;

  if (ctx.screen !== 'ready') {
    if (key === 'back') return toExit();
    if (ctx.screen === 'loading') return same;
    if (menu && key === 'right') return out({ ...s, head: 1 });
    if (menu && key === 'left') return out({ ...s, head: 0 });
    if (key === 'ok') return head ? toMenu() : out({ ...s }, { type: 'reload' });
    return same;
  }

  const ids = ctx.ids;
  const i = ids.indexOf(s.postId);

  if (s.view === 'detail') {
    const ctrls = detailCtrls(ctx.hasMedia(s.postId));
    const c = Math.min(s.ctrl, ctrls.length - 1);
    if (key === 'left') return c > 0 ? out({ ...s, ctrl: c - 1 }) : same;
    if (key === 'right') return c < ctrls.length - 1 ? out({ ...s, ctrl: c + 1 }) : same;
    if (key === 'back') return out({ ...s, view: 'feed', zone: 'post', ctrl: 0 }, { type: 'close', postId: s.postId });
    if (key === 'ok') return out({ ...s }, ctrlEffect(ctrls[c], s.postId));
    return same;
  }

  // feed
  if (s.zone === 'refresh') {
    if (key === 'down' && ids.length) return out({ ...s, zone: 'post', postId: i >= 0 ? s.postId : ids[0], head: 0 });
    if (menu && key === 'right') return out({ ...s, head: 1 });
    if (menu && key === 'left') return out({ ...s, head: 0 });
    if (key === 'ok') return head ? toMenu() : out({ ...s }, { type: 'reload' });
    if (key === 'back') return toExit();
    return same;
  }
  if (key === 'up') {
    if (i > 0) return out({ ...s, postId: ids[i - 1], zone: 'post', action: 0 });
    return out({ ...s, zone: 'refresh', action: 0, head: 0 });
  }
  if (key === 'down') {
    if (i >= 0 && i < ids.length - 1) return out({ ...s, postId: ids[i + 1], zone: 'post', action: 0 });
    return same;
  }
  if (s.zone === 'post') {
    if (key === 'left' && ctx.quickLike) return out({ ...s, zone: 'action', action: postCtrls(ctx.hasMedia(s.postId)).indexOf('like') });
    if (key === 'right') return out({ ...s, zone: 'action', action: 0 });
    if (key === 'ok') return out({ ...s, view: 'detail', ctrl: 0 }, { type: 'open', postId: s.postId });
    if (key === 'back') return toExit();
    return same;
  }
  // zone === 'action': the selected post's own controls (player, sound, J’aime, Signet)
  const ctrls = postCtrls(ctx.hasMedia(s.postId));
  const a = Math.min(s.action, ctrls.length - 1);
  if (key === 'left') return a > 0 ? out({ ...s, action: a - 1 }) : out({ ...s, zone: 'post', action: 0 });
  if (key === 'right') return a < ctrls.length - 1 ? out({ ...s, action: a + 1 }) : same;
  if (key === 'back') return out({ ...s, zone: 'post', action: 0 });
  if (key === 'ok') return out({ ...s }, ctrlEffect(ctrls[a], s.postId));
  return same;
}

// Maps a KeyboardEvent to a remote key. Samsung/Tizen Return = 10009, webOS = 461.
export function keyOf(e) {
  switch (e.key) {
    case 'ArrowUp': return 'up';
    case 'ArrowDown': return 'down';
    case 'ArrowLeft': return 'left';
    case 'ArrowRight': return 'right';
    case 'Enter': return 'ok';
    case 'Escape': case 'Backspace': case 'BrowserBack': case 'GoBack': return 'back';
    default: break;
  }
  if (e.keyCode === 10009 || e.keyCode === 461) return 'back';
  if (e.keyCode === 13) return 'ok';
  return null;
}