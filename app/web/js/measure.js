// Annotate › Measure: measurements on a frame, of an animal or of a calibration object.
//   Body condition  the midline (rostrum tip, points down the midline, fluke notch), then landmarks, then widths every few
//                   percent of the length, then quality grades (Christiansen et al. 2018). Each part can be gone back to.
//   Head length     rostrum tip, then blowholes
//   Other           a line of two or more points, with a name of its own
//   Calibration     a known object's two ends: a segment, not a heading
import { h, busy, toast, num, fmt, along, pathLength, findEdge, bezier, toSurface } from './util.js';
import { drawGlyph, glyphEl } from './glyphs.js';

const R = 6.5, SNAP_PX = 10;
const STAGES = [['line', 'Midline'], ['landmarks', 'Landmarks'], ['widths', 'Widths'], ['grades', 'Grades']];
const LM_COLOR = '#ffb347', W_COLOR = '#ffffff';

export class Measures {
  constructor(ann) {
    this.ann = ann; this.A = ann.A; this.list = [];
    this.tool = null;          // a line being drawn: { type, name, cal, pts, mid (redrawing that measurement) }
    this.sel = null; this.stage = null; this.armLm = null; this.station = null; this.gradeAt = 0; this.calObj = 'rod';
    this.orient = 'dorsal';     // which way the animal lies, for the next measurement of it
  }
  get v() { return this.A.viewer; }
  get fid() { return this.ann.fid; }
  get T() { return this.ann.T.measure; }
  get K() { return this.A.state.kinds; }
  take(r) { this.list = r.measurements; if (this.sel && !this.get(this.sel)) { this.sel = null; this.stage = null; } }
  get(id) { return this.list.find(m => m.id === id) || null; }
  kind(m) { return this.K.animal_measures.find(d => d.id === m.type) || { name: m.object || m.type, color: '#ffffff' }; }
  color(m) { return m.kind === 'calibration' ? '#ffffff' : this.kind(m).color; }
  title(m) { return m.kind === 'calibration' ? m.object : m.type === 'other' ? m.name : this.kind(m).name; }
  who(m) { return m.kind === 'calibration' ? '' : this.ann.label(m.animal); }
  onFrame() { const v = this.v; return v.clip && v.frame != null ? this.list.filter(m => m.clip === v.clip.id && m.frame === v.frame) : []; }
  line(m) { return m.type === 'body_condition' && m.curve && m.pts.length >= 3 ? bezier(m.pts) : m.pts; }
  calDef(id = this.calObj) { return this.T.calibration.find(c => c.id === id) || this.T.calibration[0]; }
  raw(m) {
    const r = {}; for (const k of ['id', 'kind', 'type', 'animal', 'name', 'clip', 'frame', 'media_s', 'pts', 'landmarks', 'skipped', 'curve', 'widths', 'grades', 'orientation', 'note', 'annotator', 'created']) if (m[k] !== undefined) r[k] = m[k];
    return r;
  }

  // ---------------------------------------------------------------- saving
  async create(raw) {
    const r = await this.ann.call(`flight/${this.fid}/measurements`, raw);
    const m = r.measurements.filter(x => x.clip === raw.clip && x.frame === raw.frame).sort((a, b) => b.created - a.created)[0];
    this.ann.remember(() => this.ann.call(`flight/${this.fid}/measurements/${m.id}`, null, 'DELETE'));
    return m;
  }
  async edit(id, changes, undoable = true) {
    const old = this.get(id), back = {};
    for (const k of Object.keys(changes)) back[k] = structuredClone(old?.[k] ?? null);
    await this.ann.call(`flight/${this.fid}/measurements/${id}`, changes, 'PATCH');
    if (undoable) this.ann.remember(() => this.ann.call(`flight/${this.fid}/measurements/${id}`, back, 'PATCH'));
    return this.get(id);
  }
  remove(id) {
    const m = this.get(id); if (!m) return;
    busy(null, async () => {
      await this.ann.call(`flight/${this.fid}/measurements/${id}`, null, 'DELETE');
      this.ann.remember(() => this.ann.call(`flight/${this.fid}/measurements`, this.raw(m)));
      if (this.sel === id) this.done();
    });
  }

