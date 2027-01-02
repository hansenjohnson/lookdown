// Annotate › Body Condition and Setup › Calibration: measurements on a frame, of an animal or of a calibration object.
//   Body condition  landmarks first (rostrum tip, blowholes, eyes, insertion, fluke notch, fluke tips), then the midline: a
//                   smooth curve through the landmarks ticked for it (from the top rostrum tip, blowholes, insertion and fluke
//                   notch; from the side rostrum tip and insertion), first to last, with points added where it needs to
//                   bend; then widths (heights, from the side) every few percent of its length; then quality grades
//                   (Christiansen et al. 2018); then, optionally, background points on water. Each part can be gone back
//                   to. Results are only in Metrics, once complete.
//   Calibration     a known object's two ends: a segment, not a heading
import { h, busy, toast, num, fmt, along, pathLength, spline, fractionAlong, toSurface } from './util.js';
import { drawGlyph, glyphEl } from './glyphs.js';
import { calWarning, CAL_LIMIT } from './side.js';

const R = 6.5, SNAP_PX = 10;
const STAGES = [['landmarks', 'Landmarks'], ['line', 'Midline'], ['widths', 'Widths'], ['grades', 'Grades'], ['background', 'Background']];
const BG_COLOR = '#4dd2ff', BG_NEAR = 3, BG_FAR = 2, BG_MAX = 20;      // background: points on water near the animal, for training
const LM_COLOR = '#ffb347', W_COLOR = '#ffffff';
const MID_STEP = 0.1;          // a point to drag every 10% of the length, besides the landmarks the midline runs through
const GUIDE_M = 1;             // with no width template, a width not yet placed is shown 1 m each side of the midline

