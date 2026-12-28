// What a sensor sees, from above, drawn from its page's own facts: an angle, where it starts and how far it goes. A page that holds no such facts has no drawing (`viewOf` is null).
// The facts are read by name, so a new page that states them is drawn too. A maker that gives no furthest distance gets a view that fades out, and the words do not give one either.
import { h } from './common.js';
import { coverOf } from './lesson-covers.js';
import { picture } from '../lib/parts/parts.js';
const NS = 'http://www.w3.org/2000/svg';
const RULES = [
  { angle: 'scan_coverage_deg', near: ['blind_range_m', 1], far: ['range_max_m', 1], title: 'Sees all round', what: 'It measures distance in a full circle' },
  { angle: 'fov_horizontal_deg', near: ['range_min_cm', 0.01], far: ['range_max_cm', 0.01], zones: 8, title: 'A grid of distances', what: 'Its view is cut into zones, each with its own distance' },
  { angle: 'mono_hfov_deg', near: ['stereo_ideal_range_m', 1, 0], far: ['stereo_ideal_range_m', 1, 1], title: 'Sees depth', what: 'It sees depth best in this part' },
  { angle: 'depth_hfov_vga_deg', near: ['min_z_640x480_m', 1], title: 'Sees depth', what: 'Closer than that it measures nothing' },
  { angle: 'receive_beam_angle_deg', near: ['min_range_cm', 0.01], far: ['range_max_cm', 0.01], title: 'Hears echoes', what: 'It gives one distance, to the nearest thing in this part' },
];
const say = (m) => (m < 1 ? `${+(m * 100).toPrecision(3)} cm` : `${+m.toPrecision(3)} m`);

function el(tag, attrs, ...kids) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...kids);
  return e;
}

export function viewOf(facts) {
  const read = (spec) => {
    if (!spec) return null;
    const v = facts[spec[0]]?.value, n = spec[2] === undefined ? v : v?.[spec[2]];
    return typeof n === 'number' ? n * spec[1] : null;
  };
  const rule = RULES.find((r) => typeof facts[r.angle]?.value === 'number' && read(r.near) !== null && (!r.far || read(r.far) !== null));
  if (!rule) return null;
  const angle = facts[rule.angle].value, near = read(rule.near), far = read(rule.far);
  const words = far ? `from ${say(near)} to ${say(far)}` : `from ${say(near)}`;
  return { art: draw(angle, near, far, rule.zones ?? 0, `Seen from above: ${angle} degrees wide, ${words}`), title: `${rule.title} ${words}`,
    line: angle >= 360 ? rule.what + '.' : `The view is ${angle} degrees wide. ${rule.what}.` };
}

function draw(angle, near, far, zones, label) {
  const W = 560, H = 315, reach = far ?? near * 12, whole = angle >= 360, half = Math.min(angle, 180) * Math.PI / 360;
  const k = whole ? (H - 44) / 2 / reach : Math.min((W - 90) / reach, (H - 44) / (2 * reach * Math.sin(half)));
  const ox = whole ? W / 2 : (W - reach * k) / 2 + 6, oy = H / 2, R = reach * k, n = Math.max(near * k, 5);
  const at = (d, t) => `${(ox + d * Math.cos(t)).toFixed(1)} ${(oy + d * Math.sin(t)).toFixed(1)}`;
  const id = 'sv' + Math.random().toString(36).slice(2, 8);
  const stop = (o, c, a = 1) => el('stop', { offset: o, 'stop-color': `var(${c})`, 'stop-opacity': a });
  const fade = el('radialGradient', { id, gradientUnits: 'userSpaceOnUse', cx: ox, cy: oy, r: R }, stop(n / R, '--kind-picture'), stop(Math.min(0.55, n / R + 0.25), '--kind-depth', 0.95), stop(0.82, '--kind-range', 0.6), stop(1, '--kind-range', far ? 0.28 : 0));
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': label, class: 'sees' }, el('defs', {}, fade));
  if (whole) svg.append(el('path', { d: `M${ox - R} ${oy}a${R} ${R} 0 1 0 ${2 * R} 0a${R} ${R} 0 1 0 ${-2 * R} 0M${ox - n} ${oy}a${n} ${n} 0 1 0 ${2 * n} 0a${n} ${n} 0 1 0 ${-2 * n} 0`, fill: `url(#${id})`, 'fill-rule': 'evenodd' }));
  else svg.append(el('path', { d: `M${at(n, -half)}A${n} ${n} 0 0 1 ${at(n, half)}L${at(R, half)}A${R} ${R} 0 0 0 ${at(R, -half)}Z`, fill: `url(#${id})` }));
  for (let i = 1; i < zones; i += 1) { const t = -half + 2 * half * i / zones; svg.append(el('path', { d: `M${at(n, t)}L${at(R, t)}`, stroke: 'var(--surface-1)', 'stroke-width': 2 })); }
  for (const d of rings(reach, far)) {
    const r = d * k, end = whole ? Math.PI / 4 : half, [x, y] = at(r, end).split(' ').map(Number);
    svg.append(whole ? el('circle', { cx: ox, cy: oy, r, class: 'sees-ring' }) : el('path', { d: `M${at(r, -half)}A${r} ${r} 0 0 1 ${at(r, half)}`, class: 'sees-ring' }));
    svg.append(el('text', { x: whole ? x + 6 : x - 4, y: Math.min(y + 17, H - 5), 'text-anchor': whole ? 'start' : 'middle', class: 'sees-word' }, say(d)));
  }
  svg.append(whole ? el('circle', { cx: ox, cy: oy, r: 9, class: 'sees-body' }) : el('rect', { x: ox - 16, y: oy - 22, width: 13, height: 44, rx: 5, class: 'sees-body' }), el('circle', { cx: whole ? ox : ox - 5, cy: oy, r: 3.5, fill: 'var(--kind-picture)' }));
  return svg;
}

// two or three round distances inside the view, and its end where the maker gives one
function rings(reach, far) {
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10].find((s) => reach / s <= 3.5) ?? reach / 2, out = [];
  for (let d = step; d < reach * 0.78; d += step) out.push(+d.toFixed(3));
  return far ? [...out, far] : out;
}

// the figure of it: what a sensor sees, from its page's facts; a model whose facts do not say has the picture of its first lesson, and one with neither has none
export function seesFigure(p, lessons = []) {
  const v = viewOf(p.facts), lz = lessons[0], cover = v || !lz ? null : coverOf(lz);
  if (!v && !cover) return null;
  return h('figure', { class: 'look', id: 'sees', 'data-of': v ? 'facts' : 'lesson' }, picture({ kind: cover ? cover.kind : null, picture: { art: v ? v.art : cover.art } }),
    h('figcaption', null, h('b', null, v ? v.title : cover.name), h('span', { class: 'why' }, v ? v.line : cover.line + '.')));
}