  // ---------------------------------------------------------------- tools
  /** Start drawing: 'body_condition', 'head_length', 'other' (with a name) or 'calibration' (the object chosen). */
  start(type) {
    if (this.ann.nameless()) return;
    if (!this.ann.here()) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    let name = '';
    if (type === 'other') {
      const el = document.getElementById('meas-name'); name = el?.value.trim() || '';
      if (!name) { el?.focus(); return toast('Type a name for this measurement, then Enter.'); }
    }
    if (type === 'calibration' && !this.calDef()) return toast('Add a calibration object in Settings › Annotations first.');
    this.tool = this.tool?.type === type && !this.tool.mid && !this.tool.pts.length ? null : { type, name, cal: type === 'calibration' ? this.calDef().id : null, pts: [] };
    if (this.tool) { this.sel = null; this.stage = null; }
    this.v.tool = !!this.tool || !!this.sel; this.ann.renderSide(); this.v.draw();
  }
  /** Draw a selected measurement's line again; its widths, landmarks and grades stay. */
  redraw(m) { this.tool = { type: m.kind === 'calibration' ? 'calibration' : m.type, name: m.name, cal: m.kind === 'calibration' ? m.type : null, pts: [], mid: m.id }; this.stage = 'line'; this.ann.renderSide(); this.v.draw(); }
  multi(type) { return type === 'body_condition' || type === 'other'; }
  select(id, stage = null) {
    this.sel = id; this.tool = null; this.armLm = null; this.station = null;
    const m = this.get(id);
    this.stage = stage ?? (m?.type === 'body_condition' ? 'line' : null);
    if (this.stage === 'landmarks') this.armLm = this.nextLandmark(m);
    if (this.stage === 'grades') this.gradeAt = Math.max(0, this.K.grades.findIndex(g => !(m.grades || {})[g.id]));
    this.v.tool = true; this.ann.renderSide(); this.v.draw(); this.ann.markTable();
  }
  done() { this.sel = null; this.stage = null; this.tool = null; this.armLm = null; this.station = null; this.v.tool = false; this.ann.renderSide(); this.v.draw(); }
  setStage(s) {
    const m = this.get(this.sel); if (!m) return;
    this.stage = s; this.armLm = s === 'landmarks' ? this.nextLandmark(m) : null; this.station = s === 'widths' ? this.station : null;
    if (s === 'grades') this.gradeAt = Math.max(0, this.K.grades.findIndex(g => !(m.grades || {})[g.id]));
    this.ann.renderSide(); this.v.draw();
  }
  nextLandmark(m) { return this.K.landmarks.find(l => !(m?.landmarks || {})[l.id] && !(m?.skipped || []).includes(l.id))?.id || null; }
  /** Enter: finish the line, or go on to the next part of a body condition measurement. */
  enter() {
    if (this.tool) return this.tool.pts.length >= 2 ? this.finish() : toast('Click at least two points first.');
    const m = this.get(this.sel); if (!m) return;
    if (m.type !== 'body_condition') return this.done();
    const i = STAGES.findIndex(([s]) => s === this.stage);
    if (i < 0 || i === STAGES.length - 1) { toast('Body condition measurement done.'); return this.done(); }
    this.setStage(STAGES[i + 1][0]);
  }
  /** Save the line drawn: a new measurement, or the new line of one being redrawn. */
  finish() {
    const t = this.tool, here = this.ann.here(); if (!t) return;
    if (!here) return toast('Pause on a frame first.');
    this.tool = null;
    busy(null, async () => {
      let m;
      if (t.mid) {
        m = await this.edit(t.mid, { pts: t.pts });
        if (m.widths && this.A.ui.width_auto !== false) m = await this.edit(m.id, { widths: this.autoWidths(m, m.widths, true) }, false);
      } else if (t.type === 'calibration') {
        m = await this.create({ kind: 'calibration', type: t.cal, ...here, pts: t.pts });
      } else {
        const animal = await this.ann.animalId();
        m = await this.create({ kind: 'animal', type: t.type, animal, name: t.name, ...here, pts: t.pts, curve: t.type === 'body_condition' ? !!this.T.curve : false, orientation: this.orient });
        if (t.type === 'body_condition') m = await this.edit(m.id, { widths: this.newWidths(m) }, false);
      }
      this.select(m.id, m.type === 'body_condition' ? (t.mid ? 'widths' : 'landmarks') : null);
      if (m.type === 'body_condition' && !t.mid) toast('Midline saved. Now the landmarks: click each one asked for, X if it can’t be seen, Enter to go on to the widths.');
    });
  }
  click(p) {
    if (!this.ann.here()) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    const t = this.tool, s = this.v.now().s;
    if (t) {
      const last = t.pts.at(-1);
      if (this.multi(t.type) && last && Math.hypot(p[0] - last[0], p[1] - last[1]) * s < SNAP_PX && t.pts.length >= 2) return this.finish();
      t.pts.push(p);
      if (!this.multi(t.type) && t.pts.length === 2) return this.finish();
      this.ann.renderSide(); return this.v.draw();
    }
    const m = this.get(this.sel);
    if (m && this.stage === 'landmarks' && this.armLm) {
      const id = this.armLm, lm = { ...(m.landmarks || {}), [id]: p }, sk = (m.skipped || []).filter(x => x !== id);
      return busy(null, async () => { const n = await this.edit(m.id, { landmarks: lm, skipped: sk }); this.armLm = this.nextLandmark(n); this.ann.renderSide(); this.v.draw();
        if (!this.armLm) toast('Landmarks done. Enter goes on to the widths.'); });
    }
    if (this.sel) { this.station = null; this.v.draw(); this.ann.renderSide(); }
  }
  /** X: skip the landmark asked for, or the selected width. */
  skip() {
    const m = this.get(this.sel); if (!m) return false;
    if (this.stage === 'landmarks' && this.armLm) {
      const id = this.armLm, lm = { ...(m.landmarks || {}) }; delete lm[id];
      busy(null, async () => { const n = await this.edit(m.id, { landmarks: lm, skipped: [...new Set([...(m.skipped || []), id])] }); this.armLm = this.nextLandmark(n); this.ann.renderSide(); this.v.draw(); });
      return true;
    }
    if (this.station != null && m.widths) { this.skipWidth(m, this.station); return true; }
    return false;
  }
  armLandmark(id) { this.stage = 'landmarks'; this.armLm = this.armLm === id ? null : id; this.ann.renderSide(); this.v.draw(); }
  removeLandmark(m, id) { const lm = { ...(m.landmarks || {}) }; delete lm[id]; busy(null, () => this.edit(m.id, { landmarks: lm, skipped: (m.skipped || []).filter(x => x !== id) })); }
  grade(m, gid, v) {
    const g = { ...(m.grades || {}) }; if (g[gid] === v) delete g[gid]; else g[gid] = v;
    busy(null, async () => { await this.edit(m.id, { grades: g }); const i = this.K.grades.findIndex(x => x.id === gid); if (this.stage === 'grades' && g[gid]) this.gradeAt = Math.min(i + 1, this.K.grades.length - 1); this.ann.renderSide(); });
  }
  key(e) {
    const k = e.key.toLowerCase();
    if (e.metaKey || e.ctrlKey || e.altKey) return false;
    const m = this.get(this.sel);
    if (this.stage === 'grades' && m && ['1', '2', '3'].includes(k)) {
      const g = this.K.grades[this.gradeAt]; this.grade(m, g.id, +k);
      if (this.gradeAt === this.K.grades.length - 1 && (m.grades || {})[g.id] !== +k) toast('All graded. Enter finishes.');
      return true;
    }
    const lm = this.stage === 'landmarks' && m && this.K.landmarks.find(l => l.key === k);
    if (lm) { this.armLm = lm.id; this.ann.renderSide(); this.v.draw(); return true; }        // 1–6: that landmark next
    const kinds = { w: 'body_condition', k: 'head_length', e: 'other', c: 'calibration' };
    if (kinds[k]) { this.start(kinds[k]); return true; }
    if (k === 'enter') { this.enter(); return true; }
    if (k === 'x') { if (!this.skip()) toast('X skips the landmark asked for, or the selected width.'); return true; }
    if (k === 'escape') {
      if (this.tool) { if (this.tool.pts.length) this.tool.pts.pop(); else this.tool = null; }
      else if (this.armLm) this.armLm = null; else if (this.station != null) this.station = null; else if (this.sel) this.done();
      else return false;
      this.ann.renderSide(); this.v.draw(); return true;
    }
    if ((k === 'delete' || k === 'backspace') && this.sel) { this.remove(this.sel); return true; }
    return false;
  }

