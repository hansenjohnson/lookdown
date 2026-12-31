// Dialogs: one on top of the page (modal), and the folder picker.
import { h, api, busy, uiDoc } from './util.js';

export function modal(build, cls = '') {
  return new Promise(done => {
    const d = h('dialog', { class: cls }); let out = null;
    const close = v => { out = v; d.close(); };
    d.append(h('div', { class: 'in' }, build(close)));
    d.addEventListener('close', () => { d.remove(); done(out); });
    uiDoc().body.append(d); d.showModal();
  });
}

/** A folder, chosen in the computer's own folder dialog (opened by the program, as Spyhop does), or in the page's own picker
 *  where that can't be shown. Null if cancelled. */
export async function pickFolder(title, start, wantProject = false) {
  try {
    const r = await api('pick/folder', { start: start || null, prompt: title });
    if (!r.unavailable) return r.path || null;
  } catch { /* the page's own picker below */ }
  return pageFolder(title, start, wantProject);
}

/** The page's own folder picker: the folders the program lists, a path box, and New folder. */
export function pageFolder(title, start, wantProject = false) {
  return modal(close => {
    const at = h('input', { type: 'text', 'aria-label': 'Folder path', style: 'width:100%' }), list = h('ul', { class: 'dirs' }), places = h('div', { class: 'row' });
    const ok = h('button', { class: 'primary', onclick: () => close(at.value) }, wantProject ? 'Open this project' : 'Use this folder');
    const go = p => busy(null, async () => {
      const r = await api('fs' + (p ? '?path=' + encodeURIComponent(p) : ''));
      at.value = r.path; if (wantProject) ok.disabled = !r.project;
      places.replaceChildren(...r.places.map(x => h('button', { onclick: () => go(x.path) }, x.name)));
      list.replaceChildren(...[r.parent && h('li', {}, h('button', { onclick: () => go(r.parent) }, '↑ Up one folder')),
        ...r.dirs.map(x => h('li', {}, h('button', { onclick: () => go(x.path) }, x.name, x.project ? '  (project)' : '')))].filter(Boolean));
      if (!r.dirs.length) list.append(h('li', { class: 'muted', style: 'padding:8px' }, 'No folders in here.'));
    });
    at.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(at.value); } });
    go(start);
    const mk = h('button', { title: 'Make a new folder in this one', onclick: e => busy(e.target, async () => {
      const name = prompt('Name of the new folder'); if (!name) return;
      go((await api('fs/folder', { parent: at.value, name })).path);
    }) }, 'New folder…');
    return [h('h2', {}, title), places, h('div', { style: 'margin-top:8px' }, at), list,
      h('div', { class: 'foot' }, wantProject ? null : mk, h('span', { class: 'grow' }), h('button', { onclick: () => close(null) }, 'Cancel'), ok)];
  });
}
