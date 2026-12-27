// Sensors (RFC-0046 section 3.7, UXS-003): two tabs. Models is the list of the pages, `GET /sensors`: searched, filtered, sorted and paged by the API, one row a model with its
// picture, its kinds, its status and the units owned. Kinds is the catalog by kind, `GET /kinds`: the maturity columns, their reasons and the filter are the API's. A kind
// with no model page is one line, not a card; a reason every kind shares (recorded, simulated) is said once at the top. The view is kept in the address (history.replaceState).
import { api, badge, catalogTag, chipOf, click, dotWord, fail, h, icon, link, pageButtons, pills, plural, sensorHref, shell, table, unitHref, put } from './common.js';

const main = shell('Sensors', null, {
  real: 'the sensor pages of each catalog and the units file, read at each request',
  derived: 'what each kind has built or proved (live, recorded, simulated, benched), the API\'s from the kind table; each model\'s units owned, the order and the pages, the API\'s',
  notShown: 'the kinds with no model page, until Show every kind is on',
});
const COLUMNS = ['live', 'recorded', 'simulated', 'benched'];
const owned = h('input', { type: 'checkbox', id: 'owned' });
const everyKind = h('input', { type: 'checkbox', id: 'every-kind' });
const body = h('div', { id: 'kinds' });
let kseq = 0;

const dot = (m) => (m.value === true ? dotWord('ok', 'yes', { title: m.why }) : m.value === false ? dotWord('offline', 'not yet', { title: m.why }) : dotWord('unknown', 'unknown', { title: m.why }));
const line = (c, m) => h('li', { 'data-column': c }, h('span', null, c, ' ', dot(m)), h('span', { class: 'why' }, m.why));

// the columns whose answer and reason are the same for every kind and that are not a yes: said once, behind the "?" of the header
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

// what a row opens into: the card the kind had (what it means, why each light is what it is, what it carries, the drivers, its models and units)
function kindDetail(k, columns) {
  const models = k.models.length
    ? table(['Model', 'Status', 'Catalog', 'Maker', 'Driver', 'Furthest stage'], k.models.map((m) => [link(m.name, sensorHref(m.id)), h('span', { 'data-model-status': m.id }, badge(m.badge, m.status)), catalogTag(m.catalog), m.maker, m.driver ?? 'none named', badge('info', `${m.stage.n} of ${m.stage.of}: ${m.stage.name}`)]))
    : h('p', { class: 'muted' }, 'No model page for this kind yet.');
  return h('div', { class: 'kind-detail', 'data-kind-detail': k.kind },
    k.meaning ? h('p', { class: 'muted kind-meaning' }, k.meaning) : null,
    h('ul', { class: 'maturity', 'aria-label': `Maturity of ${k.kind}` }, columns.map((c) => line(c, k.maturity[c]))),
    h('p', { class: 'muted', 'data-offered-now': k.kind }, `Right now: ${k.offered_now.why}.`),
    parts(k),
    drivers(k),
    models,
    k.units.length ? h('div', { class: 'chips' }, h('span', { class: 'muted' }, 'Units:'), k.units.map((u) => h('a', { href: unitHref(u.label) }, badge(u.badge, u.label)))) : null);
}

const KIND_HEADS = ['Kind', 'Models', 'Units', 'Live', 'Recorded', 'Simulated', 'Benched', 'Drivers'];

// one row a kind: its short word with the icon and a chevron that opens the detail row under it; every number is the API's `counts`
function kindRows(k, columns, words) {
  const c = k.counts;
  const det = h('tr', { class: 'kind-more', hidden: true, 'data-kind-more': k.kind }, h('td', { colspan: KIND_HEADS.length }, kindDetail(k, columns)));
  const btn = h('button', { type: 'button', class: 'kind-open', 'aria-expanded': 'false', 'aria-label': `Details of ${k.short}`, title: k.kind }, icon(k.icon), k.short);
  click(btn, () => { const open = btn.getAttribute('aria-expanded') !== 'true'; btn.setAttribute('aria-expanded', String(open)); det.hidden = !open; });
  const models = c.models ? click(h('a', { href: 'sensors?kind=' + encodeURIComponent(k.kind), 'data-go-models': k.kind, title: 'Show the models of this kind' }, `${plural(c.models, 'model')} (${c.verified} verified)`),
    (e) => { e.preventDefault(); change({ kind: k.kind, status: '', catalog: '', maker: '', q: '' }, false, true); }) : h('span', { class: 'muted' }, '0 models');
  const cells = [btn, models, c.units ? plural(c.units, 'unit') : h('span', { class: 'muted' }, '0 units'), ...COLUMNS.map((col) => dot(k.maturity[col])),
    k.drivers.length ? h('span', { class: 'mono' }, k.drivers.map((d) => d.name).join(', ')) : h('span', { class: 'muted' }, 'none named')];
  return h('tbody', { 'data-kind-group': k.kind }, h('tr', { 'data-kind': k.kind }, cells.map((x, i) => h('td', { 'data-label': i ? KIND_HEADS[i] : null, class: i === 0 ? 'c-kindname' : null }, x))), det);
}


