// Compare drives (RFC-0067): /drives lists the sets of played drives; ?set=&drive= shows one recorded drive as two versions of the position code believed it; ?a=&b= two drives, each run's
// truth and belief as its debrief has them. One time bar moves everything. window.__drives is the tests' handle: {ready, at(share), state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { floorPlan, roomAt } from '../../lib/parts/plan.js';
import { empty } from '../../lib/parts/parts.js';
import { API, $, day, el, json, mountPage, nameOf } from '../training/common.js';

const q = new URLSearchParams(location.search), setId = q.get('set'), runs = [q.get('a'), q.get('b')];
const NS = 'http://www.w3.org/2000/svg';
const s = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
const S = { kind: runs[0] && runs[1] ? 'two' : setId ? 'set' : 'list', share: 1, end: 0, maps: [], err: null, timer: null, redraw: () => {} };
window.__drives = { ready: false, at: (v) => { S.share = v; show(); }, state: () => ({ kind: S.kind, t: S.share * S.end, drive: S.drive ?? null }) };

const cm = (m) => `${Math.round(100 * m)} cm`;
const WORD = { better: 'better', worse: 'worse', same: 'about the same' };
const path = (key) => key.split('/').map(encodeURIComponent).join('/');
const runHref = (key) => `../three/#${new URLSearchParams({ scene: key.split('/')[1], run: key, frame: 'world' })}`;
const link = (cls, href, text) => { const a = el('a', cls, text); a.href = href; return a; };
const upTo = (pts, t) => { let lo = 0, hi = pts.length; while (lo < hi) { const m = (lo + hi) >> 1; if (pts[m][0] <= t) lo = m + 1; else hi = m; } return Math.max(lo, 1); };

const layouts = {};
async function layoutOf(id) {
  if (!(id in layouts)) {
    const index = await json(`${API}scenes`), known = (index.body?.scenes ?? []).find((x) => x.id === id);
    const got = known && known.kind !== 'no layout' ? await json(`${API}scenes/${encodeURIComponent(id)}`) : null;
    layouts[id] = got?.status === 200 ? got.body : null;
  }
  return layouts[id];
}
const cap = (w) => w.replace(/^./, (c) => c.toUpperCase());
function wayOf(layout, from, to) {
  const a = roomAt(layout, from), b = roomAt(layout, to);
  return !a || !b ? null : a === b ? `In the ${a}` : `${cap(a)} to ${b}`;
}

