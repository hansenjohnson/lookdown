// Editable shortcuts (Settings › Shortcuts), kept on this computer (A.ui.keys: only the ones changed, by action, so an update
// that changes a default changes it here too unless it was set here). Keys pressed are translated before anything sees
// them: a key chosen for an action arrives as that action's own key, and an action's own key, once moved, does nothing
// (unless a project's behavior uses it). Behavior keys are the project's (Settings › Annotations), not these.
import { h, toast } from './util.js';

/** Each action that can be given another key: where it works (ctx), its own key, and what it does. */
export const ACTIONS = [
  { id: 'play', ctx: 'global', key: ' ', name: 'Play or pause' },
  { id: 'back', ctx: 'global', key: 'arrowleft', name: 'Back one step (with Shift, ten)' },
  { id: 'forward', ctx: 'global', key: 'arrowright', name: 'Forward one step (with Shift, ten)' },
  { id: 'frame_back', ctx: 'global', key: ',', name: 'Previous frame' },
  { id: 'frame_forward', ctx: 'global', key: '.', name: 'Next frame' },
  { id: 'layers', ctx: 'global', key: 'l', name: 'Show or hide the annotations on the video' },
  { id: 'view', ctx: 'global', key: 't', name: 'Switch between the RGB and thermal video' },
  { id: 'above', ctx: 'follow', key: 'a', name: 'Above water' },
  { id: 'below', ctx: 'follow', key: 'z', name: 'Below water' },
  { id: 'out', ctx: 'follow', key: 'v', name: 'Out of view' },
  { id: 'rostrum', ctx: 'follow', key: '1', name: 'Place the rostrum tip' },
  { id: 'blowholes', ctx: 'follow', key: '2', name: 'Place the blowholes' },
  { id: 'fluke_notch', ctx: 'follow', key: '3', name: 'Place the fluke notch' },
  { id: 'approximate', ctx: 'follow', key: '4', name: 'Place an approximate position' },
  { id: 'other_point', ctx: 'follow', key: '5', name: 'Place an other point' },
  { id: 'heading', ctx: 'follow', key: 'h', name: 'Draw the heading line' },
  { id: 'note', ctx: 'follow', key: 'n', name: 'Note for this step' },
  { id: 'to_step', ctx: 'follow', key: 'g', name: 'Back to this step’s frame' },
  { id: 'page_on', ctx: 'follow', key: ']', name: 'Page forward through the steps' },
  { id: 'page_back', ctx: 'follow', key: '[', name: 'Page back through the steps' },
  { id: 'new_body', ctx: 'measure', key: 'w', name: 'New body condition measurement' },
  { id: 'mirror', ctx: 'measure', key: 'm', name: 'Mirror the selected width (or all)' },
  { id: 'skip', ctx: 'measure', key: 'x', name: 'Skip the landmark, or the selected width' },
  { id: 'calibrate', ctx: 'calibration', key: 'c', name: 'Measure the calibration object chosen' },
  { id: 'mk_point', ctx: 'markup', key: '1', name: 'Markup tool: point' },
  { id: 'mk_path', ctx: 'markup', key: '2', name: 'Markup tool: path' },
  { id: 'mk_polygon', ctx: 'markup', key: '3', name: 'Markup tool: polygon' },
  { id: 'mk_frame', ctx: 'markup', key: '4', name: 'Markup tool: frame' },
  { id: 'mk_clip', ctx: 'markup', key: '5', name: 'Markup tool: clip' },
  { id: 'clip_start', ctx: 'clip', key: 'i', name: 'Start the clip at the frame on screen' },
  { id: 'clip_end', ctx: 'clip', key: 'o', name: 'End the clip at the frame on screen' },
];
export const CTX_NAMES = { global: 'Everywhere', follow: 'Annotate › Follow', measure: 'Annotate › Body Condition', calibration: 'Setup › Camera › Calibration',
  markup: 'Annotate › Markup', clip: 'Making a clip (Export, and Markup’s Clip tool)' };

/** A key as kept: one character in lower case, or the key's name (arrowleft, enter…). */
export const norm = k => (k.length === 1 ? k.toLowerCase() : k.toLowerCase());
/** A key as shown. */
export const shown = k => ({ ' ': 'Space', arrowleft: '←', arrowright: '→', arrowup: '↑', arrowdown: '↓', pagedown: 'Page Down', pageup: 'Page Up', enter: 'Enter',
  backspace: 'Backspace', delete: 'Delete', escape: 'Esc', tab: 'Tab', home: 'Home', end: 'End' }[k] || (k.length === 1 ? k.toUpperCase() : k));
const KEEP = new Set(['escape', 'enter', 'backspace', 'delete', 'tab', 'shift', 'control', 'alt', 'meta', 'capslock']);

export const keyOf = (A, id) => { const a = ACTIONS.find(x => x.id === id); return (A.ui.keys || {})[id] ?? a?.key; };
/** Where the keys pressed now work: everywhere, and the page's own. */
function contexts(A) {
  const p = A.page, out = ['global'];
  if (p === 'follow' || p === 'measure' || p === 'markup') out.push(p);
  if (p === 'camera') out.push('calibration');
  if (p === 'export' || (p === 'markup' && A.ann?.mk.draft?.shape === 'clip')) out.push('clip');
  return out;
}

