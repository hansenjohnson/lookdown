// Puts the page together and keeps its parts, and the program's other windows, in step.
import { $, h, api, open as want, busy, toast, clock, day, num, zone, toSurface, MOD, MAC, fmt, setUnits } from './util.js';
import { Viewer } from './viewer.js';
import { Timeline } from './timeline.js';
import { MapView } from './mapview.js';
import { Map3D, loadThree } from './map3d.js';
import { logPose } from './util.js';
import { projectTab, savedTab } from './project.js';
import { flightTab, syncTab, cameraTab, generalTab, shortcutsTab, aboutTab, exportTab } from './side.js';
import { Annotate, LAYERS, DEFAULT_LAYERS } from './annotate.js';
import { Layout, PANES, DEFAULT_UI, geom } from './layout.js';
import { setCut, clipKey } from './clipexport.js';
import { vesselFeeds } from './vesselview.js';
import { guideTab } from './guide.js';

// The Tools pane's tabs. Setup and Settings have tabs of their own; each page has a name of its own (A.page).
const TABS = {
  project: { name: 'Project', pages: { project: ['Current', projectTab], saved: ['Saved', savedTab] } },
  setup: { name: 'Setup', pages: { flight: ['Flight', flightTab], sync: ['Sync', syncTab], camera: ['Camera', cameraTab] } },
  annotate: { name: 'Annotate', pages: { follow: ['Follow', A => A.ann.fol.tab()], measure: ['Body Condition', A => A.ann.meas.tab()], calibration: ['Calibration', A => A.ann.meas.calTab()] } },
  metrics: { name: 'Metrics', pages: { metrics: ['Metrics', A => A.ann.metricsTab()] } },
  export: { name: 'Export', pages: { export: ['Export', exportTab] } },
  settings: { name: 'Settings', pages: { general: ['General', generalTab], shortcuts: ['Shortcuts', shortcutsTab], definitions: ['Annotations', A => A.ann.definitionsTab()], guide: ['Guide', guideTab], about: ['About', aboutTab] } },
};
const PAGE_TAB = Object.fromEntries(Object.entries(TABS).flatMap(([t, x]) => Object.keys(x.pages).map(p => [p, t])));
const NEED_FLIGHT = new Set(['flight', 'sync', 'camera', 'follow', 'measure', 'calibration', 'metrics', 'export']);
const only = new URLSearchParams(location.search).get('panel');
const A = window.__app = { fid: null, cid: null, cursor: null, series: null, only: only in PANES ? only : null, ui: structuredClone(DEFAULT_UI) };
// the program's state; with it come notices about files that had to be recovered, each shown once until dismissed
const seenNotices = new Set();
let state = null;
Object.defineProperty(A, 'state', { get: () => state, set: st => {
  state = st;
  for (const m of st?.notices || []) if (!seenNotices.has(m)) { seenNotices.add(m); toast(m, true, true); }
} });
Object.defineProperties(A, {
  flight: { get: () => A.state?.project?.flights.find(f => f.id === A.fid) || null },
  clip: { get: () => A.flight?.clips.find(c => c.id === A.cid) || null },
  /** The video shown of the clip: the clip itself, or the thermal video filmed with it (when it has one and Thermal is chosen). */
  vclip: { get: () => { const c = A.clip; return c?.thermal && A.ui.view === 'thermal' ? thermalOf(c) : c; } },
  vid: { get: () => A.vclip?.id ?? null },
  tab: { get: () => A.ui.tab in TABS ? A.ui.tab : PAGE_TAB[A.ui.tab] || 'project' },
  /** The page shown: a tab's own page, or the one chosen within Setup or Settings. */
  page: { get: () => { const t = A.tab, ps = TABS[t].pages, p = (A.ui.pages || {})[t]; return p in ps ? p : PAGE_TAB[A.ui.tab] === t && A.ui.tab in ps ? A.ui.tab : Object.keys(ps)[0]; } },
});
A.utc0 = c => A.flight?.resolved.sync.clips[c.id]?.utc0 ?? null;
// a clip's thermal video, as a clip of its own (its id, file and size; the clip's clock), made once for each state
const views = new WeakMap();
function thermalOf(c) {
  if (!views.has(c.thermal)) views.set(c.thermal, { ...c, ...c.thermal, sensor: 'thermal', view_of: c.id, proxy: null });
  return views.get(c.thermal);
}
/** The clip a video belongs to: its own id, or the clip's for a thermal video. */
const pid = c => c?.view_of || c?.id;
A.pid = pid;
/** The video of clip c shown now: its own, or its thermal video when Thermal is chosen. */
A.shownOf = c => c?.thermal && A.ui.view === 'thermal' ? thermalOf(c) : c;
A.layout = new Layout(A);

// ------------------------------------------------------------------ this computer's view settings
function takeUI(ui) {
  const d = structuredClone(DEFAULT_UI), u = ui || {};
  A.ui = { ...d, ...u, sizes: { ...d.sizes, ...(u.sizes || {}) }, min: { ...(u.min || {}) }, feeds: { ...(u.feeds || {}) }, popGeom: { ...(u.popGeom || {}) }, pages: { ...(u.pages || {}) } };
}
let saving = null;
/** Keep the view settings: the main window saves them; a pane in its own window hands its changes to the main one. */
A.saveUI = () => {
  if (A.only) return A.sync.send('ui-set', { ui: pick(A.ui, SHARED) });
  clearTimeout(saving);
  saving = setTimeout(() => api('settings', { ui: A.ui }, 'PUT').catch(e => toast(e.message, true)), 400);
  A.sync.send('ui', { ui: A.ui });
};
const SHARED = ['feeds', 'trail_s', 'step_s', 'map_base', 'readout', 'follow', 'autofit', 'units'];
const pick = (o, keys) => Object.fromEntries(keys.filter(k => k in o).map(k => [k, o[k]]));
function uiChanged() {
  setUnits(A.ui.units, A.flight?.tz_h);
  if (A.ann) { A.ann.renderTable(); A.annChanged?.(); if (A.page === 'metrics') A.ann.renderMetrics(); }
  if (A.viewer?.clip) onTime(A.viewer);
  A.map?.base(A.ui.map_base); followShown(); A.timeline?.draw(); A.viewer?.draw(); readoutShown();
  if (A.tab === 'settings') side();
  A.layout.autoFit();
}

