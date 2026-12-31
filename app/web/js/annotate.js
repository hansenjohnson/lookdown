// Annotating: the data of a flight's follows and measurements, drawing on the frame, undo, the step table's refresh,
// Metrics, the definitions in Settings, and what the timeline and map show. Annotate's tabs are in
// follow.js (Follow) and measure.js (Body Condition, Calibration). Everything stored is pixels of the original frame plus the frame;
// the server works out the rest and sends it all back after each change.
import { h, api, busy, toast, num, worldToPixel, MOD, fmt, info } from './util.js';
import { drawGlyph, glyphEl } from './glyphs.js';
import { Follows, STATES } from './follow.js';
import { Measures } from './measure.js';
import { Markups } from './markup.js';
import { vesselLane } from './vesselview.js';

const HIT_PX = 10;
const HOLD_S = 0.6;
/** What can be shown on the video, each on its own for paused frames and for playing. */
export const LAYERS = [['follow', 'Follow steps'], ['behaviors', 'Behaviors'], ['measurements', 'Measurements'], ['widths', 'Widths'], ['markup', 'Markup'], ['track', 'Track (nearby positions)'], ['labels', 'Labels']];
export const DEFAULT_LAYERS = { on: true, pause: { follow: true, behaviors: true, measurements: true, widths: true, markup: true, track: true, labels: true },
  play: { follow: true, behaviors: true, measurements: true, widths: false, markup: false, track: false, labels: false } };

export class Annotate {
  constructor(A) {
    this.A = A; this.fid = null; this.animals = []; this.animal = null; this.hover = null; this.undos = [];
    this.filter = { animal: '', type: '' }; this.draft = null; this.focus = null; this.sel = null;
    this.fol = new Follows(this); this.meas = new Measures(this); this.mk = new Markups(this);
    A.viewer.overlay = (g, v) => this.draw(g, v);
    Object.assign(A.viewer.on, {
      down: (p, s) => this.down(p, s), drag: (g, p) => this.dragTo(g, p), release: (g, p, m) => this.release(g, p, m),
      click: p => this.click(p), cancel: () => this.escape(), dbl: () => { if (this.mode === 'markup' && this.mk.drawing()) this.mk.finish(); },
    });
  }
  // the project's definitions (the defaults for a moment with no project, as while the program restarts)
  get T() { return this.A.state?.project?.template || this.A.state?.default_template; }
  get v() { return this.A.viewer; }
  get mode() { return this.A.page === 'measure' || this.A.page === 'camera' ? 'measure' : this.A.page === 'follow' ? 'follow' : this.A.page === 'markup' ? 'markup' : null; }
  /** Whether anything has been annotated in the flight open. */
  hasAny() { return !!(this.animals.length || this.fol.list.length || this.fol.rows.length || this.fol.behs.length || this.meas.list.length || this.mk.list.length); }
  label(aid) { return this.animals.find(a => a.id === aid)?.label ?? '?'; }

  // ---------------------------------------------------------------- loading and saving
  async load() {
    const f = this.A.flight; this.fid = f?.id || null;
    if (!f) { this.take({ animals: [], follows: [], steps: [], behaviors: [], measurements: [], markups: [] }); return this.changed(true); }
    try {
      const r = await api(`flight/${f.id}/annotations`);
      if (this.fid !== f.id) return;
      this.take(r);
    } catch (e) { toast(e.message, true); }
    this.changed(true);
  }
  take(r) {
    this.animals = r.animals; this.labels = r.labels || {}; this.fol.take(r); this.meas.take(r); this.mk.take(r);
    if (!this.animals.some(a => a.id === this.animal)) this.animal = this.animals[0]?.id || null;
  }
  /** One change on the server; everything comes back, worked out again. */
  async call(url, body = null, method = 'POST') {
    const V = this.A.flight?.viewing;
    if (V) throw new Error(`These are ${V.analyst}’s annotations, shown read only. Choose Your annotations at the top to change your own.`);
    const r = await api(url, body, method);
    this.take(r); this.told(); this.changed(); return r;
  }
  remember(run) { this.undos.push(run); if (this.undos.length > 200) this.undos.shift(); }
  /** Other windows of this program reload this flight's annotations. */
  told() { this.A.sync?.send('ann', { fid: this.fid }); }
  undo() { const u = this.undos.pop(); if (!u) return toast('Nothing to undo.'); busy(null, async () => { await u(); this.fol.active && this.fol.go(this.fol.k); }); }

