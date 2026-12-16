// Drivers: the readers the Workshop was started with, and what each says over its control seam (`GET /drivers`).
import { api, badge, fail, h, shell, table, put } from './common.js';

const main = shell('Drivers');

function reader(r) {
  const who = (d) => h('span', null, d.identity.maker, ' ', d.identity.model, ' ', h('span', { class: 'mono' }, d.identity.serial ?? ''));
  return h('section', { class: 'card', 'data-reader': r.name },
    h('header', null, h('h2', null, r.name), h('span', { class: 'mono muted' }, r.address),
      r.reachable ? badge('ok', 'reachable') : badge('offline', 'unreachable')),
    r.reachable
      ? [h('p', { class: 'muted' }, `${r.hello.protocol}, contract ${r.hello.contract}, version ${r.hello.version}; offers ${r.kinds.join(', ') || 'no stream'}`),
        r.devices.length ? table(['Device', 'Name', 'Firmware', 'Browser face'], r.devices.map((d) => [who(d), d.name, d.identity.firmware ?? '', 'ws port ' + d.ws_port]))
          : h('p', { class: 'muted' }, 'It owns no device.')]
      : h('p', { class: 'error' }, r.why));
}

async function load() {
  try {
    const r = await api('/drivers');
    const i = r.installed;
    put(main, h('h1', null, 'Drivers'),
      r.configured ? r.readers.map(reader) : h('p', { class: 'card', id: 'no-reader' }, badge('neutral', 'no reader configured'), ' ', r.note),
      h('section', { class: 'card', id: 'installed' }, h('h2', null, 'In this environment'),
        i.installed ? h('p', null, 'The outpost-sensor distribution registers: ', i.drivers.map((d) => h('span', { class: 'mono' }, d + ' ')), h('span', { class: 'why' }, ' (names only: their kinds are declared in code, which the Workshop does not import)'))
          : h('p', { class: 'muted' }, i.why)));
  } catch (e) { fail(main, e); }
}
load();
