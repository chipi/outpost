// A unit's page: its record, `GET /units/{label}`. The live view, the stream controls and discovery are V4b: this page says so.
import { api, badge, fail, h, link, sensorHref, shell, table, put } from './common.js';

const main = shell('Inventory');
const label = decodeURIComponent(location.pathname.split('/').pop());
const text = (v) => (v === null || v === undefined ? 'not recorded' : typeof v === 'string' ? v : JSON.stringify(v));

async function load() {
  try {
    const r = await api('/units/' + encodeURIComponent(label));
    const u = r.unit, rec = r.record;
    document.title = `${u.label} · Workshop`;
    const fact = (k, v) => [h('dt', null, k), h('dd', null, v)];
    put(main, 
      h('header', { class: 'card' }, h('h1', null, u.label), h('div', { class: 'chips' }, badge(u.badge, u.problems.length ? 'problem' : u.status), u.problems.map((p) => h('span', { class: 'why' }, p)))),
      h('section', { class: 'card', id: 'record' }, h('h2', null, 'Record'), h('dl', { class: 'facts' },
        fact('Sensor', u.sensor_name ? link(u.sensor_name, sensorHref(u.sensor)) : text(u.sensor)), fact('Maker', text(u.maker)), fact('Kind', u.kinds.join(', ') || 'none'),
        fact('Where', u.where), fact('Since', text(u.since)), fact('Serial', text(u.serial)), fact('Firmware', text(u.firmware)),
        fact('Hardware revision', text(rec.hardware_revision)), fact('Acquired', text(rec.acquired)), fact('Notes', text(rec.notes)))),
      h('section', { class: 'card' }, h('h2', null, 'History'), r.history.length
        ? table(['At', 'Where', 'By'], r.history.map((x) => [x.at, x.where, x.by])) : h('p', { class: 'muted' }, 'No history recorded.')),
      h('section', { class: 'card' }, h('h2', null, 'Calibration'),
        r.calibration.length ? table(['Name', 'Value', 'Evidence'], r.calibration.map((c) => [h('span', { class: 'mono' }, c.name), text(c.value), `${c.evidence} sessions`])) : h('p', { class: 'muted' }, 'None recorded.'),
        rec.factory_calibration ? h('p', { class: 'muted' }, `Factory calibration: ${rec.factory_calibration.file}, sha256 ${rec.factory_calibration.sha256}, read ${rec.factory_calibration.read_at}`) : null),
      h('section', { class: 'card', id: 'live' }, h('h2', null, 'Live view'), h('p', { class: 'muted' }, 'The live view comes in V4b: the viewer, the stream and setting controls and discovery are not built yet.')));
  } catch (e) { fail(main, e); }
}
load();
