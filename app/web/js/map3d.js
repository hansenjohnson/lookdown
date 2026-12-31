// The map in 3D: the drone's path at its height above a flat sea, the camera's view down to the water, and the
// whales' steps, behaviors and measurements on the surface. For checking geometry: where the camera was and what it
// saw. Distances are better judged on the 2D map. Works with no internet (three.js is in vendor/).
/* global THREE, topojson */
import { fmt, vesselAt, vesselSegments } from './util.js';

let loading = null;
/** three.js is only loaded the first time 3D is shown. */
export function loadThree() {
  if (window.THREE?.OrbitControls) return Promise.resolve();
  const add = src => new Promise((ok, bad) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = () => bad(new Error(`${src} didn't load`)); document.head.append(s); });
  return loading ??= add('/static/vendor/three/three.min.js').then(() => add('/static/vendor/three/OrbitControls.js'));
}

const C = { bg: 0xe9f1f7, sea: 0xd6e7f3, grid: 0xb3cfe4, land: 0x8a8570, track: 0x6b8fa3, clip: 0x0b5f86, drone: 0xb03a2e,
  ray: 0xc2571a, foot: 0xc2571a, drop: 0x9fb2c2, cursor: 0xc2571a, start: 0x2e8b57, end: 0x8b2e2e, vessel: 0x6c3483 };
const SAMPLES = 12;         // points along each edge of the frame, for the part of the view that reaches the water
const FAR = 3;              // a ray that misses the water is drawn this many camera heights long
/** What can be shown, each on its own. */
export const LAYERS_3D = [['track', 'Flight path'], ['drops', 'Altitude lines'], ['ends', 'Start and end'], ['view', 'Camera view'],
  ['marks', 'Annotations'], ['vessel', 'Vessel'], ['grid', 'Grid'], ['coast', 'Coastline']];
const BOAT = { length: 15, beam: 5, hull: 2, height: 5 };          // the survey vessel in 3D, meters: hull above the water, and to the cabin's top
const PX = { mark: 7, arrow: 30, blow: 32, other: 9, drone: 18, cursor: 9, end: 11, vessel: 26 };       // sizes on screen, in pixels, at any zoom

