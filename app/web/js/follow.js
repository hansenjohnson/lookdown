// Annotate › Follow: going through the time the drone has one animal in view, one step at a time on a UTC grid.
// At each step, in any order and all optional: the state (carried on from the step before), body parts that can be
// seen, a heading line down the midline (head end first), behaviors at their own frame, and a note. Each change is
// saved at once; anything not marked wasn't seen. Enter goes on to the next step.
import { h, api, busy, toast, num, worldToPixel, fmt, unitOf, info } from './util.js';
import { drawGlyph, glyphEl } from './glyphs.js';

/** One color per animal, for plots, lanes and the map. */
export const ANIMAL_COLORS = ['#d4a017', '#e4572e', '#17a2b8', '#6a9f2e', '#8e44ad', '#2c7be5'];
export const STATES = { above: ['Above water', 'a', '#e07b00'], below: ['Below water', 'z', '#1f5f99'], out: ['Out of view', 'v', '#b8bec4'] };
const R = 6.5;          // a point's ring, px on screen

export class Follows {
  constructor(ann) {
    this.ann = ann; this.A = ann.A; this.list = []; this.rows = []; this.behs = []; this.proposers = [];
    this.tableFor = null;       // the follow whose step table is shown (View table)
    this.active = null; this.k = 0; this.draft = null; this.suggest = []; this.arm = null; this.selMark = null;
  }
  get v() { return this.A.viewer; }
  get fid() { return this.ann.fid; }
  get T() { return this.ann.T.follow; }
  follow(id = this.active) { return this.list.find(b => b.id === id) || null; }
  take(r) { this.list = r.follows; this.rows = r.steps; this.behs = r.behaviors; this.proposers = r.proposers || []; if (this.active && !this.follow()) this.stop(); }
  row(k, wid = this.active) { return this.rows.find(r => r.follow === wid && r.k === k) || null; }
  utcOf(k, b = this.follow()) { return b?.grid0_utc == null ? null : b.grid0_utc + k * b.interval_s; }
  /** How many steps a follow has: known once it has an end. An end marked on the frame just before a grid moment still counts it. */
  count(b) { return b?.end_utc == null || b.grid0_utc == null ? null : Math.max(0, Math.floor((b.end_utc - b.grid0_utc + 0.05) / b.interval_s) + 1); }
  part(id) { return this.T.parts.find(p => p.id === id) || { name: id, color: '#ff9f40' }; }
  beh(id) { return this.T.behaviors.find(b => b.id === id) || { name: id, color: '#ccc' }; }
  animalColor(id) { return ANIMAL_COLORS[Math.max(0, this.ann.animals.findIndex(a => a.id === id)) % ANIMAL_COLORS.length]; }
  label(id) { return this.follow(id)?.label || ''; }
  /** Names of other points used for this animal, for picking them again. */
  otherNames(animal = this.follow()?.animal) { return [...new Set(this.rows.filter(r => r.animal_id === animal).flatMap(r => Object.keys(r.others_px)))]; }
  stepBehs(k = this.k, wid = this.active) { return this.behs.filter(x => x.follow === wid && x.step === k); }

  // ---------------------------------------------------------------- starting, moving, stopping
  async start() {
    if (this.ann.nameless()) return;
    const here = this.ann.here();
    if (!here) { if (this.v.playing) await this.v.pause(); return toast('Pause on the frame where the animal comes into view.'); }
    const animal = await this.ann.animalId();
    await this.ann.call(`flight/${this.fid}/follows`, { animal, start: here, interval_s: this.A.ui.step_s || 1 });
    const b = this.list.at(-1);
    toast(`Follow ${b.label} started. Set the state (A Z V), mark what can be seen, then Enter.`);
    this.open(b.id, 0);
    this.A.closeIn?.();          // once, at the start: the timeline to 15 s either side, the map close on the drone, following it
  }
  open(id, k = null) {
    const b = this.follow(id); if (!b) return;
    this.ann.animal = b.animal; this.active = id; this.v.tool = true;
    const done = this.rows.filter(r => r.follow === id).map(r => r.k);
    this.go(k ?? (done.length ? Math.max(...done) + 1 : 0));
  }
  stop() { this.active = null; this.draft = null; this.suggest = []; this.arm = null; this.selMark = null; this.v.tool = false; this.ann.renderSide(); this.v.draw(); this.A.annChanged?.(); }
  /** Go to step k: its own frame if it was marked, otherwise the frame showing its moment on the grid. */
  go(k) {
    const b = this.follow(); if (!b) return;
    const n = this.count(b);
    if (k < 0) return toast('That is the first step of the follow.');
    if (n != null && k >= n) { toast('That is the end of the follow. Reopen it (below) to carry on.'); k = n - 1; }
    this.k = k; this.arm = null; this.selMark = null;
    for (const w of ['focus', 'sel'])            // a step picked earlier stops being picked once another step is open
      if (this.ann[w]?.startsWith('iv:') && this.ann[w] !== `iv:${b.id}:${k}`) this.ann[w] = null;
    const r = this.row(k), prev = this.row(k - 1) || [...this.rows].filter(x => x.follow === b.id && x.k < k).sort((a, c) => c.k - a.k)[0];
    this.draft = r ? { state: r.state, points: { ...r.points_px }, others: { ...r.others_px }, heading: r.heading_px, note: r.note, saved: true }
      : { state: prev?.state || 'above', points: {}, others: {}, heading: null, note: '', saved: false };
    this.suggest = [];
    if (r) { this.A.goClip(r.clip, r.media_s + 0.0002); }
    else { const u = this.utcOf(k); if (u != null) this.A.goUTC(u + 0.0005); }
    if (this.proposers.length) api(`flight/${this.fid}/follows/${b.id}/propose?k=${k}`).then(s => { if (this.k === k && this.active === b.id) { this.suggest = s; this.v.draw(); } }).catch(() => {});
    this.ann.renderSide(); this.v.draw(); this.ann.markTable();
  }
  /** Back to the open step's frame, after moving elsewhere on the timeline or map, keeping what is marked but not saved. */
  backToStep() {
    if (!this.active) return;
    const r = this.row(this.k);
    if (r) this.A.goClip(r.clip, r.media_s + 0.0002);
    else { const u = this.utcOf(this.k); if (u != null) this.A.goUTC(u + 0.0005); }
    this.v.draw();
  }
  /** Enter: save the step as it stands (its state at least: nothing else marked means nothing else seen), then on. */
  next() {
    const s = this.suggest[0], d = this.draft;
    if (s && !Object.keys(d.points).length && !d.heading) Object.assign(d, { points: s.points || {}, heading: s.heading || null, state: s.state || d.state, source: 'accepted:' + s.method, saved: false });
    busy(null, async () => { if (!d.saved) await this.save(); this.go(this.k + 1); });
  }
  prev() { this.go(this.k - 1); }

