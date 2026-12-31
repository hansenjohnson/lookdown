// The picture: a canvas showing the original's frames when paused and the small copy while playing.
// All positions are in pixels of the original frame, whatever is on screen.
import { $, h, api, directionToPixel } from './util.js';

export class Viewer {
  constructor(stage, on) {
    this.on = on;                    // {time(state), cursor(x, y | null)}
    this.canvas = h('canvas', { tabIndex: 0, 'aria-label': 'Video frame. Scroll to zoom, drag to move.' });
    this.note = h('div', { id: 'notice' });
    this.video = document.createElement('video');
    Object.assign(this.video, { muted: true, playsInline: true, preload: 'auto' });
    this.video.className = 'playing-video'; this.video.hidden = true;
    // while playing, the video element itself is shown, under the canvas (which then holds only the annotations): the
    // browser puts its frames on screen in step with the display, which painting each into a canvas the size of a large
    // screen can't keep up with. Paused, the canvas shows the original's exact frame.
    stage.replaceChildren(this.video, this.canvas, this.note);
    stage.style.overflow = 'hidden';
    this.clip = null; this.t = 0; this.bitmap = null; this.pose = null; this.seq = 0; this.view = null; this.guides = false; this.waiting = false;
    this.resized = new ResizeObserver(() => { this.keep(); this.draw(); });
    this.resized.observe(stage);
    this.mouse();
    this.video.addEventListener('seeked', () => { if (!this.playing && !this.bitmap) this.draw(); });
    // at the end of a clip, the program may go straight on into the next (on.ended returns true if it did)
    this.video.addEventListener('ended', () => { if (!this.on.ended?.(this)) this.pause(); });
    this.video.addEventListener('error', () => { if (this.video.src && this.clip) this.say('The playback copy couldn’t be played. Stepping still works.'); });
  }
  /** Done with: when the page is built again (another project), the old viewer stops drawing and playing. */
  close() { this.resized.disconnect(); this.video.pause(); this.video.removeAttribute('src'); this.clip = null; this.closed = true; }

  get playing() { return this.clip && !this.video.paused; }
  /** Paused frames as lossless PNG (while measuring) rather than JPEG (quicker to step through). Changing it shows the frame again. */
  get lossless() { return !!this._lossless; }
  set lossless(on) {
    if (!!on === this.lossless) return;
    this._lossless = !!on;
    if (this.clip && !this.playing && this.bitmap) this.seek(this.t, true);
  }
  get size() { return this.clip ? [this.clip.media.width, this.clip.media.height] : [16, 9]; }
  say(...x) { this.note.replaceChildren(...x); }

  load(clip, t = 0, quiet = false) {
    const same = this.clip?.id === clip?.id;
    this.video.pause();
    this.clip = clip;
    if (!clip) { this.video.removeAttribute('src'); this.bitmap = this.pose = null; return this.draw(); }
    if (!same) { this.bitmap = null; this.view = null; this.video.removeAttribute('src'); }
    // the file played is named in the address, so a new copy (made, or made again) is loaded afresh, not read on from the old one
    const url = `/api/clip/${clip.id}/video?v=${encodeURIComponent(clip.play.src || '')}`;
    if (clip.play.ready && this.video.getAttribute('src') !== url) this.video.src = url;
    return this.seek(t, quiet);
  }