// ------------------------------------------------------------------ other windows of this program
A.sync = (() => {
  const ch = 'BroadcastChannel' in window ? new BroadcastChannel('app-sync') : null, me = Math.random().toString(36).slice(2);
  ch?.addEventListener('message', e => { if (e.data?.from !== me) onSync(e.data).catch(err => console.error(err)); });
  return { send: (type, data = {}) => ch?.postMessage({ from: me, type, ...data }) };
})();
async function onSync(m) {
  const folder = A.state?.project?.folder;
  A.layout.remote(m);
  if (m.type === 'close' && m.panel === A.only) window.close();
  if (m.type === 'who' && A.only) A.sync.send('here', { panel: A.only });
  if (m.type === 'ui' && A.only) { takeUI({ ...A.ui, ...pick(m.ui, SHARED) }); uiChanged(); }
  if (m.type === 'ui-set' && !A.only) { Object.assign(A.ui, m.ui); uiChanged(); A.saveUI(); }
  if (m.type === 'state') A.update(await api('state'), { remote: true });
  if (!folder || !A.viewer) return;
  if (m.type === 'hello' && A.viewer.clip) sendNav(A.viewer, A.viewer.playing, true);
  if (m.type === 'ann' && m.fid === A.fid) A.ann.load();
  if (m.type === 'nav' && m.folder === folder) {
    if (m.fid !== A.fid) return openFlight(m.fid, { cid: m.cid, t: m.t }, true);
    if (m.cid !== A.vid) return A.openClip(m.cid, m.t + 0.0002, true, true);
    if (!A.viewer.playing) A.viewer.seek(m.t + 0.0002, true);
  }
}
let lastNav = '', lastSent = 0;
function sendNav(v, playing, force = false) {
  if (!v.clip) return;
  const key = `${v.clip.id}:${v.t.toFixed(4)}:${playing}`;
  if (!force && (key === lastNav || (playing && performance.now() - lastSent < 100))) return;
  lastNav = key; lastSent = performance.now();
  A.sync.send('nav', { folder: A.state.project.folder, fid: A.fid, cid: v.clip.id, t: v.t, playing });       // cid: the video shown (a thermal one's own id)
}
addEventListener('beforeunload', () => { if (A.only) A.sync.send('bye', { panel: A.only, geom: geom() }); });

// ------------------------------------------------------------------ a pane in its own window, with no project open
function start() {
  document.title = A.state.app.name;
  $('#app').replaceChildren(h('p', { class: 'loading' }, 'No project is open in the main window.'));
}

