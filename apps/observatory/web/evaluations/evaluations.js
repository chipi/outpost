// The evaluations page (RFC-0051 section 3.6): the runner's evaluations under the data folder, newest first, and two to pick for a comparison. It only shows what
// GET .../evaluations answers. The earlier of the two picked is A, the before; Swap turns them. window.__evaluations is the tests' handle: {ready, pick(id), state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { API, $, el, json, mountPage, short, when } from '../compare/common.js';

const S = { list: [], picked: [], swap: false, ready: false };
window.__evaluations = { ready: false, pick: (id) => pick(id), state: () => ({ picked: S.picked, ordered: ordered(), swap: S.swap, rows: S.list.map((e) => e.id) }) };
mountPage({ path: [{ label: 'Evaluations' }] });

const mono = (v) => el('span', 'cp-m', String(v));
const th = (t, cls) => el('th', cls, t);
const td = (cls, ...kids) => { const c = el('td', cls); c.append(...kids); return c; };
const ds = (e) => `${e.dataset.name} rev ${e.dataset.rev}`;

// A is the earlier evaluation, B the later (the after), unless swapped
function ordered() {
  const two = S.picked.map((id) => S.list.find((e) => e.id === id)).filter(Boolean);
  if (two.length < 2) return [];
  two.sort((x, y) => (x.started || '').localeCompare(y.started || '') || x.id.localeCompare(y.id));
  return (S.swap ? two.reverse() : two).map((e) => e.id);
}

function pick(id) {
  if (!S.list.some((e) => e.id === id)) return false;
  const at = S.picked.indexOf(id);
  if (at >= 0) S.picked.splice(at, 1);
  else { S.picked.push(id); if (S.picked.length > 2) S.picked.shift(); }
  S.swap = false;
  draw();
  return true;
}

function renderList() {
  const t = $('list'); t.replaceChildren();
  const head = el('tr');
  head.append(th(''), th('Evaluation'), th('Dataset'), th('Arm'), th('Started'), th('Passed', 'n'), th('Failed', 'n'), th('Other', 'n'), th('Load at the start', 'n'));
  const h = el('thead'); h.append(head); t.append(h);
  const body = el('tbody'); t.append(body);
  for (const e of S.list) {
    const tr = el('tr', 'cp-pickrow'); tr.dataset.id = e.id; tr.setAttribute('aria-selected', 'false');
    const box = el('input', 'cp-pick'); box.type = 'checkbox'; box.setAttribute('aria-label', `Pick ${e.id}`);
    box.onchange = () => pick(e.id);
    const id = el('td', 'cp-id'); id.append(mono(e.id));
    if (e.label) id.append(el('span', 'cp-why', e.label));
    const arm = el('td'); arm.append(mono(short(e.arm.commit, 8)));
    if (e.arm.dirty) arm.append(el('span', 'cp-why', `tree not clean: ${e.arm.changed_count ?? '?'} changed`));
    const c = e.counts;
    tr.append(td(null, box), id, td(null, ds(e), el('span', 'cp-why', `${e.items} items, ${e.runs} runs`)), arm, td(null, mono(when(e.started)), el('span', 'cp-why', e.state || '')),
      td('n', mono(c.pass)), td('n', mono(c.fail)), td('n', mono(c.no_verdict + c.missing + c.refused)), td('n', mono(e.load.start ?? '—')));
    tr.onclick = (ev) => { if (ev.target !== box) pick(e.id); };
    body.append(tr);
  }
}

function draw() {
  for (const tr of document.querySelectorAll('.cp-pickrow')) {
    const on = S.picked.includes(tr.dataset.id);
    tr.setAttribute('aria-selected', String(on));
    tr.querySelector('input').checked = on;
  }
  const go = $('go'); go.replaceChildren();
  const [a, b] = ordered();
  if (!a) {
    go.append(el('p', null, S.picked.length ? 'Pick one more: the earlier is the before (A), the later the after (B).' : 'Pick two evaluations: the earlier is the before (A), the later the after (B).'));
    const none = el('a', 'ui-btn ui-btn--primary', 'Compare'); none.setAttribute('aria-disabled', 'true'); none.id = 'compareGo'; none.setAttribute('role', 'link'); go.prepend(none);
    return;
  }
  const A = S.list.find((e) => e.id === a), B = S.list.find((e) => e.id === b);
  const link = el('a', 'ui-btn ui-btn--primary', 'Compare'); link.id = 'compareGo';
  link.href = `../../compare/${encodeURIComponent(a)}/${encodeURIComponent(b)}`;
  const swap = el('button', 'ui-btn', 'Swap A and B'); swap.type = 'button'; swap.id = 'swapBtn';
  swap.onclick = () => { S.swap = !S.swap; draw(); };
  const said = el('p'); said.append(document.createTextNode('A '), mono(a), document.createTextNode(' against B '), mono(b), document.createTextNode('.'));
  go.append(link, swap, said);
  if (ds(A) !== ds(B) || A.dataset.sha256 !== B.dataset.sha256) go.append(el('p', 'cp-note', `Different datasets (${ds(A)}, ${ds(B)}): compared on the items they share, by item and seed.`));
}

async function main() {
  const r = await json(`${API}evaluations`);
  if (r.status !== 200 || !r.body) {
    const why = r.body?.error || `The evaluations could not be read (${r.status}).`;
    $('headline').textContent = 'No evaluations to show';
    $('sub').textContent = why;
    mountProvenance($('prov'), { notShown: `the evaluations: ${why}` });
    $('cp').setAttribute('aria-busy', 'false');
    S.ready = window.__evaluations.ready = true;
    return;
  }
  S.list = r.body.evaluations;
  const n = S.list.length;
  $('headline').textContent = n ? `${n} ${n === 1 ? 'evaluation' : 'evaluations'} in the data folder` : 'No evaluations in the data folder';
  $('sub').textContent = n ? 'An evaluation is one arm playing every item of a dataset. Two of them compare claim by claim, pair by pair.' : 'Run one with `outpost-runner evaluation run`; its record lands under the data folder\'s evaluations folder.';
  $('pills').replaceChildren(el('span', 'cp-pill', `${n} evaluations`));
  renderList();
  draw();
  const bad = r.body.unreadable || [];
  $('badsec').hidden = !bad.length;
  const ul = $('bad'); ul.replaceChildren();
  for (const u of bad) { const li = el('li'); li.append(mono(u.id), document.createTextNode(` ${u.why}`)); ul.append(li); }
  mountProvenance($('prov'), {
    real: `${n} evaluation records under the data folder's evaluations folder, read only`,
    derived: 'the counts of each evaluation, from its runs\' verdicts',
    notShown: `the runs behind each evaluation (a comparison reads them)${bad.length ? `; ${bad.length} folders that are not evaluations` : ''}`,
  });
  $('cp').setAttribute('aria-busy', 'false');
  S.ready = window.__evaluations.ready = true;
}
main().catch((e) => {
  $('headline').textContent = 'The evaluations could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__evaluations.ready = true;
});