  // ---------------------------------------------------------------- widths along the midline
  pxPerM(m) { return m.length_m ? pathLength(this.line(m)) / m.length_m : null; }
  newWidths(m) {
    const step = this.T.width_step_pct, n = Math.round(100 / step);
    const w = { step_pct: step, stations: Array.from({ length: n - 1 }, (_, k) => ({ f: +((k + 1) / n).toFixed(5), l: null, r: null, skipped: false, auto: false })) };
    return this.A.ui.width_auto === false ? w : this.autoWidths(m, w, false);
  }
  /** Find each width's edges in the picture: the biggest change in brightness out to about 3 m (10 ft) on each side.
   *  keep: leave edges a person has placed alone. */
  autoWidths(m, w, keep = true) {
    const img = this.ann.image(); if (!img) return w;
    const line = this.line(m), ppm = this.pxPerM(m) || pathLength(line) / 15, hi = Math.round(3.05 * ppm), lo = Math.max(3, Math.round(0.05 * ppm));
    const out = structuredClone(w);
    for (const st of out.stations) {
      if (st.skipped || keep && !st.auto && (st.l != null || st.r != null)) continue;
      const [c, n] = along(line, st.f);
      const l = findEdge(img, c, n, lo, hi), r = findEdge(img, c, [-n[0], -n[1]], lo, hi);
      Object.assign(st, { l: l == null ? null : Math.round(l * 10) / 10, r: r == null ? null : Math.round(r * 10) / 10, auto: true });
    }
    return out;
  }
  ends(m, st) {
    const [c, n] = along(this.line(m), st.f), guide = 0.06 * pathLength(this.line(m));
    return [c, [c[0] + n[0] * (st.l ?? guide), c[1] + n[1] * (st.l ?? guide)], [c[0] - n[0] * (st.r ?? guide), c[1] - n[1] * (st.r ?? guide)], n];
  }
  skipWidth(m, k) { const w = structuredClone(m.widths), st = w.stations[k]; st.skipped = !st.skipped; this.station = k; busy(null, () => this.edit(m.id, { widths: w })); }
  /** The small × beside each width on the picture (skips it), or the × of a skipped width (uses it again): its place, in pixels. */
  skipSpot(m, k, s) {
    const st = m.widths.stations[k], [c, L] = this.ends(m, st);
    if (st.skipped) return c;
    const d = Math.hypot(L[0] - c[0], L[1] - c[1]) || 1, out = 13 / s;
    return [L[0] + (L[0] - c[0]) / d * out, L[1] + (L[1] - c[1]) / d * out];
  }
  /** Which width's × is under the pointer, if any (only while on widths). */
  hitSkip(p, s) {
    const m = this.get(this.sel); if (!m?.widths || this.stage !== 'widths' || m.clip !== this.v.clip?.id || m.frame !== this.v.frame) return null;
    let best = null, bd = 7;
    m.widths.stations.forEach((st, k) => { const q = this.skipSpot(m, k, s), d = Math.hypot(q[0] - p[0], q[1] - p[1]) * s; if (d < bd) { bd = d; best = k; } });
    return best;
  }