/** The key event as the program's handlers should see it: the same, with another key, or null (an action's own key that
 *  was moved: nothing). Keys with Ctrl, ⌘ or Alt aren't translated. */
export function translate(A, e) {
  const mine = A.ui.keys || {};
  if (!Object.keys(mine).length || e.metaKey || e.ctrlKey || e.altKey) return e;
  const k = norm(e.key), ctx = contexts(A), active = ACTIONS.filter(a => ctx.includes(a.ctx));
  // the action given this key; a page's own comes before one that works everywhere
  const hit = active.filter(a => (mine[a.id] ?? a.key) === k).sort((a, b) => ctx.indexOf(b.ctx) - ctx.indexOf(a.ctx))[0];
  if (hit) return hit.key === k ? e : swap(e, hit.key);
  const moved = active.some(a => a.key === k && mine[a.id] != null && mine[a.id] !== k);
  const behavior = ctx.includes('follow') && (A.ann?.T?.follow?.behaviors || []).some(b => b.key === k);
  return moved && !behavior ? null : e;
}
function swap(e, key) {
  const k = key === ' ' ? ' ' : key.length === 1 ? key : { arrowleft: 'ArrowLeft', arrowright: 'ArrowRight' }[key] || key;
  return new Proxy(e, { get: (t, p) => p === 'key' ? k : typeof t[p] === 'function' ? t[p].bind(t) : t[p] });
}

/** Two actions given the same key where both work at once (the same place, or one everywhere), and keys a project's
 *  behaviors use in Follow: [{key, names}]. */
export function clashes(A) {
  const mine = A.ui.keys || {}, by = {};
  for (const a of ACTIONS) (by[mine[a.id] ?? a.key] ||= []).push(a);
  const out = [];
  for (const [k, list] of Object.entries(by)) {
    for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) {
      const a = list[i], b = list[j];
      if (a.ctx === b.ctx || a.ctx === 'global' || b.ctx === 'global') out.push({ key: k, names: [a.name, b.name] });
    }
  }
  for (const b of A.ann?.T?.follow?.behaviors || []) {
    const a = ACTIONS.find(x => (x.ctx === 'follow' || x.ctx === 'global') && (mine[x.id] ?? x.key) === b.key);
    if (b.key && a) out.push({ key: b.key, names: [a.name, `the behavior ${b.name} (this project)`] });
  }
  return out;
}

/** Settings › Shortcuts' editable part: each action, its key, Change… and Reset. */
export function keyEditor(A) {
  const mine = A.ui.keys ||= {}, bad = clashes(A);
  const save = () => { A.saveUI(); A.side(); };
  const change = (a, btn) => {
    btn.textContent = 'Press a key…'; btn.classList.add('on');
    const grab = e => {
      e.preventDefault(); e.stopPropagation(); document.removeEventListener('keydown', grab, true);
      const k = norm(e.key);
      if (k === 'escape') return A.side();
      if (KEEP.has(k) || e.metaKey || e.ctrlKey || e.altKey) { toast(`${shown(k)} can’t be a shortcut here.`); return A.side(); }
      if (k === a.key) delete mine[a.id]; else mine[a.id] = k;
      save();
      const c = clashes(A).find(x => x.key === k && x.names.includes(a.name));
      if (c) toast(`${shown(k)} is also ${c.names.find(n => n !== a.name)}: the one where you are wins (a page’s own over Everywhere).`, true);
    };
    document.addEventListener('keydown', grab, true);
  };
  return [
    h('div', { class: 'row' }, h('h3', { class: 'grow' }, 'Your shortcuts'),
      Object.keys(mine).length ? h('button', { class: 'link', onclick: () => { if (confirm('Put every shortcut back as it was?')) { A.ui.keys = {}; save(); } } }, 'Reset all') : null),
    h('p', { class: 'muted' }, 'Kept on this computer, for every project, and kept through updates. Click a key, then press the new one (Esc to leave it).'),
    bad.length ? h('div', { class: 'note' }, bad.map(c => h('p', {}, `${shown(c.key)}: ${c.names.join(' and ')}.`))) : null,
    ...Object.entries(CTX_NAMES).map(([ctx, title]) => [h('h4', {}, title),
      h('table', { class: 'keys editable' }, ACTIONS.filter(a => a.ctx === ctx).map(a => {
        const k = mine[a.id] ?? a.key, changed = mine[a.id] != null;
        return h('tr', {}, h('td', {}, h('button', { class: 'keybtn' + (changed ? ' changed' : ''), 'aria-label': `Key for ${a.name}`, title: 'Click, then press the new key', onclick: e => change(a, e.currentTarget) }, h('kbd', {}, shown(k)))),
          h('td', {}, a.name, changed ? h('span', { class: 'muted' }, ` (was ${shown(a.key)})`) : null),
          h('td', {}, changed ? h('button', { class: 'link', onclick: () => { delete mine[a.id]; save(); } }, 'Reset') : null));
      }))])];
}
