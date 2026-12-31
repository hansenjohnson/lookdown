// Project › Team: share a project with a team (the lead), join one (an analyst), and each one's own view of it.
// Working alone, a project has no team and nothing here changes how it works.
import { h, api, busy, toast, info } from './util.js';
import { pickFolder, modal } from './dialogs.js';
import { statusTag } from './status.js';
import { saveFile, shown } from './clipexport.js';

const ago = t => {
  if (!t) return 'never';
  const s = (Date.now() - Date.parse(t)) / 1000;
  return s < 60 ? 'just now' : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : t.slice(0, 10);
};
const TYPE_NOTE = 'What the analyst annotates in it. Each assignment of a flight to the same analyst is a round of its own: its own annotations.';

export function teamTab(A) {
  const p = A.state.project;
  if (!p) return [h('h2', {}, 'Join a team'), joinBox(A)];
  if (!p.team) return [h('h2', {}, 'Team', info('Working alone, nothing here is needed. A team shares one project: the lead finds and reviews flights, publishes them and assigns them; each analyst annotates their own on their own computer, and their work is copied to a shared folder (OneDrive or SharePoint, say) for the lead.')),
    shareBox(A), h('h3', {}, 'Join a team'), h('p', { class: 'muted' }, 'To join a team as an analyst, close this project first (Project › Current › Close project); joining makes a project of its own.')];
  const body = h('div', {}, h('p', { class: 'muted' }, 'Looking at the team folder…'));
  api('team').then(T => body.replaceChildren(...(T.missing ? locateBox(A, T) : T.role === 'lead' ? leadView(A, T) : analystView(A, T)).filter(Boolean)))
    .catch(e => body.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)));
  return [h('h2', {}, p.team.role === 'lead' ? `Team: ${p.team.name} (you lead it)` : `Team: ${p.team.name} (${p.team.analyst})`), body];
}

function shareBox(A) {
  const who = A.state.settings.annotator || '';
  return h('div', { class: 'box' }, h('b', {}, 'Share this project with a team'),
    h('p', {}, 'Choose a shared folder that every analyst has on their computer (a synced OneDrive or SharePoint folder, or a network drive). The team’s files go in it: what you publish, the assignments, and a folder for each analyst’s annotations.'),
    who ? h('p', { class: 'muted' }, `You (${who}) will lead the team.`) : h('p', { class: 'note' }, 'Enter your name as the annotator in Settings › General first: it names the team’s lead.'),
    h('button', { class: 'primary', disabled: !who, onclick: e => busy(e.target, async () => {
      const f = await pickFolder('Choose the shared folder for the team'); if (!f) return;
      A.update(await api('team/share', { folder: f })); toast('Shared. Add the analysts, then publish reviewed flights.');
    }) }, 'Share with a team…'));
}

function locateBox(A, T) {
  return [h('p', { class: 'note' }, T.folder ? `The team folder isn’t there (${T.folder}). Is it synced, or the drive connected?` : 'Where the team folder is on this computer isn’t known yet.'),
    h('button', { onclick: e => busy(e.target, async () => { const f = await pickFolder('Where is the team folder?'); if (f) A.update(await api('team/locate', { folder: f })); }) }, 'Choose the team folder…')];
}

/** Joining: the team folder, who you are in it, and where your copy of the raw data is. */
function joinBox(A) {
  const st = { folder: null, peek: null, name: '', root: A.state.settings.last_data_root || '' };
  const box = h('div', { class: 'box' });
  const draw = () => {
    const P = st.peek;
    box.replaceChildren(...[h('p', {}, 'An analyst joins the team the lead shared: choose its folder (in your synced OneDrive or SharePoint, say), your name in it, and where your copy of the videos and logs is.'),
      h('div', { class: 'field' },
        h('span', {}, 'Team folder'), h('div', { class: 'pick' }, h('input', { type: 'text', readonly: true, value: st.folder || '', 'aria-label': 'Team folder' }),
          h('button', { onclick: e => busy(e.target, async () => {
            const f = await pickFolder('Choose the team folder'); if (!f) return;
            st.folder = f; st.peek = null; st.peek = await api(`team/peek?folder=${encodeURIComponent(f)}`); draw();
          }) }, 'Choose…')),
        ...(P ? [h('span', {}, 'You are'), h('select', { 'aria-label': 'Your name in the team', onchange: e => { st.name = e.target.value; draw(); } },
          h('option', { value: '' }, 'Choose…'), ...P.analysts.map(n => h('option', { value: n, selected: n === st.name }, n))),
        h('span', {}, 'Data folder'), h('div', { class: 'pick' }, h('input', { type: 'text', readonly: true, value: st.root, 'aria-label': 'Data folder' }),
          h('button', { onclick: e => busy(e.target, async () => { const f = await pickFolder('Where is your copy of the data (the videos and logs)?', st.root || undefined); if (f) { st.root = f; draw(); } }) }, 'Choose…'))] : [])),
      P ? h('p', { class: 'muted' }, `${P.name}, led by ${P.lead}: ${P.flights} flight${P.flights === 1 ? '' : 's'} published.`) : null,
      P?.too_old ? h('p', { class: 'note' }, `The team works with version ${P.min_version} or newer. Update (Settings › About) to annotate; you can join and look meanwhile.`) : null,
      P && !P.analysts.length ? h('p', { class: 'note' }, 'The lead hasn’t added any analysts yet.') : null,
      h('button', { class: 'primary', disabled: !(P && st.name && st.root), onclick: e => busy(e.target, async () => {
        A.update(await api('team/join', { folder: st.folder, name: st.name, data_root: st.root })); A.goPage('project'); toast('Joined. Your assignments are in Project › Current.');
      }) }, 'Join')].filter(Boolean));
  };
  draw();
  return box;
}

