// Tabs of the Tools pane: Setup (Flight, Sync, Camera), Settings (General, Shortcuts), Export and About. Annotate is in follow.js
// and measure.js; Metrics and Settings › Annotations in annotate.js; Project in project.js.
import { changelog, markdown } from './guide.js';
import { h, api, busy, toast, clock, day, zone, num, MOD, UNIT_CHOICES, DEFAULT_UNITS, fmt, info } from './util.js';
import { frameAndClip, whereTo, shown, saveFile } from './clipexport.js';

const LEVEL = { good: 'Good', fair: 'Fair', poor: 'Not checked', none: 'No time' };
const tag = l => h('span', { class: 'tag ' + l }, LEVEL[l]);
const pm = s => s == null ? '' : ` ± ${s < 0.95 ? s.toFixed(2) : s.toFixed(1)} s`;
const signed = (x, n = 2) => (x >= 0 ? '+' : '−') + Math.abs(x).toFixed(n);

/** "6 ft", "1.8 m" or "1.8" (meters) */
export function length(text) {
  const m = String(text).replace(/\(.*\)/, '').trim().match(/^(\d+(?:\.\d+)?)\s*(ft|feet|foot|'|m|meters?)?$/i);
  if (!m) throw new Error('Type a height like 6 ft or 1.8 m.');
  return +(m[1] * (m[2] && /^(f|')/i.test(m[2]) ? 0.3048 : 1)).toFixed(4);
}

export function flightTab(A) {
  const f = A.flight, r = f.resolved, save = (c, el) => busy(el, async () => A.update(await api('flight/' + f.id, c, 'PATCH')));
  return [
    r.problems.length ? h('div', { class: 'box warn' }, r.problems.map(p => h('p', {}, p))) : null,
    calWarning(A),
    h('div', { class: 'field' }, h('span', {}, 'Name'), h('input', { type: 'text', value: f.name, onchange: e => save({ name: e.target.value }) }),
      h('span', {}, 'Platform'), h('select', { onchange: e => save({ platform: e.target.value, camera: null, heading_ref: null }) }, Object.entries(A.state.platforms).map(([k, p]) => h('option', { value: k, selected: k === f.platform }, p.name)))),
    h('h3', {}, 'Clips'),
    f.clips.map(c => h('div', { class: 'box' + (c.id === A.clip?.id ? ' on' : '') }, h('div', { class: 'row' }, h('button', { class: 'link', onclick: () => A.openClip(c.id) }, c.name), h('span', { class: 'grow muted' }, `${c.media.width}×${c.media.height}, ${(c.media.fps[0] / c.media.fps[1]).toFixed(2)} fps, ${c.media.codec.toUpperCase()}`), tag(r.sync.clips[c.id].level),
        h('button', { title: 'Take this clip out of the flight (the file isn’t touched)', 'aria-label': `Take ${c.name} out of the flight`, onclick: e => {
          if (confirm(`Take ${c.name} out of “${f.name}”? Its clock mark is lost. The video file isn’t touched, and Look for clips again brings it back.`)) busy(e.target, async () => A.update(await api(`flight/${f.id}/clips/${c.id}`, null, 'DELETE')));
        } }, '×')),
      c.thermal && h('p', { class: 'muted' }, `With its thermal video, ${c.thermal.name} (${c.thermal.media.width}×${c.thermal.media.height}): RGB | Thermal above the video switches between them.`),
      c.missing && h('p', { style: 'color:var(--alert)' }, 'The video file isn’t there.'))),
    h('div', { class: 'row' }, h('button', { title: 'Read the flight’s folder again: changed videos are read again, and videos in no flight are added', onclick: e => busy(e.target, async () => {
      const st = await api(`flight/${f.id}/reload`, {}), g = st.reloaded; A.update(st);
      const said = [g.added.length && `Added ${g.added.join(', ')}.`, g.changed.length && `Read again: ${g.changed.join(', ')}.`, g.missing.length && `Not there: ${g.missing.join(', ')}.`].filter(Boolean);
      toast(said.length ? said.join(' ') + (g.added.length ? ' Check the log and time zone in Sync (Match again).' : '') : 'Nothing has changed in the flight’s folder.');
    }) }, 'Look for clips again')),
    heightSection(A),
    h('h3', {}, 'Notes'), h('textarea', { rows: 3, style: 'width:100%', 'aria-label': 'Notes', onchange: e => save({ notes: e.target.value }) }, f.notes),
    h('p', { style: 'margin-top:14px' }, h('button', { class: 'danger', onclick: e => { if (confirm(`Remove “${f.name}” from this project? Its clock marks and settings are lost. The video and log files aren’t touched.`)) busy(e.target, async () => A.update(await api('flight/' + f.id, null, 'DELETE'))); } }, 'Remove flight'))];
}

/** Camera height above the water: the launch height and how height is worked out. The timeline plots it. */
function heightSection(A) {
  const f = A.flight, r = f.resolved, ht = r.height, laser = ht.median != null;
  const save = (c, el) => busy(el, async () => A.update(await api('flight/' + f.id, c, 'PATCH')));
  if (!r.log) return [h('h3', {}, 'Camera height above the water'), h('p', { class: 'muted' }, 'This flight has no log, so the camera height isn’t known.')];
  return [
    h('h3', {}, 'Camera height above the water'),
    h('div', { class: 'field' },
      h('span', {}, 'Launch height'), h('input', { type: 'text', placeholder: `${ht.launch_m} m assumed`, value: f.launch_height_m == null ? '' : `${num(f.launch_height_m, 2)} m (${num(f.launch_height_m / 0.3048, 1)} ft)`, 'aria-label': 'Launch height above the water',
        onchange: e => busy(e.target, async () => A.update(await api('flight/' + f.id, { launch_height_m: e.target.value.trim() ? length(e.target.value) : null }, 'PATCH'))) }),
      h('span', {}, 'Method'), h('select', { 'aria-label': 'Altitude method', onchange: e => save({ height_source: e.target.value }, e.target) },
        [['auto', 'Automatic (lidar if it has good readings)'], ['lidar', 'Barometer corrected by lidar'], ['barometer', 'Barometer plus launch height']]
          .map(([k, n]) => h('option', { value: k, selected: k === f.height_source, disabled: k === 'lidar' && !laser }, n + (k === 'lidar' && !laser ? ' (no lidar)' : ''))))),
    h('p', { class: 'muted' }, 'The launch height is the drone’s height above the water when it took off: type it in feet (6 ft) or meters (1.8 m).'),
    h('p', {}, ht.source === 'lidar'
      ? `Using: barometer corrected by lidar. ${ht.used} good lidar readings of ${ht.readings} in flight (${Math.round(100 * ht.used / ht.readings)}%) put the launch point ${num(ht.median, 1)} m above the water (spread ${num(ht.sd, 1)} m).`
      : `Using: barometer plus ${num(ht.launch_m, 2)} m for the launch point${ht.launch_assumed ? ' (assumed: enter the height for this vessel)' : ''}.`),
    laser && ht.source !== 'lidar' && h('p', { class: 'muted' }, `The lidar puts the launch point ${num(ht.median, 1)} m above the water.`),
    h('p', { class: 'muted' }, 'The timeline’s Height feed shows the height in use, with the lidar’s readings as dots.')];
}

export function syncTab(A) {
  const f = A.flight, c = A.clip, r = f.resolved, S = r.sync;
  const reading = h('input', { type: 'text', placeholder: '5:41:36 PM', 'aria-label': 'Time shown on the GPS clock', style: 'width:130px' });
  const mark = e => busy(e.target, async () => {
    if (A.viewer.playing) await A.viewer.pause();
    const st = await api(`clip/${c.id}/anchor`, { t: A.viewer.t, reading: reading.value });
    A.update(st);
    const a = A.clip.anchor;
    toast(`Clock set: ${day(a.utc)} ${clock(a.utc)} UTC (${zone(a.tz_h)} on the display).`);
  });
  reading.addEventListener('keydown', e => { if (e.key === 'Enter') mark(e); });
  return [
    h('h2', {}, 'GPS clock'),
    c && [h('p', {}, `Step frame by frame in ${c.name} to the first frame where the seconds change, then type what the clock shows.`),
      h('div', { class: 'row' }, h('button', { onclick: () => A.viewer.stepFrames(-1) }, '‹ Frame'), h('button', { onclick: () => A.viewer.stepFrames(1) }, 'Frame ›'), reading, h('button', { class: 'primary', onclick: mark }, 'Set')),
      c.anchor ? h('div', { class: 'box on' }, h('p', {}, h('b', {}, 'Set: '), `“${c.anchor.reading}” is ${clock(c.anchor.utc)} UTC, at ${c.anchor.media_s.toFixed(3)} s.`),
        S.camera.checked && h('p', {}, `The camera’s own clock was ${Math.abs(S.camera.offset_s).toFixed(2)} s ${S.camera.offset_s < 0 ? 'fast' : 'slow'}.`),
        Math.abs(S.camera.offset_s) > 60 && h('p', { style: 'color:var(--alert)' }, 'That is a large error for a camera clock. Check the reading, and the local time below.'),
        h('div', { class: 'row' }, h('button', { onclick: () => A.viewer.seek(c.anchor.media_s + 0.0002) }, 'Show frame'), h('button', { onclick: e => busy(e.target, async () => A.update(await api(`clip/${c.id}/anchor`, null, 'DELETE'))) }, 'Clear'))) :
        h('p', { class: 'muted' }, 'If this clip doesn’t show the clock, mark it in the flight’s clip that does. The camera’s clock carries it here.')],
    h('h3', {}, 'Clips'),
    f.clips.map(x => h('div', { class: 'box' + (x.id === c?.id ? ' on' : '') }, h('div', { class: 'row' }, h('b', { class: 'grow' }, x.name), tag(S.clips[x.id].level)),
      h('p', {}, S.clips[x.id].utc0 == null ? '' : `Starts ${day(S.clips[x.id].utc0)} ${clock(S.clips[x.id].utc0)} UTC${pm(S.clips[x.id].sigma_s)}`), h('p', { class: 'muted' }, S.clips[x.id].how + '.'))),
    h('h3', {}, 'Flight log'),
    logFiles(A),
    r.log ? h('div', { class: 'box' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, `${r.log.format}, ${r.log.rate_hz} Hz`), tag(S.log.level)),
      h('p', {}, `Its clock is ${Math.abs(S.log.offset_s).toFixed(2)} s ${S.log.offset_s < 0 ? 'fast' : 'slow'}${pm(S.log.sigma_s)}`), h('p', { class: 'muted' }, S.log.how + '.'),
      (S.log.notes || []).map(n => h('p', { class: 'note' }, n)),
      h('div', { class: 'field' }, h('span', {}, 'Move by hand (s)'), h('input', { type: 'number', step: '0.1', value: String(f.log_nudge_s), onchange: e => busy(e.target, async () => A.update(await api('flight/' + f.id, { log_nudge_s: e.target.value || 0 }, 'PATCH'))) }))) :
      h('p', { class: 'muted' }, 'This flight has no log.'),
    r.log && motionBox(A),
    h('h3', {}, 'Survey vessel'),
    vesselBox(A),
    h('div', { class: 'field' }, h('span', {}, 'Local time'), h('select', { onchange: e => busy(e.target, async () => A.update(await api('flight/' + f.id, { tz_h: +e.target.value }, 'PATCH'))) },
      Array.from({ length: 53 }, (_, i) => -12 + i / 2).map(z => h('option', { value: String(z), selected: z === f.tz_h }, zone(z))))),
    h('p', { class: 'muted' }, 'Local time is the zone the camera’s SRT is written in.')];
}

/** Which log and lidar log the flight uses: any in the data folder, those overlapping its clips first. */
const files = {};
function logFiles(A) {
  const f = A.flight, got = files[f.id];
  if (!got) {
    files[f.id] = 'loading';
    api(`flight/${f.id}/files`).then(x => { files[f.id] = x; if (A.page === 'sync' && A.flight?.id === f.id) A.side(); }).catch(e => { files[f.id] = null; toast(e.message, true); });
  }
  const ready = got && got !== 'loading';
  const label = g => `${g.path}  (${day(g.start)} ${clock(g.start, 0, 0)}–${clock(g.end, 0, 0)} UTC${g.overlap_s > 0 ? `, overlaps ${Math.round(g.overlap_s)} s` : ''})`;
  const choose = (key, list, what) => h('select', { 'aria-label': what, disabled: !ready, style: 'max-width:100%',
    onchange: e => {
      if (key === 'log' && f.motion && !confirm('The match to the picture’s movement and any nudge were worked out against the old log, and will be cleared. Change the log?')) return A.side();
      busy(e.target, async () => { A.update(await api('flight/' + f.id, { [key]: e.target.value || null }, 'PATCH')); delete files[f.id]; });
    } },
    h('option', { value: '' }, 'None'),
    (ready ? list : f[key] ? [{ path: f[key].path, start: null }] : []).map(g => h('option', { value: g.path, selected: g.path === f[key]?.path }, g.start == null ? g.path : label(g))));
  const again = e => busy(e.target, async () => {
    const s = await api(`flight/${f.id}/rematch`), box = e.target.closest('.box').querySelector('.rematch');
    const same = s.log?.path === f.log?.path && s.lidar?.path === f.lidar?.path && s.vessel?.path === f.vessel?.path && s.tz_h === f.tz_h && s.created_is_local === f.created_is_local;
    box.replaceChildren(h('div', { class: 'box' }, same ? h('p', {}, 'The clips suggest the same log and time zone.' + (s.match_note ? ' Check: ' + s.match_note : '')) : [
      h('p', {}, `The clips as they are now suggest: log ${s.log ? s.log.path.split('/').pop() : 'none'}, lidar log ${s.lidar ? s.lidar.path.split('/').pop() : 'none'}, vessel track ${s.vessel ? s.vessel.path.split('/').pop() : 'none'}, local time ${zone(s.tz_h)}.`),
      s.match_note && h('p', { class: 'note' }, 'Check: ' + s.match_note),
      h('button', { class: 'primary', onclick: e2 => busy(e2.target, async () => { A.update(await api('flight/' + f.id, { log: s.log?.path || null, lidar: s.lidar?.path || null, vessel: s.vessel?.path || null, tz_h: s.tz_h, created_is_local: s.created_is_local, match_note: s.match_note }, 'PATCH')); delete files[f.id]; }) }, 'Use these')]));
  });
  return h('div', { class: 'box' },
    f.match_note && h('p', { class: 'note' }, 'Check: ' + f.match_note),
    h('div', { class: 'field' }, h('span', {}, 'Flight log'), choose('log', ready ? got.logs : [], 'Flight log file'),
      h('span', {}, 'Lidar log'), choose('lidar', ready ? got.lidars : [], 'Lidar log file'),
      h('span', {}, 'Vessel track'), choose('vessel', ready ? got.vessels : [], 'Vessel track file')),
    h('div', { class: 'row' }, h('button', { title: 'Match the clips to a log and time zone again, as when they were found', onclick: again }, 'Match again')), h('div', { class: 'rematch' }),
    h('p', { class: 'muted' }, ready ? 'Logs that overlap this flight’s clips come first. Changing the log clears the match to the picture’s movement and the nudge below.' : 'Looking for logs in the data folder…'));
}

/** The survey vessel's track: which file, its clock, how often it has a fix, and the check at takeoff and landing. */
function vesselBox(A) {
  const f = A.flight, V = f.resolved.vessel;
  if (!f.vessel) return h('p', { class: 'muted' }, 'No vessel track. Choose one above (survey software CSVs with TrkTime, TrkLatitude and TrkLongitude are found when the data folder is searched).');
  if (!V) return h('p', { class: 'note' }, 'The vessel track couldn’t be read. See the problems above.');
  const set = (v, el) => busy(el, async () => A.update(await api('flight/' + f.id, { vessel_offset_s: v }, 'PATCH')));
  const zoneText = V.zone_source === 'column' ? `${zone(V.zone_h)}, from its time column (“${V.time_column}”)` : V.zone_source === 'times' ? `${zone(V.zone_h)}, written in its times` : 'UTC (it doesn’t say)';
  const L = V.launch, m = x => x == null ? '–' : fmt.dist(x, 1);
  return h('div', { class: 'box' },
    h('p', {}, `A fix every ${num(V.step_s, 0)} s; ${V.fixes_in_flight ?? 0} during the flight. Times read as ${zoneText}.`),
    (V.notes || []).map(n => h('p', { class: 'note' }, n)),
    !V.covers && h('p', { class: 'note' }, 'The track doesn’t cover this flight’s time.'),
    V.gap_in_flight && h('p', { class: 'note' }, 'The track has a gap during the flight: the vessel’s position isn’t known there.'),
    h('div', { class: 'field' }, h('span', {}, 'Clock correction (s)'), h('input', { type: 'number', step: '1', value: String(V.offset_s || 0), 'aria-label': 'Vessel clock correction in seconds',
      title: 'Seconds to add to the vessel’s times', onchange: e => set(e.target.value || 0, e.target) })),
    L && [h('h4', {}, 'Takeoff and landing'),
      h('p', { class: 'muted' }, 'The drone takes off from the vessel and lands on it, so there its GPS should be near the vessel’s track: as far as the launch spot is from the vessel’s GPS antenna. Where along the track it comes closest suggests the vessel’s clock, if the vessel was moving (along the track, the antenna’s offset also looks like a clock error).'),
      h('table', { class: 'kv' }, h('tr', {}, ['', 'From the vessel’s GPS', 'Closest along its track', 'Vessel clock'].map(x => h('th', {}, x))),
        L.points.map(p => h('tr', {}, h('td', {}, p.what === 'takeoff' ? 'Takeoff' : 'Landing'),
          h('td', {}, p.distance_m == null ? 'no vessel position' : `${m(p.distance_m)} at ${num(p.bearing_deg, 0)}°`),
          h('td', {}, m(p.closest_m)), h('td', { title: p.clock_note || '' }, p.clock_s == null ? h('span', { class: 'muted' }, p.clock_note ? 'not known' : '–') : `${p.clock_s > 0 ? '+' : ''}${num(p.clock_s, 1)} s`)))),
      L.points.some(p => p.clock_note) && h('p', { class: 'muted' }, L.points.map(p => p.clock_note).filter(Boolean)[0]),
      L.note && h('p', { class: 'note' }, L.note),
      L.suggested_offset_s != null && Math.abs(L.suggested_offset_s) >= 1 && h('div', { class: 'row' },
        h('span', { class: 'grow' }, `Both suggest correcting the vessel’s clock by ${L.suggested_offset_s > 0 ? '+' : ''}${num(L.suggested_offset_s, 1)} s.`),
        h('button', { onclick: e => set((V.offset_s || 0) + L.suggested_offset_s, e.target) }, 'Apply'))]);
}

/** Timing the log by the picture's movement: start it, watch it, see how it came out. */
function motionBox(A) {
  const f = A.flight, m = f.resolved.motion, job = f.motion_job;
  const run = e => busy(e.target, async () => { A.update(await api(`flight/${f.id}/motion`, {})); A.watchJobs(); });
  return h('div', { class: 'box' }, h('b', {}, 'Match the log to the picture’s movement'),
    h('p', { class: 'muted' }, 'When the camera turns, the picture slides. This lines up those slides with the turns in the log, to about a tenth of a second. It reads each clip once (a minute or two each), and needs some turning in flight.'),
    job ? (job.error ? h('p', { style: 'color:var(--alert)' }, 'It stopped: ' + job.error) : h('p', {}, `Reading ${job.clip}… ${Math.round(100 * (job.progress || 0))}%`)) :
      m ? (m.ok ? h('p', {}, `Done (${m.clips.join(', ')}): agreement ${m.r.toFixed(2)} over ${m.pairs} frame pairs, ± ${m.sigma_s.toFixed(2)} s.`)
        : h('p', { style: 'color:var(--warn)' }, `No match: ${m.why}`)) : null,
    h('div', { class: 'row' }, !job || job.error ? h('button', { onclick: run }, m ? 'Match again' : 'Match') : null,
      m && !job ? h('button', { onclick: e => busy(e.target, async () => A.update(await api(`flight/${f.id}/motion`, null, 'DELETE'))) }, 'Forget it') : null));
}

export function cameraTab(A) {
  const f = A.flight, r = f.resolved, P = A.state.platforms[f.platform], own = f.camera || {}, cur = { ...P.camera, ...own };
  const save = (c, el) => busy(el, async () => A.update(await api('flight/' + f.id, c, 'PATCH')));
  const set = (k, v, el) => { const c = { ...own }; if (v === '' || v == null) delete c[k]; else c[k] = v; save({ camera: Object.keys(c).length ? c : null }, el); };
  const by = P.camera.used_width_by_fps, auto = by && own.used_width == null;
  const clip = A.clip || f.clips[0], fps = clip ? clip.media.fps[0] / clip.media.fps[1] : null;
  const used = auto && fps != null ? (by.find(([top]) => fps < top) || by.at(-1))[1] : cur.used_width;
  const field = (k, label, step) => [h('span', {}, label), h('input', { type: 'number', step, value: String(cur[k]), onchange: e => set(k, e.target.value, e.target) })];
  const fov = 2 * Math.atan(cur.sensor_width_mm * used / 2 / cur.focal_mm) * 180 / Math.PI;
  const rule = by ? by.map(([top, w], i) => `${w} ${i ? `above ${by[i - 1][0] - 1} fps` : `up to ${top - 1} fps`}`).join(', ') : '';
  return [
    h('h2', {}, 'Lens and sensor'),
    h('div', { class: 'field' }, field('focal_mm', 'Focal length (mm)', '0.01'), field('sensor_width_mm', 'Sensor width (mm)', '0.01'),
      h('span', {}, 'Share of width used'), h('input', { type: 'number', step: '0.001', value: auto ? '' : String(cur.used_width), placeholder: auto ? `by frame rate: ${used}` : '',
        title: by ? `Leave empty to choose it by each clip’s frame rate: ${rule}` : '', onchange: e => set('used_width', e.target.value, e.target) }),
      h('span', {}, 'Distortion'), h('input', { type: 'text', value: cur.dist.join(', '), title: 'k1, k2, p1, p2, k3', onchange: e => set('dist', e.target.value.split(/[,\s]+/).filter(Boolean), e.target) })),
    by ? h('p', {}, auto ? `The share of width used is chosen by each clip’s frame rate (${rule}). ` : 'The share of width used is set for this flight, for every clip. Empty it to choose it by frame rate again. ',
      clip ? `${clip.name}: ${clip.media.width}×${clip.media.height} at ${num(fps, 2)} fps, so ${used}.` : '') : null,
    h('p', {}, `Horizontal field of view${clip ? ` for ${clip.name}` : ''}: ${fov.toFixed(1)}°. At 30 m, the picture is ${(60 * Math.tan(fov * Math.PI / 360)).toFixed(1)} m wide.`),
    h('p', { class: 'muted' }, f.camera ? `Changed for this flight: ${Object.keys(own).map(k => ({ focal_mm: 'focal length', sensor_width_mm: 'sensor width', used_width: 'share of width', dist: 'distortion' }[k] || k)).join(', ')}.` : P.camera_note),
    f.camera && h('button', { onclick: e => save({ camera: null }, e.target) }, 'Restore the platform’s values'),
    P.thermal && thermalLens(P, f),
    h('h2', { style: 'margin-top:20px' }, 'Heading'),
    h('div', { class: 'field' }, h('span', {}, 'The log’s heading is'), h('select', { onchange: e => save({ heading_ref: e.target.value || null }) },
      [['', `As usual for this platform (${P.heading_ref})`], ['magnetic', 'Magnetic'], ['true', 'True']].map(([k, n]) => h('option', { value: k, selected: k === (f.heading_ref || '') }, n))),
      h('span', {}, 'Extra correction (°)'), h('input', { type: 'number', step: '0.1', value: String(f.heading_offset_deg), onchange: e => save({ heading_offset_deg: e.target.value || 0 }) })),
    r.log && h('p', {}, `${signed(r.heading.correction_deg, 1)}° is added to the log’s heading to get true.`), h('p', { class: 'muted' }, P.heading_note),
    headingCheck(A),
    calibration(A),
    h('h3', {}, 'Check against the horizon and sun'),
    h('p', {}, 'Go to a frame that shows the horizon and tick Guides under the picture. The lines come from the logs: the yellow one should lie on the horizon, and the orange one should run down the sun’s glint.')];
}

/** The thermal camera's lens and sensor (the platform's), for flights whose clips have a thermal video. */
function thermalLens(P, f) {
  const t = P.thermal, c = f.clips.find(x => x.thermal)?.thermal;
  const w = c?.media.width || 640, fov = 2 * Math.atan(t.sensor_width_mm * t.used_width / 2 / t.focal_mm) * 180 / Math.PI;
  return [h('h3', {}, 'Thermal camera', info(P.thermal_note || '')),
    h('table', { class: 'kv' }, [['Focal length', `${t.focal_mm} mm`], ['Sensor width', `${t.sensor_width_mm} mm`],
      ['Horizontal field of view', `${fov.toFixed(1)}° (${w} pixels across)`], ['At 30 m', `${(60 * Math.tan(fov * Math.PI / 360)).toFixed(1)} m wide, ${(6000 * Math.tan(fov * Math.PI / 360) / w).toFixed(1)} cm a pixel`]]
      .map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v)))),
    !c && h('p', { class: 'muted' }, 'This flight’s clips have no thermal video.')];
}

/** The log's heading against the GPS track on straight legs: says whether it looks true or magnetic. */
function headingCheck(A) {
  const c = A.flight.resolved.heading_check, ref = A.flight.resolved.heading.reference;
  if (!c) return h('p', { class: 'muted' }, 'Heading check: this flight has too few straight, steady legs to compare the heading with the track.');
  const now = ref.startsWith('magnetic') ? 'magnetic' : 'true', wrong = c.looks && c.looks !== now;
  return h('div', { class: 'box' + (wrong ? ' warn' : '') },
    h('p', {}, h('b', {}, 'Heading check: '), `on ${c.used} of ${c.legs} straight, steady legs, the log’s heading runs ${signed(c.log_minus_track, 1)}° from the GPS track, and ${signed(c.after_correction, 1)}° after the correction.`),
    c.looks ? h('p', {}, wrong ? `That looks like a ${c.looks} heading, but it is treated as ${now}. Set “The log’s heading is” to ${c.looks[0].toUpperCase() + c.looks.slice(1)} above.` : `That looks like a ${c.looks} heading, as it is treated.`) : null,
    h('p', { class: 'muted' }, 'This assumes the drone flies the way the camera faces, as it usually does.'));
}

/** How the lines with a known length measured, for this flight. */
/** How far the flight's calibration measurements are from their known lengths, on average; `off` past 5%. */
export const CAL_LIMIT = 5;
export function calCheck(A) {
  const got = (A.ann?.meas?.list || []).filter(x => x.kind === 'calibration' && x.known_m && x.length_m != null && x.error_pct != null);
  if (!got.length) return null;
  const mean = got.reduce((a, x) => a + x.error_pct, 0) / got.length;
  return { n: got.length, mean, off: Math.abs(mean) > CAL_LIMIT };
}
/** The warning shown on a flight whose calibration measurements are well off. */
export function calWarning(A) {
  const c = calCheck(A); if (!c?.off) return null;
  return h('div', { class: 'box warn' }, h('p', {}, `Calibration objects measure ${num(Math.abs(c.mean), 1)}% ${c.mean > 0 ? 'too long' : 'too short'} on average (${c.n} measurement${c.n > 1 ? 's' : ''}). Lengths and widths in this flight are likely off by about as much. Check the camera height and the lens values in Setup › Camera, especially the share of the sensor’s width used.`));
}
function calibration(A) {
  const got = (A.ann?.meas?.list || []).filter(x => x.kind === 'calibration' && x.known_m && x.length_m != null);
  const head = h('h3', {}, 'Calibration');
  if (!got.length) return [head, h('p', { class: 'muted' }, 'Measure the calibration rod in Annotate › Calibration on frames that show it, ideally near the middle of the picture and looking straight down. Each one shows how far off the measured length is.')];
  const e = got.map(x => x.error_pct), mean = e.reduce((a, b) => a + b, 0) / e.length, sd = Math.sqrt(e.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, e.length - 1));
  return [head, h('p', {}, `${got.length} measurement${got.length > 1 ? 's' : ''} of a ${got[0].known_m} m object: lengths are ${num(Math.abs(mean), 1)}% ${mean > 0 ? 'too long' : 'too short'} on average${got.length > 1 ? ` (spread ${num(sd, 1)}%)` : ''}.`),
    Math.abs(mean) > CAL_LIMIT && h('p', { style: 'color:var(--alert)' }, `That is more than ${CAL_LIMIT}%. Check the camera height, and the lens values above.`),
    h('table', {}, h('tr', {}, h('th', {}, fmt.zoneShort()), h('th', {}, 'Measured'), h('th', {}, 'Off by'), h('th', {}, 'Height')),
      got.map(x => h('tr', { style: 'cursor:pointer', onclick: () => A.ann.go({ meas: x }, true) }, h('td', { class: 'mono' }, fmt.time(x.utc)), h('td', {}, fmt.dist(x.length_m, 3)), h('td', {}, num(x.error_pct, 1) + '%'), h('td', {}, fmt.alt(x.camera?.altitude_m)))))];
}

