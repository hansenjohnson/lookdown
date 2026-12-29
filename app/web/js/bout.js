// Bouts: stepping through the time one animal is in view, on a regular UTC grid, marking at each
// step its state (blowholes above or below water, or out of view), one position point and one
// heading line down the midline. Everything is saved as it's marked.
import { h, api, busy, toast, num, worldToPixel, fmt, unitOf } from './util.js';
import { drawGlyph, glyphEl } from './glyphs.js';

/** One color per animal, for plots and the map. */
export const ANIMAL_COLORS = ['#d4a017', '#e4572e', '#17a2b8', '#6a9f2e', '#8e44ad', '#2c7be5'];
export const STATES = { above: ['Above water', 'a', '#1f78b4'], below: ['Below water', 'z', '#9cc9e6'], out: ['Out of view', 'v', '#b8bec4'] };
const CONF = { good: ['Good', 'g', '#1e8449'], fair: ['Fair', 'y', '#b7950b'], poor: ['Poor', 'r', '#b03a2e'] };

export class Bouts {
  constructor(ann) {
    this.ann = ann; this.A = ann.A; this.list = []; this.rows = []; this.cfg = null; this.proposers = [];
    this.active = null; this.k = 0; this.draft = null; this.suggest = []; this.advance = true;
  }
  get v() { return this.A.viewer; }
  get fid() { return this.ann.fid; }
  bout(id = this.active) { return this.list.find(b => b.id === id) || null; }
  take(r) { this.list = r.bouts; this.rows = r.steps; this.cfg = r.settings; this.proposers = r.proposers || []; if (this.active && !this.bout()) this.stop(); }
  async load() {
    if (!this.fid) { this.list = []; this.rows = []; return; }
    try { this.take(await api(`flight/${this.fid}/bouts`)); } catch (e) { toast(e.message, true); }
  }
  row(k, bid = this.active) { return this.rows.find(r => r.bout === bid && r.k === k) || null; }
  utcOf(k, b = this.bout()) { return b?.grid0_utc == null ? null : b.grid0_utc + k * b.step_s; }
  /** How many steps a bout has: known once it has an end. */
  count(b) { return b?.end_utc == null || b.grid0_utc == null ? null : Math.max(0, Math.floor((b.end_utc - b.grid0_utc + 0.05) / b.step_s) + 1); }
  def(kind) { return kind === 'pos' ? this.ann.def('point', this.cfg?.position_part) : this.ann.def('line', this.cfg?.heading_line); }

  // ---------------------------------------------------------------- starting, stepping, stopping
  async start() {
    if (this.ann.nameless()) return;
    const here = this.ann.here();
    if (!here) { if (this.v.playing) await this.v.pause(); return toast('Pause on the frame where the animal comes into view.'); }
    const animal = await this.ann.animalId();
    const r = await api(`flight/${this.fid}/bouts`, { animal, start: here, step_s: this.A.ui.bout_step_s || 1 });
    this.take(r); this.told();
    const b = this.list.at(-1);
    toast(`Bout started for animal ${this.ann.label(animal)}. Mark the state, then click the ${this.def('pos')?.name.toLowerCase() || 'position'} and draw the heading line.`);
    this.open(b.id, 0);
  }
  open(id, k = null) {
    const b = this.bout(id); if (!b) return;
    if (b.animal !== this.ann.animal) { this.ann.animal = b.animal; }
    this.active = id; this.ann.tool = null; this.v.tool = true; this.ann.pending = null;
    const done = this.rows.filter(r => r.bout === id).map(r => r.k);
    this.go(k ?? (done.length ? Math.max(...done) + 1 : 0));
  }
  stop() { this.active = null; this.draft = null; this.suggest = []; this.v.tool = !!this.ann.tool; this.ann.renderSide(); this.v.draw(); this.A.annChanged?.(); }
  /** Go to step k: its own frame if it was marked, otherwise the frame showing its moment on the grid. */
  go(k) {
    const b = this.bout(); if (!b) return;
    const n = this.count(b);
    if (k < 0) return toast('That is the first step of the bout.');
    if (n != null && k >= n) { toast('That is the end of the bout.'); k = n - 1; }
    this.k = k;
    const r = this.row(k), prev = this.row(k - 1);
    this.draft = r ? { state: r.state, pos: r.pos_px, line: r.line_px, skipped: r.pos_skipped, confidence: r.confidence, note: r.note, saved: true }
      : { state: prev?.state || this.lastState || 'above', pos: null, line: null, skipped: null, confidence: null, note: '', saved: false };
    this.suggest = [];
    if (r) { r.clip === this.A.cid ? this.v.seek(r.media_s + 0.0002) : this.A.openClip(r.clip, r.media_s + 0.0002); }
    else { const u = this.utcOf(k); if (u != null) this.A.goUTC(u + 0.0005); }
    if (this.proposers.length) api(`flight/${this.fid}/bouts/${b.id}/propose?k=${k}`).then(s => { if (this.k === k && this.active === b.id) { this.suggest = s; this.v.draw(); } }).catch(() => {});
    this.ann.renderSide(); this.v.draw();
  }
  next() { if (this.draft && !this.draft.saved) return busy(null, async () => { await this.save(); this.go(this.k + 1); }); this.go(this.k + 1); }
  prev() { this.go(this.k - 1); }

