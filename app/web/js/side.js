// Tabs of the Tools pane: Setup (Flight, Sync, Camera), Settings (General, Shortcuts), Export and About. Annotate is in follow.js
// and measure.js; Metrics and Settings › Annotations in annotate.js; Project in project.js.
import { changelog, markdown } from './guide.js';
import { h, api, busy, toast, clock, day, zone, zoneWhy, num, dur, MOD, UNIT_CHOICES, DEFAULT_UNITS, fmt, info } from './util.js';
import { keyEditor } from './keymap.js';
import { frameAndClip, whereTo, shown, saveFile } from './clipexport.js';

const ZONES = Array.from({ length: 53 }, (_, i) => -12 + i / 2);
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

/** Ready to analyze: the flight's setup checked item by item, and marked reviewed by the person who set it up. */
const READY_MARK = { ok: '✓', warn: '!', missing: '✕', na: '–' };
const readyAsked = new WeakMap();          // per state: the checklist asked for, so drawing the page again doesn't ask again
function readyBox(A) {
  const f = A.flight, box = h('div', { class: 'box ready', id: 'ready' }, h('p', { class: 'muted' }, 'Checking the setup…'));
  const mine = readyAsked.get(A.state) || {}; readyAsked.set(A.state, mine);
  (mine[f.id] ||= api(`flight/${f.id}/readiness`)).then(r => {
    const bad = r.items.filter(x => x.state === 'missing').length, warn = r.items.filter(x => x.state === 'warn').length;
    const rv = r.reviewed;
    box.replaceChildren(
      h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Ready to analyze?', info('Everything this flight’s positions, heights and lengths rest on, checked. Look it over (and fix what’s marked), then mark it reviewed. A later change to the setup shows as changed since the review. In a team, only reviewed flights are published.')),
        rv ? h('span', { class: `tag ${rv.stale ? 'fair' : 'good'}`, title: `${rv.by}, ${String(rv.at).replace('T', ' ').replace('Z', ' UTC')}` }, rv.stale ? 'Changed since reviewed' : `Reviewed by ${rv.by}`) : null,
        h('button', { class: rv && !rv.stale ? '' : 'primary', onclick: e => busy(e.target, async () => A.update(await api(`flight/${f.id}/review`, { reviewed: !(rv && !rv.stale) }))) },
          rv && !rv.stale ? 'Clear review' : 'Mark reviewed')),
      h('p', { class: 'muted' }, bad ? `${bad} missing, ${warn} to look at.` : warn ? `${warn} to look at.` : 'All present and checked.'),
      h('table', { class: 'kv ready-list' }, r.items.map(x => h('tr', { class: 'ready-' + x.state }, h('td', { class: 'mark', title: x.state }, READY_MARK[x.state]), h('td', {}, x.name), h('td', { class: 'muted' }, x.detail)))));
  }).catch(e => box.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)));
  return box;
}

/** Setup › Review: the checklist, and marking the flight reviewed. */
export function reviewTab(A) {
  return [h('h2', {}, 'Review'), readyBox(A)];
}

export function flightTab(A) {
  const f = A.flight, save = (c, el) => busy(el, async () => A.update(await api('flight/' + f.id, c, 'PATCH')));
  return [
    h('h2', {}, 'Flight'),
    h('div', { class: 'field' }, h('span', {}, 'Name'), h('input', { type: 'text', value: f.name, 'aria-label': 'Flight name', onchange: e => save({ name: e.target.value }) }),
      h('span', {}, 'Platform'), h('select', { 'aria-label': 'Platform', onchange: e => save({ platform: e.target.value, camera: null, heading_ref: null }) }, Object.entries(A.state.platforms).map(([k, p]) => h('option', { value: k, selected: k === f.platform }, p.name)))),
    more('The platform is the drone and camera: it sets the lens, the sensor and how the log’s heading is read. Clocks and matching are in Sync; the lens, height, heading and calibration in Camera; the checklist in Review.'),
    metaSection(A),
    h('h3', {}, 'Notes'), h('textarea', { rows: 3, style: 'width:100%', 'aria-label': 'Notes', onchange: e => save({ notes: e.target.value }) }, f.notes),
    filesSection(A),
    h('p', { style: 'margin-top:14px' }, h('button', { class: 'danger', onclick: e => { if (confirm(`Remove “${f.name}” from this project? Its clock marks and settings are lost. The video and log files aren’t touched.`)) busy(e.target, async () => A.update(await api('flight/' + f.id, null, 'DELETE'))); } }, 'Remove flight'))];
}

/** Setup › Flight › Metadata: the flight's date, drone, pilot, observer, purpose… typed in, or from its row of the survey's
 *  flight list (a spreadsheet for the whole project), found by its log file's name or its date and flight number. */