  /** Go to a media time and show the original's frame there. quiet: this follows another window, so don't tell it back. */
  async seek(t, quiet = false) {
    if (!this.clip) return;
    this.video.pause();
    const me = ++this.seq, clip = this.clip;
    this.quiet = quiet;
    this.t = Math.max(0, Math.min(t, clip.media.duration - 0.001));
    if (this.video.src) this.video.currentTime = this.t + 0.0005;
    this.on.time(this);
    // One request at a time: while one is on its way, only the latest place asked for is kept.
    if (this.waiting) return;
    this.waiting = true;
    try {
      const r = await fetch(`/api/clip/${clip.id}/frame.${this.lossless ? 'png' : 'jpg'}?t=${this.t}`);
      if (!r.ok) throw new Error((await r.json()).error);
      const exact = +r.headers.get('X-Media-Time'), n = +r.headers.get('X-Frame');
      const [bmp, pose] = await Promise.all([r.blob().then(createImageBitmap), api(`clip/${clip.id}/pose?t=${exact}`)]);
      if (me === this.seq) {
        this.bitmap?.close(); this.bitmap = bmp; this.pose = pose; this.t = exact; this.frame = n;
        this.say(); this.draw(); this.on.time(this); this.on.landed?.(this, this.quiet);
      } else bmp.close();
    } catch (e) { if (me === this.seq) this.say(e.message); } finally {
      this.waiting = false;
      if (me !== this.seq && this.clip && !this.playing) this.seek(this.t, this.quiet);
    }
  }
  /** Step by frames. Presses that come while a step is on its way add up, so pressing fast moves fast.
   *  Resolves to true if the clip's first or last frame stopped it. */
  stepFrames(by) {
    if (!this.clip) return Promise.resolve(false);
    this.stepAcc = (this.stepAcc || 0) + by;
    if (this.stepping) return this.stepping;
    this.stepping = (async () => {
      let edge = false;
      try {
        if (this.playing) await this.pause();
        while (this.stepAcc) {
          const n = this.stepAcc; this.stepAcc = 0;
          const from = this.frame ?? null, r = await api(`clip/${this.clip.id}/step?t=${this.t + 0.0002}&by=${n}`);
          edge = from != null && r.frame === from;
          this.t = r.media_s + 0.0002;
          await this.seek(this.t);
          while (this.waiting) await new Promise(ok => setTimeout(ok, 15));     // let the frame land before the next step
        }
      } catch (e) { this.say(e.message); } finally { this.stepping = null; this.stepAcc = 0; }
      return edge;
    })();
    return this.stepping;
  }
  async play() {
    if (!this.clip || !this.video.src) return;
    this.seq++; this.bitmap?.close(); this.bitmap = null; this.pose = null;
    this.video.currentTime = this.t;
    try { await this.video.play(); } catch (e) { return this.say('Playback couldn’t start: ' + e.message); }
    const tick = (_, m) => {
      if (!this.playing) return;
      this.t = m.mediaTime; this.frame = null; this.draw(); this.on.time(this);
      this.video.requestVideoFrameCallback(tick);
    };
    this.video.requestVideoFrameCallback(tick);
    this.on.time(this);
  }
  pause() { this.video.pause(); return this.seek(this.t); }
  toggle() { return this.playing ? this.pause() : this.play(); }
  set rate(r) { this.video.defaultPlaybackRate = this.video.playbackRate = r; }

  // ---------------------------------------------------------------- picture adjustments (on screen only)
  /** p: {brightness, contrast, saturate (%), hue (°), gamma, sharpen, invert}. Gamma and sharpening go through an SVG filter,
   *  used only on paused frames. */
  setPicture(p = {}) {
    const n = (k, d) => p[k] ?? d, gamma = n('gamma', 1), sharp = n('sharpen', 0);
    let svg = document.getElementById('picture-svg');
    if (!svg) {
      svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.id = 'picture-svg'; svg.setAttribute('width', '0'); svg.setAttribute('height', '0'); svg.style.position = 'absolute';
      svg.innerHTML = '<filter id="picture-fx" color-interpolation-filters="sRGB"><feComponentTransfer><feFuncR type="gamma"/><feFuncG type="gamma"/><feFuncB type="gamma"/></feComponentTransfer>'
        + '<feConvolveMatrix order="3" preserveAlpha="true"/></filter>';
      document.body.append(svg);
    }
    for (const f of svg.querySelectorAll('feFuncR, feFuncG, feFuncB')) { f.setAttribute('amplitude', '1'); f.setAttribute('exponent', String(1 / gamma)); f.setAttribute('offset', '0'); }
    const a = sharp; svg.querySelector('feConvolveMatrix').setAttribute('kernelMatrix', `0 ${-a} 0 ${-a} ${1 + 4 * a} ${-a} 0 ${-a} 0`);
    const css = [n('brightness', 100) !== 100 && `brightness(${n('brightness', 100)}%)`, n('contrast', 100) !== 100 && `contrast(${n('contrast', 100)}%)`,
      n('saturate', 100) !== 100 && `saturate(${n('saturate', 100)}%)`, n('hue', 0) && `hue-rotate(${n('hue', 0)}deg)`, p.invert && 'invert(1)',
      (gamma !== 1 || sharp > 0) && 'url(#picture-fx)'].filter(Boolean);
    this.filterCss = css.join(' ') || null; this.adjusted = !!this.filterCss;
    // gamma and sharpening are slow to draw (tens of ms a frame), so playback leaves them out and keeps the rest
    this.filterPlay = css.filter(x => !x.startsWith('url(')).join(' ') || null;
    this.draw();
  }

