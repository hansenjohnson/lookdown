// One look for each kind of annotation, wherever it's drawn: on the video, the timeline, the map,
// the tool buttons and the table. The color comes from the definition; the shape from the kind.
//   point        ● circle
//   line         ▲ arrow, pointing to the line's second end (on the map and timeline: its true bearing)
//   moment       ◆ diamond (an event with no length)
//   span         ■ square on the picture and map; a bar on the timeline
export const SHAPES = { point: 'circle', line: 'arrow', moment: 'diamond', span: 'square' };
export const OUTLINE = 'rgba(0,0,0,.8)';

export function shapeOf(kind, def) {
  if (kind === 'point') return 'target';
  if (kind === 'line') return 'arrow';
  return def?.span ? 'square' : 'diamond';
}

function path(g, shape, x, y, r, angle) {
  g.beginPath();
  if (shape === 'circle') g.arc(x, y, r, 0, 2 * Math.PI);
  else if (shape === 'diamond') { g.moveTo(x, y - r * 1.25); g.lineTo(x + r * 1.25, y); g.lineTo(x, y + r * 1.25); g.lineTo(x - r * 1.25, y); g.closePath(); }
  else if (shape === 'square') g.rect(x - r, y - r, 2 * r, 2 * r);
  else if (shape === 'x') {                   // a cross: something there but not placed (a skipped point)
    const k = r * 0.8, w = r * 0.32;
    g.moveTo(x - k, y - k + w); g.lineTo(x - k + w, y - k); g.lineTo(x, y - w); g.lineTo(x + k - w, y - k); g.lineTo(x + k, y - k + w); g.lineTo(x + w, y);
    g.lineTo(x + k, y + k - w); g.lineTo(x + k - w, y + k); g.lineTo(x, y + w); g.lineTo(x - k + w, y + k); g.lineTo(x - k, y + k - w); g.lineTo(x - w, y); g.closePath();
  }
  else if (shape === 'arrow') {               // angle: radians clockwise from up
    const p = [[0, -1.5], [1.05, 1.05], [0, 0.45], [-1.05, 1.05]].map(([a, b]) => [x + r * (a * Math.cos(angle) - b * Math.sin(angle)), y + r * (a * Math.sin(angle) + b * Math.cos(angle))]);
    p.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.closePath();
  }
}

/** Draw one glyph on a canvas. angle (arrows only) is in radians, clockwise from straight up.
 *  'target': an open ring with a dot in the middle, for a marked point: big enough to see and grab, and the dot shows the exact pixel. */
export function drawGlyph(g, shape, x, y, r, color, { angle = 0, ring = false, alpha = 1 } = {}) {
  g.save(); g.globalAlpha = alpha;
  if (shape === 'target') {
    g.beginPath(); g.arc(x, y, r, 0, 2 * Math.PI); g.lineWidth = ring ? 4.5 : 3.5; g.strokeStyle = OUTLINE; g.stroke();
    g.lineWidth = ring ? 2.4 : 1.7; g.strokeStyle = ring ? '#fff' : color; g.stroke();
    if (ring) { g.beginPath(); g.arc(x, y, r - 2.2, 0, 2 * Math.PI); g.lineWidth = 1.2; g.strokeStyle = color; g.stroke(); }
    g.beginPath(); g.arc(x, y, 1.6, 0, 2 * Math.PI); g.fillStyle = color; g.fill(); g.lineWidth = 0.8; g.strokeStyle = OUTLINE; g.stroke();
    g.restore(); return;
  }
  path(g, shape, x, y, r, angle);
  g.fillStyle = color; g.fill();
  g.lineWidth = ring ? 3 : 1.5; g.strokeStyle = ring ? '#fff' : OUTLINE; g.lineJoin = 'round'; g.stroke();
  if (ring) { path(g, shape, x, y, r + 2.5, angle); g.lineWidth = 1.2; g.strokeStyle = OUTLINE; g.stroke(); }
  g.restore();
}

/** The same glyph as an SVG string, for buttons, tables and map markers. angle in degrees. */
export function svgGlyph(shape, r, color, { angle = 0, ring = false } = {}) {
  const s = Math.ceil(r * 2 * 1.6 + 6), c = s / 2, k = r;
  let d;
  if (shape === 'circle') d = `<circle cx="${c}" cy="${c}" r="${k}"/>`;
  else if (shape === 'target') return `<svg class="glyph" width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true"><circle cx="${c}" cy="${c}" r="${k}" fill="none" stroke="${OUTLINE}" stroke-width="3"/><circle cx="${c}" cy="${c}" r="${k}" fill="none" stroke="${color}" stroke-width="1.6"/><circle cx="${c}" cy="${c}" r="1.5" fill="${color}"/></svg>`;
  else if (shape === 'diamond') d = `<path d="M${c} ${c - k * 1.25}L${c + k * 1.25} ${c}L${c} ${c + k * 1.25}L${c - k * 1.25} ${c}Z"/>`;
  else if (shape === 'square') d = `<rect x="${c - k}" y="${c - k}" width="${2 * k}" height="${2 * k}"/>`;
  else d = `<path transform="rotate(${angle} ${c} ${c})" d="M${c} ${c - 1.5 * k}L${c + 1.05 * k} ${c + 1.05 * k}L${c} ${c + 0.45 * k}L${c - 1.05 * k} ${c + 1.05 * k}Z"/>`;
  return `<svg class="glyph" width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true"><g fill="${color}" stroke="${ring ? '#fff' : OUTLINE}" stroke-width="${ring ? 2.5 : 1.3}" stroke-linejoin="round">${d}</g></svg>`;
}

/** An element holding a glyph. */
export function glyphEl(shape, r, color, opts) {
  const span = document.createElement('span');
  span.className = 'gl';
  span.innerHTML = svgGlyph(shape, r, color, opts);
  return span;
}
