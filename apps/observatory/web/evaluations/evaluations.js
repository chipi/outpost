// The evaluations page (RFC-0051 section 3.6): the runner's evaluations under the data folder, newest first, as picture tiles or a list, and two to pick for a comparison. It only shows
// what GET .../evaluations answers. The earlier of the two picked is A, the before; Swap turns them. window.__evaluations is the tests' handle: {ready, pick(id), state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { empty, filterChip, fold, stateMark, viewSwitch } from '../../lib/parts/parts.js';
import { API, $, day, el, face, json, mountPage, nameOf, short } from '../training/common.js';

const at = new URLSearchParams(location.search);
const S = { list: [], picked: [], swap: false, ready: false, q: at.get('q') ?? '', robot: at.get('robot') ?? '' };
window.__evaluations = { ready: false, pick: (id) => pick(id), state: () => ({ picked: S.picked, ordered: ordered(), swap: S.swap, rows: S.list.map((e) => e.id) }) };

const mono = (v) => el('span', 'cp-m', String(v));
const ds = (e) => `${e.dataset.name} rev ${e.dataset.rev}`;
const robotWord = (r) => nameOf(r, null).split(':')[0];
const title = (e) => String(e.label || e.dataset.name || e.id).replaceAll(/[-_]/g, ' ').replace(/^./, (c) => c.toUpperCase());
const unjudged = (e) => e.counts.no_verdict + e.counts.missing;
const passed = (e) => `${e.counts.pass} of ${e.runs} passed`;

// A is the earlier evaluation, B the later (the after), unless swapped
function ordered() {
  const two = S.picked.map((id) => S.list.find((e) => e.id === id)).filter(Boolean);
  if (two.length < 2) return [];
  two.sort((x, y) => (x.started || '').localeCompare(y.started || '') || x.id.localeCompare(y.id));
  return (S.swap ? two.reverse() : two).map((e) => e.id);
}

function pick(id) {
  if (!S.list.some((e) => e.id === id)) return false;
  const i = S.picked.indexOf(id);
  if (i >= 0) S.picked.splice(i, 1);
  else { S.picked.push(id); if (S.picked.length > 2) S.picked.shift(); }
  S.swap = false;
  draw();
  return true;
}

// one dot a try, the tries of a test together: filled when it passed, a ring when it did not, faint when it was not judged
const FORM = { pass: ['passed', 'all'], fail: ['did not pass', 'none'], refused: ['was refused', 'none'] };
function dots(e) {
  const box = el('span', 'ev-dots');
  for (const p of e.played) {
    const g = el('span'); g.title = `${p.item}: ${p.verdicts.filter((v) => v === 'pass').length} of ${p.verdicts.length} passed`;
    for (const v of p.verdicts) { const d = el('i'); d.dataset.form = (FORM[v] ?? [null, 'unjudged'])[1]; g.append(d); }
    box.append(g);
  }
  if (e.runs > 60) box.dataset.many = '';
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', `${e.runs} tries of ${e.items} ${e.items === 1 ? 'test' : 'tests'}: ${passed(e)}`);
  return box;
}

// every robot that played, side by side
function cast(e) {
  const pic = el('span', 'rl-pic'); pic.dataset.ground = 'dark'; pic.dataset.rlKind = 'robot';
  for (const r of e.robots.slice(0, 3)) pic.append(face(r, 'ev-face'));
  pic.dataset.n = String(Math.min(e.robots.length, 3));
  return pic;
}

function entry(e, as) {
  const a = el('label', `rl-item rl-item--${as} ev-item`); a.dataset.id = e.id; a.dataset.rlKind = 'robot'; a.title = e.id;
  const pic = cast(e);
  const box = el('input', 'cp-pick'); box.type = 'checkbox'; box.setAttribute('aria-label', `Pick ${title(e)}, ${day(e.started)}`); box.onchange = () => pick(e.id);
  const text = el('span', 'rl-text');
  text.append(el('b', null, title(e)), el('span', 'rl-line', [passed(e), e.counts.refused ? `${e.counts.refused} refused` : '', unjudged(e) ? `${unjudged(e)} not judged` : ''].filter(Boolean).join(', ')), el('span', 'rl-line', day(e.started)));
  if (e.state && e.state !== 'complete') text.append(stateMark({ status: 'warn', word: e.state.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase()) }));
  if (as === 'tile') { pic.append(box, dots(e)); a.append(pic, text); } else a.append(box, pic, text, dots(e), el('span', 'rl-fact cp-m', short(e.arm.commit, 8)));
  const li = el('div'); li.setAttribute('role', 'listitem'); li.append(a);
  return li;
}