  // ---------------------------------------------------------------- zoom and pan
  fit() { this.view = null; this.draw(); }
  box() { const r = this.canvas.getBoundingClientRect(); return [r.width || 1, r.height || 1]; }
  now() {
    const [w, H] = this.box(), [iw, ih] = this.size, s = Math.min(w / iw, H / ih);
    return this.view || { s, x: (w - iw * s) / 2, y: (H - ih * s) / 2, fit: s };
  }
  keep() {                          // don't let the picture be lost off the edge
    if (!this.view) return;
    const [w, H] = this.box(), [iw, ih] = this.size, v = this.view, m = 60;
    v.x = Math.min(w - m, Math.max(m - iw * v.s, v.x)); v.y = Math.min(H - m, Math.max(m - ih * v.s, v.y));
  }
  toImage(px, py) { const v = this.now(); return [(px - v.x) / v.s, (py - v.y) / v.s]; }
  zoom(k, px, py) {
    const v = this.now(), [w, H] = this.box(), [iw, ih] = this.size, fit = Math.min(w / iw, H / ih);
    px ??= w / 2; py ??= H / 2;
    const s = Math.min(24, Math.max(fit, v.s * k));
    this.view = s <= fit * 1.001 ? null : { s, x: px - (px - v.x) * s / v.s, y: py - (py - v.y) * s / v.s };
    this.keep(); this.draw();
  }
  /** Pointer handling. Annotation tools hook in through on.down/drag/release/click/cancel; dragging elsewhere pans. */
  mouse() {
    const c = this.canvas; let drag = null;
    c.addEventListener('wheel', e => { e.preventDefault(); this.zoom(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0018)), e.offsetX, e.offsetY); }, { passive: false });
    c.addEventListener('contextmenu', e => { e.preventDefault(); this.on.cancel?.(); });
    c.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      c.focus({ preventScroll: true });
      const p = this.toImage(e.offsetX, e.offsetY);
      drag = { x: e.offsetX, y: e.offsetY, v: this.now(), grab: this.bitmap ? this.on.down?.(p, this.now().s) || null : null, moved: false };
      c.setPointerCapture(e.pointerId);
    });
    c.addEventListener('pointermove', e => {
      const p = this.toImage(e.offsetX, e.offsetY);
      if (drag) {
        if (Math.hypot(e.offsetX - drag.x, e.offsetY - drag.y) > 4) drag.moved = true;
        if (drag.grab) { if (drag.moved) this.on.drag?.(drag.grab, p); }
        else if (drag.moved && this.view) {
          c.classList.add('panning');
          this.view = { ...drag.v, x: drag.v.x + e.offsetX - drag.x, y: drag.v.y + e.offsetY - drag.y };
          this.keep(); this.draw();
        }
      }
      const [w, H] = this.size;
      this.on.cursor(p[0] >= 0 && p[1] >= 0 && p[0] < w && p[1] < H ? p : null);
    });
    const up = e => {
      if (!drag) return;
      const d = drag; drag = null; c.classList.remove('panning');
      const p = this.toImage(e.offsetX, e.offsetY);
      if (d.grab) this.on.release?.(d.grab, p, d.moved);
      else if (!d.moved && e.type === 'pointerup') this.on.click?.(p, e);
    };
    c.addEventListener('pointerup', up); c.addEventListener('pointercancel', up);
    c.addEventListener('pointerleave', () => this.on.cursor(null));
    c.addEventListener('dblclick', () => { if (!this.tool) this.fit(); else this.on.dbl?.(); });
  }

  // ---------------------------------------------------------------- drawing
  draw() {
    if (this.closed) return;
    const [w, H] = this.box(), dpr = devicePixelRatio || 1, c = this.canvas, g = c.getContext('2d');
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(H * dpr); }
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, H);
    if (!this.clip) return;
    const v = this.now(), [iw, ih] = this.size, src = this.bitmap || (this.video.readyState >= 2 ? this.video : null);
    g.imageSmoothingEnabled = v.s * iw / (src?.width || src?.videoWidth || iw) < 3;
    const live = this.playing && !this.bitmap && this.video.readyState >= 2 && !this.exportingFrame;
    if (live) {                     // the video element, placed and sized where the picture is
      const s = this.video.style;
      s.left = `${v.x}px`; s.top = `${v.y}px`; s.width = `${iw * v.s}px`; s.height = `${ih * v.s}px`; s.filter = this.filterPlay || 'none';
      this.video.hidden = false;
    } else {
      this.video.hidden = true;
      if (src) { g.filter = (this.playing ? this.filterPlay : this.filterCss) || 'none'; g.drawImage(src, v.x, v.y, iw * v.s, ih * v.s); g.filter = 'none'; }
    }
    if (this.guides && this.pose?.position && this.bitmap) this.drawGuides(g, v);
    if (src && this.overlay) { g.save(); this.overlay(g, v); g.restore(); }       // annotations show while playing too
  }
  /** The horizon and the sun's bearing, from the logs. If they don't lie on the real ones, something is off. */
  drawGuides(g, v) {
    const p = this.pose, [iw, ih] = this.size;
    g.save(); g.beginPath(); g.rect(v.x, v.y, iw * v.s, ih * v.s); g.clip();
    const dip = -Math.acos(6371000 / (6371000 + Math.max(0, p.height))) * 180 / Math.PI;
    const line = (pts, color, label) => {
      const q = pts.filter(Boolean).map(([x, y]) => [v.x + x * v.s, v.y + y * v.s]);
      if (q.length < 2) return;
      for (const [cl, lw] of [['rgba(0,0,0,.6)', 4], [color, 2]]) {
        g.strokeStyle = cl; g.lineWidth = lw; g.beginPath(); q.forEach((a, i) => i ? g.lineTo(...a) : g.moveTo(...a)); g.stroke();
      }
      const seen = q.filter(([x, y]) => x > v.x + 8 && x < v.x + iw * v.s - 150 && y > v.y + 20 && y < v.y + ih * v.s - 8)[0];
      if (seen) { g.font = '600 12px system-ui'; g.lineWidth = 3; g.strokeStyle = 'rgba(0,0,0,.75)'; g.strokeText(label, seen[0] + 6, seen[1] - 7); g.fillStyle = color; g.fillText(label, seen[0] + 6, seen[1] - 7); }
    };
    const arc = []; for (let a = -60; a <= 60; a += 2) arc.push(directionToPixel(p, p.heading + a, dip));
    line(arc, '#ffd166', 'Horizon');
    if (p.sun[1] > 0) { const up = []; for (let e = p.sun[1]; e >= -60; e -= 2) up.push(directionToPixel(p, p.sun[0], e)); line(up.reverse(), '#ff9f7a', 'Sun’s bearing'); }
    g.restore();
  }
}
