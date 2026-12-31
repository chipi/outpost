// One project (RFC-0059, P1): its rooms and who reached them in front (projectwall.js); the problem, the goal and its lock, what is used today, the test sets, the attempts, the
// conclusion and the history in folds under it, each as the API answers it (ADR-0005), with a form for every write. A score is shown as counts and never as a verdict; a training is launched from an attempt through Mission Control's own approval (projectlaunch.js).
import { api, badge, click, fail, h, pills, plural, put, setThing, shell } from './common.js';
import { fold, pageHead, stateMark } from '../lib/parts/parts.js';
import { goalFields, setsFields } from './projectgoal.js';
import { askControl, asked, launchView, promoteHref } from './projectlaunch.js';
import { practice } from './projectpractice.js';
import { headline, wall } from './projectwall.js';
import { area, CONCLUSION, concluded, day, field, form, num, orNull, outcomeBadge, pick, refFields, refView, short, text, val } from './projectkit.js';

const main = shell('Projects', null, {
  real: 'the project as its event file says. The names, the counts and their commits are as people or agents typed them: they are not read from the runs',
  derived: 'the goal\'s hash, whether a score was played at the baseline\'s commit, the counts: the API\'s. A training\'s state is Mission Control\'s, as it was when this page asked',
  notShown: 'whether every run behind a count was judged and at full speed',
});
const pid = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
let P = null;

const para = (t) => h('p', { class: 'ptext' }, t);   // textContent only; the stylesheet keeps the person's own line breaks
const dl = (rows) => h('dl', { class: 'facts' }, rows.filter(Boolean).flatMap(([k, v]) => [h('dt', null, k), h('dd', null, v)]));
const refList = (refs) => (refs.length ? h('ul', { class: 'prefs' }, refs.map((r) => refView(r, P.ref_types))) : null);

function goalView(g) {
  const rule = g.decision_rule;
  return dl([['Main measure', `${g.measure} (${g.direction === 'higher' ? 'higher' : 'lower'} is better)`],
    ['Limits', g.limits.length ? h('ul', { class: 'plist' }, g.limits.map((x) => h('li', null, x))) : 'none written'],
    rule.good_enough ? ['Good enough', `at most ${rule.good_enough.at_most_fewer} fewer than what is used today, over ${rule.good_enough.drives} drives a side, with every limit kept`] : null,
    ['Decision rule', `${rule.runs_per_scene} runs per scene, test level ${rule.alpha}, ${plural(rule.candidates_per_set, 'candidate')} per deciding set` + (rule.text ? '. ' + rule.text : '')]]);
}

function lockView() {
  if (!P.lock) return h('p', { id: 'lock-state', 'data-lock': 'open' }, badge('info', 'not locked'), ' The goal can still be edited. It locks when you lock it, or at the first launch.');
  return h('div', { id: 'lock-state', 'data-lock': 'locked' }, h('p', null, badge('ok', 'locked'), ' on ', day(P.lock.at), ' by ', P.lock.by, P.lock.launch ? `, with the first launch (${P.lock.launch})` : '', '. Goal sha256 at the lock: ', h('span', { class: 'mono', id: 'lock-sha', title: P.lock.goal_sha256 }, P.lock.goal_sha256)),
    P.amendments.length ? h('div', { id: 'amendments' }, h('h3', null, plural(P.amendments.length, 'amendment')), P.amendments.map((a, i) => h('div', { class: 'amend', 'data-amendment': i + 1 },
      h('p', null, h('b', null, day(a.at)), ' by ', a.by, ': ', a.reason, ' ', a.goal ? h('span', { class: 'muted' }, 'new goal sha256 ', h('span', { class: 'mono' }, short(a.goal_sha256))) : null),
      a.goal ? h('details', null, h('summary', null, 'The goal before this amendment, kept'), goalView(a.goal.old), h('p', { class: 'why' }, 'and after:'), goalView(a.goal.new)) : null,
      a.sets ? h('details', null, h('summary', null, 'The sets before this amendment, kept'), setsTable(a.sets.old)) : null))) : null);
}

