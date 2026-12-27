// Drivers (UXS-003): the drivers the running readers have, as picture tiles or a list, each with whether it is ready and, on its own view (`?driver=`), what is missing and the sensors it reads;
// under them the readers the Workshop was started with, as a list and the selected reader's detail beside it: what it says over its control seam (its address,
// devices, protocol) and its own drivers (its `drivers.list`; the Workshop registers none and looks at none of its own environment) (`GET /drivers`). The summary is the
// API's `summary`; the kinds' short words and icons are its `kind_words`; the chosen reader is kept in the address (`?reader=`).
import { api, badge, click, drawing, fail, h, icon, kindLook, kindOrder, pills, put, readerStart, sensorHref, shell, table } from './common.js';
import { empty, filterChip, item, pageHead, picture, viewSwitch } from '../lib/parts/parts.js';

const main = shell('Drivers', null, {
  real: 'what each reader answers now, and the drivers it has',
  derived: 'which drivers are ready, and the counts',
  notShown: 'drivers on a computer with no reader running',
});
const asked = new URLSearchParams(location.search);
let chosen = asked.get('reader');
const state = { q: asked.get('q') ?? '', kind: asked.get('kind') ?? '' };

// a state is a dot in its status colour and its word, never the colour alone
const dot = (status, word) => h('span', { class: 'dr-dot', 'data-status': status }, word);
const reach = (r) => (r.reachable ? dot('ok', 'reachable') : dot('offline', 'unreachable'));
let words = {};
const kindTag = (k) => h('span', { class: 'kind-tag', title: k, 'data-kind': k }, words[k] ? icon(words[k].icon, 12) : null, kindLook(k, words).word);
const section = (title, ...kids) => h('div', { class: 'dr-sec' }, h('h3', null, title), kids);

function drivers(r) {
  if (!r.drivers) return section('Its drivers', h('p', { class: 'muted', 'data-drivers-why': r.name }, r.drivers_why));
  return h('div', { class: 'dr-sec', 'data-drivers': r.name }, h('h3', null, 'Its drivers'),
    table(['Driver', 'Status', 'API', 'Kinds'], r.drivers.map((d) => [h('span', { class: 'mono' }, d.name),
      h('span', null, dot(d.status === 'ok' ? 'ok' : 'neutral', d.status), d.detail ? h('div', { class: 'why' }, d.detail) : null),
      d.api ?? '', d.kinds.map(kindTag)])));
}

function detail(r) {
  const head = h('div', { class: 'dr-dh' }, h('h2', { class: 'mono' }, r.name), h('span', { class: 'mono muted' }, r.address), reach(r));
  if (!r.reachable) return h('section', { class: 'dr-detail', 'data-reader': r.name }, head, h('p', { class: 'why', 'data-why': '' }, r.why));
  const who = (d) => h('span', null, d.identity.maker, ' ', d.identity.model, ' ', h('span', { class: 'mono' }, d.identity.serial ?? ''));
  return h('section', { class: 'dr-detail', 'data-reader': r.name }, head,
    h('div', { class: 'dr-sec', 'data-offers': r.name }, h('h3', null, 'Offers'), h('div', { class: 'dr-offers' }, r.kinds.length ? r.kinds.map(kindTag) : h('span', { class: 'muted' }, 'no stream'))),
    section('Devices', r.devices.length ? table(['Device', 'Name', 'Firmware', 'Browser face'], r.devices.map((d) => [who(d), d.name, d.identity.firmware ?? '', 'ws port ' + d.ws_port]))
      : h('p', { class: 'muted' }, 'It owns no device.')),
    drivers(r),
    h('div', { class: 'dr-sec', 'data-protocol': r.name }, h('h3', null, 'Protocol, contract, version'),
      h('dl', { class: 'dr-dl' }, [['Protocol', r.hello.protocol], ['Contract', r.hello.contract], ['Version', r.hello.version], ['Offers (kind ids)', r.kinds.join(', ') || 'no stream']]
        .flatMap(([k, v]) => [h('dt', null, k), h('dd', { class: 'mono' }, v)]))));
}