const search = el('input', 'ui-input'); search.type = 'search'; search.id = 'q'; search.placeholder = 'Search evaluations'; search.setAttribute('aria-label', 'Search evaluations'); search.value = S.q;
const chips = el('span', 'rl-filters'); chips.setAttribute('role', 'group'); chips.setAttribute('aria-label', 'Robot'); chips.id = 'f-robot';
const view = viewSwitch({ page: 'observatory/evaluations', onChange: () => renderList() });
const right = el('span', 'rl-right'); right.append(view.el);
const change = (what) => {
  Object.assign(S, what);
  const q = new URLSearchParams([['q', S.q], ['robot', S.robot]].filter(([, v]) => v));
  history.replaceState(null, '', location.pathname + (q.size ? '?' + q : ''));
  renderList();
};
search.addEventListener('input', () => change({ q: search.value }));
const words = (e) => [e.id, title(e), ds(e), e.arm.commit, e.arm.branch, e.state, ...e.robots, ...e.robots.map(robotWord)].filter(Boolean).join(' ').toLowerCase();

function renderList() {
  const found = S.list.filter((e) => S.q.toLowerCase().split(/\s+/).every((w) => words(e).includes(w))), robots = [...new Set(S.list.flatMap((e) => e.robots))].sort();
  if (S.robot && !robots.includes(S.robot)) S.robot = '';
  const focus = document.activeElement?.dataset?.focus;
  chips.hidden = robots.length < 2;
  chips.replaceChildren(...['', ...robots].map((k) => {
    const b = filterChip({ word: k ? robotWord(k) : 'Everything', n: k ? found.filter((e) => e.robots.includes(k)).length : null, on: S.robot === k, key: `robot-${k}` });
    b.addEventListener('click', () => change({ robot: k }));
    return b;
  }));
  if (focus) chips.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus();
  const shown = found.filter((e) => !S.robot || e.robots.includes(S.robot));
  if (!shown.length && S.list.length) {
    const clear = el('button', 'ui-btn', 'Show everything'); clear.type = 'button';
    clear.addEventListener('click', () => { search.value = ''; change({ q: '', robot: '' }); });
    return $('list').replaceChildren(empty('Nothing matches', null, clear));
  }
  const list = view.view === 'list', box = el('div', list ? 'rl-list' : 'rl-grid'); box.setAttribute('role', 'list');
  box.append(...shown.map((e) => entry(e, list ? 'row' : 'tile')));
  $('list').replaceChildren(...(S.list.length ? [box] : []));
  mark();
}

function mark() {
  for (const a of document.querySelectorAll('.ev-item')) { const on = S.picked.includes(a.dataset.id); a.dataset.picked = String(on); a.querySelector('input').checked = on; }
}

function draw() {
  mark();
  const go = $('go'), [a, b] = ordered(), find = (id) => S.list.find((e) => e.id === id);
  const link = el('a', 'ui-btn ui-btn--primary', 'Compare'); link.id = 'compareGo';
  if (!a) {
    link.setAttribute('aria-disabled', 'true'); link.setAttribute('role', 'link');
    const one = S.picked[0] && find(S.picked[0]);
    return go.replaceChildren(link, el('p', null, one ? `${title(one)}, ${day(one.started)}. Pick one more.` : 'Pick two to compare.'));
  }
  const A = find(a), B = find(b);
  link.href = `../../compare/${encodeURIComponent(a)}/${encodeURIComponent(b)}`;
  const swap = el('button', 'ui-btn', 'Swap'); swap.type = 'button'; swap.id = 'swapBtn'; swap.title = 'Swap before and after';
  swap.onclick = () => { S.swap = !S.swap; draw(); };
  const said = el('p'); said.append('Before: ', el('b', null, `${title(A)}, ${day(A.started)}`), '. After: ', el('b', null, `${title(B)}, ${day(B.started)}`), '.');
  go.replaceChildren(link, swap, said);
  if (ds(A) !== ds(B) || A.dataset.sha256 !== B.dataset.sha256) go.append(el('p', 'cp-note', `Different datasets (${ds(A)}, ${ds(B)}): compared on the tests they share.`));
}

