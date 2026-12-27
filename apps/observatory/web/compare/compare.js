// The comparison page (RFC-0051 section 2): two evaluations claim by claim. It only shows what GET .../compare/<a>/<b> answers; it writes no sentence of its own
// (the headline is the API's, each pair's sentences are the debrief rules'). window.__compare is the tests' handle: {ready, select(id), state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { glyph } from '../../lib/status.js';
import { API, $, el, json, mountPage, num, when } from './common.js';

const [a, b] = location.pathname.split('/').filter(Boolean).map(decodeURIComponent).slice(-2);
const debriefHref = (key) => `../../debrief/${key.split('/').map(encodeURIComponent).join('/')}`;

// a row that changed is marked by the status ladder (UXS-003): weaker a warning, stronger ok, no change neutral; never colour alone, the word is said
function verdictOf(r) {
  if (r.weaker) return ['warn', r.stronger ? 'weaker and stronger' : 'weaker'];
  if (r.stronger) return ['ok', 'stronger'];
  return ['neutral', 'no change'];
}
const S = { body: null, rows: [], sel: null, ready: false };
window.__compare = { ready: false, select: (id) => select(id), state: () => ({ sel: S.sel, rows: S.rows.map((r) => r.id) }) };

mountPage({ path: [{ label: 'Evaluations', href: '../../evaluations' }, { label: `${a} against ${b}` }] });

// the digits of a sentence, in Mono and underlined, as the debrief's numbers are
function withNumbers(text, cls = 'cp-n') {
  const p = document.createDocumentFragment();
  let last = 0;
  for (const m of text.matchAll(/\d+(?:\.\d+)?/g)) {
    p.append(document.createTextNode(text.slice(last, m.index)), el('span', cls, m[0]));
    last = m.index + m[0].length;
  }
  p.append(document.createTextNode(text.slice(last)));
  return p;
}
function badge(status, word) {
  const s = el('span', 'ui-badge'); s.dataset.status = status;
  s.append(el('span', 'ui-glyph', glyph(status)), el('span', 'ui-word', word));
  return s;
}
const pText = (p, changed) => (p == null ? (changed ? 'no p-value' : 'no pair changed') : `p = ${num(+p.toFixed(4))}`);
const th = (t, cls) => el('th', cls, t);
const td = (cls, ...kids) => { const c = el('td', cls); c.append(...kids); return c; };
const mono = (v) => el('span', 'cp-m', String(v));
function thead(t, row) { const h = el('thead'); h.append(row); t.append(h); }

function renderTop(d) {
  $('headline').replaceChildren(withNumbers(d.headline.words));
  const A = d.a, B = d.b;
  const ds = (x) => `${x.dataset.name} rev ${x.dataset.rev}`;
  $('sub').textContent = `A is ${A.id}, ${when(A.started)}, ${A.runs} runs; B is ${B.id}, ${when(B.started)}, ${B.runs} runs. A is the before, B the after.`;
  const notes = $('notes'); notes.replaceChildren();
  if (!d.same_dataset) notes.append(el('p', 'cp-note', `These are of different datasets (A: ${ds(A)}, B: ${ds(B)}). They are compared on the items they share, by item and seed.`));
  if (d.only_a.length) notes.append(el('p', 'cp-note', `Only A has: ${d.only_a.join(', ')}. Left out.`));
  if (d.only_b.length) notes.append(el('p', 'cp-note', `Only B has: ${d.only_b.join(', ')}. Left out.`));
  const pills = $('pills'); pills.replaceChildren();
  const v = d.verdicts;
  pills.append(el('span', 'cp-pill', `${v.pairs} pairs`));
  if (v.weaker) pills.append(badge('warn', `${v.weaker} stopped passing`));
  if (v.stronger) pills.append(badge('ok', `${v.stronger} newly passing`));
  if (!v.weaker && !v.stronger) pills.append(badge('neutral', 'no verdict changed'));
}

