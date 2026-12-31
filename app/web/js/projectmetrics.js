// Project › Summary: every started flight's metrics together, each identified individual (EGNO) across flights, and every
// flight's markup.
import { h, api, busy, num, fmt, info } from './util.js';
import { saveFile, shown } from './clipexport.js';
import { projectMarkupSection } from './markup.js';

const dur = s => s == null ? '–' : s < 120 ? `${Math.round(s)} s` : s >= 3600 ? `${(s / 3600).toFixed(1)} h` : `${Math.round(s / 60)} min`;
const st = (x, f = v => num(v, 2)) => x?.n ? `${f(x.mean)}${x.sd != null ? ` ± ${f(x.sd)}` : ''} (n ${x.n})` : '–';

const openRows = new Set();          // flights opened in the table stay open when the page is drawn again

/** What opens under a flight's row: its follows, its body condition measurements, its calibration, and a way to open it. */
function detail(A, f) {
  const D = f.detail;
  if (!D) return h('p', { class: 'muted' }, f.problem || 'Nothing more.');
  const t = (head, rows) => h('table', { class: 'kv pm-sub' }, h('tr', {}, head.map(x => h('th', {}, x))), rows);
  return h('div', {},
    h('p', { class: 'muted' }, [`${f.animals} animal${f.animals === 1 ? '' : 's'} (${f.identified} with an EGNO)`,
      f.status && `${f.status}${f.marked_by ? `, marked by ${f.marked_by}` : ''}`,
      D.calibration.n ? `calibration ${D.calibration.mean_error_pct > 0 ? '+' : ''}${num(D.calibration.mean_error_pct, 1)}% (${D.calibration.n})` : 'no calibration measured'].filter(Boolean).join(' · ')),
    D.follows.length ? [h('b', {}, 'Follows'), t(['Follow', 'EGNO', 'Time', 'Above / below / out', 'Blows', 'Per min', 'Swim speed'],
      D.follows.map(x => h('tr', {}, h('td', {}, x.label + (x.open ? ' (no end)' : '')), h('td', {}, x.egno || '–'), h('td', {}, dur(x.duration_s)),
        h('td', {}, `${dur(x.time_above_s)} / ${dur(x.time_below_s)} / ${dur(x.time_out_s)}`), h('td', {}, String(x.blows)), h('td', {}, num(x.blows_per_min, 2)),
        h('td', {}, x.swim_speed_mps == null ? '–' : fmt.speed(x.swim_speed_mps)))))] : h('p', { class: 'muted' }, 'No follows.'),
    D.body_condition.length ? [h('b', {}, 'Body condition'), t(['Field ID', 'EGNO', 'View', 'Grade', 'Length', 'BAI', 'Volume'],
      D.body_condition.map(x => h('tr', { class: x.complete ? '' : 'muted' }, h('td', {}, x.field_id), h('td', {}, x.egno || '–'), h('td', {}, x.view || '–'),
        h('td', {}, x.grade == null ? '–' : String(x.grade)), h('td', {}, x.complete ? fmt.dist(x.length_m) : 'not complete'),
        h('td', {}, x.complete ? num(x.bai, 1) : '–'), h('td', {}, x.complete ? num(x.volume_m3, 1) + ' m³' : '–'))))] : h('p', { class: 'muted' }, 'No body condition measurements.'),
    f.analyst ? null : h('div', { class: 'row', style: 'margin-top:6px' }, h('span', { class: 'grow' }), h('button', { onclick: e => { e.stopPropagation(); A.openFlight(f.flight_id); } }, 'Open this flight')));
}

