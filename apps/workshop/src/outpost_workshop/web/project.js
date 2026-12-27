// One project (RFC-0059, P1): the problem, the goal and its lock, the baseline, the test sets, the attempts with their counts, and the conclusion, each as the API answers it
// (ADR-0005), with a form for every write. A score is shown as counts and never as a verdict; launching, scoring and the decision rule are not built yet, and the page says so.
import { api, badge, fail, h, pills, plural, put, setThing, shell } from './common.js';
import { goalFields, setsFields } from './projectgoal.js';
import { area, concluded, day, field, form, num, orNull, outcomeBadge, pick, refFields, refView, short, text, val } from './projectkit.js';

const main = shell('Projects', null, {
  real: 'the project as its event file says. The names, the counts and their commits are as people or agents typed them: they are not read from the runs',
  derived: 'the goal\'s hash, whether a score was played at the baseline\'s commit, the counts: the API\'s',
  notShown: 'a job\'s state, a verdict, a p-value or a launch: not built yet, so the page shows counts only',
});
const pid = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
let P = null;

const para = (t) => h('p', { class: 'ptext' }, t);   // textContent only; the stylesheet keeps the person's own line breaks
const dl = (rows) => h('dl', { class: 'facts' }, rows.filter(Boolean).flatMap(([k, v]) => [h('dt', null, k), h('dd', null, v)]));
const section = (id, title, ...kids) => h('section', { class: 'card psec', id }, h('header', null, h('h2', null, title)), ...kids);
const refList = (refs) => (refs.length ? h('ul', { class: 'prefs' }, refs.map((r) => refView(r, P.ref_types))) : null);

function goalView(g) {
  const rule = g.decision_rule;
  return dl([['Main measure', `${g.measure} (${g.direction === 'higher' ? 'higher' : 'lower'} is better)`],
    ['Limits', g.limits.length ? h('ul', { class: 'plist' }, g.limits.map((x) => h('li', null, x))) : 'none written'],
    ['Decision rule', `${rule.runs_per_scene} runs per scene, test level ${rule.alpha}, ${plural(rule.candidates_per_set, 'candidate')} per deciding set` + (rule.text ? '. ' + rule.text : '')]]);
}