function setsTable(sets) {
  if (!sets.length) return h('p', { class: 'muted' }, 'No test sets yet.');
  return h('table', { class: 'list psets-table' }, h('thead', null, h('tr', null, ['Set', 'What it is for', 'Scenes'].map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', null, sets.map((s) => h('tr', { 'data-set': s.name }, h('td', { 'data-label': 'Set' }, h('b', null, s.name), ' ', h('span', { class: 'mono muted' }, s.role)), h('td', { 'data-label': 'What it is for' }, s.role_text || P.roles?.[s.role] || s.role),
      h('td', { 'data-label': 'Scenes' }, s.scenes ?? '')))));
}

// a score is counts: passes of runs (scenes times runs per scene), contacts and the commit; another commit than the baseline's is shown and marked
function scoreRows(scores) {
  if (!scores.length) return h('p', { class: 'muted' }, 'No counts recorded yet.');
  return h('table', { class: 'list pscores' }, h('thead', null, h('tr', null, ['Set', 'Passes', 'Contacts', 'Commit', 'Source'].map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', null, scores.map((s) => h('tr', { 'data-score': s.set, 'data-comparable': String(s.comparable) },
      h('td', { 'data-label': 'Set', class: 'pname' }, s.set),
      h('td', { 'data-label': 'Passes' }, h('b', { class: 'num' }, `${s.passes} of ${s.scenes * s.runs_per_scene}`), h('span', { class: 'muted' }, ` ${s.scenes} scenes${s.runs_per_scene > 1 ? ` x ${s.runs_per_scene} runs` : ', one run each'}`)),
      h('td', { 'data-label': 'Contacts' }, h('span', { class: 'num' }, s.contacts)),
      h('td', { 'data-label': 'Commit' }, h('span', { class: 'mono', title: s.commit }, short(s.commit)), ' ',
        s.comparable ? null : h('span', { 'data-not-comparable': '' }, badge('warn', 'not comparable'), h('span', { class: 'why' }, ' played at a commit other than the baseline\'s'))),
      h('td', { 'data-label': 'Source' }, h('ul', { class: 'prefs' }, refView(s.source, P.ref_types)))))));
}

// what a person opened stays open when the page is drawn again after a write
const opened = new Map();
function kept(id, title, hint, body, status = null) {
  const d = fold(title, hint, body, { id, open: opened.get(id) ?? false, status });
  d.addEventListener('toggle', () => opened.set(id, d.open));
  return d;
}

// what is chosen in front, kept in the address: the set, who drives, who it is compared with, the room
const CHOICE = ['set', 'who', 'cmp', 'room', 'why'];
const choice = Object.fromEntries(CHOICE.map((k) => [k, new URLSearchParams(location.search).get(k) ?? '']));
function change(what) {
  Object.assign(choice, what);
  const query = new URLSearchParams(CHOICE.filter((k) => choice[k]).map((k) => [k, choice[k]]));
  history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
  const at = document.activeElement?.dataset?.focus ?? document.activeElement?.id;
  const next = wall(P, choice, change), along = document.getElementById('pw-dock').scrollLeft;
  document.getElementById('pw').replaceWith(next.el);
  document.getElementById('pw-dock').replaceWith(next.dock);
  next.dock.scrollLeft = along;
  if (at) (document.querySelector(`main [data-focus="${CSS.escape(at)}"]`) ?? document.getElementById(at))?.focus({ preventScroll: true });
}

function openAt(id, form) {
  const d = document.getElementById(id);
  d.open = true;
  const f = form && d.querySelector(`[data-form="${form}"]`);
  if (f) { f.open = true; f.querySelector('input, textarea, select')?.focus({ preventScroll: true }); }
  (f || d).scrollIntoView({ block: 'nearest' });
}

const reload = (p) => { P = p; draw(); };
const canWrite = () => !P.conclusion && P.chain.ok;
const attemptOptions = () => P.attempts.map((a) => [a.id, `${a.id}: ${a.label}`]);

