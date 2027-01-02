// Small helpers shared by every part of the page.
export const $ = (s, el = document) => el.querySelector(s);

/** h('div', {class: 'x', onclick: f}, child, 'text', [more]) makes an element. Text is never read as HTML. */
export function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && !['list', 'form', 'type'].includes(k) && typeof v !== 'string') e[k] = v;
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(3).filter(x => x != null && x !== false));
  return e;
}

/** The flight open in this window: the server works out in full only that flight (and any it already has), so a big project opens quickly. */
export const open = { fid: null };
export async function api(path, body, method) {
  const want = open.fid ? { 'X-Flight': open.fid } : {};
  const r = await fetch('/api/' + path, body === undefined && !method ? { headers: want } :
    { method: method || 'POST', headers: { 'Content-Type': 'application/json', 'X-App': '1', ...want }, body: JSON.stringify(body ?? {}) });
  const data = await r.json().catch(() => ({ error: `The program answered with an error (${r.status}).` }));
  if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
  return data;
}

/** The page messages and dialogs go to: this window's, or the window the Tools pane is popped out into while that one is in
 *  use (see app.js, sideWin). */
export let uiDoc = () => document;
export function setUiDoc(f) { uiDoc = f; }

/** A short message in the corner. `stay` keeps it until it's removed (it is returned). */
export function toast(text, err = false, stay = false) {
  const t = h('div', { class: 'toast' + (err ? ' err' : ''), role: err ? 'alert' : 'status' }, text);
  const doc = uiDoc();
  (doc.getElementById('toasts') || doc.body).append(t);
  if (!stay) setTimeout(() => t.remove(), err ? 9000 : 4500);
  return t;
}

/** Run something for a button: disabled meanwhile, and a problem is shown rather than lost. */
export async function busy(btn, f) {
  if (btn) btn.disabled = true;
  try { return await f(); } catch (e) { toast(e.message, true); } finally { if (btn) btn.disabled = false; }
}

const p2 = n => String(n).padStart(2, '0');
export function clock(utc, tz = 0, ms = 2) {
  if (utc == null) return '–';
  const f = 10 ** ms, d = new Date(Math.round(utc * f) / f * 1000 + tz * 3600e3);
  const s = `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}:${p2(d.getUTCSeconds())}`;
  return ms ? s + '.' + String(d.getUTCMilliseconds()).padStart(3, '0').slice(0, ms) : s;
}
export const day = (utc, tz = 0) => utc == null ? '–' : new Date(utc * 1000 + tz * 3600e3).toISOString().slice(0, 10);
export const zone = tz => 'UTC' + (tz ? (tz < 0 ? '−' : '+') + Math.floor(Math.abs(tz)) + (tz % 1 ? ':30' : '') : '');
/** Where a flight's camera zone (tz_h) came from, in a sentence. */
export const zoneWhy = f => ({
  hand: 'Chosen by hand.',
  srt: 'From the SRT’s clock beside the video’s UTC time.',
  utc: 'The videos’ times are UTC, so this only sets the local time shown.',
  place: 'Local time where the drone took off, on that date.',
  fit: 'The zone that fits the flight log (not local time where the drone took off).',
  picture: 'The log and zone that the picture’s movement follows.',
})[f.tz_from] || 'Worked out when the flight was found.';
export const dur = s => `${Math.floor(s / 60)}:${p2(Math.floor(s % 60))}`;
export const num = (x, n = 1, unit = '') => x == null ? '–' : x.toFixed(n).replace('-', '−') + unit;

// replaceChildren and append write null, undefined and false as the words "null"…, and don't take arrays: here they leave
// them out and take arrays, as h() does, so a child that isn't there is simply not there
for (const name of ['replaceChildren', 'append']) {
  const was = Element.prototype[name];
  Element.prototype[name] = function (...kids) { return was.apply(this, kids.flat(Infinity).filter(k => k != null && k !== false)); };
}

