// Annotating: the data of a flight's follows and measurements, drawing on the frame, undo, the Data tables,
// Metrics, the definitions in Settings, and what the timeline and map show. The two tabs of Annotate are in
// follow.js (Follow) and measure.js (Measure). Everything stored is pixels of the original frame plus the frame;
// the server works out the rest and sends it all back after each change.
import { h, api, busy, toast, num, worldToPixel, MOD, fmt } from './util.js';
import { drawGlyph, glyphEl } from './glyphs.js';
import { Follows, STATES } from './follow.js';
import { Measures } from './measure.js';

const HIT_PX = 10;
const HOLD_S = 0.6;
/** What can be shown on the video, each on its own for paused frames and for playing. */
export const LAYERS = [['follow', 'Follow steps'], ['behaviors', 'Behaviors'], ['measurements', 'Measurements'], ['widths', 'Widths'], ['track', 'Track (nearby positions)'], ['labels', 'Labels']];
export const DEFAULT_LAYERS = { on: true, pause: { follow: true, behaviors: true, measurements: true, widths: true, track: true, labels: true },
  play: { follow: true, behaviors: true, measurements: true, widths: false, track: false, labels: false } };
const TABLES = ['follows', 'behaviors', 'measurements', 'log'];

export class Annotate {
  constructor(A) {
    this.A = A; this.fid = null; this.animals = []; this.animal = null; this.hover = null; this.undos = [];
    this.filter = { animal: '', type: '' }; this.draft = null; this.focus = null; this.sel = null;
    this.fol = new Follows(this); this.meas = new Measures(this);
    A.viewer.overlay = (g, v) => this.draw(g, v);
    Object.assign(A.viewer.on, {
      down: (p, s) => this.down(p, s), drag: (g, p) => this.dragTo(g, p), release: (g, p, m) => this.release(g, p, m),
      click: p => this.click(p), cancel: () => this.escape(),
    });
  }
  get T() { return this.A.state.project.template; }
  get v() { return this.A.viewer; }
  get mode() { return this.A.page === 'measure' ? 'measure' : this.A.page === 'follow' ? 'follow' : null; }
  label(aid) { return this.animals.find(a => a.id === aid)?.label ?? '?'; }

