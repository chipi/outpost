// My devices (PRD-007 FR1, the inventory): the units, searched, faceted, sorted and paged by the API (`GET /units`), drawn here. The counts on the chips, the order, the page and
// the Live words are the API's; this file turns clicks into a query and the answer into elements. The view is kept in the address (history.replaceState).
import { api, badge, click, dotWord, drawing, fail, h, icon, kindLook, kindOrder, link, pageButtons, pills, plural, shell, unitHref, put } from './common.js';
import { getStarted } from './getstarted.js';
import { empty, filterChip, item, viewSwitch } from '../lib/parts/parts.js';

const main = shell('My devices', null, {
  real: 'your devices and what the readers last said',
  derived: 'each device\'s state, and the counts',
  notShown: 'what was plugged in since the last check: Find devices asks now',
});

const DEFAULTS = { q: '', kind: '', maker: '', where: '', status: '', live: '', sensor: '', sort: 'label', dir: 'asc', limit: '20', page: '1' };
const state = { ...DEFAULTS, ...Object.fromEntries([...new URLSearchParams(location.search)].filter(([k]) => k in DEFAULTS)) };
const FILTERS = ['kind', 'maker', 'where', 'status', 'live', 'sensor'];
const COLUMNS = [['label', 'Name'], ['sensor', 'Sensor'], ['maker', 'Maker'], ['kind', 'Kind'], ['where', 'Place'], ['since', 'Since'], ['live', 'Connection'], ['status', 'Condition']];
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

const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'Search devices', title: 'label, sensor, maker, serial or place', 'aria-label': 'Search devices', autocomplete: 'off', value: state.q });
const kindChips = h('span', { class: 'rl-filters', id: 'f-kind', role: 'group', 'aria-label': 'Kind' });
const liveSel = h('select', { class: 'ui-input', id: 'f-live', 'aria-label': 'Connection' });
const statusSel = h('select', { class: 'ui-input', id: 'f-status', 'aria-label': 'Condition' });
const makerSel = h('select', { class: 'ui-input', id: 'f-maker', 'aria-label': 'Maker' });
const whereSel = h('select', { class: 'ui-input', id: 'f-where', 'aria-label': 'Place' });
const sensorChip = h('span', { class: 'sensor-filter', id: 'f-sensor', hidden: true });
const clearAll = h('button', { class: 'ui-btn', type: 'button', id: 'clear', hidden: true }, 'Clear filters');
const sortSel = h('select', { class: 'ui-input', id: 'sort-select', 'aria-label': 'Sort by' }, COLUMNS.map(([k, t]) => h('option', { value: k }, 'Sort by ' + t.toLowerCase())));
const sortDir = h('button', { class: 'ui-btn', type: 'button', id: 'sort-dir', 'aria-label': 'Reverse the order' });
const list = h('div', { id: 'units' });
const count = h('span', { id: 'count', role: 'status' });
const checked = h('span', { id: 'checked', class: 'muted' });
const pager = h('nav', { class: 'pager', id: 'pager', 'aria-label': 'Pages' });
const sizeSel = h('select', { class: 'ui-input', id: 'limit', 'aria-label': 'Devices per page' }, ['20', '50', '100'].map((n) => h('option', { value: n }, `${n} per page`)));
const started = h('section', { class: 'gs card', id: 'get-started', 'aria-label': 'Get started', hidden: true });
// what a small collection rarely needs is behind one button; an address that uses any of it opens the row
const more = h('div', { class: 'rl-tools', id: 'more', hidden: true }, liveSel, statusSel, makerSel, whereSel, sortSel, sortDir);
const moreBtn = click(h('button', { class: 'ui-btn', type: 'button', id: 'more-btn', 'aria-expanded': 'false', 'aria-controls': 'more' }, 'More filters'), () => showMore(more.hidden));
const view = viewSwitch({ page: 'workshop/devices', onChange: () => { if (last) drawList(last); } });

main.classList.add('wide', 'shelf');
put(main, h('h1', { class: 'sr' }, 'My devices'), started,
  h('div', { class: 'rl-tools', id: 'tools' }, search, kindChips, moreBtn, sensorChip, clearAll, h('span', { class: 'rl-right' }, view.el, h('a', { class: 'ui-btn ui-btn--primary', href: 'discover', id: 'find-devices' }, 'Find devices'))),
  more, list,
  h('div', { class: 'inv-foot' }, count, checked, h('span', { class: 'grow' }), sizeSel, pager));