// ------------------------------------------------------------------ camera geometry (the same as app/geo.py; tests compare them)
const MIN_DEPRESSION = Math.sin(3 * Math.PI / 180);
export function toSurface(pose, x, y) {
  const { f, cx, cy, dist: [k1, k2, p1, p2_, k3] } = pose.cam, R = pose.rot;
  const xd = (x - cx) / f, yd = (y - cy) / f;
  let u = xd, v = yd;
  if (k1 || k2 || p1 || p2_ || k3) for (let i = 0; i < 12; i++) {
    const r2 = u * u + v * v, rad = 1 + r2 * (k1 + r2 * (k2 + r2 * k3));
    const nu = (xd - (2 * p1 * u * v + p2_ * (r2 + 2 * u * u))) / rad;
    v = (yd - (p1 * (r2 + 2 * v * v) + 2 * p2_ * nu * v)) / rad; u = nu;   // u first, then v, as in geo.py
  }
  const d = R.map(r => r[0] * u + r[1] * v + r[2]);
  if (pose.height <= 0 || -d[2] / Math.hypot(...d) < MIN_DEPRESSION) return null;
  const e = d[0] / -d[2] * pose.height, n = d[1] / -d[2] * pose.height;
  return { east: e, north: n, lat: pose.lat + n / pose.m_per_deg[0], lon: pose.lon + e / pose.m_per_deg[1] };
}
/** Where a direction (true bearing, elevation) falls in the picture, or null if it's behind the camera. Lens distortion is left out. */
export function directionToPixel(pose, az, el) {
  const a = az * Math.PI / 180, b = el * Math.PI / 180, d = [Math.sin(a) * Math.cos(b), Math.cos(a) * Math.cos(b), Math.sin(b)], R = pose.rot;
  const c = [0, 1, 2].map(j => R[0][j] * d[0] + R[1][j] * d[1] + R[2][j] * d[2]);
  return c[2] <= 0.02 ? null : [pose.cam.f * c[0] / c[2] + pose.cam.cx, pose.cam.f * c[1] / c[2] + pose.cam.cy];
}

/** Where a place on the sea surface appears in the picture, or null if it's behind the camera. Lens distortion is left out. */
export function worldToPixel(pose, lat, lon) {
  const d = [(lon - pose.lon) * pose.m_per_deg[1], (lat - pose.lat) * pose.m_per_deg[0], -pose.height], R = pose.rot;
  const c = [0, 1, 2].map(j => R[0][j] * d[0] + R[1][j] * d[1] + R[2][j] * d[2]);
  return c[2] <= 0 ? null : [pose.cam.f * c[0] / c[2] + pose.cam.cx, pose.cam.f * c[1] / c[2] + pose.cam.cy];
}

/** Camera to east-north-up, as rows (the same as geo.rotation in Python). */
export function rotation(heading, pitch, roll) {
  const r_ = Math.PI / 180, h = heading * r_, p = pitch * r_, r = roll * r_;
  const fwd = [Math.sin(h) * Math.cos(p), Math.cos(h) * Math.cos(p), Math.sin(p)], right = [Math.cos(h), -Math.sin(h), 0];
  const down = [fwd[1] * right[2] - fwd[2] * right[1], fwd[2] * right[0] - fwd[0] * right[2], fwd[0] * right[1] - fwd[1] * right[0]];
  const c0 = right.map((x, i) => x * Math.cos(r) + down[i] * Math.sin(r)), c1 = down.map((x, i) => x * Math.cos(r) - right[i] * Math.sin(r));
  return [0, 1, 2].map(i => [c0[i], c1[i], fwd[i]]);
}
/** A pose worked out in the browser from the flight log (thinned) and a clip's camera: for the map while the video plays,
 *  when there is no time to ask the server for each frame. Close to the server's, not exact: use it only for showing. */