  // ---------------------------------------------------------------- where we are
  here() {
    const v = this.v;
    if (!v.clip || v.playing || v.frame == null) return null;
    return { clip: v.clip.id, frame: v.frame, media_s: v.t };
  }
  /** While playing: what was made in the last moment, and how long ago (s). */
  recent(list) {
    const v = this.v; if (!v.clip) return [];
    const half = v.clip.media.fps[1] / v.clip.media.fps[0] / 2;
    return list.filter(x => x.clip === v.clip.id && x.media_s <= v.t + half && v.t - x.media_s < HOLD_S).map(x => [x, Math.max(0, v.t - x.media_s)]);
  }
  /** Annotating needs a name, so every annotation says who made it. */
  nameless() {
    if ((this.A.state.settings?.annotator || '').trim()) return false;
    toast('Enter your name as the annotator first. It goes with every annotation.', true);
    this.A.goPage('general'); setTimeout(() => document.getElementById('annotator-input')?.focus(), 50);
    return true;
  }
  utcOf(m) { const c = this.A.flight.clips.find(x => x.id === m.clip), u = c && this.A.utc0(c); return u == null ? null : u + m.media_s; }
  /** The animal for a new follow or measurement: the one whose Field ID was typed, or a new one made now (with the Field ID
   *  and EGNO typed, or the next free letter). */
  async animalId() {
    if (this.animal && this.animals.some(a => a.id === this.animal)) return this.animal;
    const want = this.newAnimal || {};
    const r = await api(`flight/${this.fid}/animals`, { label: want.label || '', catalog: want.catalog || '' });
    this.animals = r.animals; this.animal = r.animals.at(-1).id; this.newAnimal = null; this.told();
    this.renderSide(); return this.animal;
  }
  /** The next Field ID not used in this flight: A, B, C… */
  nextLabel() {
    const used = new Set(this.animals.map(a => a.label));
    for (let i = 0; i < 1000; i++) { const c = String.fromCharCode(65 + i % 26) + (i < 26 ? '' : Math.floor(i / 26)); if (!used.has(c)) return c; }
    return '';
  }
  escape() {
    if (this.mode === 'measure' && this.meas.key({ key: 'Escape' })) return;
    if (this.mode === 'follow' && this.fol.key({ key: 'Escape' })) return;
    if (this.mode === 'markup' && this.mk.key({ key: 'Escape' })) return;
    this.focus = null; this.sel = null; this.v.draw(); this.markTable();
  }
  /** A key press. Returns true if it was ours. Follow keys work in Follow, measuring keys in Measure. */
  key(e) {
    const k = e.key.toLowerCase();
    if ((e.metaKey || e.ctrlKey) && k === 'z') { this.undo(); return true; }
    if (e.metaKey || e.ctrlKey || e.altKey) return false;
    if (this.A.horizonPick && (k === 'enter' || k === 'escape' || k === 'backspace')) { this.A.horizonKey(k); return true; }
    if (this.A.alignPick && k === 'escape') { this.A.alignKey(k); return true; }
    if (k === 'l' && !e.shiftKey && !(this.mode === 'follow' && this.fol.active && this.fol.T.behaviors.some(b => b.key === 'l'))) { this.A.toggleLayers(); return true; }
    if (this.mode === 'follow' && this.fol.key(e)) return true;
    if (this.mode === 'measure' && this.meas.key(e)) return true;
    if (this.mode === 'markup' && this.mk.key(e)) return true;
    if (k === 'escape' && (this.focus || this.sel)) { this.escape(); return true; }
    return false;
  }

  // ---------------------------------------------------------------- pointer
  handles() { return this.mode === 'follow' ? this.fol.handles() : this.mode === 'measure' ? this.meas.handles() : this.mode === 'markup' ? this.mk.handles() : []; }
  down(p, s) {
    if (this.mode === 'markup' && this.mk.draft?.step === 2) return null;            // a click places a point
    if (this.mode === 'measure' && (this.meas.tool || this.meas.armLm)) return null;        // a click places, not grabs
    if (this.mode === 'measure') { const k = this.meas.hitSkip(p, s); if (k != null) return { id: 'skipx', k }; }
    if (this.mode === 'follow' && this.fol.arm) return null;
    let best = null, bd = HIT_PX;
    for (const hd of this.handles()) { const d = Math.hypot(hd.p[0] - p[0], hd.p[1] - p[1]) * s; if (d < bd) { bd = d; best = hd; } }
    if (!best) {                // a saved annotation's label: dragged to where it can be read
      const b = !this.v.playing && [...(this.labelBoxes || [])].reverse().find(q => p[0] >= q.x0 && p[0] <= q.x1 && p[1] >= q.y0 && p[1] <= q.y1);
      return b ? { id: 'label', key: b.key, start: p, orig: this.labels?.[b.key] || null } : null;
    }
    if (best.id === 'step') return { id: 'step', i: best.i };
    if (best.id === 'mk') return this.mk.grab(best);
    return this.meas.grab(best);
  }
  dragTo(g, p) {
    if (g.id === 'skipx') return;
    if (g.id === 'label') { const o = g.orig || [0, 0]; (this.labels ||= {})[g.key] = [o[0] + p[0] - g.start[0], o[1] + p[1] - g.start[1]]; g.moved = true; return this.v.draw(); }
    p = [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100];
    if (g.id === 'step') return this.fol.drag(g.i, p);
    if (g.id === 'mk') return this.mk.drag(g, p);
    this.meas.drag(g, p);
  }
  release(g, p, moved) {
    if (g.id === 'label') {
      if (!moved || !g.moved) return;
      const now = this.labels[g.key], put = off => this.call(`flight/${this.fid}/labels`, { key: g.key, off }, 'PUT');
      const back = g.orig;
      return busy(null, async () => { await put(now.map(x => Math.round(x * 10) / 10)); this.remember(() => put(back)); });
    }
    if (g.id === 'step') return this.fol.picked(g.i, moved);
    if (g.id === 'skipx') { if (!moved) this.meas.skipWidth(this.meas.get(this.meas.sel), g.k); return; }
    if (g.id === 'mk') return this.mk.release(g, p, moved);
    this.meas.release(g, p, moved);
  }
  click(p) {
    if (this.A.alignPick) return this.A.alignClick(p);           // RGB–thermal alignment: a pair's point
    if (this.A.horizonPick) { this.A.horizonPick.pts.push(p.map(x => Math.round(x * 100) / 100)); this.v.draw(); this.renderSide(); return; }      // Fit to horizon
    if (this.mode === 'follow' && this.fol.active) return this.fol.click(p);
    if (this.mode === 'measure') return this.meas.click(p);
    if (this.mode === 'markup') return this.mk.click(p);
    if (this.focus || this.sel) { this.focus = null; this.sel = null; this.v.draw(); }
  }
  cursor(p) { this.hover = p; if (this.meas.cursorMoved() || this.mk.cursorMoved() || this.fol.arm?.pts) this.v.draw(); }