const metaAsked = new WeakMap();
function metaSection(A) {
  const f = A.flight, box = h('div', { id: 'flight-meta' }, h('p', { class: 'muted' }, 'Reading…'));
  let ask = metaAsked.get(A.state); if (!ask || ask.fid !== f.id) { ask = { fid: f.id, p: api(`flight/${f.id}/meta`) }; metaAsked.set(A.state, ask); }
  ask.p.then(M => {
    const own = {};
    M.fields.forEach(x => { if (x.source === 'typed') own[x.key] = x.value; });
    const put = (key, v) => {
      const mine = { ...own }; v = v.trim();
      const listed = M.fields.find(x => x.key === key)?.listed || '';
      if (!v || v === listed) delete mine[key]; else mine[key] = v;
      busy(null, async () => A.update(await api('flight/' + f.id, { meta: mine }, 'PATCH')));
    };
    const chooseList = e => busy(e.target, async () => {
      let path = null;
      const r = await api('project/flight-lists', {}).catch(() => ({ unavailable: true }));
      if (!r.unavailable) path = r.path;
      else {
        const c = await api('project/flight-lists');
        path = prompt(`The flight list's file, in the data folder or anywhere (an .xlsx or .csv).${c.files.length ? `\nFound in the data folder:\n  ${c.files.join('\n  ')}` : ''}`, c.files[0] || '');
      }
      if (path) A.update(await api('project/flight-list', { path }, 'PUT'));
    });
    box.replaceChildren(...[
      h('div', { class: 'row' }, h('h3', { class: 'grow', style: 'margin:0' }, 'Metadata', info('Typed in here, or from the survey’s flight list: a spreadsheet (.xlsx or .csv) with a row per flight, for the whole project. Each flight finds its row by its log file’s name (a column such as Flight Record File), or by its date and flight number (such as 1P, from the flight’s name). A value changed here is kept over the list’s, for this flight. Check it in Setup › Review (Metadata checked). Metadata goes into exports (settings.json) and changes no result.'))),
      h('p', { class: 'muted' }, M.list ? `Flight list: ${M.list.split('/').pop()}. ` : 'No flight list for this project. ',
        h('button', { class: 'link', onclick: chooseList }, M.list ? 'Change…' : 'Choose…'),
        M.list ? [' ', h('button', { class: 'link', onclick: e => busy(e.target, async () => A.update(await api('project/flight-list', { path: null }, 'PUT'))) }, 'Stop using it')] : null),
      M.error ? h('p', { class: 'note' }, M.error) : null,
      M.list && !M.error ? h('div', { class: 'field' }, h('span', {}, 'Row'), h('select', { 'aria-label': 'Row of the flight list', title: M.chosen == null && M.row != null ? `Found by ${M.how}` : '', onchange: e => save2(e.target.value) },
        h('option', { value: 'auto', selected: M.chosen == null }, M.chosen == null ? (M.row != null ? M.rows[M.row]?.label : 'None found') : 'Find it by itself'),
        h('option', { value: '-1', selected: M.chosen === -1 }, 'None'),
        ...M.rows.map(r => h('option', { value: String(r.i), selected: M.chosen === r.i }, r.label)))) : null,
      h('table', { class: 'kv meta' }, M.fields.map(x => h('tr', {}, h('td', {}, x.name),
        h('td', {}, h('input', { type: 'text', value: x.value || '', 'aria-label': x.name, style: 'width:100%',
          onchange: e => put(x.key, e.target.value) }))))),
      M.extra.length ? h('details', { class: 'more' }, h('summary', {}, `Other columns of its row (${M.extra.length})`),
        h('table', { class: 'kv' }, M.extra.map(x => h('tr', {}, h('td', {}, x.name), h('td', {}, x.value))))) : null].filter(Boolean));
  }).catch(e => box.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)));
  const save2 = v => busy(null, async () => A.update(await api('flight/' + f.id, { list_row: v === 'auto' ? null : +v }, 'PATCH')));
  return box;
}

/** Setup › Flight › Files: every file the flight uses, in one place: its videos (from its folder) and its logs. */
function filesSection(A) {
  const f = A.flight, dirs = [...new Set(f.clips.map(x => x.path.split('/').slice(0, -1).join('/')))];
  return [h('h3', {}, 'Files', info('Every file the flight uses. Clocks and matching (when each clip starts, the log’s clock) are in Sync.')),
    h('h4', {}, 'Videos'),
    h('p', { class: 'muted' }, dirs.length === 1 ? `In ${dirs[0] || 'the data folder'}` : `In ${dirs.join(', ')}`),
    h('table', { class: 'kv files' }, f.clips.map(x => h('tr', { class: x.id === A.cid ? 'sel' : '' },
      h('td', {}, h('button', { class: 'link', onclick: () => A.openClip(x.id) }, x.path.split('/').pop())),
      h('td', { class: 'muted' }, `${x.media.width}×${x.media.height}, ${(x.media.fps[0] / x.media.fps[1]).toFixed(2)} fps, ${dur(x.media.duration)}${x.thermal ? `; thermal: ${x.thermal.path.split('/').pop()}` : ''}`,
        x.missing ? h('span', { style: 'color:var(--alert)' }, ' (not there)') : null),
      h('td', {}, h('button', { title: 'Take this clip out of the flight (the file isn’t touched)', 'aria-label': `Take ${x.name} out of the flight`, onclick: e => {
        if (confirm(`Take ${x.name} out of “${f.name}”? Its clock mark is lost. The video file isn’t touched, and Look for clips again brings it back.`)) busy(e.target, async () => A.update(await api(`flight/${f.id}/clips/${x.id}`, null, 'DELETE')));
      } }, '×'))))),
    h('div', { class: 'row' }, h('button', { title: 'Read the flight’s folder again: changed videos are read again, and videos in no flight are added', onclick: e => busy(e.target, async () => {
      const st = await api(`flight/${f.id}/reload`, {}), g = st.reloaded; A.update(st);
      const said = [g.added.length && `Added ${g.added.join(', ')}.`, g.changed.length && `Read again: ${g.changed.join(', ')}.`, g.missing.length && `Not there: ${g.missing.join(', ')}.`].filter(Boolean);
      toast(said.length ? said.join(' ') + (g.added.length ? ' Check the log and time zone (Match again).' : '') : 'Nothing has changed in the flight’s folder.');
    }) }, 'Look for clips again')),
    h('h4', {}, 'Logs'),
    logFiles(A)];
}

