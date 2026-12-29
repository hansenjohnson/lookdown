// The right-hand tabs: Setup (Flight, Sync, Camera), Settings (General, Shortcuts), About. Annotate, Data and Metrics are in annotate.js.
import { h, api, busy, toast, clock, day, zone, num, MOD, UNIT_CHOICES, DEFAULT_UNITS, fmt } from './util.js';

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
    h('div', { class: 'field' }, h('span', {}, 'Name'), h('input', { type: 'text', value: f.name, onchange: e => save({ name: e.target.value }) }),
      h('span', {}, 'Platform'), h('select', { onchange: e => save({ platform: e.target.value, camera: null, heading_ref: null }) }, Object.entries(A.state.platforms).map(([k, p]) => h('option', { value: k, selected: k === f.platform }, p.name)))),
    h('h3', {}, 'Clips'),
    f.clips.map(c => h('div', { class: 'box' + (c.id === A.clip?.id ? ' on' : '') }, h('div', { class: 'row' }, h('button', { class: 'link', onclick: () => A.openClip(c.id) }, c.name), h('span', { class: 'grow muted' }, `${c.media.width}×${c.media.height}, ${(c.media.fps[0] / c.media.fps[1]).toFixed(2)} fps, ${c.media.codec.toUpperCase()}`), tag(r.sync.clips[c.id].level)),
      c.missing && h('p', { style: 'color:var(--alert)' }, 'The video file isn’t there.'))),
    heightSection(A),
    h('h3', {}, 'Export'),
    h('p', {}, 'One row per whole UTC second: time, frame, and the camera’s position, height and direction.'),
    h('a', { class: 'btn', href: `/api/flight/${f.id}/frames.csv?step=1`, download: '' }, 'Export frame table (CSV)'),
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
  return h('div', { class: 'box' },
    f.match_note && h('p', { class: 'note' }, 'Check: ' + f.match_note),
    h('div', { class: 'field' }, h('span', {}, 'Flight log'), choose('log', ready ? got.logs : [], 'Flight log file'),
      h('span', {}, 'Lidar log'), choose('lidar', ready ? got.lidars : [], 'Lidar log file')),
    h('p', { class: 'muted' }, ready ? 'Logs that overlap this flight’s clips come first. Changing the log clears the match to the picture’s movement and the nudge below.' : 'Looking for logs in the data folder…'));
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
  const f = A.flight, r = f.resolved, P = A.state.platforms[f.platform], cur = { ...P.camera, ...(f.camera || {}) };
  const save = (c, el) => busy(el, async () => A.update(await api('flight/' + f.id, c, 'PATCH')));
  const field = (k, label, step) => [h('span', {}, label), h('input', { type: 'number', step, value: String(cur[k]), onchange: e => save({ camera: { ...cur, [k]: e.target.value } }, e.target) })];
  const fov = 2 * Math.atan(cur.sensor_width_mm * cur.used_width / 2 / cur.focal_mm) * 180 / Math.PI;
  return [
    h('h2', {}, 'Lens and sensor'),
    h('div', { class: 'field' }, field('focal_mm', 'Focal length (mm)', '0.01'), field('sensor_width_mm', 'Sensor width (mm)', '0.01'), field('used_width', 'Share of width used', '0.001'),
      h('span', {}, 'Distortion'), h('input', { type: 'text', value: cur.dist.join(', '), title: 'k1, k2, p1, p2, k3', onchange: e => save({ camera: { ...cur, dist: e.target.value.split(/[,\s]+/).filter(Boolean) } }, e.target) })),
    h('p', {}, `Horizontal field of view: ${fov.toFixed(1)}°. At 30 m, the picture is ${(60 * Math.tan(fov * Math.PI / 360)).toFixed(1)} m wide.`),
    h('p', { class: 'muted' }, f.camera ? 'Changed for this flight.' : P.camera_note),
    f.camera && h('button', { onclick: e => save({ camera: null }, e.target) }, 'Restore the platform’s values'),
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
function calibration(A) {
  const got = (A.ann?.items || []).filter(x => x.known_m && x.length_m != null);
  const head = h('h3', {}, 'Calibration');
  if (!got.length) return [head, h('p', { class: 'muted' }, 'Draw a Calibration rod line (in Annotate) on frames that show the rod, ideally near the middle of the picture and looking straight down. Each one shows how far off the measured length is.')];
  const e = got.map(x => x.error_pct), mean = e.reduce((a, b) => a + b, 0) / e.length, sd = Math.sqrt(e.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, e.length - 1));
  return [head, h('p', {}, `${got.length} measurement${got.length > 1 ? 's' : ''} of a ${got[0].known_m} m object: lengths are ${num(Math.abs(mean), 1)}% ${mean > 0 ? 'too long' : 'too short'} on average${got.length > 1 ? ` (spread ${num(sd, 1)}%)` : ''}.`),
    Math.abs(mean) > 3 && h('p', { style: 'color:var(--alert)' }, 'That is more than 3%. Check the camera height, and the lens values above.'),
    h('table', {}, h('tr', {}, h('th', {}, fmt.zoneShort()), h('th', {}, 'Measured'), h('th', {}, 'Off by'), h('th', {}, 'Height')),
      got.map(x => h('tr', { style: 'cursor:pointer', onclick: () => A.ann.go(x) }, h('td', { class: 'mono' }, fmt.time(x.utc)), h('td', {}, fmt.dist(x.length_m, 3)), h('td', {}, num(x.error_pct, 1) + '%'), h('td', {}, fmt.alt(x.camera_height)))))];
}