const DECIDED = { better: ['ok', 'better'], worse: ['warn', 'worse'], not_shown: ['neutral', 'not shown'] };
function renderDecision(d) {
  const c = d.decision, box = $('decision'); box.replaceChildren();
  const [st, word] = DECIDED[c.verdict] || ['neutral', 'no verdict'];
  const line = el('p', 'cp-words'); line.append(withNumbers(c.words));
  box.append(badge(st, word), line);
  const redone = c.redone.baseline + c.redone.candidate, old = c.rtf_not_recorded.baseline + c.rtf_not_recorded.candidate;
  const say = [];
  if (c.p != null) say.push(`${pText(c.p, true)}, called a difference at ${num(c.level)} or less, over ${c.scenes} scenes played ${c.runs_per_scene === 1 ? 'once' : `${c.runs_per_scene} times`} each.`);
  if (redone) say.push(`Played again because the simulator ran too slowly: ${c.redone.baseline} in A, ${c.redone.candidate} in B.`);
  if (old && c.verdict) say.push(`The simulator's speed is not recorded for ${old} runs, so whether they are sound is not known.`);
  say.push('It settles something only on a set kept for deciding and read for the first time. On any other set it helps to choose what to try next.');
  box.append(el('p', 'cp-hint', say.join(' ')));
  if (c.open.length) {
    const f = el('details', 'cp-open-runs'), ul = el('ul', 'cp-ex');
    f.append(el('summary', null, `The ${c.open.length} runs still to be judged or played again`), ul);
    for (const o of c.open) { const li = el('li'); li.append(mono(`${o.side === 'baseline' ? 'A' : 'B'} ${o.item} ${o.seed}${c.runs_per_scene > 1 ? `, run ${o.repeat}` : ''}`), document.createTextNode(` ${o.why}`)); ul.append(li); }
    box.append(f);
  }
}

function renderArm(d) {
  const kv = $('arm'); kv.replaceChildren();
  if (!d.arm_diff.length) { kv.append(el('dt', null, 'No difference'), el('dd', null, 'The two arms record the same commit, tree, profiles, builds and load.')); return; }
  const fmt = (v) => (Array.isArray(v) ? (v.length ? v.join(', ') : 'none') : typeof v === 'string' && /^[0-9a-f]{40}$/.test(v) ? v.slice(0, 12) : String(v ?? 'none'));
  for (const r of d.arm_diff) {
    const dd = el('dd');
    dd.append(mono(fmt(r.a)), document.createTextNode(' → '), mono(fmt(r.b)));
    kv.append(el('dt', null, r.what), dd);
  }
}

function renderBands(d) {
  const t = $('bands'); t.replaceChildren();
  const head = el('tr');
  head.append(th('Item'), th('Robot'), th('Band', 'n'), th('Passed A', 'n'), th('Passed B', 'n'), th('Difference', 'n'), th('Within the band'));
  thead(t, head);
  const body = el('tbody'); t.append(body);
  for (const i of d.verdicts.items) {
    const tr = el('tr'); tr.dataset.item = i.item;
    const within = !i.same_seeds ? badge('neutral', 'not played alike: no band') : i.within ? badge('ok', 'within') : badge('warn', i.compared ? 'outside' : 'none compared');
    tr.append(td('cp-id', mono(i.item)), td(null, i.robot), td('n', mono(i.band)), td('n', mono(`${i.passed_a} of ${i.n_a}`)), td('n', mono(`${i.passed_b} of ${i.n_b}`)),
      td('n', mono(i.diff ?? '—')), td(null, within));
    if (i.set_aside.length) tr.lastChild.append(el('span', 'cp-why', `seeds ${i.set_aside.join(', ')} set aside for load`));
    body.append(tr);
  }
  if (!d.verdicts.items.length) { const tr = el('tr'); tr.append(el('td', 'cp-why', 'No item is in both evaluations.')); body.append(tr); }
}