export function logPose(s, utc, cam) {
  if (!s || utc == null || !cam) return null;
  const t = s.utc;
  let lo0 = 0, hi = t.length;                  // the first time at or after utc (by halves: the log can be long)
  while (lo0 < hi) { const mid = (lo0 + hi) >> 1; if (t[mid] < utc) lo0 = mid + 1; else hi = mid; }
  if (hi <= 0 || hi >= t.length) return null;
  const lo = hi - 1, f = (utc - t[lo]) / ((t[hi] - t[lo]) || 1);
  if (t[hi] - t[lo] > 3) return null;
  const v = k => { const a = s[k]?.[lo], b = s[k]?.[hi]; return a == null || b == null ? null : a + (b - a) * f; };
  const ang = k => { const a = s[k]?.[lo], b = s[k]?.[hi]; if (a == null || b == null) return null; const d = ((b - a + 540) % 360) - 180; return (a + d * f + 360) % 360; };
  const lat = v('lat'), lon = v('lon'), height = v('height'), heading = ang('heading'), pitch = v('pitch'), roll = v('roll') ?? 0;
  if ([lat, lon, height, heading, pitch].some(x => x == null)) return null;
  const n = 111132.95 - 559.82 * Math.cos(2 * lat * Math.PI / 180), e = 111412.84 * Math.cos(lat * Math.PI / 180);
  const pose = { position: true, utc, lat, lon, height, heading, pitch, roll, rot: rotation(heading, pitch, roll), cam, m_per_deg: [n, e], approximate: true };
  const fp = [[0, 0], [cam.w, 0], [cam.w, cam.h], [0, cam.h]].map(([x, y]) => toSurface(pose, x, y));
  pose.footprint = fp.every(Boolean) ? fp.map(q => [q.lat, q.lon]) : null;
  return pose;
}

/** The key that goes with arrows and Z: ⌘ on a Mac, Ctrl elsewhere. */
export const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
export const MOD = MAC ? '⌘' : 'Ctrl';

// ------------------------------------------------------------------ units for the screen (exports are always SI and UTC)
export const UNIT_CHOICES = {
  speed: { mps: 'm/s', kmh: 'km/h', mph: 'mph', kn: 'kn (knots)' },
  alt: { m: 'm', ft: 'ft' },
  dist: { m: 'm', cm: 'cm', ft: 'ft', yd: 'yd' },
  far: { m: 'm', km: 'km', yd: 'yd', nmi: 'nmi (nautical miles)', mi: 'mi (miles)' },
  pos: { dd: 'Decimal degrees (47.80022°)', ddm: 'Degrees, decimal minutes (47° 48.013′)', dms: 'Degrees, minutes, seconds (47° 48′ 00.8″)' },
  time: { utc: 'UTC', local: 'Local (the flight’s time zone)' },
};
export const DEFAULT_UNITS = { speed: 'mps', alt: 'm', dist: 'm', far: 'm', pos: 'dd', time: 'utc' };
const FACTOR = {
  speed: { mps: [1, 'm/s', 2], kmh: [3.6, 'km/h', 1], mph: [2.2369363, 'mph', 1], kn: [1.9438445, 'kn', 1] },
  alt: { m: [1, 'm', 1], ft: [3.2808399, 'ft', 0] },
  dist: { m: [1, 'm', 2], cm: [100, 'cm', 0], ft: [3.2808399, 'ft', 1], yd: [1.0936133, 'yd', 2] },
  far: { m: [1, 'm', 0], km: [0.001, 'km', 3], yd: [1.0936133, 'yd', 0], nmi: [1 / 1852, 'nmi', 3], mi: [1 / 1609.344, 'mi', 3] },
};
export const units = { ...DEFAULT_UNITS, tz: 0 };
/** Take this computer's choice of units, and the open flight's time zone. */
export function setUnits(u, tz) { Object.assign(units, DEFAULT_UNITS, u || {}, { tz: tz || 0 }); }
/** A value in SI as the chosen unit: num and label. kind is speed, alt, dist (short distances: the animal, positions' uncertainty)
 *  or far (long distances: the vessel, the map's ruler and grid). */