/** A "Details" fold for the longer explanations, so each page shows its settings first. */
const opened = new Set();          // folds left open stay open when the page is drawn again
function more(...kids) {
  const list = kids.flat().filter(Boolean), key = list.map(k => typeof k === 'string' ? k.slice(0, 40) : '').join('|');
  const d = h('details', { class: 'more', ontoggle: e => e.target.open ? opened.add(key) : opened.delete(key) }, h('summary', {}, 'Details'), ...list.map(k => typeof k === 'string' ? h('p', {}, k) : k));
  if (opened.has(key)) d.open = true;
  return d;
}

/** Camera height above the water: the launch height and how height is worked out. The timeline plots it. */
function heightSection(A) {
  const f = A.flight, r = f.resolved, ht = r.height, laser = ht.median != null;
  const save = (c, el) => busy(el, async () => A.update(await api('flight/' + f.id, c, 'PATCH')));
  if (!r.log) return [h('h2', { style: 'margin-top:20px' }, 'Camera height above the water'), h('p', { class: 'muted' }, 'This flight has no log, so the camera height isn’t known.')];
  return [
    h('h2', { style: 'margin-top:20px' }, 'Camera height above the water'),
    h('div', { class: 'field' },
      h('span', {}, 'Launch height'), h('input', { type: 'text', placeholder: `${ht.launch_m} m assumed`, value: f.launch_height_m == null ? '' : `${num(f.launch_height_m, 2)} m (${num(f.launch_height_m / 0.3048, 1)} ft)`, 'aria-label': 'Launch height above the water',
        onchange: e => busy(e.target, async () => A.update(await api('flight/' + f.id, { launch_height_m: e.target.value.trim() ? length(e.target.value) : null }, 'PATCH'))) }),
      h('span', {}, 'Method'), h('select', { 'aria-label': 'Altitude method', onchange: e => save({ height_source: e.target.value }, e.target) },
        [['auto', 'Automatic (lidar if it has good readings)'], ['lidar', 'Barometer corrected by lidar'], ['barometer', 'Barometer plus launch height']]
          .map(([k, n]) => h('option', { value: k, selected: k === f.height_source, disabled: k === 'lidar' && !laser }, n + (k === 'lidar' && !laser ? ' (no lidar)' : '')))),
      f.lidar ? [h('span', {}, 'Lidar tilt'), h('select', { 'aria-label': 'Tilt that corrects the lidar', title: 'Whose tilt turns the laser’s slant range into a height', onchange: e => save({ lidar_tilt: e.target.value }, e.target) },
        [['aircraft', 'The drone’s pitch and roll (from its log)'], ['box', 'The lidar box’s own tilt reading (as CollatriX)']]
          .map(([k, n]) => h('option', { value: k, selected: k === (f.lidar_tilt || 'aircraft') }, n)))] : null),
    h('p', {}, ht.source === 'lidar'
      ? `Using: barometer corrected by lidar. ${ht.used} good lidar readings of ${ht.readings} in flight (${Math.round(100 * ht.used / ht.readings)}%) put the launch point ${num(ht.median, 1)} m above the water (spread ${num(ht.sd, 1)} m), corrected by ${ht.tilt === 'aircraft' ? 'the drone’s' : 'the lidar box’s'} tilt (median ${num(ht.tilt_median_deg, 1)}°)${(f.lidar_tilt || 'aircraft') === 'aircraft' && ht.tilt === 'box' ? ': the log has no pitch and roll for the drone, so the box’s was used' : ''}.`
      : `Using: barometer plus ${num(ht.launch_m, 2)} m for the launch point${ht.launch_assumed ? ' (assumed: enter the height for this vessel)' : ''}.`),
    laser && ht.source !== 'lidar' && h('p', { class: 'muted' }, `The lidar puts the launch point ${num(ht.median, 1)} m above the water.`),
    more('The launch height is the drone’s height above the water when it took off: type it in feet (6 ft) or meters (1.8 m). The barometer gives the height above the launch point; the launch height (or the lidar) puts it above the water.',
      'The laser reads a slant range when the drone tilts; its range times the cosine of the tilt is the height. The tilt is the drone’s own pitch and roll from its log (cos pitch × cos roll), or the lidar box’s tilt reading (as CollatriX and Dawson et al. use it, leaving out readings tilted 45° or more). The box’s reading comes from its accelerometer alone, which the motors can shake in flight: 20–45° with the drone near level, which pulls every height down.',
      'The timeline’s Height feed shows the height in use, with the lidar’s readings as dots.')];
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
    h('h2', {}, 'Time zones'),
    h('p', {}, `Camera’s clock: ${zone(f.tz_h)}. `, h('span', { class: 'muted' }, zoneWhy(f) + ' Change it in Setup › Flight metadata and files.')),
    h('p', {}, `Local time shown: ${zone(f.local_h)}`, f.position_tz ? h('span', { class: 'muted' }, ` (where the flight was: ${f.position_tz.zone.replace(/_/g, ' ')})`) : h('span', { class: 'muted' }, ' (the camera’s clock: the log has no position)')),
    more('Local time is the time where the survey was, shown beside UTC everywhere and in exports. It is the time zone where the flight log says the flight was, on its date (with daylight saving), from the world’s time zone boundaries (timezone-boundary-builder, © OpenStreetMap contributors, ODbL); over open water, the nearest coast’s within about 300 km.',
      'The camera’s clock is the zone the drone’s clock (and its SRT) was set to, even if wrongly, such as a drone still on Eastern time in the Atlantic zone. It turns the camera’s clock into UTC.'),
    h('h3', {}, 'GPS clock'),
    c && [h('div', { class: 'row' }, h('button', { onclick: () => A.viewer.stepFrames(-1) }, '‹ Frame'), h('button', { onclick: () => A.viewer.stepFrames(1) }, 'Frame ›'), reading, h('button', { class: 'primary', onclick: mark }, 'Set')),
      c.anchor ? h('div', { class: 'box on' }, h('p', {}, h('b', {}, 'Set: '), `“${c.anchor.reading}” is ${clock(c.anchor.utc)} UTC, at ${c.anchor.media_s.toFixed(3)} s.`),
        S.camera.checked && h('p', {}, `The camera’s own clock was ${Math.abs(S.camera.offset_s).toFixed(2)} s ${S.camera.offset_s < 0 ? 'fast' : 'slow'}.`),
        Math.abs(S.camera.offset_s) > 60 && h('p', { style: 'color:var(--alert)' }, 'That is a large error for a camera clock. Check the reading, and the time zones above.'),
        h('div', { class: 'row' }, h('button', { onclick: () => A.viewer.seek(c.anchor.media_s + 0.0002) }, 'Show frame'), h('button', { onclick: e => busy(e.target, async () => A.update(await api(`clip/${c.id}/anchor`, null, 'DELETE'))) }, 'Clear'))) : null,
      more(`Step frame by frame in ${c.name} to the first frame where the seconds change on a filmed GPS clock, then type what it shows (local time or UTC) and press Set.`,
        'If this clip doesn’t show the clock, mark it in the flight’s clip that does: the camera’s clock carries the mark to the others.')],
    h('h3', {}, 'Clips', info('When each clip starts, and how well its clock is known. Which clips the flight has is in Setup › Flight (Files).')),
    f.clips.map(x => { const k = S.clips[x.id];
      return h('div', { class: 'box' + (x.id === c?.id ? ' on' : '') },
        h('div', { class: 'row' }, h('button', { class: 'link grow', style: 'text-align:left', onclick: () => A.openClip(x.id) }, x.name), tag(k.level)),
        h('p', {}, k.utc0 == null ? 'No time yet.' : `Starts ${day(k.utc0)} ${clock(k.utc0)} UTC${pm(k.sigma_s)}`),
        more(k.how + '.')); }),
    h('h3', {}, 'Flight log', info('Which log, lidar log and vessel track the flight uses is chosen in Setup › Flight (Files).')),
    r.log ? h('div', { class: 'box' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, `${r.log.format}, ${r.log.rate_hz} Hz`), tag(S.log.level)),
      h('p', {}, `Its clock is ${Math.abs(S.log.offset_s).toFixed(2)} s ${S.log.offset_s < 0 ? 'fast' : 'slow'}${pm(S.log.sigma_s)}`),
      (S.log.notes || []).map(n => h('p', { class: 'note' }, n)),
      h('div', { class: 'field' }, h('span', {}, 'Move by hand (s)'), h('input', { type: 'number', step: '0.1', value: String(f.log_nudge_s), onchange: e => busy(e.target, async () => A.update(await api('flight/' + f.id, { log_nudge_s: e.target.value || 0 }, 'PATCH'))) })),
      more(S.log.how + '.')) :
      h('p', { class: 'muted' }, 'This flight has no log.'),
    r.log && motionBox(A),
    h('h3', {}, 'Survey vessel'),
    vesselBox(A)];
}

