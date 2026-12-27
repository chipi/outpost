// Projects (RFC-0059, P1): the list of training projects and the form that makes one. The API's list is drawn as it is (ADR-0005): the status words, the counts and the
// outcome are its, never worked out here. A project is a record of why a training was run, what was tried and how it ended; nothing here launches or scores.
import { api, badge, click, fail, h, icon, pills, plural, put, shell } from './common.js';
import { empty, filterChip, item, viewSwitch } from '../lib/parts/parts.js';
import { goalFields, setsFields } from './projectgoal.js';
import { day, field, form, orNull, pick, text, area, val, CONCLUSION } from './projectkit.js';

const main = shell('Projects', null, {
  real: 'your projects and their attempts',
  derived: 'the counts',
  notShown: 'starting a training and deciding a winner: not built yet',
});

const KIND = { policy: { kind: 'robot', word: 'Robots' }, vision: { kind: 'detect', word: 'Seeing' } };
const SEEING = 'M1.5 8s2.4-4.5 6.5-4.5S14.5 8 14.5 8 12.1 12.5 8 12.5 1.5 8 1.5 8zM8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4z';
const ROBOT = 'M3.5 6h9v7h-9zM8 6V3.2M8 3.2a.8.8 0 1 0 0-1.6.8.8 0 0 0 0 1.6zM6 9h.01M10 9h.01M6.2 11.2h3.6';
const DEFAULTS = { q: '', kind: '', status: '' };
const state = { ...DEFAULTS, ...Object.fromEntries([...new URLSearchParams(location.search)].filter(([k]) => k in DEFAULTS)) };
let answer = null;

const sentence = (t) => (t ? t[0].toUpperCase() + t.slice(1) : null);

function mark(p) {
  if (!p.chain.ok) return { status: 'error', word: 'History broken' };
  if (p.status !== 'concluded') return { status: 'info', word: 'Open' };
  const [status, word] = CONCLUSION[p.outcome] ?? ['neutral', p.outcome];
  return { status, word };
}

function entry(p, as) {
  const kind = KIND[p.kind] ?? { kind: null, word: p.kind };
  const art = icon(p.kind === 'vision' ? SEEING : ROBOT, 72);
  art.classList.add('kind-art');
  const e = item({ href: `projects/${encodeURIComponent(p.id)}`, id: p.id, name: p.title, line: sentence(p.goal_measure), kinds: [kind], state: mark(p),
    picture: p.picture ? { src: p.picture, ground: 'dark' } : { art },
    facts: [plural(p.attempts, 'attempt'), p.locked ? (p.amended ? `goal changed ${p.amended}x` : 'goal locked') : 'goal not locked', day(p.updated_at)] }, as);
  e.dataset.project = p.id;
  return h('div', { role: 'listitem' }, e);
}

function newForm(list) {
  const title = text('np-title', { maxlength: String(list.limits.title) });
  const problem = area('np-problem', { rows: '4', placeholder: 'what goes wrong, with links to runs that show it' });
  const kind = pick('np-kind', [['policy', 'Robot policy'], ['vision', 'Vision model']]);
  const robot = text('np-robot', { placeholder: 'e.g. duck' });
  const env = text('np-env', { placeholder: 'e.g. pollen' });
  const where = h('div', { class: 'pgroup', id: 'np-where' }, field('Robot', robot), field('Environment', env));
  kind.addEventListener('change', () => { where.hidden = kind.value !== 'policy'; });
  const used = text('np-used', { placeholder: 'e.g. the rules, no trained model' });
  const commit = text('np-commit', { placeholder: 'the repository commit it was scored at' });
  const model = text('np-model', { placeholder: 'sha256, only for a model' });
  const goal = goalFields('np-goal');
  const sets = setsFields('np');
  return form({
    id: 'new-project', summary: 'New project', button: 'Create project',
    intro: 'A project says what is wrong, what would prove it better and what is used today. The goal stays editable until you lock it.',
    fields: [field('Title', title), field('Problem', problem), field('Kind', kind), where,
      h('h3', null, 'What is used today'), field('Baseline', used), field('Baseline commit', commit, 'Scores played at another commit are shown, marked not comparable.'), field('Baseline model sha256 (optional)', model),
      h('h3', null, 'Goal'), goal.nodes, h('h3', null, 'Test sets'), h('p', { class: 'why' }, 'Each set has one role. No set shares a scene with another or with the training scenes.'), sets.nodes],
    run: () => ['projects', { title: val(title), problem: val(problem), kind: kind.value, robot: orNull(val(robot)), environment: orNull(val(env)),
      baseline: { used: val(used), commit: val(commit), model_sha256: orNull(val(model)) }, goal: goal.read(), sets: sets.read() }],
    done: (p) => location.assign(`projects/${encodeURIComponent(p.id)}`),
  });
}