function attemptView(a) {
  const forms = canWrite() ? h('div', { class: 'pforms' }, outcomeForm(a), scoreForm(a), refForm(a)) : null;
  const from = a.parent ? P.attempts.find((x) => x.id === a.parent)?.label ?? a.parent : 'the baseline';
  return h('article', { class: 'pattempt', id: a.id, 'data-attempt': a.id },
    h('header', null, h('h3', null, a.label === a.id ? a.id : [a.label, ' ', h('span', { class: 'mono muted' }, a.id)]), a.launches.length && a.outcome.state === 'planned' ? null : outcomeBadge(a.outcome), P.conclusion?.winner === a.id ? badge('ok', 'winner') : null),
    h('div', { class: 'pa-two' },
      h('div', { class: 'pa-what' }, h('p', { class: 'ptext pa-change' }, a.change), h('p', { class: 'ptext' }, h('span', { class: 'muted' }, 'Expected: '), a.expected),
        a.outcome.reason ? h('p', { class: 'ptext' }, h('span', { class: 'muted' }, `Why it ${a.outcome.state}: `), a.outcome.reason) : null,
        h('p', { class: 'why' }, `From ${from}. Added ${day(a.created_at)} by ${a.created_by}.`)),
      launchView(P, a, canWrite(), reload)),
    refList(a.refs), scoreRows(a.scores), forms);
}

function outcomeForm(a) {
  const state = pick(`${a.id}-oc-state`, [['done', 'done'], ['failed', 'failed'], ['stopped', 'stopped']]);
  const reason = area(`${a.id}-oc-reason`, { rows: '2' });
  return form({ id: `${a.id}-outcome`, summary: 'Record the outcome', button: 'Record', fields: [field('Outcome', state), field('Reason', reason, 'Needed for failed and stopped: the attempt stays in the list with it.')],
    run: () => [`projects/${pid}/outcome`, { attempt: a.id, state: state.value, reason: orNull(val(reason)) }], done: reload });
}

function refForm(a) {
  const r = refFields(`${a.id}-ref`, P.ref_types);
  return form({ id: `${a.id}-ref`, summary: 'Attach a reference', button: 'Attach', intro: 'A reference names the thing and never copies it.', fields: r.nodes, run: () => [`projects/${pid}/refs`, { target: a.id, ref: r.read() }], done: reload });
}

function scoreForm(a) {
  return scoresForm(`${a.id}-score`, a.id, 'Record counts');
}

function scoresForm(id, target, summary) {
  const set = pick(`${id}-set`, P.sets.map((s) => [s.name, s.name]));
  const passes = num(`${id}-passes`, 0, 0, 100000000), scenes = num(`${id}-scenes`, 1, 1, 1000000), runs = num(`${id}-runs`, 1, 1, 100), contacts = num(`${id}-contacts`, 0, 0, 10000000);
  const commit = text(`${id}-commit`, { placeholder: '7 to 40 hex digits' });
  const src = refFields(`${id}-src`, P.ref_types);
  if (!P.sets.length) return h('p', { class: 'why' }, 'Counts are kept per test set: add a set to the project first.');
  return form({ id, summary, button: 'Record counts', intro: 'Counts only: the passes of all runs, the contacts, the commit it was played at, and where the numbers are kept.',
    fields: [field('Set', set), field('Passes', passes, 'Of all runs: scenes times runs per scene at most.'), field('Scenes', scenes), field('Runs per scene', runs), field('Contacts or collisions', contacts), field('Commit', commit, `The commit these runs were played at. The baseline's is ${short(P.baseline.commit)}; counts at another one are marked not comparable.`),
      h('h4', null, 'Where the counts are kept'), src.nodes],
    run: () => [`projects/${pid}/scores`, { target, set: set.value, passes: Number(passes.value), scenes: Number(scenes.value), runs_per_scene: Number(runs.value), contacts: Number(contacts.value), commit: val(commit), source: src.read() }], done: reload });
}

function projectRefForm() {
  const r = refFields('project-ref-f', P.ref_types);
  return form({ id: 'project-ref', summary: 'Attach a reference', button: 'Attach', fields: r.nodes, run: () => [`projects/${pid}/refs`, { target: 'project', ref: r.read() }], done: reload });
}