export const conv = (kind, v) => v == null ? null : v * FACTOR[kind][units[kind]][0];
export const unitOf = kind => FACTOR[kind][units[kind]][1];
const show = (kind, v, n) => { const [k, u, d] = FACTOR[kind][units[kind]]; return v == null ? '–' : num(v * k, n ?? d, ' ' + u); };
function angle(x, pos, neg, style) {
  const h = x >= 0 ? pos : neg, a = Math.abs(x);
  if (style === 'ddm') { const d = Math.floor(a), m = (a - d) * 60; return `${d}° ${m.toFixed(3).padStart(6, '0')}′ ${h}`; }
  const d = Math.floor(a), mm = (a - d) * 60, m = Math.floor(mm), s = (mm - m) * 60;
  return `${d}° ${String(m).padStart(2, '0')}′ ${s.toFixed(1).padStart(4, '0')}″ ${h}`;
}
export const fmt = {
  speed: (v, n) => show('speed', v, n),
  alt: (v, n) => show('alt', v, n),
  dist: (v, n) => show('dist', v, n),
  far: (v, n) => show('far', v, n),
  pos: (lat, lon) => lat == null ? '–' : units.pos === 'dd' ? `${lat.toFixed(6)}, ${lon.toFixed(6)}` : `${angle(lat, 'N', 'S', units.pos)}, ${angle(lon, 'E', 'W', units.pos)}`,
  /** A time of day in the chosen zone. */
  time: (utc, ms = 2) => clock(utc, units.time === 'local' ? units.tz : 0, ms),
  /** The chosen zone's name, for headings and labels. */
  zone: () => units.time === 'local' ? `Local (${zone(units.tz)})` : 'UTC',
  zoneShort: () => units.time === 'local' ? zone(units.tz) : 'UTC',
};

// ------------------------------------------------------------------ along a line of pixels (the same as annotations.along in Python)
/** The point a share f of the way along a line of pixels, and the unit normal there (to the left of the direction of travel). */
export function along(pts, f) {
  const seg = pts.slice(1).map((b, i) => Math.hypot(b[0] - pts[i][0], b[1] - pts[i][1]));
  let want = f * seg.reduce((a, b) => a + b, 0);
  for (let i = 0; i < seg.length; i++) {
    const a = pts[i], b = pts[i + 1], s = seg[i];
    if (want <= s || i === seg.length - 1) {
      const t = s ? Math.min(1, want / s) : 0, dx = (b[0] - a[0]) / (s || 1), dy = (b[1] - a[1]) / (s || 1);
      return [[a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])], [dy, -dx]];
    }
    want -= s;
  }
  return [pts.at(-1), [0, 0]];
}
/** A smooth curve through every point (centripetal Catmull-Rom: no loops or overshoot), as a dense polyline; the same as
 *  measure.spline in Python. Point i of `pts` is at index i * per of the result. */
export function spline(pts, per = 0) {
  if (pts.length < 3) return pts.map(p => [...p]);
  per = per || Math.max(4, Math.floor(120 / (pts.length - 1)));
  const P = pts.map(p => [+p[0], +p[1]]), ext = [[2 * P[0][0] - P[1][0], 2 * P[0][1] - P[1][1]], ...P, [2 * P.at(-1)[0] - P.at(-2)[0], 2 * P.at(-1)[1] - P.at(-2)[1]]];
  const lerp = (a, b, ta, tb, t) => [(tb - t) / (tb - ta) * a[0] + (t - ta) / (tb - ta) * b[0], (tb - t) / (tb - ta) * a[1] + (t - ta) / (tb - ta) * b[1]];
  const out = [];
  for (let i = 1; i < ext.length - 2; i++) {
    const [p0, p1, p2, p3] = [ext[i - 1], ext[i], ext[i + 1], ext[i + 2]], d = (a, b) => Math.max(Math.hypot(b[0] - a[0], b[1] - a[1]), 1e-9) ** 0.5;
    const t0 = 0, t1 = t0 + d(p0, p1), t2 = t1 + d(p1, p2), t3 = t2 + d(p2, p3);
    for (let j = 0; j < per; j++) {
      const t = t1 + (t2 - t1) * j / per, a1 = lerp(p0, p1, t0, t1, t), a2 = lerp(p1, p2, t1, t2, t), a3 = lerp(p2, p3, t2, t3, t);
      out.push(lerp(lerp(a1, a2, t0, t2, t), lerp(a2, a3, t1, t3, t), t1, t2, t));
    }
  }
  out.push([...P.at(-1)]);
  return out;
}
/** How far along a polyline (0 to 1) the point nearest p is. */
export function fractionAlong(pts, p) {
  let best = 0, bd = Infinity, run = 0;
  const total = pathLength(pts) || 1;
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1], dx = b[0] - a[0], dy = b[1] - a[1], s2 = dx * dx + dy * dy, s = Math.sqrt(s2);
    const t = s2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / s2)) : 0;
    const d = Math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1]);
    if (d < bd) { bd = d; best = (run + t * s) / total; }
    run += s;
  }
  return best;
}
export const pathLength = pts => pts.slice(1).reduce((a, b, i) => a + Math.hypot(b[0] - pts[i][0], b[1] - pts[i][1]), 0);


