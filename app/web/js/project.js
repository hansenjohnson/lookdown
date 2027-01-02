// The Project tab: this project (its name, data folder and flights), the other projects, and finding flights to add.
import { h, api, busy, toast, day, clock, dur, zone, zoneWhy, info, num } from './util.js';
import { STATES, statusTag, liveStatus, readiness } from './status.js';
import { pickFolder, modal } from './dialogs.js';
import { myFlights } from './team.js';

const when = (t, ms = 0) => t == null ? '–' : `${day(t)} ${clock(t, 0, ms)}`;
const start = f => {           // a flight's first moment, local time (roughly, for a flight not opened since the program started)
  const c = f.clips[0], u = c && (f.resolved?.sync.clips[c.id]?.utc0 ?? f.start_utc);
  return u == null ? null : u + (f.local_h ?? f.tz_h) * 3600;
};

/** The Project tab, with a project open. */
export function projectTab(A) {
  if (!A.state.project) return [h('h2', {}, 'No project open'),
    h('p', {}, 'Create one below, or open one in ', h('button', { class: 'link', onclick: () => A.goPage('saved') }, 'Saved'), '.'), newProject(A)];
  const p = A.state.project, fl = p.flights, analyst = p.team?.role === 'analyst';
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
    h('div', { class: 'row' }, analyst ? null : h('button', { class: 'primary', disabled: p.root_missing, onclick: e => findFlights(A, e.target) }, 'Find flights…'),
      h('button', { title: 'Open the project’s folder: its annotations, exports and cache', onclick: e => busy(e.target, () => api('reveal', { which: 'project' })) }, 'Show project folder'),
      h('span', { class: 'grow' }), h('button', { onclick: e => busy(e.target, async () => A.update(await api('project/close', {}))) }, 'Close project')),
    ...(analyst ? [myFlights(A)] : flightList(A, fl)),
    fl.length ? h('h3', { style: 'margin-top:18px' }, 'Batch processing', info('Work done for many flights at once, one after another in the background, while you go on working.')) : null,
    fl.length ? playbackBox(A) : null,
    fl.length && !analyst ? motionBatchBox(A) : null];
}

/** Playback copies kept with the raw data: made once for every video too big (or the wrong kind) to play in the browser,
 *  into a folder of the data folder, so every project and computer using the drive plays them at once. */
let preparePoll = null;
function playbackBox(A) {
  const j = A.state.prepare, running = j && !j.done;
  const box = h('div', { class: 'box', id: 'playback-box' });
  const head = h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Playback copies',
    info([h('p', {}, '4K videos (and others the browser can’t play) need a smaller copy to play. Made here, the copies are kept with the raw data, in a folder at the top of the data folder, so every project and computer using this drive plays them straight away.'),
      h('p', {}, 'Each copy is checked against its original (its length and frames). Paused frames and measurements always come from the originals. Without these, each computer makes its own copy the first time a clip is played.')])));
  box.append(head);
  if (running) {
    head.append(h('button', { onclick: e => busy(e.target, async () => A.update(await api('project/prepare', null, 'DELETE'))) }, 'Stop'));
    box.append(h('p', {}, `Making ${j.made + 1} of ${j.total}: ${j.current} (${Math.round(100 * j.progress)}% of all)`));
    clearTimeout(preparePoll);
    preparePoll = setTimeout(async () => { const st = await api('state').catch(() => null); if (!st || A.state.project?.folder !== st.project?.folder) return;
      if (st.prepare?.done) return A.update(st);       // finished: the clip on screen plays from its new copy
      A.state = st; document.getElementById('playback-box')?.replaceWith(playbackBox(A)); }, 1500);       // only this box: typing elsewhere goes on
  } else {
    const note = h('p', { class: 'muted' }, 'Looking…'), which = h('div');
    const show = h('button', { hidden: true, title: 'Open the folder of playback copies, in the data folder', onclick: e => busy(e.target, () => api('reveal', { which: 'playback' })) }, 'Show copies folder');
    head.append(show);
    head.append(h('button', { onclick: e => busy(e.target, async () => { A.update(await api('project/prepare', {})); toast('Making playback copies, one after another. You can go on working.'); }) }, 'Make playback copies…'));
    api('project/prepare').then(r => {
      show.hidden = !r.there;
      note.textContent = !r.writable ? `The data folder can’t be written to, so copies can’t be kept there.`
        : r.todo ? `${r.todo} video${r.todo > 1 ? 's' : ''} still need${r.todo > 1 ? '' : 's'} a copy (kept in ${r.folder}).` : `Every video that needs one has a copy (in ${r.folder}).`;
      if (r.todo) which.replaceChildren(h('details', {}, h('summary', {}, 'Which'), h('ul', {}, r.names.map(n => h('li', {}, n)))));
    }).catch(() => note.textContent = '');
    box.append(note, which);
    if (j?.done) box.append(h('p', { class: 'muted' }, `Last time: ${j.made} made${j.stopped ? ', then stopped' : ''}.`), ...j.errors.map(x => h('p', { style: 'color:var(--alert)' }, x)));
  }
  return box;
}