export class Measures {
  constructor(ann) {
    this.ann = ann; this.A = ann.A; this.list = [];
    this.tool = null;          // a calibration segment being drawn: { type, cal, pts, mid (redrawing that measurement) }
    this.sel = null; this.stage = null; this.armLm = null; this.station = null; this.gradeAt = 0; this.calObj = 'rod';
    this.orient = 'dorsal';     // which way the animal lies, for a new measurement
    this.node = null;           // the midline point picked (to remove), by its index
    this.bg = null;             // the background point picked, by its index
    this.mirrorFrom = 'l';      // mirroring copies this side of each width onto the other
  }
  get v() { return this.A.viewer; }
  get fid() { return this.ann.fid; }
  get T() { return this.ann.T.measure; }
  get K() { return this.A.state.kinds; }
  get page() { return this.A.page === 'camera' ? 'cal' : 'body'; }
  take(r) { this.list = r.measurements; if (this.sel && !this.get(this.sel)) { this.sel = null; this.stage = null; } }
  get(id) { return this.list.find(m => m.id === id) || null; }
  kind(m) { return this.K.animal_measures.find(d => d.id === m.type) || { name: m.object || m.type, color: '#ffffff' }; }
  color(m) { return m.kind === 'calibration' ? '#ffffff' : this.kind(m).color; }
  title(m) { return m.kind === 'calibration' ? m.object : this.kind(m).name; }
  who(m) { return m.kind === 'calibration' ? '' : this.ann.label(m.animal); }
  onFrame() { const v = this.v; return v.clip && v.frame != null ? this.list.filter(m => m.clip === v.clip.id && m.frame === v.frame) : []; }
  line(m) { return m.type === 'body_condition' && m.pts.length >= 3 ? spline(m.pts) : m.pts; }
  calDef(id = this.calObj) { return this.T.calibration.find(c => c.id === id) || this.T.calibration[0]; }
  lmName(id) { return this.K.landmarks.find(l => l.id === id)?.name || id; }
  raw(m) {
    const r = {}; for (const k of ['id', 'kind', 'type', 'animal', 'name', 'clip', 'frame', 'media_s', 'pts', 'landmarks', 'skipped', 'widths', 'grades', 'background', 'orientation', 'midline', 'note', 'annotator', 'created']) if (m[k] !== undefined) r[k] = m[k];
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

  // ---------------------------------------------------------------- starting
  /** A new body condition measurement of the chosen animal, on this frame: it starts with the landmarks. */
  newBody() {
    if (this.ann.nameless()) return;
    const here = this.ann.here();
    if (!here) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    busy(null, async () => {
      const animal = await this.ann.animalId();
      const m = await this.create({ kind: 'animal', type: 'body_condition', animal, ...here, pts: [], orientation: this.orient });
      this.select(m.id, 'landmarks');
      toast('Click each landmark asked for. X if one can’t be seen; Enter goes on to the midline.');
    });
  }
  /** Start drawing a calibration object (the one chosen). */
  start(type) {
    if (type === 'body_condition') return this.newBody();
    if (this.ann.nameless()) return;
    if (!this.ann.here()) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    if (!this.calDef()) return toast('Add a calibration object in Settings › Annotations first.');
    this.tool = this.tool && !this.tool.mid && !this.tool.pts.length ? null : { type, cal: this.calDef().id, pts: [] };
    if (this.tool) { this.sel = null; this.stage = null; }
    this.v.tool = !!this.tool || !!this.sel; this.ann.renderSide(); this.v.draw();
  }
  /** Draw a calibration measurement's segment again. */
  redraw(m) { this.tool = { type: 'calibration', cal: m.type, pts: [], mid: m.id }; this.ann.renderSide(); this.v.draw(); }
  select(id, stage = null) {
    this.sel = id; this.tool = null; this.armLm = null; this.station = null; this.node = null; this.bg = null;
    const m = this.get(id);
    this.stage = m?.type === 'body_condition' ? stage ?? (m.pts.length >= 2 ? 'line' : 'landmarks') : null;
    if (this.stage === 'landmarks') this.armLm = this.nextLandmark(m);
    if (this.stage === 'grades') this.gradeAt = Math.max(0, this.K.grades.findIndex(g => !(m.grades || {})[g.id]));
    this.v.tool = true; this.ann.renderSide(); this.v.draw(); this.ann.markTable();
  }
  done() { this.sel = null; this.stage = null; this.tool = null; this.armLm = null; this.station = null; this.v.tool = false; this.ann.renderSide(); this.v.draw(); }
  setStage(s) {
    const m = this.get(this.sel); if (!m) return;
    if (s !== 'landmarks' && m.pts.length < 2) {         // the midline comes from the landmarks: made on the way out of them
      if (!this.canBuild(m)) { toast('Place the rostrum tip and the fluke notch first: the midline runs between them.'); s = 'landmarks'; }
      else return busy(null, async () => { await this.buildMidline(m); this.setStage(s); });
    }
    this.stage = s; this.armLm = s === 'landmarks' ? this.nextLandmark(m) : null; this.station = s === 'widths' ? this.station : null; this.bg = null;
    if (s === 'background' && !(m.background || []).length) return this.placeBackground(m);
    if (s === 'grades') this.gradeAt = Math.max(0, this.K.grades.findIndex(g => !(m.grades || {})[g.id]));
    this.ann.renderSide(); this.v.draw();
  }
  nextLandmark(m) { return this.K.landmarks.find(l => !(m?.landmarks || {})[l.id] && !(m?.skipped || []).includes(l.id))?.id || null; }
  /** Enter: finish a calibration segment, or go on to the next part of a body condition measurement. */
  enter() {
    if (this.tool) return this.tool.pts.length >= 2 ? this.finish() : toast('Click both ends first.');
    const m = this.get(this.sel); if (!m) return;
    if (m.type !== 'body_condition') return this.done();
    const i = STAGES.findIndex(([s]) => s === this.stage);
    if (i < 0 || i === STAGES.length - 1) { toast(m.complete ? 'Body condition measurement complete. Its results are in Metrics.' : 'Done for now. It counts in Metrics once it has a midline and every grade.'); return this.done(); }
    if (STAGES[i + 1][0] === 'background' && m.pts.length < 2) { toast('Done for now: background points need a midline.'); return this.done(); }
    this.setStage(STAGES[i + 1][0]);
  }
  /** Save a calibration segment: a new measurement, or the new ends of one being redrawn. */
  finish() {
    const t = this.tool, here = this.ann.here(); if (!t) return;
    if (!here) return toast('Pause on a frame first.');
    this.tool = null;
    busy(null, async () => {
      const m = t.mid ? await this.edit(t.mid, { pts: t.pts }) : await this.create({ kind: 'calibration', type: t.cal, ...here, pts: t.pts });
      this.select(m.id);
    });
  }

  // ---------------------------------------------------------------- the midline, from the landmarks
  /** top (widths) or side (heights), from the orientation. */
  view(m) { return this.K.orientations.find(o => o.id === (m.orientation || 'dorsal'))?.view || 'top'; }
  cross(m) { return this.view(m) === 'top' ? 'width' : 'height'; }
  /** The landmarks the midline runs through, in body order: the measurement's own, else the default for its view. */
  through(m) { return m.midline || this.K.midline_default[this.view(m)]; }
  anchors(m) { return this.through(m).filter(id => (m.landmarks || {})[id]).map(id => [id, m.landmarks[id]]); }
  canBuild(m) { const t = this.through(m), l = m.landmarks || {}; return !!(l[t[0]] && l[t.at(-1)]); }
  lmShort(id) { return this.lmName(id).replace(/ \(.*\)$/, '').toLowerCase(); }
  /** The midline ticked a landmark more or less: made again from the landmarks if it was there. */
  setThrough(m, id, on) {
    const t = this.through(m), next = this.K.midline_through.filter(x => x === id ? on : t.includes(x));
    if (next.length < 2) { toast('The midline needs two landmarks at least: where it starts and where it ends.'); return this.ann.renderSide(); }
    const same = next.join() === this.K.midline_default[this.view(m)].join();
    busy(null, async () => { const got = await this.edit(m.id, { midline: same ? null : next }); await this.again(got); this.ann.renderSide(); this.v.draw(); });
  }
  /** After the landmarks it runs through changed: the midline made again from them, if there was one (widths stay). */
  async again(m) {
    if ((m.pts || []).length < 2) return;
    if (!this.canBuild(m)) return toast(`Place the ${this.lmShort(this.through(m)[0])} and the ${this.lmShort(this.through(m).at(-1))} to make the midline again.`);
    await this.buildMidline(m); toast('Midline made again from the landmarks ticked for it.');
  }
  /** The midline from the landmarks alone: a smooth curve through those ticked for it, from the first to the last. Few points keep it as stiff as a whale; points are added where it needs bending. Widths are made
   *  for it (not placed yet). */
  async buildMidline(m) {
    const got = await this.edit(m.id, { pts: this.anchors(m).map(x => [...x[1]]) });
    if (!got.widths) await this.edit(got.id, { widths: this.newWidths(got) }, false);
  }
  /** Whether a midline point is one of the landmarks it runs through (those can't be taken out, only moved). */
  isAnchor(m, p) { return this.anchors(m).some(([, q]) => q[0] === p[0] && q[1] === p[1]); }
  /** A point added to the midline where it was clicked, between the points either side of it. */
  addNode(m, p) {
    const line = this.line(m), f = fractionAlong(line, p), fs = m.pts.map(q => fractionAlong(line, q));
    let at = fs.findIndex(x => x > f); if (at < 1) at = at === 0 ? 1 : m.pts.length - 1;
    const pts = m.pts.map(q => [...q]); pts.splice(at, 0, [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10]);
    this.node = at;
    busy(null, async () => { await this.edit(m.id, { pts }); this.ann.renderSide(); this.v.draw(); });
  }
  removeNode(m, i) {
    if (i == null || !m.pts[i]) return toast('Click a point on the midline first, then X or Delete to take it out.');
    if (this.isAnchor(m, m.pts[i])) return toast('That point is a landmark: drag it, or take the landmark out on Landmarks.');
    const pts = m.pts.filter((_, j) => j !== i); this.node = null;
    busy(null, async () => { await this.edit(m.id, { pts }); this.ann.renderSide(); this.v.draw(); });
  }
  /** A point every 10% of the length, besides the landmarks (where the curve needs many). */
  everyTenth(m) {
    const a = this.anchors(m).map(x => x[1]), line = this.line(m), fa = m.pts.map(q => fractionAlong(line, q));
    const pts = m.pts.map((q, i) => [fa[i], [...q]]);
    for (let f = MID_STEP; f < 1 - 1e-9; f += MID_STEP) if (fa.every(x => Math.abs(x - f) > 0.04)) pts.push([f, along(line, f)[0].map(v => Math.round(v * 10) / 10)]);
    pts.sort((x, y) => x[0] - y[0]); void a; this.node = null;
    busy(null, async () => { await this.edit(m.id, { pts: pts.map(x => x[1]) }); this.ann.renderSide(); this.v.draw(); });
  }
  /** Background: points on water only, near the animal, for training a model to tell whale from water later. A few are placed
   *  at random outside the outline (most within about a body width of it, some farther), inside the picture and apart from
   *  each other, for the analyst to check: drag any not on water, take out any not wanted. */
  placeBackground(m) {
    const line = this.line(m); if (line.length < 2) return toast('Background points need a midline.');
    const W = (m.widths?.stations || []).map(st => { const [, L, Rr] = this.ends(m, st); return [L, Rr]; });
    const poly = [line[0], ...W.map(x => x[0]), line.at(-1), ...W.map(x => x[1]).reverse()];
    const wide = Math.max(10, ...W.map(([a, b]) => Math.hypot(a[0] - b[0], a[1] - b[1])), W.length ? 0 : 0.2 * pathLength(line));
    const [iw, ih] = this.v.size, edge = 0.02 * Math.min(iw, ih), got = [];
    const ok = q => q[0] > edge && q[1] > edge && q[0] < iw - edge && q[1] < ih - edge && !inside(poly, q) && lineDistance(poly.concat([poly[0]]), q) > 0.15 * wide
      && got.every(o => Math.hypot(o[0] - q[0], o[1] - q[1]) > 0.5 * wide);
    for (const [n, lo, hi] of [[BG_NEAR, 0.3, 1], [BG_FAR, 1.5, 3]]) {
      for (let k = 0, tries = 0; k < n && tries < 400; tries++) {
        const f = 0.03 + 0.94 * Math.random(), [c, d] = along(line, f), side = Math.random() < 0.5 ? 1 : -1;
        const st = W.length ? m.widths.stations.reduce((a, b) => Math.abs(b.f - f) < Math.abs(a.f - f) ? b : a) : null;
        const half = st ? Math.hypot(...[0, 1].map(j => this.ends(m, st)[side > 0 ? 1 : 2][j] - c[j])) : 0.1 * wide;
        const r = half + (lo + (hi - lo) * Math.random()) * wide, q = [c[0] + side * d[0] * r, c[1] + side * d[1] * r];
        if (ok(q)) { got.push(q.map(v => Math.round(v * 10) / 10)); k++; }
      }
    }
    if (!got.length) return toast('No room for background points in this picture: click on water to place some.');
    this.bg = null;
    busy(null, async () => { await this.edit(m.id, { background: got }); this.ann.renderSide(); this.v.draw();
      toast(`${got.length} background points placed. Drag any that aren't on water; X takes one out.`); });
  }
  removeBackground(m, i) {
    const b = (m.background || []).filter((_, j) => j !== i); this.bg = null;
    busy(null, async () => { await this.edit(m.id, { background: b }); this.ann.renderSide(); this.v.draw(); });
  }
  /** Back to the landmarks alone. */
  onlyLandmarks(m) {
    const pts = m.pts.filter(q => this.isAnchor(m, q)); this.node = null;
    if (pts.length === m.pts.length) return toast('There are no added points.');
    busy(null, async () => { await this.edit(m.id, { pts }); this.ann.renderSide(); this.v.draw(); });
  }
  rebuild(m) {
    if (!this.canBuild(m)) return toast(`Place the ${this.lmShort(this.through(m)[0])} and the ${this.lmShort(this.through(m).at(-1))} first.`);
    if (m.pts.length >= 2 && !confirm('Make the midline again from the landmarks alone? Points added to it are taken out; widths stay, measured from the new line.')) return;
    busy(null, async () => { await this.buildMidline(m); this.ann.renderSide(); this.v.draw(); });
  }
  /** A landmark the midline runs through was placed or moved: the midline follows it (its point moves, or one is added). */
  withAnchor(m, id, old, p) {
    const t = this.through(m);
    if (!t.includes(id) || m.pts.length < 2) return null;
    const pts = m.pts.map(q => [...q]), i = old ? pts.findIndex(q => q[0] === old[0] && q[1] === old[1]) : -1;
    if (i >= 0) { pts[i] = [...p]; return pts; }
    if (id === t[0]) return [[...p], ...pts.slice(1)];
    if (id === t.at(-1)) return [...pts.slice(0, -1), [...p]];
    const line = this.line(m), f = fractionAlong(line, p), fs = pts.map(q => fractionAlong(line, q));
    const at = fs.findIndex(x => x > f);
    pts.splice(at < 1 ? 1 : at, 0, [...p]);
    return pts;
  }

  // ---------------------------------------------------------------- clicks and keys
  click(p) {
    if (!this.ann.here()) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    const t = this.tool, s = this.v.now().s;
    if (t) {
      const last = t.pts.at(-1);
      if (last && Math.hypot(p[0] - last[0], p[1] - last[1]) * s < SNAP_PX) return;
      t.pts.push(p);
      if (t.pts.length === 2) return this.finish();
      this.ann.renderSide(); return this.v.draw();
    }
    const m = this.get(this.sel);
    if (m && this.stage === 'landmarks' && this.armLm) return this.placeLandmark(m, this.armLm, p);
    if (m?.type === 'body_condition' && this.stage === 'background') {
      const b = m.background || [];
      if (b.length >= BG_MAX) return toast(`That's ${BG_MAX} background points: take one out first.`);
      this.bg = b.length;
      return busy(null, async () => { await this.edit(m.id, { background: [...b, p.map(v => Math.round(v * 10) / 10)] }); this.ann.renderSide(); this.v.draw(); });
    }
    if (m?.type === 'body_condition' && this.stage === 'line' && m.pts.length >= 2) {
      if (lineDistance(this.line(m), p) * s <= 10) return this.addNode(m, p);
      if (this.node != null) { this.node = null; this.ann.renderSide(); return this.v.draw(); }
    }
    if (this.sel) { this.station = null; this.v.draw(); this.ann.renderSide(); }
  }
  placeLandmark(m, id, p) {
    const old = (m.landmarks || {})[id], lm = { ...(m.landmarks || {}), [id]: p }, sk = (m.skipped || []).filter(x => x !== id);
    const pts = this.withAnchor(m, id, old, p);
    busy(null, async () => {
      const n = await this.edit(m.id, { landmarks: lm, skipped: sk, ...(pts ? { pts } : {}) });
      this.armLm = this.nextLandmark(n); this.ann.renderSide(); this.v.draw();
      if (!this.armLm) toast('Landmarks done. Enter makes the midline from them.');
    });
  }
  /** A landmark that can't be seen, marked skipped on purpose (so it isn't taken for one forgotten). */
  skipLandmark(m, id) {
    const lm = { ...(m.landmarks || {}) }; delete lm[id];
    busy(null, async () => { const n = await this.edit(m.id, { landmarks: lm, skipped: [...new Set([...(m.skipped || []), id])] }); this.armLm = this.nextLandmark(n); this.ann.renderSide(); this.v.draw(); });
  }
  /** X: skip the landmark asked for, or the selected width. */
  skip() {
    const m = this.get(this.sel); if (!m) return false;
    if (this.stage === 'line' && this.node != null) { this.removeNode(m, this.node); return true; }
    if (this.stage === 'background' && this.bg != null) { this.removeBackground(m, this.bg); return true; }
    if (this.stage === 'landmarks' && this.armLm) { this.skipLandmark(m, this.armLm); return true; }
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
    const m = this.get(this.sel), body = this.page === 'body';
    if (body && this.stage === 'grades' && m && ['1', '2', '3'].includes(k)) {
      const g = this.K.grades[this.gradeAt]; this.grade(m, g.id, +k);
      if (this.gradeAt === this.K.grades.length - 1 && (m.grades || {})[g.id] !== +k) toast('All graded. Enter goes on to Background (optional).');
      return true;
    }
    const lm = body && this.stage === 'landmarks' && m && this.K.landmarks.find(l => l.key === k);
    if (lm) { this.armLm = lm.id; this.ann.renderSide(); this.v.draw(); return true; }        // 1–8: that landmark next
    if (body && k === 'w') { this.newBody(); return true; }
    if (body && m?.type === 'body_condition' && this.stage === 'widths' && k === 'm') { this.mirror(m, this.station == null ? 'all' : this.station); return true; }
    if (!body && k === 'c') { this.start('calibration'); return true; }
    if (k === 'enter') { this.enter(); return true; }
    if (k === 'x') { if (!this.skip()) toast('X skips the landmark asked for, or the selected width.'); return true; }
    if (k === 'escape') {
      if (this.tool) { if (this.tool.pts.length) this.tool.pts.pop(); else this.tool = null; }
      else if (this.armLm) this.armLm = null; else if (this.node != null) this.node = null; else if (this.bg != null) this.bg = null; else if (this.station != null) this.station = null; else if (this.sel) this.done();
      else return false;
      this.ann.renderSide(); this.v.draw(); return true;
    }
    if ((k === 'delete' || k === 'backspace') && this.sel) {
      if (this.stage === 'line' && this.node != null) this.removeNode(m, this.node);
      else if (this.stage === 'background' && this.bg != null) this.removeBackground(m, this.bg);
      else this.remove(this.sel);
      return true;
    }
    return false;
  }

  // ---------------------------------------------------------------- widths along the midline
  pxPerM(m) { return m.length_m ? pathLength(this.line(m)) / m.length_m : null; }
  /** The width template's width at a share f of the length, as a share of body length (none if there is no template). */
  tplAt(f) {
    const rows = this.T.width_template?.pct_bl; if (!rows?.length) return null;
    const x = f * 100; if (x <= rows[0][0]) return rows[0][1] / 100; if (x >= rows.at(-1)[0]) return rows.at(-1)[1] / 100;
    const i = rows.findIndex(r => r[0] >= x), [x0, y0] = rows[i - 1], [x1, y1] = rows[i];
    return (y0 + (y1 - y0) * (x - x0) / (x1 - x0)) / 100;
  }
  /** Where a width not placed yet is shown, each side of the midline, in pixels: half the template's width there, as a share
   *  of the midline's length in the picture; or 1 m with no template. */
  guide(m, f) {
    const line = this.line(m), t = this.tplAt(f), ppm = this.pxPerM(m);
    return t != null ? t * pathLength(line) / 2 : ppm ? GUIDE_M * ppm : 0.06 * pathLength(line);
  }
  /** Widths every few percent of the length, not placed yet: each is shown at the template's width until its ends are
   *  dragged to the body's edges. */
  newWidths(m) {
    const step = this.T.width_step_pct, n = Math.round(100 / step);
    const w = { step_pct: step, stations: Array.from({ length: n - 1 }, (_, k) => ({ f: +((k + 1) / n).toFixed(5), l: null, r: null, skipped: false, mirrored: null })) };
    return w;
  }
  ends(m, st) {
    const [c, n] = along(this.line(m), st.f), g = this.guide(m, st.f);
    return [c, [c[0] + n[0] * (st.l ?? g), c[1] + n[1] * (st.l ?? g)], [c[0] - n[0] * (st.r ?? g), c[1] - n[1] * (st.r ?? g)], n];
  }
  /** What a width's two sides are, for the animal: in a view of its back, the code's l is its right. */
  sideName(m, k) {
    const o = m.orientation || 'dorsal';
    if (o === 'dorsal') return k === 'l' ? 'the right side' : 'the left side';
    if (o === 'ventral') return k === 'l' ? 'the left side' : 'the right side';
    return k === 'l' ? 'side A' : 'side B';           // lying on its side: the two edges are its back and belly
  }
  /** Copy one side of a width (k) or of every width ('all') onto the other: marked as mirrored, so it can be told apart. */
  mirror(m, k) {
    const from = this.mirrorFrom, to = from === 'l' ? 'r' : 'l', w = structuredClone(m.widths); if (!w) return;
    let done = 0, none = 0;
    (k === 'all' ? w.stations : [w.stations[k]]).forEach(st => {
      if (!st || st.skipped) return;
      if (st[from] == null) { none++; return; }
      st[to] = st[from]; st.mirrored = to; done++;
    });
    if (!done) return toast(`${k === 'all' ? 'No width has' : 'The selected width hasn’t'} ${this.sideName(m, from)} placed, to copy.`);
    busy(null, async () => { await this.edit(m.id, { widths: w }); this.ann.renderSide(); this.v.draw();
      toast(`Copied ${this.sideName(m, from)} onto ${this.sideName(m, to)} of ${done} width${done > 1 ? 's' : ''}${none ? `; ${none} had nothing placed on ${this.sideName(m, from)}` : ''}. Marked as mirrored.`); });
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
    const m = this.get(this.sel); if (!m?.widths || this.stage !== 'widths' || m.pts.length < 2 || m.clip !== this.v.clip?.id || m.frame !== this.v.frame) return null;
    let best = null, bd = 7;
    m.widths.stations.forEach((st, k) => { const q = this.skipSpot(m, k, s), d = Math.hypot(q[0] - p[0], q[1] - p[1]) * s; if (d < bd) { bd = d; best = k; } });
    return best;
  }

  // ---------------------------------------------------------------- pointer
  /** Handles: every measurement's points on this frame (a click selects it); the selected one's landmarks, and its width
   *  ends while on widths. Points move only in their own stage: midline points on Midline, landmarks on Landmarks. */
  handles() {
    const out = [];
    for (const m of this.onFrame()) {
      if (m.kind === 'calibration' ? this.page !== 'cal' : this.page !== 'body') continue;
      m.pts.forEach((p, i) => out.push({ id: 'meas', m: m.id, i: 'p' + i, p }));
      const lms = Object.entries(m.landmarks || {});
      if (m.id !== this.sel) { lms.filter(([k]) => k === 'rostrum').forEach(([k, p]) => out.push({ id: 'meas', m: m.id, i: 'l:' + k, p })); continue; }
      for (const [k, p] of lms) out.push({ id: 'meas', m: m.id, i: 'l:' + k, p });
      if (this.stage === 'background') (m.background || []).forEach((p, i) => out.push({ id: 'meas', m: m.id, i: 'g:' + i, p }));
      if (this.stage === 'widths' && m.pts.length >= 2) (m.widths?.stations || []).forEach((st, k) => { if (st.skipped) return; const [, L, Rr] = this.ends(m, st); out.push({ id: 'meas', m: m.id, i: `w:${k}:l`, p: L }, { id: 'meas', m: m.id, i: `w:${k}:r`, p: Rr }); });
    }
    return out;
  }
  grab(hd) { const m = this.get(hd.m); return { id: 'meas', m: hd.m, i: hd.i, orig: structuredClone(this.raw(m)) }; }
  movable(m, i) {
    if (m.id !== this.sel) return false;
    if (m.kind === 'calibration') return true;
    return i.startsWith('w:') ? this.stage === 'widths' : i.startsWith('g:') ? this.stage === 'background' : i.startsWith('l:') ? this.stage === 'landmarks' : this.stage === 'line';
  }
  drag(g, p) {
    const m = this.get(g.m); if (!m || !this.movable(m, g.i)) return;
    if (g.i.startsWith('w:')) {               // a width's end: it slides along the width line only
      const [, idx, side] = g.i.split(':'), st = m.widths.stations[+idx], [c, n] = along(this.line(m), st.f);
      const d = (p[0] - c[0]) * n[0] + (p[1] - c[1]) * n[1];
      st[side] = Math.round(Math.max(0, side === 'l' ? d : -d) * 100) / 100; st.skipped = false; this.station = +idx;
      if (st.mirrored === side) st.mirrored = null;            // placed by hand now
    } else if (g.i.startsWith('g:')) {        // a background point
      const i = +g.i.slice(2); m.background = m.background.map((q, j) => j === i ? p : q); this.bg = i;
    } else if (g.i.startsWith('l:')) {        // a landmark; the midline follows one it runs through
      const id = g.i.slice(2), pts = this.withAnchor({ ...m, pts: g.orig.pts || [] }, id, g.orig.landmarks?.[id], p);
      m.landmarks = { ...m.landmarks, [id]: p }; if (pts) m.pts = pts;
    } else {                                  // a midline point; one at a landmark moves the landmark too
      const i = +g.i.slice(1), was = g.orig.pts[i];
      m.pts = m.pts.map((q, j) => j === i ? p : q);
      const id = Object.entries(g.orig.landmarks || {}).find(([k, q]) => this.through(g.orig).includes(k) && q[0] === was[0] && q[1] === was[1])?.[0];
      if (id) m.landmarks = { ...m.landmarks, [id]: p };
    }
    g.moved = true; this.v.draw();
  }
  release(g, p, moved) {
    const m = this.get(g.m); if (!m) return;
    if (this.sel !== m.id) return this.select(m.id);
    if (g.i.startsWith('w:')) this.station = +g.i.split(':')[1];
    if (g.i.startsWith('p') && this.stage === 'line') this.node = +g.i.slice(1);
    if (g.i.startsWith('g:')) this.bg = +g.i.slice(2);
    if (!moved || !g.moved) { this.ann.renderSide(); this.v.draw(); return; }
    const fields = g.i.startsWith('w:') ? ['widths'] : g.i.startsWith('g:') ? ['background'] : ['landmarks', 'pts'];
    const now = Object.fromEntries(fields.map(f => [f, m[f]])), back = Object.fromEntries(fields.map(f => [f, g.orig[f] ?? (f === 'pts' ? [] : null)]));
    busy(null, async () => {
      await this.ann.call(`flight/${this.fid}/measurements/${m.id}`, now, 'PATCH');
      this.ann.remember(() => this.ann.call(`flight/${this.fid}/measurements/${m.id}`, back, 'PATCH'));
    });
  }
  cursorMoved() { return !!this.tool?.pts.length; }

  // ---------------------------------------------------------------- drawing on the frame
  draw(g, v, S, text, show, recent) {
    const playing = this.v.playing, list = playing ? recent(this.list) : this.onFrame().map(m => [m, 0]);
    const small = (s, [x, y], color) => { g.font = '600 10px system-ui'; g.lineWidth = 3; g.strokeStyle = 'rgba(0,0,0,.85)'; g.strokeText(s, x, y); g.fillStyle = color; g.fillText(s, x, y); };
    const editing = id => !playing && id === this.sel && (this.A.page === 'measure' || this.A.page === 'camera');
    for (const [m, age] of list) {
      const key = `m:${m.id}`, sel = m.id === this.sel || key === this.ann.focus;
      if (this.tool?.mid === m.id) continue;          // being drawn again
      if (!editing(m.id) && !show('measurements', key)) continue;        // the one being worked on always shows
      const c = this.color(m), line = this.line(m).map(S), pts = m.pts.map(S), labels = editing(m.id) || show('labels', key);
      g.save(); g.globalAlpha = 1 - 0.7 * age / 0.6;
      if (line.length >= 2) for (const [cl, w] of [['rgba(0,0,0,.75)', sel ? 5.5 : 4], [c, sel ? 2.6 : 1.8]]) { g.strokeStyle = cl; g.lineWidth = w; g.beginPath(); line.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.stroke(); }
      if (m.kind === 'calibration') {            // a segment: a short tick across each end, no arrow
        const [a, b] = [pts[0], pts.at(-1)], L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, nx = -(b[1] - a[1]) / L * 7, ny = (b[0] - a[0]) / L * 7;
        for (const q of [a, b]) for (const [cl, w] of [['rgba(0,0,0,.75)', 4], [c, 2]]) { g.strokeStyle = cl; g.lineWidth = w; g.beginPath(); g.moveTo(q[0] - nx, q[1] - ny); g.lineTo(q[0] + nx, q[1] + ny); g.stroke(); }
        pts.forEach(q => drawGlyph(g, 'target', ...q, sel ? R : R - 1.5, c, { ring: sel }));
      } else if (m.type !== 'body_condition') {
        pts.forEach(q => drawGlyph(g, 'target', ...q, sel ? R : R - 1.5, c, { ring: sel }));
      } else {
        // the midline's points to drag, only while on Midline; elsewhere just the line
        if (m.id === this.sel && this.stage === 'line') m.pts.forEach((p, i) => { if (!this.isAnchor(m, p)) drawGlyph(g, 'circle', ...S(p), this.node === i ? 6 : 4.5, c, { ring: this.node === i }); });
        for (const [k, p] of Object.entries(m.landmarks || {})) {
          const q = S(p); drawGlyph(g, 'target', ...q, sel ? R : R - 2, LM_COLOR, { ring: sel && this.armLm === k });
          if (labels && m.id === this.sel && this.stage === 'landmarks') small(this.lmName(k).split(' (')[0], [q[0] + 9, q[1] - 8], LM_COLOR);
        }
        if (m.id === this.sel && this.stage === 'background') (m.background || []).forEach((p, i) => {     // background points, numbered
          const q = S(p), on = this.bg === i;
          g.save(); g.lineWidth = on ? 3 : 2; g.strokeStyle = 'rgba(0,0,0,.75)'; g.strokeRect(q[0] - 7, q[1] - 7, 14, 14); g.strokeStyle = BG_COLOR; g.lineWidth = on ? 2.2 : 1.5; g.strokeRect(q[0] - 6, q[1] - 6, 12, 12);
          g.beginPath(); g.moveTo(q[0] - 3, q[1]); g.lineTo(q[0] + 3, q[1]); g.moveTo(q[0], q[1] - 3); g.lineTo(q[0], q[1] + 3); g.stroke(); g.restore();
          small(String(i + 1), [q[0] + 9, q[1] - 7], BG_COLOR);
        });
        // the selected one's widths only while on widths, so they don't get in the way of the rest
        if (m.widths && line.length >= 2 && show('widths', key) && (m.id !== this.sel || this.stage === 'widths')) this.drawWidths(g, m, S, m.id === this.sel, labels, small);
      }
      if (labels) {
        const tip = pts[0] || (m.landmarks?.rostrum && S(m.landmarks.rostrum)), cal = m.kind === 'calibration';
        const val = cal && m.length_m != null ? ` ${fmt.dist(m.length_m)}${m.error_pct != null ? ` (${m.error_pct > 0 ? '+' : ''}${num(m.error_pct, 1)}%)` : ''}` : '';
        if (tip) text(`${this.who(m)} ${this.title(m)}${val}`.trim(), [tip[0] + 12, tip[1] - 12], c, key);
      }
      g.restore();
    }
    if (playing) return;
    // a calibration segment being drawn
    const t = this.tool;
    if (t && t.pts.length) {
      const c = '#ffffff', q = [...t.pts, ...(this.ann.hover ? [this.ann.hover] : [])].map(S);
      g.save(); g.strokeStyle = c; g.lineWidth = 2; g.beginPath(); q.forEach((a, i) => i ? g.lineTo(...a) : g.moveTo(...a)); g.stroke(); g.restore();
      t.pts.forEach(p => drawGlyph(g, 'target', ...S(p), R, c));
      const pose = this.v.pose, all = [...t.pts, ...(this.ann.hover ? [this.ann.hover] : [])];
      if (pose?.position && all.length >= 2) {
        const w = all.map(p => toSurface(pose, ...p));
        if (w.every(Boolean)) text(fmt.dist(Math.hypot(w[1].east - w[0].east, w[1].north - w[0].north)), [q.at(-1)[0] + 10, q.at(-1)[1] + 16], c);
      }
    }
  }
  /** Each width: a line across the midline between its ends, with the total, and each side's distance from the midline at its middle. */
  drawWidths(g, m, S, sel, labels, small) {
    const vals = m.widths_m || [], s = this.v.now().s;
    const gap = pathLength(this.line(m)) * s * (m.widths.step_pct || 5) / 100;       // on screen, between neighboring widths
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
      if (sel) for (const [q, has, k] of [[L, st.l != null, 'l'], [Rr, st.r != null, 'r']]) {
        drawGlyph(g, 'target', ...q, 4.5, has ? (st.mirrored === k ? '#b6a2ff' : '#fff') : 'rgba(255,255,255,.5)', { alpha: has ? 1 : 0.6, ring: on });
        if (on) small(this.sideName(m, k).replace(/^the /, ''), [q[0] + 8, q[1] + 12], '#fff');          // which side is which, for mirroring
      }
      // values only where there's room for them (zoom in to see them all), and always for the selected width
      if (labels && sel && w?.width_m != null && (on || (gap > 60 && Math.hypot(L[0] - Rr[0], L[1] - Rr[1]) > 70))) {
        small(fmt.dist(w.left_m), [(c[0] + L[0]) / 2 + 3, (c[1] + L[1]) / 2 - 3], '#fff');
        small(fmt.dist(w.right_m), [(c[0] + Rr[0]) / 2 + 3, (c[1] + Rr[1]) / 2 - 3], '#fff');
        small(`${num(w.pct, 0)}%  ${fmt.dist(w.width_m)}`, [L[0] + 7, L[1] - 6], '#ffe066');
      }
    });
  }

  /** Says whether paused frames come losslessly here (Settings › General). */
  frames() {
    const on = this.A.ui.lossless_measure !== false;
    return h('p', { class: 'muted small' }, on ? 'Paused frames here are lossless (PNG), at full resolution. ' : 'Paused frames here are JPEG (lossless is off). ',
      h('button', { class: 'link', onclick: () => this.A.goPage('general') }, 'Change in Settings'));
  }
  // ---------------------------------------------------------------- the Body Condition tab
  tab() {
    const m = this.get(this.sel), body = m && m.kind === 'animal' ? m : null;
    return [this.ann.whoNote(),
      body ? this.panel(body) : h('div', { class: 'box' }, h('b', {}, 'New measurement'), this.ann.animalPicker(),
        h('div', { class: 'row' }, h('span', { class: 'grow muted' }, 'Pause on a frame where the whole animal can be seen.'),
          h('button', { class: 'tool', onclick: () => this.newBody(), title: 'Start a body condition measurement of this animal on this frame' },
            glyphEl('target', 4.5, this.kind({ type: 'body_condition' }).color), h('kbd', {}, 'W'), 'New measurement'))),
      this.listing('body'), this.frames(),
      h('p', { class: 'muted' }, 'Click a measurement’s line or rostrum tip on the picture to select it. Esc steps back, Delete removes the selected measurement. Results are in Metrics once a measurement is complete. Width spacing and body condition settings are in ',
        h('button', { class: 'link', onclick: () => this.A.goPage('definitions') }, 'Settings › Annotations'), '.')];
  }
  // ---------------------------------------------------------------- the Calibration tab
  calTab() {
    const m = this.get(this.sel), t = this.tool, cal = this.calDef();
    return [
      h('div', { class: 'row' }, h('select', { 'aria-label': 'Calibration object', onchange: e => { this.calObj = e.target.value; this.ann.renderSide(); } },
        this.T.calibration.map(c => h('option', { value: c.id, selected: c.id === cal?.id }, `${c.name}${c.known_m != null ? ` (${fmt.dist(c.known_m)})` : ''}`))),
        h('button', { class: 'tool' + (t && !t.mid ? ' on' : ''), onclick: () => this.start('calibration') }, glyphEl('target', 4.5, '#ffffff'), h('kbd', {}, 'C'), 'Measure it')),
      calWarning(this.A),
      t ? this.drawing(t) : m?.kind === 'calibration' ? this.panel(m) : null,
      this.listing('cal'), this.frames(),
      h('details', { class: 'more' }, h('summary', {}, 'Details'), h('p', {}, 'Measure an object of known length (the calibration rod, the vessel’s beam) on frames that show it, ideally near the middle of the picture and looking straight down: the difference from its known length is shown. Click an end to select a measurement; drag the ends to move them.'))];
  }
  /** Every body condition measurement (of every animal), or every calibration measurement, in time order. Clicking one goes to
   *  its frame and shows it there; Edit opens it. */
  listing(which) {
    const cal = which === 'cal', mine = this.list.filter(x => cal ? x.kind === 'calibration' : x.kind === 'animal'), here = new Set(this.onFrame().map(x => x.id));
    const who = x => { const an = this.ann.animals.find(a => a.id === x.animal); return [h('b', {}, an?.label ?? '?'), an?.catalog ? h('span', { class: 'muted' }, ` ${an.catalog}`) : null]; };
    return [h('h3', {}, cal ? 'Calibration measurements' : 'Body condition measurements'),
      mine.length ? h('div', { class: 'tablewrap', 'data-keep': 'meas-list-' + which, style: 'max-height:320px' }, h('table', { class: 'marks' },
        h('tr', {}, [cal ? 'Object' : 'Animal', 'Time', ...(cal ? [] : ['Orientation']), cal ? 'Length' : 'Progress', ''].map(x => h('th', {}, x))),
        mine.map(x => h('tr', {
          class: (x.id === this.sel ? 'sel ' : '') + (here.has(x.id) ? 'cur ' : '') + (this.ann.focus === 'm:' + x.id ? 'picked' : ''), style: 'cursor:pointer', title: here.has(x.id) ? 'On this frame' : 'Go to its frame',
          onclick: () => this.ann.go({ meas: x }, false, false) },
          h('td', {}, cal ? [glyphEl('target', 4, this.color(x)), this.title(x)] : who(x)), h('td', { class: 'mono' }, fmt.time(x.utc, 0)), cal ? null : this.shapeCell(x), h('td', {}, this.value(x)),
          h('td', { class: 'acts' }, h('button', { title: 'Open it to change it', onclick: e => { e.stopPropagation(); this.ann.go({ meas: x }, false, false); this.select(x.id); } }, 'Edit'),
            h('button', { 'aria-label': 'Delete', title: 'Delete', onclick: e => { e.stopPropagation(); if (confirm('Delete this measurement?')) this.remove(x.id); } }, '×'))))))
        : h('p', { class: 'muted' }, 'None yet.')];
  }
  /** How a body condition measurement was seen, and what its length runs between. */
  shapeCell(x) {
    const o = this.K.orientations.find(d => d.id === (x.orientation || 'dorsal'))?.name || x.orientation, t = this.through(x);
    const full = this.view(x) === 'top' && t[0] === 'rostrum' && t.at(-1) === 'fluke_notch';
    return h('td', { title: full ? 'Widths along body length: body condition' : `${this.cross(x)}s; not body condition` }, o.replace(/ \(.*\)$/, ''),
      h('div', { class: 'muted' }, `${this.lmShort(t[0])}–${this.lmShort(t.at(-1))}`));
  }
  /** A calibration measurement's length and error; a body condition measurement's progress (its results are in Metrics). */
  value(m) {
    if (m.kind === 'calibration') return m.length_m == null ? (m.has_position ? '–' : 'no position')
      : h('span', { style: Math.abs(m.error_pct ?? 0) > CAL_LIMIT ? 'color:var(--alert)' : null }, `${fmt.dist(m.length_m)}${m.error_pct != null ? ` (${m.error_pct > 0 ? '+' : ''}${num(m.error_pct, 1)}%)` : ''}`);
    if (m.type !== 'body_condition') return m.length_m == null ? '–' : fmt.dist(m.length_m);
    if (m.complete) return 'complete';
    const p = this.progress(m);
    return h('span', { class: 'muted' }, `landmarks ${p.lm}, ${m.pts.length >= 2 ? `widths ${p.w}, graded ${p.g}` : 'no midline'}`);
  }
  progress(m) {
    const L = this.K.landmarks.length, lm = Object.keys(m.landmarks || {}).length + (m.skipped || []).length, W = m.widths?.stations || [];
    return { lm: `${lm}/${L}`, w: `${W.filter(s => s.skipped || (s.l != null && s.r != null)).length}/${W.length}`, g: `${Object.keys(m.grades || {}).length}/${this.K.grades.length}` };
  }
  drawing(t) {
    return h('div', { class: 'box on' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, `${t.mid ? 'Redrawing' : 'Measuring'}: ${this.calDef(t.cal)?.name}`),
      h('button', { onclick: () => { this.tool = null; this.ann.renderSide(); this.v.draw(); } }, 'Cancel')),
      h('p', { class: 'hint' }, `Click one end, then the other. ${t.pts.length ? 'Esc takes the first back.' : ''}`));
  }
  /** The selected measurement: a calibration's length and error; a body condition measurement's stages, without results. */
  panel(m) {
    const bc = m.type === 'body_condition';
    const kv = rows => h('table', { class: 'kv' }, rows.filter(Boolean).map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v))));
    const head = h('div', { class: 'row' }, h('b', { class: 'grow' }, `${this.who(m)} ${this.title(m)}`.trim(), h('span', { class: 'muted' }, ` · ${fmt.time(m.utc)} · frame ${m.frame}`)),
      m.kind === 'calibration' ? h('button', { onclick: () => this.redraw(m), title: 'Click the ends again' }, 'Redraw') : null,
      ...(bc ? (() => { const i = STAGES.findIndex(([x]) => x === this.stage);
        return [h('button', { disabled: i <= 0, title: 'The previous part', onclick: () => this.setStage(STAGES[i - 1][0]) }, '‹ Previous'),
          h('button', { class: 'primary', disabled: i >= STAGES.length - 1, title: 'The next part (Enter)', onclick: () => this.setStage(STAGES[i + 1][0]) }, 'Next ›')]; })()
        : [h('button', { onclick: () => this.remove(m.id) }, 'Delete'), h('button', { class: 'primary', onclick: () => this.done() }, 'Done')]));
    const foot = h('div', { class: 'row', style: 'margin-top:8px' }, h('span', { class: 'grow' }), h('button', { onclick: () => this.remove(m.id) }, 'Delete'), h('button', { class: 'primary', onclick: () => this.done() }, 'Done'));
    const note = h('input', { type: 'text', placeholder: 'Note', value: m.note || '', 'aria-label': 'Note', style: 'width:100%', onkeydown: e => { if (e.key === 'Enter') e.target.blur(); },
      onchange: e => busy(e.target, () => this.edit(m.id, { note: e.target.value })) });
    if (m.kind === 'calibration') return h('div', { class: 'box on' }, head, kv([['Length', m.length_m == null ? (m.has_position ? '–' : 'no camera position') : fmt.dist(m.length_m)],
      m.known_m != null ? ['Known', `${fmt.dist(m.known_m)}: ${m.error_pct > 0 ? '+' : ''}${num(m.error_pct, 2)}%`] : ['Known', 'not set (Settings › Annotations)'],
      m.kind === 'calibration' && m.above_water_m ? ['Measured at', `${fmt.dist(m.above_water_m)} above the water`] : null,
      ['Camera', m.camera?.altitude_m != null ? `${fmt.alt(m.camera.altitude_m)} up, pitch ${num(m.camera.pitch_deg, 1)}°` : '–']]), note);
    const orient = h('div', { class: 'field' }, h('span', {}, 'Orientation'), h('select', { 'aria-label': 'Orientation of this measurement',
      onchange: e => busy(e.target, async () => { this.orient = e.target.value; const got = await this.edit(m.id, { orientation: e.target.value });
        if (bc && !m.midline && this.through(got).join() !== this.through(m).join()) await this.again(got); this.ann.renderSide(); this.v.draw(); }) },
      this.K.orientations.map(o => h('option', { value: o.id, selected: o.id === (m.orientation || 'dorsal') }, o.name))));
    const t = bc ? this.through(m) : [], full = t[0] === 'rostrum' && t.at(-1) === 'fluke_notch' && this.view(m) === 'top';
    const what = bc ? h('p', { class: 'muted' }, full ? 'From the top: widths along body length, rostrum tip to fluke notch.'
      : `From the ${this.view(m)}: ${this.cross(m)}s along the length from the ${this.lmShort(t[0])} to the ${this.lmShort(t.at(-1))}. Exported with what it measured and averaged on its own, not as body length or body condition.`) : null;
    const animal = this.ann.animalPicker(m.animal, aid => busy(null, async () => { if (aid !== m.animal) { await this.edit(m.id, { animal: aid }); this.ann.renderSide(); } }));
    if (!bc) return h('div', { class: 'box on' }, head, animal, orient, note);
    const stages = h('div', { class: 'row' }, STAGES.map(([s, n], i) => h('button', { class: 'chipbtn' + (this.stage === s ? ' on' : ''), onclick: () => this.setStage(s) }, `${i + 1} ${n}`)));
    let body = [];
    if (this.stage === 'landmarks') {
      body = [h('p', { class: 'hint' }, this.armLm ? `Click the ${this.lmName(this.armLm).toLowerCase()}. X if it can’t be seen; keys 1–8 choose another.` : 'All landmarks placed or skipped. Enter makes the midline from them.'),
        h('table', { class: 'marks' }, h('tr', {}, ['Landmark', '', 'Midline', ''].map(x => h('th', {}, x))), this.K.landmarks.map(l => { const has = (m.landmarks || {})[l.id], sk = (m.skipped || []).includes(l.id);
          return h('tr', { class: this.armLm === l.id ? 'sel' : null }, h('td', {}, glyphEl('target', 4, LM_COLOR), h('kbd', {}, l.key), l.name), h('td', {}, has ? 'placed' : sk ? h('span', { class: 'tag fair', title: 'Skipped on purpose: it can’t be seen' }, 'skipped') : '–'),
            h('td', { style: 'text-align:center' }, this.K.midline_through.includes(l.id) ? h('input', { type: 'checkbox', checked: t.includes(l.id), 'aria-label': `Midline through the ${this.lmShort(l.id)}`,
              title: 'The midline runs through the ticked landmarks, from the first to the last', onchange: e => this.setThrough(m, l.id, e.target.checked) }) : null),
            h('td', { class: 'acts' }, h('button', { class: this.armLm === l.id ? 'on' : null, onclick: () => this.armLandmark(l.id) }, has ? 'Move' : 'Place'),
              !has && !sk ? h('button', { title: 'It can’t be seen: mark it skipped on purpose (X)', onclick: () => this.skipLandmark(m, l.id) }, 'Skip') : null,
              has || sk ? h('button', { 'aria-label': sk ? 'Undo skip' : 'Remove', title: sk ? 'Not skipped after all' : 'Remove', onclick: () => this.removeLandmark(m, l.id) }, '×') : null)); })),
        h('p', { class: 'muted' }, `The midline runs through the ticked landmarks: from the ${this.lmShort(t[0])} to the ${this.lmShort(t.at(-1))}${t.length > 2 ? `, through the ${t.slice(1, -1).map(x => this.lmShort(x)).join(' and ')}` : ''}. The first and last are needed.`)];
    } else if (this.stage === 'line') {
      const added = m.pts.filter(q => !this.isAnchor(m, q)).length;
      body = [h('p', { class: 'hint' }, `A smooth curve from the ${this.lmShort(t[0])} to the ${this.lmShort(t.at(-1))}${t.length > 2 ? `, through the ${t.slice(1, -1).map(x => this.lmShort(x)).join(' and ')}` : ''}. Where it doesn’t follow the middle of the ${this.view(m) === 'top' ? 'back' : 'body'}, click on the line to add a point there and drag it. Use as few as it takes: each point lets the line bend. Click a point, then X or Delete, to take it out. Enter goes on to the ${this.cross(m)}s.`),
        h('div', { class: 'row' }, h('span', { class: 'grow muted' }, `${added} point${added === 1 ? '' : 's'} added to the landmarks`),
          h('button', { disabled: this.node == null || this.isAnchor(m, m.pts[this.node] || []), title: 'Take out the point picked (X)', onclick: () => this.removeNode(m, this.node) }, 'Take out point')),
        h('div', { class: 'row' }, h('button', { title: 'Add a point every 10% of the length', onclick: () => this.everyTenth(m) }, 'A point every 10%'),
          h('button', { disabled: !added, title: 'Take out every added point', onclick: () => this.onlyLandmarks(m) }, 'Landmarks only'),
          h('button', { title: 'Make the midline again from the landmarks', onclick: () => this.rebuild(m) }, 'Make again'))];
    } else if (this.stage === 'widths') {
      const W = m.widths?.stations || [];
      body = [this.view(m) === 'side' ? h('p', { class: 'hint' }, 'From the side these are heights: drag each one’s ends to the back and the belly. They are exported as heights.') : null,
        h('p', { class: 'hint' }, `Drag each width’s ends to the edges of the body. A width not placed yet is shown dashed, at the width template’s width${this.T.width_template?.name ? ` (${this.T.width_template.name})` : ''}. Mirror copies one side onto the other where only one can be seen. To skip a width, click the small × beside it on the picture, Skip here, or select it and press X.`),
        h('div', { class: 'row' }, h('span', { class: 'grow muted' }, `Every ${m.widths?.step_pct ?? this.T.width_step_pct}% of the length.`),
          h('button', { title: 'Make the widths again at the spacing in Settings, none placed', onclick: e => { if (confirm('Take every width back to not placed?')) busy(e.target, () => this.edit(m.id, { widths: this.newWidths(m) })); } }, 'Reset')),
        h('div', { class: 'row' }, h('span', {}, 'Mirror'), h('select', { 'aria-label': 'Which side to copy', onchange: e => { this.mirrorFrom = e.target.value; this.v.draw(); } },
            ['l', 'r'].map(k => h('option', { value: k, selected: k === this.mirrorFrom }, `${this.sideName(m, k)} onto ${this.sideName(m, k === 'l' ? 'r' : 'l')}`))),
          h('button', { disabled: this.station == null, title: 'Copy that side of the selected width onto the other (M)', onclick: () => this.mirror(m, this.station) }, 'This width'),
          h('button', { title: 'Copy that side of every width onto the other (M with no width selected)', onclick: () => this.mirror(m, 'all') }, 'All widths')),
        h('div', { class: 'tablewrap', 'data-keep': 'widths', style: 'max-height:260px' }, h('table', { class: 'kv widths' }, h('tr', {}, ['At', '', ''].map(x => h('th', {}, x))),
          W.map((st, k) => h('tr', { class: this.station === k ? 'sel' : null, style: 'cursor:pointer', onclick: () => { this.station = k; this.v.draw(); this.ann.renderSide(); } },
            h('td', {}, `${num(st.f * 100, 1)}%`),
            h('td', {}, st.skipped ? h('span', { class: 'muted' }, 'skipped') : st.l != null && st.r != null ? `placed${st.mirrored ? `, ${this.sideName(m, st.mirrored).replace(/^the /, '')} mirrored` : ''}` : st.l != null || st.r != null ? `only ${this.sideName(m, st.l != null ? 'l' : 'r').replace(/^the /, '')} placed` : h('span', { class: 'muted' }, 'not placed')),
            h('td', {}, h('button', { onclick: e => { e.stopPropagation(); this.skipWidth(m, k); } }, st.skipped ? 'Use' : 'Skip'))))))];
    } else if (this.stage === 'background') {
      const b = m.background || [];
      body = [h('p', { class: 'hint' }, 'Points on water only, near the whale: what isn’t whale, for training a model to find its edges later. Drag any that are on something else (another whale, a bird, flotsam, the boat); glare and foam on the water count as water. Click on water to add one; click a point, then X or Delete, to take it out. Optional: Enter finishes.'),
        h('div', { class: 'row' }, h('span', { class: 'grow muted' }, `${b.length} point${b.length === 1 ? '' : 's'}`),
          h('button', { disabled: this.bg == null, title: 'Take out the point picked (X)', onclick: () => this.removeBackground(m, this.bg) }, 'Take out point')),
        h('div', { class: 'row' }, h('button', { title: `${BG_NEAR + BG_FAR} new points at random: ${BG_NEAR} near the whale, ${BG_FAR} farther`, onclick: () => this.placeBackground(m) }, 'New random points'),
          h('button', { disabled: !b.length, onclick: () => busy(null, async () => { this.bg = null; await this.edit(m.id, { background: [] }); this.ann.renderSide(); this.v.draw(); }) }, 'Take all out'))];
    } else if (this.stage === 'grades') {
      const g = m.grades || {};
      body = [h('p', { class: 'hint' }, 'Grade each: 1 good, 2 medium, 3 poor (keys 1 2 3 grade the one marked ▸). Open a grade to see what each level means. Enter goes on to Background (optional).'),
        h('div', { class: 'grades' }, this.K.grades.map((d, i) => h('div', { class: 'grade' + (i === this.gradeAt ? ' sel' : ''), onclick: () => { if (this.gradeAt !== i) { this.gradeAt = i; this.ann.renderSide(); } } },
          h('div', { class: 'row' }, h('span', { class: 'grow' }, i === this.gradeAt ? '▸ ' : '', h('b', {}, d.letter), ' ', d.name),
            [1, 2, 3].map(v => h('button', { class: 'chipbtn' + (g[d.id] === v ? ' on' : ''), title: d.levels[v - 1], onclick: e => { e.stopPropagation(); this.gradeAt = i; this.grade(m, d.id, v); } }, String(v)))),
          h('details', { 'data-keep': 'grade-' + d.id }, h('summary', {}, g[d.id] ? `${g[d.id]}: ${d.levels[g[d.id] - 1]}` : 'What 1, 2 and 3 mean'),
            h('ol', {}, d.levels.map(x => h('li', {}, x))))))),
        h('p', { class: 'muted' }, `${Object.keys(g).length} of ${this.K.grades.length} graded.`)];
    }
    return h('div', { class: 'box on' }, head, animal, orient, what, stages, ...body,
      h('p', { class: 'muted' }, m.complete ? 'Complete: its results are in Metrics.' : 'Its results are in Metrics once it has a midline and every grade.'), note, foot);
  }
}

/** How far p is from a polyline, in its pixels. */
function lineDistance(line, p) {
  let best = Infinity;
  for (let i = 0; i < line.length - 1; i++) {
    const a = line[i], b = line[i + 1], dx = b[0] - a[0], dy = b[1] - a[1], s2 = dx * dx + dy * dy;
    const t = s2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / s2)) : 0;
    best = Math.min(best, Math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1]));
  }
  return best;
}

/** Whether p is inside a polygon. */
function inside(poly, p) {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi) c = !c;
  }
  return c;
}