function draw(r) {
  const sel = r.readers.find((x) => x.name === chosen) ?? r.readers[0];
  const item = (x) => h('a', { class: 'dr-item', href: '?reader=' + encodeURIComponent(x.name), 'data-reader-item': x.name, 'aria-current': String(x === sel) },
    h('span', { class: 'mono dr-name' }, x.name), reach(x), h('span', { class: 'mono muted dr-addr' }, x.address), x.reachable ? null : h('span', { class: 'why dr-why' }, x.why));
  const list = h('nav', { class: 'dr-list', 'aria-label': 'Readers' }, r.readers.map(item));
  list.addEventListener('click', (e) => {
    const a = e.target.closest('a[data-reader-item]');
    if (!a) return;
    e.preventDefault();
    chosen = a.getAttribute('data-reader-item');
    const query = new URLSearchParams(location.search);
    query.set('reader', chosen);
    history.replaceState(null, '', location.pathname + '?' + query);
    draw(r);
  });
  put(document.getElementById('dr-split'), list, detail(sel));
}

// ---- the drivers of every reader that answers, one entry a name: ready where one reader has it ready; the sensors are the pages that name it (`GET /sensors`)
function everyDriver(readers, sensors) {
  const by = new Map();
  for (const r of readers) {
    for (const d of r.drivers ?? []) {
      const e = by.get(d.name) ?? { name: d.name, kinds: [], on: [], sensors: sensors.filter((s) => s.driver === d.name) };
      e.on.push({ reader: r.name, ...d });
      e.kinds = kindOrder([...new Set([...e.kinds, ...d.kinds])]);
      by.set(d.name, e);
    }
  }
  return [...by.values()].map((e) => ({ ...e, ready: e.on.some((d) => d.status === 'ok') }));
}
const mark = (d) => (d.ready ? { status: 'ok', word: 'Ready' } : { status: 'warn', word: d.on[0].status === 'sdk missing' ? 'Needs software' : d.on[0].status });
// what is missing, from the reader's own words: a Python package is named as one
function missing(d) {
  const said = d.on.find((x) => x.status !== 'ok' && x.detail)?.detail ?? '';
  const pack = said.match(/^No module named '([\w.]+)'$/);
  return pack ? `Needs the ${pack[1]} package` : said;
}
const lineOf = (d) => (!d.ready && missing(d)) || (d.sensors.length === 1 ? 'Reads the ' + d.sensors[0].name : d.sensors.length ? `Reads ${d.sensors.length} sensors` : d.on.every((x) => x.hardware === false) ? 'Simulated: for trying things without a device' : 'No sensor page names it');

function entry(d, as) {
  const pic = d.sensors.find((s) => s.pictures.length);
  const e = item({ href: 'drivers?driver=' + encodeURIComponent(d.name), id: d.name, name: d.name, line: lineOf(d), kinds: d.kinds.map((k) => kindLook(k, words)), state: mark(d),
    picture: pic ? { src: pic.pictures[0], ground: pic.picture_ground } : words[d.kinds[0]] ? drawing(words[d.kinds[0]].icon) : null, facts: [d.on.map((x) => x.reader).join(', ')] }, as);
  e.dataset.driver = d.name;
  return e;
}

function shelf(all) {
  const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'Search drivers', 'aria-label': 'Search drivers', autocomplete: 'off', value: state.q });
  const chips = h('span', { class: 'rl-filters', id: 'f-kind', role: 'group', 'aria-label': 'Kind' });
  const list = h('div', { id: 'drivers' });
  const hit = (d) => [d.name, lineOf(d), ...d.sensors.map((s) => s.name), ...d.kinds.map((k) => kindLook(k, words).word)].join(' ').toLowerCase().includes(state.q.trim().toLowerCase());
  const set = (patch) => { Object.assign(state, patch); search.value = state.q; paint(); };
  const view = viewSwitch({ page: 'workshop/drivers', onChange: () => paint() });
  const chip = (id, look, n) => {
    const b = click(filterChip({ word: look.word, kind: look.kind, n, on: state.kind === id, key: 'kind=' + id }), () => { set({ kind: state.kind === id ? '' : id }); chips.querySelector(`[data-focus="${CSS.escape('kind=' + id)}"]`)?.focus(); });
    b.dataset.fk = 'kind=' + id;
    return b;
  };
  function paint() {
    const found = all.filter(hit);
    const shown = found.filter((d) => !state.kind || d.kinds.includes(state.kind));
    const query = new URLSearchParams(Object.entries({ ...state, reader: chosen ?? '' }).filter(([, v]) => v));
    history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
    put(chips, chip('', { word: 'Everything', kind: null }, null), kindOrder([...new Set(all.flatMap((d) => d.kinds))]).map((k) => chip(k, kindLook(k, words), found.filter((d) => d.kinds.includes(k)).length)));
    put(list, shown.length ? h('div', { class: view.view === 'grid' ? 'rl-grid' : 'rl-list' }, shown.map((d) => entry(d, view.view === 'grid' ? 'tile' : 'row')))
      : all.length ? empty('Nothing matches', 'No driver has all of what is typed and chosen.', click(h('button', { class: 'ui-btn', type: 'button' }, 'Clear filters'), () => set({ q: '', kind: '' })))
        : empty('No drivers to show', 'No reader that answers has said which drivers it has.'));
  }
  search.addEventListener('input', () => set({ q: search.value }));
  paint();
  return [h('h1', { class: 'sr' }, 'Drivers'), h('div', { class: 'rl-tools', id: 'tools' }, search, h('span', { class: 'rl-right' }, view.el, h('a', { class: 'ui-btn', href: 'discover' }, 'Find devices')), chips), list];
}