export function summaryTab(A) {
  if (!A.state.project) return [h('p', { class: 'muted' }, 'Open a project first.')];
  const lead = A.state.project?.team?.role === 'lead', src = lead && A.ui.metrics_source === 'team' ? 'team' : 'mine';
  const q = src === 'team' ? '?source=team' : '';
  const body = h('div', { id: 'project-metrics' }, h('p', { class: 'muted' }, 'Working out every started flight…'));
  const save = which => busy(null, async () => { const r = await saveFile(A, `project/metrics/${which}.csv${q}`, {}, 'Save the table in'); if (r) shown(r.path, 'Saved'); });
  const pick = lead ? h('select', { 'aria-label': 'Whose annotations', onchange: e => { A.ui.metrics_source = e.target.value; A.saveUI(); A.side(); } },
    h('option', { value: 'mine', selected: src === 'mine' }, 'Your annotations'), h('option', { value: 'team', selected: src === 'team' }, 'The team’s (as copied)')) : null;
  api('project/metrics' + q).then(M => {
    const T = M.totals;
    body.replaceChildren(
      h('table', { class: 'kv' }, [
        ['Flights', `${T.flights} started`], ['Follows', `${T.follows}, ${dur(T.follow_s)} in all`],
        ['Blow rate', T.blows_per_min == null ? '–' : `${num(T.blows_per_min, 2)} per minute of follow (${T.blows} blows)`],
        ['Body condition', `${T.body_condition_complete} complete measurements of ${T.individuals} identified individuals${T.unidentified ? `, and ${T.unidentified} of animals without an EGNO` : ''}`],
      ].map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v)))),
      h('div', { class: 'row' }, h('h3', { class: 'grow' }, 'Flights'), h('button', { onclick: () => save('flights') }, 'Save as CSV…')),
      M.flights.length ? h('div', { class: 'scrollbox', 'data-keep': 'pm-flights' }, h('table', { class: 'ann' },
        h('thead', {}, h('tr', {}, ['Flight', 'Status', 'Follows', 'Time', 'Above / below', 'Blows per min', 'Body condition'].map(t => h('th', {}, t)))),
        h('tbody', {}, M.flights.flatMap(f => { const key = `${f.flight_id}|${f.analyst || ''}|${f.round || 1}`, on = openRows.has(key);
          const row = h('tr', { class: 'pm-row' + (on ? ' sel' : ''), style: 'cursor:pointer', title: f.problem || (on ? 'Close' : 'More about this flight'),
            onclick: () => { on ? openRows.delete(key) : openRows.add(key); A.side(); } },
          h('td', {}, h('span', { class: 'muted' }, on ? '▾ ' : '▸ '), h('b', {}, f.flight), f.analyst ? h('span', { class: 'muted' }, ` · ${f.analyst}${f.round > 1 ? `, round ${f.round}` : ''}`) : null), h('td', {}, f.status), h('td', {}, f.problem ? h('span', { style: 'color:var(--alert)' }, 'Couldn’t be worked out') : String(f.follows)),
          h('td', {}, dur(f.follow_s)), h('td', {}, f.follow_s ? `${dur(f.time_above_s)} / ${dur(f.time_below_s)}` : '–'),
          h('td', {}, num(f.blows_per_min, 2)), h('td', {}, f.body_condition ? `${f.body_condition_complete} of ${f.body_condition} complete` : '–'));
          return on ? [row, h('tr', { class: 'pm-detail' }, h('td', { colspan: 7 }, detail(A, f)))] : [row]; })))) :
        h('p', { class: 'muted' }, 'No flight has been started yet.'),
      h('div', { class: 'row' }, h('h3', { class: 'grow' }, 'Individuals (EGNO)', info('Complete body condition measurements from above, rostrum tip to fluke notch, of animals with an EGNO, across every flight. A measure leaves out measurements with a poor grade that bears on it, as in This flight.')),
        h('button', { onclick: () => save('individuals') }, 'Save as CSV…'), h('button', { onclick: () => save('measurements') }, 'Measurements…')),
      M.individuals.length ? h('div', { class: 'scrollbox', 'data-keep': 'pm-ind' }, h('table', { class: 'ann' },
        h('thead', {}, h('tr', {}, ['EGNO', 'Flights', 'Length', 'BAI', 'Volume'].map(t => h('th', {}, t)))),
        h('tbody', {}, M.individuals.map(x => h('tr', {}, h('td', {}, h('b', {}, x.egno)), h('td', {}, String(x.flights)),
          h('td', {}, st(x.length_m, fmt.dist)), h('td', {}, st(x.bai, v => num(v, 1))), h('td', {}, st(x.volume_m3, v => num(v, 1) + ' m³'))))))) :
        h('p', { class: 'muted' }, 'No complete body condition measurement of an animal with an EGNO yet.'));
  }).catch(e => body.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)));
  return [h('div', { class: 'row' }, h('h2', { class: 'grow' }, 'Summary', info('The whole project together: every started flight’s metrics, each identified individual across flights, and every flight’s markup. Each flight is worked out as in Metrics › This flight, from its setup and annotations, and kept until either changes. Leading a team, choose the team’s annotations to see every analyst’s, as last copied to the team folder (for the metrics).')), pick), body,
    ...projectMarkupSection(A)];
}
