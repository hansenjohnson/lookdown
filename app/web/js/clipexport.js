// Saving the frame on screen, and clips of the video, as they look in the program. A saved frame has the picture
// adjustments and annotations shown on the paused frame; a clip has those that show while playing (Layers ▾, Play
// column), each frame's annotations drawn here and sent to the program as a transparent picture. The program reads
// the originals, so both are at full resolution (or 1080p for a clip, if chosen), and writes them to the folder chosen
// each time, the clip with a subtitle file (.srt) of where and when.
import { h, api, busy, toast, clock, num, open as want, info } from './util.js';
import { pickFolder, pageFolder } from './dialogs.js';

const job = { id: null, stage: null, text: '', stop: false };

/** Raw bytes (a PNG) to the program; its JSON answer. */
async function send(path, body) {
  const r = await fetch('/api/' + path, { method: 'POST', headers: { 'X-App': '1', ...(want.fid ? { 'X-Flight': want.fid } : {}) }, body: body ?? new Blob() });
  const data = await r.json().catch(() => ({ error: `The program answered with an error (${r.status}).` }));
  if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
  return data;
}
const layersOn = A => A.ui?.layers?.on !== false;
const sleep = ms => new Promise(ok => setTimeout(ok, ms));

/** The annotations as drawn on the video, at W x H for a frame of the clip `clip`, as a transparent PNG. `at`: null for the
 *  paused frame on screen (with its guides), or {t} for a moment while playing. Marks keep the size they have on screen
 *  relative to the picture, so the export looks as the program does. */
async function drawing(A, clip, W, H, at) {
  const v = A.viewer, [iw, ih] = [clip.media.width, clip.media.height], [bw, bh] = v.box(), fit = Math.min(bw / iw, bh / ih) || 1;
  const c = new OffscreenCanvas(W, H), g = c.getContext('2d'), k = W / iw / fit, vv = { s: fit, x: 0, y: 0, fit };
  g.setTransform(k, 0, 0, k, 0, 0);
  if (!at) {
    if (v.guides && v.pose?.position) v.drawGuides(g, vv);
    A.ann.exporting = true;
    try { A.ann.draw(g, vv); } finally { A.ann.exporting = false; }
  } else {
    // the video as it would be at that moment while playing: drawing only reads these
    const fake = { clip, t: at.t, frame: null, playing: true, pose: null, size: [iw, ih], bitmap: null, tool: false, now: () => vv, draw() {} };
    const real = A.viewer; A.viewer = fake;
    try { A.ann.draw(g, vv); } finally { A.viewer = real; }
  }
  return c.convertToBlob({ type: 'image/png' });
}

/** Where to save an export: a folder, chosen each time, starting at the last one chosen on this computer. Null if cancelled. */
export async function whereTo(A, title) {
  const got = await pickFolder(title, A.ui.export_dir || null);
  if (got) { A.ui.export_dir = got; A.saveUI(); }
  return got;
}

/** Save one file (a table, a clip): `path` is the program's route. It opens the computer's own Save dialog, suggesting a name in
 *  the last folder saved to; where that can't be shown, the page's folder picker, and the file gets a name of its own there.
 *  The route's answer, or null if cancelled. */
export async function saveFile(A, path, body = {}, title = 'Save in') {
  let r = await api(path, { ...body, ask: true, start: A.ui.export_dir || null });
  if (r.unavailable) {
    const folder = await pageFolder(title, A.ui.export_dir || null); if (!folder) return null;
    A.ui.export_dir = folder; A.saveUI();
    r = await api(path, { ...body, folder });
  }
  if (r.cancelled) return null;
  if (r.path) { A.ui.export_dir = r.path.replace(/[\\/][^\\/]*$/, '') || A.ui.export_dir; A.saveUI(); }
  return r;
}

/** Save the frame on screen as shown, at full resolution, with its camera details. What was saved and how ({path,
 *  settings}), or null if cancelled. Saving goes through a markup (Annotate › Markup), which keeps the record. */