/** The survey vessel at UTC u, from its track ({utc, lat, lon, gap_s}): position interpolated between fixes (not across a gap),
 *  and course over ground along that stretch (null if it barely moved). Null outside the track or in a gap. */
export function vesselAt(tr, u) {
  const T = tr?.utc; if (!T?.length || u == null || u < T[0] || u > T.at(-1)) return null;
  let a = 0, b = T.length - 1; while (b - a > 1) { const m = (a + b) >> 1; T[m] <= u ? a = m : b = m; }
  if (T[b] - T[a] > tr.gap_s) return null;
  const f = T[b] > T[a] ? (u - T[a]) / (T[b] - T[a]) : 0, lat = tr.lat[a] + f * (tr.lat[b] - tr.lat[a]), lon = tr.lon[a] + f * (tr.lon[b] - tr.lon[a]);
  const n = 111132.95, e = 111412.84 * Math.cos(lat * Math.PI / 180), dx = (tr.lon[b] - tr.lon[a]) * e, dy = (tr.lat[b] - tr.lat[a]) * n;
  return { lat, lon, course: Math.hypot(dx, dy) > 1 ? (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360 : null };
}
/** The vessel's track split at its gaps: lists of [lat, lon]. */
export function vesselSegments(tr) {
  const out = []; let cur = [];
  tr?.utc?.forEach((u, i) => { if (i && u - tr.utc[i - 1] > tr.gap_s) { if (cur.length) out.push(cur); cur = []; } cur.push([tr.lat[i], tr.lon[i]]); });
  if (cur.length) out.push(cur);
  return out;
}

// ------------------------------------------------------------------ info buttons
let tipEl = null, pinned = null;
function showTip(btn) {
  // in the window the button is in (the Tools pane can be in a window of its own)
  const doc = btn.ownerDocument, win = doc.defaultView, { innerWidth, innerHeight } = win;
  if (!tipEl || tipEl.ownerDocument !== doc) { tipEl?.remove(); tipEl = h('div', { class: 'info-tip', role: 'tooltip', id: 'info-tip' }); doc.body.append(tipEl); }
  tipEl.replaceChildren(...[btn._tip].flat());
  tipEl.style.display = 'block';
  const r = btn.getBoundingClientRect(), w = Math.min(340, innerWidth - 16);
  tipEl.style.maxWidth = w + 'px';
  const tw = tipEl.offsetWidth, th = tipEl.offsetHeight;
  tipEl.style.left = Math.max(8, Math.min(r.left, innerWidth - tw - 8)) + 'px';
  tipEl.style.top = (r.bottom + 6 + th > innerHeight ? Math.max(8, r.top - th - 6) : r.bottom + 6) + 'px';
  btn.setAttribute('aria-describedby', 'info-tip');
}
function hideTip(btn) { if (pinned === btn) return; if (tipEl) tipEl.style.display = 'none'; btn?.removeAttribute('aria-describedby'); }
addEventListener('pointerdown', e => { if (pinned && !e.target.closest?.('.info, .info-tip')) { const b = pinned; pinned = null; hideTip(b); } }, true);
addEventListener('keydown', e => { if (e.key === 'Escape' && pinned) { const b = pinned; pinned = null; hideTip(b); } });
/** A small ⓘ button that shows `text` (a string or elements) while hovered or focused; a click keeps it open. */
export function info(text, label = 'More about this') {
  const b = h('button', { type: 'button', class: 'info', 'aria-label': label,
    onmouseenter: () => showTip(b), onmouseleave: () => hideTip(b), onfocus: () => showTip(b), onblur: () => hideTip(b),
    onclick: e => { e.preventDefault(); e.stopPropagation(); if (pinned === b) { pinned = null; hideTip(b); } else { const old = pinned; pinned = b; if (old) old.removeAttribute('aria-describedby'); showTip(b); } } }, 'i');
  b._tip = text;
  return b;
}
