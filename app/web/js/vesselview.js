// The survey vessel on the timeline: feeds of its measures (from the server's lists, so new measures show up by themselves)
// and a lane of its track's fixes, each a moment to go to.
import { fmt, unitOf, units } from './util.js';

export const VESSEL_COLOR = '#6c3483';
const SHOWN = new Set(['vessel_drone_m', 'vessel_whale_m']);       // shown at first; the rest are a tick away (Feeds ▾)

function spec(m) {
  if (m.unit === 'm') return { conv: 'far', n: () => (units.far === 'm' || units.far === 'yd' ? 0 : 3), unit: () => unitOf('far') };
  if (m.unit === 'm/s') return { conv: 'speed', n: 2, unit: () => unitOf('speed') };
  return m.id.includes('_rel_') ? { n: 0, fixed: [-180, 180], wrap: true, unit: () => '°' } : { n: 0, fixed: [0, 360], wrap: true, unit: () => '°' };
}

/** Point feeds: the vessel and the drone along the flight, and the vessel and each whale at its follow steps. */
export function vesselFeeds(A) {
  const K = A.state?.kinds?.vessel_measures, V = A.series?.vessel, out = [];
  if (!K) return out;
  if (V) for (const m of K.drone) {
    const s = spec(m), pts = [];
    V.utc.forEach((u, i) => { if (V[m.id]?.[i] != null) pts.push({ u, v: V[m.id][i], color: VESSEL_COLOR, group: 'vessel' }); });
    if (pts.length) out.push({ k: 'vessel:' + m.id, label: () => `${m.name} (${s.unit()})`, ...s, off: !SHOWN.has(m.id), group: 'Vessel', pts });
  }
  const drone = new Set(V ? K.drone.map(m => m.id) : []);
  for (const m of K.whale) {
    if (drone.has(m.id)) continue;            // the vessel's own speed and course: once is enough
    const s = spec(m), rows = A.ann.fol.rows.filter(r => r[m.id] != null && r.utc != null).sort((a, b) => a.utc - b.utc);
    if (rows.length) out.push({ k: 'vessel-whale:' + m.id, label: () => `${m.name} (${s.unit()})`, ...s, off: !SHOWN.has(m.id), group: 'Vessel',
      pts: rows.map(r => ({ u: r.utc, v: r[m.id], color: A.ann.fol.animalColor(r.animal_id), group: r.follow })) });
  }
  return out;
}

/** A lane with a mark at each of the vessel track's fixes (hidden at first): moments when its position is known best. */
export function vesselLane(A) {
  const tr = A.series?.vessel?.track; if (!tr?.utc.length) return null;
  return { id: 'vessel', label: 'Vessel', title: 'Vessel', feed: 'Vessel track points', group: 'Vessel', off: true, rows: [{ id: 'fixes', label: 'Track points', thin: true,
    marks: tr.utc.map((u, i) => ({ u0: u, color: VESSEL_COLOR, shape: 'circle', it: { vessel: { utc: u } },
      label: `Vessel fix · ${fmt.time(u, 1)} · ${fmt.pos(tr.lat[i], tr.lon[i])}` })) }] };
}
