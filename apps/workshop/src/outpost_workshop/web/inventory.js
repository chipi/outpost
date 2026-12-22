// Inventory (PRD-007 FR1): the units, searched and faceted by the API (`GET /units?q=&kind=&maker=&where=&status=`), drawn here.
import { api, badge, fail, h, link, pills, shell, sensorHref, table, unitHref, put } from './common.js';

const main = shell('Inventory', null, {
  real: 'the units file and the sensor pages, read at each request',
  derived: 'each unit\'s status and the facet counts, the API\'s, never worked out here',
  notShown: 'whether a device is plugged in now (Discover asks the readers)',
});
// each facet's own words for "no filter": a name made plural by an `s` reads wrong for 'where' and 'status'
const FACETS = [['kind', 'Kind', 'all kinds'], ['maker', 'Maker', 'all makers'], ['where', 'Where', 'anywhere'], ['status', 'Status', 'any status']];
const state = { q: '', kind: '', maker: '', where: '', status: '' };
let seq = 0;

const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'label, sensor, maker, serial, place', 'aria-label': 'Search units' });
const selects = Object.fromEntries(FACETS.map(([k, text]) => [k, h('select', { class: 'ui-input', id: 'f-' + k, 'aria-label': text })]));
const count = h('p', { class: 'muted', id: 'count', role: 'status' });
const list = h('div', { id: 'units' });

const toolbar = h('div', { class: 'toolbar' }, h('label', { class: 'grow' }, 'Search', search),
  FACETS.map(([k, text]) => h('label', null, text, selects[k])));

search.addEventListener('input', () => { state.q = search.value; load(); });
for (const [k] of FACETS) selects[k].addEventListener('change', () => { state[k] = selects[k].value; load(); });

function drawFacets(facets) {
  for (const [k, , any] of FACETS) {
    const keep = state[k];
    put(selects[k], h('option', { value: '' }, any),
      Object.entries(facets[k]).map(([v, n]) => h('option', { value: v, selected: v === keep }, `${v} (${n})`)));
  }
}

function draw(r) {
  count.textContent = `${r.units.length} of ${r.total} units`;
  pills([[r.total, 'units']]);
  if (!r.units.length) return put(list, h('p', { class: 'muted' }, r.total ? 'No unit matches.' : 'The units file holds no unit.'));
  put(list, table(['Label', 'Sensor', 'Maker', 'Kind', 'Where', 'Since', 'Status'], r.units.map((u) => [
    link(u.label, unitHref(u.label)),
    u.sensor_name ? h('span', null, link(u.sensor_name, sensorHref(u.sensor)), ' ', h('span', { 'data-sensor-status': u.sensor }, badge(u.sensor_badge, u.sensor_status))) : h('span', null, u.sensor ?? 'none named', ' ', h('span', { class: 'why' }, '(no page)')),
    u.maker ?? '',
    u.kinds.join(', '),
    u.where,
    u.since ?? '',
    h('span', null, badge(u.badge, u.problems.length ? 'problem' : u.status), u.problems.map((p) => h('div', { class: 'why' }, p))),
  ])));
}

async function load() {
  const mine = ++seq;
  const params = new URLSearchParams(Object.entries(state).filter(([, v]) => v));
  try {
    const r = await api('units' + (params.size ? '?' + params : ''));
    if (mine !== seq) return;
    if (!selects.kind.options.length) drawFacets(r.facets);
    draw(r);
  } catch (e) { fail(list, e); }
}

put(main, h('h1', null, 'Inventory'), toolbar, count, list);
load();
