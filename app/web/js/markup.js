// Annotate › Markup, in three steps: choose the tool (a point, a path, a polygon, the frame, or a clip), make the markup
// (place the point, draw the path or polygon, pick the frame, or set the clip's start and end), then describe it (its
// category and notes) and save it. Each markup is numbered in its flight (M1, M2…, never given again) and listed below.
// A path's length and a polygon's area are worked out on the water, as measurements are, but never count in Metrics.
// Flags and issues stay open until resolved. Markup can be added to a flight marked complete: it changes no result.
// Saving a frame or clip as a file goes through a markup, which keeps a record of each save (the Export tab's buttons
// come here with the frame or clip filled in).
import { h, api, busy, toast, num, fmt, conv, unitOf, toSurface, info, clock } from './util.js';
import { drawGlyph } from './glyphs.js';
import { saveFrame, exportClip, imageryNote, setCut, cutOfFlight, segments, markHere, clipBusy, stopClip, clipProgress } from './clipexport.js';

const R = 6, CLOSE_PX = 12;
export const SHAPES = [['point', 'Point', '1'], ['path', 'Path', '2'], ['polygon', 'Polygon', '3'], ['frame', 'Frame', '4'], ['clip', 'Clip', '5']];
const SHAPE_NAME = Object.fromEntries(SHAPES.map(([k, n]) => [k, n]));
const HOW = {
  point: 'Click the point.',
  path: n => `Click points along the path (${n} so far). Enter or double-click to finish; Backspace takes out the last.`,
  polygon: n => `Click its corners (${n} so far). Click the first again, press Enter or double-click to close it; Backspace takes out the last.`,
  frame: 'Step to the frame wanted (← → , .), then Use this frame (Enter).',
  clip: 'Set the start and end at the frames on screen (I and O), or drag the bars on the timeline, then Use this clip (Enter).',
};

/** An area in the units chosen for short distances, squared. */
export const area = a => a == null ? '–' : `${num(conv('dist', 1) ** 2 * a, a * conv('dist', 1) ** 2 < 10 ? 2 : 1)} ${unitOf('dist')}²`;
const fileName = p => String(p || '').split(/[\\/]/).pop();

export class Markups {
  constructor(ann) {
    this.ann = ann; this.A = ann.A; this.list = [];
    this.sel = null;              // the markup selected (its points can be dragged, and it is described in its box)
    this.draft = null;            // one being made: { step: 2 (making) or 3 (describing), shape, pts, start, end, category, other, text, animal, export, redraw }
    this.filter = { cat: '', open: false };
    this.others = new Set();      // names typed for Other, offered again
  }
  get v() { return this.A.viewer; }
  get fid() { return this.ann.fid; }
  get cats() { return this.ann.T.markup?.categories || []; }
  catOf(m) { const c = this.cats.find(x => x.id === m.category) || { id: m.category, name: m.category, color: '#ffffff', track: false }; return m.category === 'other' && m.other ? { ...c, name: m.other } : c; }
  take(r) {
    this.list = r.markups || [];
    if (this.sel && !this.get(this.sel)) this.sel = null;
    for (const m of this.list) if (m.other) this.others.add(m.other);
  }
  get(id) { return this.list.find(m => m.id === id) || null; }
  label(m) { return m.label || `M${m.n || '?'}`; }
  onFrame() { const v = this.v; return v.clip && v.frame != null ? this.list.filter(m => m.clip === v.clip.id && m.frame === v.frame && m.shape !== 'clip') : []; }
  /** Markups drawn on the other video filmed with this one (thermal, or RGB) at this moment, translated: [{m, pts}]. */
  translated() {
    const v = this.v, c = v.clip; if (!c || v.frame == null) return [];
    const half = c.media?.fps ? 0.5 * c.media.fps[1] / c.media.fps[0] : 0.02;
    const out = [];
    for (const m of this.list) for (const w of m.views || []) if (w.clip === c.id && Math.abs(w.media_s - v.t) <= half + 1e-4) out.push({ m, pts: w.pts });
    return out;
  }
  /** Which video a markup was drawn on, in a word, when the flight has thermal videos. */
  videoOf(m) { return m.sensor === 'thermal' ? 'thermal' : this.A.flight?.clips.some(c => c.thermal) ? 'RGB' : ''; }
  /** Clips that cover the moment on screen: named in the picture's corner. */
  spanning() {
    const u = this.v.pose?.utc; if (u == null) return [];
    return this.list.filter(m => m.end_utc != null && m.utc != null && m.utc <= u && u <= m.end_utc);
  }
  raw(m) { const r = {}; for (const k of ['id', 'n', 'shape', 'category', 'other', 'clip', 'frame', 'media_s', 'end', 'pts', 'text', 'animal', 'status', 'resolved_by', 'resolved_at', 'saves', 'annotator', 'created']) if (m[k] !== undefined) r[k] = m[k]; return r; }
  value(m) {
    if (m.shape === 'path') return m.length_m != null ? fmt.dist(m.length_m) : m.has_position ? '–' : 'no position';
    if (m.shape === 'polygon') return m.area_m2 != null ? area(m.area_m2) : m.has_position ? '–' : 'no position';
    if (m.shape === 'clip' && m.end_utc != null && m.utc != null) return `${num(m.end_utc - m.utc, 1)} s`;
    return '';
  }