// ---- the page ----
const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'Search projects', 'aria-label': 'Search projects', autocomplete: 'off', value: state.q });
const kinds = h('span', { class: 'rl-filters', id: 'f-kind', role: 'group', 'aria-label': 'Kind' });
const status = pick('f-status', [['', 'Any status'], ['open', 'Open'], ['concluded', 'Concluded']], { 'aria-label': 'Status' });
const count = h('span', { id: 'projects-count', role: 'status' });
const list = h('div', { id: 'projects-list' });
const view = viewSwitch({ page: 'workshop/projects', onChange: () => draw() });
const pane = h('section', { id: 'new-project-pane', 'aria-label': 'New project', hidden: true });
const openForm = click(h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'new-project-open', 'aria-expanded': 'false', 'aria-controls': 'new-project-pane' }, 'New project'), () => showForm(pane.hidden));
status.value = ['open', 'concluded'].includes(state.status) ? state.status : (state.status = '');
if (!(state.kind in KIND)) state.kind = '';

function showForm(on) {
  pane.hidden = !on;
  openForm.setAttribute('aria-expanded', String(on));
  if (on) pane.querySelector('#np-title')?.focus();
}
function change(what) {
  Object.assign(state, what);
  const query = new URLSearchParams(Object.entries(state).filter(([k, v]) => v !== DEFAULTS[k]));
  history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
  draw();
}
search.addEventListener('input', () => change({ q: search.value }));
status.addEventListener('change', () => change({ status: status.value }));

const words = (p) => [p.title, p.goal_measure, p.robot, p.environment].filter(Boolean).join(' ').toLowerCase();
const fits = (p, skip) => state.q.toLowerCase().split(/\s+/).every((w) => words(p).includes(w)) && (skip === 'kind' || !state.kind || p.kind === state.kind) && (!state.status || p.status === state.status);

function draw() {
  if (!answer) return;
  const all = answer.projects, shown = all.filter((p) => fits(p));
  const at = document.activeElement?.dataset?.focus;
  put(kinds, [['', { word: 'Everything', kind: null }], ...Object.entries(KIND)].map(([id, k]) => click(filterChip({ word: k.word, kind: k.kind, n: id ? all.filter((p) => p.kind === id && fits(p, 'kind')).length : null, on: state.kind === id, key: 'kind=' + id }), () => change({ kind: id }))));
  if (at) kinds.querySelector(`[data-focus="${CSS.escape(at)}"]`)?.focus();
  count.textContent = shown.length === all.length ? plural(all.length, 'project') : `${shown.length} of ${plural(all.length, 'project')}`;
  if (!all.length) return put(list, h('div', { id: 'projects-empty' }, empty('No projects yet', 'Start one with what goes wrong and what would prove it better.', click(h('button', { class: 'ui-btn', type: 'button' }, 'New project'), () => showForm(true)))));
  if (!shown.length) return put(list, empty('Nothing matches', 'No project has all of what is typed and chosen.', click(h('button', { class: 'ui-btn', type: 'button' }, 'Clear filters'), () => { search.value = status.value = ''; change({ ...DEFAULTS }); })));
  put(list, h('div', { class: view.view === 'grid' ? 'rl-grid' : 'rl-list', role: 'list', id: 'projects' }, shown.map((p) => entry(p, view.view === 'grid' ? 'tile' : 'row'))));
}

async function load() {
  try {
    const r = await api('projects');
    document.title = 'Projects · Workshop';
    pills([[r.projects.length, plural(r.projects.length, 'project').replace(/^\d+ /, '')]]);
    main.classList.add('wide', 'shelf');
    put(pane, newForm(r));
    pane.querySelector('details').open = true;
    put(main, h('h1', { class: 'sr' }, 'Projects'),
      h('div', { class: 'rl-tools', id: 'tools' }, search, kinds, status, h('span', { class: 'rl-right' }, view.el, openForm)), pane,
      r.problems.length ? h('div', { class: 'card', id: 'projects-problems' }, r.problems.map((p) => h('p', { class: 'error' }, badge('error', 'not listed'), ' ', h('span', { class: 'mono' }, p.id), ' ', p.reason))) : null,
      list, h('div', { class: 'inv-foot' }, count));
    answer = r;
    draw();
  } catch (e) { fail(main, e); }
}
load();