/** This computer's settings: who is annotating, how to step, what to show, and the layout. */
export function generalTab(A) {
  const set = A.state.settings || {}, ui = A.ui;
  const save = () => A.saveUI();
  const cacheInfo = h('div', {}, h('p', { class: 'muted' }, 'Looking…'));
  api('about').then(a => cacheInfo.replaceChildren(
    h('p', {}, a.cache_files ? `${a.cache_files} playback cop${a.cache_files > 1 ? 'ies' : 'y'}, ${(a.cache_bytes / 1e9).toFixed(2)} GB.` : 'None made yet.'),
    a.cache_files ? h('button', { onclick: e => { if (confirm('Delete the playback copies? They are made again, a few minutes each, when you next press Play on a clip that needs one.')) busy(e.target, async () => { await api('cache/clear', {}); toast('Playback copies deleted.'); A.side(); }); } }, 'Delete playback copies') : null,
    )).catch(() => {});
  return [
    h('h2', {}, 'General', info('These settings belong to this computer, except the calibration objects’ known lengths, which are the project’s.')),
    h('div', { class: 'field' },
      h('span', {}, 'Annotator'), h('input', { type: 'text', id: 'annotator-input', value: set.annotator || '', placeholder: 'Your name or initials (needed to annotate)', 'aria-label': 'Annotator',
        class: set.annotator ? null : 'needed',
        onchange: e => busy(e.target, async () => { A.state.settings = await api('settings', { annotator: e.target.value }, 'PUT'); toast('Saved.'); A.sync.send('state'); A.side(); }) }),
      h('span', {}, 'Step', info('How far ← → move, and the time between a new follow’s steps. A follow keeps the step it was started with.')), h('select', { 'aria-label': 'Step', onchange: e => { ui.step_s = +e.target.value; save(); } }, [0.5, 1, 2, 5, 10].map(s => h('option', { value: String(s), selected: s === ui.step_s }, `${s} s`))),
      h('span', {}, 'Map background'), h('select', { onchange: e => { ui.map_base = e.target.value; A.map.base(ui.map_base); save(); } },
        [['land', 'Coastline (works offline)'], ['ocean', 'Esri Ocean (needs internet)']].map(([k, n]) => h('option', { value: k, selected: k === ui.map_base }, n)))),
    h('label', { class: 'row', style: 'margin-top:8px' }, h('input', { type: 'checkbox', checked: ui.lossless_measure !== false, 'aria-label': 'Lossless frames while measuring',
      onchange: e => { ui.lossless_measure = e.target.checked; save(); A.side(); } }), 'Lossless frames while measuring',
      info('Paused frames are normally sent as JPEG, quick to step through. On Body Condition and Calibration they are sent as lossless PNG instead: every pixel as the original has it, for placing points and edges, a little slower to step on 4K video.')),
    A.state.project && calibrationSetting(A),
    h('h3', {}, 'Units', info('For the screen only: exports are always in UTC and meters. Short distances are the animal’s lengths and widths, and other measurements; long distances are the vessel’s, and the map’s ruler and grid. Times say which zone they are in.')),
    h('div', { class: 'field' }, [['speed', 'Speed'], ['alt', 'Altitude'], ['dist', 'Short distance'], ['far', 'Long distance'], ['pos', 'Position'], ['time', 'Time of day']].flatMap(([k, n]) => [h('span', {}, n),
      h('select', { 'aria-label': n, onchange: e => { ui.units = { ...DEFAULT_UNITS, ...(ui.units || {}), [k]: e.target.value }; save(); A.uiChanged(); } },
        Object.entries(UNIT_CHOICES[k]).map(([v, label]) => h('option', { value: v, selected: v === ({ ...DEFAULT_UNITS, ...(ui.units || {}) })[k] }, label)))])),
    h('h3', {}, 'Layout', info('Each pane has buttons to minimize (–), maximize (□) and open it in its own window (⧉), for a second screen. Minimized panes wait in the top bar. The layout, and where each separate window was, are remembered on this computer.')),
    h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: !!ui.autofit, onchange: e => { ui.autofit = e.target.checked; save(); if (ui.autofit) A.layout.fitVideo(true); } }),
      'Fit panes to the video automatically'),
    h('div', { class: 'row' }, h('button', { onclick: () => A.layout.fitVideo() }, '⤢ Fit panes to video'), h('button', { onclick: () => { A.layout.reset(); toast('Layout reset.'); } }, 'Reset layout')),
    h('h3', {}, 'Playback copies', info('Small copies of videos larger than 1080p, made for playing. They are kept on this computer and made again when needed.')), cacheInfo,
  ];
}

