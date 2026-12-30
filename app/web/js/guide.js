// Settings › Guide (docs/USER_GUIDE.md) and About's "What's new" (CHANGELOG.md), read from the program's own files.
// A small Markdown reader, for what those files use: headings, paragraphs, lists (nested by indenting), tables, code,
// bold, italics and links. Links to a heading (#slug) go to it; links to other files are shown as text.
import { h } from './util.js';

const cache = {}, open = { changes: false };
/** The text of `which` ('guide' or 'changelog'), fetched once; `then` redraws when it arrives. */
function text(which, then) {
  if (cache[which] === undefined) {
    cache[which] = null;
    fetch('/api/' + which).then(r => r.ok ? r.text() : Promise.reject(new Error(r.statusText)))
      .then(t => { cache[which] = t; then(); }).catch(() => { cache[which] = false; then(); });
  }
  return cache[which];
}

export const slug = s => s.toLowerCase().replace(/[*`]/g, '').replace(/[^\p{L}\p{N}\s-]/gu, '').trim().replace(/\s+/g, '-');

/** Bold, italics, code and links within a line. */
export function inline(s, go) {
  const out = [], re = /(\*\*([^*]+)\*\*)|(`([^`]+)`)|(\*([^*\s][^*]*)\*)|(\[([^\]]+)\]\(([^)\s]+)\))/g;
  let at = 0, m;
  while ((m = re.exec(s))) {
    if (m.index > at) out.push(s.slice(at, m.index));
    if (m[1]) out.push(h('b', {}, ...inline(m[2], go)));
    else if (m[3]) out.push(h('code', {}, m[4]));
    else if (m[5]) out.push(h('i', {}, ...inline(m[6], go)));
    else {
      const [label, href] = [m[8], m[9]];
      if (href.startsWith('#')) out.push(h('a', { href, onclick: e => { e.preventDefault(); go?.(href.slice(1)); } }, ...inline(label, go)));
      else if (/^https?:/.test(href)) out.push(h('a', { href, target: '_blank', rel: 'noopener' }, ...inline(label, go)));
      else out.push(...inline(label, go));
    }
    at = re.lastIndex;
  }
  if (at < s.length) out.push(s.slice(at));
  return out;
}

/** Markdown to elements. Headings get ids from their text, prefixed with `prefix`. */
export function markdown(md, { prefix = '', go } = {}) {
  const lines = md.replace(/\r/g, '').split('\n'), out = [];
  let i = 0;
  const indent = l => l.match(/^ */)[0].length;
  const item = l => l.match(/^(\s*)([-*]|\d+\.)\s+(.*)$/);
  // a list, from line i, at this indent and deeper
  function list(base) {
    const first = item(lines[i]), ordered = /\d/.test(first[2]);
    const el = h(ordered ? 'ol' : 'ul', ordered && +first[2] !== 1 ? { start: parseInt(first[2]) } : {});
    let li = null;
    while (i < lines.length) {
      const l = lines[i], m = item(l);
      if (!l.trim()) { if (i + 1 < lines.length && (item(lines[i + 1]) || indent(lines[i + 1]) > base) && indent(lines[i + 1]) >= base) { i++; continue; } break; }
      if (m && indent(l) === base) { li = h('li', {}, ...inline(m[3], go)); el.append(li); i++; }
      else if (m && indent(l) > base && li) li.append(list(indent(l)));
      else if (!m && indent(l) > base && li) { li.append(' ', ...inline(l.trim(), go)); i++; }
      else break;
    }
    return el;
  }
  const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    const hd = l.match(/^(#{1,4})\s+(.*)$/);
    if (hd) { out.push(h('h' + hd[1].length, { id: prefix + slug(hd[2]) }, ...inline(hd[2], go))); i++; continue; }
    if (l.startsWith('```')) {
      const code = []; i++;
      while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++]);
      i++; out.push(h('pre', {}, h('code', {}, code.join('\n')))); continue;
    }
    if (item(l)) { out.push(list(indent(l))); continue; }
    if (l.trim().startsWith('|') && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1] || '') && lines[i + 1].includes('-')) {
      const head = cells(l); i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) rows.push(cells(lines[i++]));
      out.push(h('table', { class: 'md' }, h('thead', {}, h('tr', {}, head.map(c => h('th', {}, ...inline(c, go))))),
        h('tbody', {}, rows.map(r => h('tr', {}, r.map(c => h('td', {}, ...inline(c, go))))))));
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*\|)/.test(lines[i]) && !item(lines[i])) para.push(lines[i++].trim());
    out.push(h('p', {}, ...inline(para.join(' '), go)));
  }
  return out;
}