function renderRules(d) {
  const v = d.verdicts;
  S.rows = [{ id: 'verdict', title: "The evaluator's verdict", sub: 'pass against fail or refused', ...v },
    ...d.rules.map((r) => ({ id: r.rule, title: r.rule.replace(/_/g, ' '), sub: `v${r.version}`, ...r }))];
  $('ruleshint').textContent = d.how.repeated ? 'Counts over the pairs. Scenes were played several times, and runs of one scene are not independent, so no p-value is given. A rule appears when both sides judged it.'
    : `Counts over the pairs; the sign test is exact and two-sided over the pairs that changed, and cannot see a small change in few pairs. A rule appears when both sides judged it.`;
  const t = $('rules'); t.replaceChildren();
  const head = el('tr');
  head.append(th('Claim'), th('Weaker', 'n'), th('Stronger', 'n'), th('Same', 'n'), th('Not comparable', 'n'), th('Pairs', 'n'), th('Sign test', 'n'));
  thead(t, head);
  const body = el('tbody'); t.append(body);
  for (const r of S.rows) {
    const tr = el('tr', 'cp-row'); tr.dataset.id = r.id; tr.tabIndex = 0; tr.setAttribute('aria-selected', 'false');
    const [st, word] = verdictOf(r);
    const name = el('td', 'cp-claim');
    const mark = el('span', 'cp-mark', glyph(st)); mark.dataset.status = st; mark.setAttribute('aria-hidden', 'true');
    const nm = el('span', 'cp-rname'); nm.append(el('span', null, r.title), el('span', 'cp-ver', r.sub));
    const wd = el('span', 'cp-word', word); wd.dataset.status = st;
    name.append(mark, nm, wd);
    const nc = td('n', mono(r.not_comparable)); nc.title = Object.entries(r.why_not_comparable || {}).map(([k, n]) => `${n}: ${k}`).join('\n');
    tr.append(name, td('n', mono(r.weaker)), td('n', mono(r.stronger)), td('n', mono(r.same)), nc, td('n', mono(r.pairs)),
      td('n', mono(pText(r.p, r.changed)), ...(r.changed ? [el('span', 'cp-why', `over ${r.changed} that changed`)] : [])));
    tr.onclick = () => select(r.id);
    tr.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(r.id); } };
    body.append(tr);
  }
}

function pairItem(p, isVerdict) {
  const li = el('li', 'cp-pair'); li.dataset.item = p.item; li.dataset.seed = p.seed;
  const head = el('div', 'cp-phead');
  head.append(mono(`${p.item} · seed ${p.seed}`), badge(p.change === 'weaker' ? 'warn' : p.change === 'stronger' ? 'ok' : 'neutral', p.change));
  li.append(head);
  const sides = el('div', 'cp-sides');
  for (const [name, s] of [['A', p.a], ['B', p.b]]) {
    const box = el('div', 'cp-side'); box.dataset.side = name;
    const words = el('p', 'cp-words');
    words.append(isVerdict ? document.createTextNode(`The evaluator's verdict: ${s.verdict}.`) : withNumbers(s.text));
    const link = el('a', 'cp-open', `Open ${name} in Debrief`); link.href = debriefHref(s.run);
    box.append(el('span', 'cp-who', `${name} · ${s.verdict}`), words, link);
    sides.append(box);
  }
  li.append(sides);
  return li;
}

function select(id) {
  const r = S.rows.find((x) => x.id === id);
  if (!r) return false;
  S.sel = id;
  for (const tr of document.querySelectorAll('.cp-row')) tr.setAttribute('aria-selected', String(tr.dataset.id === id));
  $('pairsh').replaceChildren(document.createTextNode('The pairs behind '), el('span', 'cp-rule', r.title));
  const list = $('pairlist'); list.replaceChildren();
  const hint = $('pairshint');
  if (!r.changed_pairs.length) hint.textContent = `No pair changed in ${r.title}: ${r.same} stayed the same${r.not_comparable ? `, ${r.not_comparable} could not be compared` : ''}.`;
  else hint.textContent = `${r.changed_pairs.length} ${r.changed_pairs.length === 1 ? 'pair' : 'pairs'} changed. Each run's sentence under its side; open a run in its debrief for the evidence.`;
  const why = Object.entries(r.why_not_comparable || {});
  for (const p of r.changed_pairs) list.append(pairItem(p, id === 'verdict'));
  for (const p of r.not_comparable_pairs || []) {
    const li = pairItem({ ...p, change: 'not comparable' }, true); li.classList.add('cp-whynot');
    li.querySelector('.cp-phead').append(el('span', 'cp-why', p.why));
    list.append(li);
  }
  if (why.length) {
    const li = el('li', 'cp-pair cp-whynot'); li.append(el('p', 'cp-why', 'Not comparable: ' + why.map(([k, n]) => `${n} (${k})`).join('; ')));
    list.append(li);
  }
  return true;
}