/** Which log and lidar log the flight uses: any in the data folder, those overlapping its clips first. */
const files = {};
function logFiles(A) {
  const f = A.flight, got = files[f.id];
  if (!got) {
    files[f.id] = 'loading';
    api(`flight/${f.id}/files`).then(x => { files[f.id] = x; if (A.page === 'flight' && A.flight?.id === f.id) A.side(); }).catch(e => { files[f.id] = null; toast(e.message, true); });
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
  const use = s => ({ log: s.log?.path || null, lidar: s.lidar?.path || null, vessel: s.vessel?.path || null, tz_h: s.tz_h, created_is_local: s.created_is_local, tz_from: s.tz_from, match_note: s.match_note });
  // the camera's zone, chosen by hand: the logs are matched again in that zone, and the flight takes what fits
  const setZone = e => {
    const z = +e.target.value;
    if (f.motion && !confirm('The match to the picture’s movement and any nudge were worked out with the old clock, and will be cleared. Change the camera’s zone?')) return A.side();
    busy(e.target, async () => {
      const s = await api(`flight/${f.id}/rematch?zone=${z}`);
      A.update(await api('flight/' + f.id, use(s), 'PATCH')); delete files[f.id];
      toast(`Camera’s clock set to ${zone(z)}: log ${s.log ? s.log.path.split('/').pop() : 'none'}${s.lidar ? ', lidar ' + s.lidar.path.split('/').pop() : ''}.`);
    });
  };
  const again = e => busy(e.target, async () => {
    const s = await api(`flight/${f.id}/rematch`), box = e.target.closest('.box').querySelector('.rematch');
    const same = s.log?.path === f.log?.path && s.lidar?.path === f.lidar?.path && s.vessel?.path === f.vessel?.path && s.tz_h === f.tz_h && s.created_is_local === f.created_is_local;
    box.replaceChildren(h('div', { class: 'box' }, same ? h('p', {}, 'The clips suggest the same log and time zone.' + (s.match_note ? ' Check: ' + s.match_note : '')) : [
      h('p', {}, `The clips as they are now suggest: log ${s.log ? s.log.path.split('/').pop() : 'none'}, lidar log ${s.lidar ? s.lidar.path.split('/').pop() : 'none'}, vessel track ${s.vessel ? s.vessel.path.split('/').pop() : 'none'}, local time ${zone(s.tz_h)}.`),
      s.match_note && h('p', { class: 'note' }, 'Check: ' + s.match_note),
      h('button', { class: 'primary', onclick: e2 => busy(e2.target, async () => { A.update(await api('flight/' + f.id, use(s), 'PATCH')); delete files[f.id]; }) }, 'Use these')]));
  });
  return h('div', { class: 'box' },
    f.match_note && h('p', { class: 'note' }, 'Check: ' + f.match_note),
    h('div', { class: 'field' }, h('span', {}, 'Camera’s clock'), h('span', {},
        h('select', { 'aria-label': 'Time zone the camera’s clock was set to', onchange: setZone }, ZONES.map(z => h('option', { value: String(z), selected: z === f.tz_h }, zone(z)))),
        ' ', h('span', { class: 'muted' }, zoneWhy(f))),
      h('span', {}, 'Flight log'), choose('log', ready ? got.logs : [], 'Flight log file'),
      h('span', {}, 'Lidar log'), choose('lidar', ready ? got.lidars : [], 'Lidar log file'),
      h('span', {}, 'Vessel track'), choose('vessel', ready ? got.vessels : [], 'Vessel track file')),
    h('div', { class: 'row' }, h('button', { title: 'Guess the camera’s zone and match the clips to a log again, as when they were found', onclick: again }, 'Match again')), h('div', { class: 'rematch' }),
    ready ? more('Logs that overlap this flight’s clips come first. Changing the log clears the match to the picture’s movement and the nudge below. Match again suggests the logs and time zone again, as when the flight was found.') : h('p', { class: 'muted' }, 'Looking for logs in the data folder…'));
}

/** The survey vessel's track: which file, its clock, how often it has a fix, and the check at takeoff and landing. */
function vesselBox(A) {
  const f = A.flight, V = f.resolved.vessel;
  if (!f.vessel) return h('p', { class: 'muted' }, 'No vessel track. Choose one in Setup › Flight (Files): survey software CSVs with TrkTime, TrkLatitude and TrkLongitude are found when the data folder is searched.');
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
      h('p', { class: 'muted' }, 'Drone and vessel positions should be close at takeoff and landing, but likely not exact: the vessel’s GPS antenna is some way from the drone’s launch spot.'),
      h('table', { class: 'kv' }, h('tr', {}, ['', 'From the vessel’s GPS', 'Closest along its track'].map(x => h('th', {}, x))),
        L.points.map(p => h('tr', {}, h('td', {}, p.what === 'takeoff' ? 'Takeoff' : 'Landing'),
          h('td', {}, p.distance_m == null ? 'no vessel position' : `${m(p.distance_m)} at ${num(p.bearing_deg, 0)}°`),
          h('td', {}, m(p.closest_m))))),
      L.suggested_offset_s != null && Math.abs(L.suggested_offset_s) >= 1 && h('div', { class: 'row' },
        h('span', { class: 'grow' }, `Takeoff and landing both line up best with the vessel’s times moved ${L.suggested_offset_s > 0 ? '+' : ''}${num(L.suggested_offset_s, 1)} s.`),
        h('button', { onclick: e => set((V.offset_s || 0) + L.suggested_offset_s, e.target) }, 'Apply'))]);
}