// ------------------------------------------------------------ the lead
function leadView(A, T) {
  const reload = () => A.side();
  const pending = A.state.project.flights.filter(f => f.reviewed && !f.reviewed.stale && (!f.published || f.published.stale));
  const unreviewed = A.state.project.flights.filter(f => !f.reviewed || f.reviewed.stale).length;
  const published = T.flights.filter(f => f.published);
  const names = T.info.analysts.map(a => a.name);
  return [
    h('p', { class: 'muted' }, `Team folder: ${T.folder}. Analysts need version ${T.info.min_version} or newer.`),
    // analysts
    h('div', { class: 'row' }, h('h3', { class: 'grow' }, 'Analysts', info('Each analyst joins with one of these names on their own computer (Project › Team, with no project open). A name is also the name of their folder in the team folder.')),
      h('button', { onclick: () => editAnalysts(names, reload) }, 'Change…')),
    T.analysts.length ? h('table', { class: 'ann' }, h('thead', {}, h('tr', {}, ['Analyst', 'Last copied', 'Computer', 'Version'].map(t => h('th', {}, t)))),
      h('tbody', {}, T.analysts.map(a => h('tr', {}, h('td', {}, h('b', {}, a.name)), h('td', { title: a.synced_at || '' }, ago(a.synced_at)), h('td', {}, a.computer || '–'), h('td', {}, a.app_version || '–')))))
      : h('p', { class: 'muted' }, 'No analysts yet.'),
    // publishing
    h('div', { class: 'row' }, h('h3', { class: 'grow' }, 'Published flights', info('Analysts get a flight’s setup (its clips, log, sync, camera and heights) and the annotation definitions as they were when you published. Only reviewed flights are published (Setup › Review). Publishing again sends any changes since.')),
      h('button', { class: 'primary', disabled: !pending.length, onclick: e => busy(e.target, async () => { const r = await api('team/publish', { flights: pending.map(f => f.id) }); A.update(r.state); toast(`${r.published} flight${r.published === 1 ? '' : 's'} published.`); }) },
        pending.length ? `Publish ${pending.length} reviewed flight${pending.length === 1 ? '' : 's'}` : 'Nothing new to publish')),
    h('p', { class: 'muted' }, `${published.length} of ${T.flights.length} published${published.some(f => f.published.stale) ? `; ${published.filter(f => f.published.stale).length} changed since` : ''}${unreviewed ? `; ${unreviewed} not reviewed` : ''}.`),
    // assignments
    h('div', { class: 'row' }, h('h3', { class: 'grow' }, 'Assignments', info(TYPE_NOTE)),
      h('button', { disabled: !published.length || !names.length, onclick: () => addAssignment(T, published, names, reload) }, 'Assign…')),
    T.assignments.length ? h('p', {}, Object.entries(T.totals).map(([k, n]) => `${n} ${{ not_started: 'not started', in_progress: 'in progress', complete: 'complete', nothing: 'nothing to annotate' }[k] || k}`).join(' · ')) : null,
    T.assignments.length ? h('div', { class: 'scrollbox', 'data-keep': 'assignments' }, h('table', { class: 'ann', id: 'assignments' },
      h('thead', {}, h('tr', {}, ['Flight', 'Analyst', 'Round', 'Status', 'Copied', 'What', 'Notes', ''].map(t => h('th', {}, t)))),
      h('tbody', {}, T.assignments.map(a => h('tr', {},
        h('td', {}, h('b', {}, a.flight_name)), h('td', {}, a.analyst), h('td', {}, String(a.round)),
        h('td', { title: a.status.by ? `Marked by ${a.status.by}` : '' }, statusTag(a.status)), h('td', { title: a.synced_at || '' }, ago(a.synced_at)),
        h('td', {}, h('select', { 'aria-label': 'What to annotate', onchange: e => busy(e.target, async () => { await api(`team/assignments/${a.id}`, { type: e.target.value }, 'PATCH'); reload(); }) },
          Object.entries(T.types).map(([k, n]) => h('option', { value: k, selected: k === a.type }, n)))),
        h('td', {}, h('input', { type: 'text', value: a.notes, 'aria-label': 'Notes', onchange: e => busy(e.target, () => api(`team/assignments/${a.id}`, { notes: e.target.value }, 'PATCH')) })),
        h('td', {}, h('button', { class: 'link', title: 'Take this assignment off (annotations already copied are kept)', onclick: e => busy(e.target, async () => {
          if (!confirm(`Take ${a.flight_name} (round ${a.round}) off ${a.analyst}’s assignments? What they have copied is kept in the team folder.`)) return;
          await api(`team/assignments/${a.id}`, null, 'DELETE'); reload();
        }) }, '✕'))))))) : h('p', { class: 'muted' }, published.length ? 'Nothing assigned yet.' : 'Publish flights first, then assign them.'),
    // everyone's work
    h('div', { class: 'row', style: 'margin-top:14px' }, h('h3', { class: 'grow' }, 'Everyone’s annotations', info('Every analyst’s annotations as last copied to the team folder, in one set of tables: each row names its flight, analyst and round, and gives the EGNO beside the animal’s field ID. Field IDs are each analyst’s own; the EGNO joins the same individual across analysts. Metrics › Project shows the team’s metrics too.')),
      h('button', { disabled: !T.assignments.length, onclick: e => busy(e.target, async () => {
        const r = await saveFile(A, 'team/export', {}, 'Save the team’s tables in'); if (!r) return;
        shown(r.path, 'Saved'); if (r.problems?.length) toast(`Some couldn’t be worked out: ${r.problems.join('; ')}`, true, true);
      }) }, 'Save everyone’s tables…')),
  ];
}

