// The training run page (RFC-0057 step 3, PRD-005 FR7): one imported run, its curves as the trainer's recipe exported them to JSON (the lab reads no tfevents),
// its state, the trainer, the late flag, the model's sha. What the trainer says about itself is shown under its own heading, labelled. It only shows what
// GET .../training/<id> answers. window.__trainingRun is the tests' handle: {ready, state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { fold, stateMark } from '../../lib/parts/parts.js';
import { nearest, numbers, panels } from './charts.js';
import { API, $, day, el, face, json, mountPage, nameOf, num, plain, points, short, stateOf } from './common.js';

const id = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
const S = { body: null, drawn: [], skipped: [], sel: new URLSearchParams(location.search).get('chart') ?? '', ready: false };
window.__trainingRun = { ready: false, state: () => ({ id, drawn: S.drawn, skipped: S.skipped, sel: S.sel }) };
mountPage([{ label: short(id, 8) }], () => [
  ...S.drawn.map((n) => ({ id: `chart.${n}`, title: `Show ${plain(n).words}`, section: 'Charts', keywords: [n], run: () => { choose(n); $('chart').scrollIntoView({ block: 'center' }); } })),
  ...(now.slider ? [['first', 'Go to the first round', () => 0], ['last', 'Go to the last round', (n) => n - 1]].map(([k, title, at]) => ({ id: `round.${k}`, title, section: 'Rounds', run: () => { const all = points(S.body.curves[S.rounds]); setRound(all[at(all.length)][0]); } })) : []),
]);

const FRONT = ['Train/mean_reward', 'Train/mean_episode_length', 'Episode_Reward/goal_arrival', 'Episode_Termination/obstacle_collision', 'Episode_Termination/fell_over', 'Episode_Termination/fell', 'Episode_Termination/time_out'];
const FRONT_MAX = 6;
const NS = 'http://www.w3.org/2000/svg';
const mono = (v) => el('span', 'cp-m', String(v));
const row = (dl, k, ...v) => { dl.append(el('dt', null, k)); const dd = el('dd'); dd.append(...v.map((x) => (typeof x === 'string' ? document.createTextNode(x) : x))); dl.append(dd); };

const MAX_POINTS = 2000;            // a curve of 200k points is thinned to about this many for drawing; its numbers (count, range, last) are of all of them

// every n-th point, and always the last
function thinned(pts) {
  if (pts.length <= MAX_POINTS) return pts;
  const step = Math.ceil(pts.length / MAX_POINTS), out = [];
  for (let i = 0; i < pts.length; i += step) out.push(pts[i]);
  if (out[out.length - 1] !== pts[pts.length - 1]) out.push(pts[pts.length - 1]);
  return out;
}

const range = (all) => {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;       // no Math.min(...all): spreading 200k arguments overflows the stack
  for (const [x, y] of all) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  return { x0, x1, y0, y1 };
};

function plot(name, all) {
  const { x0, x1, y0, y1 } = range(all), pts = thinned(all);
  const W = 300, H = 100, sx = x1 > x0 ? W / (x1 - x0) : 0, sy = y1 > y0 ? H / (y1 - y0) : 0;
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', `${plain(name).words}: ${all.length} points, from ${num(all[0][1])} to ${num(all[all.length - 1][1])}`);
  const line = document.createElementNS(NS, pts.length > 1 ? 'polyline' : 'circle');
  line.setAttribute('class', 'tr-line');
  const X = (x) => (sx ? (x - x0) * sx : W / 2), Y = (y) => (sy ? H - (y - y0) * sy : H / 2);
  if (pts.length > 1) line.setAttribute('points', pts.map(([x, y]) => `${X(x).toFixed(2)},${Y(y).toFixed(2)}`).join(' '));
  else { line.setAttribute('cx', X(pts[0][0])); line.setAttribute('cy', Y(pts[0][1])); line.setAttribute('r', 2); }
  svg.append(line);
  return svg;
}

// a small chart: its plain name, its last value and its line; the trainer's own name is its title
function small(name, all) {
  const fig = el('figure', 'tr-curve'); fig.dataset.curve = name; fig.title = name;
  const cap = el('figcaption'); cap.append(el('span', null, plain(name).words), mono(num(all[all.length - 1][1])));
  fig.append(cap, plot(name, all));
  return fig;
}

