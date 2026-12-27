// The charts in front of one training (RFC-0057 step 3): each answers one question with the form that fits it, and all of them stand at the same round. How its tries end is a
// share (stacked), what earned and what cost reward is a sum with a sign (bars from zero, and a strip of every round), how long a try lasts and where the time went are amounts
// (columns). They draw the trainer's curves and work out one thing: an ending's share of the endings that round reports. A training without such curves has no such chart.
import { el, num, plain, points } from './common.js';

const NS = 'http://www.w3.org/2000/svg';
const W = 300, H = 100, COLUMNS = 40, BINS = 240, CELLS = 48;
const brief = (v) => num(Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 10) / 10);      // an amount beside its chart; the table has it in full
const svgEl = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };

// a colour belongs to the thing, not to its place in the list
const ENDINGS = { time_out: 1, obstacle_collision: 2, fell_over: 3, fell: 3, field_boundary: 4, nan_state: 5 };
const colour = (n) => (n >= 1 && n <= 5 ? `var(--chart-${n})` : 'var(--chart-other)');

// the value of a curve at x: its nearest point
export function nearest(all, x) {
  let lo = 0, hi = all.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (all[m][0] < x) lo = m; else hi = m; }
  return Math.abs(all[lo][0] - x) <= Math.abs(all[hi][0] - x) ? all[lo] : all[hi];
}

// at most n groups of a curve's points, each its mean: what a long training is drawn from
function binned(all, n) {
  const step = Math.ceil(all.length / n), out = [];
  for (let i = 0; i < all.length; i += step) {
    const part = all.slice(i, i + step);
    out.push([part[part.length - 1][0], part.reduce((s, p) => s + p[1], 0) / part.length]);
  }
  return out;
}

function panel(title, key) {
  const box = el('section', 'tr-panel'), head = el('div', 'tr-phead'), read = el('span', 'tr-read cp-m');
  box.dataset.panel = key; box.setAttribute('aria-label', title);
  head.append(el('h2', null, title), read); box.append(head);
  return { box, read };
}

const key = (n, word) => { const k = el('span', 'tr-key'), i = el('i'); i.style.background = colour(n); const v = el('b', 'cp-m'); k.append(i, word, v); return { el: k, v }; };

