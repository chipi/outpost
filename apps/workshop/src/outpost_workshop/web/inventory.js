// Inventory (PRD-007 FR1): the units, searched, faceted, sorted and paged by the API (`GET /units`), drawn here. The counts on the chips, the order, the page and
// the Live words are the API's; this file turns clicks into a query and the answer into elements. The view is kept in the address (history.replaceState).
import { api, badge, chipOf, click, fail, h, icon, link, pageButtons, pills, plural, readerStart, shell, sensorHref, unitHref, put } from './common.js';

const main = shell('Inventory', null, {
  real: 'the units file and the sensor pages, read at each request; the readers, asked every few seconds in the background',
  derived: 'each unit\'s status and Live word, the facet counts, the order and the pages, the API\'s, never worked out here',
  notShown: 'whether a device is plugged in this second (the Live column is the readers\' last answer; Discover asks them now)',
});

const DEFAULTS = { q: '', kind: '', maker: '', where: '', status: '', sensor: '', sort: 'label', dir: 'asc', limit: '20', page: '1' };
const state = { ...DEFAULTS, ...Object.fromEntries([...new URLSearchParams(location.search)].filter(([k]) => k in DEFAULTS)) };
const FILTERS = ['kind', 'maker', 'where', 'status', 'sensor'];
const COLUMNS = [['label', 'Label'], ['sensor', 'Sensor'], ['maker', 'Maker'], ['kind', 'Kind'], ['where', 'Where'], ['since', 'Since'], ['live', 'Live'], ['status', 'Status']];
const STATUSES = ['ok', 'unsure', 'broken', 'problem'];
// an address the page did not write (a typo, an old bookmark) falls back to the default rather than asking the API for a value it refuses
if (!['20', '50', '100'].includes(state.limit)) state.limit = DEFAULTS.limit;
if (!(state.sort in Object.fromEntries(COLUMNS))) state.sort = DEFAULTS.sort;
if (!['asc', 'desc'].includes(state.dir)) state.dir = DEFAULTS.dir;
if (!/^[1-9][0-9]*$/.test(state.page)) state.page = DEFAULTS.page;
const POLL_MS = 5000;
let seq = 0;
let last = null;
let lastKey = '';
let arrived = 0;

const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'label, sensor, maker, serial, place', 'aria-label': 'Search units', autocomplete: 'off', value: state.q });
const kindChips = h('div', { class: 'fchips', id: 'f-kind', role: 'group', 'aria-label': 'Kind' });
const statusSeg = h('div', { class: 'seg', id: 'f-status', role: 'group', 'aria-label': 'Status' });
const makerSel = h('select', { class: 'ui-input', id: 'f-maker', 'aria-label': 'Maker' });
const whereSel = h('select', { class: 'ui-input', id: 'f-where', 'aria-label': 'Where' });
const sensorChip = h('span', { class: 'sensor-filter', id: 'f-sensor', hidden: true });
const clearAll = h('button', { class: 'ui-btn', type: 'button', id: 'clear', hidden: true }, 'Clear filters');
const sortSel = h('select', { class: 'ui-input', id: 'sort-select', 'aria-label': 'Sort by' }, COLUMNS.map(([k, t]) => h('option', { value: k }, t)));
const sortDir = h('button', { class: 'ui-btn', type: 'button', id: 'sort-dir', 'aria-label': 'Reverse the order' });
const list = h('div', { id: 'units' });
const count = h('span', { id: 'count', role: 'status' });
const checked = h('span', { id: 'checked', class: 'muted' });
const pager = h('nav', { class: 'pager', id: 'pager', 'aria-label': 'Pages' });
const sizeSel = h('select', { class: 'ui-input', id: 'limit', 'aria-label': 'Units per page' }, ['20', '50', '100'].map((n) => h('option', { value: n }, `${n} per page`)));

const lab = (text, el, cls) => h('label', { class: cls }, h('span', null, text), el);
main.classList.add('wide');
put(main,
  h('h1', null, 'Inventory'),
  h('div', { class: 'inv-bar' }, lab('Search', search, 'grow'), lab('Maker', makerSel), lab('Where', whereSel), sensorChip, clearAll, h('span', { class: 'sortbox' }, lab('Sort', sortSel), sortDir)),
  h('div', { class: 'inv-facets' }, h('div', { class: 'fgroup' }, h('span', { class: 'flabel' }, 'Kind'), kindChips), h('div', { class: 'fgroup' }, h('span', { class: 'flabel' }, 'Status'), statusSeg)),
  list,
  h('div', { class: 'inv-foot' }, count, checked, h('span', { class: 'grow' }), sizeSel, pager));

function sync() {
  sizeSel.value = state.limit;
  sortSel.value = state.sort;
  sortDir.textContent = state.dir === 'asc' ? 'A to Z' : 'Z to A';
  const query = new URLSearchParams(Object.entries(state).filter(([k, v]) => v !== DEFAULTS[k]));
  history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
}