/** Settings › Guide: the user guide, with its contents kept in view: beside the text in a wide pane; in a narrow one, a
 *  bar across the top naming the section being read, which opens the list when clicked. The section being read is marked. */
export function guideTab(A) {
  const md = text('guide', () => A.page === 'guide' && A.side());
  if (md === null) return h('p', { class: 'muted' }, 'Loading the guide…');
  if (md === false) return h('p', { class: 'muted' }, 'The guide (docs/USER_GUIDE.md) isn’t with this copy of the program.');
  const body = document.getElementById('side-body');
  const at = el => body.scrollTop + el.getBoundingClientRect().top - body.getBoundingClientRect().top;
  const go = id => { const el = document.getElementById('guide-' + id); if (el) { body.scrollTop = at(el) - (narrow() ? nav.offsetHeight + 8 : 6); mark(el.id); } };
  const nodes = markdown(md, { prefix: 'guide-', go });
  const heads = nodes.filter(n => n.tagName === 'H2' || n.tagName === 'H3');
  const items = [], links = [];
  let cur = null;
  for (const el of heads) {
    const a = h('a', { href: '#' + el.id, 'data-sec': el.id, onclick: e => { e.preventDefault(); go(el.id.slice(6)); close(); } }, el.textContent);
    links.push(a);
    if (el.tagName === 'H2') { cur = { li: h('li', {}, a), sub: null, ids: [el.id], name: el.textContent }; items.push(cur); }
    else if (cur) { if (!cur.sub) cur.li.append(cur.sub = h('ol', { class: 'guide-sub' })); cur.sub.append(h('li', {}, a)); cur.ids.push(el.id); }
  }
  const current = h('span', { class: 'guide-current' });
  const head = h('button', { type: 'button', class: 'guide-toc-head', 'aria-expanded': 'false',
    onclick: () => { const o = nav.classList.toggle('open'); head.setAttribute('aria-expanded', String(o)); } }, h('b', {}, 'Contents'), current);
  const close = () => { nav.classList.remove('open'); head.setAttribute('aria-expanded', 'false'); };
  const nav = h('nav', { class: 'guide-toc', 'aria-label': 'Guide contents' }, head, h('ol', {}, items.map(i => i.li)),
    h('button', { class: 'link guide-top', onclick: () => { body.scrollTop = 0; close(); } }, '↑ Top'));
  const narrow = () => getComputedStyle(nav).flexBasis === '100%';
  function mark(id) {
    for (const a of links) a.classList.toggle('active', a.dataset.sec === id);
    for (const i of items) i.li.classList.toggle('open', i.ids.includes(id));
    const el = heads.find(x => x.id === id), sec = items.find(i => i.ids.includes(id));
    current.textContent = sec ? (el && el.tagName !== 'H2' ? `${sec.name} › ${el.textContent}` : sec.name) : '';
  }
  // the section being read: the last heading at or above the top of the pane (below the bar, when it is one)
  const update = () => {
    if (!nav.isConnected) return;
    const y = (narrow() ? nav.getBoundingClientRect().bottom : body.getBoundingClientRect().top) + 24;
    let on = heads[0];
    for (const el of heads) { if (el.getBoundingClientRect().top <= y) on = el; else break; }
    if (on) mark(on.id);
  };
  body._toc = update;
  if (!body._tocWired) {
    body._tocWired = true; let raf = 0;
    body.addEventListener('scroll', () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; body._toc?.(); }); }, { passive: true });
  }
  nav.style.setProperty('--guide-pane-h', `${body.clientHeight}px`);
  requestAnimationFrame(update);
  return h('div', { class: 'guide-wrap' }, nav, h('div', { class: 'guide' }, ...nodes));
}

/** What's new: the changelog, for About. */
export function changelog(A) {
  const md = text('changelog', () => A.page === 'about' && A.side());
  const box = h('div', { class: 'changelog' });
  if (md) box.append(...markdown(md.replace(/^# .*\n/, ''), { prefix: 'changes-' }));
  else box.append(h('p', { class: 'muted' }, md === false ? 'The changelog (CHANGELOG.md) isn’t with this copy of the program.' : 'Loading…'));
  return h('details', { class: 'whatsnew', open: open.changes, ontoggle: e => { open.changes = e.target.open; } }, h('summary', {}, 'What’s new (changelog)'), box);
}