function showMore(on) {
  more.hidden = !on;
  main.querySelector('#tools').dataset.more = String(on);
  moreBtn.setAttribute('aria-expanded', String(on));
}
showMore(['live', 'maker', 'where', 'status', 'sort', 'dir'].some((k) => state[k] !== DEFAULTS[k]));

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
clearAll.addEventListener('click', () => { search.value = ''; change({ q: '', kind: '', maker: '', where: '', status: '', live: '', sensor: '' }); });

const CONNECTION = { live: 'Live', stale: 'Changed since recorded', no_reader: 'Not connected', offline: 'Reader not answering' };
const CONDITION = { ok: 'Fine', unsure: 'Unsure', broken: 'Broken', problem: 'Has a problem' };

// a select of a facet: each value with the number of devices choosing it gives (the API's `facets_matching`)
function options(sel, key, any, counts, words = {}) {
  put(sel, h('option', { value: '' }, any), Object.entries(counts).map(([v, n]) => h('option', { value: v, disabled: n === 0 && v !== state[key] }, `${words[v] ?? v.replaceAll('_', ' ')} (${n})`)));
  sel.value = state[key];
}
liveSel.addEventListener('change', () => change({ live: liveSel.value }));
statusSel.addEventListener('change', () => change({ status: statusSel.value }));

function kindChip(id, look, n) {
  const on = state.kind === id;
  const b = click(filterChip({ word: look.word, kind: look.kind, n, on, key: 'kind=' + id }), () => change({ kind: on ? '' : id }));
  b.dataset.fk = 'kind=' + id;
  if (id) b.title = id;
  return b;
}

function drawFacets(r) {
  const m = r.facets_matching;
  kindChips.dataset.on = String(Boolean(state.kind));
  put(kindChips, kindChip('', { word: 'Everything', kind: null }, null), kindOrder(Object.keys(m.kind)).map((k) => kindChip(k, kindLook(k, r.kind_words), m.kind[k])));
  options(liveSel, 'live', 'Any connection', m.live, CONNECTION);
  options(statusSel, 'status', 'Any condition', Object.fromEntries(Object.keys(m.status).sort((a, b) => STATUSES.indexOf(a) - STATUSES.indexOf(b)).map((k) => [k, m.status[k]])), CONDITION);
  options(makerSel, 'maker', 'Any maker', m.maker);
  options(whereSel, 'where', 'Any place', m.where);
  clearAll.hidden = !(state.q || FILTERS.some((k) => state[k]));
  sensorChip.hidden = !state.sensor;
  put(sensorChip, state.sensor ? [h('span', { class: 'muted' }, 'Sensor '), h('b', null, state.sensor), click(h('button', { class: 'ui-btn ui-btn--icon', type: 'button', 'aria-label': 'Remove the sensor filter' }, '×'), () => change({ sensor: '' }))] : null);
}

// the one state a tile shows: a problem of the record first, then its condition, then what the readers last said
function tileState(u) {
  if (u.problems.length) return { status: 'error', word: 'Has a problem' };
  if (u.status === 'broken') return { status: 'error', word: 'Broken' };
  if (u.live === 'stale') return { status: 'stale', word: 'Changed since recorded' };
  if (u.live === 'live') return { status: 'live', word: 'Live' };
  if (u.status === 'unsure') return { status: 'warn', word: 'Unsure' };
  if (u.live === 'offline') return { status: 'offline', word: 'Reader not answering' };
  return u.live === 'no_reader' ? { status: 'offline', word: 'Not connected' } : { status: 'unknown', word: 'Not checked yet' };
}

function tile(u, words) {
  const e = item({ href: unitHref(u.label), id: u.label, name: u.label, line: u.sensor_name ?? (u.sensor ? `${u.sensor} (no page)` : 'No sensor named'), kinds: u.kinds.map((k) => kindLook(k, words)),
    picture: u.pictures[0] ? { src: u.pictures[0], ground: u.picture_ground } : words[u.kinds[0]] ? drawing(words[u.kinds[0]].icon) : null, state: tileState(u) });
  e.dataset.focus = 'unit=' + u.label;
  if (u.problems.length) e.title = u.problems.join('\n');
  return h('div', { role: 'listitem' }, e);
}

const LIVE = {
  live: ['live', 'Live', 'its reader has its serial now'],
  stale: ['stale', 'Changed since recorded', 'its reader has it, and its record differs from the device (firmware or calibration)'],
  no_reader: ['offline', 'Not connected', 'no reader has a device with its serial'],
  offline: ['offline', 'Reader not answering', 'a reader did not answer, so a device with its serial may be behind it'],
};

function liveCell(u) {
  const e = LIVE[u.live];
  return e ? dotWord(e[0], e[1], { title: e[2], 'data-live': u.live }) : h('span', { class: 'muted', 'data-live': 'unchecked', title: 'the readers have not been checked yet' }, '–');
}

