// Drivers: the readers the Workshop was started with, what each says over its control seam, and each reader's own drivers (its `drivers.list`; the Workshop
// registers none and looks at none of its own environment) (`GET /drivers`).
import { api, badge, fail, h, pills, shell, table, put } from './common.js';

const main = shell('Drivers', null, {
  real: 'what each reader answers now over its control seam, and its own drivers.list',
  notShown: 'the Workshop\'s own Python environment: the Workshop registers and looks at no driver itself',
});

function reader(r) {
  const who = (d) => h('span', null, d.identity.maker, ' ', d.identity.model, ' ', h('span', { class: 'mono' }, d.identity.serial ?? ''));
  return h('section', { class: 'card', 'data-reader': r.name },
    h('header', null, h('h2', null, r.name), h('span', { class: 'mono muted' }, r.address),
      r.reachable ? badge('ok', 'reachable') : badge('offline', 'unreachable')),
    r.reachable
      ? [h('p', { class: 'muted' }, `${r.hello.protocol}, contract ${r.hello.contract}, version ${r.hello.version}; offers ${r.kinds.join(', ') || 'no stream'}`),
        r.devices.length ? table(['Device', 'Name', 'Firmware', 'Browser face'], r.devices.map((d) => [who(d), d.name, d.identity.firmware ?? '', 'ws port ' + d.ws_port]))
          : h('p', { class: 'muted' }, 'It owns no device.'),
        drivers(r)]
      : h('p', { class: 'error' }, r.why));
}

function drivers(r) {
  if (!r.drivers) return h('p', { class: 'muted', 'data-drivers-why': r.name }, r.drivers_why);
  return h('div', { 'data-drivers': r.name }, h('h3', null, 'Its drivers'),
    table(['Driver', 'Status', 'API', 'Kinds'], r.drivers.map((d) => [h('span', { class: 'mono' }, d.name),
      h('span', null, d.status === 'ok' ? badge('ok', 'ok') : badge('warn', d.status), d.detail ? h('div', { class: 'why' }, d.detail) : null),
      d.api ?? '', d.kinds.join(', ')])));
}

async function load() {
  try {
    const r = await api('drivers');
    pills([[r.readers.length, r.readers.length === 1 ? 'reader' : 'readers']]);
    put(main, h('h1', null, 'Drivers'),
      r.configured ? r.readers.map(reader) : h('p', { class: 'card', id: 'no-reader' }, badge('neutral', 'no reader configured'), ' ', r.note));
  } catch (e) { fail(main, e); }
}
load();