// ------------------------------------------------------------------ workspace
function workspace() {
  A.viewer?.close?.();
  const ctl = (label, title, f, attrs = {}) => h('button', { title, 'aria-label': title, onclick: f, ...attrs }, label);
  const guides = ctl('Guides', 'Draw the horizon and the sun’s bearing as the logs have them', e => { A.viewer.guides = !A.viewer.guides; e.currentTarget.setAttribute('aria-pressed', String(A.viewer.guides)); A.viewer.draw(); }, { class: 'toggle', 'aria-pressed': 'false' });
  A.layout.build({
    view: {
      header: [h('span', { class: 'ph-title' }, 'Video'), h('span', { class: 'ph-sub', id: 'view-sub' }), h('span', { class: 'grow' }),
        h('span', { class: 'seg', id: 'view-switch', role: 'group', 'aria-label': 'Which video', hidden: true },
          ctl('RGB', 'Show the wide (color) video', () => A.setView('wide'), { class: 'pb text', 'data-view': 'wide' }),
          ctl('Thermal', 'Show the thermal video filmed with it', () => A.setView('thermal'), { class: 'pb text', 'data-view': 'thermal' })),
        ctl('Layers ▾', 'Choose what shows on the video, paused and playing (L shows or hides them all)', e => layersMenu(e.currentTarget), { class: 'pb text', id: 'layers-btn' }),
        ctl('Picture ▾', 'Brightness, contrast, color and sharpness of the picture, to help see edges', e => pictureMenu(e.currentTarget), { class: 'pb text', id: 'picture-btn' }),
        ctl('⤢ Fit panes', 'Resize the panes so the video fills its pane, with no black margins', () => A.layout.fitVideo(), { class: 'pb text' })],
      body: h('div', { class: 'pane-body col-body' }, h('div', { id: 'stage' }),
        h('div', { id: 'controls' },
          h('div', { class: 'group' }, ctl('«', `Back 10 s (${MOD}+←; ${MOD}+Shift+← for 30 s)`, () => jump(-10, 1)), ctl('−1 s', 'Back one step (←)', () => stepSeconds(-1), { id: 'back1' }), ctl('‹', 'Previous frame (,)', () => stepFrame(-1)),
            ctl('Play', 'Play or pause (Space)', () => A.viewer.toggle(), { id: 'play', class: 'primary' }), ctl('›', 'Next frame (.)', () => stepFrame(1)), ctl('+1 s', 'Forward one step (→)', () => stepSeconds(1), { id: 'fwd1' }), ctl('»', `Forward 10 s (${MOD}+→; ${MOD}+Shift+→ for 30 s)`, () => jump(10, 1))),
          h('select', { 'aria-label': 'Playback speed', title: 'Playback speed', onchange: e => { A.viewer.rate = +e.target.value; e.target.blur(); } }, [0.25, 0.5, 1, 2, 4, 8].map(r => h('option', { value: String(r), selected: r === 1 }, r + '×'))),
          h('span', { id: 'clock', class: 'mono', title: 'UTC' }), h('span', { class: 'grow' }), guides,
          ctl('Details', 'Show or hide the details under the video', () => { A.ui.readout = !A.ui.readout; readoutShown(); A.saveUI(); }, { id: 'readout-btn', class: 'toggle' })),
        h('div', { id: 'readout' })),
    },
    time: {
      header: [h('span', { class: 'ph-title' }, 'Timeline'), h('span', { class: 'grow' }),
        h('div', { class: 'row tl-tools', id: 'tl-tools' },
          ctl('−', 'Zoom the timeline out', () => A.timeline.zoom(1 / 2), { class: 'pb' }), ctl('+', 'Zoom the timeline in (or scroll on it)', () => A.timeline.zoom(2), { class: 'pb' }),
          ctl('Whole flight', 'Show the whole flight', () => A.timeline.zoom(0), { class: 'pb text' }),
          ctl('Show ▾', 'Choose what the timeline shows', e => feedsMenu(e.currentTarget), { class: 'pb text', id: 'feeds-btn', 'aria-haspopup': 'true' }))],
      body: h('div', { class: 'pane-body' }, h('div', { id: 'tl-body', class: 'grow-body' })),
    },
    side: { header: [h('div', { class: 'tabs', role: 'tablist', id: 'side-tabs' })], body: h('div', { id: 'side-body', role: 'tabpanel' }) },
    map: { header: [h('span', { class: 'ph-title' }, 'Map'), h('span', { class: 'grow' }),
      ctl('3D', 'Show the flight in 3D: the drone at its height, and what the camera sees on the water. Judge distances on the flat map.', () => { A.ui.map3d = !A.ui.map3d; map3dShown(); A.saveUI(); }, { class: 'pb text toggle', id: 'map3d-btn', 'aria-pressed': 'false' }),
      ctl('Follow drone', 'Keep the drone in the middle of the map', () => { A.ui.follow = !A.ui.follow; followShown(); A.saveUI(); }, { class: 'pb text toggle', id: 'follow-btn', 'aria-pressed': 'false' })],
      body: h('div', { class: 'pane-body' }, h('div', { id: 'map' }), h('div', { id: 'map3d', hidden: true })) },
  });
  A.viewer = new Viewer($('#stage'), { time: onTime, ended: playOn, landed: (v, quiet) => { if (!quiet) sendNav(v, false); }, cursor: p => { A.cursor = p; readout(); A.ann?.cursor(p); } });
  $('#stage').append(h('div', { class: 'zoombox' }, ctl('+', 'Zoom in (or scroll)', () => A.viewer.zoom(1.5)), ctl('−', 'Zoom out', () => A.viewer.zoom(1 / 1.5)), ctl('Fit', 'Fit the picture (double-click)', () => A.viewer.fit())));
  A.timeline = new Timeline($('#tl-body'), goUTC, (id, def) => A.ui.feeds[id] ?? def, it => A.ann.go(it, true, false));
  A.timeline.oncut = c => setCut(A, c);
  A.map = new MapView($('#map'), goUTC, A.ui.map_base);
  A.map.m.on('dragstart', () => { if (A.ui.follow) { A.ui.follow = false; followShown(); A.saveUI(); } });
  followShown(); map3dShown();
  A.ann = new Annotate(A);
  readoutShown(); A.layout.stageWatch = null; A.layout.watchStage();
  A.viewer.setPicture(A.ui.picture || {}); $('#picture-btn')?.classList.toggle('on', A.viewer.adjusted); layersShown();
  if (A.only) { document.title = `${PANES[A.only].title} – ${A.state.project.name}`; A.sync.send('here', { panel: A.only }); A.sync.send('hello'); }
  else A.sync.send('who');
}
function followShown() {
  const b = $('#follow-btn'); if (!b || !A.map) return;
  b.setAttribute('aria-pressed', String(!!A.ui.follow)); A.map.follow = !!A.ui.follow;
  if (A.map.d3) A.map.d3.follow = !!A.ui.follow;
  if (A.ui.follow) { A.map.recenter(true); A.map.d3?.closeIn(); }
}
/** Close in on where the work is, as a follow starts: the timeline 15 s either side of now, the map about 50 m across
 *  around the drone, following it. Only once: afterwards the zoom is the person's. */
A.closeIn = () => {
  const t = A.timeline.now; if (t != null) A.timeline.setView(t - 15, t + 15);
  const p = A.map.pos;
  if (p) {
    const sz = A.map.m.getSize(), across = Math.max(100, Math.min(sz.x, sz.y));
    const z = Math.log2(156543.03392 * Math.cos(p.lat * Math.PI / 180) * across / 50);
    A.map.m.setView([p.lat, p.lon], Math.min(22, Math.max(3, z)), { animate: false });
  }
  if (!A.ui.follow) { A.ui.follow = true; A.saveUI(); }
  const b = $('#follow-btn'); b?.setAttribute('aria-pressed', 'true'); A.map.follow = true;
  if (A.map.d3) { A.map.d3.follow = true; A.map.d3.closeIn(); }
};
/** The map in 2D or 3D. three.js is loaded the first time 3D is shown. */
function map3dShown() {
  const on = !!A.ui.map3d, b = $('#map3d-btn'); if (!b) return;
  b.setAttribute('aria-pressed', String(on)); $('#map').hidden = on; $('#map3d').hidden = !on;
  if (!on) return A.map.m.invalidateSize();
  if (A.map.d3) { A.map.d3.size(); return A.map.d3.at(A.map.d3.pose); }
  const wait = h('div', { class: 'map3d-note', style: 'top:10px;bottom:auto' }, 'Loading the 3D view…'); $('#map3d').append(wait);
  const slow = setTimeout(() => { wait.textContent = 'The 3D view is taking long to load. If it stays blank, press 3D to go back to the flat map, and restart the program.'; }, 8000);
  loadThree().then(() => {
    clearTimeout(slow); wait.remove();
    const d = new Map3D($('#map3d'), it => A.ann.go(it, true, false), goUTC, { layers: A.ui.map3d_layers, orient: A.ui.map3d_orient,
      onChange: c => { if (c.layers) A.ui.map3d_layers = { ...c.layers }; if (c.orient) A.ui.map3d_orient = c.orient; A.saveUI(); } });
    d.follow = !!A.ui.follow; d.onDrag = () => { A.ui.follow = false; followShown(); A.saveUI(); };
    A.map.attach3d(d); if (d.follow) d.closeIn();
  }).catch(e => { clearTimeout(slow); wait.remove(); toast(`3D couldn't start: ${e.message}`, true); A.ui.map3d = false; map3dShown(); });
}
function readoutShown() {
  const r = $('#readout'), b = $('#readout-btn'); if (!r) return;
  r.hidden = !A.ui.readout; b.setAttribute('aria-pressed', String(!!A.ui.readout));
}
/** A menu beside its button's rectangle r: below it, or above it where there's more room there (the timeline's, at the
 *  bottom of the window); a long one scrolls. */