/** Timing the log by the picture's movement: start it, watch it, see how it came out. */
function motionBox(A) {
  const f = A.flight, m = f.resolved.motion, job = f.motion_job;
  const run = e => busy(e.target, async () => { A.update(await api(`flight/${f.id}/motion`, {})); A.watchJobs(); });
  return h('div', { class: 'box' }, h('b', {}, 'Match the log to the picture’s movement'),
    more('When the camera turns, the picture slides. This lines up those slides with the turns in the log, to about a tenth of a second. It reads each clip once (a minute or two each), and needs some turning in flight.'),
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
    (() => { const wide = 60 * Math.tan(fov * Math.PI / 360), px = clip?.media.width;      // at 30 m, looking straight down
      return h('p', {}, `Horizontal field of view${clip ? ` for ${clip.name}` : ''}: ${fov.toFixed(1)}°. At 30 m, the picture is ${wide.toFixed(1)} m wide`
        + (px ? `, and each pixel covers ${(100 * wide / px).toFixed(1)} cm (ground sampling distance, ${px} pixels across, looking straight down).` : '.')); })(),
    f.camera && h('p', { class: 'muted' }, `Changed for this flight: ${Object.keys(own).map(k => ({ focal_mm: 'focal length', sensor_width_mm: 'sensor width', used_width: 'share of width', dist: 'distortion' }[k] || k)).join(', ')}.`),
    f.camera && h('button', { onclick: e => save({ camera: null }, e.target) }, 'Restore the platform’s values'),
    more(by ? (auto ? `The share of width used is chosen by each clip’s frame rate (${rule}).` : 'The share of width used is set for this flight, for every clip. Empty it to choose it by frame rate again.') +
      (clip ? ` ${clip.name}: ${clip.media.width}×${clip.media.height} at ${num(fps, 2)} fps, so ${used}.` : '') : null, f.camera ? null : P.camera_note),
    zoomNote(A),
    P.thermal && thermalLens(P, f),
    f.clips.some(c => c.thermal) && alignBox(A),
    heightSection(A),
    h('h2', { style: 'margin-top:20px' }, 'Heading'),
    h('div', { class: 'field' }, h('span', {}, 'The log’s heading is'), h('select', { onchange: e => save({ heading_ref: e.target.value || null }) },
      [['', `As usual for this platform (${P.heading_ref})`], ['magnetic', 'Magnetic'], ['true', 'True']].map(([k, n]) => h('option', { value: k, selected: k === (f.heading_ref || '') }, n))),
      h('span', {}, 'Extra correction (°)'), h('input', { type: 'number', step: '0.1', value: String(f.heading_offset_deg), onchange: e => save({ heading_offset_deg: e.target.value || 0 }) })),
    r.log && h('p', {}, `${signed(r.heading.correction_deg, 1)}° is added to the log’s heading to get true.`), more(P.heading_note),
    headingCheck(A),
    h('h3', {}, 'Check against the horizon and sun'),
    more('Go to a frame that shows the horizon and tick Guides under the picture. The lines come from the logs: the yellow one should lie on the horizon, and the orange one should run down the sun’s glint.'),
    horizonFit(A),
    calibrationSection(A)];
}

