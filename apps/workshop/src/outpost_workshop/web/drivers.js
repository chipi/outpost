// Drivers (UXS-003): the readers the Workshop was started with, as a list and the selected reader's detail beside it: what it says over its control seam (its address,
// devices, protocol) and its own drivers (its `drivers.list`; the Workshop registers none and looks at none of its own environment) (`GET /drivers`). The summary is the
// API's `summary`; the chosen reader is kept in the address (`?reader=`).
import { api, badge, fail, h, pills, put, readerStart, shell, table } from './common.js';

const main = shell('Drivers', null, {
  real: 'what each reader answers now over its control seam, and its own drivers.list',
  derived: 'how many readers answered, the API\'s',
  notShown: 'the Workshop\'s own Python environment: the Workshop registers and looks at no driver itself',
});
let chosen = new URLSearchParams(location.search).get('reader');

const state = (r) => (r.reachable ? badge('ok', 'reachable') : badge('offline', 'unreachable'));
const section = (title, ...kids) => h('div', { class: 'dr-sec' }, h('h3', null, title), kids);

function drivers(r) {
  if (!r.drivers) return section('Its drivers', h('p', { class: 'muted', 'data-drivers-why': r.name }, r.drivers_why));
  return h('div', { class: 'dr-sec', 'data-drivers': r.name }, h('h3', null, 'Its drivers'),
    table(['Driver', 'Status', 'API', 'Kinds'], r.drivers.map((d) => [h('span', { class: 'mono' }, d.name),
      h('span', null, d.status === 'ok' ? badge('ok', 'ok') : badge('neutral', d.status), d.detail ? h('div', { class: 'why' }, d.detail) : null),
      d.api ?? '', d.kinds.join(', ')])));
}

function detail(r) {
  const head = h('div', { class: 'dr-dh' }, h('h2', { class: 'mono' }, r.name), h('span', { class: 'mono muted' }, r.address), state(r));
  if (!r.reachable) return h('section', { class: 'dr-detail', 'data-reader': r.name }, head, h('p', { class: 'why', 'data-why': '' }, r.why));
  const who = (d) => h('span', null, d.identity.maker, ' ', d.identity.model, ' ', h('span', { class: 'mono' }, d.identity.serial ?? ''));
  return h('section', { class: 'dr-detail', 'data-reader': r.name }, head,
    section('Devices', r.devices.length ? table(['Device', 'Name', 'Firmware', 'Browser face'], r.devices.map((d) => [who(d), d.name, d.identity.firmware ?? '', 'ws port ' + d.ws_port]))
      : h('p', { class: 'muted' }, 'It owns no device.')),
    drivers(r),
    section('Protocol, contract, version', h('p', { class: 'muted' }, `${r.hello.protocol}, contract ${r.hello.contract}, version ${r.hello.version}; offers ${r.kinds.join(', ') || 'no stream'}`)));
}

function draw(r) {
  const sel = r.readers.find((x) => x.name === chosen) ?? r.readers[0];
  const item = (x) => h('a', { class: 'dr-item', href: '?reader=' + encodeURIComponent(x.name), 'data-reader-item': x.name, 'aria-current': String(x === sel) },
    h('span', { class: 'mono dr-name' }, x.name), state(x), h('span', { class: 'mono muted dr-addr' }, x.address), x.reachable ? null : h('span', { class: 'why dr-why' }, x.why));
  const list = h('nav', { class: 'dr-list', 'aria-label': 'Readers' }, r.readers.map(item));
  list.addEventListener('click', (e) => {
    const a = e.target.closest('a[data-reader-item]');
    if (!a) return;
    e.preventDefault();
    chosen = a.getAttribute('data-reader-item');
    history.replaceState(null, '', location.pathname + '?reader=' + encodeURIComponent(chosen));
    draw(r);
  });
  put(document.getElementById('dr-split'), list, detail(sel));
}

async function load() {
  try {
    const r = await api('drivers');
    const s = r.summary;
    pills([[s.readers, s.readers === 1 ? 'reader' : 'readers']]);
    if (!r.configured) {
      put(main, h('h1', null, 'Drivers'), h('div', { class: 'card', id: 'no-reader' }, h('p', null, badge('neutral', 'no reader configured'), ' ', r.note), readerStart()));
      return;
    }
    put(main, h('h1', null, 'Drivers'),
      h('p', { class: 'sumline', id: 'summary' }, h('span', null, h('b', { class: 'num' }, s.readers), ' ', s.readers === 1 ? 'reader' : 'readers'), h('span', { 'aria-hidden': 'true' }, '·'),
        h('span', null, h('b', { class: 'num' }, s.answered), ' answered'), h('span', { 'aria-hidden': 'true' }, '·'), h('span', null, h('b', { class: 'num' }, s.not_answering), ' not answering')),
      h('div', { class: 'dr-split card', id: 'dr-split' }));
    draw(r);
  } catch (e) { fail(main, e); }
}
load();