export async function saveFrame(A) {
  const v = A.viewer;
  if (!v?.clip) { toast('Open a clip first.'); return null; }
  if (v.playing) await v.pause();
  const folder = await whereTo(A, 'Save the frame in'); if (!folder) return null;
  for (let i = 0; v.waiting && i < 200; i++) await sleep(25);       // the frame asked for has landed
  const png = layersOn(A) ? await drawing(A, v.clip, ...v.size, null) : null;
  const r = await send(`clip/${v.clip.id}/still?t=${v.t}&picture=${encodeURIComponent(JSON.stringify(A.ui.picture || {}))}&folder=${encodeURIComponent(folder)}`, png);
  shown(r.path, 'Frame saved');
  return { path: r.path, files: [], settings: { annotations: layersOn(A), picture: A.ui.picture || {}, video: v.clip.name, media_s: v.t } };
}
/** How a frame or clip will be saved, in a few words: the Export tab's settings. */
export function imageryNote(A, kind) {
  const anns = layersOn(A) ? 'with the annotations shown (Layers ▾)' : 'without annotations (hidden: L)';
  return kind === 'clip' ? `${(A.ui.clip_size || 'full') === 'full' ? 'Full size' : 'At most 1080 high'}, ${A.ui.clip_srt !== false ? 'with' : 'no'} subtitles, ${anns}.` : `Full resolution, ${anns}.`;
}
export function shown(path, what) {
  const t = toast(h('span', {}, `${what}: ${path.split(/[\\/]/).slice(-2).join('/')} `,
    h('button', { class: 'link', style: 'color:#fff', onclick: () => api('reveal', { which: 'export' }) }, 'Show')), false, true);
  setTimeout(() => t.remove(), 9000);
}

// ---------------------------------------------------------------- marking a clip
const ordered = A => (A.flight?.clips || []).filter(c => A.utc0(c) != null).sort((a, b) => A.utc0(a) - A.utc0(b));
const nowUTC = A => { const v = A.viewer, u = v?.clip ? A.utc0(v.clip) : null; return u == null ? null : u + v.t; };
/** The stretches of each clip between the start and end: [{clip, a, b}] in media seconds, of the video shown (wide or thermal). */
export function segments(A, cut) {
  return ordered(A).map(c => { const u = A.utc0(c), v = A.shownOf(c); return { clip: v.id, a: Math.max(0, cut.a - u), b: Math.min(v.media.duration, cut.b - u) }; })
    .filter(s => s.b - s.a > 1e-3);
}
export function setCut(A, cut) {
  A.cut = cut ? { a: cut.a, b: cut.b, fid: A.fid } : null;
  A.timeline?.setCut(A.cut);
  const el = document.getElementById('clip-box'); if (el) el.replaceWith(clipBox(A));
  A.ann?.mk.cutMoved?.();
}
export const cutOfFlight = A => A.cut && A.cut.fid === A.fid ? A.cut : null;
const cutOf = cutOfFlight;
export function markHere(A, end) {
  const u = nowUTC(A); if (u == null) return toast('This clip has no time yet: set its clock in Setup › Sync.');
  const c = cutOf(A) || { a: u, b: u + 10 };
  if (end) { if (u <= c.a) return toast('The end has to be after the start.'); c.b = u; } else { c.a = u; if (c.b <= u) c.b = u + 10; }
  setCut(A, c);
}
/** I and O on the Export tab, or making a clip in Annotate › Markup: the clip starts or ends at the frame on screen. */
export function clipKey(A, e) {
  const making = A.page === 'markup' && A.ann?.mk.draft?.shape === 'clip' && A.ann.mk.draft.step === 2;
  if ((A.page !== 'export' && !making) || e.metaKey || e.ctrlKey || e.altKey) return false;
  const k = e.key.toLowerCase();
  if (k === 'i' || k === 'o') { markHere(A, k === 'o'); return true; }
  return false;
}

/** The clip's size: the original's, or at most 1080 high; always even (as the program makes it). */
function outSize(clip, size) {
  let [w, hh] = [clip.media.width, clip.media.height];
  if (size === '1080' && hh > 1080) { w = w * 1080 / hh; hh = 1080; }
  return [Math.round(w / 2) * 2, Math.round(hh / 2) * 2];
}

