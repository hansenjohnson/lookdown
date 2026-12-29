// Dialogs: one on top of the page (modal), and the folder picker.
import { h, api, busy } from './util.js';

export function modal(build, cls = '') {
  return new Promise(done => {
    const d = h('dialog', { class: cls }); let out = null;
    const close = v => { out = v; d.close(); };
    d.append(h('div', { class: 'in' }, build(close)));
    d.addEventListener('close', () => { d.remove(); done(out); });
    document.body.append(d); d.showModal();
  });
}

export function pickFolder(title, start, wantProject = false) {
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
    return [h('h2', {}, title), places, h('div', { style: 'margin-top:8px' }, at), list, h('div', { class: 'foot' }, h('button', { onclick: () => close(null) }, 'Cancel'), ok)];
  });
}