/** The calibration objects' known lengths, for the whole project. */
function calibrationSetting(A) {
  const T = A.state.project.template;
  return [h('h3', {}, 'Calibration objects', info('Known lengths, for the whole project. Each calibration measurement shows how far off it is, in Annotate › Calibration and in Metrics. Add other objects in Settings › Annotations.')),
    h('div', { class: 'field' }, T.measure.calibration.flatMap(c => [h('span', {}, `${c.name} (m)`),
      h('input', { type: 'number', step: '0.001', min: '0.001', value: c.known_m == null ? '' : String(c.known_m), placeholder: 'not known', 'aria-label': `Known length of ${c.name} (m)`,
        onchange: e => busy(e.target, async () => {
          const t = structuredClone(T); t.measure.calibration.find(d => d.id === c.id).known_m = e.target.value === '' ? null : +e.target.value;
          A.state = await api('project/template', t, 'PUT'); A.ann.load(); A.sync.send('state'); toast('Saved. Measurements of it are worked out again.');
        }) })]))];
}

/** Every key, in one place. The annotation keys are set in Settings › Annotations. */
export function shortcutsTab(A) {
  const T = A.state.project?.template, step = A.ui.step_s;
  const keys = [['Space', 'Play or pause'], ['← →', `Back or forward ${step} s, on whole UTC seconds, on into the next clip at the end`], ['Shift + ← →', `Back or forward ${10 * step} s`],
    [`${MOD} + ← →`, 'Back or forward 10 s'], [`${MOD} + Shift + ← →`, 'Back or forward 30 s'], [', .', 'Previous or next frame'],
    ['Scroll, drag, double-click', 'On the picture: zoom, move, fit'], ['Scroll', 'On the timeline: zoom (Shift + scroll moves along it)'], ['L', 'Show or hide every annotation on the video (Layers ▾ chooses which)'],
    ['Esc', 'Cancel what is being drawn, clear the selection'], [`${MOD} + Z`, 'Undo']];
  const beh = T ? T.follow.behaviors.filter(d => d.key).map(d => [d.key.toUpperCase(), `${d.name} at this frame`]) : [];
  const table = rows => h('table', { class: 'keys' }, rows.map(([k, v]) => h('tr', {}, h('td', {}, h('kbd', {}, k)), h('td', {}, v))));
  const follow = [['A Z V', 'Above water, below water, out of view (carried on to the next step)'], ['1 2 3', 'Place the rostrum tip, blowholes or fluke notch: then click'],
    ['4', 'Place an approximate position (far off, or no part can be made out): then click. Not used for speed'], ['5', 'Place an other point, by its name: then click'], ['H', 'Draw the heading line down the midline: head end first, then the other end'],
    ...beh, ['N', 'Note for this step'], ['G', 'Back to this step’s frame, after looking elsewhere (what is marked stays)'], ['Enter', 'Save this step and go to the next'], ['Backspace', 'Previous step'],
    ['] [', 'Page forward or back through the steps without changing them (also Page Down, Page Up; with Shift, 10 steps)'], ['Home End', 'First step, last step marked'], ['Delete', 'Remove the selected mark (click a mark to select it)']];
  const meas = [['W', 'New body condition measurement: landmarks, then the midline, widths (heights from the side), grades and background'], ['Enter', 'Go on to the next part (the midline is made from the landmarks)'],
    ['1–8', 'While on landmarks: rostrum tip, blowholes, left eye, right eye, insertion, fluke notch, left fluke tip, right fluke tip; then click'],
    ['M', 'While on widths: mirror the selected width, or all widths if none is selected'],
    ['Click, X', 'While on Midline or Background: click to add a point, X or Delete to take out the one picked'],
    ['X', 'Skip the landmark asked for, or the selected width (or click the small × beside a width)'], ['1 2 3', 'While grading: good, medium, poor for the attribute asked'], ['Delete', 'Delete the selected measurement']];
  const cal = [['C', 'Measure the calibration object chosen: click one end, then the other']];
  const exp = [['I', 'Start the clip at the frame on screen (or drag its start bar on the timeline)'], ['O', 'End the clip at the frame on screen (or drag its end bar)']];
  return [h('h2', {}, 'Shortcuts', info('Behavior keys and colors are set in Settings › Annotations. The ← → step is set in General.')), table(keys), h('h3', {}, 'Annotate › Follow'), table(follow), h('h3', {}, 'Annotate › Body Condition'), table(meas), h('h3', {}, 'Annotate › Calibration'), table(cal), h('h3', {}, 'Export'), table(exp)];
}