  // ---------------------------------------------------------------- marking
  /** Save this step as it stands, at the frame on screen. */
  async save() {
    const b = this.follow(), here = this.ann.here();
    if (!b || !here) { if (this.v.playing) await this.v.pause(); return toast('Pause on a frame first.'); }
    if (this.ann.nameless()) return;
    const d = this.draft, old = this.row(this.k), k = this.k, url = `flight/${this.fid}/follows/${b.id}/steps/${k}`;
    await this.ann.call(url, { ...here, state: d.state, points: d.points, others: d.others, heading: d.heading?.length === 2 ? d.heading : null, note: d.note, source: d.source || 'manual' }, 'PUT');
    d.saved = true;
    this.ann.remember(() => old ? this.ann.call(url, this.raw(old), 'PUT') : this.ann.call(url, null, 'DELETE'));
  }
  raw(r) { return { clip: r.clip, frame: r.frame, media_s: r.media_s, state: r.state, points: r.points_px, others: r.others_px, heading: r.heading_px, note: r.note, source: r.source, annotator: r.annotator }; }
  changed() { this.autoHeading(); this.draft.saved = false; this.draft.source = 'manual'; this.ann.renderSide(); this.v.draw(); busy(null, () => this.save()); }
  /** With "Heading from the rostrum tip and blowholes" on (Follow, per computer): once both are placed, the heading line runs
   *  from the blowholes toward the rostrum tip, and follows them when they move. A heading line drawn by hand is kept. */
  autoHeading() {
    const d = this.draft; if (!d) return;
    const { rostrum: r, blowholes: b } = d.points, auto = this.isAuto(d);
    if (this.A.ui.heading_from_parts && r && b && ((!d.heading && d.headingAuto !== false) || auto)) { d.heading = [r, b]; d.headingAuto = true; }
    else if (auto && !(r && b)) d.heading = null;               // a part it ran between was taken out
  }
  /** Whether the heading line is the one from the rostrum tip and blowholes (head end first). */
  isAuto(d) {
    const { rostrum: r, blowholes: b } = d.points, hd = d.heading;
    if (!this.A.ui.heading_from_parts || hd?.length !== 2 || d.headingAuto === false) return false;
    return !!(d.headingAuto || (r && b && hd[0][0] === r[0] && hd[0][1] === r[1] && hd[1][0] === b[0] && hd[1][1] === b[1]));
  }
  setState(s) { this.draft.state = s; if (s === 'out') { this.draft.points = {}; this.draft.others = {}; this.draft.heading = null; this.arm = null; } this.changed(); }
  /** Ready to place a body part, an other point (by name) or the heading line with the next click(s). */
  arming(a) {
    if (this.draft.state === 'out') return toast('This step is out of view. Press A or Z first.');
    const same = this.arm && a && this.arm.kind === a.kind && this.arm.id === a.id && this.arm.name === a.name;
    this.arm = same ? null : a; this.selMark = null; this.ann.renderSide(); this.v.draw();
  }
  armOther() {
    const el = document.getElementById('other-name'), name = el?.value.trim();
    if (name) return this.arming({ kind: 'other', name });
    el?.focus(); toast('Type a name for this point (a scar, say), then Enter. Names used before are offered.');
  }
  /** Remove one mark: 'p:<part>', 'o:<name>' or 'h'. */
  unmark(m) {
    const d = this.draft;
    if (m.startsWith('p:') && this.isAuto(d)) d.headingAuto = true;
    if (m === 'h') { d.heading = null; d.headingAuto = false; } else if (m.startsWith('p:')) { d.points = { ...d.points }; delete d.points[m.slice(2)]; } else { d.others = { ...d.others }; delete d.others[m.slice(2)]; }
    if (this.selMark === m) this.selMark = null;
    this.changed();
  }
  click(p) {
    const d = this.draft, a = this.arm; if (!d) return;
    if (!this.ann.here()) { if (this.v.playing) this.v.pause(); return toast('Pause on a frame first.'); }
    if (!a) { if (this.selMark) { this.selMark = null; this.v.draw(); this.ann.renderSide(); } return; }
    if (a.kind === 'part') { if (this.isAuto(d)) d.headingAuto = true; d.points = { ...d.points, [a.id]: p }; this.arm = null; this.selMark = 'p:' + a.id; return this.changed(); }
    if (a.kind === 'other') { d.others = { ...d.others, [a.name]: p }; this.arm = null; this.selMark = 'o:' + a.name; return this.changed(); }
    if (a.kind === 'heading') {
      if (!a.pts) { a.pts = [p]; return this.v.draw(); }
      d.heading = [a.pts[0], p]; d.headingAuto = false; this.arm = null; this.selMark = 'h'; return this.changed();
    }
  }
  /** A behavior at the frame on screen; it belongs to the step whose moment is nearest. */
  async behave(b, name = '') {
    if (this.ann.nameless()) return;
    const here = this.ann.here();
    if (!here) { if (this.v.playing) await this.v.pause(); return toast('Pause on the frame where it happens.'); }
    if (b.id === 'other' && !name) { const el = document.getElementById('beh-name'); if (el?.value.trim()) name = el.value.trim(); else { el?.focus(); return toast('Type what it was, then Enter.'); } }
    const r = await this.ann.call(`flight/${this.fid}/behaviors`, { follow: this.active, type: b.id, name, ...here });
    const x = r.behaviors.filter(y => y.follow === this.active).sort((p, q) => (q.created || 0) - (p.created || 0))[0];
    if (x) this.ann.remember(() => this.ann.call(`flight/${this.fid}/behaviors/${x.id}`, null, 'DELETE'));
    toast(`${x?.type_name || b.name} at ${fmt.time(x?.utc)}${x?.step != null ? `, step ${x.step + 1}` : ''}.`);
  }
  unbehave(x) {
    busy(null, async () => {
      await this.ann.call(`flight/${this.fid}/behaviors/${x.id}`, null, 'DELETE');
      this.ann.remember(() => this.ann.call(`flight/${this.fid}/behaviors`, { id: x.id, follow: x.follow, type: x.type, name: x.name, clip: x.clip, frame: x.frame, media_s: x.media_s, note: x.note, annotator: x.annotator, created: x.created }));
    });
  }
  clear() {
    const old = this.row(this.k), url = `flight/${this.fid}/follows/${this.active}/steps/${this.k}`, k = this.k;
    if (!old) return this.go(k);
    busy(null, async () => { await this.ann.call(url, null, 'DELETE'); this.ann.remember(() => this.ann.call(url, this.raw(old), 'PUT')); this.go(k); });
  }
  async end() {
    const here = this.ann.here(); if (!here) return toast('Pause on the frame where the animal leaves view.');
    const b = this.follow(), u0 = this.A.utc0(this.A.viewer.clip), utc = u0 == null ? null : u0 + here.media_s;
    if (utc != null && b?.grid0_utc != null) {          // moving an end back must not leave marked steps outside the follow
      const last = Math.floor((utc - b.grid0_utc + 0.05) / b.interval_s), after = this.rows.filter(r => r.follow === b.id && r.k > last);
      if (after.length) return toast(`${after.length} marked step${after.length === 1 ? ' comes' : 's come'} after this frame. Clear ${after.length === 1 ? 'it' : 'them'} first, or end the follow later.`);
    }
    const old = b?.end || null, url = `flight/${this.fid}/follows/${this.active}`;
    await this.ann.call(url, { end: here }, 'PATCH');
    this.ann.remember(() => this.ann.call(url, { end: old }, 'PATCH'));
    toast(old ? 'The follow now ends here.' : 'Follow ended here.');
  }
  /** Take the end away, so steps can be added again. */
  async reopen() {
    const b = this.follow(); if (!b?.end) return;
    const old = b.end, url = `flight/${this.fid}/follows/${b.id}`;
    await this.ann.call(url, { end: null }, 'PATCH');
    this.ann.remember(() => this.ann.call(url, { end: old }, 'PATCH'));
    toast(`Follow ${b.label} is open again: Enter goes on past its old end.`);
  }
  key(e) {
    if (!this.active || !this.draft) return false;
    const k = e.key.toLowerCase();
    if (e.metaKey || e.ctrlKey || e.altKey) return false;
    const st = Object.entries(STATES).find(([, x]) => x[1] === k);
    if (st) { this.setState(st[0]); return true; }
    const pt = this.T.parts.find(p => p.key === k);
    if (pt) { pt.id === 'other' ? this.armOther() : this.arming({ kind: 'part', id: pt.id }); return true; }
    if (k === 'h') { this.arming({ kind: 'heading' }); return true; }
    const b = this.T.behaviors.find(x => x.key && x.key === k);
    if (b) { busy(null, () => this.behave(b)); return true; }
    if (k === 'n') { setTimeout(() => document.getElementById('step-note')?.focus(), 30); return true; }
    if (k === 'g') { this.backToStep(); return true; }
    if (k === 'enter') { this.next(); return true; }
    if (k === 'backspace') { this.prev(); return true; }
    // page through the steps without saving anything: ] or Page Down forward, [ or Page Up back (Shift: 10 steps)
    if (k === ']' || k === 'pagedown' || k === '}') { this.go(this.k + (e.shiftKey ? 10 : 1)); return true; }
    if (k === '[' || k === 'pageup' || k === '{') { this.go(Math.max(0, this.k - (e.shiftKey ? 10 : 1))); return true; }
    if (k === 'home' || k === 'end') { const done = this.rows.filter(r => r.follow === this.active).map(r => r.k); this.go(k === 'home' ? 0 : done.length ? Math.max(...done) : 0); return true; }
    if (k === 'delete') { if (this.selMark) this.unmark(this.selMark); else toast('Click a mark to select it, then Delete removes it. Clear removes the whole step.'); return true; }
    if (k === 'escape' && (this.arm || this.selMark)) { this.arm = null; this.selMark = null; this.ann.renderSide(); this.v.draw(); return true; }
    return false;
  }
  /** Handles for dragging (and selecting) this step's marks. */
  handles() {
    const d = this.draft; if (!d || !this.active) return [];
    const out = [...Object.entries(d.points).map(([n, p]) => ({ id: 'step', i: 'p:' + n, p })), ...Object.entries(d.others).map(([n, p]) => ({ id: 'step', i: 'o:' + n, p }))];
    (d.heading?.length === 2 ? d.heading : []).forEach((p, i) => out.push({ id: 'step', i: 'h' + i, p }));
    return out;
  }
  drag(i, p) {
    const d = this.draft, wasAuto = this.isAuto(d);         // a heading from the parts follows them as they move
    if (i.startsWith('p:')) d.points = { ...d.points, [i.slice(2)]: p };
    else if (i.startsWith('o:')) d.others = { ...d.others, [i.slice(2)]: p };
    else { d.heading = d.heading.map((q, j) => j === +i[1] ? p : q); d.headingAuto = false; }
    if (wasAuto && (i === 'p:rostrum' || i === 'p:blowholes') && d.points.rostrum && d.points.blowholes) { d.heading = [d.points.rostrum, d.points.blowholes]; d.headingAuto = true; }
    this.selMark = i.startsWith('h') ? 'h' : i; this.v.draw();
  }
  picked(i, moved) { this.selMark = i.startsWith('h') ? 'h' : i; this.arm = null; if (moved) this.changed(); else { this.ann.renderSide(); this.v.draw(); } }