function place(menu, r) {
  const below = innerHeight - r.bottom - 12, above = r.top - 12, up = below < 320 && above > below;
  Object.assign(menu.style, { position: 'fixed', right: `${Math.max(4, innerWidth - r.right)}px`, overflowY: 'auto', maxHeight: `${Math.max(120, up ? above : below)}px`,
    ...(up ? { bottom: `${innerHeight - r.top + 4}px`, top: 'auto' } : { top: `${r.bottom + 4}px` }) });
}
/** A small menu under a button, closed by a click elsewhere. */
function popMenu(btn, id, build) {
  const old = $('#' + id); if (old) { old.remove(); return null; }
  const menu = h('div', { id, class: 'menu', role: 'dialog' }); build(menu);
  const r = btn.getBoundingClientRect();
  place(menu, r);
  document.body.append(menu);
  setTimeout(() => document.addEventListener('pointerdown', function off(e) { if (!menu.contains(e.target) && e.target !== btn) { menu.remove(); document.removeEventListener('pointerdown', off); } }));
  return menu;
}
const layers = () => { const L = A.ui.layers || {}; return { on: L.on !== false, pause: { ...DEFAULT_LAYERS.pause, ...(L.pause || {}) }, play: { ...DEFAULT_LAYERS.play, ...(L.play || {}) } }; };
A.toggleLayers = () => { const L = layers(); L.on = !L.on; A.ui.layers = L; A.saveUI(); A.viewer.draw(); layersShown(); const m = $('#layers-menu'); if (m) { m.remove(); layersMenu($('#layers-btn')); } };
function layersShown() { const b = $('#layers-btn'); if (b) { b.classList.toggle('off', !layers().on); b.title = layers().on ? 'Choose what shows on the video (L hides them all)' : 'Annotations are hidden on the video (L shows them)'; } }
function layersMenu(btn) {
  popMenu(btn, 'layers-menu', menu => {
    const L = layers(), set = () => { A.ui.layers = L; A.saveUI(); A.viewer.draw(); layersShown(); };
    const box = (mode, k) => h('input', { type: 'checkbox', checked: L[mode][k], disabled: mode === 'play' && k === 'track', 'aria-label': `${k} ${mode}`,
      title: mode === 'play' && k === 'track' ? 'The track needs a paused frame' : null, onchange: e => { L[mode][k] = e.target.checked; set(); } });
    menu.append(
      h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: L.on, onchange: e => { L.on = e.target.checked; set(); } }), h('b', {}, 'Show annotations on the video'), h('kbd', {}, 'L')),
      h('table', { class: 'layers' }, h('tr', {}, h('th', {}, ''), h('th', {}, 'Paused'), h('th', {}, 'Playing')),
        LAYERS.map(([k, n]) => h('tr', {}, h('td', {}, n), h('td', {}, box('pause', k)), h('td', {}, box('play', k))))),
      h('div', { class: 'row' }, h('span', {}, 'Track reaches'), h('select', { 'aria-label': 'Track reaches', onchange: e => { A.ui.trail_s = +e.target.value; A.saveUI(); A.viewer.draw(); } },
        [[5, '5 s'], [15, '15 s'], [30, '30 s'], [60, '60 s']].map(([s, n]) => h('option', { value: String(s), selected: s === A.ui.trail_s }, n + ' either side')))),
      h('p', { class: 'muted' }, 'Something picked on the map, the timeline or in a table, or selected, shows anyway. The follow step being marked always shows.'));
  });
}
const PICTURE = [['brightness', 'Brightness', 50, 200, 1, 100, '%'], ['contrast', 'Contrast', 50, 300, 1, 100, '%'], ['saturate', 'Saturation', 0, 300, 1, 100, '%'],
  ['hue', 'Hue', -180, 180, 1, 0, '°'], ['gamma', 'Midtones (gamma)', 0.4, 2.5, 0.05, 1, ''], ['sharpen', 'Sharpen', 0, 3, 0.1, 0, '']];