// amounts on top of each other for every round: columns for a short training, areas for a long one. series: [{word, n, all}] on the same rounds; share: of their sum
function stack({ title, id, series, share = false, unit, label, onRound }) {
  const p = panel(title, id), plot = el('div', 'tr-plot tr-plot--small'), svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none', role: 'img', 'aria-label': label });
  const bins = series.map((s) => binned(s.all, s.all.length > COLUMNS ? BINS : COLUMNS)), n = bins[0].length, columns = series[0].all.length <= COLUMNS;
  const sums = Array.from({ length: n }, (_, i) => bins.reduce((t, b) => t + (b[i]?.[1] ?? 0), 0));
  const top = share ? 1 : Math.max(...sums, 0) || 1, xs = bins[0].map((q) => q[0]), x0 = xs[0], x1 = xs[n - 1];
  const X = (i) => (columns ? (i + .5) * W / n : x1 > x0 ? W * (xs[i] - x0) / (x1 - x0) : W / 2);
  const part = (i, k) => { const v = bins[k][i]?.[1] ?? 0; return share ? (sums[i] > 0 ? v / sums[i] : 0) : v / top; };
  const base = new Array(n).fill(0);
  series.forEach((s, k) => {
    const lo = [...base]; for (let i = 0; i < n; i++) base[i] += part(i, k);
    if (base.every((v, i) => v === lo[i])) return;
    const g = svgEl('g', { fill: colour(s.n), stroke: colour(s.n), 'data-series': s.word, class: series.length > 1 ? 'tr-part' : 'tr-one' });
    if (columns) {
      const w = Math.min(W / n * .5, 14);
      for (let i = 0; i < n; i++) { const h = (base[i] - lo[i]) * H; if (h > 0) g.append(svgEl('line', { x1: (X(i) - w / 2).toFixed(2), x2: (X(i) + w / 2).toFixed(2), y1: (H - base[i] * H).toFixed(2), y2: (H - base[i] * H).toFixed(2), class: 'tr-cap' }), svgEl('rect', { x: (X(i) - w / 2).toFixed(2), y: (H - base[i] * H).toFixed(2), width: w.toFixed(2), height: Math.max(h - (lo[i] > 0 ? 1.4 : 0), .6).toFixed(2) })); }
    } else {
      const up = base.map((v, i) => `${X(i).toFixed(2)},${(H - v * H).toFixed(2)}`), down = lo.map((v, i) => `${X(i).toFixed(2)},${(H - v * H).toFixed(2)}`).reverse();
      g.append(svgEl('polygon', { points: [...up, ...down].join(' '), class: 'tr-area' }));
      g.append(svgEl('polyline', { points: up.join(' '), class: 'tr-edge' }));
    }
    svg.append(g);
  });
  const cross = el('i', 'tr-cross'); plot.append(svg, cross);
  const ys = el('div', 'tr-ys cp-m'); ys.append(el('span', null, share ? '100%' : brief(top)), el('span', null, '0'));
  const body = el('div', 'tr-pbody'); body.append(ys, plot); p.box.append(body);
  const keys = series.map((s) => key(s.n, s.word));
  if (series.length > 1) { const l = el('div', 'tr-keys'); l.append(...keys.map((k) => k.el)); p.box.append(l); }
  const index = (x) => { let best = 0; for (let i = 1; i < n; i++) if (Math.abs(xs[i] - x) < Math.abs(xs[best] - x)) best = i; return best; };
  plot.addEventListener('pointermove', (e) => { const r = plot.getBoundingClientRect(), f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); onRound(columns ? xs[Math.min(n - 1, Math.floor(f * n))] : x0 + f * (x1 - x0)); });
  return { el: p.box, show(x) {
    const now = series.map((s) => nearest(s.all, x)[1]), sum = now.reduce((t, v) => t + v, 0);
    cross.style.left = `${100 * (columns ? X(index(x)) : x1 > x0 ? W * (Math.min(x1, Math.max(x0, x)) - x0) / (x1 - x0) : W / 2) / W}%`;
    keys.forEach((k, i) => { k.v.textContent = share ? (sum > 0 ? `${Math.round(100 * now[i] / sum)}%` : '–') : brief(now[i]); k.el.dataset.none = String(!(now[i] > 0)); });
    p.read.textContent = share ? (sum > 0 ? '' : 'no try ended') : `${brief(sum)} ${unit}`;
  } };
}

// what earned and what cost reward: a bar from zero for the round, and a strip of every round, each strip as strong as that reward's own largest
function rewards(list, onRound) {
  const p = panel('What earned and what cost reward', 'rewards'), grid = el('div', 'tr-rewards');
  let max = 0; for (const r of list) for (const q of r.all) max = Math.max(max, Math.abs(q[1]));
  const rows = list.map((r) => {
    const own = r.all.reduce((m, q) => Math.max(m, Math.abs(q[1])), 0), cells = binned(r.all, CELLS), strip = el('span', 'tr-strip'), bar = el('span', 'tr-bar'), fill = el('i'), val = el('span', 'tr-val cp-m'), name = el('span', 'tr-name', r.word);
    strip.setAttribute('aria-hidden', 'true'); name.title = r.name;
    for (const [, v] of cells) { const c = el('i'); if (own && v) { c.style.background = colour(v > 0 ? 1 : 2); c.style.opacity = String(.15 + .85 * Math.abs(v) / own); } strip.append(c); }
    strip.addEventListener('pointermove', (e) => { const b = strip.getBoundingClientRect(); onRound(cells[Math.min(cells.length - 1, Math.max(0, Math.floor((e.clientX - b.left) / b.width * cells.length)))][0]); });
    bar.append(fill); grid.append(name, strip, bar, val);
    return { r, fill, val, name };
  });
  const keys = el('div', 'tr-keys'); keys.append(key(1, 'earned').el, key(2, 'cost').el, el('span', 'tr-note', 'The strip is every round, first to last.'));
  p.box.append(grid, keys);
  return { el: p.box, show(x) {
    for (const { r, fill, val, name } of rows) {
      const v = nearest(r.all, x)[1], w = max ? 50 * Math.abs(v) / max : 0;
      fill.style.width = `${v ? Math.max(w, .8) : 0}%`; fill.style.left = `${v < 0 ? 50 - Math.max(w, .8) : 50}%`; fill.style.background = colour(v < 0 ? 2 : 1);
      fill.dataset.side = v < 0 ? 'cost' : 'earned'; val.textContent = num(Math.round(v * 1e4) / 1e4 || 0); name.dataset.none = String(!v);
    }
  } };
}