// a map with its lines: each drawn faint for the whole drive and full up to the moment, with a mark where it is then
function mapOf(layout, lines, label, height) {
  const box = el('div', 'dr-map'), m = { box, lines };
  m.draw = () => {
    const w = box.clientWidth || 600, all = lines.flatMap((l) => l.points), h = Math.min(height, Math.max(240, w * .75));
    const xs = all.map((p) => p[1]), ys = all.map((p) => p[2]);
    const scene = layout ?? { bounds: [Math.min(...xs) - .5, Math.max(...xs) + .5, Math.min(...ys) - .5, Math.max(...ys) + .5] };
    const svg = floorPlan(scene, { names: w >= 420, width: w, height: h, pad: 14, label });
    if (!svg) return;
    for (const l of lines) {
      const line = (n) => l.points.slice(0, n).map((p) => svg.place([p[1], p[2]]).map((v) => v.toFixed(1)).join(',')).join(' ');
      l.text = line; l.place = svg.place;
      svg.append(s('polyline', { class: 'dr-line', 'data-what': l.what, 'data-ahead': '', points: line(l.points.length) }));
      l.done = s('polyline', { class: 'dr-line', 'data-what': l.what }); svg.append(l.done);
    }
    for (const l of lines) { l.mark = s('path', { class: 'dr-at', 'data-what': l.what, d: l.points[0].length > 3 ? 'M12 0L-7 7L-7-7Z' : 'M7 0A7 7 0 1 1-7 0A7 7 0 1 1 7 0Z' }); svg.append(l.mark); }
    box.replaceChildren(svg);
  };
  m.at = (t) => { for (const l of lines) {
    if (!l.done) continue;
    const n = upTo(l.points, t), p = l.points[n - 1], [x, y] = l.place([p[1], p[2]]);
    l.done.setAttribute('points', l.text(n));
    l.mark.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${(-(p.length > 3 ? p[3] : 0) * 180 / Math.PI).toFixed(1)})`);
  } };
  S.maps.push(m);
  return box;
}

function errorChart(sides, end) {
  const box = el('div', 'dr-err'), H = 180, L = 54, B = 26;
  let now, X;
  const top = Math.max(.1, ...sides.flatMap(({ points }) => points.map((p) => p[4] ?? 0)));
  const step = [.05, .1, .2, .5, 1, 2, 5].find((v) => top / v <= 4) ?? 10;
  const draw = () => {
    const w = box.clientWidth || 600; X = (t) => L + t / end * (w - L - 10); const Y = (v) => H - B - v / top * (H - B - 12);
    const svg = s('svg', { viewBox: `0 0 ${w} ${H}`, role: 'img', 'aria-label': `How far the believed position was from the true one over the drive: ${sides.map((d) => `${d.name}, at its worst ${cm(d.error_m.worst)}`).join('; ')}` });
    for (let v = 0; v <= top + 1e-9; v += step) { const t = s('text', { x: L - 8, y: Y(v) + 4, 'text-anchor': 'end' }); t.textContent = cm(v); svg.append(s('line', { class: 'dr-axis', x1: L, x2: w - 10, y1: Y(v), y2: Y(v) }), t); }
    const every = [5, 10, 20, 30, 60, 120, 300].find((v) => end / v <= w / 70) ?? 600;
    for (let t = 0; t <= end; t += every) { const e = s('text', { x: X(t), y: H - 8, 'text-anchor': 'middle' }); e.textContent = `${t} s`; svg.append(e); }
    for (const d of sides) svg.append(s('polyline', { class: 'dr-line', 'data-what': d.what, points: d.points.filter((p) => p[4] != null).map((p) => `${X(p[0]).toFixed(1)},${Y(p[4]).toFixed(1)}`).join(' ') }));
    now = s('line', { class: 'dr-now', y1: 6, y2: H - B }); svg.append(now);
    box.replaceChildren(svg);
  };
  S.err = { draw, at: (t) => { const x = X(t).toFixed(1); now.setAttribute('x1', x); now.setAttribute('x2', x); } };
  return box;
}

function key(entries) {
  const k = el('div', 'dr-key');
  for (const [what, word] of entries) { const one = el('span'), i = s('svg', { 'aria-hidden': 'true' }); i.append(s('path', { d: 'M0 4H26', class: 'dr-line', 'data-what': what })); one.append(i, document.createTextNode(word)); k.append(one); }
  return k;
}

function timeBar(label) {
  const box = el('div', 'dr-time'), play = el('button', 'ui-btn', 'Play'), bar = el('input'), out = el('output');
  play.type = 'button'; play.id = 'play'; bar.type = 'range'; bar.min = 0; bar.max = 1000; bar.id = 'time'; bar.setAttribute('aria-label', label); out.id = 'now';
  const stop = () => { cancelAnimationFrame(S.timer); S.timer = null; play.textContent = 'Play'; };
  bar.oninput = () => { stop(); S.share = bar.value / 1000; show(); };
  play.onclick = () => {
    if (S.timer) return stop();
    if (S.share >= 1) S.share = 0;
    play.textContent = 'Pause';
    let last = performance.now();
    const go = (n) => { S.share = Math.min(1, S.share + (n - last) / 1000 * 4 / S.end); last = n; show(); if (S.share >= 1) stop(); else S.timer = requestAnimationFrame(go); };      // four times as fast as the drive
    S.timer = requestAnimationFrame(go);
  };
  box.append(play, bar, out);
  return box;
}

function show() {
  const t = S.share * S.end;
  for (const m of S.maps) m.at(t);
  S.err?.at(t);
  if ($('time')) { $('time').value = Math.round(1000 * S.share); $('time').setAttribute('aria-valuetext', `${t.toFixed(1)} seconds`); $('now').textContent = `${t.toFixed(1)} s`; }
  S.redraw(t);
}
function draw() { for (const m of S.maps) m.draw(); S.err?.draw(); show(); }

function say(headline, sub = '', ...body) { $('headline').textContent = headline; $('sub').textContent = sub; $('body').replaceChildren(...body); }
function wrong(what, answer) { say(`${what} could not be read`, answer.body?.error ?? `The Observatory answered ${answer.status}.`); }

async function list() {
  const got = await json(`${API}playbacks`);
  if (got.status !== 200) return wrong('The list', got);
  const { sets } = got.body;
  mountProvenance($('prov'), { real: 'the sets of played drives in the data folder', notShown: 'how a robot would have driven with another version: only a new drive can say that' });
  if (!sets.length) {
    const how = el('p', 'dr-note', 'Play recorded drives with both versions of the code and keep the answers: '); how.append(el('code', null, 'outpost-runner playback RUN --position --robot ROBOT --set NAME --as old'), document.createTextNode(', then the same with --as new in the other checkout.'));
    return say('No drives to compare yet', 'Two drives can always be compared from an evaluation: open a pair there.', empty({ title: 'No set of played drives' }), how);
  }
  const ul = el('ul', 'dr-set');
  for (const d of sets) { const li = el('li'), a = link(null, `../../drives?${new URLSearchParams({ set: d.id })}`, null); a.append(el('span', null, d.id.replaceAll(/[-_]/g, ' ').replace(/^./, (c) => c.toUpperCase())), el('span', 'dr-word', `${d.drives} ${d.drives === 1 ? 'drive' : 'drives'}, ${day(new Date(d.made_ns / 1e6).toISOString())}`)); li.append(a); ul.append(li); }
  say(`${sets.length} ${sets.length === 1 ? 'set' : 'sets'} of drives`, 'Each drive was made once. Its recording was then given to two versions of the position code.', ul);
}

const HEAD = { better: 'The new version knew better where it was', worse: 'The new version knew less well where it was', same: 'No clear difference on this drive' };
async function oneSet() {
  const got = await json(`${API}playbacks/${encodeURIComponent(setId)}`);
  if (got.status !== 200) return wrong('This set', got);
  const set = got.body, first = set.drives.find((d) => d.id === q.get('drive')) ?? set.drives[0];
  if (!first) return say('No drive here was played by both versions', [...set.unreadable, set.one_sided.length ? `${set.one_sided.length} with one version only.` : ''].join(' '));
  for (const d of set.drives) { const l = await layoutOf(d.run.split('/')[1]); d.name = wayOf(l, d.from, d.to) ?? d.run.split('/')[2]; }
  const c = set.counts, n = set.drives.length;
  const left = el('div'), side = el('aside'), nums = el('div'), ul = el('ul', 'dr-set'), open = el('p');
  const total = el('p', 'dr-note', [['better', c.better], ['about the same', c.same], ['worse', c.worse]].filter(([, k]) => k).map(([w, k]) => `${k} ${w}`).join(', ') + ` of ${n}, by the usual distance in whole centimetres.`);
  side.append(el('h2', null, 'This drive'), nums, el('h2', null, 'The whole set'), total, ul);
  for (const d of set.drives) {
    const li = el('li'), a = link(null, `../../drives?${new URLSearchParams({ set: setId, drive: d.id })}`, null), w = el('span', 'dr-word', WORD[d.word]);
    w.dataset.word = d.word; a.dataset.id = d.id; a.title = d.run; a.append(el('span', null, d.name), w);
    a.onclick = (e) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return; e.preventDefault(); history.replaceState(null, '', a.href); drive(d); };
    li.append(a); ul.append(li);
  }
  const missed = [...set.unreadable, ...(set.one_sided.length ? [`${set.one_sided.length} ${set.one_sided.length === 1 ? 'drive has' : 'drives have'} one version only and ${set.one_sided.length === 1 ? 'is' : 'are'} left out.`] : [])];
  if (missed.length) side.append(el('p', 'dr-note', missed.join(' ')));
  side.append(open);
  const grid = el('div', 'dr-grid'); grid.append(left, side);
  say('', '', grid);
  let asked = 0;
  async function drive(d) {
    const mine = ++asked, r = await json(`${API}playbacks/${encodeURIComponent(setId)}/${encodeURIComponent(d.id)}`), layout = await layoutOf(d.run.split('/')[1]);
    if (mine !== asked) return;       // another drive was picked while this one was read
    for (const a of ul.querySelectorAll('a')) a.toggleAttribute('aria-current', a.dataset.id === d.id);
    if (r.status !== 200) return wrong('This drive', r);
    const b = r.body;
    S.drive = d.id; S.maps = []; S.err = null; S.share = 1;
    S.end = Math.max(b.truth.at(-1)[0], b.old.points.at(-1)[0], b.new.points.at(-1)[0]);
    $('headline').textContent = HEAD[d.word];
    $('sub').textContent = `${d.name}. The robot drove once. Its recording was then given to both versions of the position code, without driving again.`;
    left.replaceChildren(
      mapOf(layout, [{ what: 'truth', points: b.truth }, { what: 'old', points: b.old.points }, { what: 'new', points: b.new.points }], `${d.name} on the floor plan: the true path, and where each version believed the robot was`, 480),
      key([['truth', 'Where it really was'], ['old', 'Old version believed'], ['new', 'New version believed']]), timeBar('Time in the drive'), el('h2', null, 'How far off, over the drive'),
      errorChart([{ what: 'old', name: 'the old version', ...b.old }, { what: 'new', name: 'the new version', ...b.new }], S.end));
    const t = el('table', 'dr-nums'), row = (h, ...v) => { const tr = el('tr'); v.forEach((x, i) => tr.append(el(h || i === 0 ? 'th' : 'td', null, x))); return tr; }, th = el('thead'), tb = el('tbody');
    th.append(row(true, 'How far off', 'Old', 'New')); tb.append(row(false, 'Usually', cm(b.old.error_m.median), cm(b.new.error_m.median)), row(false, 'At its worst', cm(b.old.error_m.worst), cm(b.new.error_m.worst))); t.append(th, tb);
    nums.replaceChildren(t);
    const known = await json(`${API}runs/${path(b.run)}`);
    if (mine !== asked) return;
    open.replaceChildren(known.status === 200 ? link('dr-open', runHref(b.run), 'Open this drive in Run') : el('span', 'dr-note', 'The drive itself is not in this Observatory.'));
    mountProvenance($('prov'), { real: 'the drive and its true path', derived: `both believed paths, played from the recording (old: code ${b.old.code}, new: code ${b.new.code})${layout ? '' : '; no floor plan of this place is known'}`,
      notShown: 'how the robot would have driven with the new version, or whether it would have arrived: only a new drive can say that' });
    draw();
  }
  await drive(first);
}

async function two() {
  const got = await Promise.all(runs.map((k) => json(`${API}runs/${path(k)}/debrief`)));
  const sides = [];
  for (const [i, r] of got.entries()) {
    const t = r.body?.track?.points, b = r.body?.belief_track?.points;
    if (r.status !== 200 || !(t ?? b)?.length) return wrong(`Drive ${i + 1}`, r.status === 200 ? { body: { error: r.body?.why ?? 'It has no path to draw.' } } : r);
    const t0 = Math.min(t?.[0]?.[0] ?? Infinity, b?.[0]?.[0] ?? Infinity), shift = (p) => p?.map(([at, x, y]) => [at - t0, x, y]);
    const lines = [{ what: 'truth', points: shift(t) }, { what: 'belief', points: shift(b) }].filter((l) => l.points?.length);
    sides.push({ key: runs[i], lines, end: Math.max(...lines.map((l) => l.points.at(-1)[0])), layout: await layoutOf(runs[i].split('/')[1]), words: r.body.headline?.words ?? '' });
  }
  const gap = Math.round(sides[1].end - sides[0].end), grid = el('div', 'dr-two');
  S.end = Math.max(...sides.map((d) => d.end));
  sides.forEach((d, i) => {
    const box = el('section'), way = wayOf(d.layout, d.lines[0].points[0].slice(1), d.lines[0].points.at(-1).slice(1));
    d.cap = el('p', 'dr-cap');
    box.append(el('h2', null, `Drive ${i + 1}${way ? `: ${way}` : ''}`), mapOf(d.layout, d.lines, `Drive ${i + 1} on the floor plan`, 420), d.cap, el('p', 'dr-note', d.words), link('dr-open', `../../debrief/${path(d.key)}`, `Open drive ${i + 1} in Debrief`));
    grid.append(box);
  });
  S.redraw = (t) => sides.forEach((d) => { d.cap.textContent = t >= d.end ? `Ended after ${d.end.toFixed(1)} s` : `${t.toFixed(1)} s of ${d.end.toFixed(1)} s`; });
  const real = sides.every((d) => d.lines.some((l) => l.what === 'truth'));
  say(gap ? `Drive 2 took ${Math.abs(gap)} ${Math.abs(gap) === 1 ? 'second' : 'seconds'} ${gap > 0 ? 'longer' : 'less'}` : 'Both drives took the same time', 'Two separate drives, lined up at their start and moved by one time bar.', grid,
    key([...(sides.some((d) => d.lines[0].what === 'truth') ? [['truth', 'Where it really was']] : []), ['belief', 'Where it believed it was']]), timeBar('Time in both drives'));
  mountProvenance($('prov'), { real: `both drives as recorded, ${sides.map((d) => `${nameOf(d.key.split('/')[0], null)} ${d.key.split('/')[2]}`).join(' and ')}`, derived: 'the paths thinned for drawing', notShown: real ? 'why they differ: each drive\'s debrief says what happened in it' : 'the true path of a drive that has none (a real robot)' });
  draw();
}

mountPage([{ label: 'Compare drives', ...(S.kind === 'list' ? {} : { href: '../../drives' }) }, ...(S.kind === 'set' ? [{ label: setId }] : S.kind === 'two' ? [{ label: 'Two drives' }] : [])], () => [], 'Evaluations');
let wait;
addEventListener('resize', () => { clearTimeout(wait); wait = setTimeout(() => { if (S.maps.length) draw(); }, 100); });
try { await { list, set: oneSet, two }[S.kind](); } catch (e) { say('This page could not be drawn', String(e.message ?? e)); console.error(e); }
$('cp').setAttribute('aria-busy', 'false');
window.__drives.ready = true;