/** Where a clip was filmed zoomed in (its SRT's focal length): the lens is narrowed as much there, frame by frame. */
function zoomNote(A) {
  const z = A.flight.resolved.zoomed || {}, all = [...A.flight.clips, ...A.flight.clips.map(c => c.thermal).filter(Boolean)];
  const rows = Object.entries(z).flatMap(([id, list]) => (list || []).map(([a, b, k]) => [all.find(c => c.id === id), a, b, k])).filter(r => r[0]);
  if (!rows.length) return null;
  return h('div', { class: 'box' }, h('b', {}, 'Zoomed in', info('The camera zoomed in (digitally, or to its telephoto camera) for these stretches, as its SRT says. The lens is narrowed as much there, frame by frame, for positions, lengths and the guides. Marks for Fit to horizon or calibration work on zoomed frames too.')),
    h('table', { class: 'kv' }, rows.map(([c, a, b, k]) => h('tr', {}, h('td', {}, h('button', { class: 'link', onclick: () => A.goClip(c.id, a + 0.0002) }, `${c.name} ${num(a, 1)}–${num(b, 1)} s`)), h('td', {}, `${num(k, 2)}×`)))));
}

/** RGB–thermal alignment: the same feature clicked in a clip's RGB video and then its thermal video, a few times, gives how
 *  the thermal camera is turned against the wide one (and how wide it sees). It places markups drawn on one video on the
 *  other, and thermal positions on the water. */