  // ---------------------------------------------------------------- saving
  async create(raw) {
    const before = new Set(this.list.map(m => m.id));
    await this.ann.call(`flight/${this.fid}/markups`, raw);
    const m = this.list.find(x => !before.has(x.id));
    if (m) this.ann.remember(() => this.ann.call(`flight/${this.fid}/markups/${m.id}`, null, 'DELETE'));
    return m;
  }
  async edit(id, changes) {
    const old = this.get(id), back = {};
    for (const k of Object.keys(changes)) back[k] = structuredClone(old?.[k] ?? null);
    if ('status' in back && back.status == null) delete back.status;
    if ('category' in changes && !('other' in changes)) back.other = old?.other || '';
    await this.ann.call(`flight/${this.fid}/markups/${id}`, changes, 'PATCH');
    this.ann.remember(() => this.ann.call(`flight/${this.fid}/markups/${id}`, back, 'PATCH'));
    return this.get(id);
  }
  remove(id) {
    const m = this.get(id); if (!m) return;
    busy(null, async () => {
      await this.ann.call(`flight/${this.fid}/markups/${id}`, null, 'DELETE');
      this.ann.remember(() => this.ann.call(`flight/${this.fid}/markups`, this.raw(m)));
      if (this.sel === id) this.done();
    });
  }

  // ---------------------------------------------------------------- step 1: the tool
  start(shape) {
    if (this.ann.nameless()) return;
    if (this.draft?.shape === shape && this.draft.step === 2 && !this.draft.pts.length && !this.draft.redraw) return this.cancel();
    if (this.v.playing) this.v.pause();
    if (!this.v.clip) return toast('Open a clip first.');
    this.sel = null;
    this.draft = { step: 2, shape, pts: [], start: null, end: null, category: 'none', other: '', text: '', animal: null, export: null };
    if (shape === 'clip' && !cutOfFlight(this.A)) markHere(this.A, false);       // ten seconds from here, to adjust
    this.ann.renderSide(); this.v.draw();
  }
  /** From the Export tab's Save frame and Save clip: a Frame or Clip markup of what is on screen (or marked), to describe
   *  (its category isn't chosen yet) before it is saved and the file written. */
  fromExport(kind) {
    if (this.ann.nameless()) return;
    const A = this.A;
    if (this.v.playing) this.v.pause();
    if (!this.v.clip) return toast('Open a clip first.');
    let got;
    if (kind === 'frame') { got = this.ann.here(); if (!got) return toast('Pause on a frame first.'); got = { start: got }; }
    else { got = this.fromCut(); if (!got) return; }
    this.sel = null;
    this.draft = { step: 3, shape: kind, pts: [], ...got, end: got.end || null, category: null, other: '', text: '', animal: null, export: kind };
    A.goPage('markup');
  }
  cancel() {
    const d = this.draft; this.draft = null;
    if (d?.shape === 'clip' && !d.redraw) setCut(this.A, null);
    this.ann.renderSide(); this.v.draw();
  }

  // ---------------------------------------------------------------- step 2: making it
  /** A clip's start and end, from the stretch marked (A.cut): the moments in the clips where it starts and ends. */
  fromCut() {
    const A = this.A, cut = cutOfFlight(A), segs = cut && segments(A, cut);
    if (!segs?.length) { toast('There is no video between the start and the end.'); return null; }
    const clip = id => A.flight.clips.map(c => A.shownOf(c)).find(c => c.id === id) || A.flight.clips.flatMap(c => [c, c.thermal].filter(Boolean)).find(c => c.id === id);
    const at = (id, t) => { const c = clip(id), fps = c?.media.fps ? c.media.fps[0] / c.media.fps[1] : 30; return { clip: id, frame: Math.max(0, Math.round(t * fps)), media_s: Math.round(t * 1e6) / 1e6 }; };
    const a = segs[0], b = segs.at(-1);
    return { start: at(a.clip, a.a), end: at(b.clip, b.b), cut: { ...cut } };
  }
  cutMoved() { if (this.draft?.shape === 'clip' && this.draft.step === 2 && this.A.page === 'markup') this.ann.renderSide(); }
  click(p) {
    const d = this.draft;
    if (!d || d.step !== 2 || !['point', 'path', 'polygon'].includes(d.shape)) {
      if (d && d.step === 2) return;              // a frame or clip is chosen in the box, not on the picture
      if (d) return;
      const m = this.hit(p);
      if (m) return this.select(m.id);
      if (this.sel) { this.sel = null; this.ann.renderSide(); this.v.draw(); }
      return;
    }
    const s = this.v.now().s;
    if (d.shape === 'polygon' && d.pts.length >= 3 && Math.hypot(d.pts[0][0] - p[0], d.pts[0][1] - p[1]) * s < CLOSE_PX) return this.finish();
    d.pts.push([Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100]);
    if (d.shape === 'point') return this.finish();
    this.ann.renderSide(); this.v.draw();
  }
  /** Enter, a double click or the box's button: the markup is made; on to describing it (or, redrawing, saved). */
  finish() {
    const d = this.draft; if (!d || d.step !== 2) return;
    if (d.shape === 'frame') {
      const here = this.ann.here(); if (!here) return toast('Pause on a frame first.');
      d.start = here;
    } else if (d.shape === 'clip') {
      const got = this.fromCut(); if (!got) return;
      Object.assign(d, got);
    } else {
      // a double click puts two points where it ends: one is enough
      const pts = d.pts.filter((q, i) => !i || Math.hypot(q[0] - d.pts[i - 1][0], q[1] - d.pts[i - 1][1]) > 1.5);
      const need = { point: 1, path: 2, polygon: 3 }[d.shape];
      if (pts.length < need) return toast(d.shape === 'path' ? 'A path needs at least two points.' : 'A polygon needs at least three points.');
      const here = this.ann.here(); if (!here) return toast('Pause on a frame first.');
      d.pts = pts; d.start = here;
    }
    if (d.redraw) {
      const id = d.redraw; this.draft = null;
      const ch = d.shape === 'clip' ? { start: d.start, end: d.end } : d.shape === 'frame' ? { start: d.start } : { pts: d.pts };
      if (d.shape === 'clip') setCut(this.A, null);
      return busy(null, async () => { await this.edit(id, ch); this.select(id); });
    }
    d.step = 3;
    this.ann.renderSide(); this.v.draw();
    setTimeout(() => document.querySelector('#markup-describe .chipbtn.on, #markup-describe .chipbtn')?.focus(), 0);
  }
  /** Change an existing markup's points, frame or clip: back to step 2 with it. */
  redraw(m) {
    this.sel = null;
    this.draft = { step: 2, shape: m.shape, pts: [], redraw: m.id, label: this.label(m) };
    if (m.shape === 'clip' && m.end_utc != null) setCut(this.A, { a: m.utc, b: m.end_utc });
    this.ann.renderSide(); this.v.draw();
  }