function pictureMenu(btn) {
  popMenu(btn, 'picture-menu', menu => {
    const P = A.ui.picture ||= {}, out = {};
    const apply = () => { A.viewer.setPicture(P); A.saveUI(); $('#picture-btn')?.classList.toggle('on', A.viewer.adjusted); };
    menu.append(h('p', {}, h('b', {}, 'Picture'), h('span', { class: 'muted' }, ' (on screen only: measurements use the original. Midtones and sharpening show on paused frames, not while playing.)')),
      h('table', { class: 'layers' }, PICTURE.map(([k, n, lo, hi, step, dft, unit]) => { const v = P[k] ?? dft; out[k] = h('span', { class: 'mono' }, `${v}${unit}`);
        return h('tr', {}, h('td', {}, n), h('td', {}, h('input', { type: 'range', min: lo, max: hi, step, value: v, 'aria-label': n,
          oninput: e => { P[k] = +e.target.value; out[k].textContent = `${P[k]}${unit}`; apply(); } })), h('td', {}, out[k])); })),
      h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: !!P.invert, onchange: e => { P.invert = e.target.checked; apply(); } }), 'Invert'),
      h('div', { class: 'row' }, h('button', { onclick: () => { A.ui.picture = {}; A.viewer.setPicture({}); A.saveUI(); menu.remove(); pictureMenu(btn); $('#picture-btn')?.classList.remove('on'); } }, 'Reset')));
  });
}
function feedsMenu(btn) {
  const old = $('#feeds-menu'); if (old) return old.remove();
  let last = null;
  const menu = h('div', { id: 'feeds-menu', class: 'menu', role: 'menu' },
    h('p', { class: 'muted' }, 'Show on the timeline'),
    A.timeline.feeds().flatMap(f => [f.group !== last && (last = f.group) ? h('h4', { class: 'menu-group' }, f.group) : null,
      h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: A.ui.feeds[f.id] ?? !f.off,
        onchange: e => { A.ui.feeds[f.id] = e.target.checked; A.timeline.draw(); A.saveUI(); } }), f.label)]));
  const r = btn.getBoundingClientRect();
  place(menu, r);
  document.body.append(menu);
  setTimeout(() => document.addEventListener('pointerdown', function off(e) { if (!menu.contains(e.target) && e.target !== btn) { menu.remove(); document.removeEventListener('pointerdown', off); } }));
}

/** The program's name and version, at the right of the header: a link to About. */
// the program's name and version, as a small card at the right of the top bar: a click opens Settings › About
const appName = () => h('button', { class: 'appname', title: `About ${A.state.app.name} (Settings › About)`, onclick: () => A.goPage('about') },
  h('img', { src: '/static/icon.svg', alt: '', width: 20, height: 20 }), h('b', {}, A.state.app.name), h('span', {}, A.state.app.version));
/** RGB | Thermal above the video, for a clip filmed with a thermal video too. */
function viewSwitch() {
  const s = $('#view-switch'); if (!s) return;
  s.hidden = !A.clip?.thermal;
  const now = A.vclip?.sensor === 'thermal' ? 'thermal' : 'wide';
  for (const b of s.querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.view === now));
}
function bar() {
  const p = A.state.project;
  if (!p) {                         // no project open: the Project tab has them
    document.title = A.state.app.name;
    $('#bar').replaceChildren(h('span', { class: 'muted' }, 'No project open: create one in Project › Current, or open one in Saved.'), h('div', { id: 'dock' }), h('span', { class: 'grow' }), appName());
    A.layout.dock(); const sub = $('#view-sub'); if (sub) sub.textContent = '';
    return;
  }
  if (!A.only) document.title = `${p.name} – ${A.state.app.name}`;
  // the project and the flight open (flights are chosen in Project › Current, clips on the timeline or in Setup › Flight)
  $('#bar').replaceChildren(...[h('b', {}, p.name),
    A.flight ? h('button', { class: 'link barflight', title: 'Choose another flight in Project › Current', onclick: () => A.goPage('project') }, A.flight.name)
      : p.flights.length ? h('button', { class: 'link barflight', onclick: () => A.goPage('project') }, 'Choose a flight in Project › Current') : null,
    h('div', { id: 'dock' }), h('span', { class: 'grow' }),
    p.root_missing && h('button', { class: 'danger', onclick: () => A.goPage('project') }, p.data_root ? 'Data folder is missing…' : 'Choose the data folder…'), appName()].filter(Boolean));
  A.layout.dock();
  const sub = $('#view-sub'); if (sub) sub.textContent = A.clip ? `${A.flight.name} · ${A.vclip.name}` : '';
  viewSwitch();
}
function side() {
  setUnits(A.ui.units, A.flight?.tz_h);
  const tab = A.tab, page = A.page, pages = TABS[tab].pages;
  $('#side-tabs').replaceChildren(...Object.entries(TABS).map(([k, x]) => h('button', { role: 'tab', 'aria-selected': String(k === tab), onclick: () => { A.ui.tab = k; A.saveUI(); side(); } }, x.name)));
  const body = $('#side-body'), keep = body.scrollTop, same = body.dataset.page === page;
  // inner scrolling boxes (data-keep) stay where they were when the page is drawn again
  const inner = same ? Object.fromEntries([...body.querySelectorAll('[data-keep]')].map(el => [el.dataset.keep, el.scrollTop])) : {};
  const sub = Object.keys(pages).length > 1 ? h('div', { class: 'subtabs', role: 'tablist', 'aria-label': TABS[tab].name },
    Object.entries(pages).map(([k, [n]]) => h('button', { role: 'tab', 'aria-selected': String(k === page), onclick: () => A.goPage(k) }, n))) : null;
  const content = A.flight || !NEED_FLIGHT.has(page) ? [pages[page][1](A)].flat(4).filter(Boolean)
    : [h('p', {}, A.state.project ? 'Open the Project tab and press Find flights… to look through the data folder.' : 'Open or create a project in the Project tab.')];
  body.dataset.page = page;
  body.replaceChildren(...[sub, ...content].filter(Boolean));
  body.scrollTop = same ? keep : 0;
  for (const el of body.querySelectorAll('[data-keep]')) if (el.dataset.keep in inner) el.scrollTop = inner[el.dataset.keep];
  if (A.viewer) {
    A.viewer.tool = page === 'measure' || page === 'calibration' || (page === 'follow' && !!A.ann?.fol.active);
    A.viewer.lossless = A.ui.lossless_measure !== false && (page === 'measure' || page === 'calibration');
  }
}
A.side = side;
A.uiChanged = () => uiChanged();
/** Show one page of the Tools pane, by its own name: 'sync', 'general', 'table'… */
A.goPage = page => { const t = PAGE_TAB[page]; A.ui.tab = t; (A.ui.pages ||= {})[t] = page; A.saveUI(); side(); };
A.goUTC = utc => goUTC(utc);
A.openFlight = id => openFlight(id);
/** A state from a background check (a job's progress) that still has the project and flight open here: it can simply be
 *  taken. Anything else (the program restarted, or the project was closed or changed in another window) goes through
 *  A.update, which redraws for it. */