function alignBox(A) {
  const f = A.flight, al = f.thermal_align, pairs = al?.pairs || [], pick = A.alignPick;
  const others = A.state.project.flights.filter(x => x.id !== f.id && x.platform === f.platform && x.clips.some(c => c.thermal) && !(x.thermal_align?.pairs || []).length);
  const start = () => {
    if (!A.clip?.thermal) return toast('Open a clip that has a thermal video first.');
    if (A.viewer.playing) A.viewer.pause();
    A.alignPick = { step: 'thermal', clip: A.cid, t: A.viewer.t, thermal: null };
    if (A.ui.view !== 'thermal') A.setView('thermal'); else { A.side(); A.viewer.draw(); }
    toast('Click a clear feature in the thermal video: a corner of the vessel, a buoy, a whale’s blowholes.');
  };
  const way = (x, pos, neg) => Math.abs(x) < 0.005 ? `0° ${pos}` : `${num(Math.abs(x), 2)}° ${x > 0 ? pos : neg}`;
  return h('div', { class: 'box', id: 'thermal-align' },
    h('div', { class: 'row' }, h('b', { class: 'grow' }, 'RGB–thermal alignment',
      info('The two cameras sit side by side on the gimbal, but the published lenses don’t say exactly how the thermal camera is turned against the wide one (often about a degree: tens of pixels in a 4K picture), or exactly how wide it sees. Click a clear feature in the thermal video (where one is harder to find) and then the same feature in the RGB video, at the same moment, a few times, spread across the thermal picture. One pair gives its turn left-right and up-down; two, its roll; three or more, its field of view too. The alignment places markups drawn on one video on the other, and thermal positions on the water. It counts as setup (Setup › Review).')),
      pick ? null : h('button', { onclick: start }, 'Mark a pair here')),
    pick ? h('div', { class: 'note' }, h('p', {}, pick.step === 'thermal' ? 'Click a clear feature in the thermal video.' : 'Now click the same feature in the RGB video.'),
      h('div', { class: 'row' }, h('button', { onclick: () => A.alignKey('escape') }, 'Cancel'))) : null,
    al ? h('p', {}, `Against the RGB camera, the thermal camera points ${way(al.yaw_deg, 'right', 'left')} and ${way(al.pitch_deg, 'up', 'down')}, rolled ${way(al.roll_deg, 'clockwise', 'counterclockwise')}`,
      al.solved?.includes('scale') ? `, and sees ${Math.abs(al.scale - 1) < 0.0005 ? 'as wide as published' : `${num(Math.abs(1 / al.scale - 1) * 100, 1)}% ${al.scale > 1 ? 'narrower' : 'wider'} than published`}` : '', pairs.length ? `, from ${pairs.length} pair${pairs.length === 1 ? '' : 's'}` : '',
      al.copied_from ? `, from ${al.copied_from}` : '', '.', pairs.length > 1 ? h('span', { class: 'muted' }, ` Fits within ${num(al.rms_px, 1)} RGB pixels.`) : null)
      : h('p', { class: 'muted' }, 'Not aligned: the published lenses are used, so markups shown on the other video may be some way off.'),
    al?.scale_dropped ? h('p', { class: 'note' }, 'The pairs disagree about the field of view, so it was left as published: check each pair was the same feature.') : null,
    pairs.length ? h('table', { class: 'kv' }, pairs.map((q, i) => h('tr', {},
      h('td', {}, h('button', { class: 'link', onclick: () => A.goClip(q.clip, q.media_s + 0.0002) }, `${f.clips.find(c => c.id === q.clip)?.name || '?'} at ${num(q.media_s, 1)} s`)),
      h('td', { class: 'muted' }, al?.per_pair?.[i] != null && pairs.length > 1 ? `off by ${num(al.per_pair[i], 1)} px` : ''),
      h('td', {}, h('button', { 'aria-label': 'Remove this pair', title: 'Remove this pair', onclick: e => busy(e.target, async () => A.update(await api(`flight/${f.id}/thermal-align/${i}`, null, 'DELETE'))) }, '×'))))) : null,
    h('div', { class: 'row' },
      pairs.length && others.length ? h('button', { title: `Give this alignment to the ${others.length} other flight${others.length === 1 ? '' : 's'} of this drone with thermal videos and no pairs of their own`,
        onclick: e => busy(e.target, async () => { A.update(await api(`flight/${f.id}/thermal-align/copy`, {})); toast(`Given to ${others.length} other flight${others.length === 1 ? '' : 's'}.`); }) }, `Use for ${others.length} other flight${others.length === 1 ? '' : 's'}`) : null,
      al ? h('button', { class: 'link', onclick: e => { if (confirm('Clear the alignment (and its pairs)?')) busy(e.target, async () => A.update(await api(`flight/${f.id}/thermal-align`, null, 'DELETE'))); } }, 'Clear the alignment') : null));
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
/** Fit to horizon: points marked along the real horizon on a frame or more give a correction to the log's camera pitch and
 *  roll for the whole flight (and say if the field of view looks off). */
function horizonFit(A) {
  const f = A.flight, at = f.attitude, marks = at?.marks || [], pick = A.horizonPick;
  const start = () => {
    if (!A.viewer.pose?.position) return toast('Go to a frame of the flight with a camera position (and the horizon in view) first.');
    if (A.viewer.playing) A.viewer.pause();
    A.horizonPick = { pts: [] }; if (!A.viewer.guides) { A.viewer.guides = true; }
    A.viewer.draw(); A.side(); toast('Click two or more points along the real horizon, then Enter.');
  };
  return h('div', { class: 'box', id: 'horizon-fit' },
    h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Fit to horizon',
      info('If the yellow horizon from the log lies above or below the real horizon, the log’s camera pitch (or roll) is off, as with a gimbal that isn’t calibrated. Mark the real horizon on a frame or more to work out a correction for the whole flight. It changes where things are on the water on tilted frames; frames looking straight down barely change. With marks on frames tilted differently, it also says if the field of view looks off (the lens’s focal length or share of width), which a pitch correction can’t fix.')),
      pick ? null : h('button', { onclick: start }, 'Mark the horizon here')),
    pick ? h('div', { class: 'note' }, h('p', {}, `Click points along the real horizon (${pick.pts.length} so far). Enter saves the mark, Backspace takes out the last point, Esc stops.`),
      h('div', { class: 'row' }, h('button', { class: 'primary', disabled: pick.pts.length < 2, onclick: () => A.horizonKey('enter') }, 'Save mark'), h('button', { onclick: () => A.horizonKey('escape') }, 'Cancel'))) : null,
    at ? h('p', {}, `Correction: pitch ${at.pitch_deg > 0 ? '+' : ''}${num(at.pitch_deg, 2)}°, roll ${at.roll_deg > 0 ? '+' : ''}${num(at.roll_deg, 2)}°, from ${marks.length} mark${marks.length === 1 ? '' : 's'}`,
      at.rms_deg != null ? h('span', { class: 'muted' }, ` (fits within ${num(at.rms_deg, 2)}°)`) : null, '.') : h('p', { class: 'muted' }, 'No correction: the log’s pitch and roll are used as they are.'),
    at?.fov_scale ? h('p', { class: 'note' }, `The marks agree better with a field of view about ${num(Math.abs(at.fov_scale - 1) * 100, 0)}% ${at.fov_scale > 1 ? 'narrower' : 'wider'} than the lens settings above give. Check the focal length and share of width (not changed here).`)
      : at && at.spread_deg > 0.5 && marks.length > 1 ? h('p', { class: 'note' }, `The marks disagree by up to ${num(at.spread_deg, 1)}°: check that each was on the real horizon, and the log’s time (Setup › Sync).`) : null,
    marks.length ? h('table', { class: 'kv' }, marks.map((m, i) => h('tr', {},
      h('td', {}, h('button', { class: 'link', onclick: () => A.goClip(m.clip, m.media_s + 0.0002) }, `${A.flight.clips.find(c => c.id === m.clip || c.thermal?.id === m.clip)?.name || '?'} at ${num(m.media_s, 1)} s`)),
      h('td', { class: 'muted' }, at?.per_mark?.[i] != null ? `off by ${num(at.per_mark[i], 2)}°` : ''),
      h('td', {}, h('button', { 'aria-label': 'Remove this mark', title: 'Remove this mark', onclick: e => busy(e.target, async () => A.update(await api(`flight/${f.id}/horizon/${i}`, null, 'DELETE'))) }, '×'))))) : null,
    marks.length ? h('button', { class: 'link', onclick: e => { if (confirm('Clear every horizon mark and the correction?')) busy(e.target, async () => A.update(await api(`flight/${f.id}/horizon`, null, 'DELETE'))); } }, 'Clear the correction') : null);
}