  // ---------------------------------------------------------------- step 3: describing it, and saving it
  async save(file) {
    const d = this.draft; if (!d || d.step !== 3) return;
    if (!d.category) return toast('Choose its category first.');
    if (d.category === 'other' && !d.other.trim()) { document.getElementById('markup-other')?.focus(); return toast('Type what Other is.'); }
    const raw = { shape: d.shape, category: d.category, other: d.other, text: d.text, animal: d.animal || null, ...d.start, pts: d.pts, ...(d.end ? { end: d.end } : {}) };
    const m = await this.create(raw);
    this.draft = null;
    if (d.other) this.others.add(d.other.trim());
    if (d.shape === 'clip') setCut(this.A, null);
    if (!m) return;
    this.select(m.id);
    if (file) await this.saveFile(m);
  }
  /** Save the markup's frame (a point, path or polygon drawn on it) or clip as a file, and record it on the markup. */
  async saveFile(m) {
    const A = this.A;
    let got;
    if (m.shape === 'clip') {
      if (m.end_utc == null) return toast('This clip has no time: set its clock in Setup › Sync.');
      setCut(A, { a: m.utc, b: m.end_utc });
      this.ann.renderSide();
      try { got = await exportClip(A); } finally { setCut(A, null); }
    } else {
      this.ann.focus = 'k:' + m.id;
      await this.goTo(m);
      for (let i = 0; (this.v.waiting || this.v.frame !== m.frame || this.v.clip?.id !== m.clip) && i < 120; i++) await new Promise(ok => setTimeout(ok, 50));
      got = await saveFrame(A);
    }
    if (!got) { this.ann.renderSide(); return; }
    await this.ann.call(`flight/${this.fid}/markups/${m.id}/saves`, { kind: m.shape === 'clip' ? 'clip' : 'frame', ...got });
    this.select(m.id);
  }
  select(id) { this.sel = id; this.draft = null; this.ann.renderSide(); this.v.draw(); this.ann.markTable(); }
  done() { this.sel = null; this.ann.renderSide(); this.v.draw(); }
  key(e) {
    const k = e.key.toLowerCase(), d = this.draft;
    if (e.shiftKey && k !== 'enter') return false;
    const sh = SHAPES.find(([, , key]) => key === k);
    if (sh) { this.start(sh[0]); return true; }
    if (k === 'enter' && d?.step === 2) { this.finish(); return true; }
    if (k === 'enter' && d?.step === 3) { busy(null, () => this.save(!!d.export)); return true; }
    if (k === 'backspace' && d?.step === 2 && d.pts.length) { d.pts.pop(); this.ann.renderSide(); this.v.draw(); return true; }
    if (k === 'escape' && (d || this.sel)) { d ? this.cancel() : this.done(); return true; }
    if ((k === 'delete' || k === 'backspace') && this.sel && !d) { if (confirm(`Delete ${this.label(this.get(this.sel))}?`)) this.remove(this.sel); return true; }
    if (d?.step === 3) {         // the category of the one being described (a saved one's is changed in its box)
      const c = this.cats.find(x => x.key === k);
      if (c) { d.category = c.id; this.ann.renderSide(); if (c.id === 'other') setTimeout(() => document.getElementById('markup-other')?.focus(), 0); return true; }
    }
    return false;
  }