/** This computer's settings: who is annotating, how to step, what to show, and the layout. */
export function generalTab(A) {
  const set = A.state.settings || {}, ui = A.ui;
  const save = () => A.saveUI();
  const info = h('div', {}, h('p', { class: 'muted' }, 'Looking…'));
  api('about').then(a => info.replaceChildren(
    h('p', {}, a.cache_files ? `${a.cache_files} playback cop${a.cache_files > 1 ? 'ies' : 'y'}, ${(a.cache_bytes / 1e9).toFixed(2)} GB.` : 'None made yet.'),
    a.cache_files ? h('button', { onclick: e => { if (confirm('Delete the playback copies? They are made again, a few minutes each, when you next press Play on a clip that needs one.')) busy(e.target, async () => { await api('cache/clear', {}); toast('Playback copies deleted.'); A.side(); }); } }, 'Delete playback copies') : null,
    h('p', { class: 'muted' }, `These settings belong to this computer. They are kept in ${a.settings_dir}.`))).catch(() => {});
  return [
    h('h2', {}, 'General'),
    h('div', { class: 'field' },
      h('span', {}, 'Annotator'), h('input', { type: 'text', id: 'annotator-input', value: set.annotator || '', placeholder: 'Your name or initials (needed to annotate)', 'aria-label': 'Annotator',
        class: set.annotator ? null : 'needed',
        onchange: e => busy(e.target, async () => { A.state.settings = await api('settings', { annotator: e.target.value }, 'PUT'); toast('Saved.'); A.sync.send('state'); A.side(); }) }),
      h('span', {}, '← → step by'), h('select', { onchange: e => { ui.step_s = +e.target.value; save(); } }, [0.5, 1, 2, 5, 10].map(s => h('option', { value: String(s), selected: s === ui.step_s }, `${s} s`))),
      h('span', {}, 'Map background'), h('select', { onchange: e => { ui.map_base = e.target.value; A.map.base(ui.map_base); save(); } },
        [['land', 'Coastline (works offline)'], ['ocean', 'Esri Ocean (needs internet)']].map(([k, n]) => h('option', { value: k, selected: k === ui.map_base }, n)))),
    h('p', { class: 'muted' }, 'What the video shows (annotations, widths, events, follow steps, the track of nearby positions, labels) is chosen with Layers ▾ above the video, and the picture is adjusted with Picture ▾. The keys are under Shortcuts.'),
    A.state.project && calibrationSetting(A),
    h('h3', {}, 'Units'),
    h('div', { class: 'field' }, [['speed', 'Speed'], ['alt', 'Altitude'], ['dist', 'Distance'], ['pos', 'Position'], ['time', 'Time of day']].flatMap(([k, n]) => [h('span', {}, n),
      h('select', { 'aria-label': n, onchange: e => { ui.units = { ...DEFAULT_UNITS, ...(ui.units || {}), [k]: e.target.value }; save(); A.uiChanged(); } },
        Object.entries(UNIT_CHOICES[k]).map(([v, label]) => h('option', { value: v, selected: v === ({ ...DEFAULT_UNITS, ...(ui.units || {}) })[k] }, label)))])),
    h('p', { class: 'muted' }, 'For the screen only. Times say which zone they are in, and exports are always in UTC and meters.'),
    h('h3', {}, 'Timeline shows'),
    h('div', { class: 'checks' }, A.timeline.feeds().map(f => h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: ui.feeds[f.id] ?? !f.off,
      onchange: e => { ui.feeds[f.id] = e.target.checked; A.timeline.draw(); save(); } }), f.label))),
    h('h3', {}, 'Layout'),
    h('p', {}, 'Each pane has buttons to minimize (–), maximize (□) and open it in its own window (⧉), for a second screen. Minimized panes wait in the top bar. The layout, and where each separate window was, are remembered on this computer.'),
    h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: !!ui.autofit, onchange: e => { ui.autofit = e.target.checked; save(); if (ui.autofit) A.layout.fitVideo(true); } }),
      'Fit panes to the video automatically, after any change to the layout or the window'),
    h('div', { class: 'row' }, h('button', { onclick: () => A.layout.fitVideo() }, '⤢ Fit panes to video'), h('button', { onclick: () => { A.layout.reset(); toast('Layout reset.'); } }, 'Reset layout')),
    h('h3', {}, 'Playback copies'), info,
  ];
}