function headingCheck(A) {
  const c = A.flight.resolved.heading_check, ref = A.flight.resolved.heading.reference;
  if (!c) return h('p', { class: 'muted' }, 'Heading check: this flight has too few straight, steady legs to compare the heading with the track.');
  const now = ref.startsWith('magnetic') ? 'magnetic' : 'true', wrong = c.looks && c.looks !== now;
  return h('div', { class: 'box' + (wrong ? ' warn' : '') },
    h('p', {}, h('b', {}, 'Heading check: '), `on ${c.used} of ${c.legs} straight, steady legs, the log’s heading runs ${signed(c.log_minus_track, 1)}° from the GPS track, and ${signed(c.after_correction, 1)}° after the correction.`),
    c.looks ? h('p', {}, wrong ? `That looks like a ${c.looks} heading, but it is treated as ${now}. Set “The log’s heading is” to ${c.looks[0].toUpperCase() + c.looks.slice(1)} above.` : `That looks like a ${c.looks} heading, as it is treated.`) : null,
    more('On straight, steady legs the drone usually flies the way the camera faces, so a true heading runs close to the GPS track and a magnetic one runs off it by the declination.'));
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

/** Setup › Camera › Calibration: measuring objects of known length on this flight, and the objects and their known lengths
 *  (for the whole project; the lead's, in a team). */
function calibrationSection(A) {
  const T = A.state.project.template, inUse = new Set((A.ann?.meas?.list || []).filter(x => x.kind === 'calibration').map(x => x.type));
  const save = (el, change) => busy(el, async () => {
    const t = structuredClone(T); change(t.measure.calibration);
    A.state = await api('project/template', t, 'PUT'); await A.ann.load(); A.sync.send('state'); A.side(); toast('Saved. Measurements of it are worked out again.');
  });
  return [h('h2', { style: 'margin-top:20px' }, 'Calibration'),
    h('h3', {}, 'Objects and known lengths', info('For the whole project. Each calibration measurement shows how far off it is from its object’s known length. “m up”: how high above the water the object lies (0 for one on the water). An object on a deck is measured at the deck’s height, so a beam or a rod on deck can calibrate too; make one object for each height, such as each vessel’s deck.')),
    h('table', { class: 'defs cal-objects' }, T.measure.calibration.map((c, i) => h('tr', {},
      h('td', {}, h('input', { type: 'text', value: c.name, 'aria-label': 'Object name', onchange: e => save(e.target, L => { L[i].name = e.target.value; }) })),
      h('td', { class: 'nowrap' }, h('input', { type: 'number', step: '0.001', min: '0.001', style: 'width:6em', value: c.known_m == null ? '' : String(c.known_m), placeholder: 'not known',
        'aria-label': `Known length of ${c.name} (m)`, onchange: e => save(e.target, L => { L[i].known_m = e.target.value === '' ? null : +e.target.value; }) }), ' m'),
      h('td', { class: 'nowrap', title: 'Height above the water where it lies, such as a deck: it is measured at that height' }, h('input', { type: 'number', step: '0.01', min: '0', max: '50', style: 'width:5em', value: c.above_water_m ? String(c.above_water_m) : '', placeholder: '0',
        'aria-label': `Height of ${c.name} above the water (m)`, onchange: e => save(e.target, L => { L[i].above_water_m = e.target.value === '' ? 0 : +e.target.value; }) }), ' m up'),
      h('td', {}, inUse.has(c.id) ? null : h('button', { 'aria-label': `Remove ${c.name}`, title: 'Remove this object', onclick: e => save(e.target, L => { L.splice(i, 1); }) }, '×'))))),
    h('button', { onclick: e => save(e.target, L => { L.push({ name: `Object ${L.length + 1}`, known_m: null }); }) }, 'Add an object'),
    h('div', { class: 'unlocked', style: 'margin-top:14px' }, A.ann.meas.calTab())];
}

/** Every key, in one place. The annotation keys are set in Settings › Annotations. */
export function shortcutsTab(A) {
  const T = A.state.project?.template, step = A.ui.step_s;
  const keys = [['Space', 'Play or pause'], ['← →', `Back or forward ${step} s, on whole UTC seconds, on into the next clip at the end`], ['Shift + ← →', `Back or forward ${10 * step} s`],
    [`${MOD} + ← →`, 'Back or forward 10 s'], [`${MOD} + Shift + ← →`, 'Back or forward 30 s'], [', .', 'Previous or next frame'],
    ['Scroll, drag, double-click', 'On the picture: zoom, move, fit'], ['Scroll', 'On the timeline: zoom (Shift + scroll moves along it)'], ['L', 'Show or hide every annotation on the video (Layers ▾ chooses which)'], ['T', 'Switch between the RGB and thermal video, for a clip filmed with both'],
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
  const cats = T ? (T.markup?.categories || []).filter(d => d.key).map(d => d.key.toUpperCase()).join(' ') : '';
  const mk = [['1 2 3 4 5', 'Step 1, the tool: point, path, polygon, frame or clip'], ['Click', 'Place a point or the path’s or polygon’s next point; with no tool, select a markup'],
    ['Enter, double-click', 'Step 2: finish the path or polygon, or use the frame or clip; step 3: save the markup'], ['Backspace', 'While drawing: take out the last point'],
    ['I O', 'Making a clip: start or end it at the frame on screen'], [cats, 'Step 3: its category (None, Measurement, Region of interest, Showcase, Flag, Issue, Other)'],
    ['Esc', 'Cancel the markup being made'], ['Delete', 'Delete the selected markup']];
  const exp = [['I', 'Start the clip at the frame on screen (or drag its start bar on the timeline)'], ['O', 'End the clip at the frame on screen (or drag its end bar)']];
  return [h('h2', {}, 'Shortcuts', info('Behavior keys and colors are the project’s, set in Settings › Annotations. The ← → step is set in General.')),
    ...keyEditor(A),
    h('details', { class: 'more', style: 'margin-top:14px' }, h('summary', {}, 'Every key, as the program has them'),
      h('p', { class: 'muted' }, 'The program’s own keys; those changed above work in their place.'),
      table(keys), h('h3', {}, 'Annotate › Follow'), table(follow), h('h3', {}, 'Annotate › Body Condition'), table(meas), h('h3', {}, 'Annotate › Markup'), table(mk), h('h3', {}, 'Setup › Camera › Calibration'), table(cal), h('h3', {}, 'Export'), table(exp))];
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