  // ---------------------------------------------------------------- drawing on the frame
  /** Whether a layer of annotations shows on the video now (paused or playing). With annotations hidden (L) nothing does.
   *  Otherwise something picked on the map, the timeline or in a table (focus), or selected, shows even if its layer is off. */
  show(layer, key = null) {
    const L = this.A.ui?.layers || DEFAULT_LAYERS, mode = this.v.playing ? 'play' : 'pause';
    if (L.on === false) return false;                 // annotations hidden (L): nothing, picked or not
    if (key && (key === this.focus || key === this.sel || key === `m:${this.meas.sel}`)) return true;
    return L[mode]?.[layer] ?? DEFAULT_LAYERS[mode][layer];
  }
  draw(g, v) {
    if (!this.A.state?.project || !this.T) return;
    const pose = this.v.pose, S = ([x, y]) => [v.x + x * v.s, v.y + y * v.s], trail = this.A.ui?.trail_s ?? 15, playing = this.v.playing;
    // a label: outlined in round joins (mitered ones spike out of letters such as M and V). With a key (a saved annotation's),
    // it can be dragged: its offset, in the original's pixels, is kept with the flight's annotations, joined by a thin line
    this.labelBoxes = [];
    const text = (s, [x, y], color, key) => {
      g.save(); g.font = '600 12px system-ui'; g.lineJoin = 'round'; g.miterLimit = 2;
      const off = key && this.labels?.[key];
      if (off) {
        const x1 = x + off[0] * v.s, y1 = y + off[1] * v.s;
        if (Math.hypot(x1 - x, y1 - y) > 6) {
          g.globalAlpha = 0.7; g.strokeStyle = color; g.lineWidth = 1; g.beginPath(); g.moveTo(x - 6, y + 4); g.lineTo(x1, y1 - 4); g.stroke(); g.globalAlpha = 1;
        }
        x = x1; y = y1;
      }
      g.lineWidth = 3; g.strokeStyle = 'rgba(0,0,0,.8)'; g.strokeText(s, x, y); g.fillStyle = color; g.fillText(s, x, y);
      if (key && !this.exporting) { const w = g.measureText(s).width; this.labelBoxes.push({ key, x0: (x - v.x) / v.s, y0: (y - 13 - v.y) / v.s, x1: (x + w - v.x) / v.s, y1: (y + 4 - v.y) / v.s }); }
      g.restore();
    };
    const show = (layer, key) => this.show(layer, key);
    // where each animal was in nearby seconds (its step positions), put into this frame through the logs
    if (trail > 0 && pose?.position && !playing && show('track')) {
      const now = pose.utc, tracks = {};
      for (const r of this.fol.rows) {
        if (r.lat == null || r.utc == null || Math.abs(r.utc - now) > trail || (r.clip === this.v.clip.id && r.frame === this.v.frame)) continue;
        (tracks[r.animal_id] ??= []).push(r);
      }
      for (const [aid, rs] of Object.entries(tracks)) {
        const color = this.fol.animalColor(aid), q = rs.sort((a, b) => a.utc - b.utc).map(r => worldToPixel(pose, r.lat, r.lon)).filter(Boolean).map(S);
        g.save(); g.globalAlpha = 0.6; g.strokeStyle = color; g.lineWidth = 1.5; g.setLineDash([4, 4]);
        g.beginPath(); q.forEach((a, i) => i ? g.lineTo(...a) : g.moveTo(...a)); g.stroke(); g.restore();
        q.forEach(a => drawGlyph(g, 'circle', ...a, 3, color, { alpha: 0.6 }));
      }
    }
    this.meas.draw(g, v, S, text, show, list => this.recent(list));
    this.mk.draw(g, v, S, text, show);
    const ap = this.A.alignPick;              // RGB–thermal alignment: the thermal point of the pair being marked, while on the thermal video
    if (ap?.thermal && this.v.clip?.sensor === 'thermal') drawGlyph(g, 'target', ...S(ap.thermal), 6, '#7fffd4');
    const hp = this.A.horizonPick;            // Fit to horizon: the points marked along the real horizon
    if (hp?.pts.length) {
      const q = hp.pts.map(S);
      g.save(); for (const [cl, w] of [['rgba(0,0,0,.7)', 4], ['#7fffd4', 2]]) { g.strokeStyle = cl; g.lineWidth = w; g.beginPath(); q.forEach((a, i) => i ? g.lineTo(...a) : g.moveTo(...a)); g.stroke(); }
      q.forEach(a => drawGlyph(g, 'target', ...a, 5, '#7fffd4')); g.restore();
      text('Real horizon', [q[0][0] + 8, q[0][1] - 10], '#7fffd4');
    }
    this.fol.draw(g, v, S, text, show);
    // behaviors at this frame (or in the last moment while playing), in the corner
    const now = this.v.clip ? (this.A.utc0(this.v.clip) ?? null) : null; let row = 0;
    const behs = playing ? this.recent(this.fol.behs).map(([x]) => x) : this.fol.behs.filter(x => x.clip === this.v.clip?.id && x.frame === this.v.frame);
    for (const x of behs) {
      if (!show('behaviors', 'b:' + x.id)) continue;
      const y = v.y + 18 + row++ * 19, d = this.fol.beh(x.type);
      drawGlyph(g, 'diamond', v.x + 16, y, 5, d.color);
      text(`${x.animal}: ${x.type_name}`, [v.x + 28, y + 4], '#fff');
    }
    void now;
    if (this.A.ui?.layers?.on === false && !playing && !this.exporting) {          // say so, so an empty picture isn't a surprise
      g.font = '600 11px system-ui'; const m = 'Annotations hidden (L)', w = g.measureText(m).width + 14;
      g.fillStyle = 'rgba(17,24,31,.75)'; g.fillRect(v.x + 8, v.y + v.s * this.v.size[1] - 30, w, 20); g.fillStyle = '#fff'; g.fillText(m, v.x + 15, v.y + v.s * this.v.size[1] - 16);
    }
  }

  /** The width template, in the definitions: width as % of body length at each place along the body. */
  widthTemplate(M, num_) {
    const W = M.width_template ||= { name: '', pct_bl: [] }, rows = W.pct_bl;
    return [
      h('div', { class: 'field' }, h('span', {}, 'Name'), h('input', { type: 'text', value: W.name || '', 'aria-label': 'Width template name', oninput: e => { W.name = e.target.value; } })),
      h('div', { class: 'tablewrap', style: 'max-height:220px' }, h('table', { class: 'defs' }, h('tr', {}, h('th', {}, 'At (% of length)'), h('th', {}, 'Width (% of length)'), h('th', {}, '')),
        rows.map((r, i) => h('tr', {}, h('td', {}, num_(r[0], v => { r[0] = v; }, { step: '0.5', 'aria-label': `Place ${i + 1}` })),
          h('td', {}, num_(r[1], v => { r[1] = v; }, { step: '0.1', 'aria-label': `Width at ${r[0]}%` })),
          h('td', {}, h('button', { 'aria-label': 'Remove', onclick: () => { rows.splice(i, 1); this.renderSide(); } }, '×')))))),
      h('div', { class: 'row' }, h('button', { onclick: () => { rows.push([Math.min(99, (rows.at(-1)?.[0] ?? 0) + 5), rows.at(-1)?.[1] ?? 10]); this.renderSide(); } }, 'Add a row'),
        h('button', { onclick: () => { M.width_template = structuredClone(this.A.state.default_template.measure.width_template); this.renderSide(); } }, 'Published values'))];
  }