  // ---------------------------------------------------------------- the pointer, on markups already there
  hit(p) {
    const s = this.v.now().s, near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) * s;
    let best = null, bd = 9;
    for (const m of this.onFrame()) {
      const pts = m.pts || [];
      for (const q of pts) { const d = near(q, p); if (d < bd) { bd = d; best = m; } }
      const segs = m.shape === 'polygon' ? pts.map((q, i) => [q, pts[(i + 1) % pts.length]]) : pts.slice(1).map((q, i) => [pts[i], q]);
      for (const [a, b] of segs) { const d = segDist(p, a, b) * s; if (d < bd) { bd = d; best = m; } }
      if (m.shape === 'polygon' && pts.length >= 3 && inside(p, pts) && !best) best = m;
    }
    for (const { m, pts } of this.translated()) {         // drawn on the other video: selected here, changed there
      for (const q of pts) { const d = near(q, p); if (d < bd) { bd = d; best = m; } }
      const segs = m.shape === 'polygon' ? pts.map((q, i) => [q, pts[(i + 1) % pts.length]]) : pts.slice(1).map((q, i) => [pts[i], q]);
      for (const [a, b] of segs) { const d = segDist(p, a, b) * s; if (d < bd) { bd = d; best = m; } }
      if (m.shape === 'polygon' && pts.length >= 3 && inside(p, pts) && !best) best = m;
    }
    return best;
  }
  /** The selected markup's points, to drag. */
  handles() { const m = this.get(this.sel); return m && !this.draft && m.clip === this.v.clip?.id && m.frame === this.v.frame ? (m.pts || []).map((p, i) => ({ id: 'mk', m: m.id, i, p })) : []; }
  grab(hd) { const m = this.get(hd.m); return { id: 'mk', m: hd.m, i: hd.i, orig: structuredClone(m.pts) }; }
  drag(g, p) { const m = this.get(g.m); if (!m) return; m.pts = m.pts.map((q, j) => j === g.i ? p : q); g.moved = true; this.v.draw(); }
  release(g, p, moved) {
    const m = this.get(g.m); if (!m || !moved || !g.moved) return;
    const now = m.pts, back = g.orig;
    busy(null, async () => {
      await this.ann.call(`flight/${this.fid}/markups/${m.id}`, { pts: now }, 'PATCH');
      this.ann.remember(() => this.ann.call(`flight/${this.fid}/markups/${m.id}`, { pts: back }, 'PATCH'));
    });
  }
  cursorMoved() { return !!this.draft?.pts?.length && this.draft.step === 2; }
  drawing() { return this.draft?.step === 2 && ['path', 'polygon'].includes(this.draft.shape); }

  // ---------------------------------------------------------------- drawing on the frame
  draw(g, v, S, text, show) {
    const list = this.v.playing ? [] : this.onFrame();
    for (const m of list) {
      const key = 'k:' + m.id, sel = m.id === this.sel || key === this.ann.focus;
      if (!sel && !show('markup', key)) continue;
      if (this.draft?.redraw === m.id) continue;
      const c = this.catOf(m).color, pts = (m.pts || []).map(S);
      this.shape(g, m.shape, pts, c, sel);
      if (show('labels', key) || sel) {
        const at = pts.length ? pts.reduce((a, q) => q[1] < a[1] ? q : a, pts[0]) : [v.x + 16, v.y + 40];
        const val = this.value(m), words = [this.label(m), m.text.split('\n')[0].slice(0, 40) || (m.category !== 'none' ? this.catOf(m).name : ''), val].filter(Boolean).join(' · ');
        text(words, [at[0] + 10, at[1] - 10], c, key);
      }
    }
    // markups drawn on the other video filmed with this one, translated through the two cameras: dashed, and only to look at
    if (!this.v.playing && this.v.clip) {
      const [W, H] = this.v.size, from = this.v.clip.sensor === 'thermal' ? 'RGB' : 'thermal';
      g.save(); g.beginPath(); g.rect(v.x, v.y, W * v.s, H * v.s); g.clip();
      for (const { m, pts: raw } of this.translated()) {
        const key = 'k:' + m.id, sel = m.id === this.sel || key === this.ann.focus;
        if (!sel && !show('markup', key)) continue;
        const c = this.catOf(m).color, pts = raw.map(S);
        g.save(); g.globalAlpha = 0.85; this.shape(g, m.shape, pts, c, sel, false, true); g.restore();
        if (show('labels', key) || sel) {
          const at = pts.reduce((a, q) => q[1] < a[1] ? q : a, pts[0]);
          text([this.label(m), `from ${from}`, m.text.split('\n')[0].slice(0, 30)].filter(Boolean).join(' · '), [at[0] + 10, at[1] - 10], c);
        }
      }
      g.restore();
    }
    // clips that cover this moment, in the corner
    if (!this.v.playing) this.spanning().forEach((m, i) => { if (show('markup', 'k:' + m.id)) text(`${this.label(m)} ${this.catOf(m).name}${m.text ? `: ${m.text.slice(0, 40)}` : ''}`, [v.x + 12, v.y + v.s * this.v.size[1] - 40 - 18 * i], this.catOf(m).color); });
    // one being drawn (or described), with its length or area so far
    const d = this.draft;
    if (d && d.pts?.length && !this.v.playing && (d.step === 2 || (d.start?.clip === this.v.clip?.id && d.start?.frame === this.v.frame))) {
      const c = (d.category && this.cats.find(x => x.id === d.category)?.color) || '#fff', all = [...d.pts, ...(d.step === 2 && this.ann.hover ? [this.ann.hover] : [])];
      this.shape(g, d.shape, all.map(S), c, true, d.step === 2);
      const pose = this.v.pose;
      if (pose?.position && all.length >= 2) {
        const w = all.map(p => toSurface(pose, ...p));
        if (w.every(Boolean)) {
          const dd = (a, b) => Math.hypot(b.east - a.east, b.north - a.north);
          const val = d.shape === 'polygon' && w.length >= 3 ? area(ringArea(w)) : fmt.dist(w.slice(1).reduce((s, q, i) => s + dd(w[i], q), 0));
          const q = S(all.at(-1)); text(val, [q[0] + 10, q[1] + 16], c);
        }
      }
    }
  }
  shape(g, shape, pts, c, sel, drawing = false, dashed = false) {
    if (!pts.length) return;
    g.save();
    if (shape === 'polygon' && pts.length >= 3) {
      g.globalAlpha = drawing ? 0.12 : sel ? 0.22 : 0.15; g.fillStyle = c; g.beginPath(); pts.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.closePath(); g.fill(); g.globalAlpha = 1;
    }
    if (pts.length >= 2) {
      for (const [cl, w] of [['rgba(0,0,0,.75)', sel ? 5 : 4], [c, sel ? 2.4 : 1.7]]) {
        g.strokeStyle = cl; g.lineWidth = w; if (drawing || dashed) g.setLineDash(dashed ? [7, 4] : [6, 4]);
        g.beginPath(); pts.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); if (shape === 'polygon' && !drawing) g.closePath(); g.stroke(); g.setLineDash([]);
      }
    }
    if (shape === 'point') drawGlyph(g, 'circle', ...pts[0], sel ? R + 1 : R, c, { ring: sel || dashed });
    else if ((sel && !dashed) || drawing) pts.forEach(q => drawGlyph(g, 'circle', ...q, 3.5, c));
    g.restore();
  }

  // ---------------------------------------------------------------- the Markup tab
  tab() {
    const d = this.draft, m = this.get(this.sel), step = d ? d.step : 1;
    const head = (n, text, on) => h('h4', { class: 'mkstep' + (on ? ' on' : '') }, h('span', { class: 'mkn' }, String(n)), text);
    return [this.ann.whoNote(),
      h('div', { class: 'box' + (step === 1 && !m ? ' on' : '') }, head(1, 'Tool', step === 1),
        h('div', { class: 'row wrap', role: 'radiogroup', 'aria-label': 'Markup tool' }, SHAPES.map(([k, n, key]) => h('button', {
          class: 'tool' + (d?.shape === k ? ' on' : ''), role: 'radio', 'aria-checked': String(d?.shape === k), onclick: () => this.start(k),
          title: { point: 'A point on the frame', path: 'A line along something on the frame (a scar, gear): its length on the water', polygon: 'A region on the frame: its area on the water', frame: 'The whole frame', clip: 'A stretch of time, from one frame to another' }[k] },
          h('kbd', {}, key), n)))),
      d?.step === 2 ? this.making(d) : null,
      d?.step === 3 ? this.describing(d) : null,
      !d && m ? this.panel(m) : null,
      ...this.listing(),
      h('details', { class: 'more' }, h('summary', {}, 'Details'),
        h('p', {}, 'Markup is for anything worth noting that isn’t a follow or a body condition measurement: measurements of other things, regions, frames and clips worth showing, flags for someone else and issues with the data. Each is numbered in its flight (M1, M2…); a number is never given again.'),
        h('p', {}, 'A path’s length and a polygon’s area are worked out on the water through the camera’s height, lens and pointing, as measurements are; they are listed here and exported (markup.csv), but never count in Metrics. Markup can be added to a flight marked complete. Flags and issues stay open until resolved, and Mark complete lists those still open.'),
        h('p', {}, 'Saving a frame or clip as a file (here, or with the Export tab’s buttons) keeps a record on its markup: when, who, the file and the settings. It is listed with the markup, in Project › Summary and in markup.csv.'))];
  }
  making(d) {
    const A = this.A, how = HOW[d.shape], cut = d.shape === 'clip' ? cutOfFlight(A) : null, here = this.ann.here();
    const row = (label, t, end) => h('div', { class: 'row' }, h('span', { style: 'width:44px' }, label), h('b', { class: 'grow mono' }, t == null ? '–' : `${clock(t, 0, 2)} UTC`),
      h('button', { title: `${end ? 'End' : 'Start'} the clip at the frame on screen (${end ? 'O' : 'I'})`, onclick: () => markHere(A, end) }, h('kbd', {}, end ? 'O' : 'I'), `${end ? 'End' : 'Start'} here`),
      t != null ? h('button', { title: 'Go to it', onclick: () => A.goUTC?.(t + (end ? -0.001 : 0.0005)) }, 'Go') : null);
    return h('div', { class: 'box on', id: 'markup-making' },
      h('div', { class: 'row' }, h('h4', { class: 'mkstep on grow' }, h('span', { class: 'mkn' }, '2'), d.redraw ? `Redraw ${d.label}: ${SHAPE_NAME[d.shape].toLowerCase()}` : `Make the ${SHAPE_NAME[d.shape].toLowerCase()}`),
        h('button', { onclick: () => this.cancel() }, 'Cancel')),
      h('p', { class: 'note' }, typeof how === 'function' ? how(d.pts.length) : how),
      d.shape === 'frame' ? h('div', { class: 'row' }, h('span', { class: 'grow mono' }, here ? `${fmt.time(this.v.pose?.utc, 2)}` : 'Pause on a frame'),
        h('button', { class: 'primary', disabled: !here, onclick: () => this.finish() }, 'Use this frame')) : null,
      d.shape === 'clip' ? [row('Start', cut?.a, false), row('End', cut?.b, true),
        h('div', { class: 'row' }, h('span', { class: 'grow muted' }, cut ? `${num(cut.b - cut.a, 1)} s` : ''), h('button', { class: 'primary', disabled: !cut, onclick: () => this.finish() }, 'Use this clip'))] : null,
      ['path', 'polygon'].includes(d.shape) && d.pts.length ? h('div', { class: 'row' }, h('span', { class: 'grow' }), h('button', { class: 'primary', onclick: () => this.finish() }, 'Done drawing')) : null);
  }
  /** Category chips, the name typed for Other, and notes: for the one being described (d) or a saved one (m). */
  describeFields(cur, set) {
    const list = h('datalist', { id: 'markup-others' }, [...this.others].sort().map(x => h('option', { value: x })));
    return [
      h('div', { class: 'mkchips', role: 'radiogroup', 'aria-label': 'Category' }, this.cats.map(c => h('button', {
        class: 'chipbtn' + (c.id === cur.category ? ' on' : ''), role: 'radio', 'aria-checked': String(c.id === cur.category), style: `--c:${c.color}`,
        title: `${c.name}${c.key ? ` (${c.key.toUpperCase()})` : ''}${c.track ? ': stays open until resolved' : c.id === 'other' ? ': type what it is' : ''}`,
        onclick: () => set({ category: c.id }) }, c.key ? h('kbd', {}, c.key.toUpperCase()) : null, c.name))),
      cur.category === 'other' ? h('div', { class: 'field' }, h('span', {}, 'Other'), h('input', { type: 'text', id: 'markup-other', list: 'markup-others', value: cur.other || '', placeholder: 'What it is, such as Entanglement',
        'aria-label': 'What Other is', maxLength: 60, onchange: e => set({ other: e.target.value }), onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); } } }), list) : null,
      h('div', { class: 'field' },
        h('span', {}, 'Notes'), h('textarea', { rows: 2, id: 'markup-text', 'aria-label': 'Notes', placeholder: 'Optional', onchange: e => set({ text: e.target.value }) }, cur.text || ''),
        h('span', {}, 'Animal'), h('select', { 'aria-label': 'Animal', onchange: e => set({ animal: e.target.value || null }) },
          h('option', { value: '' }, 'None'), this.ann.animals.map(a => h('option', { value: a.id, selected: a.id === cur.animal }, `${a.label}${a.catalog ? ` (${a.catalog})` : ''}`))))];
  }
  describing(d) {
    const A = this.A, file = d.shape === 'clip' ? 'clip' : 'frame', when = d.start ? this.whenOf(d) : '';
    const set = ch => { Object.assign(d, ch); if ('category' in ch) { this.ann.renderSide(); if (ch.category === 'other') setTimeout(() => document.getElementById('markup-other')?.focus(), 0); } };
    const go = f => busy(null, () => this.save(f));
    const fileBtn = h('button', { class: d.export ? 'primary' : '', disabled: !d.category || clipBusy(), onclick: () => go(true) }, d.export ? `Save markup and ${file}…` : `Save, then save ${file}…`);
    return h('div', { class: 'box on', id: 'markup-describe' },
      h('div', { class: 'row' }, h('h4', { class: 'mkstep on grow' }, h('span', { class: 'mkn' }, '3'), `Describe the ${SHAPE_NAME[d.shape].toLowerCase()}`), h('span', { class: 'muted mono' }, when)),
      d.export ? h('p', { class: 'note' }, `Choose a category to save this ${file}. It is kept as a markup, with a record of where the ${file} was saved.`) : null,
      ...this.describeFields(d, set),
      h('p', { class: 'muted small' }, `Saving the ${file}: ${imageryNote(A, file)} `, h('button', { class: 'link', onclick: () => A.goPage('export') }, 'Change…')),
      h('div', { class: 'row' }, d.export ? [fileBtn, h('button', { disabled: !d.category, onclick: () => go(false) }, 'Save markup only')]
        : [h('button', { class: 'primary', disabled: !d.category, onclick: () => go(false) }, 'Save'), fileBtn],
        h('span', { class: 'grow' }), h('button', { onclick: () => this.cancel() }, 'Cancel')),
      h('p', { class: 'muted', id: 'clip-progress', 'aria-live': 'polite' }, clipProgress()));
  }
  whenOf(x) {
    const u = x.utc ?? (x.cut?.a ?? this.v.pose?.utc), e = x.end_utc ?? x.cut?.b;
    return u == null ? '' : e != null ? `${fmt.time(u, 1)}–${fmt.time(e, 1)}` : fmt.time(u, 2);
  }
  /** The selected markup: its category, notes, animal, status, what it measures, its saved files. */
  panel(m) {
    const c = this.catOf(m), file = m.shape === 'clip' ? 'clip' : 'frame';
    const set = ch => {
      if (ch.category === 'other' && !m.other) { m.category = 'other'; this.ann.renderSide(); return setTimeout(() => document.getElementById('markup-other')?.focus(), 0); }
      if ('other' in ch && !ch.other.trim()) return;
      busy(null, async () => { await this.edit(m.id, ch.other !== undefined ? { category: 'other', ...ch } : ch); if (ch.other) this.others.add(ch.other.trim()); });
    };
    return h('div', { class: 'box on', id: 'markup-panel' },
      h('div', { class: 'row' }, h('b', { class: 'grow' }, `${this.label(m)} · ${SHAPE_NAME[m.shape] || m.shape} · ${this.whenOf(m)}`), h('button', { onclick: () => this.done() }, 'Done')),
      ...this.describeFields(m, set),
      c.track ? h('div', { class: 'row' }, h('span', { class: 'grow' }, m.status === 'resolved' ? `Resolved${m.resolved_by ? ` by ${m.resolved_by}` : ''}` : h('b', { style: 'color:var(--alert)' }, 'Open')),
        h('button', { onclick: e => busy(e.target, () => this.edit(m.id, { status: m.status === 'resolved' ? 'open' : 'resolved' })) }, m.status === 'resolved' ? 'Reopen' : 'Mark resolved')) : null,
      m.shape === 'path' ? h('p', {}, `Length ${this.value(m)}${m.straight_m != null && m.pts.length > 2 ? ` along it, ${fmt.dist(m.straight_m)} end to end` : ''}`) : null,
      m.shape === 'polygon' ? h('p', {}, `Area ${this.value(m)}${m.perimeter_m != null ? `, perimeter ${fmt.dist(m.perimeter_m)}` : ''}`) : null,
      (m.warnings || []).filter(() => ['path', 'polygon', 'point'].includes(m.shape)).map(w => h('p', { class: 'note' }, w[0].toUpperCase() + w.slice(1) + '.')),
      (m.saves || []).length ? h('div', {}, h('b', {}, 'Saved as'), h('table', { class: 'kv saves' }, m.saves.map(x => h('tr', {},
        h('td', { class: 'mono nowrap' }, new Date(x.at * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })),
        h('td', { title: [x.path, ...(x.files || [])].join('\n') }, fileName(x.path), h('span', { class: 'muted' }, ` by ${x.by || '?'}`)))))) : null,
      ['point', 'path', 'polygon'].includes(m.shape) && m.views?.length && m.clip !== this.v.clip?.id
        ? h('div', { class: 'row note' }, h('span', { class: 'grow' }, `Drawn on the ${this.videoOf(m)} video; shown here translated (dashed). Change it there.`),
          h('button', { onclick: () => this.goTo(m) }, `Show the ${this.videoOf(m)} video`)) : null,
      h('p', { class: 'muted' }, `By ${m.annotator || '?'}${this.videoOf(m) && ['point', 'path', 'polygon'].includes(m.shape) ? `, on the ${this.videoOf(m)} video` : ''}. `, ['point', 'path', 'polygon'].includes(m.shape) && m.clip === this.v.clip?.id && m.frame === this.v.frame ? 'Drag its points to move them.' : ''),
      h('div', { class: 'row' },
        h('button', { onclick: () => { this.goTo(m); this.redraw(m); } }, m.shape === 'frame' ? 'Another frame' : m.shape === 'clip' ? 'Change start and end' : 'Redraw'),
        h('button', { disabled: clipBusy(), title: `Save this ${file} as a file (${imageryNote(this.A, file)}); the markup keeps a record`, onclick: e => busy(e.target, () => this.saveFile(m)) }, `Save ${file}…`),
        clipBusy() ? h('button', { onclick: () => stopClip() }, 'Stop') : null,
        h('span', { class: 'grow' }), h('button', { class: 'danger', onclick: () => { if (confirm(`Delete ${this.label(m)}?`)) this.remove(m.id); } }, 'Delete')),
      h('p', { class: 'muted', id: 'clip-progress', 'aria-live': 'polite' }, clipProgress()));
  }
  goTo(m) { this.ann.focus = 'k:' + m.id; return this.A.goClip(m.clip, m.media_s + 0.0002); }
  /** Go to a markup and pick it out (on the video and in the table), with whatever else is annotated there; not to change it. */
  look(m) {
    if (this.draft) this.cancel();
    if (this.sel && this.sel !== m.id) this.sel = null;
    this.goTo(m); this.ann.renderSide(); this.v.draw(); this.A.timeline?.setMarks(this.ann.events());
  }
  /** Every markup of the flight, in time order, filtered by category or open ones. */
  listing() {
    const F = this.filter, all = this.list, shown = all.filter(m => (!F.cat || m.category === F.cat) && (!F.open || m.status === 'open'));
    const open = all.filter(m => m.status === 'open').length, here = new Set(this.onFrame().map(m => m.id));
    return [h('div', { class: 'row', style: 'margin-top:12px' }, h('h3', { class: 'grow' }, `Markup (${all.length})${open ? `, ${open} open` : ''}`),
      h('select', { 'aria-label': 'Show category', onchange: e => { F.cat = e.target.value; this.ann.renderSide(); } }, h('option', { value: '' }, 'Every category'),
        this.cats.map(c => h('option', { value: c.id, selected: c.id === F.cat }, c.name))),
      h('label', { class: 'nowrap' }, h('input', { type: 'checkbox', checked: F.open, onchange: e => { F.open = e.target.checked; this.ann.renderSide(); } }), ' Open only')),
      shown.length ? h('div', { class: 'tablewrap', 'data-keep': 'markup-list', style: 'max-height:340px' }, h('table', { class: 'marks', id: 'markup-table' },
        h('tr', {}, ['ID', 'Tool', 'Category', 'Time', 'Notes', 'Size', '', ''].map(x => h('th', {}, x))),
        shown.map(m => { const c = this.catOf(m);
          return h('tr', { class: (m.id === this.sel ? 'sel ' : '') + (here.has(m.id) ? 'cur ' : '') + (this.ann.focus === 'k:' + m.id ? 'picked' : ''), style: 'cursor:pointer',
            title: `Go to it (Edit to change it). By ${m.annotator || '?'}${m.saves?.length ? `; saved as ${m.saves.map(x => fileName(x.path)).join(', ')}` : ''}`, onclick: () => this.look(m) },
            h('td', {}, h('b', {}, this.label(m))), h('td', { class: 'nowrap' }, SHAPE_NAME[m.shape] || m.shape,
              ['point', 'path', 'polygon'].includes(m.shape) && this.videoOf(m) ? h('span', { class: 'muted' }, ` · ${this.videoOf(m)}`) : null),
            h('td', { class: 'nowrap' }, h('span', { class: 'swatch', style: `background:${c.color}` }), ' ', c.name),
            h('td', { class: 'mono' }, fmt.time(m.utc, 0)),
            h('td', {}, m.text ? m.text.slice(0, 50) : ''),
            h('td', { class: 'nowrap' }, this.value(m), m.warnings?.length && ['path', 'polygon'].includes(m.shape) ? h('span', { style: 'color:var(--warn)', title: m.warnings.join('; ') }, ' !') : null),
            h('td', { class: 'nowrap' }, m.status === 'open' ? h('span', { class: 'tag fair' }, 'open') : m.status === 'resolved' ? h('span', { class: 'muted' }, 'resolved') : '',
              m.saves?.length ? h('span', { class: 'muted', title: `Saved ${m.saves.length} time${m.saves.length > 1 ? 's' : ''}` }, ` ⤓${m.saves.length > 1 ? m.saves.length : ''}`) : null),
            h('td', { class: 'acts' }, h('button', { title: `Change ${this.label(m)}`, 'aria-label': `Edit ${this.label(m)}`, onclick: e => { e.stopPropagation(); this.goTo(m); this.select(m.id); } }, 'Edit')));
        }))) : h('p', { class: 'muted' }, all.length ? 'None in this category.' : 'None yet.')];
  }
}