function editAnalysts(names, done) {
  const ta = h('textarea', { rows: 8, style: 'width:100%', 'aria-label': 'Analysts, one per line' }, names.join('\n'));
  modal(close => [h('h3', {}, 'Analysts'), h('p', { class: 'muted' }, 'One name per line. Someone with assignments can’t be taken off.'), ta,
    h('div', { class: 'row' }, h('span', { class: 'grow' }), h('button', { onclick: close }, 'Cancel'),
      h('button', { class: 'primary', onclick: e => busy(e.target, async () => { await api('team/analysts', { names: ta.value.split('\n').map(x => x.trim()).filter(Boolean) }, 'PUT'); close(); done(); }) }, 'Save'))]);
}

function addAssignment(T, flights, names, done) {
  const fl = h('select', { multiple: true, size: Math.min(8, flights.length), 'aria-label': 'Flights' }, flights.map(f => h('option', { value: f.id }, f.name)));
  const who = h('select', { multiple: true, size: Math.min(6, names.length), 'aria-label': 'Analysts' }, names.map(n => h('option', { value: n }, n)));
  const what = h('select', { 'aria-label': 'What to annotate' }, Object.entries(T.types).map(([k, n]) => h('option', { value: k }, n)));
  const notes = h('input', { type: 'text', placeholder: 'Optional', 'aria-label': 'Notes' });
  const picked = el => [...el.selectedOptions].map(o => o.value);
  modal(close => [h('h3', {}, 'Assign flights'),
    h('p', { class: 'muted' }, 'Pick one or more flights and analysts (⇧ or ⌘/Ctrl to pick several): each flight goes to each analyst. A flight an analyst already has becomes their next round.'),
    h('div', { class: 'field' }, h('span', {}, 'Flights'), fl, h('span', {}, 'Analysts'), who, h('span', {}, 'What'), what, h('span', {}, 'Notes'), notes),
    h('div', { class: 'row' }, h('span', { class: 'grow' }), h('button', { onclick: close }, 'Cancel'),
      h('button', { class: 'primary', onclick: e => busy(e.target, async () => {
        if (!picked(fl).length || !picked(who).length) return toast('Pick at least one flight and one analyst.', true);
        await api('team/assignments', { flights: picked(fl), analysts: picked(who), type: what.value, notes: notes.value }); close(); done();
      }) }, 'Assign'))]);
}