function attemptForm() {
  const label = text('na-label', { placeholder: 'a short name, e.g. M2a' });
  const parent = pick('na-parent', [['', 'the baseline'], ...attemptOptions()]);
  const change = area('na-change', { rows: '3', placeholder: 'the one thing that differs from its parent' });
  const expected = area('na-expected', { rows: '2', placeholder: 'what it should do' });
  return form({ id: 'new-attempt', summary: 'New attempt', button: 'Add attempt', intro: 'An attempt names its parent, its one change and what it is expected to do. Adding it starts nothing.',
    fields: [field('Name', label), field('Parent', parent), field('The one change', change), field('What it is expected to do', expected)],
    run: () => [`projects/${pid}/attempts`, { label: orNull(val(label)), parent: orNull(parent.value), change: val(change), expected: val(expected) }], done: reload });
}

function goalEdit() {
  const g = goalFields('eg-goal', P.goal);
  const problem = area('eg-problem', { rows: '4' });
  problem.value = P.problem;
  const s = setsFields('eg', P.sets);
  return form({ id: 'edit-goal', summary: 'Edit the goal', button: 'Save', intro: 'The goal is open: it can be edited until it is locked. Every edit is kept in the history.', fields: [field('Problem', problem), g.nodes, h('h3', null, 'Test sets'), s.nodes],
    run: () => [`projects/${pid}/goal`, { problem: val(problem), goal: g.read(), sets: s.read() }], done: reload });
}

function goalLock() {
  return form({ id: 'lock-goal', summary: 'Lock the goal', button: 'Lock the goal', fields: [], confirm: 'I confirm: lock this goal. After it only a dated amendment can change it.',
    intro: 'Locking writes the goal\'s sha256 into the history. It is done once and not undone.', run: () => [`projects/${pid}/goal/lock`, {}], done: reload });
}

function goalAmend() {
  const g = goalFields('am-goal', P.goal);
  const reason = area('am-reason', { rows: '2' });
  return form({ id: 'amend-goal', summary: 'Amend the goal', button: 'Amend', confirm: 'I confirm: amend the locked goal. The old text stays.',
    intro: 'An amendment is dated and needs its reason. The goal before it stays visible beside it.', fields: [field('Reason', reason), g.nodes],
    run: () => [`projects/${pid}/goal/amend`, { goal: g.read(), reason: val(reason) }], done: reload });
}

function conclusionForms() {
  const mk = (id, summary, final) => {
    const outcome = pick(`${id}-outcome`, [['winner', 'A winner'], ['none_good_enough', 'None good enough'], ['stopped', 'Stopped']]);
    const winner = pick(`${id}-winner`, [['', 'no winner'], ...attemptOptions()]);
    const reason = area(`${id}-reason`, { rows: '3' });
    const learned = area(`${id}-learned`, { rows: '3' });
    return form({ id, summary, button: final ? 'Conclude' : 'Save the draft', confirm: final ? 'I confirm: conclude this project. It takes no more writes.' : null,
      intro: final ? 'The operator concludes. A winner is an attempt recorded as done.' : 'A draft is a proposal: it changes nothing and can be replaced.',
      fields: [field('Outcome', outcome), field('Winner', winner, 'Only for the outcome "a winner".'), field('Reason', reason), field('What was learned', learned)],
      run: () => [`projects/${pid}/${final ? 'conclude' : 'draft'}`, { outcome: outcome.value, winner: orNull(winner.value), reason: val(reason), learned: val(learned) }], done: reload });
  };
  return h('div', { class: 'pforms' }, mk('draft-conclusion', 'Draft a conclusion', false), mk('conclude', 'Conclude the project', true));
}