const stillHere = st => !!st?.project && st.project.folder === A.state?.project?.folder && (!A.fid || st.project.flights.some(f => f.id === A.fid));
/** While a background job runs (matching the log to the picture), look in now and then and redraw. */
let watching = null;
A.watchJobs = () => {
  clearTimeout(watching);
  watching = setTimeout(async () => {
    const st = await api('state').catch(() => null); if (!st) return;
    const was = A.flight?.motion_job, now = st.project?.flights.find(f => f.id === A.fid)?.motion_job;
    if (now && !now.error && stillHere(st)) { A.state = st; if (A.page === 'sync') side(); A.watchJobs(); }
    else { await A.update(st); if (was && !now?.error) toast('The log is matched to the picture’s movement. See Sync.'); }
  }, 1500);
};
/** Annotations changed: the timeline and map show them too. */
A.annChanged = () => {
  A.timeline.setMarks(A.ann.events()); A.timeline.setPoints([...A.ann.fol.feeds(), ...vesselFeeds(A)]);
  const m = A.ann.mapData(); A.map.setMarks(m.tracks, m.lines, m.events, it => A.ann.go(it, true, false), m.steps, m.behs);
  headings();
  if (A.page === 'camera') side();
};
const spans = () => A.flight ? A.flight.clips.map(c => ({ name: c.name, utc0: A.utc0(c), duration: c.media.duration, current: c.id === A.cid })) : [];
function headings() {
  const v = A.viewer, u = v?.clip ? A.utc0(v.clip) : null;
  A.map.setHeadings(u == null ? [] : A.ann.headings(u + v.t));
}

/** Take a new state from the server and redraw what depends on it, staying at the same frame. */
A.update = async (st, { remote = false, quiet = false } = {}) => {
  if (st.project && A.fid && st.project.flights.some(f => f.id === A.fid && !f.resolved)) st = await api('state');   // from another window, open on another flight
  const had = A.state?.project?.folder; A.state = st;
  if (!A.only && !had && st.settings) takeUI(st.settings.ui);
  if (!st.project) {               // no project open: the same window, with the Project tab to open or create one
    want.fid = null; A.fid = A.cid = null;
    if (A.only) { A.viewer?.load(null); A.viewer = null; start(); }
    else {
      if (!A.viewer || had) workspace();
      A.viewer.load(null); A.ui.tab = 'project'; (A.ui.pages ||= {}).project = 'project'; bar(); side(); await loadSeries(true); await A.ann.load(); readout();
    }
  }
  else {
    if (had !== st.project.folder || !A.viewer) { workspace(); A.fid = A.cid = null; }
    if (!A.flight) {           // where this project was left on this computer: its flight, clip and moment
      const r = A.ui.resume?.[st.project.id], back = r && st.project.flights.some(f => f.id === r.fid);
      await openFlight(back ? r.fid : st.project.flights[0]?.id, back ? { cid: r.cid, t: r.t } : null, remote);
    }
    else {
      if (!A.clip) A.cid = A.flight.clips[0]?.id;
      bar(); side(); await loadSeries(false); await A.ann.load(); A.viewer.load(A.vclip, A.viewer.clip?.id === A.vid ? A.viewer.t + 0.0002 : 0, true); playNote();
    }
  }
  if (A.flight?.motion_job && !A.flight.motion_job.error) A.watchJobs();
  if (!remote && !quiet) A.sync.send('state');
};
async function loadSeries(fit) {
  const id = A.fid; let s = null;
  if (id) try { s = await api(`flight/${id}/series`); } catch (e) { toast(e.message, true); }
  if (id !== A.fid) return;
  A.series = s; A.timeline.set(s, spans(), A.flight?.tz_h);
  A.timeline.setMarks(A.ann.events()); A.timeline.setPoints([...A.ann.fol.feeds(), ...vesselFeeds(A)]);      // the vessel's lane and feeds come with the series
  const view = fit || !A.map.s ? null : [A.map.m.getCenter(), A.map.m.getZoom()];
  A.map.setFlight(s, spans()); if (view) A.map.m.setView(...view, { animate: false });
}
async function openFlight(id, at = null, quiet = false) {
  want.fid = id || null;
  if (id && !A.state.project.flights.find(f => f.id === id)?.resolved) A.state = await api('state');     // worked out on first opening
  A.fid = id || null;
  const at0 = at?.cid && A.flight?.clips.find(c => c.id === at.cid || c.thermal?.id === at.cid);
  A.cid = at0 ? at0.id : A.flight?.clips[0]?.id || null;
  if (at0 && at.cid !== at0.id) A.ui.view = 'thermal';
  A.ann.undos = []; A.ann.sel = null; A.ann.focus = null; A.ann.meas.done(); if (A.ann.fol.active) A.ann.fol.stop();
  if (A.cut?.fid !== A.fid) setCut(A, null);       // a clip marked for export belongs to its flight
  bar(); side(); await loadSeries(true); await A.ann.load(); A.viewer.load(A.vclip, at ? at.t + 0.0002 : 0, quiet); playNote(); if (!A.clip) readout();
  A.layout.autoFit();
  prepare();
}
/** Playback copies for the flight's clips that need one (4K video with no small copy from the drone), made in the background
 *  one after another, the clip on screen first, so Play is ready by the time it's wanted. */
