// The whole flight along UTC. Each feed (clips, each animal's annotations, height, pitch, heading,
// speed) can be shown or hidden; the ones shown share the height. Click or drag to go there; click an
// annotation to go to it. Drag across a stretch to zoom to it; scroll to zoom (Shift+scroll moves along);
// double-click shows the whole flight again. Dragging along the time axis at the top scrubs. A clip being marked for
// export shows as a shaded stretch with a start and an end bar, each dragged to move it.
import { h, num, fmt, conv, unitOf } from './util.js';
import { drawGlyph } from './glyphs.js';

const bisect = (T, x) => { let a = 0, b = T.length; while (a < b) { const m = (a + b) >> 1; T[m] < x ? a = m + 1 : b = m; } return a; };

// conv: the kind of unit (alt, speed) the values are shown in; the series itself stays in SI
export const PLOTS = [
  { k: 'height', label: () => `Height (${unitOf('alt')})`, n: 1, conv: 'alt' },
  { k: 'pitch', label: () => 'Camera pitch (°)', n: 0, fixed: [-90, 0] },
  { k: 'heading', label: () => 'Camera heading (°)', n: 0, fixed: [0, 360], wrap: true },
  { k: 'speed', label: () => `Drone speed (${unitOf('speed')})`, n: 1, off: true, conv: 'speed' },
  { k: 'battery', label: () => 'Battery (%)', n: 0, off: true, fixed: [0, 100] },
];
const label = q => typeof q.label === 'function' ? q.label() : q.label;
const L = 128, R = 14, AXIS = 18;