  // ---------------------------------------------------------------- pointer
  /** Handles: every measurement's points on this frame (a click selects it); the selected one's landmarks, and its width ends while on widths. */
  handles() {
    const out = [];
    for (const m of this.onFrame()) {
      m.pts.forEach((p, i) => out.push({ id: 'meas', m: m.id, i: 'p' + i, p }));
      if (m.id !== this.sel) continue;
      for (const [k, p] of Object.entries(m.landmarks || {})) out.push({ id: 'meas', m: m.id, i: 'l:' + k, p });
      if (this.stage === 'widths') (m.widths?.stations || []).forEach((st, k) => { if (st.skipped) return; const [, L, Rr] = this.ends(m, st); out.push({ id: 'meas', m: m.id, i: `w:${k}:l`, p: L }, { id: 'meas', m: m.id, i: `w:${k}:r`, p: Rr }); });
    }
    return out;
  }
  grab(hd) { const m = this.get(hd.m); return { id: 'meas', m: hd.m, i: hd.i, orig: structuredClone(this.raw(m)) }; }
  drag(g, p) {
    const m = this.get(g.m); if (!m) return;
    this.sel = m.id; this.v.tool = true;
    if (g.i.startsWith('w:')) {               // a width's end: it slides along the width line only
      const [, idx, side] = g.i.split(':'), st = m.widths.stations[+idx], [c, n] = along(this.line(m), st.f);
      const d = (p[0] - c[0]) * n[0] + (p[1] - c[1]) * n[1];
      st[side] = Math.round(Math.max(0, side === 'l' ? d : -d) * 100) / 100; st.auto = false; st.skipped = false; this.station = +idx;
    } else if (g.i.startsWith('l:')) m.landmarks = { ...m.landmarks, [g.i.slice(2)]: p };
    else { const i = +g.i.slice(1); m.pts = m.pts.map((q, j) => j === i ? p : q); }
    this.v.draw();
  }
  release(g, p, moved) {
    const m = this.get(g.m); if (!m) return;
    if (this.sel !== m.id) this.select(m.id); else this.sel = m.id;
    if (g.i.startsWith('w:')) this.station = +g.i.split(':')[1];
    if (!moved) { this.ann.renderSide(); this.v.draw(); return; }
    const field = g.i.startsWith('w:') ? 'widths' : g.i.startsWith('l:') ? 'landmarks' : 'pts';
    busy(null, async () => {
      await this.ann.call(`flight/${this.fid}/measurements/${m.id}`, { [field]: m[field] }, 'PATCH');
      this.ann.remember(() => this.ann.call(`flight/${this.fid}/measurements/${m.id}`, { [field]: g.orig[field] }, 'PATCH'));
    });
  }
  cursorMoved() { return !!this.tool?.pts.length; }