const DEFAULTS = { tab: 'models', q: '', kind: '', status: '', catalog: '', maker: '', sort: 'name', dir: 'asc', limit: '20', page: '1' };
const state = { ...DEFAULTS, ...Object.fromEntries([...new URLSearchParams(location.search)].filter(([k]) => k in DEFAULTS)) };
const FILTERS = ['kind', 'status', 'catalog', 'maker'];
const COLS = [['name', 'Model'], ['maker', 'Maker'], ['kind', 'Kinds'], ['status', 'Status'], ['catalog', 'Catalog'], ['units', 'Units'], ['driver', 'Driver']];
const STATUSES = ['verified', 'draft', 'retired'];
const PAGE_DOT = { ok: 'ok', unknown: 'warn', neutral: 'offline' };  // the API's badge for a page's status, drawn as a dot: a draft wants an action (warn), verified is ok, retired is grey
// an address the page did not write (a typo, an old bookmark) falls back to the default rather than asking the API for a value it refuses
if (!['models', 'kinds'].includes(state.tab)) state.tab = DEFAULTS.tab;
if (!['20', '50', '100'].includes(state.limit)) state.limit = DEFAULTS.limit;
if (!(state.sort in Object.fromEntries(COLS))) state.sort = DEFAULTS.sort;
if (!['asc', 'desc'].includes(state.dir)) state.dir = DEFAULTS.dir;
if (!/^[1-9][0-9]*$/.test(state.page)) state.page = DEFAULTS.page;
let mseq = 0;

const lab = (text, el, cls) => h('label', { class: cls }, h('span', null, text), el);
// the short word of a catalog for a chip or a pill; the folder is in Details and in the chip's tooltip. One other catalog is "other"; with several, each adds its folder's name
const catWord = (c, all) => (!c.startsWith('other:') ? c : all.filter((x) => x.startsWith('other:')).length > 1 ? 'other · ' + c.slice(6).split('/').filter(Boolean).pop() : 'other');

const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'name, maker, kind, driver', 'aria-label': 'Search models', autocomplete: 'off', value: state.q });
const kindSel = h('select', { class: 'ui-input', id: 'f-kind', 'aria-label': 'Kind' });
const catSel = h('select', { class: 'ui-input', id: 'f-catalog', 'aria-label': 'Catalog' });
const makerSel = h('select', { class: 'ui-input', id: 'f-maker', 'aria-label': 'Maker' });
const statusSeg = h('div', { class: 'seg', id: 'f-status', role: 'group', 'aria-label': 'Status' });
const clearAll = h('button', { class: 'ui-btn', type: 'button', id: 'clear', hidden: true }, 'Clear filters');
const sortSel = h('select', { class: 'ui-input', id: 'sort-select', 'aria-label': 'Sort by' }, COLS.map(([k, t]) => h('option', { value: k }, t)));
const sortDir = h('button', { class: 'ui-btn', type: 'button', id: 'sort-dir', 'aria-label': 'Reverse the order' });
const list = h('div', { id: 'models' });
const refused = h('div', { id: 'refused' });
const count = h('span', { id: 'count', role: 'status' });
const pager = h('nav', { class: 'pager', id: 'pager', 'aria-label': 'Pages' });
const sizeSel = h('select', { class: 'ui-input', id: 'limit', 'aria-label': 'Models per page' }, ['20', '50', '100'].map((n) => h('option', { value: n }, `${n} per page`)));
// "Catalogs: shared N · private N · Details": each catalog's count is the API's (`/catalogs`), a click on one is the catalog filter, Details opens the folders
const catLine = h('p', { class: 'sumline', id: 'cat-line', 'aria-label': 'Catalogs' });
const detailsBtn = click(h('button', { type: 'button', id: 'cat-details-btn', 'aria-expanded': 'false', 'aria-controls': 'catalogs' }, 'Details'), () => {
  const open = detailsBtn.getAttribute('aria-expanded') !== 'true';
  detailsBtn.setAttribute('aria-expanded', String(open));
  catalogsBox.hidden = !open;
});
const privateLine = h('p', { class: 'muted', id: 'private-folder' });
const catalogsBox = h('div', { id: 'catalogs', hidden: true });
const modelsPane = h('div', { id: 'models-pane', role: 'tabpanel', 'aria-labelledby': 'tab-models' });
const kindsPane = h('div', { id: 'kinds-pane', role: 'tabpanel', 'aria-labelledby': 'tab-kinds', hidden: true });
const tabCount = { models: h('small', null), kinds: h('small', null) };
const tabs = h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Sensors' },
  ...[['models', 'Models'], ['kinds', 'Kinds']].map(([k, t]) => click(h('button', { type: 'button', role: 'tab', id: 'tab-' + k, 'aria-controls': k + '-pane' }, t, ' ', tabCount[k]), () => show(k))));
