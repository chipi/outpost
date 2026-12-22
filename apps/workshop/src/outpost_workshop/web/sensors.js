// Sensors (RFC-0046 section 3.7): the catalog by kind, from `GET /kinds`. The maturity columns, their reasons and the filter are the API's. A kind with no
// model page is one line, not a card; a reason every kind shares (recorded, simulated) is said once at the top, not under each card.
import { api, badge, catalogTag, fail, h, link, pills, sensorHref, shell, table, unitHref, put } from './common.js';

const main = shell('Sensors', null, {
  real: 'the sensor pages of each catalog and the units file, read at each request',
  derived: 'what each kind has built or proved (live, recorded, simulated, benched), the API\'s from the kind table',
  notShown: 'the kinds with no model page, until Show every kind is on',
});
const COLUMNS = ['live', 'recorded', 'simulated', 'benched'];
const owned = h('input', { type: 'checkbox', id: 'owned' });
const everyKind = h('input', { type: 'checkbox', id: 'every-kind' });
const body = h('div', { id: 'kinds' });
let seq = 0;

const dot = (m) => m.value === true ? badge('ok', 'yes') : m.value === false ? badge('neutral', 'not yet') : badge('unknown', 'unknown');
const line = (c, m) => h('li', { 'data-column': c }, h('span', null, c, ' ', dot(m)), h('span', { class: 'why' }, m.why));

// the columns whose answer and reason are the same for every kind and that are not a yes: said once
function shared(kinds) {
  return COLUMNS.filter((c) => kinds.length > 1 && kinds[0].maturity[c].value !== true
    && kinds.every((k) => k.maturity[c].value === kinds[0].maturity[c].value && k.maturity[c].why === kinds[0].maturity[c].why));
}

// the drivers that read a kind (RFC-0046 section 3.7): installed or not, its SDK present or not, as the running readers say (`outpost-sensor drivers`, asked of each by `drivers.list`)
function drivers(k) {
  const state = (d) => d.status === 'ok' ? badge('ok', 'installed, SDK present') : d.status === 'not installed' || d.status === 'unknown' ? badge(d.status === 'unknown' ? 'unknown' : 'warn', d.status)
    : badge('warn', d.status);
  return h('div', { class: 'kind-drivers', 'data-drivers-of': k.kind },
    h('h3', null, 'Drivers that read it'),
    k.drivers.length ? table(['Driver', 'State', 'Where'], k.drivers.map((d) => [h('span', { class: 'mono' }, d.name), state(d),
      d.readers.length ? d.readers.map((r) => `${r.reader}: ${r.status}${r.detail ? ` (${r.detail})` : ''}`).join('; ') : d.detail]))
      : h('p', { class: 'muted' }, k.drivers_why ? `Not known: ${k.drivers_why}.` : 'No running reader has a driver for it.'),
    h('p', { class: 'muted' }, 'Separate-program and generic drivers (RFC-0046 BYO-5, BYO-6) are not built.'));
}

const PARTS = [['message', 'Message shape and channels'], ['viewer_panel', 'Viewer panel'], ['simulator_adapter', 'Simulator adapter'], ['benches', 'Standard benches'], ['conformance_test', 'Conformance test']];

// what the kind table says each kind carries (RFC-0046 section 3.2): built, with where, or "not built" with why; nothing here is written in the page
function parts(k) {
  return h('details', { class: 'kind-parts', 'data-parts-of': k.kind }, h('summary', null, 'What this kind carries'),
    h('dl', { class: 'facts' }, PARTS.flatMap(([key, label]) => {
      const p = k.parts[key];
      return [h('dt', null, label), h('dd', { 'data-part': key, 'data-state': p.state },
        p.state === 'built' ? [badge('ok', 'built'), ' ', p.what, ' ', h('span', { class: 'mono muted' }, p.where)] : [badge('neutral', 'not built'), ' ', p.what === 'not built' ? p.why : `${p.what}: ${p.why}`])];
    })),
    k.in_runfile ? null : h('p', { class: 'muted' }, 'Not yet a kind in runfile: the Workshop holds it before runfile does (RFC-0046 section 3.2), and a page of it is accepted here that runfile would refuse.'));
}