// every chart this training has the numbers for, and what sets their round
export function panels(curves, onRound) {
  const get = (n) => points(curves[n]), out = [], under = (pre) => Object.keys(curves).filter((k) => k.startsWith(pre) && get(k)).map((k) => ({ name: k, key: k.slice(pre.length), word: plain(k).words, all: get(k) }));
  const same = (list) => list.length > 0 && list.every((s) => s.all.length === list[0].all.length);
  const ends = under('Episode_Termination/').filter((s) => s.all.every((q) => q[1] >= 0)).map((s) => ({ ...s, n: ENDINGS[s.key] ?? 0 })).sort((a, b) => (a.n || 9) - (b.n || 9));
  if (ends.length > 1 && same(ends)) out.push(stack({ title: 'How its tries end', id: 'endings', series: ends, share: true, label: `The share of each way a try ended, round by round: ${ends.map((s) => s.word).join(', ')}`, onRound }));
  const paid = under('Episode_Reward/').sort((a, b) => Math.abs(b.all[b.all.length - 1][1]) - Math.abs(a.all[a.all.length - 1][1]));
  if (paid.length > 1) out.push(rewards(paid, onRound));
  const len = get('Train/mean_episode_length');
  if (len) out.push(stack({ title: 'How long a try lasts', id: 'length', series: [{ word: 'Steps', n: 5, all: len }], unit: 'steps', label: `Steps before a try ends, from ${num(len[0][1])} to ${num(len[len.length - 1][1])}`, onRound }));
  const drive = get('Perf/collection_time'), learn = get('Perf/learning_time');
  if (drive && learn && drive.length === learn.length) out.push(stack({ title: 'Where the time went', id: 'time', series: [{ word: 'Driving', n: 1, all: drive }, { word: 'Learning', n: 3, all: learn }], unit: 'seconds', label: 'Seconds driving and seconds learning, round by round', onRound }));
  return out;
}

// the same numbers as a table, for a reader who wants no chart: the front's curves, at most 60 rounds of them
export function numbers(curves, names) {
  const list = names.map((n) => ({ n, all: points(curves[n]) })).filter((c) => c.all), first = list[0]?.all;
  if (!first) return null;
  const step = Math.ceil(first.length / 60), xs = first.filter((_, i) => i % step === 0 || i === first.length - 1).map((q) => q[0]);
  const wrap = el('div', 'scrolls tr-table'), t = el('table'), h = el('tr'), body = el('tbody'), thead = el('thead');
  wrap.tabIndex = 0; wrap.setAttribute('role', 'region'); wrap.setAttribute('aria-label', 'The numbers, round by round');
  h.append(el('th', null, 'Round'), ...list.map((c) => { const th = el('th', null, plain(c.n).words); th.title = c.n; return th; })); thead.append(h);
  for (const x of xs) { const r = el('tr'); r.append(el('td', 'cp-m', num(x)), ...list.map((c) => el('td', 'cp-m', num(nearest(c.all, x)[1])))); body.append(r); }
  t.append(thead, body); wrap.append(t);
  return wrap;
}