function lockView() {
  if (!P.lock) return h('p', { id: 'lock-state', 'data-lock': 'open' }, badge('info', 'not locked'), ' The goal can still be edited. It locks when you lock it, or at the first launch (not built yet).');
  return h('div', { id: 'lock-state', 'data-lock': 'locked' }, h('p', null, badge('ok', 'locked'), ' on ', day(P.lock.at), ' by ', P.lock.by, '. Goal sha256 at the lock: ', h('span', { class: 'mono', id: 'lock-sha', title: P.lock.goal_sha256 }, P.lock.goal_sha256)),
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

// Every attempt in one table beside what is used today: the newest count on each set. In the order they were added: it ranks nothing.
function overview() {
  const all = [{ label: 'Used today', change: P.baseline.used, scores: P.baseline_scores }, ...P.attempts];
  const sets = P.sets.map((s) => s.name).filter((n) => all.some((a) => a.scores.some((s) => s.set === n)));
  if (!P.attempts.length || !sets.length) return null;
  let other = false;
  const cell = (a, name) => {
    const of = a.scores.filter((s) => s.set === name), s = of.at(-1);
    if (!s) return h('span', { class: 'muted' }, 'not played');
    if (!s.comparable) other = true;
    return h('span', null, h('b', { class: 'num' }, `${s.passes} of ${s.scenes * s.runs_per_scene}`), s.comparable ? null : h('span', { class: 'pmark', title: 'not comparable' }, ' *'), h('span', { class: 'muted' }, `, ${plural(s.contacts, 'contact')}${of.length > 1 ? ` (newest of ${of.length})` : ''}`));
  };
  const body = all.map((a) => h('tr', { 'data-overview': a.id || 'baseline' }, h('td', { 'data-label': 'Attempt' }, a.id ? jump(a) : h('b', null, a.label)), h('td', { 'data-label': 'The one change' }, para(a.change)),
    sets.map((n) => h('td', { 'data-label': n }, cell(a, n)))));
  return h('div', { id: 'overview' }, h('table', { class: 'list pover' }, h('thead', null, h('tr', null, ['Attempt', 'The one change', ...sets].map((t) => h('th', { scope: 'col' }, t)))), h('tbody', null, body)),
    h('p', { class: 'why' }, other ? '* Not comparable: played at another version of the software than what is used today was. ' : '', 'In the order they were added. The table ranks nothing.'));
}

function jump(a) {
  const b = h('button', { type: 'button', class: 'pjump', 'aria-label': `Open ${a.label}` }, a.label);
  b.addEventListener('click', () => { const e = document.getElementById(a.id); e.querySelector('details.pmore').open = true; e.scrollIntoView({ block: 'start' }); });
  return h('span', { class: 'pwho' }, b, ' ', outcomeBadge(a.outcome));
}

// a long project opens with its attempts folded; what a person opened stays open when the page is drawn again after a write
const FOLD_OVER = 2;
const toggled = new Map();
function folded(a, ...kids) {
  const d = h('details', { class: 'pmore', open: toggled.get(a.id) ?? P.attempts.length <= FOLD_OVER }, h('summary', null, 'Details and counts'), kids);
  d.addEventListener('toggle', () => toggled.set(a.id, d.open));
  return d;
}

const reload = (p) => { P = p; draw(); };
const canWrite = () => !P.conclusion && P.chain.ok;
const attemptOptions = () => P.attempts.map((a) => [a.id, `${a.id}: ${a.label}`]);

function attemptView(a) {
  const forms = canWrite() ? h('div', { class: 'pforms' }, outcomeForm(a), refForm(a), scoreForm(a)) : null;
  return h('article', { class: 'card pattempt', id: a.id, 'data-attempt': a.id },
    h('header', null, h('h3', null, h('span', { class: 'mono' }, a.id), ' ', a.label), outcomeBadge(a.outcome), P.conclusion?.winner === a.id ? badge('ok', 'winner') : null),
    folded(a, dl([['Parent', a.parent ? `${a.parent} (${P.attempts.find((x) => x.id === a.parent)?.label ?? ''})` : 'the baseline'], ['The one change', para(a.change)], ['Expected', para(a.expected)],
      a.outcome.reason ? ['Why it ' + a.outcome.state, para(a.outcome.reason)] : null, ['Added', `${day(a.created_at)} by ${a.created_by}`]]),
    refList(a.refs), h('h4', null, 'Counts'), scoreRows(a.scores), forms));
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
  return form({ id: 'new-attempt', summary: 'New attempt', button: 'Add attempt', intro: 'An attempt names its parent, its one change and what it is expected to do. Nothing starts from here: launching is not built yet.',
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

function conclusionView() {
  const c = P.conclusion, d = P.draft;
  const body = (x) => [dl([['Reason', para(x.reason)], ['What was learned', para(x.learned)], x.winner ? ['Winner', `${x.winner} (${P.attempts.find((a) => a.id === x.winner)?.label ?? ''})`] : null, ['By', `${x.by}, ${day(x.at)}`]])];
  return section('conclusion', 'Conclusion',
    c ? [h('p', { id: 'conclusion-state' }, concluded(c.outcome), ' This project is concluded and takes no more writes.'), body(c)]
      : [h('p', { id: 'conclusion-state' }, badge('info', 'open'), ' Not concluded. A conclusion is a winner, none good enough, or stopped, with the reason and what was learned.'),
        d ? h('div', { id: 'draft', class: 'amend' }, h('p', null, h('b', null, 'Draft'), ' ', concluded(d.outcome), ' (a proposal, by ', d.by, ')'), body(d)) : null],
    canWrite() ? conclusionForms() : null);
}

function draw() {
  setThing('Projects', P.title);
  document.title = `${P.title} · Workshop`;
  pills([[P.attempts.length, plural(P.attempts.length, 'attempt').replace(/^\d+ /, '')], [P.events, P.events === 1 ? 'event' : 'events']]);
  const chain = P.chain.ok ? null : h('div', { class: 'card error', id: 'chain-broken', role: 'alert' }, badge('error', 'history broken'), ' Event ', P.chain.error.event, ': ', P.chain.error.message, '. The project is shown as far as it is sound. Nothing more can be written to it, and nothing is repaired here.');
  const can = canWrite();
  put(main,
    h('p', { class: 'pback' }, h('a', { href: 'projects', id: 'all-projects' }, 'All projects')),
    h('header', { class: 'pagehead' }, h('h1', { id: 'project-title' }, P.title), P.conclusion ? concluded(P.conclusion.outcome) : badge('info', 'open')),
    h('p', { class: 'muted', id: 'project-meta' }, [P.kind === 'policy' ? 'Robot policy' : 'Vision model', P.robot, P.environment].filter(Boolean).join(' · '), ` · made ${day(P.created_at)} by ${P.created_by} · `, h('span', { class: 'mono' }, P.id)),
    chain,
    h('p', { class: 'why', id: 'not-built' }, 'Launching an attempt, reading a job\'s state, scoring and the decision rule\'s verdict are not built yet. This page records the plan, the attempts and their counts; it does not say which is better.'),
    section('problem', 'Problem', para(P.problem)),
    section('goal', 'Goal', goalView(P.goal), lockView(), can && !P.lock ? [goalEdit(), goalLock()] : null, can && P.lock ? goalAmend() : null),
    section('baseline', 'What is used today', dl([['Used today', P.baseline.used], ['Scored at commit', h('span', { class: 'mono', id: 'baseline-commit', title: P.baseline.commit }, short(P.baseline.commit))],
      P.baseline.model_sha256 ? ['Model', h('span', { class: 'mono', title: P.baseline.model_sha256 }, short(P.baseline.model_sha256))] : null, P.baseline.note ? ['Note', P.baseline.note] : null]),
      h('h4', null, 'The baseline\'s counts'), scoreRows(P.baseline_scores), can ? scoresForm('baseline-score', 'baseline', 'Record the baseline\'s counts') : null),
    section('sets', 'Test sets', setsTable(P.sets)),
    section('attempts', 'Attempts', overview(), P.attempts.length ? P.attempts.map(attemptView) : h('p', { class: 'muted', id: 'no-attempts' }, 'No attempts yet.'), can ? attemptForm() : null),
    section('refs', 'References of the project', refList(P.refs) || h('p', { class: 'muted' }, 'None yet.'), can ? projectRefForm() : null),
    conclusionView(),
    h('p', { class: 'why', id: 'history' }, `History: ${plural(P.chain.events, 'event')}, each carrying the sha256 of the one before. Last: `, h('span', { class: 'mono' }, P.chain.head ? short(P.chain.head) : 'none')));
}

async function load() {
  try {
    P = await api(`projects/${encodeURIComponent(pid)}`);
    if (!P.title) throw new Error(P.chain.ok ? 'this project has no events yet' : `this project's history is broken at event ${P.chain.error.event}: ${P.chain.error.message}`);
    draw();
  } catch (e) { fail(main, e); }
}
load();