async function prepare() {
  const f = A.flight; if (!f || A.only) return;
  const need = f.clips.filter(c => !c.play.ready && c.play.progress == null && !c.play.error && !c.missing).sort((a, b) => (b.id === A.cid) - (a.id === A.cid));
  for (const c of need) { const st = await api(`clip/${c.id}/proxy`, {}).catch(() => null); if (!st || A.flight?.id !== f.id) return; if (!stillHere(st)) return A.update(st); A.state = st; }
  if (need.length) playNote();
}
/** Open a clip at media time t. `id` is a clip's, or its thermal video's (which shows the thermal video). With `exact`,
 *  the video named is shown (a clip's own id: its wide video); otherwise the one chosen (wide or thermal) stays. */
A.openClip = (id, t = 0, quiet = false, exact = false) => {
  const c = A.flight?.clips.find(x => x.id === id || x.thermal?.id === id); if (!c) return;
  A.cid = c.id;
  if (c.thermal?.id === id) A.ui.view = 'thermal'; else if (exact && c.thermal) A.ui.view = 'wide';
  bar(); side(); A.layout.autoFit(); A.timeline.set(A.series, spans(), A.flight.tz_h); A.map.setFlight(A.series, spans()); A.viewer.load(A.vclip, t, quiet); playNote();
};
/** Go to media time t of a video (a clip's, or its thermal video's), as an annotation names it: the same one is only moved. */
A.goClip = (id, t) => id === A.vid ? A.viewer.seek(t) : A.openClip(id, t, false, true);
/** Show the clip's wide or thermal video, at the same moment. */
A.setView = view => {
  if (!A.clip?.thermal || A.ui.view === view) return;
  const t = A.viewer.t; A.ui.view = view; A.saveUI();
  A.viewer.load(A.vclip, t + 0.0002); playNote(); bar(); side(); A.annChanged?.();
};

let poll = null;
function playNote() {
  clearTimeout(poll);
  const c = A.vclip, b = $('#play'); if (!c || !b) return;
  b.disabled = !c.play.ready;
  if (c.play.ready || c.missing) return;
  const again = () => { poll = setTimeout(async () => { const st = await api('state').catch(() => null); if (!st || A.vid !== c.id) return; if (!stillHere(st)) return A.update(st); A.state = st; if (A.vclip?.play.ready) { A.viewer.load(A.vclip, A.viewer.t + 0.0002, true); toast('The playback copy is ready.'); } playNote(); }, 1500); };
  if (c.play.error) { b.title = 'The playback copy failed: ' + c.play.error; toast(b.title, true); return; }
  if (c.play.progress != null) { b.textContent = c.play.progress ? Math.round(c.play.progress * 100) + '%' : 'Waiting'; b.title = c.play.progress ? 'Making a small copy for playing. Stepping works meanwhile.' : 'Waiting for the copies of other clips to be made first. Stepping works meanwhile.'; return again(); }
  b.textContent = 'Play'; b.disabled = false; b.title = 'Make a small copy of this video for playing';
}
document.addEventListener('click', e => {        // a clip with no playback copy yet: Play makes one
  const c = A.vclip;
  if (e.target.id !== 'play' || !c || c.play.ready || c.play.progress != null) return;
  busy(null, async () => { A.state = await api(`clip/${c.id}/proxy`, {}); toast('Making a small copy for playing. It is made once.'); playNote(); });
});