let catalogsSeen = [];

function sync() {
  sizeSel.value = state.limit;
  sortSel.value = state.sort;
  sortDir.textContent = state.dir === 'asc' ? 'A to Z' : 'Z to A';
  const query = new URLSearchParams(Object.entries(state).filter(([k, v]) => v !== DEFAULTS[k]));
  history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
}

function change(patch, keepPage = false, toModels = false) {
  Object.assign(state, patch);
  if (!keepPage) state.page = '1';
  if (toModels) { search.value = state.q; show('models'); } else { loadModels(); drawCatLine(); }
}
const chip = chipOf(state, (patch) => change(patch));

search.addEventListener('input', () => change({ q: search.value }));
for (const [sel, key] of [[kindSel, 'kind'], [catSel, 'catalog'], [makerSel, 'maker']]) sel.addEventListener('change', () => change({ [key]: sel.value }));
sizeSel.addEventListener('change', () => change({ limit: sizeSel.value }));
sortSel.addEventListener('change', () => change({ sort: sortSel.value, dir: 'asc' }));
sortDir.addEventListener('click', () => change({ dir: state.dir === 'asc' ? 'desc' : 'asc' }));
clearAll.addEventListener('click', () => { search.value = ''; change({ q: '', kind: '', status: '', catalog: '', maker: '' }); });

function show(tab) {
  state.tab = tab;
  for (const k of ['models', 'kinds']) {
    document.getElementById('tab-' + k).setAttribute('aria-selected', String(k === tab));
    document.getElementById(k + '-pane').hidden = k !== tab;
  }
  sync();
  if (tab === 'kinds') loadKinds(); else loadModels();
}

function drawCatLine() {
  put(catLine, h('span', null, 'Catalogs:'), catalogsSeen.flatMap((c, i) => [i ? h('span', { class: 'sep', 'aria-hidden': 'true' }, '·') : null,
    click(h('button', { type: 'button', 'data-fk': `catalog=${c.catalog}`, 'aria-pressed': String(state.catalog === c.catalog), title: `Show only the ${c.catalog} catalog` }, c.word + ' ', h('b', { class: 'num' }, c.models)),
      () => change({ catalog: state.catalog === c.catalog ? '' : c.catalog }))]),
    h('span', { class: 'sep', 'aria-hidden': 'true' }, '·'), detailsBtn);
}

// a select whose options carry the count a choice gives (the API's facets_matching); the first, with no value, carries none
function drawSelect(sel, key, any, counts, say = (v) => v) {
  put(sel, h('option', { value: '' }, any), Object.entries(counts).map(([v, n]) => h('option', { value: v, disabled: n === 0 && v !== state[key] }, `${say(v)} (${n})`)));
  sel.value = state[key];
}

function drawFacets(r) {
  const m = r.facets_matching;
  drawSelect(kindSel, 'kind', 'all kinds', m.kind, (k) => r.kind_words[k]?.short ?? k);
  drawSelect(catSel, 'catalog', 'any catalog', m.catalog, (c) => catWord(c, Object.keys(m.catalog)));
  drawSelect(makerSel, 'maker', 'all makers', m.maker);
  const states = Object.keys(m.status).sort((a, b) => STATUSES.indexOf(a) - STATUSES.indexOf(b));
  put(statusSeg, chip('status', '', 'any status', null), states.map((s) => chip('status', s, s, m.status[s])));
  tabCount.models.textContent = r.total;
  tabCount.kinds.textContent = Object.keys(r.kind_words).length;
  clearAll.hidden = !(state.q || FILTERS.some((k) => state[k]));
}

const catalogDot = (c, all) => dotWord('neutral', catWord(c, all), { 'data-catalog': c, title: c.startsWith('other:') ? `Someone else's catalog (${c.slice(6)}): the Workshop only reads it` : c === 'private' ? 'Your own catalog: only you see this page' : "The repository's catalog: everyone sees this page" });