  // ---------------------------------------------------------------- what changed
  changed(all = false) {
    this.v.draw(); this.renderHere(); this.renderTable(); this.A.annChanged?.(all); this.A.refreshStatus?.();
    if (this.A.page === 'metrics') { clearTimeout(this.mt); this.mt = setTimeout(() => this.renderMetrics(), 300); }
    this.renderSide();
  }
  renderSide() { if (this.mode || this.A.page === 'definitions') this.A.side(); }
  /** On a new frame: what depends on the frame on screen. */
  renderHere() {
    this.fol.tick();
    if ((this.mode === 'measure' || this.mode === 'markup') && this.lastFrame !== this.v.frame) { this.lastFrame = this.v.frame; if (!this.v.playing) this.A.side(); }
  }

  // ---------------------------------------------------------------- shared by both tabs
  /** The animal, as two cells: its Field ID in this flight (A, B, C…) and its EGNO (catalog ID, optional).
   *  For a new follow or measurement (no `pick`): typing a Field ID the flight has picks that animal (and shows its EGNO);
   *  a new one is made when the follow or measurement starts. For an open record (`value` its animal, `pick` to give it
   *  to another): a Field ID the flight has moves the record to that animal; a new one moves it to a new animal. An EGNO
   *  typed for an animal the flight has is saved at once, for all its records. */
  animalPicker(value = this.animal, pick = null) {
    const an = this.animals.find(a => a.id === value), pending = !pick && !an ? (this.newAnimal ||= {}) : null;
    const listId = 'field-ids-' + (pick ? 'open' : 'new');
    const egno = h('input', { type: 'text', value: an ? an.catalog : pending.catalog || '', placeholder: 'optional', 'aria-label': 'EGNO', style: 'width:110px',
      onchange: e => {
        const v = e.target.value.trim(), cur = this.animals.find(a => a.id === (pick ? value : this.animal));
        if (!cur) { (this.newAnimal ||= {}).catalog = v; return; }
        busy(e.target, async () => { const r = await api(`flight/${this.fid}/animals/${cur.id}`, { catalog: v }, 'PATCH'); this.animals = r.animals; this.told(); this.changed(true); });
      } });
    const field = h('input', { type: 'text', value: an ? an.label : pending.label || '', placeholder: an ? '' : this.nextLabel(), list: listId, 'aria-label': 'Field ID', style: 'width:70px',
      onchange: e => {
        const v = e.target.value.trim(), got = this.animals.find(a => a.label.toLowerCase() === v.toLowerCase());
        if (!pick) {          // a new record: pick the animal, or keep the new Field ID for when it starts
          if (got) { this.animal = got.id; this.newAnimal = null; } else { this.animal = null; this.newAnimal = { label: v, catalog: egno.value.trim() }; }
          return this.renderSide();
        }
        if (!v) { e.target.value = an?.label || ''; return toast('An animal needs a Field ID.', true); }
        // the record goes to that animal, or a new one; the old animal goes if nothing else is of it
        const drop = old => api(`flight/${this.fid}/animals/${old}`, null, 'DELETE').then(x => { this.animals = x.animals; this.told(); this.renderSide(); }).catch(() => {});
        if (got) { if (got.id !== value) busy(null, async () => { await pick(got.id); drop(value); }); return; }
        busy(e.target, async () => {
          const r = await api(`flight/${this.fid}/animals`, { label: v, catalog: '' }); this.animals = r.animals;
          await pick(r.animals.at(-1).id); drop(value);
        });
      } });
    return h('div', { class: 'field' },
      h('span', {}, 'Field ID'), h('div', { class: 'row' }, field, h('datalist', { id: listId }, this.animals.map(a => h('option', { value: a.label }, a.catalog ? `EGNO ${a.catalog}` : ''))),
        !pick && !an ? h('span', { class: 'muted' }, this.animals.length ? 'new animal' : '') : null),
      h('span', {}, 'EGNO'), egno);
  }
  whoNote() {
    const set = this.A.state.settings || {}, clip = this.A.clip, S = clip && this.A.flight.resolved.sync.clips[clip.id];
    return [h('p', { class: 'muted' }, set.annotator ? `Annotating as ${set.annotator}. ` : h('span', { style: 'color:var(--alert)' }, 'No annotator name yet. '),
      h('button', { class: 'link', onclick: () => this.A.goPage('general') }, set.annotator ? 'Change' : 'Set it in Settings')),
      S && S.utc0 == null ? h('div', { class: 'box warn' }, h('p', {}, 'This clip has no time yet, so annotations get no position. Set its clock in Setup › Sync.')) : null];
  }