  // ---------------------------------------------------------------- marking
  /** Save this step as it stands, at the frame on screen. */
  async save(extra = {}) {
    const b = this.bout(), here = this.ann.here();
    if (!b || !here) { if (this.v.playing) await this.v.pause(); return toast('Pause on a frame first.'); }
    if (this.ann.nameless()) return;
    const d = this.draft, old = this.row(this.k);
    const body = { ...here, state: d.state, pos: d.pos, line: d.line?.length === 2 ? d.line : null, pos_skipped: d.pos ? null : d.skipped,
      confidence: d.confidence, note: d.note, source: d.source || 'manual', ...extra };
    const k = this.k, bid = b.id;
    this.take(await api(`flight/${this.fid}/bouts/${bid}/steps/${k}`, body, 'PUT'));
    d.saved = true; this.lastState = d.state;
    this.ann.remember(async () => this.take(old ? await api(`flight/${this.fid}/bouts/${bid}/steps/${k}`, this.raw(old), 'PUT') : await api(`flight/${this.fid}/bouts/${bid}/steps/${k}`, null, 'DELETE')));
    this.told(); this.ann.changed(); this.A.annChanged?.(); this.ann.renderSide();
  }
  raw(r) { return { clip: r.clip, frame: r.frame, media_s: r.media_s, state: r.state, pos: r.pos_px, line: r.line_px, pos_skipped: r.pos_skipped, confidence: r.confidence, note: r.note, source: r.source, annotator: r.annotator }; }
  told() { this.A.sync?.send('ann', { fid: this.fid }); }
  // Each choice shows at once (panel and picture), then is saved.
  setState(s) { this.draft.state = s; this.lastState = s; if (s === 'out') { this.draft.pos = null; this.draft.line = null; } this.shown(); busy(null, async () => { await this.save(); if (s === 'out' && this.advance) this.go(this.k + 1); }); }
  skip() { const d = this.draft; d.pos = null; d.skipped = d.skipped || 'blowholes not visible'; this.shown(); busy(null, () => this.save()); }
  conf(c) { this.draft.confidence = this.draft.confidence === c ? null : c; this.shown(); busy(null, () => this.save()); }
  shown() { this.ann.renderSide(); this.v.draw(); }
  clear() {
    const old = this.row(this.k), bid = this.active, k = this.k; if (!old) { this.go(k); return; }
    busy(null, async () => {
      this.take(await api(`flight/${this.fid}/bouts/${bid}/steps/${k}`, null, 'DELETE'));
      this.ann.remember(async () => this.take(await api(`flight/${this.fid}/bouts/${bid}/steps/${k}`, this.raw(old), 'PUT')));
      this.told(); this.ann.changed(); this.A.annChanged?.(); this.go(k);
    });
  }
  async end() {
    const here = this.ann.here(); if (!here) return toast('Pause on the frame where the animal leaves view.');
    this.take(await api(`flight/${this.fid}/bouts/${this.active}`, { end: here }, 'PATCH')); this.told();
    toast('Bout ended here.'); this.ann.renderSide(); this.A.annChanged?.();
  }
  /** A click on the picture: the position first, then the heading line's back end, then its front end. */
  click(p) {
    const d = this.draft; if (!d) return;
    if (!this.ann.here()) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    if (d.state === 'out') return toast('This step is out of view. Press A or Z first.');
    if (!d.pos && !d.skipped) { d.pos = p; d.source = 'manual'; this.v.draw(); return busy(null, () => this.save()); }
    if (!d.line) { d.line = [p]; return this.v.draw(); }
    if (d.line.length === 1) { d.line = [d.line[0], p]; return busy(null, async () => { await this.save(); if (this.advance) this.go(this.k + 1); }); }
    toast('This step is done. Enter goes to the next step; Delete clears it. Drag a mark to move it.');
  }
  /** Enter: take a suggestion if there is one and nothing is marked, then go on. */
  accept() {
    const s = this.suggest[0], d = this.draft;
    if (s && !d.pos && !d.line) {
      Object.assign(d, { pos: s.pos, line: s.line, state: s.state || d.state, source: 'accepted:' + s.method });
      return busy(null, async () => { await this.save(); this.go(this.k + 1); });
    }
    this.next();
  }
  key(e) {
    if (!this.active || !this.draft) return false;
    const k = e.key.toLowerCase();
    if (e.metaKey || e.ctrlKey || e.altKey) return false;
    const st = Object.entries(STATES).find(([, x]) => x[1] === k), cf = Object.entries(CONF).find(([, x]) => x[1] === k);
    if (st) { this.setState(st[0]); return true; }
    if (cf) { this.conf(cf[0]); return true; }
    if (k === 'x') { this.skip(); return true; }
    if (k === 'n') { setTimeout(() => document.getElementById('step-note')?.focus(), 30); return true; }
    if (k === 'enter') { this.accept(); return true; }
    if (k === 'backspace' && !this.ann.sel) { this.prev(); return true; }
    if (k === 'delete' && !this.ann.sel) { this.clear(); return true; }
    if (k === 'escape' && this.draft.line?.length === 1) { this.draft.line = null; this.v.draw(); return true; }
    return false;
  }
  /** Handles for dragging this step's marks. */
  handles() {
    const d = this.draft; if (!d) return [];
    const out = [];
    if (d.pos) out.push({ id: 'step', i: 'pos', p: d.pos });
    (d.line || []).forEach((p, i) => out.push({ id: 'step', i, p }));
    return out;
  }
  drag(i, p) { const d = this.draft; if (i === 'pos') d.pos = p; else d.line = d.line.map((q, j) => j === i ? p : q); this.v.draw(); }
  dropped() { busy(null, () => this.save()); }