/** What this program is, what it runs on, and where it keeps things. */
/** About › Updates: asks GitHub for the latest release, only when the button is pressed, and says how to update. */
let update = null;          // the last check: {update} or {error}
function updatesBox(A) {
  const app = A.state.app, u = update?.update;
  const check = h('button', { onclick: e => busy(e.target, async () => {
    try { update = await api('updates/check', {}); } catch (err) { update = { error: err.message }; }
    A.side();
  }) }, update ? 'Check again' : 'Check for updates');
  const out = [h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Updates',
    info(`Asks GitHub for the latest release of ${app.name}, only when you press the button. Nothing is downloaded or installed.`)), check)];
  if (update?.error) out.push(h('p', { style: 'color:var(--alert)' }, update.error));
  else if (u && !u.newer) out.push(h('p', {}, `${app.name} ${u.current} is the latest version.`,
    u.current !== u.latest ? ` (The latest release is ${u.latest}.)` : ''));
  else if (u) {
    out.push(h('p', {}, h('b', {}, `${u.name} is available`), u.published ? ` (published ${u.published.slice(0, 10)})` : '', `. This is ${u.current}.`),
      u.notes ? h('div', { class: 'changelog update-notes' }, ...markdown(u.notes, { prefix: 'release-' })) : null,
      h('p', {}, 'To update: ', u.git ? h('span', {}, 'this folder is a git checkout, so run ', h('code', {}, 'git pull'), ' in it, ')
        : h('span', {}, 'download the release’s zip (“Source code”) from ', h('a', { href: u.url, target: '_blank', rel: 'noopener' }, 'its page'),
          ', and unzip it over ', h('button', { class: 'link', onclick: e => busy(e.target, () => api('reveal', { which: 'program' })) }, 'this folder'), ', '),
        `then quit ${app.name} and double-click the start file. Your projects and settings are kept elsewhere, so they aren’t touched.`),
      h('div', { class: 'row' }, h('a', { class: 'button primary', href: u.url, target: '_blank', rel: 'noopener' }, 'Open the release page')));
  }
  return h('div', { class: 'box', id: 'updates' }, ...out);
}

