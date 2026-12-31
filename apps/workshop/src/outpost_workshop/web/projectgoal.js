// The goal's and the test sets' form pieces (RFC-0059 sections 2 and 4.1), used to make a project, to edit its goal before the lock and to amend it after.
import { click, h } from './common.js';
import { field, num, orNull, pick, text, area, val } from './projectkit.js';

const DIRECTIONS = [['higher', 'higher is better'], ['lower', 'lower is better']];

export function goalFields(prefix, g = {}) {
  const rule = g.decision_rule || {};
  const measure = text(`${prefix}-measure`, { value: g.measure || '', placeholder: 'e.g. goals reached on the hard scenes' });
  const direction = pick(`${prefix}-direction`, DIRECTIONS);
  direction.value = g.direction || 'higher';
  const limits = area(`${prefix}-limits`, { rows: '3', placeholder: 'one limit a line, e.g. no more contacts than the baseline' });
  limits.value = (g.limits || []).join('\n');
  const runs = num(`${prefix}-runs`, rule.runs_per_scene ?? 3, 1, 20);
  const cands = num(`${prefix}-cands`, rule.candidates_per_set ?? 1, 1, 10);
  const note = area(`${prefix}-rule`, { rows: '2', placeholder: 'the rule in words, written before the first launch' });
  note.value = rule.text || '';
  return {
    nodes: [field('Main measure', measure), field('Direction', direction), field('Limits no attempt may break', limits, 'One a line. These are counts, not tests.'),
      field('Runs per scene', runs, 'Three is the default: one run per scene sees almost nothing.'), field('Candidates a deciding set may serve', cands, 'More than one makes each reading stricter.'),
      field('Decision rule, in words', note)],
    read: () => ({ measure: val(measure), direction: direction.value, limits: limits.value.split('\n').map((x) => x.trim()).filter(Boolean),
      decision_rule: { runs_per_scene: Number(runs.value), alpha: rule.alpha ?? 0.05, candidates_per_set: Number(cands.value), text: orNull(val(note)),
      ...(rule.good_enough ? { good_enough: rule.good_enough } : {}) } }),       // no field for it here: an edit keeps what the goal has
  };
}

const ROLE_WORDS = [['select_on', 'select_on: picks a checkpoint inside one attempt'], ['choose_on', 'choose_on: ranks the attempts'], ['must_hold', 'must_hold: checks what already works'], ['decide_on', 'decide_on: decides against the baseline']];

export function setsFields(prefix, sets = []) {
  const rows = h('div', { class: 'psets', id: `${prefix}-sets` });
  let k = 0;
  const add = (s = {}) => {
    const i = ++k;
    const name = text(`${prefix}-set-${i}-name`, { value: s.name || '' });
    const role = pick(`${prefix}-set-${i}-role`, ROLE_WORDS);
    role.value = s.role || 'choose_on';
    const scenes = num(`${prefix}-set-${i}-scenes`, s.scenes ?? '', 1, 1000000, { placeholder: 'scenes' });
    if (s.scenes == null) scenes.value = '';
    const row = h('div', { class: 'pset', 'data-set-row': '' }, field('Set', name), field('Role', role), field('Scenes (optional)', scenes),
      click(h('button', { class: 'ui-btn', type: 'button', 'aria-label': 'Remove this set' }, 'Remove'), () => row.remove()));
    row.read = () => ({ name: val(name), role: role.value, scenes: scenes.value === '' ? null : Number(scenes.value) });
    rows.append(row);
  };
  sets.forEach(add);
  return { nodes: [rows, click(h('button', { class: 'ui-btn', type: 'button', id: `${prefix}-add-set` }, 'Add a test set'), () => add())], read: () => [...rows.children].map((r) => r.read()) };
}