/** Save the marked clip (A.cut) as a video. What was saved and how ({path, files, settings}), or null. */
export async function exportClip(A) {
  const cut = cutOf(A), segs = cut && segments(A, cut);
  if (!segs?.length) { toast('There is no video between the start and the end.'); return null; }
  const size = A.ui.clip_size || 'full', srt = A.ui.clip_srt !== false, overlay = layersOn(A);
  job.stop = false; job.stage = 'starting'; say('Choosing where to save it…');
  const r = await saveFile(A, `flight/${A.fid}/clip`, { segments: segs, size, srt, picture: A.ui.picture || {}, overlay }, 'Save the clip in');
  if (!r) { job.stage = null; say(''); return null; }
  say('Starting…');
  job.id = r.job;
  if (r.frames) {
    // each frame's annotations as they show while playing; frames with the same drawing as the one before send only that
    job.stage = 'drawing';
    const byId = Object.fromEntries(A.flight.clips.map(c => A.shownOf(c)).map(c => [c.id, c])), first = byId[r.frames[0].clip], [W, H] = outSize(first, size);
    const blank = new OffscreenCanvas(W, H); blank.getContext('2d');
    const empty = new Uint8Array(await (await blank.convertToBlob({ type: 'image/png' })).arrayBuffer());
    const same = (a, b) => a && b && a.length === b.length && a.every((x, i) => x === b[i]);
    let prev = null, prevAt = -1;
    for (let i = 0; i < r.frames.length; i++) {
      if (job.stop) { await api(`job/${job.id}`, null, 'DELETE').catch(() => {}); job.stage = null; say('Stopped.'); return null; }
      const f = r.frames[i], blob = await drawing(A, byId[f.clip], W, H, { t: f.media_s }), bytes = new Uint8Array(await blob.arrayBuffer());
      if (same(bytes, empty)) { prev = bytes; prevAt = -1; }
      else if (same(bytes, prev) && prevAt >= 0) await send(`job/${job.id}/overlay?i=${i}&same=${prevAt}`, null);
      else { await send(`job/${job.id}/overlay?i=${i}`, blob); prev = bytes; prevAt = i; }
      if (i % 10 === 0) say(`Drawing the annotations: frame ${i + 1} of ${r.frames.length}`);
    }
  }
  job.stage = 'encoding'; say('Making the clip…');
  await api(`job/${job.id}/go`, {});
  for (;;) {
    await sleep(500);
    const s = await api(`job/${job.id}`);
    if (s.error) { job.stage = null; if (s.stage === 'stopped') { say('Stopped.'); return null; } say(''); toast(`The clip couldn’t be made: ${s.error}`, true); return null; }
    if (s.done) {
      job.stage = null; say(`Made: ${s.result.frames} frames, ${num(s.result.seconds, 1)} s, ${s.result.size.join(' × ')}${s.result.subtitles ? ', with subtitles' : ''}.`);
      shown(s.result.video, 'Clip saved');
      return { path: s.result.video, files: s.result.subtitles ? [s.result.subtitles] : [],
        settings: { size, subtitles: srt, annotations: overlay, picture: A.ui.picture || {}, start_utc: cut.a, end_utc: cut.b, frames: s.result.frames, seconds: s.result.seconds } };
    }
    say(`Making the clip: ${Math.round(100 * s.progress)}%`);
  }
}
export const clipBusy = () => !!job.stage;
export function stopClip() { job.stop = true; if (job.id && job.stage === 'encoding') api(`job/${job.id}`, null, 'DELETE').catch(() => {}); }
export const clipProgress = () => job.text;
function say(text) { job.text = text; const el = document.getElementById('clip-progress'); if (el) el.textContent = text; }