function modelRow(m, words, cats) {
  const kinds = m.kinds.map((k) => h('span', { class: 'kind-tag', title: k, 'data-kind': k }, words[k] ? icon(words[k].icon, 12) : null, words[k]?.short ?? k));
  const pic = m.pictures[0];
  return h('tr', { 'data-sensor': m.id },
    h('td', { 'data-label': 'Model', class: 'c-name' }, h('span', { class: 'sensor-cell' }, h('span', { class: 'thumb' }, pic ? h('img', { src: pic, alt: '', width: 24, height: 24, decoding: 'async' }) : null),
      h('span', { class: 'sensor-name', title: m.name }, link(m.name, sensorHref(m.id))))),
    h('td', { 'data-label': 'Maker', class: 'c-maker', title: m.maker }, m.maker),
    h('td', { 'data-label': 'Kinds', class: 'c-kind' }, kinds),
    h('td', { 'data-label': 'Status', class: 'c-status' }, dotWord(PAGE_DOT[m.badge] ?? 'unknown', m.status)),
    h('td', { 'data-label': 'Catalog', class: 'c-catalog' }, catalogDot(m.catalog, cats)),
    h('td', { 'data-label': 'Units', class: 'c-units' }, m.units ? h('a', { href: './?sensor=' + encodeURIComponent(m.id), title: 'Open My devices with the units of this model' }, plural(m.units, 'unit')) : h('span', { class: 'muted' }, '–')),
    h('td', { 'data-label': 'Driver', class: 'c-driver' }, m.driver ? h('span', { class: 'mono' }, m.driver) : h('span', { class: 'muted' }, 'none named')));
}

function sortHeader([key, text]) {
  const on = state.sort === key;
  return h('th', { scope: 'col', 'aria-sort': on ? (state.dir === 'asc' ? 'ascending' : 'descending') : 'none', 'data-col': key },
    click(h('button', { type: 'button', class: 'sort', 'data-focus': 'sort-' + key }, text), () => change(on ? { dir: state.dir === 'asc' ? 'desc' : 'asc' } : { sort: key, dir: 'asc' })));
}

function drawList(r) {
  put(refused, r.problems.map((p) => h('p', { class: 'error', role: 'alert' }, badge('error', 'page refused'), ` (${p.catalog}) ${p.folder}: ${p.reason}`)));
  if (!r.sensors.length) {
    return put(list, h('div', { class: 'empty' }, h('p', { class: 'muted' }, r.total ? 'No model matches.' : 'The catalogs hold no model.'),
      r.total ? h('p', { class: 'muted' }, 'Nothing has all of what is typed and chosen. ', click(h('button', { type: 'button', class: 'ui-btn' }, 'Clear filters'), () => clearAll.click())) : null));
  }
  const cats = Object.keys(r.facets.catalog);
  put(list, h('table', { class: 'list mod' }, h('thead', null, h('tr', null, COLS.map(sortHeader))), h('tbody', null, r.sensors.map((m) => modelRow(m, r.kind_words, cats)))));
}

function drawFoot(r) {
  count.textContent = `${r.matched ? r.offset + 1 : 0}–${r.offset + r.sensors.length} of ${plural(r.matched, 'model')}` + (r.matched < r.total ? ` (${r.total} listed)` : '');
  put(pager, r.pages > 1 ? pageButtons(r, (p) => change({ page: String(p) }, true)) : null);
  pager.hidden = r.pages <= 1;
}

async function loadModels() {
  const mine = ++mseq;
  sync();
  const query = new URLSearchParams({ sort: state.sort, dir: state.dir, limit: state.limit, offset: String((Number(state.page) - 1) * Number(state.limit)) });
  for (const k of ['q', ...FILTERS]) if (state[k]) query.set(k, state[k]);
  try {
    const r = await api('sensors?' + query);
    if (mine !== mseq) return;
    if (!r.sensors.length && r.matched && state.page !== String(r.pages)) { state.page = String(r.pages); return loadModels(); }  // the list shrank under a later page
    const focus = document.activeElement?.getAttribute?.('data-focus');
    drawFacets(r);
    drawList(r);
    drawFoot(r);
    if (focus) main.querySelector(`[data-focus="${focus}"]`)?.focus();
  } catch (e) { if (mine === mseq) fail(list, e); }
}

// the catalogs the Workshop reads and the path of each (RFC-0046 A3): the private one is where a new page goes
function catalogsTable(cats) {
  return table(['Catalog', 'Folder', 'Models', 'Note'], cats.catalogs.map((c) => [catalogTag(c.catalog), h('span', { class: 'mono', 'data-catalog-folder': c.catalog }, c.path), String(c.models),
    c.error ? h('span', { class: 'error', role: 'alert' }, badge('error', 'cannot read'), ` ${c.error}`) : c.default ? 'the default folder: set `catalog` in the installation file or --catalog to use another' : '']));
}

