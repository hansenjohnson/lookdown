// The Project tab: this project (its name, data folder and flights), the other projects, and finding flights to add.
import { h, api, busy, toast, day, clock, dur, zone, info } from './util.js';
import { pickFolder, modal } from './dialogs.js';

const when = (t, ms = 0) => t == null ? '–' : `${day(t)} ${clock(t, 0, ms)}`;
const start = f => {           // a flight's first moment, local time (roughly, for a flight not opened since the program started)
  const c = f.clips[0], u = c && (f.resolved?.sync.clips[c.id]?.utc0 ?? f.start_utc);
  return u == null ? null : u + f.tz_h * 3600;
};

/** The Project tab, with a project open. */
export function projectTab(A) {
  if (!A.state.project) return [h('h2', {}, 'No project open'),
    h('p', {}, 'Create one below, or open one in ', h('button', { class: 'link', onclick: () => A.goPage('saved') }, 'Saved'), '.'), newProject(A)];
  const p = A.state.project, fl = p.flights;
  const changeRoot = e => busy(e.target, async () => {
    const d = await pickFolder('Where is the data folder (the videos and logs)?', p.data_root || undefined); if (!d) return;
    A.update(await api('project/relocate', { data_root: d }));
  });
  return [
    h('h2', {}, 'This project'),
    h('div', { class: 'field' },
      h('span', {}, 'Name'), h('input', { type: 'text', value: p.name, 'aria-label': 'Project name', onchange: e => busy(e.target, async () => A.update(await api('project', { name: e.target.value }, 'PATCH'))) }),
      h('span', {}, 'Data folder'), h('div', { class: 'pick' }, h('input', { type: 'text', readonly: true, value: p.data_root || 'Not chosen on this computer', 'aria-label': 'Data folder', title: p.data_root || '' }),
        h('button', { onclick: changeRoot }, 'Change…'))),
    p.root_missing ? h('p', { class: 'note' }, p.data_root ? 'The data folder isn’t there. Is the drive connected? If it has a new name or letter, press Change… and choose it.' : 'Choose where the data folder is on this computer.')
      : h('p', { class: 'muted' }, 'The data folder is only read. Where it is is remembered on each computer, so it can be another drive letter or name on another.'),
    h('div', { class: 'row' }, h('button', { class: 'primary', disabled: p.root_missing, onclick: e => findFlights(A, e.target) }, 'Find flights…'),
      h('button', { title: 'Open the project’s folder: its annotations, exports and cache', onclick: e => busy(e.target, () => api('reveal', { which: 'project' })) }, 'Show project folder'),
      h('span', { class: 'grow' }), h('button', { onclick: e => busy(e.target, async () => A.update(await api('project/close', {}))) }, 'Close project')),
    h('h3', {}, `Flights (${fl.length})`),
    fl.length ? h('div', { class: 'scrollbox', 'data-keep': 'flights' }, h('table', { class: 'ann flights' },
      h('thead', {}, h('tr', {}, ['Flight', 'Starts (local)', 'Clips', 'Log', ''].map(t => h('th', {}, t)))),
      h('tbody', {}, fl.map(f => h('tr', { class: f.id === A.fid ? 'sel' : '', onclick: () => A.openFlight(f.id) },
        h('td', {}, h('b', {}, f.name)), h('td', { class: 'mono' }, when(start(f))), h('td', {}, String(f.clips.length)),
        h('td', { title: f.log?.path || '' }, f.log ? f.log.path.split('/').pop() : h('span', { class: 'muted' }, 'none')),
        h('td', {}, f.match_note ? h('span', { class: 'tag fair', title: f.match_note }, 'Check') : '')))))) :
      h('p', { class: 'muted' }, 'No flights yet. Find flights… looks through the data folder.')];
}