// ------------------------------------------------------------------ moving through time
/** Step by whole multiples of the step size in UTC, so every clip and data source shares the same moments. */
function stepSeconds(n) { jump(n, A.ui.step_s || 1); }
/** Move n × size seconds, landing on whole multiples of size in UTC. Past the end of a clip, go on into the next. */
function jump(n, size) {
  const v = A.viewer; if (!v?.clip) return;
  const u = A.utc0(v.clip), fps = v.clip.media.fps;
  if (u == null) return crossTo(v.t + n * size, n);
  const now = (u + v.t) / size, eps = (fps[1] / fps[0] + 0.002) / size;
  const utc = (n > 0 ? Math.floor(now + eps) + n : Math.ceil(now - eps) + n) * size;
  const t = utc - u;
  if (t >= 0 && t < v.clip.media.duration - 0.0005) return v.seek(t + 0.0005);
  const c = clipAt(utc);
  if (c) return A.openClip(c.id, utc - A.utc0(c) + 0.0005);
  crossTo(t, n);
}
/** Clips in the order they were filmed. */
const ordered = () => [...(A.flight?.clips || [])].sort((a, b) => (A.utc0(a) ?? a.media.created ?? 0) - (A.utc0(b) ?? b.media.created ?? 0));
/** A move past either end of a clip that no clip covers: go to the start of the next clip, or the end of the one before. */
function crossTo(t, dir) {
  const v = A.viewer, d = v.clip.media.duration;
  if (t >= 0 && t < d) return v.seek(t);
  const list = ordered(), i = list.findIndex(c => c.id === pid(v.clip)), next = list[i + (dir > 0 ? 1 : -1)];
  if (!next) { toast(dir > 0 ? 'That’s the end of the last clip.' : 'That’s the start of the first clip.'); return v.seek(dir > 0 ? d : 0); }
  A.openClip(next.id, dir > 0 ? 0 : next.media.duration - 0.001);
}
/** A clip played to its end: go straight on into the next one filmed, still playing. */
function playOn(v) {
  const list = ordered(), next = list[list.findIndex(c => c.id === pid(v.clip)) + 1];
  const shown = next?.thermal && A.ui.view === 'thermal' ? next.thermal : next;
  if (!next || !shown.play?.ready) return false;
  A.openClip(next.id, 0, false);
  v.play();
  return true;
}
async function stepFrame(by) {
  const v = A.viewer; if (!v?.clip) return;
  if (await v.stepFrames(by)) {          // already the first or last frame
    const list = ordered(), i = list.findIndex(c => c.id === pid(v.clip)), next = list[i + (by > 0 ? 1 : -1)];
    if (next) A.openClip(next.id, by > 0 ? 0 : next.media.duration - 0.001);
  }
}
A.goUTC = utc => goUTC(utc);
const clipAt = utc => A.flight?.clips.find(x => { const u = A.utc0(x); return u != null && utc >= u && utc < u + x.media.duration; });
function goUTC(utc) {
  const c = clipAt(utc);
  if (!c) return toast('No clip covers that moment.');
  c.id === A.cid ? A.viewer.seek(utc - A.utc0(c)) : A.openClip(c.id, utc - A.utc0(c));
}
/** Remember where the open project is (flight, clip, moment), on this computer, to come back to it next time. */
let leftAt = 0;
function remember(v) {
  const p = A.state?.project; if (!p || A.only || !A.fid || !v.clip || v.playing) return;
  const r = { fid: A.fid, cid: v.clip.id, t: Math.round(v.t * 1000) / 1000 }, old = A.ui.resume?.[p.id];       // cid: the video shown
  if (old && old.fid === r.fid && old.cid === r.cid && Math.abs(old.t - r.t) < 0.001) return;
  (A.ui.resume ||= {})[p.id] = r;
  clearTimeout(leftAt); leftAt = setTimeout(() => A.saveUI(), 1500);
}
function onTime(v) {
  remember(v);
  const b = $('#play'); if (b && v.clip?.play.ready) b.textContent = v.playing ? 'Pause' : 'Play';
  const u = v.clip ? A.utc0(v.clip) : null, utc = u == null ? null : u + v.t;
  A.timeline.at(utc); A.map.vesselAt(utc);
  $('#clock').textContent = utc == null ? '' : `${fmt.time(utc)} ${fmt.zoneShort()}`;
  A.ann.renderHere(); if (!v.playing) { A.ann.markTable(); headings(); }
  if (v.pose?.position) { (A.cams ??= {})[v.clip.id] = v.pose.cam; A.map.at(v.pose); }
  else if (v.playing && utc != null && A.series && A.cams?.[v.clip.id]) {
    // while playing, the camera's view comes from the flight log in the browser, up to ten times a second
    const now = performance.now();
    if (now - (A.liveAt || 0) > 100) { A.liveAt = now; const lp = logPose(A.series, utc, A.cams[v.clip.id]); if (lp) A.map.at(lp); }
  }
  else if (utc != null && A.series) { const g = k => A.timeline.value(k, utc), lat = g('lat'); A.map.at(lat == null ? null : { lat, lon: g('lon'), heading: g('heading'), height: g('height') }); } else A.map.at(null);
  if (v.playing) sendNav(v, true);
  readout();
}
function readout() {
  const v = A.viewer, el = $('#readout'); if (!el) return;
  const s = A.ui.step_s || 1;
  $('#back1').textContent = `−${s} s`; $('#fwd1').textContent = `+${s} s`;
  const S = v?.clip && A.flight?.resolved.sync.clips[v.clip.id];
  if (!S) return el.replaceChildren();
  const u = A.utc0(v.clip), utc = u == null ? null : u + v.t, g = k => v.pose?.position ? v.pose[k] : utc == null ? null : A.timeline.value(k, utc);
  const spot = A.cursor && v.pose?.position ? toSurface(v.pose, ...A.cursor) : null; A.map.cursor(spot);
  if (el.hidden) return;
  const cell = (n, x, wide) => h('div', { class: wide ? 'wide' : null }, h('span', {}, n), h('b', {}, x));
  const where = !A.cursor ? '–' : !v.pose ? '–' : !v.pose.position ? 'No log here' : spot ? fmt.pos(spot.lat, spot.lon) : 'Too near the horizon';
  el.replaceChildren(cell(`UTC${S.sigma_s ? ` ± ${S.sigma_s.toFixed(1)} s` : ''}`, clock(utc)), cell(`Local (${zone(A.flight.tz_h)})`, clock(utc, A.flight.tz_h)), cell('In clip', `${v.t.toFixed(3)} s`), cell('Frame', v.frame == null ? '–' : String(v.frame)),
    cell('Camera height', fmt.alt(g('height'))), cell('Heading (true)', num(g('heading'), 1, '°')), cell('Pitch', num(g('pitch'), 1, '°')),
    cell('Scale', v.pose?.cm_per_px ? v.pose.cm_per_px.toFixed(2) + ' cm/px' : '–'), cell('Position under pointer', where, true));
}
document.addEventListener('keydown', e => {
  if (!A.viewer?.clip || document.querySelector('dialog[open]') || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== 'checkbox') return;
  if (clipKey(A, e) || A.ann.key(e)) { e.preventDefault(); return; }
  const mod = MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
  if (mod && !e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); return jump(e.key === 'ArrowLeft' ? -1 : 1, e.shiftKey ? 30 : 10); }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const k = { ' ': () => A.vclip.play.ready ? A.viewer.toggle() : $('#play').click(), ArrowLeft: () => stepSeconds(e.shiftKey ? -10 : -1), ArrowRight: () => stepSeconds(e.shiftKey ? 10 : 1), ',': () => stepFrame(-1), '.': () => stepFrame(1) }[e.key];
  if (k) { e.preventDefault(); k(); }
});

/** An error in the page goes to the log file too (Settings folder › logs), for finding the cause of a problem. */
let pageErrors = 0;
const report = (message, stack) => { if (++pageErrors <= 50) api('log', { message: String(message).slice(0, 2000), stack: stack ? String(stack).slice(0, 4000) : null }).catch(() => {}); };
window.addEventListener('error', e => report(`${e.message} (${(e.filename || '').split('/').pop()}:${e.lineno}:${e.colno})`, e.error?.stack));
window.addEventListener('unhandledrejection', e => report('Unhandled: ' + (e.reason?.message || e.reason), e.reason?.stack));
api('state').then(st => { takeUI(st.settings?.ui); return A.update(st, { quiet: true }); })
  .catch(e => { console.error(e); $('#app').replaceChildren(h('p', { class: 'loading' }, 'The program isn’t answering. Is its window still open? ' + e.message)); });
