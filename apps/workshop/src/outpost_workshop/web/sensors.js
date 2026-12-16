// Sensors (RFC-0046 section 3.7): the catalog by kind, from `GET /kinds`. The maturity columns, their reasons and the filter are the API's.
import { api, badge, fail, h, link, sensorHref, shell, table, unitHref, put } from './common.js';

const main = shell('Sensors');
const COLUMNS = ['live', 'recorded', 'simulated', 'benched'];
const owned = h('input', { type: 'checkbox', id: 'owned' });
const body = h('div', { id: 'kinds' });
let seq = 0;

const dot = (m) => m.value === true ? badge('ok', 'yes') : m.value === false ? badge('neutral', 'not yet') : badge('unknown', 'unknown');

function kindCard(k) {
  const models = k.models.length
    ? table(['Model', 'Maker', 'Driver', 'Furthest stage'], k.models.map((m) => [link(m.name, sensorHref(m.id)), m.maker, m.driver ?? 'none named', badge('info', `${m.stage.n} of ${m.stage.of}: ${m.stage.name}`)]))
    : h('p', { class: 'muted' }, 'No model page for this kind yet.');
  return h('section', { class: 'card', 'data-kind': k.kind },
    h('header', null, h('h2', null, k.kind), h('span', { class: 'muted' }, `${k.models.length} models, ${k.units.length} units`)),
    h('ul', { class: 'maturity', 'aria-label': `Maturity of ${k.kind}` },
      COLUMNS.map((c) => h('li', { 'data-column': c }, h('span', null, c, ' ', dot(k.maturity[c])), h('span', { class: 'why' }, k.maturity[c].why)))),
    models,
    k.units.length ? h('div', { class: 'chips' }, h('span', { class: 'muted' }, 'Units:'), k.units.map((u) => h('a', { href: unitHref(u.label) }, badge(u.badge, u.label)))) : null);
}

async function load() {
  const mine = ++seq;
  try {
    const r = await api('/kinds' + (owned.checked ? '?owned=1' : ''));
    if (mine !== seq) return;
    put(body, 
      r.problems.map((p) => h('p', { class: 'error', role: 'alert' }, badge('error', 'page refused'), ` ${p.folder}: ${p.reason}`)),
      r.kinds.length ? r.kinds.map(kindCard) : h('p', { class: 'muted' }, 'You own no unit of any kind yet.'));
  } catch (e) { fail(body, e); }
}

owned.addEventListener('change', load);
put(main, h('h1', null, 'Supported sensors, by kind'),
  h('div', { class: 'toolbar' }, h('label', { class: 'check' }, owned, 'Kinds I own')), body);
load();