/** A new project: a name and the data folder (Project › Current, only while no project is open). */
function newProject(A) {
  const st = A.state;
  const name = h('input', { type: 'text', placeholder: 'Right whales 2026', 'aria-label': 'New project name' });
  const data = h('input', { type: 'text', 'aria-label': 'Data folder for the new project', value: st.settings?.last_data_root || '' });
  return h('div', { class: 'box' }, h('b', {}, 'New project'), info('A name and the folder with the videos and logs are all it needs. The data folder is only read; the project keeps its own small files in the projects folder.'),
    h('div', { class: 'field' }, h('span', {}, 'Name'), name, h('span', {}, 'Data folder'),
      h('div', { class: 'pick' }, data, h('button', { onclick: async () => { const p = await pickFolder('Where are the videos and logs?', data.value || undefined).catch(() => null); if (p) data.value = p; } }, 'Browse…'))),
    h('button', { class: 'primary', onclick: e => busy(e.target, async () => {
      A.update(await api('project/new', { name: name.value, data_root: data.value })); A.goPage?.('project'); setTimeout(() => findFlights(A), 300);
    }) }, 'Create project'));
}

/** Project › Saved: every project on this computer (the one open marked). */
export function savedTab(A) {
  const st = A.state, cur = st.project?.folder;
  const open = (f, b) => busy(b, async () => { await A.update(await api('project/open', { folder: f })); A.goPage?.('project'); });
  const all = st.projects;
  return [h('h2', {}, 'Projects'),
    all.length ? h('table', { class: 'ann projects' }, h('tbody', {}, all.map(x => { const now = x.folder === cur;
      return h('tr', { class: now ? 'sel' : null, onclick: e => now ? A.goPage?.('project') : open(x.folder, e.currentTarget) },
        h('td', {}, h('b', {}, x.name), x.elsewhere ? h('div', { class: 'muted', style: 'white-space:normal' }, x.folder) : null),
        h('td', { class: 'muted' }, `${x.flights} flight${x.flights === 1 ? '' : 's'}`), h('td', { class: 'muted' }, day(x.changed)),
        h('td', { class: 'acts' }, now ? h('span', { class: 'muted' }, 'Open now') : h('button', {}, 'Open'))); }))) : h('p', { class: 'muted' }, 'No projects yet: create one in ', h('button', { class: 'link', onclick: () => A.goPage('project') }, 'Current'), '.'),
    h('div', { class: 'row', style: 'margin-top:8px' },
      h('button', { title: st.projects_dir, onclick: e => busy(e.target, () => api('reveal', { which: 'projects' })) }, 'Show projects folder'),
      h('button', { title: 'Open a project kept in another folder', onclick: async e => { const f = await pickFolder('Open a project', undefined, true); if (f) open(f, e.target); } }, 'Open from another folder…'))];
}

// ------------------------------------------------------------------ finding flights
/** Look through the data folder (or a folder of it), saying how far it has got. */
async function search(sub, say) {
  const poll = setInterval(async () => { const p = await api('scan').catch(() => null); if (p?.total) say(`Reading ${p.done} of ${p.total} new files…`); }, 400);
  try { return await api('scan', { sub }); } finally { clearInterval(poll); }
}