function kindCard(k, columns) {
  const models = k.models.length
    ? table(['Model', 'Status', 'Catalog', 'Maker', 'Driver', 'Furthest stage'], k.models.map((m) => [link(m.name, sensorHref(m.id)), h('span', { 'data-model-status': m.id }, badge(m.badge, m.status)), catalogTag(m.catalog), m.maker, m.driver ?? 'none named', badge('info', `${m.stage.n} of ${m.stage.of}: ${m.stage.name}`)]))
    : h('p', { class: 'muted' }, 'No model page for this kind yet.');
  return h('section', { class: 'card', 'data-kind': k.kind },
    h('header', null, h('h2', null, k.kind), h('span', { class: 'muted' }, `${k.models.length} models (${k.models.filter((m) => m.status === 'verified').length} verified), ${k.units.length} units`)),
    k.meaning ? h('p', { class: 'muted kind-meaning' }, k.meaning) : null,
    h('ul', { class: 'maturity', 'aria-label': `Maturity of ${k.kind}` }, columns.map((c) => line(c, k.maturity[c]))),
    h('p', { class: 'muted', 'data-offered-now': k.kind }, `Right now: ${k.offered_now.why}.`),
    parts(k),
    drivers(k),
    models,
    k.units.length ? h('div', { class: 'chips' }, h('span', { class: 'muted' }, 'Units:'), k.units.map((u) => h('a', { href: unitHref(u.label) }, badge(u.badge, u.label)))) : null);
}

// the catalogs the Workshop reads and the path of each (RFC-0046 A3): the private one is where a new page goes
function catalogsCard(cats) {
  return h('section', { class: 'card', id: 'catalogs' }, h('h2', null, 'Catalogs'),
    h('p', { class: 'muted' }, 'Where a page lives decides who sees it: the shared catalog is the repository\'s, the private one is yours alone.'),
    table(['Catalog', 'Folder', 'Models', 'Note'], cats.catalogs.map((c) => [catalogTag(c.catalog), h('span', { class: 'mono', 'data-catalog-path': c.catalog }, c.path), String(c.models),
      c.error ? h('span', { class: 'error', role: 'alert' }, badge('error', 'cannot read'), ` ${c.error}`) : c.default ? 'the default folder: set `catalog` in the installation file or --catalog to use another' : ''])));
}

async function load() {
  const mine = ++seq;
  try {
    const [r, cats] = await Promise.all([api('kinds' + (owned.checked ? '?owned=1' : '')), api('catalogs')]);
    if (mine !== seq) return;
    pills(cats.catalogs.map((c) => [c.models, `models, ${c.catalog}`]));
    const said = shared(r.kinds);
    const columns = COLUMNS.filter((c) => !said.includes(c));
    const shown = everyKind.checked ? r.kinds : r.kinds.filter((k) => k.models.length);
    const empty = r.kinds.filter((k) => !k.models.length);
    put(body, catalogsCard(cats),
      r.problems.map((p) => h('p', { class: 'error', role: 'alert' }, badge('error', 'page refused'), ` (${p.catalog}) ${p.folder}: ${p.reason}`)),
      said.length ? h('section', { class: 'card', id: 'all-kinds' }, h('h2', null, 'For every kind'),
        h('ul', { class: 'maturity', 'aria-label': 'What holds for every kind' }, said.map((c) => line(c, r.kinds[0].maturity[c])))) : null,
      shown.length ? shown.map((k) => kindCard(k, columns)) : h('p', { class: 'muted' }, r.kinds.length ? 'No kind has a model page yet.' : 'You own no unit of any kind yet.'),
      !everyKind.checked && empty.length ? h('p', { class: 'muted', id: 'empty-kinds' }, `No model page yet for: ${empty.map((k) => k.kind).join(', ')}.`) : null);
  } catch (e) { fail(body, e); }
}

owned.addEventListener('change', load);
everyKind.addEventListener('change', load);
put(main, h('h1', null, 'Supported sensors, by kind'),
  h('div', { class: 'toolbar' }, h('label', { class: 'check' }, owned, 'Kinds I own'), h('label', { class: 'check' }, everyKind, 'Show every kind, those with no model page too')), body);
load();