export function aboutTab(A) {
  const app = A.state.app, paths = h('div', {}, h('p', { class: 'muted' }, 'Looking…')), more = h('div', {});
  const folder = (which, path) => path ? h('button', { class: 'link mono wrap', title: 'Show in the file browser', onclick: e => busy(e.target, () => api('reveal', { which })) }, path) : '–';
  api('about').then(a => {
    paths.replaceChildren(
      h('table', {}, [['This project', 'project', a.project_dir], ['Data folder', 'data', a.data_dir], ['Projects', 'projects', A.state.projects_dir], ['Settings', 'settings', a.settings_dir],
        ['Log file', 'logs', a.log_file], ['Playback copies', 'cache', a.cache_dir]]
        .map(([k, w, v]) => h('tr', {}, h('td', {}, k), h('td', {}, folder(w, v))))),
      h('div', { class: 'row' }, h('button', { onclick: e => busy(e.target, async () => { const r = await saveFile(A, 'diagnostics', {}, 'Save the diagnostics in'); if (r) shown(r.path, 'Saved'); }) }, 'Save diagnostics…'),
        info('A zip to send with a bug report: the log files, this computer’s settings, the program’s and packages’ versions, the project’s settings file and the names and sizes of the files in its folders. No videos, logs’ contents or annotations.')));
    more.replaceChildren(
      h('h3', {}, 'Environment', info('Also Leaflet (BSD-2), three.js (MIT), topojson-client (ISC), and Natural Earth coastlines via world-atlas (ISC). The World Magnetic Model is from NOAA and the British Geological Survey.')),
      h('table', {}, [['Computer', a.os], ['Python', a.python], ...Object.entries(a.packages)].map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', { class: 'mono' }, v || '–')))));
  }).catch(() => {});
  return [
    h('div', { class: 'row about-head' }, h('img', { src: '/static/img/icon.svg', alt: '', width: 64, height: 64 }),
      h('div', {}, h('h2', {}, `${app.name} ${app.version}`), h('p', {}, app.tagline + '.'))),
    h('p', { class: 'muted' }, `${app.name} is a working title. Free software under the GNU General Public License, version 3 or later. How to use it: `,
      h('button', { class: 'link', onclick: () => A.goPage('guide') }, 'Settings › Guide'), '.'),
    updatesBox(A),
    changelog(A),
    h('h3', {}, 'File paths', info('Click a path to open it in the file browser. The log file records what was done and any errors, for finding the cause of a problem.')), paths,
    more,
  ];
}

/** Export: everything that leaves the program, for the flight open. Imagery (the frame on screen, a clip), and data: the
 *  parts ticked, into one new folder. Always in UTC and SI units. */
export function exportTab(A) {
  const f = A.flight, parts = (A.state.export_parts || []).filter(x => x.id !== 'vessel' || f.vessel);
  const ticked = new Set(A.ui.export_parts ?? parts.map(x => x.id));
  const keep = () => { A.ui.export_parts = [...ticked]; A.saveUI(); };
  const boxes = parts.map(x => h('label', { class: 'row export-part' },
    h('input', { type: 'checkbox', checked: ticked.has(x.id), 'aria-label': x.name, onchange: e => { e.target.checked ? ticked.add(x.id) : ticked.delete(x.id); keep(); go.disabled = !parts.some(p => ticked.has(p.id)); } }),
    x.name, info(x.files)));
  const all = on => { for (const x of parts) on ? ticked.add(x.id) : ticked.delete(x.id); keep(); A.side(); };
  const go = h('button', { class: 'primary', disabled: !parts.some(p => ticked.has(p.id)), onclick: e => busy(e.target, async () => {
    const include = parts.filter(p => ticked.has(p.id)).map(p => p.id);
    const folder = await whereTo(A, 'Export into'); if (!folder) return;
    const r = await api(`flight/${f.id}/export`, { open: true, folder, include }); toast(`Exported to ${r.folder}`); }) }, 'Export…');
  return [
    h('h2', {}, 'Export', info('Exports are always in UTC and SI units (meters, seconds, degrees), whatever the screen shows. Each asks where to save, starting where you last saved.')),
    ...frameAndClip(A),
    h('h3', {}, 'Data', info('The parts ticked go into one new folder, named after the flight and the time, in the folder you choose; it opens when done. Its README.txt explains every file and column.')),
    h('div', { class: 'row' }, h('button', { onclick: () => all(true) }, 'Select all'), h('button', { onclick: () => all(false) }, 'Deselect all')),
    h('div', { class: 'export-parts' }, boxes),
    h('div', { class: 'row', style: 'margin-top:8px' }, go, h('button', { onclick: e => busy(e.target, () => api('reveal', { which: 'export' })) }, 'Show the last export'))];
}