function change(patch, keepPage = false) {
  Object.assign(state, patch);
  if (!keepPage) state.page = '1';
  load();
}

search.addEventListener('input', () => change({ q: search.value }));
makerSel.addEventListener('change', () => change({ maker: makerSel.value }));
whereSel.addEventListener('change', () => change({ where: whereSel.value }));
sizeSel.addEventListener('change', () => change({ limit: sizeSel.value }));
sortSel.addEventListener('change', () => change({ sort: sortSel.value, dir: 'asc' }));
sortDir.addEventListener('click', () => change({ dir: state.dir === 'asc' ? 'desc' : 'asc' }));
clearAll.addEventListener('click', () => { search.value = ''; change({ q: '', kind: '', maker: '', where: '', status: '', sensor: '' }); });

const chip = chipOf(state, (patch) => change(patch));

function drawFacets(r) {
  const m = r.facets_matching;
  put(kindChips, chip('kind', '', 'all kinds', null), Object.entries(m.kind).map(([k, n]) => chip('kind', k, r.kind_words[k]?.short ?? k, n, { icon: r.kind_words[k] ? icon(r.kind_words[k].icon) : null, title: k })));
  const states = Object.keys(m.status).sort((a, b) => STATUSES.indexOf(a) - STATUSES.indexOf(b));
  put(statusSeg, chip('status', '', 'any status', null), states.map((s) => chip('status', s, s, m.status[s])));
  for (const [sel, key, any] of [[makerSel, 'maker', 'all makers'], [whereSel, 'where', 'anywhere']]) {
    put(sel, h('option', { value: '' }, any), Object.entries(m[key]).map(([v, n]) => h('option', { value: v, disabled: n === 0 && v !== state[key] }, `${v.replaceAll('_', ' ')} (${n})`)));
    sel.value = state[key];
  }
  clearAll.hidden = !(state.q || FILTERS.some((k) => state[k]));
  sensorChip.hidden = !state.sensor;
  put(sensorChip, state.sensor ? [h('span', { class: 'muted' }, 'Sensor '), h('b', null, state.sensor), click(h('button', { class: 'ui-btn ui-btn--icon', type: 'button', 'aria-label': 'Remove the sensor filter' }, '×'), () => change({ sensor: '' }))] : null);
}

const LIVE = {
  live: ['live', 'live', 'its reader has its serial now'],
  stale: ['stale', 'stale', 'its reader has it, and the unit record differs from the device (firmware or calibration)'],
  no_reader: ['neutral', 'no reader', 'no reader has a device with its serial'],
  offline: ['offline', 'offline', 'a reader did not answer, so a device with its serial may be behind it'],
};

function liveCell(u) {
  const e = LIVE[u.live];
  return e ? h('span', { title: e[2], 'data-live': u.live }, badge(e[0], e[1])) : h('span', { class: 'muted', 'data-live': 'unchecked', title: 'the readers have not been checked yet' }, '–');
}

function sensorCell(u) {
  if (!u.sensor_name) return h('span', null, u.sensor ?? 'none named', ' ', h('span', { class: 'why' }, '(no page)'));
  const pic = u.pictures[0];
  return h('span', { class: 'sensor-cell' }, h('span', { class: 'thumb' }, pic ? h('img', { src: pic, alt: '', width: 36, height: 24, loading: 'lazy', decoding: 'async' }) : null),
    h('span', { class: 'sensor-name', title: u.sensor_name }, link(u.sensor_name, sensorHref(u.sensor)), u.sensor_status !== 'draft' ? [' ', h('span', { 'data-sensor-status': u.sensor }, badge(u.sensor_badge, u.sensor_status))] : null));
}

function row(u, words) {
  const kinds = u.kinds.map((k) => h('span', { class: 'kind-tag', title: k, 'data-kind': k }, words[k] ? icon(words[k].icon, 12) : null, words[k]?.short ?? k));
  return h('tr', { 'data-unit': u.label },
    h('td', { 'data-label': 'Label', class: 'c-label' }, link(u.label, unitHref(u.label))),
    h('td', { 'data-label': 'Sensor', class: 'c-sensor' }, sensorCell(u)),
    h('td', { 'data-label': 'Maker', class: 'c-maker', title: u.maker }, u.maker ?? ''),
    h('td', { 'data-label': 'Kind', class: 'c-kind' }, kinds),
    h('td', { 'data-label': 'Where', class: 'c-where', title: u.where }, u.where),
    h('td', { 'data-label': 'Since', class: 'c-since' }, u.since ?? ''),
    h('td', { 'data-label': 'Live', class: 'c-live' }, liveCell(u)),
    h('td', { 'data-label': 'Status', class: 'c-status', title: u.problems.join('\n') || null }, badge(u.badge, u.problems.length ? 'problem' : u.status)));
}

