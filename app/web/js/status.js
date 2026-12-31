// A flight's status: not started, in progress, complete or nothing to annotate. Kept with its annotations; shown beside
// the flight's name in the top bar and in Project › Current's list, and changed from the top bar.
import { h, api, busy, toast } from './util.js';

export const STATES = { not_started: 'Not started', in_progress: 'In progress', complete: 'Complete', nothing: 'Nothing to annotate' };

/** A flight's status as it is now: the open flight's from its annotations as they are (the state is only as fresh as its
 *  last fetch), others' from the state. The same in the top bar and the list of flights. */
export function liveStatus(A, f) {
  const st = { ...(f.status || { state: 'not_started' }) }, closed = st.state === 'complete' || st.state === 'nothing';
  if (!closed && A.ann?.fid === f.id && f.id === A.fid) st.state = A.ann.hasAny() ? 'in_progress' : 'not_started';
  return st;
}

/** Whether a flight is ready to analyze (Setup › Review), the same in the top bar and the list of flights: reviewed (and
 *  not changed since), changed since its review, a doubt from finding flights not yet reviewed, or not reviewed. */
export function readiness(f) {
  const r = f.reviewed;
  if (r && !r.stale) return { cls: 'good', text: 'Ready to analyze', title: `Setup reviewed by ${r.by}, ${String(r.at).replace('T', ' ').replace('Z', ' UTC')}` };
  if (r) return { cls: 'fair', text: 'Setup changed', title: `Reviewed by ${r.by}, but its setup has changed since: check it again in Setup › Review` };
  if (f.match_note) return { cls: 'fair', text: 'Check setup', title: `Finding flights said: ${f.match_note}. Check it, then mark it reviewed in Setup › Review` };
  return { cls: 'none', text: 'Not reviewed', title: 'Its setup hasn’t been reviewed yet: Setup › Review' };
}

/** A small tag with the state's name and color. */
export function statusTag(st) {
  const s = st?.state || 'not_started';
  return h('span', { class: `tag status-${s}`, title: st?.by ? `Marked by ${st.by}, ${(st.at || '').replace('T', ' ').replace('Z', ' UTC')}` : '' }, STATES[s]);
}

/** The status of the flight open, as a menu in the top bar: marking it complete (after a look at what seems unfinished),
 *  nothing to annotate, or reopening it. */
export function statusMenu(A) {
  const f = A.flight; if (!f || !f.status) return null;
  const st = liveStatus(A, f), closed = st.state === 'complete' || st.state === 'nothing';
  const set = async (state, confirm = false) => {
    const r = await api(`flight/${f.id}/status`, { state, confirm });
    if (r.unfinished) {
      if (!window.confirm(`This flight looks unfinished:\n\n• ${r.unfinished.join('\n• ')}\n\nMark it complete anyway?`)) return;
      return set(state, true);
    }
    toast(state === 'open' ? 'Reopened. The version that was marked is kept in the project folder.' : `Marked ${STATES[state].toLowerCase()}.`);
    A.update(await api('state'));
  };
  const sel = h('select', { id: 'status-menu', class: `status-menu status-${st.state}`, 'aria-label': 'Status of this flight', title: closed ? 'Marked: reopen it to change its annotations' : 'Mark this flight complete when its analysis is done',
    onchange: e => { const v = e.target.value; e.target.value = 'now'; busy(e.target, () => set(v)); } },
    h('option', { value: 'now', selected: true }, STATES[st.state]),
    ...(closed ? [h('option', { value: 'open' }, 'Reopen…')]
      : [h('option', { value: 'complete' }, 'Mark complete…'), h('option', { value: 'nothing' }, 'Mark nothing to annotate')]));
  return sel;
}