// every number of every evaluation, as its record has it
function numbers() {
  const t = el('table', 'cp-table'), row = (tag, cells) => { const tr = el('tr'); cells.forEach(([v, cls]) => { const c = el(tag, cls); c.append(v); tr.append(c); }); return tr; };
  const head = el('thead'), body = el('tbody');
  head.append(row('th', [['Evaluation'], ['Dataset'], ['Version'], ['Started'], ['State'], ['Tests', 'n'], ['Runs', 'n'], ['Passed', 'n'], ['Failed', 'n'], ['Refused', 'n'], ['Not judged', 'n'], ['Load', 'n']]));
  for (const e of S.list) {
    const v = el('span'); v.append(mono(short(e.arm.commit, 8))); if (e.arm.dirty) v.append(el('span', 'cp-why', `${e.arm.changed_count ?? '?'} files changed since`));
    const tr = row('td', [[mono(e.id)], [ds(e)], [v], [mono(day(e.started))], [e.state || '—'], [mono(e.items), 'n'], [mono(e.runs), 'n'], [mono(e.counts.pass), 'n'], [mono(e.counts.fail), 'n'], [mono(e.counts.refused), 'n'], [mono(unjudged(e)), 'n'], [mono(e.load.start ?? '—'), 'n']]);
    tr.dataset.id = e.id; body.append(tr);
  }
  t.append(head, body);
  const box = el('div', 'cp-scroll'); box.append(t);
  return box;
}

function finish() { $('cp').setAttribute('aria-busy', 'false'); S.ready = window.__evaluations.ready = true; }

mountPage([], () => [
  ...S.list.map((e) => ({ id: `pick.${e.id}`, title: `${S.picked.includes(e.id) ? 'Unpick' : 'Pick'} ${title(e)}, ${day(e.started)}`, section: 'Evaluations', keywords: [e.id], run: () => pick(e.id) })),
  ...(ordered().length ? [{ id: 'compare', title: 'Compare the two picked', section: 'Page', run: () => $('compareGo').click() }] : []),
  { id: 'drives', title: 'Compare single drives', section: 'Page', run: () => $('drivesLink').click() },
  { id: 'search', title: 'Search the evaluations', section: 'Page', keywords: ['find', 'filter'], run: () => search.focus() },
], 'Evaluations');

async function main() {
  const r = await json(`${API}evaluations`);
  if (r.status !== 200 || !r.body) {
    const why = r.body?.error || `The evaluations could not be read (${r.status}).`;
    $('headline').textContent = 'No evaluations to show';
    $('sub').textContent = why;
    mountProvenance($('prov'), { notShown: `the evaluations: ${why}` });
    return finish();
  }
  S.list = r.body.evaluations;
  const n = S.list.length, bad = r.body.unreadable || [];
  $('headline').textContent = n ? `${n} ${n === 1 ? 'evaluation' : 'evaluations'}` : 'No evaluations yet';
  $('sub').textContent = n ? '' : 'An evaluation shows here once a robot has played a set of tests.';
  $('sub').hidden = !!n;
  if (n) $('tools').append(search, chips, right);
  $('tools').hidden = $('go').hidden = !n;
  renderList();
  draw();
  if (n) $('folds').append(fold('Every number', `${n} ${n === 1 ? 'record' : 'records'}`, numbers(), { id: 'numbers' }));
  if (bad.length) {
    const ul = el('ul', 'cp-ex'); ul.id = 'bad';
    for (const u of bad) { const li = el('li'); li.append(mono(u.id), ` ${u.why}`); ul.append(li); }
    $('folds').append(fold('Folders that could not be read', String(bad.length), ul, { id: 'badsec' }));
  }
  mountProvenance($('prov'), { real: `${n} evaluation ${n === 1 ? 'record' : 'records'}, read only`, derived: 'the counts and the dots, from each try\'s verdict', notShown: `the runs behind them: a comparison reads those${bad.length ? `; ${bad.length} unreadable ${bad.length === 1 ? 'folder' : 'folders'}, listed with why` : ''}` });
  finish();
}
main().catch((e) => { $('headline').textContent = 'The evaluations could not be shown'; $('sub').hidden = false; $('sub').textContent = String(e.message || e); finish(); });