export class Timeline {
  /** shown(id, byDefault) says whether a feed is shown. */
  constructor(el, onpick, shown, onmark) {
    this.c = h('canvas', { 'aria-label': 'Flight timeline' }); el.append(this.c);
    this.pick = onpick; this.shown = shown; this.onmark = onmark; this.hover = null; this.now = null; this.clips = []; this.s = null;
    this.marks = { lanes: [], marks: [] }; this.points = []; this.view = null; this.hits = []; this.hoverMark = null; this.scrub = false;
    this.cut = null; this.oncut = null;       // a clip being marked for export: {a, b} in UTC; oncut(cut) when a bar is dropped
    new ResizeObserver(() => this.draw()).observe(el);
    // Click: go there. Drag across: zoom to that stretch and go to its start. Drag along the time axis: scrub.
    this.c.addEventListener('pointermove', e => {
      this.hover = e.offsetX; this.hoverY = e.offsetY;
      const d = this.down;
      if (d?.cut) {                 // a clip's start or end bar, dragged
        const t = this.timeAt(Math.max(L, Math.min(this.w - R, e.offsetX))), c = this.cut;
        if (d.cut === 'a') c.a = Math.max(this.range[0], Math.min(t, c.b - 0.1)); else c.b = Math.min(this.range[1], Math.max(t, c.a + 0.1));
        this.pick(c[d.cut]); return this.draw();
      }
      if (d && !d.axis && Math.abs(e.offsetX - d.x) > 4) d.band = true;
      this.hoverMark = d ? null : this.hit(e.offsetX, e.offsetY);
      this.c.style.cursor = this.cutBar(e.offsetX) ? 'ew-resize' : this.hoverMark ? 'pointer' : e.offsetY < AXIS ? 'col-resize' : 'crosshair';
      this.draw(); if (d?.axis) this.go(e);
    });
    this.c.addEventListener('pointerleave', () => { if (!this.down) { this.hover = this.hoverMark = null; this.draw(); } });
    this.c.addEventListener('pointerdown', e => {
      if (e.button !== 0 || !this.range) return;
      const bar = this.cutBar(e.offsetX);
      if (bar) { this.down = { cut: bar }; this.c.setPointerCapture(e.pointerId); return; }
      const m = this.hit(e.offsetX, e.offsetY);
      if (m) { this.onmark?.(m.it); return; }
      this.down = { x: Math.max(L, Math.min(this.w - R, e.offsetX)), axis: e.offsetY < AXIS, band: false };
      this.c.setPointerCapture(e.pointerId);
      if (this.down.axis) this.go(e);
    });
    const up = e => {
      const d = this.down; this.down = null; if (!d) return;
      if (d.cut) { this.oncut?.({ ...this.cut }); return this.draw(); }
      if (d.band) {
        const a = this.timeAt(Math.min(d.x, e.offsetX)), b = this.timeAt(Math.max(d.x, Math.min(this.w - R, e.offsetX)));
        if (b - a > 0.5) { this.setView(a, b); this.pick(Math.max(a, this.range[0])); }
      } else if (!d.axis && e.type === 'pointerup') this.go(e);
      this.draw();
    };
    this.c.addEventListener('pointerup', up); this.c.addEventListener('pointercancel', up);
    this.c.addEventListener('dblclick', () => this.zoom(0));
    this.c.addEventListener('wheel', e => {
      if (!this.range) return;
      e.preventDefault();
      const [a, b] = this.span(), x = this.timeAt(Math.max(L, Math.min(this.w - R, e.offsetX)));
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        const d = (e.shiftKey ? e.deltaY || e.deltaX : e.deltaX) / (this.w - L - R) * (b - a);
        return this.setView(a + d, b + d);
      }
      const k = Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.0025));
      this.setView(x - (x - a) * k, x + (b - x) * k);
    }, { passive: false });
  }
  /** A clip being marked for export ({a, b} in UTC), or null. */
  setCut(c) { this.cut = c ? { a: c.a, b: c.b } : null; this.draw(); }
  /** 'a' or 'b' if x is on the clip's start or end bar. */
  cutBar(x) {
    if (!this.cut || !this.range || this.down) return null;
    const [t0, t1] = this.span(), X = t => L + (t - t0) / (t1 - t0) * (this.w - L - R);
    const da = Math.abs(x - X(this.cut.a)), db = Math.abs(x - X(this.cut.b));
    return Math.min(da, db) > 6 ? null : da <= db ? 'a' : 'b';
  }
  /** The part of the flight on screen. */
  span() { return this.view || this.range; }
  timeAt(x) { const [a, b] = this.span(); return a + (x - L) / (this.w - L - R) * (b - a); }
  setView(a, b) {
    const [r0, r1] = this.range, full = r1 - r0, w = Math.min(full, Math.max(2, b - a));
    if (w >= full - 1e-6) { this.view = null; return this.draw(); }
    a = Math.max(r0, Math.min(r1 - w, a));
    this.view = [a, a + w]; this.draw();
  }
  /** Zoom by k around the current moment (or the middle); 0 shows everything. */
  zoom(k) {
    if (!this.range) return;
    if (!k) { this.view = null; return this.draw(); }
    const [a, b] = this.span(), c = this.now != null && this.now >= a && this.now <= b ? this.now : (a + b) / 2;
    this.setView(c - (c - a) / k, c + (b - c) / k);
  }
  go(e) { if (this.range && e.offsetX >= L) this.pick(this.timeAt(Math.min(e.offsetX, this.w - R))); }
  /** The annotation mark under the pointer, if any. */
  hit(x, y) {
    let best = null, bd = 7;
    for (const q of this.hits) {
      const d = q.x1 != null ? (x >= q.x - 2 && x <= q.x1 + 2 && Math.abs(y - q.y) <= q.r + 2 ? 6.5 : Infinity) : Math.hypot(x - q.x, y - q.y);   // a glyph on a bar wins
      if (d < bd) { bd = d; best = q.m; }
    }
    return best;
  }
  set(series, clips, tz) {
    this.s = series; this.clips = clips.filter(c => c.utc0 != null); this.tz = tz;
    const a = this.clips.flatMap(c => [c.utc0, c.utc0 + c.duration]);
    if (series) a.push(series.utc[0], series.utc.at(-1));
    const old = this.range;
    this.range = a.length ? [Math.min(...a), Math.max(...a)] : null;
    if (!this.range || !old || old[0] !== this.range[0] || old[1] !== this.range[1]) this.view = null;
    this.draw();
  }
  /** The current moment. When zoomed in, the view pages along to keep it in sight. */
  at(utc) {
    this.now = utc;
    const w = this.view ? this.view[1] - this.view[0] : 0, slack = 0.01 * w + 0.1;      // a frame's time can sit just before the moment asked for
    if (this.view && utc != null && (utc < this.view[0] - slack || utc > this.view[1] + slack)) {
      this.setView(utc - 0.1 * w, utc + 0.9 * w);
    } else this.draw();
  }
  /** {lanes: [{id, label, rows: [{id, label, follows?, states?, thin?, marks: [{u0, u1 (span end; null while open; undefined if not a span), color, shape, bearing, label, it}]}]}]} */
  setMarks(m) { this.marks = m; this.draw(); }
  /** Feeds of points rather than a series: [{k, label, n, fixed?, wrap?, conv?, off?, pts: [{u, v, color, group}]}]. */
  setPoints(p) { this.points = p; this.draw(); }
  /** A point feed's value near a moment (within 1 s). */
  pointAt(q, t) { let best = null, bd = 1; for (const p of q.pts) { const d = Math.abs(p.u - t); if (d < bd) { bd = d; best = p; } } return best?.v ?? null; }
  /** Every feed there could be, for the show/hide menu. */
  feeds() {
    const lanes = this.marks.lanes.flatMap(a => a.title ? [{ id: 'animal:' + a.id, label: a.feed || a.title, off: a.off, group: a.group || 'Annotations' }]
      : [{ id: 'animal:' + a.id, label: 'Animal ' + a.label, group: 'Annotations' }, { id: 'animal-events:' + a.id, label: `Animal ${a.label}: behaviors and measurements`, group: 'Annotations' }]);
    const all = [{ id: 'clips', label: 'Clips', group: 'Video' }, ...lanes, ...PLOTS.map(p => ({ id: p.k, label: label(p), off: p.off, group: 'Flight log' })),
      ...this.points.map(p => ({ id: p.k, label: label(p), off: p.off, group: p.group || 'Follows' }))];
    const order = ['Video', 'Annotations', 'Follows', 'Flight log', 'Vessel'];
    return all.sort((a, b) => order.indexOf(a.group) - order.indexOf(b.group));        // stable: in order within each group
  }
  value(k, utc) {
    const t = this.s?.utc; if (!t || utc < t[0] || utc > t.at(-1)) return null;
    let a = 0, b = t.length - 1; while (b - a > 1) { const m = (a + b) >> 1; t[m] <= utc ? a = m : b = m; }
    return this.s[k]?.[utc - t[a] < t[b] - utc ? a : b] ?? null;
  }
  draw() {
    const r = this.c.getBoundingClientRect(), dpr = devicePixelRatio || 1, g = this.c.getContext('2d'), w = this.w = r.width, H = r.height;
    if (!w || !H) return;
    this.c.width = Math.round(w * dpr); this.c.height = Math.round(H * dpr); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.font = '11px system-ui'; g.textBaseline = 'middle';
    if (!this.range) { g.fillStyle = '#566573'; g.fillText('The timeline appears when a flight has a log or a clip with a known time.', 12, 20); return; }
    const [t0, t1] = this.span(), X = t => L + (t - t0) / (t1 - t0) * (w - L - R);
    this.hits = [];
    // an animal's lane has rows for its follows, its track of steps, its behaviors and its measurements; 'animal-events:' hides the last two
    const lanes = this.marks.lanes.filter(a => this.shown('animal:' + a.id, !a.off) && a.rows.length)
      .map(a => ({ ...a, rows: this.shown('animal-events:' + a.id, true) ? a.rows : a.rows.filter(r => r.id === 'follow' || r.id === 'track') }));
    const plots = [...(this.s ? PLOTS.filter(p => this.shown(p.k, !p.off) && this.s[p.k]?.some(v => v != null)) : []),
      ...this.points.filter(p => p.pts.length && this.shown(p.k, !p.off))];
    const clipsRow = this.shown('clips', true) ? 20 : 0;
    // Shown feeds share the height: rows of 13-24 px each, the plots take the rest (at least 34 px each).
    const rest = H - AXIS - clipsRow - 4, nRows = lanes.reduce((n, a) => n + a.rows.length, 0);
    const rowH = nRows ? Math.max(13, Math.min(24, plots.length ? (rest - 34 * plots.length) / nRows : rest / nRows, plots.length ? rest * 0.6 / nRows : 24)) : 0;
    const plotH = plots.length ? Math.max(20, (rest - rowH * nRows - 3 * lanes.length) / plots.length) : 0;
    // time axis
    const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600].find(s => (w - L - R) / ((t1 - t0) / s) > 80) || 7200;
    g.textAlign = 'center';
    for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) { g.strokeStyle = '#e8ecf0'; g.beginPath(); g.moveTo(X(t), AXIS - 4); g.lineTo(X(t), H); g.stroke(); g.fillStyle = '#566573'; g.fillText(fmt.time(t, step < 1 ? 1 : 0), X(t), 8); }
    g.textAlign = 'left'; g.fillStyle = '#566573'; g.fillText(this.view ? `${fmt.zoneShort()} (${num(t1 - t0, t1 - t0 < 10 ? 1 : 0)} s shown)` : fmt.zoneShort(), 8, 8);
    let y = AXIS;
    if (clipsRow) {
      g.fillStyle = '#566573'; g.fillText('Clips', 8, y + 8);
      for (const c of this.clips) {
        const x = Math.max(L, X(c.utc0)), ww = Math.min(w - R, X(c.utc0 + c.duration)) - x;
        if (ww <= 0) continue;
        g.fillStyle = c.current ? '#0b5f86' : '#9cbfd3'; g.fillRect(x, y, ww, 16);
        if (ww > 60) { g.fillStyle = c.current ? '#fff' : '#17202a'; g.save(); g.beginPath(); g.rect(x, y, ww, 16); g.clip(); g.fillText(c.name, x + 5, y + 8); g.restore(); }
      }
      y += clipsRow;
    }
    y += 4;
    // one lane per animal, a row per kind: the same glyphs and colors as on the video and map
    const cx = x => Math.max(L, Math.min(w - R, x)), gr = Math.max(3.2, Math.min(6.5, rowH * 0.3));
    for (const a of lanes) {
      const top = y;
      g.fillStyle = '#f3f6f8'; g.fillRect(L, top + 1, w - L - R, rowH * a.rows.length - 1);
      g.font = '600 11px system-ui'; g.fillStyle = '#17202a'; g.fillText(a.title || 'Animal ' + a.label, 8, top + Math.min(rowH, 14) / 2 + 1); g.font = '11px system-ui';
      a.rows.forEach((row, i) => {
        const y0 = top + i * rowH, mid = y0 + rowH / 2;
        if (i) { g.strokeStyle = '#e1e7ec'; g.beginPath(); g.moveTo(L, y0 + 0.5); g.lineTo(w - R, y0 + 0.5); g.stroke(); }
        g.fillStyle = '#566573'; g.textAlign = 'right'; if (rowH >= 13) g.fillText(row.label, L - 6, mid); g.textAlign = 'left';
        if (row.id === 'follow') {
          for (const s of row.states || []) {         // each step's state, filling the row inside the follow's outline
            const x0 = cx(X(s.u0)), x1 = cx(X(s.u1)); if (x1 <= x0) continue;
            g.globalAlpha = 0.8; g.fillStyle = s.color; g.fillRect(x0, y0 + 3, Math.max(1, x1 - x0), rowH - 6); g.globalAlpha = 1;
          }
          for (const b of row.follows || []) {        // follows: a dashed outline with its label, over the states
            const x0 = cx(X(b.u0)), x1 = cx(b.u1 == null ? X(Math.max(b.u0, this.now ?? b.u0, b.last ?? b.u0)) + 6 : X(b.u1)); if (x1 <= x0) continue;     // open: to now or its last step
            g.save(); g.setLineDash([4, 3]); g.strokeStyle = '#0b5f86'; g.strokeRect(x0 + 0.5, y0 + 2.5, x1 - x0 - 1, rowH - 5); g.restore();
            if (x1 - x0 > 24) { g.save(); g.lineWidth = 3; g.strokeStyle = 'rgba(255,255,255,.9)'; g.strokeText(b.label, x0 + 4, mid + 1); g.fillStyle = '#0b5f86'; g.fillText(b.label, x0 + 4, mid + 1); g.restore(); }
          }
        }
        let lastX = -Infinity;
        for (const m of row.marks) {
          const x = X(m.u0), on = m === this.hoverMark || m.selected;
          if (m.u1 !== undefined) {
            const x1 = m.u1 == null ? Math.min(w - R, x + 30) : X(m.u1), bh = Math.max(6, rowH * 0.5);
            if (x1 < L - 8 || x > w) continue;
            g.globalAlpha = m.u1 == null ? 0.45 : 0.85; g.fillStyle = m.color; g.fillRect(x, mid - bh / 2, Math.max(3, x1 - x), bh); g.globalAlpha = 1;
            g.strokeStyle = on ? '#17202a' : 'rgba(0,0,0,.55)'; g.lineWidth = on ? 2 : 1; g.strokeRect(x, mid - bh / 2, Math.max(3, x1 - x), bh); g.lineWidth = 1;
            this.hits.push({ x, x1: Math.max(x + 3, x1), y: mid, r: bh / 2, m });
          } else {
            if (x < L - 8 || x > w) continue;
            if (row.thin && !on && x - lastX < gr * 1.6) continue;      // zoomed out: as many as fit; zoom in for the rest
            lastX = x;
            drawGlyph(g, m.shape, x, mid, on ? gr * 1.35 : gr, m.color, { angle: (m.bearing ?? 0) * Math.PI / 180, ring: on });
            this.hits.push({ x, y: mid, m });
          }
        }
      });
      y += rowH * a.rows.length + 3;
    }
    // log plots
    plots.forEach(q => {
      const cv = q.conv ? a => conv(q.conv, a) : a => a, raw = q.pts ? q.pts.map(p => p.v) : this.s[q.k], v = raw.map(a => a == null ? null : cv(a)), pad = 5;
      const y0 = y, [lo, hi] = q.fixed || [Math.min(0, ...v.filter(a => a != null)), Math.max(1, ...v.filter(a => a != null))];
      const Y = a => y0 + plotH - pad - (Math.max(lo, Math.min(hi, a)) - lo) / (hi - lo) * (plotH - 2 * pad);
      g.strokeStyle = '#dfe4e9'; g.beginPath(); g.moveTo(L, y0); g.lineTo(w - R, y0); g.stroke();
      g.fillStyle = '#17202a'; g.fillText(label(q), 8, y0 + plotH / 2);
      g.textAlign = 'right'; g.fillStyle = '#566573';
      if (plotH > 34) { g.fillText(num(hi, 0), L - 4, y0 + pad + 4); g.fillText(num(lo, 0), L - 4, y0 + plotH - pad - 3); }
      g.textAlign = 'left';
      g.save(); g.beginPath(); g.rect(L, y0, w - L - R, plotH); g.clip();
      if (q.pts) {                // points: a dot each, joined when close in time and in the same group (an animal's bout)
        let prev = null, dotX = -Infinity;
        q.pts.forEach((p, j) => {
          const x = X(p.u), yy = Y(v[j]);
          const joined = prev && prev.group === p.group && p.u - prev.u <= 2.5 && !(q.wrap && Math.abs(p.v - prev.v) > 180);
          if (joined) { g.strokeStyle = p.color; g.globalAlpha = 0.5; g.beginPath(); g.moveTo(prev.x, prev.y); g.lineTo(x, yy); g.stroke(); g.globalAlpha = 1; }
          if (!joined || x - dotX >= 6) { g.fillStyle = p.color; g.beginPath(); g.arc(x, yy, 2.3, 0, 7); g.fill(); dotX = x; }      // dense points: a line, with dots apart
          prev = { ...p, x, y: yy };
        });
        g.restore(); y += plotH; return;
      }
      if (q.k === 'height' && this.s.lidar) { g.fillStyle = '#c2571a'; this.s.lidar.utc.forEach((t, j) => g.fillRect(X(t) - 1.5, Y(cv(this.s.lidar.height[j])) - 1.5, 3, 3)); }
      g.strokeStyle = '#0b5f86'; g.lineWidth = 1.4; g.beginPath(); let up = true;
      const T = this.s.utc, nn = T.length, lo0 = Math.max(0, bisect(T, t0) - 1), hi0 = Math.min(nn, bisect(T, t1) + 2), skip = Math.max(1, Math.floor((hi0 - lo0) / (w * 2)));
      for (let j = lo0; j < hi0; j += skip) {
        if (v[j] == null || (j > lo0 && (T[j] - T[j - skip] > 3 * skip || (q.wrap && Math.abs(v[j] - v[j - skip]) > 180)))) up = true;
        if (v[j] == null) continue;
        up ? g.moveTo(X(T[j]), Y(v[j])) : g.lineTo(X(T[j]), Y(v[j])); up = false;
      }
      g.stroke(); g.lineWidth = 1; g.restore();
      y += plotH;
    });
    if (this.down?.band && this.hover != null) {            // the stretch being chosen
      const a = this.down.x, b = Math.max(L, Math.min(w - R, this.hover));
      g.fillStyle = 'rgba(11,95,134,.15)'; g.fillRect(Math.min(a, b), AXIS, Math.abs(b - a), H - AXIS);
      g.strokeStyle = 'rgba(11,95,134,.7)'; g.strokeRect(Math.min(a, b) + 0.5, AXIS + 0.5, Math.abs(b - a), H - AXIS - 1);
    }
    if (this.cut) {                    // the clip being marked: shaded, with a bar and a flag at each end
      const xa = X(this.cut.a), xb = X(this.cut.b), x0 = Math.max(L, xa), x1 = Math.min(w - R, xb);
      if (x1 > x0) { g.fillStyle = 'rgba(30,132,73,.12)'; g.fillRect(x0, AXIS, x1 - x0, H - AXIS); }
      for (const [x, txt, left] of [[xa, 'Start', false], [xb, 'End', true]]) {
        if (x < L - 1 || x > w - R + 1) continue;
        g.strokeStyle = '#1e8449'; g.lineWidth = 2; g.beginPath(); g.moveTo(x, AXIS - 2); g.lineTo(x, H); g.stroke(); g.lineWidth = 1;
        g.font = '600 10px system-ui'; const tw = g.measureText(txt).width + 8, fx = left ? x - tw : x;
        g.fillStyle = '#1e8449'; g.fillRect(fx, AXIS, tw, 13); g.fillStyle = '#fff'; g.fillText(txt, fx + 4, AXIS + 7); g.font = '11px system-ui';
      }
    }
    if (this.now != null && this.now >= t0 && this.now <= t1) { const x = X(this.now); g.strokeStyle = '#b03a2e'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(x, AXIS - 4); g.lineTo(x, H); g.stroke(); g.lineWidth = 1; }
    if (this.hover != null && this.hover > L && this.hover < w - R) {
      const t = this.timeAt(this.hover), m = this.hoverMark;
      const val = q => { const a = q.pts ? this.pointAt(q, t) : this.value(q.k, t); return a == null ? '–' : num(q.conv ? conv(q.conv, a) : a, typeof q.n === 'function' ? q.n() : q.n); };
      const text = m ? `${m.label}   ${fmt.time(m.u0, 2)}${m.u1 ? ` to ${fmt.time(m.u1, 2)}` : ''}   (click to go there)`
        : fmt.time(t, 1) + plots.map(q => '   ' + label(q).split(' (')[0] + ' ' + val(q)).join('');
      g.strokeStyle = 'rgba(23,32,42,.4)'; g.beginPath(); g.moveTo(this.hover, AXIS); g.lineTo(this.hover, H); g.stroke();
      const tw = g.measureText(text).width + 14, x = Math.max(4, Math.min(this.hover + 8, w - tw - 4)), yy = m ? Math.max(AXIS, Math.min(H - 22, this.hoverY - 30)) : H - 24;
      g.fillStyle = 'rgba(23,32,42,.9)'; g.fillRect(x, yy, tw, 19); g.fillStyle = '#fff'; g.fillText(text, x + 7, yy + 10);
    }
  }
}