async function loadCatalogs() {
  try {
    const cats = await api('catalogs');
    const all = cats.catalogs.map((x) => x.catalog);
    catalogsSeen = cats.catalogs.map((c) => ({ catalog: c.catalog, word: catWord(c.catalog, all), models: c.models }));
    pills(catalogsSeen.map((c) => [c.models, c.word]));
    drawCatLine();
    const priv = cats.catalogs.find((c) => c.catalog === 'private');
    put(privateLine, priv ? ['Your private catalog is ', h('span', { class: 'mono', 'data-catalog-path': 'private' }, priv.path), priv.models ? ': a page you write goes there, and only you see it.'
      : [' and holds no page yet: a page for a sensor the shared catalog lacks goes in ', h('span', { class: 'mono', 'data-catalog-sensors': 'private' }, priv.sensors + '/<id>/sensor.json'), ', and only you see it.']] : 'No private catalog is set.');
    put(catalogsBox, privateLine, h('p', { class: 'muted' }, 'Where a page lives decides who sees it: the shared catalog is the repository\'s, the private one is yours alone.'), catalogsTable(cats));
  } catch (e) { fail(catalogsBox, e); catalogsBox.hidden = false; }
}

async function loadKinds() {
  const mine = ++kseq;
  try {
    const r = await api('kinds' + (owned.checked ? '?owned=1' : ''));
    if (mine !== kseq) return;
    const said = shared(r.kinds);
    const columns = COLUMNS.filter((c) => !said.includes(c));
    const shown = everyKind.checked ? r.kinds : r.kinds.filter((k) => k.models.length);
    const empty = r.kinds.filter((k) => !k.models.length);
    sameBox.hidden = sameBox.hidden || !said.length;
    sameBtn.hidden = !said.length;
    put(sameBox, said.length ? [h('h2', null, 'For every kind'), h('ul', { class: 'maturity', 'aria-label': 'What holds for every kind' }, said.map((c) => line(c, r.kinds[0].maturity[c])))] : null);
    put(body,
      r.problems.map((p) => h('p', { class: 'error', role: 'alert' }, badge('error', 'page refused'), ` (${p.catalog}) ${p.folder}: ${p.reason}`)),
      shown.length ? h('table', { class: 'list kinds' }, h('thead', null, h('tr', null, KIND_HEADS.map((t) => h('th', { scope: 'col' }, t)))), shown.map((k) => kindRows(k, columns)))
        : h('p', { class: 'muted pad' }, r.kinds.length ? 'No kind has a model page yet.' : 'You own no unit of any kind yet.'),
      !everyKind.checked && empty.length ? h('p', { class: 'muted', id: 'empty-kinds' }, `No model page yet for: ${empty.map((k) => k.kind).join(', ')}.`) : null);
  } catch (e) { fail(body, e); }
}

owned.addEventListener('change', loadKinds);
everyKind.addEventListener('change', loadKinds);
const sameBox = h('section', { class: 'card', id: 'all-kinds', hidden: true });
const sameBtn = click(h('button', { type: 'button', class: 'help', 'aria-expanded': 'false', 'aria-controls': 'all-kinds', 'aria-label': 'What holds for every kind', hidden: true }, '?'), () => {
  const open = sameBtn.getAttribute('aria-expanded') !== 'true';
  sameBtn.setAttribute('aria-expanded', String(open));
  sameBox.hidden = !open;
});

main.classList.add('wide');
put(main, h('div', { class: 'pagehead' }, h('h1', null, 'Sensors'), catLine), catalogsBox, tabs, modelsPane, kindsPane);
put(modelsPane,
  h('div', { class: 'inv-bar' }, search, kindSel, catSel, makerSel, h('div', { class: 'fgroup' }, h('span', { class: 'flabel' }, 'Status'), statusSeg), clearAll, h('span', { class: 'sortbox' }, lab('Sort', sortSel), sortDir)),
  refused, list,
  h('div', { class: 'inv-foot' }, count, h('span', { class: 'grow' }), sizeSel, pager));
put(kindsPane, h('div', { class: 'toolbar kinds-bar' }, h('h2', null, 'Kinds'), sameBtn, h('span', { class: 'grow' }), h('label', { class: 'check' }, owned, 'Kinds I own'), h('label', { class: 'check' }, everyKind, 'Show every kind, those with no model page too')), sameBox, body);
loadCatalogs();
show(state.tab);