  // ---------------------------------------------------------------- drawing on the frame
  draw(g, v, S, text, show, recent) {
    const playing = this.v.playing, list = playing ? recent(this.list) : this.onFrame().map(m => [m, 0]);
    const small = (s, [x, y], color) => { g.font = '600 10px system-ui'; g.lineWidth = 3; g.strokeStyle = 'rgba(0,0,0,.85)'; g.strokeText(s, x, y); g.fillStyle = color; g.fillText(s, x, y); };
    for (const [m, age] of list) {
      const key = `m:${m.id}`, sel = m.id === this.sel || key === this.ann.focus;
      if (this.tool?.mid === m.id) continue;          // being drawn again
      if (!show('measurements', key)) continue;
      const c = this.color(m), line = this.line(m).map(S), pts = m.pts.map(S), labels = show('labels', key);
      g.save(); g.globalAlpha = 1 - 0.7 * age / 0.6;
      for (const [cl, w] of [['rgba(0,0,0,.75)', sel ? 5.5 : 4], [c, sel ? 2.6 : 1.8]]) { g.strokeStyle = cl; g.lineWidth = w; g.beginPath(); line.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.stroke(); }
      if (m.kind === 'calibration') {            // a segment: a short tick across each end, no arrow
        const [a, b] = [pts[0], pts.at(-1)], L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, nx = -(b[1] - a[1]) / L * 7, ny = (b[0] - a[0]) / L * 7;
        for (const q of [a, b]) for (const [cl, w] of [['rgba(0,0,0,.75)', 4], [c, 2]]) { g.strokeStyle = cl; g.lineWidth = w; g.beginPath(); g.moveTo(q[0] - nx, q[1] - ny); g.lineTo(q[0] + nx, q[1] + ny); g.stroke(); }
      } else if (m.kind === 'animal' && m.type !== 'other' && line.length >= 2) {      // the way it faces: toward the rostrum, the first point
        const a = line[0], b = line[Math.min(3, line.length - 1)];
        drawGlyph(g, 'arrow', a[0] + (a[0] - b[0]) / (Math.hypot(a[0] - b[0], a[1] - b[1]) || 1) * 10, a[1] + (a[1] - b[1]) / (Math.hypot(a[0] - b[0], a[1] - b[1]) || 1) * 10, 5.5, c, { angle: Math.atan2(a[0] - b[0], -(a[1] - b[1])) });
      }
      pts.forEach(q => drawGlyph(g, 'target', ...q, sel ? R : R - 1.5, c, { ring: sel }));
      if (m.type === 'body_condition') {
        for (const [k, p] of Object.entries(m.landmarks || {})) {
          const q = S(p); drawGlyph(g, 'target', ...q, sel ? R : R - 1.5, LM_COLOR, { ring: sel && this.armLm === k });
          if (labels && sel) small(this.K.landmarks.find(l => l.id === k)?.name.split(' (')[0] || k, [q[0] + 9, q[1] - 8], LM_COLOR);
        }
        // the selected one's widths only while on widths, so they don't get in the way of the rest
        if (m.widths && show('widths', key) && (m.id !== this.sel || this.stage === 'widths')) this.drawWidths(g, m, S, m.id === this.sel, labels, small);
      }
      if (labels) {
        const tip = pts[0], val = m.length_m == null ? '' : ` ${fmt.dist(m.length_m)}${m.error_pct != null ? ` (${m.error_pct > 0 ? '+' : ''}${num(m.error_pct, 1)}%)` : ''}${m.condition?.bai != null ? `, BAI ${num(m.condition.bai, 1)}` : ''}`;
        text(`${this.who(m)} ${this.title(m)}${val}`.trim(), [tip[0] + 12, tip[1] - 12], c);
      }
      g.restore();
    }
    if (playing) return;
    // a line being drawn
    const t = this.tool;
    if (t && t.pts.length) {
      const c = t.type === 'calibration' ? '#ffffff' : (this.K.animal_measures.find(d => d.id === t.type)?.color || '#fff');
      const pts = [...t.pts, ...(this.ann.hover ? [this.ann.hover] : [])], q = (t.type === 'body_condition' && this.T.curve && pts.length >= 3 ? bezier(pts) : pts).map(S);
      g.save(); g.strokeStyle = c; g.lineWidth = 2; g.beginPath(); q.forEach((a, i) => i ? g.lineTo(...a) : g.moveTo(...a)); g.stroke(); g.restore();
      t.pts.forEach(p => drawGlyph(g, 'target', ...S(p), R, c));
      const pose = this.v.pose;
      if (pose?.position && pts.length >= 2) {
        const w = pts.map(p => toSurface(pose, ...p));
        if (w.every(Boolean)) {
          const len = w.slice(1).reduce((s, b, i) => s + Math.hypot(b.east - w[i].east, b.north - w[i].north), 0);
          text(`${fmt.dist(len)}${this.multi(t.type) ? '  (Enter to finish)' : ''}`, [q.at(-1)[0] + 10, q.at(-1)[1] + 16], c);
        }
      }
    }
  }
  /** Each width: a line across the midline between its ends, with the total, and each side's distance from the midline at its middle. */
  drawWidths(g, m, S, sel, labels, small) {
    const vals = m.widths_m || [], s = this.v.now().s;
    const gap = pathLength(this.line(m)) * s * (m.widths.step_pct || 5) / 100;       // on screen, between neighbouring widths
    m.widths.stations.forEach((st, k) => {
      const [c0, L0, R0] = this.ends(m, st), c = S(c0), L = S(L0), Rr = S(R0), on = sel && this.station === k, w = vals[k];
      if (st.skipped) { g.save(); g.strokeStyle = '#fff'; g.lineWidth = 1.5; g.globalAlpha = 0.8; g.beginPath(); g.moveTo(c[0] - 4, c[1] - 4); g.lineTo(c[0] + 4, c[1] + 4); g.moveTo(c[0] + 4, c[1] - 4); g.lineTo(c[0] - 4, c[1] + 4); g.stroke(); g.restore(); return; }
      const set = st.l != null && st.r != null;
      g.save(); g.setLineDash(set ? [] : [4, 4]); g.globalAlpha = set ? 0.95 : 0.6;
      for (const [cl, lw] of [['rgba(0,0,0,.7)', on ? 4 : 3], [on ? '#fff' : W_COLOR, on ? 2 : 1.2]]) { g.strokeStyle = cl; g.lineWidth = lw; g.beginPath(); g.moveTo(...L); g.lineTo(...Rr); g.stroke(); }
      g.restore();
      if (sel) {        // a small × beyond the left end: click to skip this width
        const q = S(this.skipSpot(m, k, s));
        g.save(); g.fillStyle = 'rgba(17,24,31,.75)'; g.beginPath(); g.arc(...q, 5.5, 0, 7); g.fill();
        g.strokeStyle = '#fff'; g.lineWidth = 1.3; g.beginPath(); g.moveTo(q[0] - 2.5, q[1] - 2.5); g.lineTo(q[0] + 2.5, q[1] + 2.5); g.moveTo(q[0] + 2.5, q[1] - 2.5); g.lineTo(q[0] - 2.5, q[1] + 2.5); g.stroke(); g.restore();
      }
      if (sel) for (const [q, has] of [[L, st.l != null], [Rr, st.r != null]]) drawGlyph(g, 'target', ...q, 4.5, has ? (st.auto ? '#ffe066' : '#fff') : 'rgba(255,255,255,.5)', { alpha: has ? 1 : 0.6, ring: on });
      // values only where there's room for them (zoom in to see them all), and always for the selected width
      if (labels && sel && w?.width_m != null && (on || (gap > 60 && Math.hypot(L[0] - Rr[0], L[1] - Rr[1]) > 70))) {
        small(fmt.dist(w.left_m), [(c[0] + L[0]) / 2 + 3, (c[1] + L[1]) / 2 - 3], '#fff');
        small(fmt.dist(w.right_m), [(c[0] + Rr[0]) / 2 + 3, (c[1] + Rr[1]) / 2 - 3], '#fff');
        small(`${num(w.pct, 0)}%  ${fmt.dist(w.width_m)}`, [L[0] + 7, L[1] - 6], '#ffe066');
      }
    });
  }