function sensorCell(u) {
  if (!u.sensor_name) return h('span', null, u.sensor ?? 'none named', ' ', h('span', { class: 'why' }, '(no page)'));
  const pic = u.pictures[0];
  return h('span', { class: 'sensor-cell' }, h('span', { class: 'thumb', 'data-ground': u.picture_ground }, pic ? h('img', { src: pic, alt: '', width: 24, height: 24, loading: 'lazy', decoding: 'async' }) : null),
    h('span', { class: 'sensor-name', title: u.sensor_name }, u.sensor_name, u.sensor_status !== 'draft' ? [' ', h('span', { 'data-sensor-status': u.sensor }, badge(u.sensor_badge, u.sensor_status))] : null));
}

function row(u, words) {
  const kinds = u.kinds.map((k) => h('span', { class: 'kind-tag', title: k, 'data-kind': k }, words[k] ? icon(words[k].icon, 12) : null, kindLook(k, words).word));
  return h('tr', { 'data-unit': u.label },
    h('td', { 'data-label': 'Name', class: 'c-label' }, link(u.label, unitHref(u.label))),
    h('td', { 'data-label': 'Sensor', class: 'c-sensor' }, sensorCell(u)),
    h('td', { 'data-label': 'Maker', class: 'c-maker', title: u.maker }, u.maker ?? ''),
    h('td', { 'data-label': 'Kind', class: 'c-kind' }, kinds),
    h('td', { 'data-label': 'Place', class: 'c-where', title: u.where }, u.where),
    h('td', { 'data-label': 'Since', class: 'c-since' }, u.since ?? ''),
    h('td', { 'data-label': 'Connection', class: 'c-live' }, liveCell(u)),
    h('td', { 'data-label': 'Condition', class: 'c-status', title: u.problems.join('\n') || null }, !u.problems.length && u.status === 'ok' ? dotWord('ok', 'Fine') : badge(u.badge, CONDITION[u.problems.length ? 'problem' : u.status] ?? u.status)));
}

function sortHeader([key, text]) {
  const on = state.sort === key;
  return h('th', { scope: 'col', 'aria-sort': on ? (state.dir === 'asc' ? 'ascending' : 'descending') : 'none', 'data-col': key },
    click(h('button', { type: 'button', class: 'sort', 'data-focus': 'sort-' + key }, text), () => change(on ? { dir: state.dir === 'asc' ? 'desc' : 'asc' } : { sort: key, dir: 'asc' })));
}

function drawList(r) {
  started.hidden = r.total > 0;
  if (!r.units.length) {
    if (r.total) return put(list, empty('Nothing matches', 'No device has all of what is typed and chosen.', click(h('button', { type: 'button', class: 'ui-btn' }, 'Clear filters'), () => clearAll.click())));
    put(list, empty('No devices yet', 'Plug one in and see if a driver finds it.', h('a', { class: 'ui-btn', href: 'discover' }, 'Find devices')));
    return getStarted(started);
  }
  if (view.view === 'grid') return put(list, h('div', { class: 'rl-grid', role: 'list' }, r.units.map((u) => tile(u, r.kind_words))));
  put(list, h('table', { class: 'list inv' }, h('thead', null, h('tr', null, COLUMNS.map(sortHeader))), h('tbody', null, r.units.map((u) => row(u, r.kind_words)))));
}

function drawFoot(r) {
  count.textContent = `${r.matched ? r.offset + 1 : 0}–${r.offset + r.units.length} of ${plural(r.matched, 'device')}` + (r.matched < r.total ? ` (${r.total} in all)` : '');
  put(pager, r.pages > 1 ? pageButtons(r, (p) => change({ page: String(p) }, true)) : null);
  pager.hidden = r.pages <= 1;
}

function drawChecked() {
  if (!last) return;
  const age = last.checked_age_s;
  checked.textContent = age === null ? (last.units.every((u) => u.live === 'no_reader') ? 'No reader set up' : 'Connections not checked yet')
    : `Connections checked ${Math.round(age + (Date.now() - arrived) / 1000)} s ago`;
}

function draw(r, quiet) {
  const key = JSON.stringify({ ...r, checked_at: null, checked_age_s: null, units: r.units.map((u) => ({ ...u, checked_at: null })) });
  last = r;
  arrived = Date.now();
  if (quiet && key === lastKey) return drawChecked();  // a poll that found nothing new leaves the table, and the focus in it, alone
  lastKey = key;
  const focus = document.activeElement?.getAttribute?.('data-focus');
  pills([[r.total, r.total === 1 ? 'device' : 'devices']]);
  drawFacets(r);
  drawList(r);
  drawFoot(r);
  drawChecked();
  if (focus) main.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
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