// one driver: ready or what is missing, on which reader, and the sensors it reads
function driverView(d) {
  const say = d.ready ? (d.on.every((x) => x.hardware === false) ? 'It makes its own pictures, so every page can be tried without a device.' : 'Plug the device in, then find it.')
    : `Install what is missing on the computer the reader ${d.on.map((x) => x.reader).join(' or ')} runs on, then find devices again.`;
  const pic = d.sensors.find((s) => s.pictures.length);
  return [pageHead(d.name, lineOf(d), [h('a', { class: 'ui-btn', href: 'drivers' }, 'All drivers'), h('a', { class: 'ui-btn ui-btn--primary', href: 'discover' }, 'Find devices')]),
    h('section', { class: 'hero', id: 'driver', 'data-driver-view': d.name }, picture({ kind: kindLook(d.kinds[0], words).kind, picture: pic ? { src: pic.pictures[0], ground: pic.picture_ground } : words[d.kinds[0]] ? drawing(words[d.kinds[0]].icon) : null, state: mark(d) }),
      h('div', { class: 'hero-say' }, h('b', null, d.ready ? 'Ready to use' : 'One thing is missing'), h('p', null, say),
      table(['Reader', 'Status', 'API', 'Kinds'], d.on.map((x) => [h('span', { class: 'mono' }, x.reader), h('span', null, dot(x.status === 'ok' ? 'ok' : 'neutral', x.status), x.detail ? h('div', { class: 'why' }, x.detail) : null), x.api ?? '', x.kinds.map(kindTag)])))),
    d.sensors.length ? h('section', { class: 'shelf-sec' }, h('h2', null, 'Sensors it reads'), h('div', { class: 'rl-minis' }, d.sensors.map((s) => item({ href: sensorHref(s.id), id: s.id, name: s.name, kinds: s.kinds.map((k) => kindLook(k, words)),
      picture: s.pictures[0] ? { src: s.pictures[0], ground: s.picture_ground } : words[s.kinds[0]] ? drawing(words[s.kinds[0]].icon) : null }, 'mini')))) : null];
}

async function load() {
  try {
    const [r, cat] = await Promise.all([api('drivers'), api('sensors?limit=100')]);
    const s = r.summary;
    words = r.kind_words;
    pills([[s.readers, s.readers === 1 ? 'reader' : 'readers']]);
    main.classList.add('wide', 'shelf');
    if (!r.configured) {
      put(main, h('h1', { class: 'sr' }, 'Drivers'), empty('No reader is set up', 'A reader is the program that talks to a sensor. Its drivers show here once it runs.'), h('div', { class: 'card', id: 'no-reader' }, h('p', null, badge('neutral', 'no reader configured'), ' ', r.note), readerStart()));
      return;
    }
    const all = everyDriver(r.readers, cat.sensors);
    const one = all.find((d) => d.name === asked.get('driver'));
    if (one) return put(main, driverView(one));
    put(main, asked.get('driver') ? h('p', { class: 'why', role: 'status', id: 'no-driver' }, `No running reader has a driver called ${asked.get('driver')}.`) : null, shelf(all),
      h('section', { class: 'shelf-sec', id: 'readers' }, h('header', { class: 'dv-head' }, h('h2', null, 'Readers'),
        h('p', { class: 'sumline', id: 'summary' }, h('span', null, h('b', { class: 'num' }, s.readers), ' ', s.readers === 1 ? 'reader' : 'readers'), h('span', { 'aria-hidden': 'true' }, '·'),
          h('span', null, h('b', { class: 'num' }, s.answered), ' answered'), h('span', { 'aria-hidden': 'true' }, '·'), h('span', null, h('b', { class: 'num' }, s.not_answering), ' not answering'))),
      h('div', { class: 'dr-split card', id: 'dr-split' })));
    draw(r);
  } catch (e) { fail(main, e); }
}
load();