export class Map3D {
  constructor(el, onpick, onUTC, opts = {}) {
    this.el = el; this.onpick = onpick; this.onUTC = onUTC; this.follow = false; this.onChange = opts.onChange || (() => {});
    this.layers = Object.fromEntries(LAYERS_3D.map(([k]) => [k, opts.layers?.[k] ?? true]));
    this.orient = opts.orient || 'free';
    // an opaque canvas, drawn into a buffer that is kept: some Macs show a see-through WebGL canvas as blank
    this.R = new THREE.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true, powerPreference: 'default' });
    this.R.setClearColor(C.bg, 1);
    this.R.setPixelRatio(Math.min(2, devicePixelRatio));
    el.append(this.R.domElement);
    Object.assign(this.R.domElement.style, { width: '100%', height: '100%', display: 'block' });
    this.R.domElement.addEventListener('webglcontextlost', e => { e.preventDefault(); this.fail('The graphics card stopped drawing the 3D view (WebGL context lost). It will try again.'); });
    this.R.domElement.addEventListener('webglcontextrestored', () => { this.err.hidden = true; if (this.s) this.setFlight(this.s, this.clips); if (this.marks) this.setMarks(this.marks); this.at(this.pose); });
    this.S = new THREE.Scene();
    this.cam = new THREE.PerspectiveCamera(45, 1, 0.5, 20000);
    this.cam.up.set(0, 0, 1);                       // x east, y north, z up: meters from the flight's first position
    this.ctl = new THREE.OrbitControls(this.cam, this.R.domElement);
    this.ctl.maxPolarAngle = Math.PI * 0.495; this.ctl.screenSpacePanning = false;
    this.ctl.addEventListener('change', () => this.render());
    this.ctl.addEventListener('start', () => { if (this.follow) this.onDrag?.(); });
    this.S.add(new THREE.AmbientLight(0xffffff, 0.85));
    const sun = new THREE.DirectionalLight(0xffffff, 0.5); sun.position.set(200, -300, 600); this.S.add(sun);
    this.G = {};
    for (const k of ['sea', 'grid', 'coast', 'track', 'drops', 'ends', 'marks', 'vessel', 'boat', 'drone', 'view']) { this.G[k] = new THREE.Group(); this.S.add(this.G[k]); }
    this.sized = [];       // objects kept the same size on screen: [object, pixels]
    this.pickable = [];
    this.overlay();
    this.ray = new THREE.Raycaster(); this.ray.params.Line.threshold = 2;
    const dom = this.R.domElement;
    dom.addEventListener('pointermove', e => this.hover(e));
    dom.addEventListener('pointerdown', e => { this.downAt = [e.clientX, e.clientY]; });
    dom.addEventListener('pointerup', e => { if (this.downAt && Math.hypot(e.clientX - this.downAt[0], e.clientY - this.downAt[1]) < 4) this.click(e); });
    dom.addEventListener('pointerleave', () => { this.tip.hidden = true; });
    try { const gl = this.R.getContext(), x = gl.getExtension('WEBGL_debug_renderer_info'); this.gpu = x ? gl.getParameter(x.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER); } catch { this.gpu = '?'; }
    new ResizeObserver(() => this.size()).observe(el);
    this.showLayers(); this.size();
  }
  // ------------------------------------------------------------ the controls on the view
  overlay() {
    const el = this.el, mk = (tag, cls, html = '') => { const x = document.createElement(tag); x.className = cls; x.innerHTML = html; return x; };
    this.tip = mk('div', 'map3d-tip'); this.tip.hidden = true;
    this.compass = mk('div', 'map3d-compass', '<svg viewBox="0 0 24 24" width="28" height="28"><path d="M12 2 L17 20 L12 16 L7 20 Z" fill="#b03a2e" stroke="#fff" stroke-width="1.2"/></svg>');
    this.compass.title = 'North';
    this.note = mk('div', 'map3d-note');
    this.err = mk('div', 'map3d-err'); this.err.hidden = true;
    const btn = (label, title, f) => { const b = mk('button', 'map3d-b', label); b.type = 'button'; b.title = title; b.setAttribute('aria-label', title); b.onclick = e => { e.stopPropagation(); f(); }; return b; };
    const pad = mk('div', 'map3d-pad');
    pad.append(
      btn('⟲', 'Turn left', () => this.turn(-15)), btn('▲', 'Pan up', () => this.pan(0, 1)), btn('⟳', 'Turn right', () => this.turn(15)),
      btn('◀', 'Pan left', () => this.pan(-1, 0)), btn('⌂', 'Whole flight', () => this.home()), btn('▶', 'Pan right', () => this.pan(1, 0)),
      btn('⤒', 'Tilt toward looking down', () => this.tilt(-10)), btn('▼', 'Pan down (toward you)', () => this.pan(0, -1)), btn('⤓', 'Tilt toward the horizon', () => this.tilt(10)),
      btn('+', 'Zoom in', () => this.zoom(1 / 1.4)), btn('⊙', 'Look straight down', () => this.topDown()), btn('−', 'Zoom out', () => this.zoom(1.4)));
    const bar = mk('div', 'map3d-bar');
    this.orientSel = mk('select', 'map3d-sel', '<option value="free">Free</option><option value="north">North up</option><option value="heading">Heading up</option>');
    this.orientSel.title = 'Which way is up on the screen: free to turn, north up, or the drone\'s heading up (with Follow drone, as from behind it)';
    this.orientSel.setAttribute('aria-label', 'Orientation');
    this.orientSel.value = this.orient;
    this.orientSel.onchange = () => this.setOrient(this.orientSel.value);
    const lb = btn('Layers ▾', 'What the 3D view shows', () => { this.lpanel.hidden = !this.lpanel.hidden; });
    lb.classList.add('wide');
    this.lpanel = mk('div', 'map3d-layers'); this.lpanel.hidden = true;
    for (const [k, n] of LAYERS_3D) {
      const lab = mk('label', ''), cb = mk('input', ''); cb.type = 'checkbox'; cb.checked = this.layers[k];
      cb.onchange = () => { this.layers[k] = cb.checked; this.showLayers(); this.onChange({ layers: this.layers }); };
      lab.append(cb, document.createTextNode(' ' + n)); this.lpanel.append(lab);
    }
    bar.append(this.orientSel, lb);
    el.append(this.tip, this.compass, this.note, this.err, bar, this.lpanel, pad);
  }
  showLayers() { for (const [k] of LAYERS_3D) this.G[k].visible = this.layers[k]; this.G.sea.visible = true; this.G.boat.visible = this.layers.vessel; this.render(); }
  setOrient(o) { this.orient = o; this.orientSel.value = o; this.applyOrient(); this.onChange({ orient: o }); }
  /** North up or heading up: the turn is held (tilting and zooming still work). OrbitControls measures its azimuth
   *  as atan2(east, -north) of the camera from the target: 0 is looking north from the south; looking along a heading h is −h. */
  applyOrient() {
    const c = this.ctl;
    if (this.orient === 'free') { c.minAzimuthAngle = -Infinity; c.maxAzimuthAngle = Infinity; }
    else {
      const h = this.orient === 'heading' ? (this.pose?.heading ?? 0) : 0;
      let a = -h * Math.PI / 180; a = Math.atan2(Math.sin(a), Math.cos(a));
      c.minAzimuthAngle = c.maxAzimuthAngle = a;
    }
    c.update(); this.render();
  }
  offset() { return new THREE.Vector3().subVectors(this.cam.position, this.ctl.target); }
  turn(deg) {
    if (this.orient !== 'free') this.setOrient('free');
    const o = this.offset().applyAxisAngle(new THREE.Vector3(0, 0, 1), -deg * Math.PI / 180);
    this.cam.position.copy(this.ctl.target).add(o); this.ctl.update();
  }
  tilt(deg) {
    const o = this.offset(), d = o.length(), hz = Math.hypot(o.x, o.y) || 1e-6;
    let pol = Math.atan2(hz, o.z) + deg * Math.PI / 180;
    pol = Math.max(0.01, Math.min(this.ctl.maxPolarAngle, pol));
    const k = Math.sin(pol) * d / hz;
    this.cam.position.set(this.ctl.target.x + o.x * k, this.ctl.target.y + o.y * k, this.ctl.target.z + Math.cos(pol) * d); this.ctl.update();
  }
  zoom(f) { const o = this.offset().multiplyScalar(f); this.cam.position.copy(this.ctl.target).add(o); this.ctl.update(); }
  /** Move along the sea: right/left and away/toward as seen on screen, a fifth of the way across. */
  pan(dx, dy) {
    const o = this.offset(), az = Math.atan2(-o.x, -o.y), step = Math.max(5, o.length() * 0.2);
    const right = new THREE.Vector3(Math.cos(az), -Math.sin(az), 0), fwd = new THREE.Vector3(Math.sin(az), Math.cos(az), 0);
    const m = right.multiplyScalar(dx * step).add(fwd.multiplyScalar(dy * step));
    this.ctl.target.add(m); this.cam.position.add(m); this.ctl.update();
    if (this.follow) this.onDrag?.();
  }
  topDown() { const o = this.offset(), d = o.length(); this.cam.position.set(this.ctl.target.x, this.ctl.target.y - d * 0.01, this.ctl.target.z + d); this.ctl.update(); }

  get shown() { return !this.el.hidden && this.el.clientWidth > 0; }
  size() { const w = this.el.clientWidth, h = this.el.clientHeight; if (!w || !h) return; this.R.setSize(w, h, false); this.cam.aspect = w / h; this.cam.updateProjectionMatrix(); this.render(); }
  /** Draw on the next frame (only once, however many changes come in). */
  render() {
    if (this.queued || !this.shown) return;
    this.queued = true;
    requestAnimationFrame(() => {
      this.queued = false;
      try {
        const o = this.offset(), a = Math.atan2(o.x, o.y);
        this.compass.firstChild.style.transform = `rotate(${(a * 180 / Math.PI + 180).toFixed(1)}deg)`;
        if (![this.cam.position.x, this.cam.position.y, this.cam.position.z].every(Number.isFinite)) throw new Error('the view lost its place');
        // marks keep their size on screen at any zoom
        const H = this.el.clientHeight || 400, k = 2 * Math.tan(this.cam.fov * Math.PI / 360) / H, w = new THREE.Vector3();
        // (an object with a size of its own, `real` meters across, is drawn at that size, and never smaller than px on screen)
        for (const [obj, px, real] of this.sized) { obj.getWorldPosition(w); const s = px * k * w.distanceTo(this.cam.position); obj.scale.setScalar(real ? Math.max(1, s / real) : Math.max(1e-3, s)); }
        this.R.render(this.S, this.cam);
        const gl = this.R.getContext();
        if (gl.isContextLost()) throw new Error('WebGL context lost');
      } catch (e) { this.fail(e.message); }
    });
  }
  /** Say what went wrong, on the view itself, rather than leave it blank. */
  fail(msg) {
    console.error('3D map:', msg);
    this.err.hidden = false;
    this.err.textContent = `The 3D view couldn't draw: ${msg}. Graphics: ${this.gpu || '?'}. Press 3D to go back to the flat map.`;
  }
  /** Run one step of building the scene, showing any error on the view. */
  safe(f) { try { f(); } catch (e) { this.fail(e.message || String(e)); } }

  // ------------------------------------------------------------ positions: meters east and north of the origin
  setOrigin(lat, lon) {
    this.o = { lat, lon, n: 111132.95 - 559.82 * Math.cos(2 * lat * Math.PI / 180), e: 111412.84 * Math.cos(lat * Math.PI / 180) };
  }
  xy(lat, lon) { return [(lon - this.o.lon) * this.o.e, (lat - this.o.lat) * this.o.n]; }
  v(lat, lon, z = 0) { const [x, y] = this.xy(lat, lon); return new THREE.Vector3(x, y, z); }
  clear(g) {
    for (const c of [...g.children]) { g.remove(c); c.traverse(o => { o.geometry?.dispose(); o.material?.map?.dispose(); o.material?.dispose?.(); }); }
    const inScene = o => { while (o.parent) o = o.parent; return o === this.S; };
    this.pickable = this.pickable.filter(inScene); this.sized = this.sized.filter(([o]) => inScene(o));
  }
  line(pts, color, opts = {}) {
    return new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color, transparent: opts.opacity != null, opacity: opts.opacity ?? 1 }));
  }
  /** A mark kept `px` pixels across on screen, in group g; geometry is made at unit size. */
  keep(obj, px, g, it, label) {
    g.add(obj); this.sized.push([obj, px]);
    if (it || label) { obj.traverse(o => { o.userData = { it, label }; }); obj.traverse(o => { if (o.isMesh) this.pickable.push(o); }); }
    return obj;
  }
  // ------------------------------------------------------------ the flight
  setFlight(s, clips) {
    this.s = s; this.clips = clips;
    for (const g of Object.values(this.G)) this.clear(g);
    const i0 = s?.lat?.findIndex((x, i) => x != null && s.lon[i] != null) ?? -1;
    if (i0 < 0) { this.o = null; this.note.textContent = 'No positions in the flight log: nothing to show in 3D.'; return this.render(); }
    this.setOrigin(s.lat[i0], s.lon[i0]);
    const P = s.lat.map((a, i) => a == null || s.lon[i] == null ? null : this.v(a, s.lon[i], Math.max(0, s.height?.[i] ?? 0)));
    const ok = P.filter(Boolean);
    const box = new THREE.Box3().setFromPoints(ok), span = Math.max(200, box.max.x - box.min.x, box.max.y - box.min.y);
    this.span = span; this.box = box;
    // the sea: flat, with a grid at a round spacing
    const size = span * 2.2, cx = (box.min.x + box.max.x) / 2, cy = (box.min.y + box.max.y) / 2;
    const sea = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshBasicMaterial({ color: C.sea, transparent: true, opacity: 0.9, side: THREE.DoubleSide, depthWrite: false }));
    sea.position.set(cx, cy, -0.05); this.G.sea.add(sea); this.sea = sea;
    const step = [10, 20, 50, 100, 200, 500, 1000, 2000].find(x => size / x <= 40) || 5000;
    this.note.textContent = `Grid squares ${fmt.far(step)}`;
    const gpts = [], x0 = Math.floor((cx - size / 2) / step) * step, y0 = Math.floor((cy - size / 2) / step) * step;
    for (let x = x0; x <= cx + size / 2; x += step) gpts.push(new THREE.Vector3(x, cy - size / 2, 0), new THREE.Vector3(x, cy + size / 2, 0));
    for (let y = y0; y <= cy + size / 2; y += step) gpts.push(new THREE.Vector3(cx - size / 2, y, 0), new THREE.Vector3(cx + size / 2, y, 0));
    this.G.grid.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(gpts), new THREE.LineBasicMaterial({ color: C.grid, transparent: true, opacity: 0.8 })));
    this.coast(cx, cy, size);
    // the whole flight, then this clip's part of it thicker
    const segs = []; let cur = [];
    for (const p of P) { if (p) cur.push(p); else if (cur.length) { segs.push(cur); cur = []; } }
    if (cur.length) segs.push(cur);
    for (const sg of segs) { const l = this.line(sg, C.track); l.userData.track = true; this.G.track.add(l); this.pickable.push(l); }
    this.drops(P);
    this.ends(P);
    for (const seg of vesselSegments(s.vessel?.track)) this.G.vessel.add(this.line(seg.map(([a, b]) => this.v(a, b, 0.3)), C.vessel));
    if (this.vesselU != null) this.vesselAt(this.vesselU);
    if (!this.viewed) this.home();
    this.render();
  }
  /** Lines straight down from the drone to the sea every so often, so its height reads at a glance. */
  drops(P) {
    const s = this.s, every = Math.max(5, Math.round((s.utc.at(-1) - s.utc[0]) / 60)), pts = [];
    let last = -Infinity;
    P.forEach((p, i) => { if (p && s.utc[i] - last >= every) { pts.push(p, new THREE.Vector3(p.x, p.y, 0)); last = s.utc[i]; } });
    this.G.drops.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: C.drop, transparent: true, opacity: 0.6 })));
  }
  /** Where the flight began and ended: a disc on the sea, and a post up to the drone. */
  ends(P) {
    const s = this.s, iA = P.findIndex(Boolean), iB = P.length - 1 - [...P].reverse().findIndex(Boolean);
    for (const [i, name, color] of [[iA, 'Start', C.start], [iB, 'End', C.end]]) {
      const p = P[i]; if (!p) continue;
      const tip = `${name} of the flight log, ${fmt.time(s.utc[i], 0)}`;
      this.G.ends.add(this.line([new THREE.Vector3(p.x, p.y, 0), p], color));
      const disc = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.5, 0.12, 20), new THREE.MeshLambertMaterial({ color }));
      disc.rotation.x = Math.PI / 2; disc.position.set(p.x, p.y, 0.1); this.keep(disc, PX.end, this.G.ends, null, tip);
    }
  }
  /** Coastlines near the flight, from the same offline data as the 2D map. */
  coast(cx, cy, size) {
    const add = t => {
      const f = topojson.feature(t, t.objects.land), half = size / 2, pts = [];
      const rings = f.features.flatMap(ft => ft.geometry.type === 'Polygon' ? ft.geometry.coordinates : ft.geometry.coordinates.flat());
      for (const ring of rings) for (let i = 1; i < ring.length; i++) {
        const [ax, ay] = this.xy(ring[i - 1][1], ring[i - 1][0]), [bx, by] = this.xy(ring[i][1], ring[i][0]);
        if (Math.abs(ax - cx) < half * 3 && Math.abs(ay - cy) < half * 3) pts.push(new THREE.Vector3(ax, ay, 0.1), new THREE.Vector3(bx, by, 0.1));
      }
      if (pts.length) { this.G.coast.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: C.land }))); this.render(); }
    };
    if (Map3D.land) return add(Map3D.land);
    fetch('/static/vendor/land-10m.json').then(r => r.json()).then(t => { Map3D.land = t; if (this.o) add(t); }).catch(() => {});
  }
  /** Back to a view of the whole flight, from the south-west and above (or as North/Heading up holds it). */
  home() {
    if (!this.box) return;
    const b = this.box, c = new THREE.Vector3((b.min.x + b.max.x) / 2, (b.min.y + b.max.y) / 2, 0), d = this.span * 1.1;
    this.ctl.target.copy(c); this.cam.position.set(c.x - d * 0.6, c.y - d * 0.9, d * 0.7); this.ctl.update(); this.viewed = true; this.applyOrient();
  }
  /** Close in on the drone and what it sees, from behind it. */
  closeIn() {
    const p = this.pos; if (!p) return;
    const h = Math.max(20, p.z), hd = (this.pose?.heading || 0) * Math.PI / 180;
    this.ctl.target.set(p.x + Math.sin(hd) * h, p.y + Math.cos(hd) * h, 0);
    this.cam.position.set(p.x - Math.sin(hd) * h * 1.6, p.y - Math.cos(hd) * h * 1.6, h * 2.2);
    this.ctl.update(); this.applyOrient();
  }

  // ------------------------------------------------------------ annotations
  setMarks(data) {
    this.marks = data; if (!this.o) return;
    this.clear(this.G.marks);
    const col = c => new THREE.Color(c).getHex();
    // a pale color (a blow's light blue, say) is lost against the sea: darkened for 3D
    const deep = c => { const x = new THREE.Color(c), l = 0.2126 * x.r + 0.7152 * x.g + 0.0722 * x.b; return l > 0.6 ? x.lerp(new THREE.Color(0x14324a), 0.45).getHex() : x.getHex(); };
    const ball = (p, color, px, it, label) => this.keep(new THREE.Mesh(new THREE.SphereGeometry(0.5, 14, 10), new THREE.MeshLambertMaterial({ color })), px, this.G.marks, it, label).position.copy(p);
    for (const t of data.steps || []) {
      const pts = t.pts.filter(p => p.utc != null && p.lat != null).sort((a, b) => a.utc - b.utc);
      if (pts.length > 1) this.G.marks.add(this.line(pts.map(p => this.v(p.lat, p.lon, 0.15)), col(t.color)));
      for (const p of pts) {
        const at = this.v(p.lat, p.lon, 0.2), c = col(p.color || t.color);
        const label = `${p.label} step ${p.k + 1}, ${p.state === 'below' ? 'below' : 'above'} water${p.approx ? ', approximate' : ''}${p.heading != null ? `, heading ${p.heading.toFixed(0)}°` : ''}`;
        if (p.heading != null) {
          const hd = p.heading * Math.PI / 180;
          const a = new THREE.ArrowHelper(new THREE.Vector3(Math.sin(hd), Math.cos(hd), 0), new THREE.Vector3(), 1, c, 0.45, 0.36);
          a.position.copy(at); this.keep(a, PX.arrow, this.G.marks, p.it, label);
        } else ball(at, c, p.approx ? PX.mark * 0.7 : PX.mark, p.it, label);
      }
    }
    for (const b of data.behs || []) {
      const at = this.v(b.lat, b.lon, 0), color = deep(b.color), label = `${b.animal}: ${b.name}`;
      if (b.type === 'blow') {
        const g = new THREE.Group(), m = new THREE.Mesh(new THREE.ConeGeometry(0.32, 1, 16), new THREE.MeshLambertMaterial({ color, transparent: true, opacity: 0.85 }));
        m.rotation.x = -Math.PI / 2; m.position.z = 0.5; g.add(m);              // point on the sea, wide end up, like a plume
        const rim = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 30), new THREE.LineBasicMaterial({ color: 0x14324a }));
        rim.rotation.x = -Math.PI / 2; rim.position.z = 0.5; g.add(rim); g.position.copy(at); this.keep(g, PX.blow, this.G.marks, b.it, label);
      } else {
        const g = new THREE.Group(), m = new THREE.Mesh(new THREE.OctahedronGeometry(0.5), new THREE.MeshLambertMaterial({ color }));
        m.position.z = 1.1; g.add(m); g.position.copy(at); this.keep(g, PX.other, this.G.marks, b.it, label);
      }
    }
    for (const l of data.lines || []) {
      const pts = l.pts.filter(Boolean).map(q => this.v(q.lat, q.lon, 0.3)), color = col(l.color), label = `${l.animal} ${l.name}`.trim();
      if (pts.length < 2) continue;
      const ln = this.line(pts, color); ln.userData = { it: l.it, label }; this.G.marks.add(ln); this.pickable.push(ln);
      for (const q of [pts[0], pts.at(-1)]) ball(q, color, PX.mark * 0.8, l.it, label);
    }
    this.render();
  }

  // ------------------------------------------------------------ now: the drone, and the camera's view down to the sea
  /** pose: the viewer's pose (with the camera's pointing), one worked out from the log while playing, or just
   *  {lat, lon, heading, height}. */
  at(pose) {
    this.pose = pose; if (!this.o || !this.shown) return;          // drawn when shown again
    this.clear(this.G.drone); this.clear(this.G.view); this.curMesh = null;          // (the cursor was in the drone's group)
    if (!pose || pose.lat == null) { this.pos = null; return this.render(); }
    const z = Math.max(0, pose.height ?? 0), p = this.v(pose.lat, pose.lon, z);
    this.pos = p;
    const body = new THREE.Group(), cone = new THREE.Mesh(new THREE.ConeGeometry(0.35, 1, 3), new THREE.MeshLambertMaterial({ color: C.drone }));
    body.add(cone); body.rotation.z = -(pose.heading || 0) * Math.PI / 180; body.position.copy(p);
    this.keep(body, PX.drone, this.G.drone, null, `Drone, ${fmt.alt(z)} up`);
    if (pose.rot && pose.cam) this.view(pose, p);
    else this.G.view.add(this.line([p, new THREE.Vector3(p.x, p.y, 0)], C.ray));
    if (this.follow) {
      const d = this.offset(), hd = (pose.heading || 0) * Math.PI / 180, ahead = Math.max(10, z);
      this.ctl.target.set(p.x + Math.sin(hd) * ahead, p.y + Math.cos(hd) * ahead, 0); this.cam.position.copy(this.ctl.target).add(d);
    }
    if (this.orient === 'heading') this.applyOrient(); else if (this.follow) this.ctl.update();
    if (this.mark) this.cursor(this.mark);
    this.render();
  }
  /** The survey vessel at UTC u: a boat on the sea, turned to its course over ground. */
  /** The survey vessel at UTC u. Called on every video frame while playing, so its model is made once and then moved. */
  vesselAt(u) {
    this.vesselU = u; if (!this.o) return;
    const p = vesselAt(this.s?.vessel?.track, u), show = !!p && this.layers.vessel !== false;
    let boat = this.G.boat.children[0];
    if (!show) { if (boat) { this.clear(this.G.boat); this.render(); } return; }
    if (!boat) {
      boat = this.boatModel();
      this.keep(boat, PX.vessel, this.G.boat, null, 'Survey vessel');
      this.sized.at(-1)[2] = BOAT.length;          // its own size, at least PX.vessel long on screen
    }
    const at = this.v(p.lat, p.lon, 0), rz = -(p.course || 0) * Math.PI / 180;
    if (boat.position.distanceTo(at) < 0.01 && Math.abs(boat.rotation.z - rz) < 1e-4) return;       // hasn't moved
    boat.rotation.z = rz; boat.position.copy(at);
    this.render();
  }
  /** A survey vessel at its own size (BOAT, in meters): a hull with a pointed bow (+y), and a cabin on deck. */
  boatModel() {
    const { length: L, beam: B, hull: F, height: T } = BOAT, x = B / 2, y = L / 2;
    const deck = new THREE.Shape();
    deck.moveTo(0, y); deck.bezierCurveTo(x * 0.55, y * 0.8, x, y * 0.35, x, y * 0.05); deck.lineTo(x * 0.92, -y); deck.lineTo(-x * 0.92, -y);
    deck.lineTo(-x, y * 0.05); deck.bezierCurveTo(-x, y * 0.35, -x * 0.55, y * 0.8, 0, y);
    const hull = new THREE.Mesh(new THREE.ExtrudeGeometry(deck, { depth: F, bevelEnabled: false }), new THREE.MeshLambertMaterial({ color: C.vessel }));
    const cabin = new THREE.Mesh(new THREE.BoxGeometry(B * 0.7, L * 0.4, T - F), new THREE.MeshLambertMaterial({ color: 0xf4f6f8 }));
    cabin.position.set(0, -L * 0.08, F + (T - F) / 2);
    const bridge = new THREE.Mesh(new THREE.BoxGeometry(B * 0.72, L * 0.06, (T - F) * 0.35), new THREE.MeshLambertMaterial({ color: 0x2c3e50 }));
    bridge.position.set(0, -L * 0.08 + L * 0.2, F + (T - F) * 0.72);
    const g = new THREE.Group(); g.add(hull, cabin, bridge);
    return g;
  }
  /** The camera's view: rays from the drone through the corners of the frame, and the part of the frame that reaches the water. */
  view(pose, p) {
    const { f, cx, cy } = pose.cam, R = pose.rot, W = pose.cam.w || cx * 2, H = pose.cam.h || cy * 2;
    const dir = (x, y) => { const u = (x - cx) / f, w = (y - cy) / f; return R.map(r => r[0] * u + r[1] * w + r[2]); };
    const hit = d => d[2] < -1e-6 ? new THREE.Vector3(p.x + d[0] / -d[2] * p.z, p.y + d[1] / -d[2] * p.z, 0.1) : null;
    const far = d => { const n = Math.hypot(...d); return new THREE.Vector3(p.x + d[0] / n * p.z * FAR, p.y + d[1] / n * p.z * FAR, p.z + d[2] / n * p.z * FAR); };
    const corners = [[0, 0], [W, 0], [W, H], [0, H]];
    for (const [x, y] of corners) { const d = dir(x, y), q = hit(d); this.G.view.add(this.line([p, q && q.distanceTo(p) < p.z * 8 ? q : far(d)], C.ray, { opacity: q ? 0.9 : 0.35 })); }
    const c = hit(dir(cx, cy)); if (c) this.G.view.add(this.line([p, c], C.ray, { opacity: 0.5 }));
    // the outline of what is seen on the water: around the frame's edge, only where it reaches the water (not past the horizon)
    const ring = [];
    for (let k = 0; k < 4; k++) { const [x0, y0] = corners[k], [x1, y1] = corners[(k + 1) % 4]; for (let i = 0; i < SAMPLES; i++) { const t = i / SAMPLES, q = hit(dir(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)); if (q && q.distanceTo(p) < p.z * 8) ring.push(q); } }
    if (ring.length >= 3) {
      this.G.view.add(this.line([...ring, ring[0]], C.foot));
      const fill = new THREE.Mesh(new THREE.ShapeGeometry(new THREE.Shape(ring.map(q => new THREE.Vector2(q.x, q.y)))), new THREE.MeshBasicMaterial({ color: C.foot, transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false }));
      fill.position.z = 0.08; this.G.view.add(fill);
    }
    this.G.view.add(this.line([p, new THREE.Vector3(p.x, p.y, 0)], C.drop, { opacity: 0.8 }));
  }
  cursor(spot) {
    if (this.o && (spot === this.mark || (spot && this.mark && spot.lat === this.mark.lat && spot.lon === this.mark.lon)) && (!spot || this.curMesh)) return;      // unchanged
    this.mark = spot; if (!this.o) return;
    if (this.curMesh) { this.G.drone.remove(this.curMesh); this.sized = this.sized.filter(([o]) => o !== this.curMesh); this.curMesh = null; }
    if (spot) {          // drawn last and through everything, so nothing (the boat, say) hides it
      // transparent (at full opacity) so it is drawn in the last pass, after the sea, which is see-through and would cover it
      const m = new THREE.Mesh(new THREE.SphereGeometry(0.5, 16, 10), new THREE.MeshBasicMaterial({ color: C.cursor, depthTest: false, depthWrite: false, transparent: true, opacity: 1 }));
      m.renderOrder = 999; m.position.copy(this.v(spot.lat, spot.lon, 0.3)); this.curMesh = this.keep(m, PX.cursor, this.G.drone);
    }
    this.render();
  }

  // ------------------------------------------------------------ pointing at things
  pick(e) {
    const r = this.R.domElement.getBoundingClientRect(), m = new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
    this.ray.setFromCamera(m, this.cam);
    this.ray.params.Line.threshold = Math.max(1, this.offset().length() / 150);
    const vis = o => { while (o) { if (!o.visible) return false; o = o.parent; } return true; };
    const got = this.ray.intersectObjects(this.pickable.filter(vis), false)[0];
    if (got) return got;
    const s = this.sea && this.ray.intersectObject(this.sea)[0];
    return s ? { sea: s.point } : null;
  }
  hover(e) {
    if (e.buttons) return;
    const g = this.pick(e), r = this.el.getBoundingClientRect();
    let text = '';
    if (g?.object?.userData.track) text = this.trackLabel(g.point);
    else if (g?.object?.userData.label) text = g.object.userData.label;
    else if (g?.sea && this.pos) text = `${fmt.far(Math.hypot(g.sea.x - this.pos.x, g.sea.y - this.pos.y))} from below the drone`;
    this.tip.hidden = !text; this.tip.textContent = text;
    Object.assign(this.tip.style, { left: `${e.clientX - r.left + 12}px`, top: `${e.clientY - r.top + 12}px` });
    this.R.domElement.style.cursor = g?.object && (g.object.userData.track || g.object.userData.it) ? 'pointer' : '';
  }
  nearestUTC(pt) {
    const s = this.s; let b = 0, d = Infinity;
    for (let i = 0; i < s.lat.length; i++) { if (s.lat[i] == null) continue; const [x, y] = this.xy(s.lat[i], s.lon[i]), z = s.height?.[i] ?? 0, q = (x - pt.x) ** 2 + (y - pt.y) ** 2 + (z - pt.z) ** 2; if (q < d) { d = q; b = i; } }
    return b;
  }
  trackLabel(pt) { const i = this.nearestUTC(pt); return `Drone at ${fmt.time(this.s.utc[i], 0)}, ${fmt.alt(this.s.height?.[i])} up: click to go there`; }
  click(e) {
    this.lpanel.hidden = true;
    const g = this.pick(e); if (!g?.object) return;
    if (g.object.userData.track) return this.onUTC(this.s.utc[this.nearestUTC(g.point)]);
    if (g.object.userData.it) this.onpick(g.object.userData.it);
  }
}