  /** Go to a record, picked on the timeline, the map or in a table: a step, a behavior or a measurement.
   *  show: also open the page it belongs on, with it picked out in its table. open: open it to change it (a measurement or
   *  a follow); the timeline and map only look. It shows on the video even if its layer is hidden. */
  go(x, show = false, open = true) {
    if (x.vessel) return this.A.goUTC(x.vessel.utc);          // a fix of the vessel's track: that moment
    if (x.step || x.interval) return this.goStep(x.step || x.interval, show, open);
    if (x.markup) {           // a markup: its frame, picked out in the Markup tab's list
      const m = x.markup; this.lastPicked = 'markup'; this.focus = this.sel = 'k:' + m.id;
      this.A.goClip(m.clip, m.media_s + 0.0002);
      if (open && this.A.page === 'markup' && this.mk.sel) this.mk.sel = m.id;      // a box already open follows; otherwise only look (Edit opens it)
      if (show && this.A.page !== 'markup') this.A.goPage('markup'); else this.renderSide();
      this.A.timeline?.setMarks(this.events()); this.v.draw(); return this.showPicked();
    }
    const it = x.beh || x.meas, isB = !!x.beh;
    this.lastPicked = isB ? 'behavior' : 'measurement';
    this.focus = isB ? 'b:' + it.id : 'm:' + it.id; this.sel = this.focus;
    this.A.goClip(it.clip, it.media_s + 0.0002);
    if (!isB && open) { this.meas.sel = it.id; this.meas.stage = it.type === 'body_condition' ? this.meas.stage || (it.pts.length >= 2 ? 'line' : 'landmarks') : null; }
    if (!isB && !open && this.meas.sel !== it.id) this.meas.done();          // only looking: its frame, with it shown
    const own = isB ? 'follow' : it.kind === 'calibration' ? 'camera' : 'measure';
    if (isB && it.follow) this.fol.tableFor = it.follow;          // a behavior shows in its follow's step table
    if (show && this.A.page !== own) this.A.goPage(own);
    else this.renderSide();
    this.A.timeline?.setMarks(this.events());
    this.showPicked();
  }
  goStep(r, show, open = true) {
    if (open) this.fol.goRow(r, false);
    else {            // only looking: its frame, and its follow's step table with the step picked out
      this.lastPicked = 'step'; this.focus = this.sel = `iv:${r.follow}:${r.k}`; this.fol.tableFor = r.follow;
      this.A.goClip(r.clip, r.media_s + 0.0002);
      if (!show || this.A.page === 'follow') this.renderSide();
    }
    if (show && this.A.page !== 'follow') this.A.goPage('follow');
    this.v.draw(); this.showPicked();
  }
  /** The record picked on the timeline or map, scrolled into view in its table. */
  showPicked() { requestAnimationFrame(() => document.querySelector('#side-body tr.picked')?.scrollIntoView({ block: 'nearest' })); }
  /** Move a behavior to the frame on screen. */
  async retime(x) {
    const here = this.here();
    if (!here) { if (this.v.playing) await this.v.pause(); return toast('Pause on a frame first.'); }
    const back = { clip: x.clip, frame: x.frame, media_s: x.media_s };
    await this.call(`flight/${this.fid}/behaviors/${x.id}`, here, 'PATCH');
    this.remember(() => this.call(`flight/${this.fid}/behaviors/${x.id}`, back, 'PATCH'));
    toast(`${x.type_name} moved to ${fmt.time(this.utcOf(here))}.`);
  }

