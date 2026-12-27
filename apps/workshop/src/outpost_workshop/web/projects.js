// Projects (RFC-0059, P1): the list of training projects and the form that makes one. The API's list is drawn as it is (ADR-0005): the status words, the counts and the
// outcome are its, never worked out here. A project is a record of why a training was run, what was tried and how it ended; nothing here launches or scores.
import { api, badge, fail, h, pills, plural, put, shell } from './common.js';
import { goalFields, setsFields } from './projectgoal.js';
import { day, field, form, orNull, pick, text, area, val, concluded } from './projectkit.js';

const main = shell('Projects', null, {
  real: 'each project as its event file says, read at each request',
  derived: 'the lock\'s hash, whether a score is comparable with the baseline\'s commit, the counts: the API\'s',
  notShown: 'launching, scoring and the decision rule\'s verdict: not built yet, so a project shows counts only',
});

function card(p) {
  const broken = !p.chain.ok;
  const where = [p.kind === 'policy' ? 'Robot policy' : 'Vision model', p.robot, p.environment].filter(Boolean).join(' · ');
  return h('a', { class: 'pcard card', href: `projects/${encodeURIComponent(p.id)}`, 'data-project': p.id },
    h('header', null, h('strong', { class: 'ptitle' }, p.title), broken ? badge('error', 'history broken')
      : p.status === 'concluded' ? concluded(p.outcome) : badge('info', 'open')),
    h('span', { class: 'muted' }, where), h('span', null, plural(p.attempts, 'attempt'), ', goal ', p.locked ? (p.amended ? `locked, amended ${p.amended}x` : 'locked') : 'not locked yet'),
    h('span', { class: 'muted' }, 'updated ', day(p.updated_at)));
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

async function load() {
  try {
    const r = await api('projects');
    document.title = 'Projects · Workshop';
    pills([[r.projects.length, plural(r.projects.length, 'project').replace(/^\d+ /, '')]]);
    put(main, h('header', { class: 'pagehead' }, h('h1', null, 'Projects'), h('span', { class: 'muted', id: 'projects-count' }, plural(r.projects.length, 'project'))),
      h('p', { class: 'muted' }, 'Each one starts with a problem and ends with a conclusion. It keeps every attempt, its one change and its counts.'),
      newForm(r),
      r.problems.length ? h('div', { class: 'card', id: 'projects-problems' }, r.problems.map((p) => h('p', { class: 'error' }, badge('error', 'not listed'), ' ', h('span', { class: 'mono' }, p.id), ' ', p.reason))) : null,
      r.projects.length ? h('div', { class: 'pcards', id: 'projects' }, r.projects.map(card)) : h('div', { class: 'empty', id: 'projects-empty' }, h('p', null, 'No projects yet.'), h('p', { class: 'why' }, 'Make one above: say what is wrong and what would prove it better.')));
  } catch (e) { fail(main, e); }
}
load();
