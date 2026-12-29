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

/** A short message in the corner. `stay` keeps it until it's removed (it is returned). */
export function toast(text, err = false, stay = false) {
  const t = h('div', { class: 'toast' + (err ? ' err' : ''), role: err ? 'alert' : 'status' }, text);
  $('#toasts').append(t);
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
export const dur = s => `${Math.floor(s / 60)}:${p2(Math.floor(s % 60))}`;
export const num = (x, n = 1, unit = '') => x == null ? '–' : x.toFixed(n).replace('-', '−') + unit;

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
  const t = s.utc; let hi = t.findIndex(x => x >= utc);
  if (hi <= 0) return null;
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
  pos: { dd: 'Decimal degrees (47.80022°)', ddm: 'Degrees, decimal minutes (47° 48.013′)', dms: 'Degrees, minutes, seconds (47° 48′ 00.8″)' },
  time: { utc: 'UTC', local: 'Local (the flight’s time zone)' },
};
export const DEFAULT_UNITS = { speed: 'mps', alt: 'm', dist: 'm', pos: 'dd', time: 'utc' };
const FACTOR = {
  speed: { mps: [1, 'm/s', 2], kmh: [3.6, 'km/h', 1], mph: [2.2369363, 'mph', 1], kn: [1.9438445, 'kn', 1] },
  alt: { m: [1, 'm', 1], ft: [3.2808399, 'ft', 0] },
  dist: { m: [1, 'm', 2], cm: [100, 'cm', 0], ft: [3.2808399, 'ft', 1], yd: [1.0936133, 'yd', 2] },
};
export const units = { ...DEFAULT_UNITS, tz: 0 };
/** Take this computer's choice of units, and the open flight's time zone. */
export function setUnits(u, tz) { Object.assign(units, DEFAULT_UNITS, u || {}, { tz: tz || 0 }); }
/** A value in SI as the chosen unit: num and label. kind is speed, alt or dist. */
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
/** A Bezier curve with the clicked points as control points (the same as measure.bezier in Python). */
export function bezier(pts, n = 120) {
  if (pts.length < 3) return pts.map(p => [...p]);
  const k = pts.length - 1, C = [1]; for (let i = 1; i <= k; i++) C.push(C[i - 1] * (k - i + 1) / i);
  return Array.from({ length: n }, (_, j) => { const t = j / (n - 1); let x = 0, y = 0;
    for (let i = 0; i <= k; i++) { const b = C[i] * t ** i * (1 - t) ** (k - i); x += b * pts[i][0]; y += b * pts[i][1]; } return [x, y]; });
}
export const pathLength = pts => pts.slice(1).reduce((a, b, i) => a + Math.hypot(b[0] - pts[i][0], b[1] - pts[i][1]), 0);

/** Where the picture changes most along a ray from p in direction d, between lo and hi pixels out: a guess at an edge.
 *  img: {data, width, height} (an ImageData). Brightness is smoothed over a few pixels first, so glints and ripples count less. */
export function findEdge(img, p, d, lo, hi) {
  const lum = [], sc = img.scale || 1, W = img.raw ? img.raw.width : img.width;
  for (let t = 0; t <= hi; t++) {
    const x = Math.round(p[0] + d[0] * t), y = Math.round(p[1] + d[1] * t);
    if (x < 0 || y < 0 || x >= img.width || y >= img.height) break;
    const i = (Math.floor(y * sc) * W + Math.floor(x * sc)) * 4;
    lum.push(0.299 * img.data[i] + 0.587 * img.data[i + 1] + 0.114 * img.data[i + 2]);
  }
  if (lum.length < lo + 6) return null;
  const k = Math.max(2, Math.round(hi / 60)), sm = lum.map((_, i) => { let s = 0, n = 0; for (let j = Math.max(0, i - k); j <= Math.min(lum.length - 1, i + k); j++) { s += lum[j]; n++; } return s / n; });
  let best = null, bv = 0;
  for (let t = Math.max(lo, k + 1); t < sm.length - k - 1; t++) { const g = Math.abs(sm[t + k] - sm[t - k]); if (g > bv) { bv = g; best = t; } }
  return best;
}