  // ---------------------------------------------------------------- Settings › Annotations
  definitionsTab() {
    if (!this.A.state.project) return [h('p', { class: 'muted' }, 'Open a project to see and change its definitions.')];
    this.draft ??= structuredClone(this.T);
    const D = this.draft, F = D.follow, M = D.measure;
    const color = r => h('input', { type: 'color', value: r.color, 'aria-label': 'Color', oninput: e => { r.color = e.target.value; } });
    const num_ = (val, set, attrs) => h('input', { type: 'number', value: val ?? '', style: 'width:5em', oninput: e => set(e.target.value === '' ? null : +e.target.value), ...attrs });
    const ratios = Object.entries(M.hw_ratios || {});
    return h('div', {}, h('h2', {}, 'Annotation definitions', info('For the whole project. Saved together, with the button at the bottom.')),
      h('h3', {}, 'Follow'),
      h('h4', {}, 'Body parts and heading', info('A step’s position is the first of these marked, in the order under Position from. Speeds only join steps that marked the same part.')),
      h('table', { class: 'defs' }, F.parts.map(p => h('tr', {}, h('td', {}, color(p)), h('td', {}, p.name), h('td', {}, h('kbd', {}, p.key)))),
        h('tr', {}, h('td', {}, color(F.heading)), h('td', {}, 'Heading line'), h('td', {}, h('kbd', {}, 'H')))),
      h('div', { class: 'field' }, h('span', {}, 'Position from'), h('select', { 'aria-label': 'Position order', onchange: e => { F.position_order = e.target.value.split(','); } },
        [['blowholes', 'rostrum', 'approximate'], ['rostrum', 'blowholes', 'approximate']].map(o => h('option', { value: o.join(','), selected: o.join(',') === F.position_order.join(',') },
          o.map(x => F.parts.find(p => p.id === x).name.toLowerCase()).join(', then '))))),
      h('h4', {}, 'Behaviors', info('Keys A Z V 1–5 H N G L are taken while following.')),
      h('table', { class: 'defs' }, F.behaviors.map((r, i) => h('tr', {}, h('td', {}, color(r)),
        h('td', {}, h('input', { type: 'text', value: r.name, 'aria-label': 'Name', oninput: e => { r.name = e.target.value; } })),
        h('td', {}, h('input', { type: 'text', value: r.key || '', maxLength: 1, style: 'width:2.2em', 'aria-label': 'Key', oninput: e => { r.key = e.target.value; } })),
        h('td', {}, r.id === 'other' ? h('span', { class: 'muted' }, 'named each time') : h('button', { 'aria-label': 'Remove', onclick: () => { F.behaviors.splice(i, 1); this.renderSide(); } }, '×'))))),
      h('button', { onclick: () => { F.behaviors.splice(Math.max(0, F.behaviors.length - 1), 0, { name: 'New behavior', key: '', color: '#cccccc' }); this.renderSide(); } }, 'Add a behavior'),
      h('h3', {}, 'Body condition', info('As in CollatriX. Volume: frustums between neighboring widths; 0% and 100% count as the ends of the body (zero width). SA: the outline from above over the range, from a parabola fitted to the widths or from trapezoids. BAI = SA / (length of the range)² × 100. Skipped widths are filled in from their neighbors for volume and trapezoids.')),
      h('div', { class: 'field' },
        h('span', {}, 'Widths every'), h('select', { 'aria-label': 'Width spacing', onchange: e => { M.width_step_pct = +e.target.value; } }, [2, 2.5, 4, 5, 10, 12.5, 20].map(x => h('option', { value: String(x), selected: x === M.width_step_pct }, `${x}% of length`))),
        h('span', {}, 'Body volume'), h('div', { class: 'row nowrap' }, h('select', { 'aria-label': 'Volume method', onchange: e => { M.volume_method = e.target.value; } },
          [['circle', 'Circular'], ['ellipse', 'Elliptical']].map(([k, n]) => h('option', { value: k, selected: k === M.volume_method }, n))),
          ' frustums, ', num_(M.volume_range[0], v => { M.volume_range[0] = v; }, { min: 0, max: 100, 'aria-label': 'Volume from %' }), '–', num_(M.volume_range[1], v => { M.volume_range[1] = v; }, { min: 0, max: 100, 'aria-label': 'Volume to %' }), '%'),
        h('span', {}, 'Surface area, BAI'), h('div', { class: 'row nowrap' }, h('select', { 'aria-label': 'BAI method', onchange: e => { M.bai_method = e.target.value; } },
          [['parabola', 'Parabola'], ['trapezoid', 'Trapezoids']].map(([k, n]) => h('option', { value: k, selected: k === M.bai_method }, n))),
          ' ', num_(M.bai_range[0], v => { M.bai_range[0] = v; }, { min: 0, max: 100, 'aria-label': 'BAI from %' }), '–', num_(M.bai_range[1], v => { M.bai_range[1] = v; }, { min: 0, max: 100, 'aria-label': 'BAI to %' }), '%'),
        h('span', {}, 'Volume needs'), h('div', { class: 'row nowrap' }, num_(M.volume_min_widths, v => { M.volume_min_widths = v ?? 0; }, { min: 0, max: 99, 'aria-label': 'Widths volume needs' }),
          ' widths from ', num_(M.volume_min_range[0], v => { M.volume_min_range[0] = v; }, { min: 0, max: 100, 'aria-label': 'Volume widths from %' }), '–',
          num_(M.volume_min_range[1], v => { M.volume_min_range[1] = v; }, { min: 0, max: 100, 'aria-label': 'Volume widths to %' }), '%'),
        h('span', {}, 'Averages leave out'), h('select', { 'aria-label': 'Leave out grade', onchange: e => { M.exclude_grade = e.target.value ? +e.target.value : null; } },
          [['3', 'a grade of 3 (poor)'], ['2', 'a grade of 2 or 3'], ['', 'nothing']].map(([k, n]) => h('option', { value: k, selected: String(M.exclude_grade ?? '') === k }, n)))),
      h('h4', {}, 'Body Condition Metric Requirements', info('Which grades bear on each measure: a measure leaves out a measurement graded as poor (as set above) only where that grade is ticked for it. ' + this.A.state.kinds.grades.map(g => `${g.letter} ${g.name.toLowerCase()}`).join(', ') + '. A poorly seen outline (G) leaves out widths and body condition, but not length or landmarks.')),
      h('table', { class: 'defs grade-use' }, h('tr', {}, h('th', {}), this.A.state.kinds.grades.map(g => h('th', { title: g.name }, g.letter))),
        Object.entries(this.A.state.kinds.grade_groups).map(([k, n]) => h('tr', {}, h('td', {}, n), this.A.state.kinds.grades.map(g => h('td', {},
          h('input', { type: 'checkbox', 'aria-label': `${g.name} counts for ${n}`, title: g.name, checked: (M.grade_use[k] || []).includes(g.id),
            onchange: e => { const v = new Set(M.grade_use[k] || []); e.target.checked ? v.add(g.id) : v.delete(g.id); M.grade_use[k] = [...v]; } })))))),
      h('h4', {}, 'Width template: where widths start', info('A width not placed yet is shown at this width (scaled by the midline’s length), so dragging starts close. The published values are southern right whale mothers late in pregnancy, read off Christiansen et al. (2022), Fig. 5B; 90% is set to 85%’s value and 95% to 70%’s, for the flukes. Between rows the width is interpolated.')),
      ...this.widthTemplate(M, num_),
      h('h4', {}, 'Height:width ratios (elliptical volume only)', info('Pairs of percent of length and height:width ratio, from a study of the species (for example Christiansen et al. 2019). Between them the ratio is interpolated; past the ends, the nearest is used.')),
      h('table', { class: 'defs' }, ratios.map(([k, v]) => h('tr', {}, h('td', {}, `at ${k}%`), h('td', {}, num_(v, x => { M.hw_ratios[k] = x; }, { step: '0.01', 'aria-label': `Ratio at ${k}%` })),
        h('td', {}, h('button', { 'aria-label': 'Remove', onclick: () => { delete M.hw_ratios[k]; this.renderSide(); } }, '×'))))),
      h('div', { class: 'row' }, h('input', { type: 'text', id: 'ratio-add', placeholder: 'e.g. 5 0.6, 10 0.7, 15 0.75', style: 'width:18em', 'aria-label': 'Ratios to add' }),
        h('button', { onclick: () => { const s = document.getElementById('ratio-add').value; for (const m of s.matchAll(/([\d.]+)\s*[%:= ]\s*([\d.]+)/g)) (M.hw_ratios ||= {})[String(+m[1])] = +m[2]; this.renderSide(); } }, 'Add')),
      h('div', { class: 'row', style: 'margin-top:10px' },
        h('button', { class: 'primary', onclick: e => busy(e.target, async () => { this.A.state = await api('project/template', D, 'PUT'); this.draft = null; toast('Definitions saved.'); await this.load(); this.A.sync?.send('state'); }) }, 'Save definitions'),
        h('button', { onclick: () => { this.draft = null; this.renderSide(); } }, 'Discard changes'),
        h('button', { onclick: () => { const d = structuredClone(this.A.state.default_template); this.draft = d; this.renderSide(); toast('The defaults are in the form. Save to keep them.'); } }, 'Defaults')));
  }

  // ---------------------------------------------------------------- the step table (Annotate › Follow, View table)
  /** The open step table (Annotate › Follow, View table) drawn again, after a change. */
  renderTable() { const el = document.getElementById('step-table'); if (el && this.fol.tableFor) el.replaceWith(this.fol.stepTable()); }
  /** On a new frame: the step on screen is marked in the step table. */
  markTable() {
    const el = document.getElementById('step-table'); if (!el) return;
    const k = this.fol.stepHere();
    for (const tr of el.querySelectorAll('tr[data-k]')) tr.classList.toggle('cur', k != null && +tr.dataset.k === k);
  }