// the decision rule's answer on each set kept for deciding, the API's own sentence: shown only when there is such a set
const DECIDED = { better: ['ok', 'better'], worse: ['warn', 'worse'], not_shown: ['neutral', 'not shown'], good_enough: ['ok', 'good enough'], not_good_enough: ['warn', 'not good enough'] };
function decisionView() {
  if (!P.sets.some((s) => s.role === 'decide_on')) return null;
  const name = (id) => P.attempts.find((a) => a.id === id)?.label ?? id;
  const rows = P.decisions ?? [];
  return kept('decision', P.goal.decision_rule.good_enough ? 'Is it good enough?' : 'Is it better?', rows.length ? `${name(rows[0].attempt)}: ${DECIDED[rows[0].verdict]?.[1] ?? 'no verdict'}` : 'not read yet', [
    rows.length ? rows.map((d) => h('div', { class: 'pdecision', 'data-attempt': d.attempt, 'data-verdict': d.verdict ?? 'none' },
      h('p', null, badge(...(DECIDED[d.verdict] ?? ['neutral', 'no verdict'])), ' ', h('b', null, name(d.attempt)), h('span', { class: 'muted' }, ` on ${d.set}`)),
      h('p', null, d.words), d.p == null ? null : h('p', { class: 'why' }, `p = ${Number(d.p.toPrecision(2))}, called a difference at ${Number(d.level.toPrecision(2))} or less.`)))
      : h('p', { class: 'muted' }, 'No attempt has been scored on the set kept for deciding.'),
    h('p', { class: 'why' }, 'It is about this one trained model. You conclude, in "What we learned".')]);
}

// a driving model that won goes on a simulated robot in Mission Control, by the operator's own press there (RFC-0059 step P4)
function useWinner(c) {
  if (c.outcome !== 'winner' || P.kind !== 'policy') return null;
  const href = promoteHref(pid, c.winner);
  return h('p', { id: 'use-winner' }, href ? h('a', { class: 'ui-btn ui-btn--primary', href, 'data-use-winner': c.winner }, 'Put it on the simulated robot') : h('span', { class: 'why' }, 'Open the Workshop through the Observatory to put it on the simulated robot.'));
}

function conclusionView() {
  const c = P.conclusion, d = P.draft;
  const body = (x) => [dl([['Reason', para(x.reason)], ['What was learned', para(x.learned)], x.winner ? ['Winner', `${x.winner} (${P.attempts.find((a) => a.id === x.winner)?.label ?? ''})`] : null, ['By', `${x.by}, ${day(x.at)}`]])];
  return kept('conclusion', 'What we learned', c ? CONCLUSION[c.outcome]?.[1] ?? c.outcome : d ? 'a draft' : 'not finished', [
    c ? [h('p', { id: 'conclusion-state' }, concluded(c.outcome), ' This project is concluded and takes no more writes.'), body(c), useWinner(c)]
      : [h('p', { id: 'conclusion-state' }, badge('info', 'open'), ' Not concluded. A conclusion is a winner, none good enough, or stopped, with the reason and what was learned.'),
        d ? h('div', { id: 'draft', class: 'amend' }, h('p', null, h('b', null, 'Draft'), ' ', concluded(d.outcome), ' (a proposal, by ', d.by, ')'), body(d)) : null],
    canWrite() ? conclusionForms() : null]);
}