/** Batch processing › Log-video synchronization: match every flight's log to its picture's movement (Setup › Sync), one
 *  flight after another. */
let motionPoll = null, motionOpen = false, wasBusy = false;
function motionBatchBox(A) {
  const box = h('div', { class: 'box', id: 'motion-box' });
  const head = h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Log-video synchronization',
    info('Matches each flight’s log to its picture’s movement (as Match in Setup › Sync does): the turns of the camera in the log are lined up with the picture sliding, to about a tenth of a second. Each flight’s clips are read once, a minute or two each. Flights already matched are left as they are unless you choose Match again.')));
  box.append(head, h('p', { class: 'muted' }, 'Looking…'));
  fillMotion(A, box, head);
  return box;
}
/** Fill the box once the counts are in, all at once, so it never shrinks in between (which pulled the page's scroll up). */
function fillMotion(A, box, head) {
  const NAMES = { matched: 'matched', failed: 'couldn’t be matched', not_matched: 'not matched yet', queued: 'waiting', running: 'reading now', error: 'stopped by a problem' };
  api('project/motion').then(M => {
    const n = M.counts, busyNow = (n.queued || 0) + (n.running || 0), run = M.flights.find(f => f.state === 'running');
    const todo = M.flights.filter(f => f.log && f.state !== 'matched' && f.state !== 'queued' && f.state !== 'running').length;
    head.replaceChildren(head.firstChild);
    if (busyNow) head.append(h('button', { onclick: e => busy(e.target, async () => { A.update(await api('project/motion', null, 'DELETE')); }) }, 'Stop'));
    else head.append(h('button', { disabled: !todo, onclick: e => busy(e.target, async () => { const r = await api('project/motion', {}); A.update(r.state); toast(`${r.started} flight${r.started === 1 ? '' : 's'} to match, one after another.${r.skipped.length ? ` Left out: ${r.skipped.join('; ')}` : ''}`, !!r.skipped.length, !!r.skipped.length); }) },
      todo ? `Match ${todo} flight${todo === 1 ? '' : 's'}` : 'All matched'));
    box.replaceChildren(...[head,
      h('p', {}, Object.entries(n).map(([k, v]) => `${v} ${NAMES[k] || k}`).join(' · ')),
      run ? h('p', {}, `Reading ${run.name}${run.clip ? `, ${run.clip}` : ''}: ${Math.round(100 * (run.progress || 0))}%`) : null,
      h('details', { open: motionOpen, ontoggle: e => { motionOpen = e.target.open; } }, h('summary', {}, 'Each flight'), h('table', { class: 'kv' }, M.flights.map(f => h('tr', {}, h('td', {}, f.name),
        h('td', {}, !f.log ? h('span', { class: 'muted' }, 'no log') : f.state === 'matched' ? `matched ±${num(f.sigma_s, 2)} s` : h('span', { class: f.state === 'failed' || f.state === 'error' ? 'note' : 'muted', title: f.why || '' }, NAMES[f.state] + (f.why ? `: ${f.why}` : ''))))))),
      !busyNow && n.matched ? h('button', { class: 'link', onclick: e => { if (confirm('Match every flight again, including those already matched?')) busy(e.target, async () => { const r = await api('project/motion', { redo: true }); A.update(r.state); }); } }, 'Match every flight again') : null].filter(Boolean));
    clearTimeout(motionPoll);
    // while it runs, only this box is drawn again (the rest of the page, and anything being typed, stays as it is)
    if (busyNow) motionPoll = setTimeout(() => { if (box.isConnected && A.page === 'project') fillMotion(A, box, head); }, 2000);
    else if (wasBusy) { wasBusy = false; api('state').then(st => A.update(st)).catch(() => {}); }      // finished: the flights' setup and readiness
    if (busyNow) wasBusy = true;
  }).catch(e => box.replaceChildren(head, h('p', { style: 'color:var(--alert)' }, e.message)));
}