/** The calibration objects' known lengths, for the whole project. */
function calibrationSetting(A) {
  const T = A.state.project.template;
  return [h('h3', {}, 'Calibration objects'),
    h('div', { class: 'field' }, T.measure.calibration.flatMap(c => [h('span', {}, `${c.name} (m)`),
      h('input', { type: 'number', step: '0.001', min: '0.001', value: c.known_m == null ? '' : String(c.known_m), placeholder: 'not known', 'aria-label': `Known length of ${c.name} (m)`,
        onchange: e => busy(e.target, async () => {
          const t = structuredClone(T); t.measure.calibration.find(d => d.id === c.id).known_m = e.target.value === '' ? null : +e.target.value;
          A.state = await api('project/template', t, 'PUT'); A.ann.load(); A.sync.send('state'); toast('Saved. Measurements of it are worked out again.');
        }) })])),
    h('p', { class: 'muted' }, 'Each calibration measurement shows how far off it is from the known length, here and in Metrics. Add other objects in Settings › Annotations.')];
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
    ...beh, ['N', 'Note for this step'], ['Enter', 'Save this step and go to the next'], ['Backspace', 'Previous step'],
    ['] [', 'Page forward or back through the steps without changing them (also Page Down, Page Up; with Shift, 10 steps)'], ['Home End', 'First step, last step marked'], ['Delete', 'Remove the selected mark (click a mark to select it)']];
  const meas = [['W', 'Body condition: rostrum tip, points down the midline, fluke notch; then landmarks, widths and grades'], ['K', 'Head length: rostrum tip, then blowholes'],
    ['E', 'Other measurement, by its name'], ['C', 'Calibration object (the one chosen)'], ['Enter', 'Finish the midline, or go on to the next part'],
    ['1–6', 'While on landmarks: blowholes, left eye, right eye, peduncle, right fluke tip, left fluke tip; then click'],
    ['X', 'Skip the landmark asked for, or the selected width (or click the small × beside a width)'], ['1 2 3', 'While grading: good, medium, poor for the attribute asked'], ['Delete', 'Delete the selected measurement']];
  return [h('h2', {}, 'Shortcuts'), table(keys), h('h3', {}, 'Annotate › Follow'), table(follow), h('h3', {}, 'Annotate › Measure'), table(meas),
    h('p', { class: 'muted' }, 'Behaviour keys and colors are set in Settings › Annotations. The ← → step is set in General.')];
}

/** What this program is, what it runs on, and where it keeps things. */
export function aboutTab(A) {
  const app = A.state.app, more = h('div', {}, h('p', { class: 'muted' }, 'Looking…'));
  const folder = (which, path) => path ? h('button', { class: 'link mono wrap', title: 'Show in the file browser', onclick: e => busy(e.target, () => api('reveal', { which })) }, path) : '–';
  api('about').then(a => more.replaceChildren(
    h('h3', {}, 'Environment'),
    h('table', {}, [['Computer', a.os], ['Python', a.python], ...Object.entries(a.packages)].map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', { class: 'mono' }, v || '–')))),
    h('p', { class: 'muted' }, 'Also Leaflet (BSD-2), three.js (MIT), topojson-client (ISC), and Natural Earth coastlines via world-atlas (ISC). The World Magnetic Model is from NOAA and the British Geological Survey.'),
    h('h3', {}, 'File Paths'),
    h('table', {}, [['This project', 'project', a.project_dir], ['Data folder', 'data', a.data_dir], ['Settings', 'settings', a.settings_dir], ['Playback copies', 'cache', a.cache_dir]]
      .map(([k, w, v]) => h('tr', {}, h('td', {}, k), h('td', {}, folder(w, v))))),
    h('p', { class: 'muted' }, 'Click a path to open it in the file browser.'))).catch(() => {});
  return [
    h('h2', {}, `${app.name} ${app.version}`), h('p', {}, app.tagline + '.'),
    h('p', { class: 'muted' }, `${app.name} is a working title. Free software under the GNU General Public License, version 3 or later.`),
    more,
  ];
}