function draw() {
  setThing('Projects', P.title);
  document.title = `${P.title} · Workshop`;
  pills([[P.attempts.length, plural(P.attempts.length, 'attempt').replace(/^\d+ /, '')]]);
  const chain = P.chain.ok ? null : h('div', { class: 'card error', id: 'chain-broken', role: 'alert' }, badge('error', 'history broken'), ' Event ', P.chain.error.event, ': ', P.chain.error.message, '. The project is shown as far as it is sound. Nothing more can be written to it, and nothing is repaired here.');
  const can = canWrite();
  const front = wall(P, choice, change);
  const status = P.conclusion ? CONCLUSION[P.conclusion.outcome] ?? ['neutral', P.conclusion.outcome] : ['info', 'Open'];
  const head = pageHead(P.title, null, can ? [click(h('button', { class: 'ui-btn', type: 'button', id: 'open-conclude' }, 'Finish project'), () => openAt('conclusion', 'draft-conclusion')),
    click(h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'open-attempt' }, 'New attempt'), () => openAt('attempts', 'new-attempt'))] : []);
  head.querySelector('h1').id = 'project-title';
  head.firstElementChild.append(h('p', { id: 'project-line' }, stateMark({ status: status[0], word: status[1] }), h('span', null, headline(P))));
  const changed = P.lock ? (P.amendments.length ? 'changed' : 'locked') : 'not locked';
  main.classList.add('wide', 'shelf');
  put(main, chain, head, front?.el ?? h('p', { class: 'pw-none', id: 'pw-empty' }, 'No results yet. Each attempt\'s bar and the test rooms show here once its counts are recorded.'), P.kind === 'vision' ? practice(P, can, reload) : null,
    h('div', { class: 'rl-folds' },
      kept('goal', 'Why this project, and what counts as better', changed, [h('div', { id: 'problem' }, para(P.problem)), goalView(P.goal), lockView(), can && !P.lock ? [goalEdit(), goalLock()] : null, can && P.lock ? goalAmend() : null]),
      kept('attempts', 'Attempts', plural(P.attempts.length, 'attempt'), [P.attempts.length ? P.attempts.map(attemptView) : h('p', { class: 'muted', id: 'no-attempts' }, 'No attempts yet.'), can ? attemptForm() : null]),
      decisionView(),
      conclusionView(),
      kept('baseline', 'What is used today', P.baseline.used, [dl([['Used today', P.baseline.used], ['Scored at commit', h('span', { class: 'mono', id: 'baseline-commit', title: P.baseline.commit }, short(P.baseline.commit))],
        P.baseline.model_sha256 ? ['Model', h('span', { class: 'mono', title: P.baseline.model_sha256 }, short(P.baseline.model_sha256))] : null, P.baseline.note ? ['Note', P.baseline.note] : null]),
        h('h4', null, 'Its counts'), scoreRows(P.baseline_scores), can ? scoresForm('baseline-score', 'baseline', 'Record the baseline\'s counts') : null]),
      kept('sets', 'Test sets', plural(P.sets.length, 'set'), setsTable(P.sets)),
      kept('refs', 'References', P.refs.length ? String(P.refs.length) : 'none', [refList(P.refs) || h('p', { class: 'muted' }, 'None yet.'), can ? projectRefForm() : null]),
      kept('setup', 'Setup and history', [P.robot, P.environment].filter(Boolean).join(', ') || 'vision', [
        h('p', { id: 'project-meta' }, [P.kind === 'policy' ? 'Robot policy' : 'Vision model', P.robot, P.environment].filter(Boolean).join(' · '), ` · made ${day(P.created_at)} by ${P.created_by} · `, h('span', { class: 'mono' }, P.id)),
        h('p', { class: 'why', id: 'not-built' }, 'Carrying your approval to the machine is not built yet: after you approve in Mission Control, one typed command starts the training.'),
        h('p', { class: 'why', id: 'history' }, `History: ${plural(P.chain.events, 'event')}, each carrying the sha256 of the one before. Last: `, h('span', { class: 'mono' }, P.chain.head ? short(P.chain.head) : 'none'))])), front?.dock ?? null);
}

async function load() {
  try {
    P = await api(`projects/${encodeURIComponent(pid)}`);
    if (!P.title) throw new Error(P.chain.ok ? 'this project has no events yet' : `this project's history is broken at event ${P.chain.error.event}: ${P.chain.error.message}`);
    draw();
  } catch (e) { fail(main, e); return; }
  await refresh();
}

// Mission Control's word on the launched jobs: asked for once the page is drawn, and again when a person comes back to it (from the approval). A form that is open is left alone.
async function refresh() {
  if (!P?.attempts.some((a) => a.launches.length)) return;
  await askControl();
  for (const a of P.attempts) {
    const old = document.querySelector(`[data-training="${a.id}"]`);
    if (old && a.launches.length && !old.querySelector('form')) old.replaceWith(launchView(P, a, canWrite(), reload));
  }
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - asked.at > 2000) refresh(); });
load();
