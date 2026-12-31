// The four panes and how they're laid out: two columns, each with up to two panes. Any pane can be
// minimized (it goes to the top bar as a chip), maximized (it fills the window), or popped out into
// its own window. The layout is kept in this computer's settings, so it comes back next time.
import { $, h, toast } from './util.js';

export const PANES = {
  view: { title: 'Video', col: 'L' },
  time: { title: 'Timeline', col: 'L' },
  side: { title: 'Tools', col: 'R' },
  map: { title: 'Map', col: 'R' },
};
export const DEFAULT_UI = {
  sizes: { right: 440, bottom: 260, map: 300 }, min: {}, max: null, readout: true, feeds: {}, trail_s: 15, step_s: 1,
  map_base: 'land', tab: 'setup', pages: {}, popGeom: {}, follow: false, autofit: false,
};
const MIN = { right: 260, bottom: 110, map: 140 };

export class Layout {
  constructor(A) { this.A = A; this.popped = {}; }
  get ui() { return this.A.ui; }

  /** The workspace's skeleton. Each pane is {header: [...], body: element}. */
  build(parts) {
    const pane = n => h('section', { id: 'pane-' + n, class: 'pane', 'aria-label': PANES[n].title },
      h('div', { class: 'ph' }, h('div', { class: 'ph-main' }, parts[n].header), h('div', { class: 'ph-btns' }, this.buttons(n))), parts[n].body);
    const work = h('div', { id: 'work', class: this.A.only ? 'single' : '' },
      h('header', { id: 'bar' }),
      h('div', { id: 'body' },
        h('div', { id: 'colL', class: 'col' }, pane('view'), h('div', { class: 'split h', id: 'split-L' }), pane('time')),
        h('div', { class: 'split v', id: 'split-V' }),
        h('div', { id: 'colR', class: 'col' }, pane('side'), h('div', { class: 'split h', id: 'split-R' }), pane('map'))));
    $('#app').replaceChildren(work);
    this.drag('#split-V', 'right', e => $('#colR').getBoundingClientRect().right - e.clientX - 3, () => $('#body').getBoundingClientRect().width - 320);
    this.drag('#split-L', 'bottom', e => $('#colL').getBoundingClientRect().bottom - e.clientY - 3, () => $('#colL').getBoundingClientRect().height - 160);
    this.drag('#split-R', 'map', e => $('#colR').getBoundingClientRect().bottom - e.clientY - 3, () => $('#colR').getBoundingClientRect().height - 120);
    this.apply();
  }

  buttons(n) {
    if (this.A.only) return [h('button', { class: 'pb', title: 'Put this back in the main window', 'aria-label': 'Put this back in the main window', onclick: () => this.dockBack() }, '↩ Back to main window')];
    const b = (label, title, f, cls = '') => h('button', { class: 'pb ' + cls, title, 'aria-label': title, onclick: f }, label);
    return [b('–', 'Minimize', () => this.minimize(n)), b('□', 'Maximize', () => this.maximize(n), 'max'), b('⧉', 'Open in its own window', () => this.popOut(n))];
  }

  hidden(n) {
    if (this.A.only) return n !== this.A.only;
    if (this.ui.max) return n !== this.ui.max;
    return !!(this.ui.min[n] || this.popped[n]);
  }

  /** Put every pane where the settings say. */
  apply() {
    if (!$('#body')) return;
    // the Tools pane going into a window of its own, or coming back: it is drawn where it now is
    const sideOut = this.popped.side && this.popped.side !== true ? this.popped.side : null;
    if (sideOut !== this.sideOut) { this.sideOut = sideOut; setTimeout(() => this.A.sideMoved?.(), 0); }
    const vis = n => !this.hidden(n), s = this.ui.sizes;
    for (const n of Object.keys(PANES)) {
      const el = $('#pane-' + n); el.hidden = !vis(n);
      const mx = el.querySelector('.pb.max');
      if (mx) { mx.textContent = this.ui.max === n ? '❐' : '□'; mx.title = mx.ariaLabel = this.ui.max === n ? 'Restore' : 'Maximize'; }
    }
    const L = ['view', 'time'].filter(vis), R = ['side', 'map'].filter(vis);
    $('#colL').hidden = !L.length; $('#colR').hidden = !R.length; $('#split-V').hidden = !(L.length && R.length);
    $('#colL').style.flex = '1 1 0'; $('#colR').style.flex = L.length ? `0 0 ${s.right}px` : '1 1 0';
    const col = (a, b, size, split) => {
      $(split).hidden = !(vis(a) && vis(b));
      $('#pane-' + a).style.flex = '1 1 0';
      $('#pane-' + b).style.flex = vis(a) ? `0 0 ${size}px` : '1 1 0';
    };
    col('view', 'time', s.bottom, '#split-L'); col('side', 'map', s.map, '#split-R');
    this.dock();
  }

  /** Chips in the top bar for panes that are minimized or in their own window. */
  dock() {
    const d = $('#dock'); if (!d) return;
    const chips = [];
    if (this.ui.max) chips.push(h('button', { class: 'chip', onclick: () => this.maximize(this.ui.max) }, '❐ Restore all panes'));
    for (const [n, p] of Object.entries(PANES)) {
      if (this.ui.max) break;
      if (this.popped[n]) chips.push(h('button', { class: 'chip', title: 'Shown in its own window. Click to bring it back.', onclick: () => this.dockBack(n) }, `↩ ${p.short || p.title}`));
      else if (this.ui.min[n]) chips.push(h('button', { class: 'chip', title: 'Minimized. Click to show it.', onclick: () => { delete this.ui.min[n]; this.changed(); } }, `▴ ${p.short || p.title}`));
    }
    d.replaceChildren(...chips);
  }