// every chart in front stands at one round: the slider's, or where the pointer is on any of them
const now = { x: null, panels: [], main: null, slider: null, word: null };
function setRound(x) {
  now.x = x;
  for (const p of now.panels) p.show(x);
  now.main?.(x);
  if (!now.slider) return;
  const all = points(S.body.curves[S.rounds]); let i = 0;
  const q = nearest(all, x); i = all.indexOf(q);
  now.slider.value = String(i); now.word.textContent = `Round ${num(q[0])}${q === all[all.length - 1] ? ', the last' : ''}`;
  now.slider.setAttribute('aria-valuetext', now.word.textContent);
}

// reward has a sign, so its line and its ground say which side of zero it is on
function signed(svg, y0, y1) {
  const zero = y1 <= 0 ? 0 : y0 >= 0 ? 100 : 100 * y1 / (y1 - y0), line = svg.querySelector('polyline');
  if (!line) return;
  const mk = (tag, at) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(at)) e.setAttribute(k, v); return e; };
  const grad = mk('linearGradient', { id: 'tr-sign', gradientUnits: 'userSpaceOnUse', x1: 0, y1: 0, x2: 0, y2: 100 });
  for (const [o, c] of [[0, 1], [zero, 1], [zero, 2], [100, 2]]) { const st = mk('stop', { offset: `${o}%` }); st.style.stopColor = `var(--chart-${c})`; grad.append(st); }
  // the ground fades from the far ends to nothing at zero
  const wash = mk('linearGradient', { id: 'tr-sign-wash', gradientUnits: 'userSpaceOnUse', x1: 0, y1: 0, x2: 0, y2: 100 });
  for (const [o, c, a] of [[0, 1, .2], [zero, 1, 0], [zero, 2, 0], [100, 2, .16]]) { const st = mk('stop', { offset: `${o}%` }); st.style.stopColor = `var(--chart-${c})`; st.style.stopOpacity = String(a); wash.append(st); }
  const defs = mk('defs', {}); defs.append(grad, wash);
  const pts = line.getAttribute('points'), first = pts.slice(0, pts.indexOf(',')), last = pts.slice(pts.lastIndexOf(' ') + 1).split(',')[0];
  svg.prepend(defs, mk('polygon', { points: `${first},${zero} ${pts} ${last},${zero}`, class: 'tr-wash', fill: 'url(#tr-sign-wash)' }), mk('line', { x1: 0, x2: 300, y1: zero, y2: zero, class: 'tr-zero' }));
  line.style.stroke = 'url(#tr-sign)';
}

// the chosen chart, large, with its scale and where the round is
function large(name, all) {
  const { x0, x1, y0, y1 } = range(all), host = $('chart'), p = plain(name), seconds = name.endsWith('/time'), sign = name.startsWith('Train/mean_reward') || name.startsWith('Episode_Reward/');
  const head = el('div', 'tr-chead'), read = el('span', 'tr-read cp-m');
  head.append(el('h2', null, p.words), read);
  const box = el('div', 'tr-plot'), svg = plot(name, all), cross = el('i', 'tr-cross'), dot = el('i', 'tr-dot');
  if (sign) signed(svg, y0, y1);
  const ys = el('div', 'tr-ys cp-m'); ys.append(el('span', null, num(y1)), ...(y1 > y0 ? [el('span', null, num((y0 + y1) / 2)), el('span', null, num(y0))] : []));
  const xs = el('div', 'tr-xs'); xs.append(mono(num(x0)), el('span', null, seconds ? 'seconds' : 'rounds of training'), mono(num(x1)));
  box.append(svg, cross, dot);
  const show = (x) => {
    const q = nearest(all, x), left = `${x1 > x0 ? 100 * (q[0] - x0) / (x1 - x0) : 50}%`;
    read.textContent = `${num(q[1])} at ${seconds ? 'second' : 'round'} ${num(q[0])}`;
    cross.style.left = left; dot.style.left = left; dot.style.top = `${y1 > y0 ? 100 * (y1 - q[1]) / (y1 - y0) : 50}%`;
    dot.style.background = sign ? `var(--chart-${q[1] < 0 ? 2 : 1})` : 'var(--accent)';
  };
  box.addEventListener('pointermove', (e) => { const b = box.getBoundingClientRect(), x = x0 + (x1 - x0) * Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)); (seconds ? show : setRound)(x); });
  host.dataset.curve = name;
  host.replaceChildren(head, ys, box, xs, el('p', 'tr-range cp-m', `${name} · ${all.length} points · y ${num(y0)} to ${num(y1)}`));
  now.main = seconds ? null : show;
  show(seconds || now.x == null ? x1 : now.x);
}