function sortHeader([key, text]) {
  const on = state.sort === key;
  return h('th', { scope: 'col', 'aria-sort': on ? (state.dir === 'asc' ? 'ascending' : 'descending') : 'none', 'data-col': key },
    click(h('button', { type: 'button', class: 'sort', 'data-focus': 'sort-' + key }, text), () => change(on ? { dir: state.dir === 'asc' ? 'desc' : 'asc' } : { sort: key, dir: 'asc' })));
}

// First run: the installation is new while the units file holds no unit. Each step's mark is the API's: a reader is named when /drivers says it is configured, and a unit
// is added when /units has one (so, here, never: the panel is the empty list's). The answer is asked once a page load; a reader is not probed at the poll's pace.
let configured = null;

function getStarted(slot) {
  (configured ??= api('drivers')).then((d) => {
    const steps = [
      [d.configured, 'Name a reader in the installation', d.configured ? h('p', { class: 'why' }, link('Drivers', 'drivers'), ' lists it and what it offers.') : readerStart()],
      [false, 'Add a unit', h('p', { class: 'why' }, link('Discover', 'discover'), ' lists what a reader sees: give a device a label and a place, and it is in the inventory.')],
    ];
    put(slot, h('h2', null, 'Get started'),
      h('ol', { class: 'gs-steps' }, steps.map(([done, title, body], i) => h('li', { class: 'gs-step', 'data-step': String(i + 1), 'data-done': String(done) },
        h('span', { class: 'gs-n', 'aria-hidden': 'true' }, done ? '\u2713' : String(i + 1)),
        h('div', { class: 'gs-body' }, h('b', null, title, done ? h('span', { class: 'why' }, ' \u00b7 done') : null), body)))));
  }).catch((e) => { configured = null; fail(slot, e); });
}

function drawTable(r) {
  if (!r.units.length) {
    if (r.total) {
      return put(list, h('div', { class: 'empty' }, h('p', { class: 'muted' }, 'No unit matches.'),
        h('p', { class: 'muted' }, 'Nothing has all of what is typed and chosen. ', click(h('button', { type: 'button', class: 'ui-btn' }, 'Clear filters'), () => clearAll.click()))));
    }
    const slot = h('section', { class: 'gs', id: 'get-started', 'aria-label': 'Get started' });
    put(list, h('div', { class: 'empty' }, h('p', { class: 'muted' }, 'The units file holds no unit.')), slot);
    return getStarted(slot);
  }
  put(list, h('table', { class: 'list inv' }, h('thead', null, h('tr', null, COLUMNS.map(sortHeader))), h('tbody', null, r.units.map((u) => row(u, r.kind_words)))));
}

function drawFoot(r) {
  count.textContent = `${r.matched ? r.offset + 1 : 0}–${r.offset + r.units.length} of ${plural(r.matched, 'unit')}` + (r.matched < r.total ? ` (${r.total} in the file)` : '');
  put(pager, r.pages > 1 ? pageButtons(r, (p) => change({ page: String(p) }, true)) : null);
  pager.hidden = r.pages <= 1;
}

function drawChecked() {
  if (!last) return;
  const age = last.checked_age_s;
  checked.textContent = age === null ? (last.units.every((u) => u.live === 'no_reader') ? 'Live: no reader configured' : 'Live: not checked yet')
    : `Live: checked ${Math.round(age + (Date.now() - arrived) / 1000)} s ago`;
}

function draw(r, quiet) {
  const key = JSON.stringify({ ...r, checked_age_s: 0 });
  last = r;
  arrived = Date.now();
  if (quiet && key === lastKey) return drawChecked();  // a poll that found nothing new leaves the table, and the focus in it, alone
  lastKey = key;
  const focus = document.activeElement?.getAttribute?.('data-focus');
  pills([[r.total, r.total === 1 ? 'unit' : 'units']]);
  drawFacets(r);
  drawTable(r);
  drawFoot(r);
  drawChecked();
  if (focus) main.querySelector(`[data-focus="${focus}"]`)?.focus();
}

async function load(quiet = false) {
  const mine = ++seq;
  sync();
  const query = new URLSearchParams({ sort: state.sort, dir: state.dir, limit: state.limit, offset: String((Number(state.page) - 1) * Number(state.limit)) });
  for (const k of ['q', ...FILTERS]) if (state[k]) query.set(k, state[k]);
  try {
    const r = await api('units?' + query);
    if (mine !== seq) return;
    if (!r.units.length && r.matched && state.page !== String(r.pages)) { state.page = String(r.pages); return load(); }  // the list shrank under a later page
    draw(r, quiet);
  } catch (e) { if (mine === seq) fail(list, e); }
}

// the Live words are the readers' last check, which the Workshop renews every few seconds: the page asks again at that pace, and not while it is hidden
setInterval(() => { if (!document.hidden) load(true); }, POLL_MS);
setInterval(drawChecked, 1000);
load();