  changed() { this.apply(); this.A.saveUI(); }
  minimize(n) { this.ui.min[n] = true; if (this.ui.max === n) this.ui.max = null; this.changed(); }
  maximize(n) { this.ui.max = this.ui.max === n ? null : n; if (this.ui.max) delete this.ui.min[n]; this.changed(); }
  reset() { Object.assign(this.ui, structuredClone({ sizes: DEFAULT_UI.sizes, min: {}, max: null, readout: true })); this.changed(); }

  drag(sel, key, value, max) {
    const el = $(sel);
    el.addEventListener('pointerdown', e => { el.setPointerCapture(e.pointerId); el.classList.add('on'); });
    el.addEventListener('pointermove', e => {
      if (!el.classList.contains('on')) return;
      this.ui.sizes[key] = Math.round(Math.max(MIN[key], Math.min(max(), value(e)))); this.apply();
    });
    el.addEventListener('pointerup', () => { el.classList.remove('on'); this.lastDrag = key; this.A.saveUI(); this.autoFit(); });
  }

  // ---------------------------------------------------------------- windows of their own
  popOut(n) {
    const g = this.ui.popGeom[n] || { w: n === 'view' ? 1280 : 900, h: n === 'view' ? 800 : 640 };
    const feat = `popup,width=${g.w},height=${g.h}` + (g.x != null ? `,left=${g.x},top=${g.y}` : '');
    const w = window.open(`/?panel=${n}`, `${this.A.state.app.slug}-${n}`, feat);
    if (!w) return toast('The browser blocked the new window. Allow pop-ups for this page, then try again.', true);
    this.popped[n] = w; if (this.ui.max === n) this.ui.max = null;
    this.apply(); this.A.saveUI();
    clearInterval(this.watch);
    this.watch = setInterval(() => {            // a window closed with its own close button
      for (const [k, x] of Object.entries(this.popped)) if (x && x.closed) { delete this.popped[k]; this.apply(); }
    }, 1000);
  }
  /** A pane that's in its own window: back into the main one. */
  dockBack(n) {
    if (this.A.only) { this.A.sync.send('dock', { panel: this.A.only, geom: geom() }); window.close(); return; }
    const w = this.popped[n]; delete this.popped[n];
    if (w && w !== true && !w.closed) w.close(); else this.A.sync.send('close', { panel: n });
    this.apply();
  }
  /** From the other windows: one says it holds a pane, or that it's going. */
  remote(m) {
    if (this.A.only) return;
    if (m.type === 'here' && !this.popped[m.panel]) { this.popped[m.panel] = true; this.apply(); }
    if (m.type === 'dock' || m.type === 'bye') {
      if (m.geom) this.ui.popGeom[m.panel] = m.geom;
      delete this.popped[m.panel]; this.apply(); this.A.saveUI();
    }
  }

  // ---------------------------------------------------------------- fit the panes to the video
  /** With "fit automatically" on: fit soon after the window, the panes or the clip changed. */
  autoFit() {
    if (!this.ui.autofit || this.A.only) return;
    clearTimeout(this.fitting);
    this.fitting = setTimeout(() => { if (!document.querySelector('.split.on')) this.fitVideo(true); }, 250);
  }
  /** Watch the video pane's size, for fitting automatically. */
  watchStage() {
    const st = $('#stage'); if (!st || this.stageWatch) return;
    this.stageWatch = new ResizeObserver(() => this.autoFit()); this.stageWatch.observe(st);
  }
  /** Change the pane sizes so the picture fills the video pane with no black margins. */
  fitVideo(quiet = false) {
    const c = this.A.viewer?.clip; if (!c) return;
    if (this.ui.max === 'view' || this.A.only) return quiet ? null : toast('The video fills this window, so there are no panes to resize.');
    const ar = c.media.width / c.media.height, st = $('#stage').getBoundingClientRect(), s = this.ui.sizes;
    if (!st.width || !st.height) return;
    if (quiet && Math.abs(st.width - st.height * ar) < 3) return;          // already fits
    const vis = n => !this.hidden(n), bodyW = $('#body').getBoundingClientRect().width, colH = $('#colL').getBoundingClientRect().height;
    const tryBottom = want => { if (!vis('time')) return false; const b = s.bottom + (st.height - want); if (b < MIN.bottom || colH - b < 160) return false; s.bottom = Math.round(b); return true; };
    const tryRight = want => { if (!vis('side') && !vis('map')) return false; const r = s.right + (st.width - want); if (r < MIN.right || bodyW - r < 320) return false; s.right = Math.round(r); return true; };
    // bars at the sides: make the picture taller, or else narrower; bars above and below: the reverse
    // After the timeline's height was dragged, keep it and change the width instead, and the other way round.
    const wide = st.width / st.height > ar, byWidth = this.lastDrag === 'bottom';
    const ok = byWidth ? (tryRight(st.height * ar) || tryBottom(st.width / ar))
      : wide ? (tryBottom(st.width / ar) || tryRight(st.height * ar)) : (tryRight(st.height * ar) || tryBottom(st.width / ar));
    if (!ok) return quiet ? null : toast('The panes can’t be resized that far. Make the window or the other panes smaller, then try again.', true);
    this.changed();
    requestAnimationFrame(() => this.A.viewer.fit());
  }
}

export const geom = () => ({ x: window.screenX, y: window.screenY, w: window.outerWidth, h: window.outerHeight });