function choose(name) {
  S.sel = name;
  const q = new URLSearchParams(location.search); q.set('chart', name);
  history.replaceState(null, '', `${location.pathname}?${q}`);
  large(name, points(S.body.curves[name]));
  for (const b of document.querySelectorAll('[data-pick]')) b.setAttribute('aria-pressed', String(b.dataset.pick === name));
}
const pick = (name) => { const b = el('button', 'tr-pick'); b.type = 'button'; b.dataset.pick = name; b.append(small(name, points(S.body.curves[name]))); b.addEventListener('click', () => { choose(name); $('chart').scrollIntoView({ block: 'center' }); }); return b; };

function renderCurves(curves) {
  for (const name of Object.keys(curves)) (points(curves[name]) ? S.drawn : S.skipped).push(name);
  if (!S.drawn.length) { $('front').hidden = true; return []; }
  const first = FRONT.find((n) => S.drawn.includes(n)) ?? S.drawn[0];
  S.rounds = S.drawn.includes('Train/mean_reward') ? 'Train/mean_reward' : S.drawn.find((n) => !n.endsWith('/time')) ?? first;
  now.panels = panels(curves, setRound);
  $('panels').replaceChildren(...now.panels.map((p) => p.el));
  // a training whose curves are none of those the panels know keeps its first few as small lines
  const picks = now.panels.length ? [] : S.drawn.slice(0, FRONT_MAX);
  $('picks').hidden = !picks.length; $('picks').replaceChildren(...picks.map(pick));
  const all = points(curves[S.rounds]);
  if (all.length > 1) {
    const bar = el('label', 'tr-round'); now.word = el('span', 'cp-m'); now.slider = el('input'); Object.assign(now.slider, { type: 'range', id: 'round', min: '0', max: String(all.length - 1), step: '1' });
    now.slider.setAttribute('aria-label', 'Round of training'); now.slider.addEventListener('input', () => setRound(all[+now.slider.value][0]));
    bar.append(now.word, now.slider); $('chart').after(bar);
  }
  const groups = new Map();
  for (const n of S.drawn) { const g = plain(n).group; groups.set(g, [...(groups.get(g) ?? []), n]); }
  const body = el('div', 'tr-groups');
  const fill = () => { if (body.dataset.full) return; body.dataset.full = '1'; body.prepend(...[...groups].flatMap(([g, list]) => { const box = el('div', 'tr-curves'); box.append(...list.map(pick)); return [el('h3', null, g), box]; })); choose(S.sel); };
  const hint = el('p', 'cp-hint', `${S.drawn.length} of ${Object.keys(curves).length} charts can be drawn${S.skipped.length ? `; not drawn: ${S.skipped.join(', ')}` : ''}.`); hint.id = 'curvehint';
  body.append(hint);
  const more = fold('Every number as its own chart', String(S.drawn.length), body, { id: 'more' });
  more.addEventListener('toggle', () => { if (more.open) fill(); });
  const cells = el('div'), table = fold('The numbers, round by round', null, cells, { id: 'numbers' });
  table.addEventListener('toggle', () => { if (table.open && !cells.firstChild) { const t = numbers(curves, S.drawn.filter((n) => !n.endsWith('/time'))); if (t) cells.append(t); } });
  if (S.drawn.includes(S.sel)) large(S.sel, points(curves[S.sel])); else { S.sel = first; large(first, points(curves[first])); }
  setRound(all[all.length - 1][0]);
  return [more, table];
}