function segDist(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], L = dx * dx + dy * dy;
  const t = L ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L)) : 0;
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
function inside(p, pts) {
  let c = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi) c = !c;
  }
  return c;
}
function ringArea(w) {
  let s = 0; w.forEach((a, i) => { const b = w[(i + 1) % w.length]; s += a.east * b.north - b.east * a.north; });
  return Math.abs(s) / 2;
}

/** Project › Summary › Markup: every flight's markup together (frames and clips to show, flags still open…), filtered; a
 *  click opens the flight at that markup, selected. */
const pmFilter = { cat: '', open: false, q: '' };
export function projectMarkupSection(A) {
  const body = h('div', { id: 'project-markup' }, h('p', { class: 'muted' }, 'Looking at every flight…'));
  const F = pmFilter;
  api('project/markups').then(M => {
    const cats = Object.fromEntries(M.categories.map(c => [c.id, c])), q = F.q.trim().toLowerCase();
    const catName = m => m.category === 'other' && m.other ? m.other : (cats[m.category]?.name || m.category);
    const rows = M.markups.filter(m => !m.problem && (!F.cat || m.category === F.cat) && (!F.open || m.status === 'open')
      && (!q || `${m.ref} ${m.text} ${m.other} ${m.egno} ${m.animal} ${m.flight} ${m.annotator} ${(m.saves || []).map(x => x.path).join(' ')}`.toLowerCase().includes(q)));
    const bad = M.markups.filter(m => m.problem);
    body.replaceChildren(...[
      h('div', { class: 'row' },
        h('select', { 'aria-label': 'Markup category', onchange: e => { F.cat = e.target.value; A.side(); } }, h('option', { value: '' }, 'Every category'),
          M.categories.map(c => h('option', { value: c.id, selected: c.id === F.cat }, c.name))),
        h('label', { class: 'nowrap' }, h('input', { type: 'checkbox', checked: F.open, onchange: e => { F.open = e.target.checked; A.side(); } }), ' Open only'),
        h('input', { type: 'search', placeholder: 'ID, notes, EGNO, flight, file…', value: F.q, 'aria-label': 'Search markup', style: 'flex:1;min-width:8em',
          onchange: e => { F.q = e.target.value; A.side(); } })),
      h('p', { class: 'muted' }, `${rows.length} of ${M.markups.length - bad.length}.`),
      rows.length ? h('div', { class: 'scrollbox', 'data-keep': 'project-markup' }, h('table', { class: 'ann' },
        h('thead', {}, h('tr', {}, ['ID', 'Tool', 'Category', 'UTC', 'Notes', 'Animal', 'Size', 'Saved', ''].map(t => h('th', {}, t)))),
        h('tbody', {}, rows.map(m => { const c = cats[m.category] || { color: '#ccc' };
          return h('tr', { style: 'cursor:pointer', title: `${m.flight}, by ${m.annotator || '?'}: open the flight here${m.saves?.length ? `\nSaved as:\n${m.saves.map(x => x.path).join('\n')}` : ''}`,
            onclick: () => busy(null, async () => { await A.openFlightAt(m.flight_id, m.clip, m.media_s); A.ann.mk.sel = null; A.ann.mk.draft = null; A.ann.focus = 'k:' + m.id; A.goPage('markup'); }) },
            h('td', { class: 'nowrap' }, h('b', {}, m.ref)), h('td', {}, SHAPE_NAME[m.shape] || m.shape),
            h('td', { class: 'nowrap' }, h('span', { class: 'swatch', style: `background:${c.color}` }), ' ', catName(m)),
            h('td', { class: 'mono' }, fmt.time(m.utc, 0)), h('td', {}, m.text ? m.text.slice(0, 70) : ''),
            h('td', {}, m.animal ? `${m.animal}${m.egno ? ` (${m.egno})` : ''}` : '–'),
            h('td', {}, m.shape === 'path' ? (m.length_m != null ? fmt.dist(m.length_m) : '–') : m.shape === 'polygon' ? area(m.area_m2) : m.shape === 'clip' && m.end_utc != null ? `${num(m.end_utc - m.utc, 1)} s` : ''),
            h('td', {}, m.saves?.length ? fileName(m.saves.at(-1).path) + (m.saves.length > 1 ? ` (+${m.saves.length - 1})` : '') : ''),
            h('td', {}, m.status === 'open' ? h('span', { class: 'tag fair' }, 'open') : m.status === 'resolved' ? h('span', { class: 'muted' }, 'resolved') : ''));
        })))) : h('p', { class: 'muted' }, M.markups.length ? 'None match.' : 'No markup yet (Annotate › Markup).'),
      bad.length ? h('p', { class: 'note' }, `Couldn’t read the markup of ${bad.map(b => b.flight).join(', ')}.`) : null].filter(Boolean));
  }).catch(e => body.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)));
  return [h('h3', {}, 'Markup', info('Every flight’s markup in one list: measurements, regions, frames and clips worth showing, flags and issues still open, and where frames and clips were saved. Click one to open the flight at it. Each flight’s list is in Annotate › Markup; markup.csv (Export) has every point.')), body];
}
