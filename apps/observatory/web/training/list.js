// The trainings (RFC-0057 step 3): what `outpost-runner model import --bundle` stored under the data folder's training folder, newest import first, as picture tiles or a list.
// It only shows what GET .../training answers. window.__training is the tests' handle: {ready, state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { empty, filterChip, stateMark, viewSwitch } from '../../lib/parts/parts.js';
import { API, $, day, el, face, json, mountPage, nameOf, num, plain, points, short, stateOf } from './common.js';

const S = { rows: [], q: new URLSearchParams(location.search).get('q') ?? '', robot: new URLSearchParams(location.search).get('robot') ?? '', ready: false };
window.__training = { ready: false, state: () => ({ rows: S.rows.map((r) => r.job_id) }) };

const NS = 'http://www.w3.org/2000/svg';
const href = (id) => `../../training/${encodeURIComponent(id)}`;

// the run's reward as a small line over its picture: a shape to tell runs apart, its numbers are on the run's page
function spark(p) {
  const c = points(p?.points);
  if (!c || c.length < 2) return null;
  const xs = c.map((q) => q[0]), ys = c.map((q) => q[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const svg = document.createElementNS(NS, 'svg'), line = document.createElementNS(NS, 'polyline');
  svg.setAttribute('viewBox', '-2 -2 104 34'); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('class', 'tr-spark'); svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `${plain(p.name).words}: from ${num(c[0][1])} to ${num(c.at(-1)[1])}`);
  line.setAttribute('points', c.map(([x, y]) => `${(100 * (x - x0) / (x1 - x0 || 1)).toFixed(1)},${(y1 > y0 ? 30 - 30 * (y - y0) / (y1 - y0) : 15).toFixed(1)}`).join(' '));
  svg.append(line);
  return svg;
}

const flag = (status, word, key) => { const m = stateMark({ status, word }); m.dataset.flag = key; return m; };

function entry(r, as) {
  const a = el('a', `rl-item rl-item--${as}`); a.href = href(r.job_id); a.dataset.id = r.job_id; a.dataset.rlKind = 'robot'; a.title = `Job ${r.job_id}`;
  const pic = face(r.damaged ? null : r.robot, 'rl-pic'); pic.dataset.ground = pic.firstChild ? 'dark' : 'none'; pic.dataset.rlKind = 'robot';
  const text = el('span', 'rl-text'), end = el('span', 'rl-end tr-end');
  const flags = [];
  let state;
  if (r.damaged) {
    a.dataset.damaged = 'true';
    state = stateMark({ status: 'error', word: 'Damaged' });
    text.append(el('b', null, `Training ${short(r.job_id, 8)}`), el('span', 'rl-line', `${r.code}: ${r.why}`));
  } else {
    state = stateMark(stateOf(r.state));
    if (r.late) flags.push(flag('warn', 'Late', 'late'));
    if (r.model_stored === false) flags.push(flag('error', 'Model not stored', 'model-not-stored'));
    text.append(el('b', null, nameOf(r.robot, r.layer)), el('span', 'rl-line', day(r.imported_at)), el('span', 'rl-line', `On ${r.trainer.name}${r.owner ? `, by ${r.owner}` : ''}`));
  }
  state.classList.add('tr-state');
  if (as === 'tile') {
    const line = spark(r.preview);
    pic.append(state, ...(line ? [line] : []));
    if (flags.length) { const f = el('span', 'tr-flags'); f.append(...flags); text.append(f); }
    a.append(pic, text);
  } else {
    end.append(state, ...flags);
    a.append(pic, text, el('span', 'rl-fact cp-m', r.damaged ? '' : short(r.model_sha256, 8)), end);
  }
  const li = el('div'); li.setAttribute('role', 'listitem'); li.append(a);
  return li;
}

const search = el('input', 'ui-input'); search.type = 'search'; search.id = 'q'; search.placeholder = 'Search trainings'; search.setAttribute('aria-label', 'Search trainings'); search.value = S.q;
const chips = el('span', 'rl-filters'); chips.setAttribute('role', 'group'); chips.setAttribute('aria-label', 'Robot'); chips.id = 'f-robot';
const view = viewSwitch({ page: 'observatory/training', onChange: () => renderList() });
const right = el('span', 'rl-right'); right.append(view.el);
const change = (what) => {
  Object.assign(S, what);
  const q = new URLSearchParams([['q', S.q], ['robot', S.robot]].filter(([, v]) => v));
  history.replaceState(null, '', location.pathname + (q.size ? '?' + q : ''));
  renderList();
};
search.addEventListener('input', () => change({ q: search.value }));

const words = (r) => [r.job_id, r.damaged ? 'damaged' : nameOf(r.robot, r.layer), r.robot, r.trainer?.name, r.owner, r.model_sha256, r.damaged ? '' : stateOf(r.state).word].filter(Boolean).join(' ').toLowerCase();
const fits = (r) => S.q.toLowerCase().split(/\s+/).every((w) => words(r).includes(w));

function renderList() {
  const found = S.rows.filter(fits), robots = [...new Set(S.rows.map((r) => r.robot).filter(Boolean))].sort();
  if (S.robot && !robots.includes(S.robot)) S.robot = '';
  const at = document.activeElement?.dataset?.focus;
  chips.hidden = robots.length < 2;
  chips.replaceChildren(...['', ...robots].map((k) => { const b = filterChip({ word: k ? nameOf(k, null).split(':')[0] : 'Everything', n: k ? found.filter((r) => r.robot === k).length : null, on: S.robot === k, key: `robot-${k}` }); b.addEventListener('click', () => change({ robot: k })); return b; }));
  if (at) chips.querySelector(`[data-focus="${CSS.escape(at)}"]`)?.focus();
  const shown = found.filter((r) => !S.robot || r.robot === S.robot), host = $('list');
  if (!shown.length && S.rows.length) {
    const clear = el('button', 'ui-btn', 'Show everything'); clear.type = 'button';
    clear.addEventListener('click', () => { search.value = ''; change({ q: '', robot: '' }); });
    return host.replaceChildren(empty('Nothing matches', null, clear));
  }
  const box = el('div', view.view === 'list' ? 'rl-list' : 'rl-grid'); box.setAttribute('role', 'list');
  box.append(...shown.map((r) => entry(r, view.view === 'list' ? 'row' : 'tile')));
  host.replaceChildren(...(S.rows.length ? [box] : []));
}

function finish() { $('cp').setAttribute('aria-busy', 'false'); S.ready = window.__training.ready = true; }

mountPage([], () => [
  ...S.rows.map((r) => ({ id: `open.${r.job_id}`, title: `Open ${r.damaged ? 'the damaged training' : nameOf(r.robot, r.layer)}${r.damaged ? '' : `, ${day(r.imported_at)}`}`, section: 'Trainings', keywords: [r.job_id], run: () => { location.href = new URL(href(r.job_id), document.baseURI).href; } })),
  { id: 'search', title: 'Search the trainings', section: 'Page', keywords: ['find', 'filter'], run: () => search.focus() },
]);

async function main() {
  const r = await json(`${API}training`);
  if (r.status !== 200 || !r.body) {
    const why = r.body?.error || `The trainings could not be read (${r.status}).`;
    $('headline').textContent = 'No trainings to show';
    $('sub').textContent = why;
    mountProvenance($('prov'), { notShown: `the trainings: ${why}` });
    return finish();
  }
  S.rows = r.body.training;
  const n = S.rows.length, bad = S.rows.filter((x) => x.damaged).length;
  $('headline').textContent = n ? `${n} ${n === 1 ? 'training' : 'trainings'}` : 'No trainings yet';
  $('sub').textContent = n ? '' : 'A training shows here once its result is brought back to the lab.';
  $('sub').hidden = !!n;
  if (n) $('tools').append(search, chips, right);
  $('tools').hidden = !n;
  renderList();
  mountProvenance($('prov'), {
    real: `${n - bad} ${n - bad === 1 ? 'result' : 'results'} brought back by trainers, read only`,
    notShown: `whether a model drives better: its test rooms say that${bad ? `; ${bad} damaged ${bad === 1 ? 'folder' : 'folders'}, listed with why` : ''}`,
  });
  finish();
}
main().catch((e) => { $('headline').textContent = 'The trainings could not be shown'; $('sub').hidden = false; $('sub').textContent = String(e.message || e); finish(); });