/** The Export tab's frame and clip section. */
export function frameAndClip(A) {
  return [h('h3', {}, 'Imagery', info([h('p', {}, 'As shown on screen: with the picture adjustments (Settings › Picture) and the annotations (Layers ▾).'),
      h('p', {}, 'Each saved frame or clip is kept as a markup (Annotate › Markup), so there is a record of where it came from and where it went: these buttons go there, with the frame or clip filled in, to choose its category first.')])),
    h('div', { class: 'box' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Current frame',
      info('A JPEG at full resolution from the original, with the picture adjustments and the annotations shown on the paused frame (none if they’re hidden). The camera’s position, height and pointing are in its metadata and in a JSON file beside it.')),
      h('button', { class: 'primary', title: 'Make a Frame markup of the frame on screen, then save it', onclick: () => A.ann.mk.fromExport('frame') }, 'Export current frame…'))),
    clipBox(A)];
}
function clipBox(A) {
  const cut = cutOf(A), busyNow = !!job.stage;
  const row = (label, t, end) => h('div', { class: 'row' }, h('span', { style: 'width:44px' }, label), h('b', { class: 'grow mono' }, clock(t, 0, 2), ' UTC'),
    h('button', { title: `${end ? 'End' : 'Start'} the clip at the frame on screen (${end ? 'O' : 'I'})`, onclick: () => markHere(A, end) }, h('kbd', {}, end ? 'O' : 'I'), `${end ? 'End' : 'Start'} here`),
    h('button', { title: 'Go to it', onclick: () => A.goUTC?.(t + (end ? -0.001 : 0.0005)) }, 'Go'));
  const head = h('div', { class: 'row' }, h('b', { class: 'grow' }, 'Clip',
    info([h('p', {}, 'Mark a clip to put a start and an end bar on the timeline, then drag them, or press I and O at the frames wanted.'),
      h('p', {}, 'It is re-encoded from the originals (H.264), starting and ending on those exact frames and joining clips when it spans more than one, with the annotations (Layers ▾) and picture adjustments that show while playing.')])));
  // before a clip is marked, its button stands at the right, as Export current frame… does: it marks one from here
  if (!cut) { head.append(h('button', { class: 'primary', title: 'Mark a clip from the frame on screen, then set its ends and export it', onclick: () => markHere(A, false) }, 'Export video clip…')); return h('div', { class: 'box', id: 'clip-box' }, head); }
  const segs = segments(A, cut), secs = segs.reduce((s, x) => s + x.b - x.a, 0), gap = cut.b - cut.a - secs > 0.05;
  const anns = layersOn(A) ? 'with annotations' : 'no annotations (hidden: L)';
  return h('div', { class: 'box', id: 'clip-box' }, head,
    row('Start', cut.a, false), row('End', cut.b, true),
    h('p', { class: 'muted' }, `${num(secs, 1)} s${segs.length > 1 ? `, ${segs.length} clips joined` : ''}${gap ? ' (the time between them left out)' : ''}, ${anns}.`),
    h('div', { class: 'row' }, h('span', {}, 'Size'), h('select', { 'aria-label': 'Clip size', onchange: e => { A.ui.clip_size = e.target.value; A.saveUI(); } },
      [['full', 'Full size, as filmed'], ['1080', 'At most 1080 high']].map(([k, n]) => h('option', { value: k, selected: k === (A.ui.clip_size || 'full') }, n)))),
    h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: A.ui.clip_srt !== false, onchange: e => { A.ui.clip_srt = e.target.checked; A.saveUI(); } }),
      'Subtitle file (.srt)', info('Beside the clip: the flight, UTC and local time, position, camera height and heading, every 0.5 s at most. VLC and QuickTime load it by themselves.')),
    h('div', { class: 'row' }, h('button', { class: 'primary', disabled: busyNow || !segs.length, title: 'Make a Clip markup of this stretch, then save it', onclick: () => A.ann.mk.fromExport('clip') }, 'Export clip…'),
      busyNow ? h('button', { onclick: () => { job.stop = true; if (job.id && job.stage === 'encoding') api(`job/${job.id}`, null, 'DELETE').catch(() => {}); } }, 'Stop') : null,
      h('button', { disabled: busyNow, onclick: () => setCut(A, null) }, 'Clear')),
    h('p', { class: 'muted', id: 'clip-progress', 'aria-live': 'polite' }, job.text));
}