  // ---------------------------------------------------------------- the Metrics tab
  metricsTab() {
    const el = h('div', { id: 'metrics-body' }, h('p', { class: 'muted' }, 'Working it out…'));
    this.renderMetrics(el);
    return [el];
  }
  async renderMetrics(el = document.getElementById('metrics-body')) {
    if (!el || !this.fid) return;
    let M;
    try { M = await api(`flight/${this.fid}/metrics`); } catch (e) { return el.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)); }
    const st = (x, n = 2, u = '') => x?.n ? `${num(x.median, n)}${u} median, ${num(x.mean, n)} mean (n ${x.n})` : '–';
    const sp = x => x?.n ? `${fmt.speed(x.median)} median, ${fmt.speed(x.mean)} mean (n ${x.n})` : '–';
    const card = S => { const I = S.steps;
      return h('div', { class: 'box metric' },
        h('div', { class: 'row' }, h('b', { class: 'grow' }, `Follow ${S.label}: ${fmt.time(S.start_utc)}–${S.open ? 'open' : fmt.time(S.end_utc)} ${fmt.zoneShort()}`),
          h('button', { onclick: () => { this.fol.open(S.follow); this.A.goPage('follow'); } }, 'Open')),
        h('p', { class: 'muted' }, `${num(S.duration_s, 0)} s · ${I.marked} steps marked${I.grid ? ` of ${I.grid}` : ''} (every ${S.interval_s} s) · ${I.position} positions · ${I.heading} headings · ${I.flagged} flagged`),
        h('table', { class: 'kv' }, [
          ['Time above water', `${num(S.time_above_s, 0)} s${S.above_fraction == null ? '' : ` (${Math.round(100 * S.above_fraction)}% of the time in view)`}`],
          ['Time below water', `${num(S.time_below_s, 0)} s${S.above_fraction == null ? '' : ` (${100 - Math.round(100 * S.above_fraction)}% of the time in view)`}`],
          ['Out of view', `${num(S.time_out_s, 0)} s`],
          ['Swim speed', sp(S.swim_speed_mps.all)], ['… above / below', `${fmt.speed(S.swim_speed_mps.above.median)} / ${fmt.speed(S.swim_speed_mps.below.median)} median`],
          ['Net speed', S.net_speed_mps == null ? '–' : `${fmt.speed(S.net_speed_mps)}, first to last position`],
          ['Turning rate', st(S.turning_rate_dps.all, 1, '°/s')],
          ['Blow rate', S.blows.per_min == null ? `${S.blows.n} blows` : `${num(S.blows.per_min, 2)} per minute of follow, ${num(S.blows.per_min_in_view, 2)} per minute in view (${S.blows.n} blows)`],
        ].map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v))))); };
    const f = this.fid;
    el.replaceChildren(
      h('h2', {}, 'Metrics'),
      h('h3', {}, 'Follows'),
      ...(M.summaries.length ? M.summaries.map(card) : [h('p', { class: 'muted' }, 'No follows yet. Start one in Annotate › Follow.')]),
      h('h3', {}, 'Measurements'),
      ...this.measureSummary(M.measurements),
      h('p', { class: 'muted' }, `Swim speed is over the ground, between positions of the same body part up to ${M.settings.speed_window_s / 2} s either side of each step. Turning rate is from one step to the next. Times count the steps in each state, so they are to within half a step at each end; the steps are too far apart to time each surfacing or dive.`));
  }
  measureSummary(S) {
    const sd = (x, f = fmt.dist) => x?.n ? `${f(x.mean)}${x.sd != null ? ` ± ${f(x.sd)}` : ''} (n ${x.n}${x.cv != null ? `, CV ${num(100 * x.cv, 1)}%` : ''})` : '–';
    const n2 = x => num(x, 2);
    const K = this.A.state.kinds, lmn = id => (K.landmarks.find(l => l.id === id)?.name || id).replace(/ \(.*\)$/, '').toLowerCase();
    const shape = g => g.type !== 'body_condition' ? '' : g.body_condition ? ' (from the top, rostrum tip to fluke notch)'
      : ` from the ${g.view}, ${g.length_from ? `${lmn(g.length_from)} to ${lmn(g.length_to)}` : 'no midline'}: ${g.cross}s, not body condition`;
    const out = S.animals.map(g => h('div', { class: 'box metric' },
      h('b', {}, `Animal ${g.animal}: ${K.animal_measures.find(d => d.id === g.type)?.name ?? g.type}${shape(g)}`),
      h('p', { class: 'muted' }, `${g.n} measured${g.type === 'body_condition' && S.exclude_grade && (g.n_used < g.n || g.n_used_body < g.n || g.n_used_landmarks < g.n)
        ? `. Metrics relying on categories graded ${S.exclude_grade === 3 ? '3' : `${S.exclude_grade} or 3`} were not calculated: ${g.n_used} used for length, ${g.n_used_body} for widths and body condition, ${g.n_used_landmarks} for landmarks` : ''}${g.incomplete ? `. ${g.incomplete} not complete (no midline, or not every grade), left out` : ''}.`),
      h('table', { class: 'kv' }, [[g.type !== 'body_condition' || g.body_condition || !g.length_from ? 'Length' : `Length, ${lmn(g.length_from)} to ${lmn(g.length_to)}`, sd(g.length_m)],
        ...(g.body_condition ? [['Body volume', sd(g.volume_m3, x => `${n2(x)} m³`)], ['Surface area', sd(g.sa_m2, x => `${n2(x)} m²`)], ['Body area index', sd(g.bai, n2)]] : []),
        ...(g.type === 'body_condition' ? [['Rostrum–blowholes', sd(g.rostrum_to_blowholes_m)], ['Eye width', sd(g.eye_width_m)], ['Fluke span', sd(g.fluke_span_m)],
          ['Insertion at', sd(g.insertion_pct, x => `${num(x, 1)}% of length`)]] : [])]
        .map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v)))),
      g.widths?.length ? h('details', {}, h('summary', {}, g.cross === 'height' ? 'Heights' : 'Widths'), h('table', { class: 'kv' }, h('tr', {}, ['At', 'Mean', '% of length', 'n'].map(x => h('th', {}, x))),
        g.widths.map(w => h('tr', {}, h('td', {}, `${num(w.pct, 1)}%`), h('td', {}, fmt.dist(w.width_m.mean)), h('td', {}, num(w.pct_of_length.mean, 1)), h('td', {}, String(w.width_m.n)))))) : null));
    for (const c of S.calibration) out.push(h('div', { class: 'box metric' }, h('b', {}, `Calibration: ${c.name}`),
      h('table', { class: 'kv' }, h('tr', {}, h('td', {}, 'Length'), h('td', {}, sd(c.length_m))),
        h('tr', {}, h('td', {}, 'Against known'), h('td', {}, c.known_m == null ? 'no known length (Setup › Camera › Calibration)' : `${fmt.dist(c.known_m)}: ${num(c.error_pct.mean, 1)}% off on average${c.error_pct.sd != null ? ` (spread ${num(c.error_pct.sd, 1)}%)` : ''}`)))));
    return out.length ? out : [h('p', { class: 'muted' }, 'Nothing measured yet: Annotate › Body Condition and Calibration.')];
  }

  // ---------------------------------------------------------------- for the timeline and map
  /** For the timeline: one lane per animal, in rows: its follows (with states), the track of steps, behaviors, measurements. */
  events() {
    const fl = this.fol.lanes();
    const lanes = this.animals.map(a => {
      const f = fl[a.id] || { follows: [], states: [], track: [], behs: [] }, rows = [];
      if (f.follows.length) rows.push({ id: 'follow', label: 'Follow', follows: f.follows, states: f.states, marks: [] });
      if (f.track.length) rows.push({ id: 'track', label: 'Track', marks: f.track, thin: true });
      if (f.behs.length) rows.push({ id: 'behaviors', label: 'Behaviors', marks: f.behs });
      const ms = this.meas.list.filter(m => m.animal === a.id && m.utc != null);
      if (ms.length) rows.push({ id: 'marks', label: 'Measurements', marks: ms.map(m => this.tlMeas(m)) });
      return { id: a.id, label: a.label, rows };
    });
    const cal = this.meas.list.filter(m => m.kind === 'calibration' && m.utc != null);
    if (cal.length) lanes.push({ id: 'calibration', label: 'Calibration', title: 'Calibration', rows: [{ id: 'marks', label: 'Objects', marks: cal.map(m => this.tlMeas(m)) }] });
    const mk = this.mk.list.filter(m => m.utc != null);
    if (mk.length) lanes.push({ id: 'markup', label: 'Markup', title: 'Markup', rows: [{ id: 'marks', label: 'Markup', marks: mk.map(m => ({
      u0: m.utc, ...(m.end_utc != null ? { u1: m.end_utc } : {}), color: this.mk.catOf(m).color, shape: 'circle', it: { markup: m }, selected: m.id === this.mk.sel,
      label: `${this.mk.label(m)} ${this.mk.catOf(m).name}${m.text ? ` · ${m.text.slice(0, 50)}` : ''}${this.mk.value(m) ? ` · ${this.mk.value(m)}` : ''}${m.status === 'open' ? ' · open' : ''}` })) }] });
    const vl = vesselLane(this.A); if (vl) lanes.push(vl);
    return { lanes, marks: [] };
  }
  tlMeas(m) {
    const M = this.meas;
    return { u0: m.utc, color: M.color(m), shape: m.bearing != null ? 'arrow' : 'circle', bearing: m.bearing ?? 0, it: { meas: m }, selected: m.id === M.sel,
      label: `${m.kind === 'calibration' ? '' : `Animal ${M.who(m)} · `}${M.title(m)} · ${M.value(m)}${m.annotator ? ` · by ${m.annotator}` : ''}` };
  }
  /** For the map: step tracks, and lines for measurements with a direction. */
  mapData() {
    const lines = [];
    for (const m of this.meas.list) {
      const pts = m.points.filter(q => q.role === (m.line_px ? 'curve' : 'pt') && q.lat != null).map(q => ({ lat: q.lat, lon: q.lon }));
      if (pts.length < 2) continue;
      lines.push({ pts, tip: m.bearing != null ? pts[0] : null, bearing: m.bearing ?? 0, color: this.meas.color(m), name: this.meas.title(m), animal: this.meas.who(m), it: { meas: m } });
    }
    const steps = Object.entries(this.fol.tracks()).map(([aid, rs]) => ({ animal: this.label(aid), color: this.fol.animalColor(aid),
      pts: rs.map(r => ({ utc: r.utc, lat: r.lat, lon: r.lon, heading: r.heading, k: r.k, label: r.follow_label, state: r.state, color: STATES[r.state][2],
        approx: r.position_part === 'approximate', it: { step: r } })) }));
    // behaviors, where the animal was at the step they belong to (or the nearest step of that follow with a position)
    const behs = [];
    for (const x of this.fol.behs) {
      const rs = this.fol.rows.filter(r => r.follow === x.follow && r.lat != null);
      const r = rs.find(q => q.k === x.step) || rs.reduce((b, q) => !b || Math.abs(q.utc - x.utc) < Math.abs(b.utc - x.utc) ? q : b, null);
      if (r) behs.push({ lat: r.lat, lon: r.lon, utc: x.utc, type: x.type, color: this.fol.beh(x.type).color, name: x.type_name, animal: x.animal, it: { beh: x } });
    }
    return { tracks: [], lines, events: [], steps, behs };
  }
  /** Each animal's latest heading within `within` s before or at utc: a step's, or a body measurement's. */
  headings(utc, within = 30) {
    if (utc == null) return [];
    const best = {};
    const take = (aid, u, lat, lon, bearing) => { if (u == null || lat == null || bearing == null || u > utc + 1e-3 || utc - u > within) return; if (!best[aid] || u >= best[aid].utc) best[aid] = { animal: aid, utc: u, lat, lon, bearing, color: this.fol.animalColor(aid) }; };
    for (const r of this.fol.rows) take(r.animal_id, r.utc, r.lat, r.lon, r.heading);
    for (const m of this.meas.list) if (m.kind === 'animal' && m.bearing != null) { const q = m.points.find(p => p.role === 'pt' && p.index === 0); take(m.animal, m.utc, q?.lat, q?.lon, m.bearing); }
    return Object.values(best).map(x => ({ ...x, animal: this.label(x.animal) }));
  }
}