/** The project's flights, with their status (and whether their setup was reviewed), filtered by status. Click one to open it. */
export function flightList(A, fl, title = 'Flights') {
  const want = A.ui.flight_filter || 'all';
  const shown = fl.filter(f => want === 'all' || liveStatus(A, f).state === want);
  const count = s => fl.filter(f => liveStatus(A, f).state === s).length;
  return [h('div', { class: 'row', style: 'margin-top:14px' }, h('h3', { class: 'grow', style: 'margin:0' }, `${title} (${fl.length})`),
      fl.length ? h('select', { 'aria-label': 'Show flights', onchange: e => { A.ui.flight_filter = e.target.value; A.saveUI(); A.side(); } },
        h('option', { value: 'all', selected: want === 'all' }, 'All'),
        ...Object.entries(STATES).map(([k, n]) => h('option', { value: k, selected: want === k }, `${n} (${count(k)})`))) : null),
    fl.length ? h('div', { class: 'scrollbox', 'data-keep': 'flights' }, h('table', { class: 'ann flights' },
      h('thead', {}, h('tr', {}, ['Flight', 'Starts (local)', 'Clips', 'Log', 'Setup', 'Status'].map(t => h('th', {}, t)))),
      h('tbody', {}, shown.map(f => h('tr', { class: f.id === A.fid ? 'sel' : '', 'data-fid': f.id, onclick: () => A.openFlight(f.id) },
        h('td', {}, h('b', {}, f.name)), h('td', { class: 'mono' }, when(start(f))), h('td', {}, String(f.clips.length)),
        h('td', { title: f.log?.path || '' }, f.log ? f.log.path.split('/').pop() : h('span', { class: 'muted' }, 'none')),
        h('td', {}, reviewTag(f)),
        h('td', {}, statusTag(liveStatus(A, f)))))))) :
      h('p', { class: 'muted' }, 'No flights yet. Find flights… looks through the data folder.'),
    fl.length && !shown.length ? h('p', { class: 'muted' }, 'No flights with that status.') : null];
}

/** Whether a flight is ready to analyze (Setup › Review): the same words as the top bar's tag. */
export function reviewTag(f) {
  const r = readiness(f);
  return r.cls === 'none' ? h('span', { class: 'muted', title: r.title }, r.text) : h('span', { class: `tag ${r.cls}`, title: r.title }, r.text);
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
  const remove = (x, b) => {
    if (!confirm(x.elsewhere ? `Take ${x.name} off this list? Its folder (${x.folder}) isn’t touched, and Open from another folder brings it back.`
      : `Delete ${x.name}? Its folder, with its annotations, goes to the ${/Win/.test(navigator.platform) ? 'Recycle Bin' : 'Trash'}, where it can be got back.`)) return;
    busy(b, async () => { const r = await api('project/remove', { folder: x.folder }); A.update(r.state); toast(r.done === 'trash' ? `${x.name} moved to the ${/Win/.test(navigator.platform) ? 'Recycle Bin' : 'Trash'}.` : `${x.name} taken off the list.`); });
  };
  return [h('h2', {}, 'Projects'),
    all.length ? h('table', { class: 'ann projects' }, h('tbody', {}, all.map(x => { const now = x.folder === cur;
      return h('tr', { class: now ? 'sel' : null, onclick: e => now ? A.goPage?.('project') : open(x.folder, e.currentTarget) },
        h('td', {}, h('b', {}, x.name), x.elsewhere ? h('div', { class: 'muted', style: 'white-space:normal' }, x.folder) : null),
        h('td', { class: 'muted' }, `${x.flights} flight${x.flights === 1 ? '' : 's'}`), h('td', { class: 'muted' }, day(x.changed)),
        h('td', { class: 'acts' }, now ? h('span', { class: 'muted' }, 'Open now') : [h('button', {}, 'Open'), ' ',
          h('button', { class: 'link', title: x.elsewhere ? 'Take it off this list (its folder isn’t touched)' : 'Move it to the Trash', onclick: e => { e.stopPropagation(); remove(x, e.target); } }, x.elsewhere ? 'Remove' : 'Delete')])); }))) : h('p', { class: 'muted' }, 'No projects yet: create one in ', h('button', { class: 'link', onclick: () => A.goPage('project') }, 'Current'), '.'),
    h('div', { class: 'row', style: 'margin-top:8px' },
      h('button', { title: 'Look in the projects folder again (for projects copied in or removed outside the program)', onclick: e => busy(e.target, async () => A.update(await api('state'))) }, 'Refresh'),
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
        h('thead', {}, h('tr', {}, h('th', {}, ''), ['Flight name', 'Folder', 'Starts (local)', 'Clips', 'Platform', 'Flight log', 'Lidar log', 'Camera clock', ''].map(t => h('th', {}, t)))),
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
            h('td', { class: 'mono', title: zoneWhy(r) + ' Change it after adding, in Setup › Flight metadata and files.' }, zone(r.tz_h)),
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