// ------------------------------------------------------------ an analyst
function analystView(A, T) {
  const s = T.sync || {};
  return [
    T.too_old ? h('p', { class: 'note' }, `The team works with version ${T.too_old} or newer. Update (Settings › About) to annotate; you can look meanwhile.`) : null,
    T.offline ? h('p', { class: 'note' }, `Working from the last copy of the team’s flights: ${T.offline}`) : null,
    h('p', { class: 'muted' }, `Team folder: ${T.folder}. Setup and the annotation definitions are the lead’s: they come from the team folder each time this project is opened.`),
    syncBox(A, s),
    h('h3', {}, 'Your assignments'),
    h('p', { class: 'muted' }, `${T.assignments.length} in all. They are listed, and opened, in Project › Current.`),
  ];
}

/** When the analyst's work was last copied to the team folder, with Sync now and any copy made on another computer. */
export function syncBox(A, s) {
  return h('div', { class: 'box', id: 'sync-box' },
    h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Copied to the team folder ', h('span', { class: 'muted' }, ago(s.last_sync)),
      info('Your annotations are kept here, in your project, as when working alone. A copy goes to your folder in the team folder when you open another flight, mark one complete, or close the project, and every few minutes while there are changes, so the lead sees your progress. Offline, it is tried again later; nothing is lost.')),
      h('button', { onclick: e => busy(e.target, async () => { A.update(await api('team/sync', {})); A.side(); }) }, 'Sync now')),
    s.last_error ? h('p', { style: 'color:var(--alert)' }, `Not copied: ${s.last_error}`) : s.dirty ? h('p', { class: 'muted' }, `${s.dirty} with changes not copied yet.`) : null,
    ...(s.conflicts || []).map(c => h('div', { class: 'note' },
      h('p', {}, `${c.key.replace(/\.r(\d+)$/, ' (round $1)')}: changed here and on ${c.computer} (copied ${ago(c.at)}). Which should be kept? The other is kept aside.`),
      h('div', { class: 'row' },
        h('button', { onclick: e => busy(e.target, async () => { A.update(await api('team/sync', { key: c.key, use: 'mine' })); A.side(); }) }, 'This computer’s'),
        h('button', { onclick: e => busy(e.target, async () => { A.update(await api('team/sync', { key: c.key, use: 'other' })); if (A.fid) await A.openFlight(A.fid); A.side(); }) }, `${c.computer}’s`)))));
}

/** An analyst's flights (Project › Current): their assignments, grouped by status, each opened in its own round. */
export function myFlights(A) {
  const box = h('div', { id: 'my-flights' }, h('p', { class: 'muted' }, 'Looking at your assignments…'));
  api('team').then(T => {
    if (T.missing) return box.replaceChildren(...locateBox(A, T));
    const as = T.assignments || [];
    const order = ['in_progress', 'not_started', 'complete', 'nothing'];
    const groups = order.map(k => [k, as.filter(a => a.status.state === k)]).filter(([, x]) => x.length);
    const open = a => busy(null, async () => {
      A.update(await api('team/round', { flight: a.flight, round: a.round })); await A.openFlight(a.flight);
    });
    box.replaceChildren(h('h3', { style: 'margin-top:14px' }, `Your flights (${as.length})`),
      as.length ? h('div', { class: 'scrollbox', 'data-keep': 'my-flights' }, h('table', { class: 'ann flights' },
        h('thead', {}, h('tr', {}, ['Flight', 'Round', 'What', 'Notes', 'Status'].map(t => h('th', {}, t)))),
        ...groups.map(([, xs]) => h('tbody', {}, xs.map(a => h('tr', {
          class: a.flight === A.fid && (A.flight?.round || 1) === a.round ? 'sel' : '', 'data-fid': a.flight, title: a.published ? 'Open this flight' : 'Not published to you yet',
          onclick: () => a.published && open(a) },
          h('td', {}, h('b', {}, a.flight_name)), h('td', {}, String(a.round)), h('td', {}, T.types?.[a.type] || { all: 'Everything', follows: 'Follows', body_condition: 'Body condition', calibration: 'Calibration' }[a.type] || a.type),
          h('td', {}, a.notes || ''), h('td', {}, statusTag(a.status)))))))) :
        h('p', { class: 'muted' }, 'Nothing is assigned to you yet.'),
      syncBox(A, T.sync || {}));
  }).catch(e => box.replaceChildren(h('p', { style: 'color:var(--alert)' }, e.message)));
  return box;
}