/** The importer: every folder of videos found, as a table to tick, with its log, lidar log and time zone. */
export async function findFlights(A, btn) {
  const out = await modal(close => {
    const S = { found: null, rows: [], sub: '', filter: '', showIgnored: false, last: null };
    const status = h('p', { class: 'muted' }, 'Looking through the data folder…');
    const body = h('div', { class: 'scroll', 'data-keep': 'import' }), count = h('span', { class: 'muted' });
    const addBtn = h('button', { class: 'primary', disabled: true, onclick: e => busy(e.target, async () => {
      const picks = S.rows.filter(r => r.use && !r.ignored);
      close(await api('flights', { flights: picks.map(({ use, ignored, _i, ...f }) => f) }));
    }) }, 'Add');
    const where = h('span', { class: 'mono' }, 'All of the data folder');
    const visible = () => S.rows.filter(r => (S.showIgnored || !r.ignored) && (!S.filter || `${r.name} ${r.folder}`.toLowerCase().includes(S.filter.toLowerCase())));
    const near = (r, list) => {                       // logs within a day of the flight, nearest first, and the chosen one
      const u = r.start_local == null ? null : r.start_local - r.tz_h * 3600;
      const got = list.filter(g => u == null || Math.abs(g.start - u) < 86400).sort((a, b) => Math.abs(a.start - u) - Math.abs(b.start - u));
      return u == null ? list : got;
    };
    const pick = (r, key, list) => h('select', { 'aria-label': key === 'log' ? 'Flight log' : 'Lidar log', onchange: e => { const g = list.find(x => x.path === e.target.value); r[key] = g ? { path: g.path, importer: g.importer } : null; } },
      h('option', { value: '' }, 'None'), near(r, list).map(g => h('option', { value: g.path, selected: g.path === r[key]?.path, title: g.path }, `${g.path.split('/').pop()} (${clock(g.start, 0, 0)}–${clock(g.end, 0, 0)} UTC)`)));
    const tick = (r, on) => { r.use = on; };
    function draw() {
      const rows = visible(), ign = S.rows.filter(r => r.ignored).length;
      const groups = {};
      for (const r of rows) (groups[r.start_local == null ? 'Unknown date' : day(r.start_local)] ||= []).push(r);
      const keep = body.scrollTop;
      body.replaceChildren(rows.length ? h('table', { class: 'ann import' },
        h('thead', {}, h('tr', {}, h('th', {}, ''), ['Flight name', 'Folder', 'Starts (local)', 'Clips', 'Platform', 'Flight log', 'Lidar log', 'Local time', ''].map(t => h('th', {}, t)))),
        Object.entries(groups).map(([d, rs]) => h('tbody', {},
          h('tr', { class: 'group' }, h('td', {}, h('input', { type: 'checkbox', 'aria-label': `Tick all of ${d}`, checked: rs.every(r => r.use), onchange: e => { rs.forEach(r => tick(r, e.target.checked)); draw(); } })),
            h('td', { colspan: 9 }, h('b', {}, d), h('span', { class: 'muted' }, `  ${rs.length} folder${rs.length === 1 ? '' : 's'}`))),
          rs.map(r => h('tr', { class: r.ignored ? 'ignored' : '' },
            h('td', {}, h('input', { type: 'checkbox', checked: r.use, disabled: r.ignored, 'aria-label': `Add ${r.folder}`, onclick: e => {
              const all = visible(), i = all.indexOf(r);
              if (e.shiftKey && S.last != null) { const [a, b] = [Math.min(S.last, i), Math.max(S.last, i)]; all.slice(a, b + 1).forEach(x => { if (!x.ignored) tick(x, e.target.checked); }); }
              else tick(r, e.target.checked);
              S.last = i; draw();
            } })),
            h('td', {}, h('input', { type: 'text', value: r.name, 'aria-label': 'Flight name', style: 'width:12em', oninput: e => { r.name = e.target.value; } })),
            h('td', { class: 'muted', title: r.folder }, r.folder),
            h('td', { class: 'mono' }, r.start_local == null ? '–' : clock(r.start_local, 0, 0)),
            h('td', { title: r.clips.map(c => `${c.name} (${dur(c.media.duration)}, ${c.media.width}×${c.media.height}${c.srt ? ', SRT' : ''}${c.proxy ? ', LRF' : ''})`).join('\n') },
              `${r.clips.length} · ${dur(r.clips.reduce((a, c) => a + c.media.duration, 0))}`),
            h('td', {}, h('select', { 'aria-label': 'Platform', title: r.platform_guessed ? 'A guess: check it' : '', class: r.platform_guessed ? 'guess' : '', onchange: e => { r.platform = e.target.value; } },
              Object.entries(S.found.platforms).map(([k, n]) => h('option', { value: k, selected: k === r.platform }, n)))),
            h('td', {}, pick(r, 'log', S.found.logs)), h('td', {}, pick(r, 'lidar', S.found.lidars)),
            h('td', {}, h('select', { 'aria-label': 'Local time', onchange: e => { r.tz_h = +e.target.value; } },
              Array.from({ length: 53 }, (_, i) => -12 + i / 2).map(z => h('option', { value: String(z), selected: z === r.tz_h }, zone(z))))),
            h('td', {}, r.ignored ? h('span', { class: 'muted' }, 'Ignored') : r.match_note ? h('span', { class: 'tag fair', title: r.match_note }, 'Check') : '')))))) :
        h('p', {}, S.rows.length ? 'Nothing matches.' : 'No new videos were found here.'),
        S.found.problems.length ? h('details', { class: 'box warn' }, h('summary', {}, `${S.found.problems.length} file${S.found.problems.length === 1 ? '' : 's'} couldn’t be used`),
          S.found.problems.map(p => h('p', {}, `${p.file}: ${p.why}`))) : null);
      body.scrollTop = keep;
      const n = S.rows.filter(r => r.use && !r.ignored).length;
      count.textContent = `${n} of ${S.rows.filter(r => !r.ignored).length} ticked${ign ? `, ${ign} ignored` : ''}`;
      addBtn.textContent = n ? `Add ${n} flight${n === 1 ? '' : 's'}` : 'Add'; addBtn.disabled = !n;
      ignToggle.lastChild.textContent = ` Show ignored (${ign})`;
    }
    const setIgnored = (rs, on) => busy(null, async () => {
      const folders = new Set(A.state.project.ignored || []);
      rs.forEach(r => { on ? folders.add(r.folder) : folders.delete(r.folder); r.ignored = on; if (on) r.use = false; });
      A.state = await api('project/ignored', { folders: [...folders] }, 'PUT'); draw();
    });
    async function run() {
      status.textContent = 'Looking through the data folder…'; addBtn.disabled = true;
      try {
        S.found = await search(S.sub, t => { status.textContent = t; });
        S.rows = S.found.flights.map((f, i) => ({ ...f, use: !f.ignored, _i: i }));
        const checks = S.rows.filter(r => r.match_note && !r.ignored).length;
        status.textContent = `${S.rows.length} folder${S.rows.length === 1 ? '' : 's'} of new videos${checks ? `; ${checks} marked Check (hover for why)` : ''}.`;
        draw();
      } catch (e) { status.textContent = e.message; }
    }
    const ignToggle = h('label', { class: 'row' }, h('input', { type: 'checkbox', onchange: e => { S.showIgnored = e.target.checked; draw(); } }), h('span', {}, ' Show ignored'));
    setTimeout(run);
    return [h('h2', {}, 'Find flights'),
      h('div', { class: 'row' }, h('span', {}, 'Look in'), where,
        h('button', { onclick: async () => {
          const root = A.state.project.data_root, d = await pickFolder('Look in which folder of the data folder?', root); if (!d) return;
          const norm = s => s.replace(/\\/g, '/').replace(/\/+$/, ''), r = norm(root), x = norm(d);
          if (x !== r && !x.startsWith(r + '/')) return toast('Choose a folder inside the data folder.', true);
          S.sub = x === r ? '' : x.slice(r.length + 1); where.textContent = S.sub || 'All of the data folder'; run();
        } }, 'Choose…'), h('button', { onclick: run }, 'Look again'), h('span', { class: 'grow' }), status),
      h('div', { class: 'row', style: 'margin:6px 0' }, h('input', { type: 'search', placeholder: 'Filter by name or folder', 'aria-label': 'Filter', oninput: e => { S.filter = e.target.value; draw(); } }),
        h('button', { onclick: () => { visible().forEach(r => { if (!r.ignored) r.use = true; }); draw(); } }, 'Tick all'),
        h('button', { onclick: () => { visible().forEach(r => { r.use = false; }); draw(); } }, 'Tick none'),
        h('button', { title: 'Don’t offer the ticked folders shown again, such as another drone’s', onclick: () => setIgnored(visible().filter(r => r.use && !r.ignored), true) }, 'Ignore ticked'),
        ignToggle,
        h('button', { title: 'Offer the ignored folders shown again', onclick: () => setIgnored(visible().filter(r => r.ignored), false) }, 'Stop ignoring shown'),
        h('span', { class: 'grow' }), h('span', { class: 'muted' }, 'Shift-click ticks a range.')),
      body,
      h('div', { class: 'foot' }, count, h('span', { class: 'grow' }), h('button', { onclick: () => close(null) }, 'Cancel'), addBtn)];
  }, 'wide');
  if (out) A.update(out);
}