function render(d) {
  const r = d.result, rc = d.receipt, name = nameOf(rc.robot, rc.layer), state = stateOf(r.state);
  document.title = `${name} · Training · Observatory`;
  $('headline').textContent = name;
  const sub = $('sub'), mark = stateMark(state); mark.id = 'stateBadge';
  sub.replaceChildren(mark);
  if (r.late) { const l = stateMark({ status: 'warn', word: 'Late' }); l.id = 'lateBadge'; sub.append(l); }
  if (d.model_stored === false) { const m = stateMark({ status: 'error', word: 'Model not stored' }); m.id = 'modelBadge'; sub.append(m); }
  sub.append(el('span', null, `${day(rc.imported_at)}, on ${r.trainer.name}`));
  S.body = d;
  const more = renderCurves(d.curves);

  const pic = face(rc.robot, 'tr-face'); if (pic.firstChild) $('card').prepend(pic);
  const facts = $('facts'), main = d.curves['Train/mean_reward'], rounds = points(main);
  if (rounds) row(facts, 'Rounds', mono(num(rounds[rounds.length - 1][0] - rounds[0][0] + (rounds.length > 1 ? 1 : 0))));
  const timed = points(d.curves['Train/mean_reward/time']);
  if (timed) row(facts, 'Took', `${num(Math.round(timed[timed.length - 1][0]))} seconds`);
  const goal = points(d.curves['Episode_Reward/goal_arrival']);
  if (goal) row(facts, 'Reached the goal', goal.some((q) => q[1] > 0) ? 'yes, in some tries' : 'not in any round');
  row(facts, 'Trained on', r.trainer.name);
  row(facts, 'Model', d.model_stored === false ? 'not stored' : d.model_stored ? 'stored, ready to test' : 'its receipt does not say');

  const dl = el('dl', 'cp-kv'); dl.id = 'summary';
  row(dl, 'State', r.state.replaceAll('_', ' ') + (r.state === 'stopped_with_checkpoint' ? ' (a timed run that kept a checkpoint is not a failure)' : ''));
  row(dl, 'Late', r.late ? 'yes: the result arrived after its window' : 'no');
  row(dl, 'Trainer', mono(r.trainer.name), ` · ${r.trainer.kind}`);
  if (r.trainer.owner) row(dl, 'Owner (the trainer\'s entry says)', r.trainer.owner);
  row(dl, 'Robot', mono(rc.robot ?? '—')); row(dl, 'Layer', mono(rc.layer ?? '—'));
  row(dl, 'Job', mono(id)); row(dl, 'Model', mono(rc.model_sha256));
  if (d.model_note) row(dl, d.model_stored === false ? 'Model not stored' : 'Model stored?', d.model_note);
  if (r.checkpoint_sha256) row(dl, 'Checkpoint', mono(r.checkpoint_sha256), ' (stored, never opened)');
  row(dl, 'Bundle', mono(rc.bundle_sha256 ?? '—')); row(dl, 'Lock', mono(d.lock_sha256));
  row(dl, 'Imported', mono(rc.imported_at), ` by ${rc.caller ?? '—'}`);

  const words = [['Metrics', d.trainer_metrics], ['Hardware it reported', d.reported_hardware]].filter(([, w]) => w);
  let said = null;
  if (words.length) {
    const w = el('dl', 'cp-kv'), label = el('p', 'cp-hint', words[0][1].label.charAt(0).toUpperCase() + words[0][1].label.slice(1) + '.'); w.id = 'words'; label.id = 'wordslabel';
    for (const [k, v] of words) row(w, k, typeof v.value === 'string' ? v.value : mono(JSON.stringify(v.value)));
    said = fold('The trainer\'s words', 'not checked by the lab', [label, w], { id: 'wordssec' });
  }
  const recipe = el('pre', 'tr-pre', JSON.stringify(d.recipe, null, 2)); recipe.id = 'recipe'; recipe.tabIndex = 0;
  $('folds').replaceChildren(...[...more, said, fold('The recipe as submitted', d.recipe?.commit ? `commit ${short(d.recipe.commit, 8)}` : null, recipe, { id: 'recipesec' }), fold('Where it came from, and its checksums', null, dl, { id: 'sumsec', ...(d.model_stored === false ? { open: true } : {}) })].filter(Boolean));
  $('body').hidden = false;
  mountProvenance($('prov'), {
    real: 'the numbers the trainer brought back, read only',
    notShown: 'whether it drives better: its test rooms say that',
  });
}

async function main() {
  const r = await json(`${API}training/${encodeURIComponent(id)}`);
  if (r.status !== 200 || !r.body || r.body.error) {
    const why = r.body?.error || `The training run could not be read (${r.status}).`;
    $('headline').textContent = r.status === 404 ? 'No such training' : r.status === 409 ? 'This training folder is damaged' : 'This training could not be shown';
    $('sub').textContent = r.body?.code ? `${r.body.code}: ${why}` : why;
    $('sub').dataset.error = String(r.status);
    mountProvenance($('prov'), { notShown: `the training: ${why}` });
  } else {
    render(r.body);
  }
  $('cp').setAttribute('aria-busy', 'false');
  S.ready = window.__trainingRun.ready = true;
}
main().catch((e) => {
  $('headline').textContent = 'This training could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__trainingRun.ready = true;
});