function renderFacts(d) {
  const sec = $('factsec'); sec.hidden = !d.facts.length;
  const t = $('facts'); t.replaceChildren();
  if (!d.facts.length) return;
  const head = el('tr');
  head.append(th('Fact'), th('Pairs', 'n'), th('A: median (range)', 'n'), th('B: median (range)', 'n'));
  thead(t, head);
  const body = el('tbody'); t.append(body);
  const span = (s) => (s ? `${num(s.median)} (${num(s.min)} to ${num(s.max)})` : '—');
  for (const f of d.facts) {
    const tr = el('tr'); tr.dataset.rule = f.rule; tr.dataset.number = f.number;
    tr.append(td('cp-id', mono(`${f.rule} v${f.version} · ${f.number}`)), td('n', mono(f.pairs)), td('n', mono(span(f.a))), td('n', mono(span(f.b))));
    body.append(tr);
  }
}

function renderExcluded(d) {
  const ul = $('excluded'); ul.replaceChildren();
  if (!d.excluded.length) ul.append(el('li', 'cp-why', 'Every pair was compared.'));
  for (const e of d.excluded) {
    const li = el('li'); li.dataset.item = e.item; if (e.seed != null) li.dataset.seed = e.seed;
    li.append(mono(e.seed == null ? e.item : `${e.item} · seed ${e.seed}`), document.createTextNode(` ${e.why}`));
    ul.append(li);
  }
  const nc = Object.entries(d.how.rules_not_compared || {});
  for (const [rule, why] of nc) {
    const li = el('li'); li.dataset.rule = rule;
    li.append(mono(rule), document.createTextNode(` no pair had it on both sides: ${Object.entries(why).map(([k, n]) => `${n} × ${k}`).join('; ')}`));
    ul.append(li);
  }
}

function renderFooter(d) {
  const A = d.a, B = d.b, load = (x) => (x.load.start == null ? '' : `, load ${num(x.load.start)} at the start`);
  const rules = Object.entries(d.how.rules).map(([r, v]) => `${r} v${v}`).join(', ');
  mountProvenance($('prov'), {
    real: `A ${A.id}, ${when(A.started)}${load(A)}; B ${B.id}, ${when(B.started)}${load(B)}`,
    derived: `each pair's two runs read by the debrief rules as they are now (${rules}); counts and ${d.how.repeated ? 'no sign test (scenes were played several times)' : 'an exact two-sided sign test over the pairs that changed'}; the band and the decision rule are runfile's`,
    notShown: `${d.excluded.length} pairs left out, with why; the items only one side has; ${d.how.not_read}`,
  });
}

async function main() {
  const r = await json(`${API}compare/${encodeURIComponent(a)}/${encodeURIComponent(b)}`);
  if (r.status !== 200 || !r.body) {
    const why = r.body?.error || `The comparison could not be read (${r.status}).`;
    $('headline').textContent = 'These two evaluations could not be compared';
    $('sub').textContent = why;
    for (const id of ['dech', 'armh', 'bandh', 'rulesh', 'pairs', 'exh']) $(id).closest('section').hidden = true;
    mountProvenance($('prov'), { real: `${a} and ${b}`, notShown: `the comparison: ${why}` });
    $('cp').setAttribute('aria-busy', 'false');
    S.ready = window.__compare.ready = true;
    return;
  }
  S.body = r.body;
  renderTop(S.body); renderDecision(S.body); renderArm(S.body); renderBands(S.body); renderRules(S.body); renderFacts(S.body); renderExcluded(S.body); renderFooter(S.body);
  const first = S.rows.find((x) => x.weaker) || S.rows.find((x) => x.changed_pairs.length) || S.rows[0];
  if (first) select(first.id);
  $('cp').setAttribute('aria-busy', 'false');
  S.ready = window.__compare.ready = true;
}
main().catch((e) => {
  $('headline').textContent = 'The comparison could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__compare.ready = true;
});