  // ---------------------------------------------------------------- drawing on the frame
  draw(g, v, S, text) {
    const pose = this.v.pose, here = this.v.clip, posC = this.def('pos')?.color || '#4dd26b', lineC = this.def('line')?.color || '#ffd54d';
    // steps of every bout on this frame (other animals faint), and the step before this one, carried into this frame
    const now = pose?.utc;
    for (const r of this.rows) {
      const mine = this.active && r.bout === this.active;
      if (mine && r.k === this.k) continue;
      const onFrame = r.clip === here?.id && r.frame === this.v.frame;
      const prev = mine && r.k === this.k - 1;
      if (!onFrame && !(prev && pose?.position) && !(now != null && r.utc != null && Math.abs(r.utc - now) < 0.5 * (this.bout(r.bout)?.step_s || 1) && pose?.position)) continue;
      const P = onFrame ? q => q && S(q) : null, W = (ll) => { if (!ll || !pose?.position) return null; const q = worldToPixel(pose, ll.lat, ll.lon); return q && S(q); };
      const a = onFrame ? P(r.pos_px) : W(r.lat != null ? { lat: r.lat, lon: r.lon } : null);
      const ln = onFrame ? (r.line_px || []).map(P) : (r.line_locs || []).map(W);
      g.save(); g.globalAlpha = prev ? 0.55 : 0.4; g.setLineDash(prev ? [5, 4] : []);
      if (ln.length === 2 && ln[0] && ln[1]) { g.strokeStyle = lineC; g.lineWidth = 2; g.beginPath(); g.moveTo(...ln[0]); g.lineTo(...ln[1]); g.stroke(); drawGlyph(g, 'arrow', ...ln[1], 5, lineC, { angle: Math.atan2(ln[1][0] - ln[0][0], -(ln[1][1] - ln[0][1])) }); }
      if (a) drawGlyph(g, 'circle', ...a, 4, posC);
      g.restore();
      if (a && !mine) text(this.ann.label(r.animal_id), [a[0] + 8, a[1] - 6], '#fff');
      else if (a && prev) text('last step', [a[0] + 8, a[1] - 6], posC);
    }
    if (!this.active || !this.draft) return;
    const d = this.draft;
    for (const s of this.suggest) {         // a proposer's guess: hollow, until accepted
      g.save(); g.globalAlpha = 0.9; g.setLineDash([3, 3]);
      if (s.pos) { const q = S(s.pos); g.strokeStyle = posC; g.lineWidth = 2; g.beginPath(); g.arc(...q, 7, 0, 7); g.stroke(); }
      if (s.line) { const [a, b] = s.line.map(S); g.strokeStyle = lineC; g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); }
      g.restore();
    }
    if (d.line?.length) {
      const pts = d.line.map(S), end = pts.length === 2 ? pts[1] : this.ann.hover && S(this.ann.hover);
      if (end) {
        for (const [c, w] of [['rgba(0,0,0,.75)', 4.5], [lineC, 2.2]]) { g.strokeStyle = c; g.lineWidth = w; g.setLineDash(pts.length === 2 ? [] : [6, 5]); g.beginPath(); g.moveTo(...pts[0]); g.lineTo(...end); g.stroke(); }
        g.setLineDash([]);
        drawGlyph(g, 'arrow', ...end, 7, lineC, { angle: Math.atan2(end[0] - pts[0][0], -(end[1] - pts[0][1])) });
      }
      drawGlyph(g, 'circle', ...pts[0], 3.5, lineC);
    }
    if (d.pos) { const q = S(d.pos); drawGlyph(g, 'circle', ...q, 6, posC, { ring: true }); text(`${this.ann.label(this.bout()?.animal)} step ${this.k + 1}`, [q[0] + 11, q[1] - 9], posC); }
    // what this step is, in the corner
    const [name, , color] = STATES[d.state];
    const label = `Step ${this.k + 1}: ${name}${d.skipped && !d.pos ? ' · position skipped' : ''}${d.confidence ? ' · ' + d.confidence : ''}`;
    g.font = '600 13px system-ui'; const w = g.measureText(label).width + 24, x = v.x + v.s * this.v.size[0] - w - 10, y = v.y + 10;
    g.fillStyle = 'rgba(17,24,31,.8)'; g.fillRect(x, y, w, 24); g.fillStyle = color; g.fillRect(x, y, 6, 24); g.fillStyle = '#fff'; g.fillText(label, x + 14, y + 16);
  }
  /** Where this step is on the grid, and how far the frame on screen is from it. Refreshed as frames land. */
  when() {
    const b = this.bout(), u = this.utcOf(this.k); if (!b || u == null) return '';
    const now = this.v.clip ? this.A.utc0(this.v.clip) : null, off = now == null ? null : now + this.v.t - u;
    return `${fmt.time(u)} ${fmt.zoneShort()} on the grid${off != null && Math.abs(off) > 0.02 ? `, this frame ${off > 0 ? '+' : ''}${off.toFixed(2)} s` : ''}. Every ${b.step_s} s. Frame steps (, .) are fine: the step is saved at the frame on screen.`;
  }
  tick() { const el = document.getElementById('bout-when'); if (el) el.textContent = this.when(); }
  hint() {
    const d = this.draft; if (!d) return '';
    if (d.state === 'out') return 'Out of view: Enter goes on.';
    if (!d.pos && !d.skipped) return `Click the ${this.def('pos')?.name.toLowerCase() || 'position'} (X if it can’t be seen).`;
    if (!d.line || d.line.length < 2) return d.line?.length === 1 ? 'Click the front end of the midline.' : 'Click the back end of the longest straight midline you can see.';
    return 'Done. Enter goes to the next step.';
  }

  // ---------------------------------------------------------------- the panel in the Annotate tab
  panel() {
    const A = this.A, an = this.ann.animal, b = this.bout();
    if (!b) {
      const mine = this.list.filter(x => x.animal === an);
      return h('div', { class: 'box bout' },
        h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Bouts'),
          h('select', { 'aria-label': 'Step size', title: 'Time between steps', onchange: e => { A.ui.bout_step_s = +e.target.value; A.saveUI(); } },
            [0.5, 1, 2, 5].map(s => h('option', { value: String(s), selected: s === (A.ui.bout_step_s || 1) }, `every ${s} s`))),
          h('button', { class: 'primary', onclick: e => busy(e.target, () => this.start()) }, 'Start bout here')),
        h('p', { class: 'muted' }, 'A bout is while this animal is in view. Start it on the frame where it comes into view; the program then steps through it.'),
        mine.length ? h('table', { class: 'bouts' }, mine.map(x => { const n = this.rows.filter(r => r.bout === x.id).length;
          return h('tr', {}, h('td', { class: 'mono' }, `${fmt.time(x.start_utc)}–${x.end_utc == null ? 'open' : fmt.time(x.end_utc)}`), h('td', { class: 'muted' }, `${n} step${n === 1 ? '' : 's'}, every ${x.step_s} s`),
            h('td', {}, h('button', { onclick: () => this.open(x.id) }, 'Continue'), h('button', { 'aria-label': 'Delete bout', title: 'Delete this bout and its steps', onclick: e => { if (confirm(`Delete this bout and its ${n} steps? Events stay.`)) busy(e.target, async () => { this.take(await api(`flight/${this.fid}/bouts/${x.id}`, null, 'DELETE')); this.told(); this.ann.changed(true); }); } }, '×'))); })) : null);
    }
    const d = this.draft || {}, n = this.count(b), r = this.row(this.k);
    const btn = (label, key, on, f, color) => h('button', { class: 'chipbtn' + (on ? ' on' : ''), style: color ? `--c:${color}` : null, onclick: f, title: `Key ${key.toUpperCase()}` }, h('kbd', {}, key.toUpperCase()), label);
    return h('div', { class: 'box bout on' },
      h('div', { class: 'row' }, h('b', { class: 'grow' }, `Bout: animal ${this.ann.label(b.animal)} · step ${this.k + 1}${n ? ` of ${n}` : ''}`),
        h('button', { title: 'Back one step (Backspace)', onclick: () => this.prev() }, '◀'), h('button', { class: 'primary', title: 'Next step (Enter)', onclick: () => this.accept() }, 'Next ▶')),
      h('p', { class: 'muted', id: 'bout-when' }, this.when()),
      h('div', { class: 'row' }, Object.entries(STATES).map(([s, [name, key, c]]) => btn(name, key, d.state === s, () => this.setState(s), c))),
      h('p', { class: 'hint' }, this.hint()),
      h('div', { class: 'row' }, h('span', {}, 'Position:'), h('b', {}, d.pos ? 'marked' : d.skipped ? 'skipped' : '–'),
        h('span', {}, ' Heading:'), h('b', {}, r?.heading != null && d.line?.length === 2 ? `${num(r.heading, 0)}°, line ${fmt.dist(r.heading_len_m, 1)}` : d.line?.length === 2 ? 'marked' : '–'),
        h('span', { class: 'grow' }), h('button', { title: 'The position can’t be seen at this step (X)', onclick: () => this.skip() }, h('kbd', {}, 'X'), 'Skip position')),
      h('div', { class: 'row' }, h('span', {}, 'Confidence:'), Object.entries(CONF).map(([c, [name, key, col]]) => btn(name, key, d.confidence === c, () => this.conf(c), col))),
      h('input', { type: 'text', id: 'step-note', placeholder: 'Note for this step (N)', value: d.note || '', 'aria-label': 'Note for this step',
        onkeydown: e => { if (e.key === 'Enter') e.target.blur(); }, onchange: e => { this.draft.note = e.target.value; busy(null, () => this.save()); } }),
      r?.flags?.length ? h('p', { class: 'note' }, 'Flagged: ' + r.flags.join(', ')) : null,
      h('div', { class: 'row', style: 'margin-top:6px' },
        h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: this.advance, onchange: e => { this.advance = e.target.checked; } }), 'Go on after the heading line'),
        h('span', { class: 'grow' }), h('button', { title: 'Clear this step (Delete)', onclick: () => this.clear() }, 'Clear step'),
        b.end_utc == null ? h('button', { onclick: e => busy(e.target, () => this.end()) }, 'End bout here') : null, h('button', { onclick: () => this.stop() }, 'Done')),
      h('p', { class: 'muted' }, 'Keys: A above, Z below, V out of view · click position, then midline back → front · X skip position · G/Y/R confidence · N note · Enter next · Backspace back · Delete clear.'));
  }

  // ---------------------------------------------------------------- for the timeline, map and Data tab
  /** Per animal: its bouts, and its state at each step, as stretches. */
  strips() {
    const out = {};
    for (const b of this.list) {
      const o = (out[b.animal] ??= { bouts: [], states: [] });
      if (b.start_utc != null) o.bouts.push({ u0: b.start_utc, u1: b.end_utc, id: b.id });
      const rs = this.rows.filter(r => r.bout === b.id && r.utc != null).sort((x, y) => x.k - y.k);
      for (const r of rs) {
        const half = b.step_s / 2, last = o.states.at(-1);
        if (last && last.state === r.state && last.k === r.k - 1 && last.bout === b.id) { last.u1 = r.utc + half; last.k = r.k; }
        else o.states.push({ state: r.state, u0: r.utc - half, u1: r.utc + half, k: r.k, bout: b.id });
      }
    }
    for (const o of Object.values(out)) o.states.forEach(s => { s.color = STATES[s.state][2]; });
    return out;
  }
  /** Step positions per animal for the map. */
  tracks() {
    const out = {};
    for (const r of this.rows) if (r.lat != null) (out[r.animal_id] ??= []).push(r);
    return out;
  }
  /** Timeline feeds from the steps: each animal's heading, and swim speed. */
  feeds() {
    const col = id => ANIMAL_COLORS[Math.max(0, this.ann.animals.findIndex(a => a.id === id)) % ANIMAL_COLORS.length];
    const pts = key => this.rows.filter(r => r[key] != null && r.utc != null).sort((a, b) => a.utc - b.utc)
      .map(r => ({ u: r.utc, v: r[key], color: col(r.animal_id), group: r.bout }));
    return [{ k: 'whale_heading', label: () => 'Whale heading (°)', n: 0, fixed: [0, 360], wrap: true, pts: pts('heading') },
      { k: 'whale_speed', label: () => `Swim speed (${unitOf('speed')})`, n: 2, conv: 'speed', off: true, pts: pts('speed_mps') }];
  }
  animalColor(id) { return ANIMAL_COLORS[Math.max(0, this.ann.animals.findIndex(a => a.id === id)) % ANIMAL_COLORS.length]; }
  goRow(r) { this.ann.animal = r.animal_id; this.active = r.bout; this.A.page === 'annotate' ? this.open(r.bout, r.k) : (this.open(r.bout, r.k), this.A.goPage('annotate')); }
  legend() { return h('span', { class: 'muted' }, Object.values(STATES).map(([n, , c]) => h('span', { class: 'key', style: `--c:${c}` }, n))); }
}

export const stateGlyph = s => glyphEl('square', 4, STATES[s]?.[2] || '#888');