  // ---------------------------------------------------------------- drawing on the frame
  /** show(layer, key): whether a layer shows now (see Annotate.show). The step being marked always shows. */
  draw(g, v, S, text, show = () => true) {
    const pose = this.v.pose, here = this.v.clip, hc = this.T.heading.color;
    const arrow = (a, b, color, dash, w = 2.2) => {         // from the tail end to the head end
      for (const [c, lw] of [['rgba(0,0,0,.7)', w + 2.2], [color, w]]) { g.strokeStyle = c; g.lineWidth = lw; g.setLineDash(dash || []); g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); }
      g.setLineDash([]); drawGlyph(g, 'arrow', ...b, 6, color, { angle: Math.atan2(b[0] - a[0], -(b[1] - a[1])) });
    };
    const now = pose?.utc, playing = this.v.playing;
    for (const r of this.rows) {
      const mine = this.active && r.follow === this.active, key = `iv:${r.follow}:${r.k}`;
      if (mine && r.k === this.k && !playing) continue;
      if (!show('follow', key)) continue;
      // paused: steps marked on this frame, and (through the logs) the step before and any within half a step; playing: the last moment's
      const onFrame = playing ? r.clip === here?.id && r.media_s <= this.v.t + 0.02 && this.v.t - r.media_s < 0.6 : r.clip === here?.id && r.frame === this.v.frame;
      const prev = mine && r.k === this.k - 1 && !playing;
      const near = !playing && now != null && r.utc != null && Math.abs(r.utc - now) < 0.5 * (this.follow(r.follow)?.interval_s || 1);
      if (!onFrame && !((prev || near) && pose?.position)) continue;
      const W = ll => { if (!ll || !pose?.position) return null; const q = worldToPixel(pose, ll.lat, ll.lon); return q && S(q); };
      g.save(); g.globalAlpha = playing ? 0.9 : key === this.ann.focus ? 1 : prev ? 0.55 : 0.4;
      const hd = onFrame ? (r.heading_px || []).map(S) : (r.heading_locs || []).map(W);
      if (hd.length === 2 && hd[0] && hd[1]) arrow(hd[1], hd[0], hc, prev ? [5, 4] : null, 1.6);
      for (const [n, p] of Object.entries(r.points_px)) { const q = onFrame ? S(p) : W(r.locs[n]); if (q) drawGlyph(g, 'target', ...q, R - 1.5, this.part(n).color); }
      for (const [n, p] of Object.entries(r.others_px)) { const q = onFrame ? S(p) : W(r.other_locs[n]); if (q) drawGlyph(g, 'target', ...q, R - 1.5, this.part('other').color); }
      g.restore();
      if (!show('labels', key)) continue;
      const at = r.pos_px ? (onFrame ? S(r.pos_px) : W(r.locs[r.position_part])) : null;
      if (at && (!mine || playing)) text(`${this.label(r.follow)} step ${r.k + 1}`, [at[0] + 9, at[1] - 7], '#fff', onFrame ? `s:${r.follow}-${r.k}` : null);
      else if (at && prev) text('last step', [at[0] + 9, at[1] - 7], '#fff');
    }
    if (!this.active || !this.draft || playing) return;
    const d = this.draft, sel = m => this.selMark === m;
    for (const s of this.suggest) {         // a proposer's guess: hollow, until accepted
      g.save(); g.globalAlpha = 0.9; g.setLineDash([3, 3]); g.lineWidth = 2;
      for (const [n, p] of Object.entries(s.points || {})) { const q = S(p); g.strokeStyle = this.part(n).color; g.beginPath(); g.arc(...q, 8, 0, 7); g.stroke(); }
      if (s.heading) { const [a, b] = s.heading.map(S); g.strokeStyle = hc; g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); }
      g.restore();
    }
    if (d.heading?.length === 2) { const [a, b] = d.heading.map(S); arrow(b, a, hc, null, sel('h') ? 3 : 2.2); drawGlyph(g, 'target', ...b, R - 2, hc, { ring: sel('h') }); }
    if (this.arm?.kind === 'heading' && this.arm.pts) {
      const a = S(this.arm.pts[0]), b = this.ann.hover && S(this.ann.hover);
      if (b) arrow(b, a, hc, [4, 4]); drawGlyph(g, 'target', ...a, R - 2, hc);
    }
    for (const [n, p] of Object.entries(d.points)) { const q = S(p), c = this.part(n).color; drawGlyph(g, 'target', ...q, R, c, { ring: sel('p:' + n) }); text(this.part(n).name, [q[0] + 10, q[1] - 9], c); }
    for (const [n, p] of Object.entries(d.others)) { const q = S(p), c = this.part('other').color; drawGlyph(g, 'target', ...q, R, c, { ring: sel('o:' + n) }); text(n, [q[0] + 10, q[1] - 9], c); }
    // what this step is, in the corner
    const [name, , color] = STATES[d.state], nb = this.stepBehs().length;
    const label = `${this.label()} step ${this.k + 1}: ${name}${nb ? ` · ${nb} behavior${nb > 1 ? 's' : ''}` : ''}${this.arm ? ' · click: ' + this.armText() : ''}`;
    g.font = '600 13px system-ui'; const w = g.measureText(label).width + 24, x = v.x + v.s * this.v.size[0] - w - 10, y = v.y + 10;
    g.fillStyle = 'rgba(17,24,31,.8)'; g.fillRect(x, y, w, 24); g.fillStyle = color; g.fillRect(x, y, 6, 24); g.fillStyle = '#fff'; g.fillText(label, x + 14, y + 16);
  }
  armText() {
    const a = this.arm; if (!a) return '';
    if (a.kind === 'part') return this.part(a.id).name.toLowerCase();
    if (a.kind === 'other') return `“${a.name}”`;
    return a.pts ? 'the other end of the heading line' : 'the head end of the heading line';
  }
  /** Where this step is on the grid, and how far the frame on screen is from it. Refreshed as frames land. */
  when() {
    const b = this.follow(), u = this.utcOf(this.k); if (!b || u == null) return '';
    const now = this.v.clip ? this.A.utc0(this.v.clip) : null, off = now == null ? null : now + this.v.t - u;
    return `${fmt.time(u)} ${fmt.zoneShort()} on the grid${off != null && Math.abs(off) > 0.02 ? `, this frame ${off > 0 ? '+' : ''}${off.toFixed(2)} s` : ''}. Every ${b.interval_s} s. A step is saved at the frame on screen.`;
  }
  tick() { const el = document.getElementById('follow-when'); if (el) el.textContent = this.when(); }

  // ---------------------------------------------------------------- the Follow tab
  /** Every follow of the flight, of every animal, in time order: click one to go to its start, Continue to open it. */
  listing() {
    const list = [...this.list].sort((a, c) => (a.start_utc ?? 0) - (c.start_utc ?? 0));
    return [h('h3', {}, 'Follows'), list.length ? h('div', { class: 'tablewrap', 'data-keep': 'follow-list', style: 'max-height:320px' }, h('table', { class: 'marks bouts' },
      h('tr', {}, ['Animal', 'Follow', 'Time', 'Steps', ''].map(x => h('th', {}, x))),
      list.map(x => { const n = this.rows.filter(r => r.follow === x.id).length, an = this.ann.animals.find(a => a.id === x.animal);
        return h('tr', { style: 'cursor:pointer', title: 'Go to its start', onclick: () => { if (x.start_utc != null) this.A.goUTC(x.start_utc + 0.0005); } },
          h('td', {}, h('b', {}, an?.label ?? '?'), an?.catalog ? h('span', { class: 'muted' }, ` ${an.catalog}`) : null), h('td', {}, x.label),
          h('td', { class: 'mono' }, `${fmt.time(x.start_utc, 0)}–${x.end_utc == null ? 'open' : fmt.time(x.end_utc, 0)}`), h('td', { class: 'muted' }, String(n)),
          h('td', { class: 'acts' }, h('button', { class: this.tableFor === x.id ? 'on' : null, title: 'Show its steps and behaviors below', onclick: e => { e.stopPropagation(); this.tableFor = this.tableFor === x.id ? null : x.id; this.ann.renderSide(); } }, 'View table'),
            h('button', { onclick: e => { e.stopPropagation(); this.open(x.id); } }, 'Continue'),
            h('button', { 'aria-label': 'Delete follow', title: 'Delete this follow, its steps and behaviors', onclick: e => { e.stopPropagation(); if (confirm(`Delete follow ${x.label}, its ${n} steps and its behaviors?`)) busy(e.target, () => this.ann.call(`flight/${this.fid}/follows/${x.id}`, null, 'DELETE')); } }, '×'))); })))
      : h('p', { class: 'muted' }, 'No follows yet.'),
      this.tableFor && this.follow(this.tableFor) ? this.stepTable() : null];
  }
  /** The step of the follow in the table that the frame on screen is at, if any. */
  stepHere(b = this.follow(this.tableFor)) {
    const v = this.v; if (!b || !v?.clip || b.grid0_utc == null) return null;
    const u0 = this.A.utc0(v.clip); if (u0 == null) return null;
    const k = Math.round((u0 + v.t - b.grid0_utc) / b.interval_s), n = this.count(b);
    return k < 0 || (n != null && k >= n) ? null : k;
  }
  /** A follow's steps in order, each with the behaviors that belong to it (the ones nearest it in time). A step with a
   *  behavior but nothing marked yet is shown too. Clicking a step goes to it; Edit opens the follow there. */
  stepTable() {
    const b = this.follow(this.tableFor); if (!b) return h('div', { id: 'step-table' });
    const rows = this.rows.filter(r => r.follow === b.id), behs = this.behs.filter(x => x.follow === b.id);
    const ks = [...new Set([...rows.map(r => r.k), ...behs.map(x => x.step).filter(k => k != null)])].sort((a, c) => a - c), here = this.stepHere(b);
    const look = (r, k, utc) => {
      this.ann.focus = `iv:${b.id}:${k}`;
      if (r?.clip) { this.A.goClip(r.clip, r.media_s + 0.0002); }
      else if (utc != null) this.A.goUTC(utc + 0.0005);
      this.v.draw();
    };
    return h('div', { id: 'step-table', class: 'box' },
      h('div', { class: 'row' }, h('b', { class: 'grow' }, `Steps of follow ${b.label}`), h('span', { class: 'muted' }, `${rows.length} marked, ${behs.length} behavior${behs.length === 1 ? '' : 's'}`),
        h('button', { onclick: () => { this.tableFor = null; this.ann.renderSide(); } }, 'Hide table')),
      ks.length ? h('div', { class: 'tablewrap', 'data-keep': 'step-table', style: 'max-height:440px' }, h('table', { class: 'marks steps' },
        h('tr', {}, ['Step', 'State', 'Marked', 'Heading', 'Behaviors', ''].map(x => h('th', {}, x))),
        ks.map(k => {
          const r = rows.find(x => x.k === k), bs = behs.filter(x => x.step === k), utc = r?.utc ?? (b.grid0_utc == null ? null : b.grid0_utc + k * b.interval_s);
          const st = r && STATES[r.state], why = r ? [r.flags.join(', '), r.note].filter(Boolean).join(' · ') : '';
          const marked = r ? [...Object.keys(r.points_px).map(p => this.part(p).name.split(' ')[0]), ...Object.keys(r.others_px)].join(', ') : '';
          const picked = this.ann.focus === `iv:${b.id}:${k}` || bs.some(x => this.ann.focus === 'b:' + x.id);
          return h('tr', { 'data-k': String(k), class: [k === here ? 'cur' : '', picked ? 'picked' : ''].join(' ').trim() || null, style: 'cursor:pointer', title: 'Go to this step', onclick: () => look(r, k, utc) },
            h('td', {}, h('b', {}, String(k + 1)), h('div', { class: 'mono muted' }, utc == null ? '' : fmt.time(utc, 0))),
            h('td', { title: st ? st[0] : 'Not marked yet' }, st ? [glyphEl('square', 4, st[2]), st[0].split(' ')[0]] : h('span', { class: 'muted' }, '–')),
            h('td', {}, marked || (r ? '–' : '')),
            h('td', { title: why || null }, r?.heading == null ? '' : `${num(r.heading, 0)}°`, r?.flags.length ? h('span', { class: 'flag' }, ' ⚑') : null, r?.note ? ' ✎' : null),
            h('td', {}, bs.map(x => h('div', { class: 'beh', title: 'Go to this behavior', onclick: e => { e.stopPropagation(); this.ann.go({ beh: x }); } },
              glyphEl('diamond', 4, this.beh(x.type).color), `${x.type_name}${utc != null ? ` ${x.utc - utc >= 0 ? '+' : '−'}${num(Math.abs(x.utc - utc), 1)} s` : ''}`,
              h('button', { class: 'mini', title: 'Move it to the frame on screen', 'aria-label': 'Move to the frame on screen', onclick: e => { e.stopPropagation(); busy(e.target, () => this.ann.retime(x)); } }, '⇤'),
              h('button', { class: 'mini', title: 'Delete it', 'aria-label': 'Delete behavior', onclick: e => { e.stopPropagation(); this.unbehave(x); } }, '×')))),
            h('td', { class: 'acts' }, h('button', { class: 'mini', title: 'Open the follow at this step', onclick: e => { e.stopPropagation(); this.open(b.id, k); } }, 'Edit')));
        })))
        : h('p', { class: 'muted' }, 'No steps marked yet.'),
      h('p', { class: 'muted' }, 'Behaviors are listed with the step nearest them in time, with how long after (+) or before (−) it they were. ⚑: hover for why a step is flagged. Speeds and other measures are in Metrics, and every step in detail in Export › Steps.'));
  }
  tab() {
    const A = this.A, b = this.follow();
    const head = [this.ann.whoNote()];
    if (!b) {
      return [...head, h('div', { class: 'box bout' },
        h('b', {}, 'New follow'),
        this.ann.animalPicker(),
        h('div', { class: 'row' }, h('span', { class: 'grow muted' }, `Steps every ${A.ui.step_s || 1} s`, info([h('p', {}, 'A follow is while the drone has the animal in view: the time its behaviors are counted over. Start it on the frame where the animal comes into view; then go through it one step at a time.'),
            h('p', {}, 'The time between steps is the step in Settings › General.')])),
          h('button', { class: 'primary', onclick: e => busy(e.target, () => this.start()) }, 'Start follow here'))),
        this.listing()];
    }
    const d = this.draft || { points: {}, others: {}, heading: null }, n = this.count(b), r = this.row(this.k);
    const chip = (label, key, on, f, color, title) => h('button', { class: 'chipbtn' + (on ? ' on' : ''), style: color ? `--c:${color}` : null, onclick: f, title: title || (key ? `Key ${key.toUpperCase()}` : null) }, key && h('kbd', {}, key.toUpperCase()), label);
    const armed = a => this.arm && this.arm.kind === a.kind && this.arm.id === a.id && this.arm.name === a.name;
    const markRow = (glyphColor, name, key, has, place, remove, extra = '', mk = null) => h('tr', { class: mk && this.selMark === mk ? 'sel' : null },
      h('td', {}, glyphEl('target', 4.5, glyphColor), key && h('kbd', {}, key.toUpperCase()), name),
      h('td', {}, has ? h('span', {}, 'marked', extra) : h('span', { class: 'muted' }, '–')),
      h('td', { class: 'acts' }, h('button', { class: place.on ? 'on' : null, onclick: place.f }, has ? 'Move' : 'Place'), has ? h('button', { 'aria-label': `Remove ${name}`, title: 'Remove', onclick: remove }, '×') : null));
    const parts = this.T.parts.filter(p => p.id !== 'other').map(p => markRow(p.color, p.name, p.key, !!d.points[p.id], { on: armed({ kind: 'part', id: p.id }), f: () => this.arming({ kind: 'part', id: p.id }) },
      () => this.unmark('p:' + p.id), p.id === r?.position_part && r?.pos_sigma_m != null ? ` · position ±${fmt.dist(r.pos_sigma_m, 1)}` : '', 'p:' + p.id));
    const others = Object.keys(d.others).map(nm => markRow(this.part('other').color, nm, '', true, { on: armed({ kind: 'other', name: nm }), f: () => this.arming({ kind: 'other', name: nm }) }, () => this.unmark('o:' + nm), '', 'o:' + nm));
    const names = this.otherNames();
    const otherIn = h('input', { type: 'text', id: 'other-name', list: 'other-names', placeholder: 'Other point: name, then Enter (5)', 'aria-label': 'Name of an other point', style: 'width:15em',
      onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); const v = e.target.value.trim(); if (v) { e.target.blur(); this.arming({ kind: 'other', name: v }); } } else if (e.key === 'Escape') e.target.blur(); } });
    const sb = this.stepBehs();
    const reassign = aid => busy(null, async () => { if (aid !== b.animal) { await this.ann.call(`flight/${this.fid}/follows/${b.id}`, { animal: aid }, 'PATCH'); toast(`Follow ${this.label(b.id)} is now of animal ${this.ann.label(aid)}.`); } });
    return [...head, h('div', { class: 'box bout on' },
      h('div', { class: 'row' }, h('b', { class: 'grow' }, `Follow ${b.label}: step ${this.k + 1}${n ? ` of ${n}` : ''}`),
        h('button', { title: 'Back to this step’s frame, after looking elsewhere (G). What is marked stays as it is.', onclick: () => this.backToStep() }, '⌖ Step'),
        h('button', { title: 'Back one step without saving ([ or Page Up)', onclick: () => this.go(this.k - 1) }, '◀'), h('button', { title: 'On one step without saving (] or Page Down)', onclick: () => this.go(this.k + 1) }, '▶'), h('button', { class: 'primary', title: 'Save and go to the next step (Enter)', onclick: () => this.next() }, 'Next')),
      h('p', { class: 'muted', id: 'follow-when' }, this.when()),
      this.ann.animalPicker(b.animal, reassign),
      h('h4', {}, '1  State'), h('div', { class: 'row' }, Object.entries(STATES).map(([s, [name, key, c]]) => chip(name, key, d.state === s, () => this.setState(s), c))),
      h('h4', {}, '2  Position'),
      h('table', { class: 'marks' }, parts, others),
      h('div', { class: 'row' }, otherIn, h('datalist', { id: 'other-names' }, names.map(x => h('option', { value: x }))), h('button', { onclick: () => this.armOther() }, h('kbd', {}, this.part('other').key || '5'), 'Place')),
      d.points.approximate && Object.keys(d.points).length === 1 ? h('p', { class: 'muted' }, 'An approximate position is kept for where the animal was, not for its speed.') : null,
      h('h4', {}, '3  Heading'),
      h('table', { class: 'marks' }, markRow(this.T.heading.color, 'Heading line (midline, head end first)', 'h', d.heading?.length === 2, { on: this.arm?.kind === 'heading', f: () => this.arming({ kind: 'heading' }) },
        () => this.unmark('h'), (r?.heading != null ? ` · ${num(r.heading, 0)}° ±${num(r.heading_sigma_deg, 0)}°` : '') + (this.isAuto(d) ? ' (from the parts)' : ''), 'h')),
      h('label', { class: 'row nowrap', title: 'Once the rostrum tip and blowholes are both placed, the heading runs from the blowholes toward the rostrum tip. A heading line drawn by hand is kept. Saved on this computer.' },
        h('input', { type: 'checkbox', checked: !!this.A.ui.heading_from_parts, onchange: e => { this.A.ui.heading_from_parts = e.target.checked; this.A.saveUI(); if (e.target.checked && d.points.rostrum && d.points.blowholes && !d.heading) { d.headingAuto = true; this.changed(); } else this.ann.renderSide(); } }),
        ' Heading from the rostrum tip and blowholes'),
      h('h4', {}, '4  Behaviors'),
      h('div', { class: 'row wrap' }, this.T.behaviors.map(x => chip(x.name, x.key, false, () => busy(null, () => this.behave(x)), x.color, `Record ${x.name.toLowerCase()} at this frame${x.key ? ` (${x.key.toUpperCase()})` : ''}`))),
      h('input', { type: 'text', id: 'beh-name', placeholder: 'Other behavior: what it was, then Enter', 'aria-label': 'Name of an other behavior', style: 'width:100%',
        onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); const v = e.target.value.trim(); if (v) { e.target.blur(); busy(null, () => this.behave(this.beh('other'), v)); e.target.value = ''; } } else if (e.key === 'Escape') e.target.blur(); } }),
      sb.length ? h('table', { class: 'marks' }, sb.map(x => h('tr', {}, h('td', {}, glyphEl('diamond', 4, this.beh(x.type).color), x.type_name),
        h('td', { class: 'mono' }, fmt.time(x.utc)), h('td', { class: 'acts' }, h('button', { onclick: () => this.ann.go({ beh: x }) }, 'Go'), h('button', { 'aria-label': 'Remove behavior', title: 'Remove', onclick: () => this.unbehave(x) }, '×')))))
        : h('p', { class: 'muted' }, 'None at this step.'),
      h('h4', {}, 'Note'),
      h('input', { type: 'text', id: 'step-note', placeholder: 'Note for this step (N)', value: d.note || '', 'aria-label': 'Note for this step', style: 'width:100%',
        onkeydown: e => { if (e.key === 'Enter') e.target.blur(); }, onchange: e => { this.draft.note = e.target.value; this.changed(); } }),
      r?.flags?.length ? h('p', { class: 'note' }, 'Flagged: ' + r.flags.join(', ')) : null,
      h('p', { class: 'hint' }, this.arm ? `Click ${this.armText()}. Esc cancels.` : d.saved ? 'Saved. Enter goes on.' : 'Not saved yet: Enter saves it as it is and goes on.'),
      h('div', { class: 'row', style: 'margin-top:6px' }, h('span', { class: 'grow' }), h('button', { title: 'Clear everything at this step', onclick: () => this.clear() }, 'Clear step'),
        b.end_utc == null ? h('button', { onclick: e => busy(e.target, () => this.end()) }, 'End follow here')
          : [h('button', { title: 'Take the end away so more steps can be added', onclick: e => busy(e.target, () => this.reopen()) }, 'Reopen follow'),
             h('button', { title: 'Move the end to this frame', onclick: e => busy(e.target, () => this.end()) }, 'Move end here')],
        h('button', { onclick: () => this.stop() }, 'Done'))),
      h('p', { class: 'muted' }, 'Anything not marked at a step counts as not seen. Click a mark to select it: drag to move it, Delete removes it. Keys are listed in Settings › Shortcuts.')];
  }

  // ---------------------------------------------------------------- for the timeline and map
  /** Per animal: its follows and its state at each step (stretches), one track mark per step, and behaviors. */
  lanes() {
    const out = {};
    for (const b of this.list) {
      const o = (out[b.animal] ??= { follows: [], states: [], track: [], behs: [] });
      const rs = this.rows.filter(r => r.follow === b.id && r.utc != null).sort((x, y) => x.k - y.k);
      if (b.start_utc != null) o.follows.push({ u0: b.start_utc, u1: b.end_utc, id: b.id, label: b.label, last: rs.length ? rs.at(-1).utc + b.interval_s : null });
      for (const r of rs) {
        // a step's state holds from its moment to the next step's, within the follow (never before its start or after its end)
        const last = o.states.at(-1), u0 = Math.max(r.utc, b.start_utc ?? r.utc), u1 = Math.min(r.utc + b.interval_s, b.end_utc ?? Infinity);
        if (u1 <= u0) continue;
        if (last && last.state === r.state && last.k === r.k - 1 && last.follow === b.id) { last.u1 = u1; last.k = r.k; }
        else o.states.push({ state: r.state, u0, u1, k: r.k, follow: b.id, color: STATES[r.state][2] });
        if (r.state === 'out') continue;
        const shape = r.heading != null ? 'arrow' : r.lat != null || r.pos_px ? 'circle' : 'x';
        o.track.push({ u0: r.utc, shape, bearing: r.heading ?? 0, color: STATES[r.state][2], it: { step: r },
          label: `${b.label} step ${r.k + 1} · ${STATES[r.state][0]}${r.position_part === 'approximate' ? ' · approximate position' : ''}${r.heading != null ? ` · heading ${num(r.heading, 0)}°` : ''}${r.speed_mps != null ? ` · ${fmt.speed(r.speed_mps)}` : ''}${r.flags.length ? ` · ⚑ ${r.flags.join(', ')}` : ''}` });
      }
      for (const x of this.behs.filter(y => y.follow === b.id && y.utc != null))
        o.behs.push({ u0: x.utc, shape: 'diamond', color: this.beh(x.type).color, it: { beh: x }, selected: this.ann.sel === 'b:' + x.id || this.ann.focus === 'b:' + x.id,
          label: `Animal ${x.animal} · ${x.type_name} · ${b.label}${x.step != null ? ` step ${x.step + 1}` : ''} · by ${x.annotator}` });
    }
    return out;
  }
  /** Step positions per animal, for the map. */
  tracks() {
    const out = {};
    for (const r of this.rows) if (r.lat != null) (out[r.animal_id] ??= []).push(r);
    return out;
  }
  /** Timeline feeds from the steps: each animal's heading, and swim speed. */
  feeds() {
    const pts = key => this.rows.filter(r => r[key] != null && r.utc != null).sort((a, b) => a.utc - b.utc)
      .map(r => ({ u: r.utc, v: r[key], color: this.animalColor(r.animal_id), group: r.follow }));
    return [{ k: 'whale_heading', label: () => 'Whale heading (°)', n: 0, fixed: [0, 360], wrap: true, pts: pts('heading') },
      { k: 'whale_speed', label: () => `Swim speed (${unitOf('speed')})`, n: 2, conv: 'speed', off: true, pts: pts('speed_mps') }];
  }
  /** Open a step in its follow, in Annotate › Follow. */
  goRow(r, show = true) { this.ann.lastPicked = 'step'; this.ann.focus = `iv:${r.follow}:${r.k}`; this.open(r.follow, r.k); if (show && this.A.page !== 'follow') this.A.goPage('follow'); }
}
