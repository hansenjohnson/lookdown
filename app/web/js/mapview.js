// The map: the drone's track, where it is now, and what the camera sees. Works with no internet.
/* global L, topojson */
import { h, fmt, num } from './util.js';
import { svgGlyph } from './glyphs.js';

const icon = (html, size) => L.divIcon({ html, className: 'map-glyph', iconSize: [size, size], iconAnchor: [size / 2, size / 2] });

export class MapView {
  constructor(el, onpick, base = 'land') {
    this.m = L.map(el, { zoomSnap: 0.25, maxZoom: 24, attributionControl: true, preferCanvas: true }).setView([45, -65], 5);
    this.m.attributionControl.setPrefix(false);
    L.control.scale({ imperial: false }).addTo(this.m);
    const land = L.layerGroup().addTo(this.m);
    fetch('/static/vendor/land-10m.json').then(r => r.json()).then(t => L.geoJSON(topojson.feature(t, t.objects.land), { interactive: false, style: { color: '#8a8570', weight: 1, fillColor: '#e6e1cf', fillOpacity: 1 } }).addTo(land)).catch(() => {});
    const ocean = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}', { maxNativeZoom: 13, maxZoom: 24, attribution: 'Tiles © Esri' });
    this.bases = { land, ocean };
    this.layers = L.control.layers(null, { 'Coastline (offline)': land, 'Esri Ocean (internet)': ocean }).addTo(this.m);
    this.track = L.layerGroup().addTo(this.m); this.marks = L.layerGroup().addTo(this.m); this.heads = L.layerGroup().addTo(this.m); this.live = L.layerGroup().addTo(this.m);
    this.layers.addOverlay(this.marks, 'Annotations'); this.layers.addOverlay(this.heads, 'Current headings');
    this.base(base);
    this.onpick = onpick; this.last = {};
    new ResizeObserver(() => this.m.invalidateSize()).observe(el);
    this.ruler();
  }
  /** The 3D view (map3d.js) gets everything the map does, once it exists. */
  attach3d(d3) {
    const L_ = this.last;
    // every call to the 3D view goes through its safe(): an error shows on it, and the 2D map carries on
    this.d3 = new Proxy(d3, { get: (t, k) => typeof t[k] === 'function' && ['setFlight', 'setMarks', 'at', 'cursor', 'home', 'closeIn', 'setOrient'].includes(k) ? (...a) => t.safe(() => t[k](...a)) : t[k],
      set: (t, k, v) => { t[k] = v; return true; } });
    if (L_.flight) this.d3.setFlight(...L_.flight);
    if (L_.marks) this.d3.setMarks(L_.marks);
    if ('at' in L_) this.d3.at(L_.at);
  }
  setFlight(s, clips) {
    this.last.flight = [s, clips]; this.d3?.setFlight(s, clips);
    this.track.clearLayers(); this.live.clearLayers(); this.cur = this.mark = null; this.s = s;
    if (!s) return;
    const pts = s.lat.map((a, i) => [a, s.lon[i]]);
    const line = L.polyline(pts, { color: '#4f7f99', weight: 1.5 }).addTo(this.track);
    L.polyline(pts, { opacity: 0, weight: 16 }).addTo(this.track).on('click', e => {
      if (this.ruling) return;
      let b = 0, d = Infinity; pts.forEach((p, i) => { const x = this.m.distance(p, e.latlng); if (x < d) { d = x; b = i; } }); this.onpick(s.utc[b]);
    });
    // where the flight log begins and ends
    const ok = s.lat.map((a, i) => a == null || s.lon[i] == null ? -1 : i).filter(i => i >= 0);
    for (const [i, name, color] of [[ok[0], 'Start', '#2e8b57'], [ok.at(-1), 'End', '#8b2e2e']]) {
      if (i == null) continue;
      L.circleMarker([s.lat[i], s.lon[i]], { radius: 6, color: '#fff', weight: 2, fillColor: color, fillOpacity: 1 }).bindTooltip(`${name} of the flight log, ${fmt.time(s.utc[i], 0)}`).addTo(this.track);
    }
    this.m.fitBounds(line.getBounds().pad(0.15), { maxZoom: 19 });
  }
  /** A ruler: click points on the map for distances and bearings; double-click, Esc or the button again to finish. */
  ruler() {
    const self = this, layer = L.layerGroup().addTo(this.m);
    const Ctl = L.Control.extend({ options: { position: 'topleft' }, onAdd() {
      const b = L.DomUtil.create('button', 'map-ruler');
      b.type = 'button'; b.textContent = 'Measure'; b.title = 'Measure distances and bearings on the map: click points; double-click or Esc to finish';
      L.DomEvent.disableClickPropagation(b); L.DomEvent.on(b, 'click', () => self.ruling ? stop() : start());
      self.rulerBtn = b; return b;
    } });
    new Ctl().addTo(this.m);
    const pts = [];
    const bearingOf = (a, b) => { const r = Math.PI / 180, y = Math.sin((b.lng - a.lng) * r) * Math.cos(b.lat * r), x = Math.cos(a.lat * r) * Math.sin(b.lat * r) - Math.sin(a.lat * r) * Math.cos(b.lat * r) * Math.cos((b.lng - a.lng) * r); return (Math.atan2(y, x) / r + 360) % 360; };
    const draw = (hover) => {
      layer.clearLayers(); const all = hover ? [...pts, hover] : pts;
      if (!all.length) return;
      L.polyline(all, { color: '#17202a', weight: 2, dashArray: '6 4', interactive: false }).addTo(layer);
      let total = 0;
      all.forEach((p, i) => {
        if (i) total += this.m.distance(all[i - 1], p);
        L.circleMarker(p, { radius: 3.5, color: '#17202a', weight: 1.5, fillColor: '#fff', fillOpacity: 1, interactive: false }).addTo(layer);
        if (i && (i === all.length - 1 || all.length <= 6)) L.marker(p, { interactive: false, icon: L.divIcon({ className: 'map-label', iconSize: null, iconAnchor: [-8, 22],
          html: `${fmt.dist(total)}${i === all.length - 1 ? ` · ${num(bearingOf(all[i - 1], p), 0)}°` : ''}` }) }).addTo(layer);
      });
    };
    const click = e => { pts.push(e.latlng); draw(); };
    const move = e => { if (pts.length) draw(e.latlng); };
    const key = e => { if (e.key === 'Escape') stop(); };
    const start = () => {
      pts.length = 0; layer.clearLayers(); this.ruling = true; this.rulerBtn.classList.add('on'); this.m.doubleClickZoom.disable();
      this.m.getContainer().style.cursor = 'crosshair'; this.m.on('click', click); this.m.on('mousemove', move); this.m.on('dblclick', stop); document.addEventListener('keydown', key);
    };
    const stop = () => {
      this.ruling = false; this.rulerBtn.classList.remove('on'); this.m.getContainer().style.cursor = '';
      this.m.off('click', click); this.m.off('mousemove', move); this.m.off('dblclick', stop); document.removeEventListener('keydown', key);
      while (pts.length >= 2 && this.m.distance(pts.at(-1), pts.at(-2)) < 0.01) pts.pop();     // the double-click's own clicks
      setTimeout(() => this.m.doubleClickZoom.enable()); draw();
    };
  }
  /** 'land' (offline coastline) or 'ocean' (Esri tiles, needs internet) underneath. */
  base(which) {
    if (which === 'ocean') this.bases.ocean.addTo(this.m); else this.bases.ocean.remove();
  }
  /** Annotations, drawn as on the video: a line per animal and body part through its points (●), each heading or
   *  axis line as a segment with an arrow (▲) at its second end pointing along its bearing, and events placed on the
   *  picture as ◆ or ■. Click one to go there. */
  setMarks(tracks, lines, events, onpick, steps = [], behs = []) {
    this.last.marks = { steps, lines, behs }; this.d3?.setMarks(this.last.marks);
    this.marks.clearLayers();
    // follow intervals: a line through each animal's positions, and a small arrow along its heading at each interval that has one
    for (const t of steps) {
      const pts = t.pts.filter(p => p.utc != null).sort((a, b) => a.utc - b.utc);
      if (pts.length > 1) L.polyline(pts.map(p => [p.lat, p.lon]), { color: t.color, weight: 2, opacity: 0.8, interactive: false }).addTo(this.marks);
      for (const p of pts) {
        const tip = `${p.label} step ${p.k + 1}, ${p.state === 'below' ? 'below' : 'above'} water${p.approx ? ', approximate' : ''}${p.heading != null ? `: ${p.heading.toFixed(0)}°` : ''}`, c = p.color || t.color;
        (p.heading != null ? L.marker([p.lat, p.lon], { icon: icon(svgGlyph('arrow', 4.5, c, { angle: p.heading }), 18) })
          : L.circleMarker([p.lat, p.lon], { radius: p.approx ? 4 : 3, color: p.approx ? c : '#17202a', weight: 1, fillColor: c, fillOpacity: p.approx ? 0.25 : 1 })).bindTooltip(tip).on('click', () => onpick(p.it)).addTo(this.marks);
      }
    }
    for (const t of tracks) {
      const pts = t.pts.filter(p => p.utc != null).sort((a, b) => a.utc - b.utc);
      if (pts.length > 1) L.polyline(pts.map(p => [p.lat, p.lon]), { color: t.color, weight: 2, opacity: 0.85, interactive: false }).addTo(this.marks);
      for (const p of pts) L.circleMarker([p.lat, p.lon], { radius: 4, color: '#17202a', weight: 1.2, fillColor: t.color, fillOpacity: 1 })
        .bindTooltip(`${t.animal} ${t.name}`).on('click', () => onpick(p.it)).addTo(this.marks);
    }
    for (const l of lines) {
      L.polyline(l.pts.filter(Boolean).map(q => [q.lat, q.lon]), { color: l.color, weight: 2.5, opacity: 0.95, interactive: false }).addTo(this.marks);
      const at = l.tip || l.pts[Math.floor(l.pts.length / 2)];         // a measurement with a direction: an arrow at its head end
      L.marker([at.lat, at.lon], { icon: icon(l.tip ? svgGlyph('arrow', 6, l.color, { angle: l.bearing }) : svgGlyph('target', 5, l.color), 26) })
        .bindTooltip(`${l.animal} ${l.name}${l.tip ? `: ${l.bearing.toFixed(0)}°` : ''}`.trim()).on('click', () => onpick(l.it)).addTo(this.marks);
    }
    for (const e of events) L.marker([e.lat, e.lon], { icon: icon(svgGlyph(e.shape, 5, e.color), 24) }).bindTooltip(`${e.animal} ${e.name}`).on('click', () => onpick(e.it)).addTo(this.marks);
  }
  /** Each animal's latest heading near now: a large arrow at its head, pointing the way it faces. */
  setHeadings(list) {
    this.heads.clearLayers();
    for (const a of list) {
      L.marker([a.lat, a.lon], { icon: icon(svgGlyph('arrow', 13, a.color, { angle: a.bearing, ring: true }), 48), interactive: false, zIndexOffset: 500 }).addTo(this.heads);
      L.marker([a.lat, a.lon], { icon: L.divIcon({ html: `<b>${a.animal}</b> ${a.bearing.toFixed(0)}°`, className: 'map-label', iconSize: null, iconAnchor: [-14, 28] }), interactive: false }).addTo(this.heads);
    }
  }
  /** pos: {lat, lon, heading, footprint?} or null. With `follow` on, the map keeps the drone in the middle. */
  at(pos) {
    this.last.at = pos; this.d3?.at(pos);
    this.live.clearLayers();
    this.pos = pos;
    if (!pos) return;
    if (this.follow) this.m.panTo([pos.lat, pos.lon], { animate: false });
    if (pos.footprint) L.polygon(pos.footprint, { color: '#c2571a', weight: 1.5, fillOpacity: 0.12, interactive: false }).addTo(this.live);
    const icon = h('div', { class: 'drone', style: `transform:rotate(${pos.heading}deg);width:26px;height:26px` });
    icon.innerHTML = '<svg viewBox="0 0 26 26" width="26" height="26"><path d="M13 2 L21 23 L13 18 L5 23 Z" fill="#b03a2e" stroke="#fff" stroke-width="1.5"/></svg>';
    L.marker([pos.lat, pos.lon], { icon: L.divIcon({ html: icon, className: '', iconSize: [26, 26], iconAnchor: [13, 13] }), interactive: false }).addTo(this.live);
    if (this.mark) this.cursor(this.mark);
  }
  /** Put the drone in the middle; `close` also zooms in to see what the camera sees. */
  recenter(close = false) {
    const p = this.pos; if (!p) return;
    this.m.setView([p.lat, p.lon], close ? Math.max(this.m.getZoom(), 17) : this.m.getZoom(), { animate: false });
  }
  cursor(p) {
    this.d3?.cursor(p);
    this.cur?.remove(); this.cur = null; this.mark = p;
    if (p) this.cur = L.circleMarker([p.lat, p.lon], { radius: 5, color: '#fff', weight: 2, fillColor: '#c2571a', fillOpacity: 1, interactive: false }).addTo(this.m);
  }
}