  // ---------------------------------------------------------------- loading and saving
  async load() {
    const f = this.A.flight; this.fid = f?.id || null;
    if (!f) { this.take({ animals: [], follows: [], steps: [], behaviors: [], measurements: [] }); return this.changed(true); }
    try {
      const r = await api(`flight/${f.id}/annotations`);
      if (this.fid !== f.id) return;
      this.take(r);
    } catch (e) { toast(e.message, true); }
    this.changed(true);
  }
  take(r) {
    this.animals = r.animals; this.fol.take(r); this.meas.take(r);
    if (!this.animals.some(a => a.id === this.animal)) this.animal = this.animals[0]?.id || null;
  }
  /** One change on the server; everything comes back, worked out again. */
  async call(url, body = null, method = 'POST') {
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
  async animalId() {
    if (this.animal) return this.animal;
    const r = await api(`flight/${this.fid}/animals`, { label: '' });
    this.animals = r.animals; this.animal = r.animals.at(-1).id; this.told();
    toast(`Added animal ${r.animals.at(-1).label}.`);
    this.renderSide(); return this.animal;
  }
  escape() {
    if (this.mode === 'measure' && this.meas.key({ key: 'Escape' })) return;
    if (this.mode === 'follow' && this.fol.key({ key: 'Escape' })) return;
    this.focus = null; this.sel = null; this.v.draw(); this.markTable();
  }
  /** A key press. Returns true if it was ours. Follow keys work in Follow, measuring keys in Measure. */
  key(e) {
    const k = e.key.toLowerCase();
    if ((e.metaKey || e.ctrlKey) && k === 'z') { this.undo(); return true; }
    if (e.metaKey || e.ctrlKey || e.altKey) return false;
    if (k === 'l' && !e.shiftKey && !(this.mode === 'follow' && this.fol.active && this.fol.T.behaviors.some(b => b.key === 'l'))) { this.A.toggleLayers(); return true; }
    if (this.mode === 'follow' && this.fol.key(e)) return true;
    if (this.mode === 'measure' && this.meas.key(e)) return true;
    if (k === 'escape' && (this.focus || this.sel)) { this.escape(); return true; }
    return false;
  }

  // ---------------------------------------------------------------- pointer
  handles() { return this.mode === 'follow' ? this.fol.handles() : this.mode === 'measure' ? this.meas.handles() : []; }
  down(p, s) {
    if (this.mode === 'measure' && (this.meas.tool || this.meas.armLm)) return null;        // a click places, not grabs
    if (this.mode === 'measure') { const k = this.meas.hitSkip(p, s); if (k != null) return { id: 'skipx', k }; }
    if (this.mode === 'follow' && this.fol.arm) return null;
    let best = null, bd = HIT_PX;
    for (const hd of this.handles()) { const d = Math.hypot(hd.p[0] - p[0], hd.p[1] - p[1]) * s; if (d < bd) { bd = d; best = hd; } }
    if (!best) return null;
    if (best.id === 'step') return { id: 'step', i: best.i };
    return this.meas.grab(best);
  }
  dragTo(g, p) {
    if (g.id === 'skipx') return;
    p = [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100];
    if (g.id === 'step') return this.fol.drag(g.i, p);
    this.meas.drag(g, p);
  }
  release(g, p, moved) {
    if (g.id === 'step') return this.fol.picked(g.i, moved);
    if (g.id === 'skipx') { if (!moved) this.meas.skipWidth(this.meas.get(this.meas.sel), g.k); return; }
    this.meas.release(g, p, moved);
  }
  click(p) {
    if (this.mode === 'follow' && this.fol.active) return this.fol.click(p);
    if (this.mode === 'measure') return this.meas.click(p);
    if (this.focus || this.sel) { this.focus = null; this.sel = null; this.v.draw(); }
  }
  cursor(p) { this.hover = p; if (this.meas.cursorMoved() || this.fol.arm?.pts) this.v.draw(); }

  // ---------------------------------------------------------------- the frame on screen as pixels, for finding edges
  image() {
    const b = this.v.bitmap; if (!b) return null;
    if (this.imgFor === b) return this.img;
    const c = new OffscreenCanvas(b.width, b.height), g = c.getContext('2d', { willReadFrequently: true });
    g.drawImage(b, 0, 0); this.imgFor = b;
    const raw = g.getImageData(0, 0, b.width, b.height), k = b.width / this.v.size[0];
    // The frame on screen is the original's, full size; if it ever comes smaller, positions are scaled to it.
    this.img = k === 1 ? raw : { width: this.v.size[0], height: this.v.size[1], data: raw.data, scale: k, raw };
    return this.img;
  }

  // ---------------------------------------------------------------- drawing on the frame
  /** Whether a layer of annotations shows on the video now (paused or playing). Something picked on the map, the timeline or
   *  in a table (focus), or selected, always shows. */
  show(layer, key = null) {
    if (key && (key === this.focus || key === this.sel || key === `m:${this.meas.sel}`)) return true;
    const L = this.A.ui?.layers || DEFAULT_LAYERS, mode = this.v.playing ? 'play' : 'pause';
    return L.on !== false && (L[mode]?.[layer] ?? DEFAULT_LAYERS[mode][layer]);
  }
  draw(g, v) {
    const pose = this.v.pose, S = ([x, y]) => [v.x + x * v.s, v.y + y * v.s], trail = this.A.ui?.trail_s ?? 15, playing = this.v.playing;
    const text = (s, [x, y], color) => { g.font = '600 12px system-ui'; g.lineWidth = 3; g.strokeStyle = 'rgba(0,0,0,.8)'; g.strokeText(s, x, y); g.fillStyle = color; g.fillText(s, x, y); };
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
    this.fol.draw(g, v, S, text, show);
    // behaviours at this frame (or in the last moment while playing), in the corner
    const now = this.v.clip ? (this.A.utc0(this.v.clip) ?? null) : null; let row = 0;
    const behs = playing ? this.recent(this.fol.behs).map(([x]) => x) : this.fol.behs.filter(x => x.clip === this.v.clip?.id && x.frame === this.v.frame);
    for (const x of behs) {
      if (!show('behaviors', 'b:' + x.id)) continue;
      const y = v.y + 18 + row++ * 19, d = this.fol.beh(x.type);
      drawGlyph(g, 'diamond', v.x + 16, y, 5, d.color);
      text(`${x.animal}: ${x.type_name}`, [v.x + 28, y + 4], '#fff');
    }
    void now;
    if (this.A.ui?.layers?.on === false && !playing) {          // say so, so an empty picture isn't a surprise
      g.font = '600 11px system-ui'; const m = 'Annotations hidden (L)', w = g.measureText(m).width + 14;
      g.fillStyle = 'rgba(17,24,31,.75)'; g.fillRect(v.x + 8, v.y + v.s * this.v.size[1] - 30, w, 20); g.fillStyle = '#fff'; g.fillText(m, v.x + 15, v.y + v.s * this.v.size[1] - 16);
    }
  }

  // ---------------------------------------------------------------- what changed
  changed(all = false) {
    this.v.draw(); this.renderHere(); this.renderTable(); this.A.annChanged?.(all);
    if (this.A.page === 'metrics') { clearTimeout(this.mt); this.mt = setTimeout(() => this.renderMetrics(), 300); }
    this.renderSide();
  }
  renderSide() { if (this.mode || this.A.page === 'definitions') this.A.side(); }
  /** On a new frame: what depends on the frame on screen. */
  renderHere() {
    this.fol.tick();
    if (this.mode === 'measure' && this.lastFrame !== this.v.frame) { this.lastFrame = this.v.frame; if (!this.v.playing) this.A.side(); }
  }

  // ---------------------------------------------------------------- shared by both tabs
  animalPicker() {
    const an = this.animals.find(a => a.id === this.animal);
    const edit = (c, el) => busy(el, async () => { const r = await api(`flight/${this.fid}/animals/${this.animal}`, c, 'PATCH'); this.animals = r.animals; this.told(); this.changed(true); });
    return h('div', { class: 'field' }, h('span', {}, 'Animal'), h('div', { class: 'row' },
      h('select', { 'aria-label': 'Animal', onchange: e => { this.animal = e.target.value; this.renderSide(); } },
        this.animals.length ? this.animals.map(a => h('option', { value: a.id, selected: a.id === this.animal }, a.label + (a.catalog ? ` (${a.catalog})` : ''))) : h('option', {}, 'None yet')),
      h('button', { onclick: e => busy(e.target, async () => { const r = await api(`flight/${this.fid}/animals`, { label: '' }); this.animals = r.animals; this.animal = r.animals.at(-1).id; this.told(); this.changed(true); }) }, 'New animal'),
      an && h('input', { type: 'text', value: an.label, 'aria-label': 'Label', style: 'width:60px', onchange: e => edit({ label: e.target.value }, e.target) }),
      an && h('input', { type: 'text', value: an.catalog, placeholder: 'Catalog ID', 'aria-label': 'Catalog ID', style: 'width:100px', onchange: e => edit({ catalog: e.target.value }, e.target) }),
      an && h('button', { title: 'Remove this animal', 'aria-label': 'Remove this animal', onclick: e => busy(e.target, async () => { const r = await api(`flight/${this.fid}/animals/${an.id}`, null, 'DELETE'); this.animals = r.animals; this.animal = r.animals[0]?.id || null; this.told(); this.changed(true); }) }, '×')));
  }
  whoNote() {
    const set = this.A.state.settings || {}, clip = this.A.clip, S = clip && this.A.flight.resolved.sync.clips[clip.id];
    return [h('p', { class: 'muted' }, set.annotator ? `Annotating as ${set.annotator}. ` : h('span', { style: 'color:var(--alert)' }, 'No annotator name yet. '),
      h('button', { class: 'link', onclick: () => this.A.goPage('general') }, set.annotator ? 'Change' : 'Set it in Settings')),
      S && S.utc0 == null ? h('div', { class: 'box warn' }, h('p', {}, 'This clip has no time yet, so annotations get no position. Set its clock in Setup › Sync.')) : null];
  }

  /** Go to a record, picked on the timeline, the map or in a table: a step, a behaviour or a measurement.
   *  show: also open the page it belongs on. It shows on the video even if its layer is hidden. */
  go(x, show = false) {
    if (x.step || x.interval) return this.goStep(x.step || x.interval, show);
    const it = x.beh || x.meas, isB = !!x.beh;
    this.lastPicked = isB ? 'behavior' : 'measurement';
    this.focus = isB ? 'b:' + it.id : 'm:' + it.id; this.sel = this.focus;
    if (it.clip !== this.A.cid) this.A.openClip(it.clip, it.media_s + 0.0002); else this.v.seek(it.media_s + 0.0002);
    if (!isB) { this.meas.sel = it.id; this.meas.stage = it.type === 'body_condition' ? this.meas.stage || 'widths' : null; }
    const page = isB ? 'behaviors' : 'measurements';
    if (show && !TABLES.includes(this.A.page) && this.A.page !== (isB ? 'follow' : 'measure')) this.A.goPage(page);
    else if (show && TABLES.includes(this.A.page) && this.A.page !== page && this.A.page !== 'log') this.A.goPage(page);
    else { this.renderTable(); this.renderSide(); }
    this.A.timeline?.setMarks(this.events());
  }
  goStep(r, show) { this.fol.goRow(r, false); if (show && this.A.page !== 'follows') this.A.goPage(this.A.page === 'follow' ? 'follow' : 'follows'); else this.renderTable(); }
  /** Move a behaviour to the frame on screen. */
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
    return h('div', {}, h('h2', {}, 'Annotation definitions'),
      h('p', { class: 'muted' }, 'For the whole project. Saved together with the button at the bottom.'),
      h('h3', {}, 'Follow'),
      h('h4', {}, 'Body parts and heading'),
      h('table', { class: 'defs' }, F.parts.map(p => h('tr', {}, h('td', {}, color(p)), h('td', {}, p.name), h('td', {}, h('kbd', {}, p.key)))),
        h('tr', {}, h('td', {}, color(F.heading)), h('td', {}, 'Heading line'), h('td', {}, h('kbd', {}, 'H')))),
      h('div', { class: 'field' }, h('span', {}, 'Position from'), h('select', { 'aria-label': 'Position order', onchange: e => { F.position_order = e.target.value.split(','); } },
        [['blowholes', 'rostrum', 'fluke_notch'], ['rostrum', 'blowholes', 'fluke_notch']].map(o => h('option', { value: o.join(','), selected: o.join(',') === F.position_order.join(',') },
          o.map(x => F.parts.find(p => p.id === x).name.toLowerCase()).join(', then '))))),
      h('p', { class: 'muted' }, 'A step’s position is the first of these marked. Speeds only join steps that marked the same part.'),
      h('h4', {}, 'Behaviors'),
      h('table', { class: 'defs' }, F.behaviors.map((r, i) => h('tr', {}, h('td', {}, color(r)),
        h('td', {}, h('input', { type: 'text', value: r.name, 'aria-label': 'Name', oninput: e => { r.name = e.target.value; } })),
        h('td', {}, h('input', { type: 'text', value: r.key || '', maxLength: 1, style: 'width:2.2em', 'aria-label': 'Key', oninput: e => { r.key = e.target.value; } })),
        h('td', {}, r.id === 'other' ? h('span', { class: 'muted' }, 'named each time') : h('button', { 'aria-label': 'Remove', onclick: () => { F.behaviors.splice(i, 1); this.renderSide(); } }, '×'))))),
      h('button', { onclick: () => { F.behaviors.splice(Math.max(0, F.behaviors.length - 1), 0, { name: 'New behavior', key: '', color: '#cccccc' }); this.renderSide(); } }, 'Add a behavior'),
      h('p', { class: 'muted' }, 'Keys A Z V 1–4 H N L are taken while following.'),
      h('h3', {}, 'Measure'),
      h('h4', {}, 'Calibration objects'),
      h('table', { class: 'defs' }, M.calibration.map((c, i) => h('tr', {},
        h('td', {}, h('input', { type: 'text', value: c.name, 'aria-label': 'Name', oninput: e => { c.name = e.target.value; } })),
        h('td', {}, num_(c.known_m, v => { c.known_m = v; }, { step: '0.001', min: '0', placeholder: 'known m', 'aria-label': 'Known length (m)' }), ' m'),
        h('td', {}, h('button', { 'aria-label': 'Remove', onclick: () => { M.calibration.splice(i, 1); this.renderSide(); } }, '×'))))),
      h('button', { onclick: () => { M.calibration.push({ name: 'New object', known_m: null }); this.renderSide(); } }, 'Add an object'),
      h('h4', {}, 'Body condition'),
      h('div', { class: 'field' },
        h('span', {}, 'Widths every'), h('select', { 'aria-label': 'Width spacing', onchange: e => { M.width_step_pct = +e.target.value; } }, [2, 2.5, 4, 5, 10, 12.5, 20].map(x => h('option', { value: String(x), selected: x === M.width_step_pct }, `${x}% of length`))),
        h('span', {}, 'Midline'), h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: !!M.curve, onchange: e => { M.curve = e.target.checked; } }), 'a smooth curve through the points, for new measurements'),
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
      h('p', { class: 'muted' }, '… for each measure, only where that grade bears on it:'),
      h('table', { class: 'defs grade-use' }, h('tr', {}, h('th', {}), this.A.state.kinds.grades.map(g => h('th', { title: g.name }, g.letter))),
        Object.entries(this.A.state.kinds.grade_groups).map(([k, n]) => h('tr', {}, h('td', {}, n), this.A.state.kinds.grades.map(g => h('td', {},
          h('input', { type: 'checkbox', 'aria-label': `${g.name} counts for ${n}`, title: g.name, checked: (M.grade_use[k] || []).includes(g.id),
            onchange: e => { const v = new Set(M.grade_use[k] || []); e.target.checked ? v.add(g.id) : v.delete(g.id); M.grade_use[k] = [...v]; } })))))),
      h('p', { class: 'muted' }, this.A.state.kinds.grades.map(g => `${g.letter} ${g.name.toLowerCase()}`).join(', ') + '. A poorly seen outline (G) leaves out widths and body condition, but not length or landmarks.'),
      h('p', { class: 'muted' }, 'As in CollatriX. Volume: frustums between neighbouring widths; 0% and 100% count as the ends of the body (zero width). SA: the outline from above over the range, from a parabola fitted to the widths or from trapezoids. BAI = SA / (length of the range)² × 100. Skipped widths are filled in from their neighbours for volume and trapezoids.'),
      h('h4', {}, 'Height:width ratios (elliptical volume only)'),
      h('table', { class: 'defs' }, ratios.map(([k, v]) => h('tr', {}, h('td', {}, `at ${k}%`), h('td', {}, num_(v, x => { M.hw_ratios[k] = x; }, { step: '0.01', 'aria-label': `Ratio at ${k}%` })),
        h('td', {}, h('button', { 'aria-label': 'Remove', onclick: () => { delete M.hw_ratios[k]; this.renderSide(); } }, '×'))))),
      h('div', { class: 'row' }, h('input', { type: 'text', id: 'ratio-add', placeholder: 'e.g. 5 0.6, 10 0.7, 15 0.75', style: 'width:18em', 'aria-label': 'Ratios to add' }),
        h('button', { onclick: () => { const s = document.getElementById('ratio-add').value; for (const m of s.matchAll(/([\d.]+)\s*[%:= ]\s*([\d.]+)/g)) (M.hw_ratios ||= {})[String(+m[1])] = +m[2]; this.renderSide(); } }, 'Add')),
      h('p', { class: 'muted' }, 'Pairs of percent of length and height:width ratio, from a study of the species (for example Christiansen et al. 2019). Between them the ratio is interpolated; past the ends, the nearest is used.'),
      h('div', { class: 'row', style: 'margin-top:10px' },
        h('button', { class: 'primary', onclick: e => busy(e.target, async () => { this.A.state = await api('project/template', D, 'PUT'); this.draft = null; toast('Definitions saved.'); await this.load(); this.A.sync?.send('state'); }) }, 'Save definitions'),
        h('button', { onclick: () => { this.draft = null; this.renderSide(); } }, 'Discard changes'),
        h('button', { onclick: () => { const d = structuredClone(this.A.state.default_template); this.draft = d; this.renderSide(); toast('The defaults are in the form. Save to keep them.'); } }, 'Defaults')));
  }

  // ---------------------------------------------------------------- the Data tab: Follows, Behaviors, Measurements, All
  tableTab() { return [h('div', { id: 'table-body' })]; }
  get tableKind() { return TABLES.includes(this.A.page) ? this.A.page : null; }
  rows(kind) {
    const f = this.filter, mine = a => !f.animal || a === f.animal, out = [];
    if (kind === 'follows' || kind === 'log')
      for (const r of this.fol.rows) if (mine(r.animal_id) && (!f.follow || r.follow === f.follow || kind === 'log')) out.push({ step: r, utc: r.utc ?? r.grid_utc, key: `iv:${r.follow}:${r.k}` });
    if (kind === 'behaviors' || kind === 'log')
      for (const x of this.fol.behs) if (mine(x.animal_id) && (!f.type || kind === 'log' || f.type === x.type)) out.push({ beh: x, utc: x.utc, key: 'b:' + x.id });
    if (kind === 'measurements' || kind === 'log')
      for (const m of this.meas.list) if ((!f.animal || m.animal === f.animal) && (!f.type || kind === 'log' || f.type === (m.kind === 'calibration' ? 'cal' : m.type))) out.push({ meas: m, utc: m.utc, key: 'm:' + m.id });
    return out.sort((a, b) => (a.utc ?? Infinity) - (b.utc ?? Infinity));
  }
  renderTable() {
    const el = document.getElementById('table-body'), kind = this.tableKind; if (!el || el.hidden || !kind) return;
    const f = this.filter, fid = this.fid;
    const types = kind === 'behaviors' ? this.T.follow.behaviors.map(d => [d.id, d.name]) : kind === 'measurements' ? [...this.A.state.kinds.animal_measures.map(d => [d.id, d.name]), ['cal', 'Calibration']] : [];
    if (f.type && !types.some(([k]) => k === f.type)) f.type = '';
    const cur = this.curKeys(), sel = this.selKey(), MAX = 5000, rows = this.rows(kind);
    const head = { follows: [fmt.zone(), 'Follow', 'Step', 'State', 'Marked', 'Heading', 'Behaviors', 'Analyst', ''],
      behaviors: [fmt.zone(), 'Animal', 'Behavior', 'Follow', 'Step', 'Frame', 'By', ''],
      measurements: [fmt.zone(), 'Of', 'What', 'Value', 'Grade', 'Frame', 'By', ''],
      log: [fmt.zone(), 'Animal', 'Record', 'Description', 'Follow', 'Frame', 'By'] }[kind];
    const body = rows.slice(0, MAX).map(r => r.step ? this.stepRow(r, cur, sel, kind) : r.beh ? this.behRow(r, cur, sel, kind) : this.measRow(r, cur, sel, kind));
    const csv = { follows: [['steps', 'Steps CSV'], ['follows', 'Follows CSV'], ['surfacings', 'Surfacings and dives CSV']], behaviors: [['behaviors', 'Behaviors CSV']],
      measurements: [['measurements', 'Measurements CSV'], ['widths', 'Widths CSV']], log: [['all', 'All CSV']] }[kind];
    const note = { follows: 'One row per step. Click to open it in its follow. ⚑ marks a flagged step (hover for why). Speeds are in Metrics.',
      behaviors: 'Click a row to go to it. ⇤ moves a behavior to the frame on screen. Each belongs to the step whose moment is nearest.',
      measurements: 'Click a row to go to it and select it in Annotate › Measure. Every width and point is in the export (Metrics).',
      log: 'Every record in one list, in time order: steps, behaviors and measurements. Click a row to go to it.' }[kind];
    el.replaceChildren(
      h('div', { class: 'row tablebar' },
        h('select', { 'aria-label': 'Animal', onchange: e => { f.animal = e.target.value; this.renderTable(); } }, h('option', { value: '' }, 'All animals'), this.animals.map(a => h('option', { value: a.id, selected: a.id === f.animal }, a.label))),
        kind === 'follows' && this.fol.list.length ? h('select', { 'aria-label': 'Follow', onchange: e => { f.follow = e.target.value; this.renderTable(); } }, h('option', { value: '' }, 'All follows'),
          this.fol.list.map(b => h('option', { value: b.id, selected: b.id === f.follow }, `${b.label} (${fmt.time(b.start_utc, 0)})`))) : null,
        types.length ? h('select', { 'aria-label': 'Type', onchange: e => { f.type = e.target.value; this.renderTable(); } }, h('option', { value: '' }, 'Every kind'), types.map(([k, n]) => h('option', { value: k, selected: f.type === k }, n))) : null,
        h('span', { class: 'muted' }, `${rows.length} rows`), h('span', { class: 'grow' }),
        ...(fid ? csv.map(([w, n]) => h('a', { class: 'btn', href: `/api/flight/${fid}/${w}.csv`, download: '' }, n)) : [])),
      h('div', { class: 'tablewrap' }, h('table', { class: 'ann' }, h('thead', {}, h('tr', {}, head.map(x => h('th', {}, x)))), h('tbody', {}, body))),
      h('p', { class: 'muted tablenote' }, note + ' Exports are in UTC and SI units.'),
      ...(rows.length > MAX ? [h('p', { class: 'muted' }, `Showing the first ${MAX} rows. Filter to see the rest.`)] : []));
    this.scrollToSel(el);
  }
  rowClass(key, cur, sel) { return (key === sel ? 'sel ' : '') + (cur.has(key) ? 'cur' : ''); }
  stepRow(row, cur, sel, kind) {
    const r = row.step, [name, , color] = STATES[r.state], why = [r.flags.join(', '), r.note].filter(Boolean).join(' · ');
    const marked = [...Object.keys(r.points_px).map(p => this.fol.part(p).name.split(' ')[0]), ...Object.keys(r.others_px)].join(', ');
    const go = () => { this.goStep(r, false); this.renderTable(); };
    if (kind === 'log') return h('tr', { 'data-key': row.key, class: 'step ' + this.rowClass(row.key, cur, sel), onclick: go },
      h('td', { class: 'mono' }, fmt.time(row.utc)), h('td', {}, r.animal), h('td', {}, glyphEl('square', 4, color), `Step ${r.k + 1}`),
      h('td', {}, [name, marked, r.heading != null ? `heading ${num(r.heading, 0)}°` : null].filter(Boolean).join(' · ')), h('td', {}, r.follow_label), h('td', { class: 'mono' }, String(r.frame)), h('td', {}, r.annotator));
    return h('tr', { 'data-key': row.key, class: 'step ' + this.rowClass(row.key, cur, sel), onclick: go },
      h('td', { class: 'mono' }, fmt.time(r.utc ?? r.grid_utc)), h('td', {}, r.follow_label), h('td', { class: 'mono' }, String(r.k + 1)),
      h('td', {}, glyphEl('square', 4, color), name), h('td', {}, marked || '–'), h('td', {}, r.heading == null ? '–' : `${num(r.heading, 0)}°`),
      h('td', {}, r.behaviors.join(', ')), h('td', {}, r.annotator),
      h('td', { title: why || null }, r.flags.length ? h('span', { class: 'flag' }, `⚑${r.flags.length}`) : null, r.note ? ' ✎' : null));
  }
  behRow(row, cur, sel, kind) {
    const x = row.beh, d = this.fol.beh(x.type), go = () => this.go({ beh: x });
    if (kind === 'log') return h('tr', { 'data-key': row.key, class: this.rowClass(row.key, cur, sel), onclick: go },
      h('td', { class: 'mono' }, fmt.time(x.utc)), h('td', {}, x.animal), h('td', {}, glyphEl('diamond', 4, d.color), 'Behavior'), h('td', {}, x.type_name),
      h('td', {}, x.follow_label), h('td', { class: 'mono' }, String(x.frame)), h('td', {}, x.annotator));
    return h('tr', { 'data-key': row.key, class: this.rowClass(row.key, cur, sel), onclick: go },
      h('td', { class: 'mono' }, fmt.time(x.utc)), h('td', {}, x.animal), h('td', {}, glyphEl('diamond', 4, d.color), x.type_name), h('td', {}, x.follow_label),
      h('td', { class: 'mono' }, x.step == null ? '' : String(x.step + 1)), h('td', { class: 'mono' }, String(x.frame)), h('td', {}, x.annotator),
      h('td', { class: 'acts' }, h('button', { title: 'Move to the frame on screen', 'aria-label': 'Move to the frame on screen', onclick: e => { e.stopPropagation(); busy(e.target, () => this.retime(x)); } }, '⇤'),
        h('button', { title: 'Delete', 'aria-label': 'Delete', onclick: e => { e.stopPropagation(); this.fol.unbehave(x); } }, '×')));
  }
  measRow(row, cur, sel, kind) {
    const m = row.meas, M = this.meas, go = () => { this.go({ meas: m }); };
    if (kind === 'log') return h('tr', { 'data-key': row.key, class: this.rowClass(row.key, cur, sel), onclick: go },
      h('td', { class: 'mono' }, fmt.time(m.utc)), h('td', {}, M.who(m)), h('td', {}, glyphEl('target', 4, M.color(m)), 'Measurement'), h('td', {}, `${M.title(m)}: ${M.value(m)}`),
      h('td', {}, ''), h('td', { class: 'mono' }, String(m.frame)), h('td', {}, m.annotator));
    return h('tr', { 'data-key': row.key, class: this.rowClass(row.key, cur, sel), onclick: go },
      h('td', { class: 'mono' }, fmt.time(m.utc)), h('td', {}, m.kind === 'calibration' ? 'object' : M.who(m)), h('td', {}, glyphEl('target', 4, M.color(m)), M.title(m)),
      h('td', {}, M.value(m)), h('td', {}, m.grade ? `${m.grade}${m.grades_complete ? '' : '*'}` : ''), h('td', { class: 'mono' }, String(m.frame)), h('td', {}, m.annotator),
      h('td', { class: 'acts' }, h('button', { title: 'Delete', 'aria-label': 'Delete', onclick: e => { e.stopPropagation(); M.remove(m.id); } }, '×')));
  }
  /** The selected row: the open step in Follows, else what was last picked. */
  selKey() {
    const B = this.fol, iv = B.active ? `iv:${B.active}:${B.k}` : null;
    if (this.tableKind === 'follows') return iv;
    if (this.meas.sel && (this.tableKind === 'measurements' || this.lastPicked === 'measurement')) return 'm:' + this.meas.sel;
    return this.lastPicked === 'step' ? iv : this.sel || iv;
  }
  /** Rows for what is on this frame. */
  curKeys() {
    const v = this.v, out = new Set(); if (!v.clip || v.frame == null) return out;
    for (const r of this.fol.rows) if (r.clip === v.clip.id && r.frame === v.frame) out.add(`iv:${r.follow}:${r.k}`);
    for (const x of this.fol.behs) if (x.clip === v.clip.id && x.frame === v.frame) out.add('b:' + x.id);
    for (const m of this.meas.list) if (m.clip === v.clip.id && m.frame === v.frame) out.add('m:' + m.id);
    return out;
  }
  scrollToSel(el) { (el.querySelector('tr.sel') || el.querySelector('tr.cur'))?.scrollIntoView({ block: 'nearest' }); }
  /** On a new frame, only the highlighting changes. */
  markTable() {
    const el = document.getElementById('table-body'); if (!el || el.hidden || !this.tableKind) return;
    const cur = this.curKeys(), sel = this.selKey();
    for (const tr of el.querySelectorAll('tbody tr')) { tr.classList.toggle('cur', cur.has(tr.dataset.key)); tr.classList.toggle('sel', tr.dataset.key === sel); }
    this.scrollToSel(el);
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
          ['Time', `${num(S.time_above_s, 0)} s above, ${num(S.time_below_s, 0)} s below, ${num(S.time_out_s, 0)} s out of view${S.above_fraction == null ? '' : ` · ${Math.round(100 * S.above_fraction)}% of time in view above`}`],
          ['Swim speed', sp(S.swim_speed_mps.all)], ['… above / below', `${fmt.speed(S.swim_speed_mps.above.median)} / ${fmt.speed(S.swim_speed_mps.below.median)} median`],
          ['Net speed', S.net_speed_mps == null ? '–' : `${fmt.speed(S.net_speed_mps)}, first to last position`],
          ['Turning rate', st(S.turning_rate_dps.all, 1, '°/s')],
          ['Surfacings', `${S.surfacings.length} (${S.surfacings.filter(x => x.incomplete).length} incomplete)${S.surfacings.length ? `, ${num(S.surfacings.reduce((a, x) => a + x.duration_s, 0) / S.surfacings.length, 1)} s on average` : ''}`],
          ['Dives', `${S.dives.length} (${S.dives.filter(x => x.incomplete).length} incomplete)${S.dives.length ? `, ${num(S.dives.reduce((a, x) => a + x.duration_s, 0) / S.dives.length, 1)} s on average` : ''}`],
          ...S.behaviors.map(b => [b.name, `${b.n}${b.per_min == null ? '' : ` · ${num(b.per_min, 2)} per minute of follow, ${num(b.per_min_in_view, 2)} per minute in view`}`]),
        ].map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v))))); };
    const f = this.fid;
    el.replaceChildren(
      h('h2', {}, 'Metrics'),
      h('div', { class: 'box' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Export this flight'),
        h('button', { class: 'primary', onclick: e => busy(e.target, async () => { const r = await api(`flight/${f}/export`, { open: true }); toast(`Exported to ${r.folder}`); }) }, 'Export…')),
        h('p', { class: 'muted' }, 'A new folder in the project’s exports folder, opened when it’s done: follows, steps, behaviors and measurements in detail (every point in pixels and meters, widths, body condition, grades), and for each measurement the frame at full resolution with its camera details in its metadata, and the same with the measurement drawn on it.')),
      h('h3', {}, 'Follows'),
      ...(M.summaries.length ? M.summaries.map(card) : [h('p', { class: 'muted' }, 'No follows yet. Start one in Annotate › Follow.')]),
      h('h3', {}, 'Measurements'),
      ...this.measureSummary(M.measurements),
      h('div', { class: 'row', style: 'margin-top:8px' }, ...[['follows', 'Follows CSV'], ['steps', 'Steps CSV'], ['surfacings', 'Surfacings CSV'], ['behaviors', 'Behaviors CSV'], ['measurements', 'Measurements CSV'], ['widths', 'Widths CSV'], ['all', 'All CSV']]
        .map(([w, n]) => h('a', { class: 'btn', href: `/api/flight/${f}/${w}.csv`, download: '' }, n))),
      h('p', { class: 'muted' }, `Swim speed is over the ground, between positions of the same body part up to ${M.settings.speed_window_s / 2} s either side of each step. Turning rate is from one step to the next. Times count steps, so they are to within half a step at each end. A surfacing or dive is incomplete if the step before or after it wasn’t marked or was out of view.`));
  }
  measureSummary(S) {
    const sd = (x, f = fmt.dist) => x?.n ? `${f(x.mean)}${x.sd != null ? ` ± ${f(x.sd)}` : ''} (n ${x.n}${x.cv != null ? `, CV ${num(100 * x.cv, 1)}%` : ''})` : '–';
    const n2 = x => num(x, 2);
    const out = S.animals.map(g => h('div', { class: 'box metric' },
      h('b', {}, `Animal ${g.animal}: ${g.type === 'other' ? g.name : this.A.state.kinds.animal_measures.find(d => d.id === g.type)?.name}`),
      h('p', { class: 'muted' }, `${g.n} measured${g.type === 'body_condition' && S.exclude_grade && (g.n_used < g.n || g.n_used_body < g.n || g.n_used_landmarks < g.n)
        ? `. Leaving out grades of ${S.exclude_grade} or poorer that bear on each: ${g.n_used} used for length, ${g.n_used_body} for widths and body condition, ${g.n_used_landmarks} for landmarks` : ''}${g.ungraded ? `. ${g.ungraded} not fully graded` : ''}.`),
      h('table', { class: 'kv' }, [['Length', sd(g.length_m)],
        ...(g.type === 'body_condition' ? [['Body volume', sd(g.volume_m3, x => `${n2(x)} m³`)], ['Surface area', sd(g.sa_m2, x => `${n2(x)} m²`)], ['Body area index', sd(g.bai, n2)],
          ['Rostrum–blowholes', sd(g.rostrum_to_blowholes_m)], ['Eye width', sd(g.eye_width_m)], ['Fluke span', sd(g.fluke_span_m)], ['Peduncle at', sd(g.peduncle_pct, x => `${num(x, 1)}%`)]] : [])]
        .map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v)))),
      g.widths?.length ? h('details', {}, h('summary', {}, 'Widths'), h('table', { class: 'kv' }, h('tr', {}, ['At', 'Mean', '% of length', 'n'].map(x => h('th', {}, x))),
        g.widths.map(w => h('tr', {}, h('td', {}, `${num(w.pct, 1)}%`), h('td', {}, fmt.dist(w.width_m.mean)), h('td', {}, num(w.pct_of_length.mean, 1)), h('td', {}, String(w.width_m.n)))))) : null));
    for (const c of S.calibration) out.push(h('div', { class: 'box metric' }, h('b', {}, `Calibration: ${c.name}`),
      h('table', { class: 'kv' }, h('tr', {}, h('td', {}, 'Length'), h('td', {}, sd(c.length_m))),
        h('tr', {}, h('td', {}, 'Against known'), h('td', {}, c.known_m == null ? 'no known length (Settings › General)' : `${fmt.dist(c.known_m)}: ${num(c.error_pct.mean, 1)}% off on average${c.error_pct.sd != null ? ` (spread ${num(c.error_pct.sd, 1)}%)` : ''}`)))));
    return out.length ? out : [h('p', { class: 'muted' }, 'Nothing measured yet. Measure in Annotate › Measure.')];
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
    // behaviours, where the animal was at the step they belong to (or the nearest step of that follow with a position)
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