  // ---------------------------------------------------------------- the Measure tab
  tab() {
    const T = this.T, here = this.onFrame(), m = this.get(this.sel), t = this.tool;
    const tool = (type, label, key, color) => h('button', { class: 'tool' + (t?.type === type && !t.mid ? ' on' : ''), onclick: () => this.start(type) }, glyphEl('target', 4.5, color), h('kbd', {}, key), label);
    const nameIn = h('input', { type: 'text', id: 'meas-name', list: 'meas-names', placeholder: 'Other: name, then Enter (E)', 'aria-label': 'Name of the measurement', style: 'width:13em',
      onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); this.start('other'); } else if (e.key === 'Escape') e.target.blur(); } });
    const names = [...new Set(this.list.filter(x => x.type === 'other').map(x => x.name))];
    const cal = this.calDef(), O = this.A.state.kinds.orientations;
    return [this.ann.animalPicker(), this.ann.whoNote(),
      h('h3', {}, 'Of the animal'),
      h('div', { class: 'field' }, h('span', {}, 'Lying'), h('select', { 'aria-label': 'Orientation', title: 'Which way the animal lies in the picture, for the next measurement',
        onchange: e => { this.orient = e.target.value; } }, O.map(o => h('option', { value: o.id, selected: o.id === this.orient }, o.name)))),
      h('div', { class: 'tools' }, ...this.K.animal_measures.filter(d => d.id !== 'other').map(d => tool(d.id, d.name, d.key.toUpperCase(), d.color)),
        h('span', { class: 'row' }, nameIn, h('datalist', { id: 'meas-names' }, names.map(x => h('option', { value: x }))), tool('other', 'Other', 'E', this.K.animal_measures.find(d => d.id === 'other').color))),
      h('h3', {}, 'Calibration object'),
      h('div', { class: 'row' }, h('select', { 'aria-label': 'Calibration object', onchange: e => { this.calObj = e.target.value; this.ann.renderSide(); } },
        T.calibration.map(c => h('option', { value: c.id, selected: c.id === cal?.id }, `${c.name}${c.known_m != null ? ` (${fmt.dist(c.known_m)})` : ''}`))),
        tool('calibration', 'Measure it', 'C', '#ffffff'),
        h('button', { class: 'link', onclick: () => this.A.goPage('definitions') }, 'Objects and lengths…')),
      t ? this.drawing(t) : m ? this.panel(m) : null,
      this.listing(),
      h('p', { class: 'muted' }, 'Click a measurement’s point to select it; drag points to move them. Esc steps back, Delete removes the selected measurement. Widths, curve and body condition settings are in ',
        h('button', { class: 'link', onclick: () => this.A.goPage('definitions') }, 'Settings › Annotations'), '.')];
  }
  /** Every measurement of the chosen animal, and of calibration objects, in time order: click one to go to it. Those on this frame are marked. */
  listing() {
    const an = this.ann.animal, mine = this.list.filter(x => x.kind === 'calibration' || x.animal === an), here = new Set(this.onFrame().map(x => x.id));
    return [h('h3', {}, `Measurements of ${this.ann.label(an)}, and calibration`),
      mine.length ? h('div', { class: 'tablewrap', 'data-keep': 'meas-list', style: 'max-height:280px' }, h('table', { class: 'marks' }, mine.map(x => h('tr', {
        class: (x.id === this.sel ? 'sel ' : '') + (here.has(x.id) ? 'cur' : ''), style: 'cursor:pointer', title: here.has(x.id) ? 'On this frame' : 'Go to its frame',
        onclick: () => { this.ann.go({ meas: x }); this.select(x.id); } },
        h('td', { class: 'mono' }, fmt.time(x.utc, 0)), h('td', {}, glyphEl('target', 4, this.color(x)), this.title(x)), h('td', {}, this.value(x)),
        h('td', { class: 'acts' }, h('button', { 'aria-label': 'Delete', title: 'Delete', onclick: e => { e.stopPropagation(); this.remove(x.id); } }, '×'))))))
        : h('p', { class: 'muted' }, 'None yet.')];
  }
  value(m) {
    if (m.length_m == null) return m.has_position ? '–' : 'no position';
    const c = m.condition;
    return `${fmt.dist(m.length_m)}${m.error_pct != null ? ` (${m.error_pct > 0 ? '+' : ''}${num(m.error_pct, 1)}%)` : ''}${c?.bai != null ? ` · BAI ${num(c.bai, 1)}` : ''}${m.grade ? ` · grade ${m.grade}` : ''}`;
  }
  drawing(t) {
    const what = t.type === 'calibration' ? this.calDef(t.cal)?.name : t.type === 'other' ? t.name : this.K.animal_measures.find(d => d.id === t.type)?.name;
    const tip = { body_condition: 'Click the rostrum tip, then points down the midline, then the fluke notch. Enter (or a click on the last point) finishes.',
      head_length: 'Click the rostrum tip, then the blowholes.', other: 'Click two or more points. Enter finishes.', calibration: 'Click one end, then the other.' }[t.type];
    return h('div', { class: 'box on' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, `${t.mid ? 'Redrawing' : 'Measuring'}: ${what}${t.type !== 'calibration' ? ` of ${this.ann.label(this.ann.animal)}` : ''}`),
      h('button', { onclick: () => { this.tool = null; this.ann.renderSide(); this.v.draw(); } }, 'Cancel')),
      h('p', { class: 'hint' }, `${tip} ${t.pts.length ? `${t.pts.length} point${t.pts.length > 1 ? 's' : ''} so far; Esc takes the last back.` : ''}`),
      t.type === 'body_condition' ? h('p', { class: 'muted' }, this.T.curve ? 'A smooth curve is drawn through the points (on by default in Settings).' : 'Straight between points; a smooth curve can be turned on once it’s saved.') : null);
  }
  /** The selected measurement: its parts, and for body condition each stage. */
  panel(m) {
    const bc = m.type === 'body_condition', L = m.landmarks_m || {}, c = m.condition || {};
    const kv = rows => h('table', { class: 'kv' }, rows.filter(Boolean).map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v))));
    const head = h('div', { class: 'row' }, h('b', { class: 'grow' }, `${this.who(m)} ${this.title(m)}`.trim(), h('span', { class: 'muted' }, ` · ${fmt.time(m.utc)} · frame ${m.frame}`)),
      h('button', { onclick: () => this.redraw(m), title: 'Draw the line again' }, 'Redraw'), h('button', { onclick: () => this.remove(m.id) }, 'Delete'), h('button', { class: 'primary', onclick: () => this.done() }, 'Done'));
    const base = kv([['Length', m.length_m == null ? (m.has_position ? '–' : 'no camera position') : `${fmt.dist(m.length_m)}${m.straight_m != null && m.pts.length > 2 ? ` along the line (${fmt.dist(m.straight_m)} straight)` : ''}`],
      m.known_m != null ? ['Known', `${fmt.dist(m.known_m)}: ${m.error_pct > 0 ? '+' : ''}${num(m.error_pct, 2)}%`] : m.kind === 'calibration' ? ['Known', 'not set (Settings › General)'] : null,
      m.bearing != null ? ['Facing', `${num(m.bearing, 0)}°`] : null, ['Camera', m.camera?.altitude_m != null ? `${fmt.alt(m.camera.altitude_m)} up, pitch ${num(m.camera.pitch_deg, 1)}°` : '–']]);
    const orient = m.kind === 'animal' ? h('div', { class: 'field' }, h('span', {}, 'Lying'), h('select', { 'aria-label': 'Orientation of this measurement',
      onchange: e => busy(e.target, () => this.edit(m.id, { orientation: e.target.value })) }, this.A.state.kinds.orientations.map(o => h('option', { value: o.id, selected: o.id === (m.orientation || 'dorsal') }, o.name)))) : null;
    const note = h('input', { type: 'text', placeholder: 'Note', value: m.note || '', 'aria-label': 'Note', style: 'width:100%', onkeydown: e => { if (e.key === 'Enter') e.target.blur(); },
      onchange: e => busy(e.target, () => this.edit(m.id, { note: e.target.value })) });
    if (!bc) return h('div', { class: 'box on' }, head, base, orient, note);
    const stages = h('div', { class: 'row' }, STAGES.map(([s, n], i) => h('button', { class: 'chipbtn' + (this.stage === s ? ' on' : ''), onclick: () => this.setStage(s) }, `${i + 1} ${n}`)));
    let body = [];
    if (this.stage === 'line') {
      body = [kv([['Points', `${m.pts.length}, rostrum tip to fluke notch`], ['Facing', m.bearing != null ? `${num(m.bearing, 0)}°` : '–']]),
        h('div', { class: 'row' }, h('label', { class: 'row', title: 'A smooth curve through the midline points (as MorphoMetriX can); widths follow it' },
          h('input', { type: 'checkbox', checked: !!m.curve, onchange: e => busy(e.target, () => this.edit(m.id, { curve: e.target.checked })) }), 'Smooth curve through the points'),
          h('span', { class: 'grow' }), h('button', { onclick: () => this.redraw(m), title: 'Draw the midline again; landmarks, widths and grades stay' }, 'Redraw midline')),
        h('p', { class: 'muted' }, 'Drag a point to move it. Enter goes on to the landmarks.')];
    } else if (this.stage === 'landmarks') {
      body = [h('p', { class: 'hint' }, this.armLm ? `Click the ${this.K.landmarks.find(l => l.id === this.armLm).name.toLowerCase()}. X if it can’t be seen; keys 1–6 choose another.` : 'All landmarks placed or skipped. Enter goes on to the widths.'),
        h('table', { class: 'marks' }, this.K.landmarks.map(l => { const has = (m.landmarks || {})[l.id], sk = (m.skipped || []).includes(l.id);
          return h('tr', { class: this.armLm === l.id ? 'sel' : null }, h('td', {}, glyphEl('target', 4, LM_COLOR), h('kbd', {}, l.key), l.name), h('td', {}, has ? 'placed' : sk ? h('span', { class: 'muted' }, 'skipped') : '–'),
            h('td', { class: 'acts' }, h('button', { class: this.armLm === l.id ? 'on' : null, onclick: () => this.armLandmark(l.id) }, has ? 'Move' : 'Place'), has || sk ? h('button', { 'aria-label': 'Remove', title: 'Remove', onclick: () => this.removeLandmark(m, l.id) }, '×') : null)); })),
        kv([['Rostrum–blowholes', fmt.dist(L.rostrum_to_blowholes_m)], ['Eye width', fmt.dist(L.eye_width_m)], ['Rostrum–eyes', fmt.dist(L.rostrum_to_eyes_m)],
          ['Fluke span', fmt.dist(L.fluke_span_m)], ['Peduncle at', L.peduncle_pct == null ? '–' : `${num(L.peduncle_pct, 1)}% of length`]])];
    } else if (this.stage === 'grades') {
      const g = m.grades || {};
      body = [h('p', { class: 'hint' }, `Grade each: 1 good, 2 medium, 3 poor (keys 1 2 3 grade the one marked ▸). Enter finishes.`),
        h('table', { class: 'grades' }, this.K.grades.map((d, i) => h('tr', { class: i === this.gradeAt ? 'sel' : null, onclick: () => { this.gradeAt = i; this.ann.renderSide(); } },
          h('td', {}, i === this.gradeAt ? '▸ ' : '', h('b', {}, d.letter), ' ', d.name),
          h('td', { class: 'acts' }, [1, 2, 3].map(v => h('button', { class: 'chipbtn' + (g[d.id] === v ? ' on' : ''), title: d.levels[v - 1], onclick: e => { e.stopPropagation(); this.gradeAt = i; this.grade(m, d.id, v); } }, String(v)))),
          h('td', { class: 'muted small' }, g[d.id] ? d.levels[g[d.id] - 1] : '')))),
        h('p', {}, m.grade ? `Worst grade: ${m.grade}${m.grades_complete ? '' : ` (${m.graded} of ${this.K.grades.length} graded)`}. Each measure counts only the grades that bear on it:` : 'Not graded yet.'),
        m.grade ? h('table', { class: 'kv' }, Object.entries(this.A.state.kinds.grade_groups).map(([k, n]) => { const g = (m.grade_for || {})[k], out = this.T.exclude_grade && g != null && g >= this.T.exclude_grade;
          return h('tr', {}, h('td', {}, n), h('td', {}, g == null ? 'not graded' : `${g}${out ? ' · left out of averages' : ''}`)); })) : null];
    } else if (this.stage === 'widths') {
      const W = m.widths?.stations || [], vals = m.widths_m || [];
      body = [h('div', { class: 'row' }, h('span', { class: 'grow muted' }, `Every ${m.widths?.step_pct ?? this.T.width_step_pct}% of the length.`),
          h('button', { title: 'Find the edges again, in the picture, for every width not placed by hand', onclick: e => busy(e.target, () => this.edit(m.id, { widths: this.autoWidths(m, m.widths, true) })) }, 'Find edges'),
          h('button', { title: 'Make the widths again at the spacing in Settings', onclick: e => busy(e.target, () => this.edit(m.id, { widths: this.newWidths(m) })) }, 'Reset')),
        h('div', { class: 'tablewrap', 'data-keep': 'widths', style: 'max-height:260px' }, h('table', { class: 'kv widths' }, h('tr', {}, ['At', 'Width', 'Left', 'Right', ''].map(x => h('th', {}, x))),
          W.map((st, k) => { const v = vals[k];
            return h('tr', { class: this.station === k ? 'sel' : null, style: 'cursor:pointer', onclick: () => { this.station = k; this.v.draw(); this.ann.renderSide(); } },
              h('td', {}, `${num(st.f * 100, 1)}%`), h('td', {}, st.skipped ? h('span', { class: 'muted' }, 'skipped') : v?.width_m != null ? `${fmt.dist(v.width_m)}${st.auto ? ' ·' : ''}` : '–'),
              h('td', {}, v?.left_m != null ? fmt.dist(v.left_m) : ''), h('td', {}, v?.right_m != null ? fmt.dist(v.right_m) : ''),
              h('td', {}, h('button', { onclick: e => { e.stopPropagation(); this.skipWidth(m, k); } }, st.skipped ? 'Use' : 'Skip'))); }))),
        h('p', { class: 'muted' }, 'Drag each end to the edge of the body. Yellow ends were found in the picture (·): check them. To skip a width that can’t be seen, click the small × beside it on the picture, Skip here, or select it and press X.')];
    }
    const cond = kv([['Body volume', c.volume_m3 != null ? `${num(c.volume_m3, 2)} m³` : `– ${c.volume_note || ''}`], ['Surface area', c.sa_m2 != null ? `${num(c.sa_m2, 2)} m²` : '–'],
      ['Body area index', c.bai != null ? num(c.bai, 2) : `– ${c.bai_note || ''}`]]);
    return h('div', { class: 'box on' }, head, base, orient, stages, ...body, h('h4', {}, 'Body condition'), cond,
      h('p', { class: 'muted' }, `Volume: ${c.volume_method === 'ellipse' ? 'elliptical' : 'circular'} frustums, ${(c.volume_range || []).join('–')}% of length${c.volume_note ? ` (${c.volume_note})` : ''}. SA and BAI: ${c.bai_method}, ${(c.bai_range || []).join('–')}%${c.bai_note ? ` (${c.bai_note})` : ''}.`), note);
  }
}
