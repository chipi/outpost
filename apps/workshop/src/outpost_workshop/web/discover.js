// Discover ("plug it in", RFC-0046 section 3.5, UXS-003): what every configured reader sees, against the inventory and the catalog (`GET /discover`), as rows in four groups:
// a new unit of a known model (a record filled from the device, to be given a label and a place), a unit the inventory knows (with its stale check), a model the catalog
// lacks, and nothing seen. Each group's count is the API's `counts`. Accepting a new unit is one POST to /units: the Workshop writes the units file and, with it, the
// factory calibration as a file beside it (the reader's file, named by its sha256); no offer touches a robot profile or a sensor page.
import { api, badge, fail, h, link, pills, post, put, sensorHref, shell, table, unitHref } from './common.js';

const main = shell('Find devices', null, {
  real: 'what each reader sees now, against the units file and the catalog',
  derived: 'which offer a device gets (a known unit, a new unit, a new model, nothing) and how many of each, the API\'s',
  notShown: 'USB: the Workshop does not look at it, a reader that has the device does',
});
const who = (d) => `${d.identity.maker} ${d.identity.model}`;
const whoFull = (d) => `${who(d)}, serial ${d.identity.serial}`;
let accepted = null;
let recorded = null;
const HOW = { usb: 'USB', named: 'named', other: 'other' };
const clock = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });

function whereOf(kind, place, port) {
  if (kind === 'robot') return { robot: place, port };
  return { [kind]: place };
}

// a panel that its buttons open: hidden until then, and each button says whether it is open
function opens(panel, ...buttons) {
  for (const b of buttons) {
    b.addEventListener('click', () => {
      panel.hidden = !panel.hidden;
      for (const x of buttons) x.setAttribute('aria-expanded', String(!panel.hidden));
    });
  }
  return buttons;
}

const btn = (text, k, cls = 'ui-btn') => h('button', { class: cls, type: 'button', 'data-k': k, 'aria-expanded': 'false' }, text);

function modelCell(sensor, status) {
  const pic = sensor && sensor.pictures[0];
  return h('span', { class: 'sensor-cell dv-model' }, pic ? h('span', { class: 'thumb' }, h('img', { src: pic, alt: '', width: 36, height: 24, loading: 'lazy', decoding: 'async' })) : null,
    sensor ? h('span', { class: 'sensor-name', title: sensor.name }, link(sensor.name, sensorHref(sensor.id)), status ? [' ', status] : null) : h('span', { class: 'muted' }, 'no page in the catalog'));
}

function row(o, state, sensor, status, actions, panels, note) {
  const how = o.found_by_kind ? h('span', { class: 'tag how', title: o.found_by }, HOW[o.found_by_kind] ?? o.found_by_kind) : null;
  const d = o.device;
  return h('div', { class: 'dv-item', 'data-offer': o.offer, 'data-reader': o.reader },
    h('div', { class: 'dv-row' },
      h('div', { class: 'dv-dev' }, h('b', { title: who(d) }, who(d)), h('small', { class: 'mono' }, `${d.identity.serial} · reader ${o.reader}`)),
      h('span', { class: 'dv-how' }, how),
      modelCell(sensor, status),
      h('span', { class: 'dv-state' }, state),
      h('span', { class: 'dv-act' }, actions)),
    note, panels);
}

const found = (o) => (o.found_by ? h('p', { class: 'why', id: 'found-by' }, `How it was found: ${o.found_by}.`) : null);

function newUnit(o) {
  const label = h('input', { class: 'ui-input', id: 'new-label', required: true, placeholder: 'e.g. DESK-2' });
  const kind = h('select', { class: 'ui-input', id: 'new-where-kind' }, ['desk', 'shelf', 'robot'].map((k) => h('option', { value: k }, k)));
  const place = h('input', { class: 'ui-input', id: 'new-where', required: true, placeholder: 'the desk, the shelf, or the robot' });
  const port = h('input', { class: 'ui-input', id: 'new-port', placeholder: 'port (a robot only)' });
  const note = h('p', { class: 'muted', id: 'accept-status', role: 'status' });
  const add = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'accept' }, 'Add to my devices');
  const cancel = h('button', { class: 'ui-btn', type: 'button', 'data-k': 'cancel' }, 'Cancel');
  const opener = btn('Add to my devices', 'add', 'ui-btn ui-btn--primary');
  cancel.addEventListener('click', () => { form.hidden = true; opener.setAttribute('aria-expanded', 'false'); note.textContent = ''; note.classList.remove('error'); });
  add.addEventListener('click', async () => {
    try {
      if (!label.value.trim() || !place.value.trim()) throw new Error('give the unit a label and say where it is');
      if (kind.value === 'robot' && !port.value.trim()) throw new Error('a unit on a robot needs its port');
      const where = whereOf(kind.value, place.value.trim(), port.value.trim());
      const r = await post('units', { label: label.value.trim(), unit: { ...o.draft, where }, reader: o.reader });   // the reader's calibration file is saved beside the units file
      accepted = r.unit.label;
      await load();
    } catch (e) { note.textContent = e.message; note.classList.add('error'); }
  });
  const form = h('div', { class: 'dv-x', 'data-panel': 'add', hidden: true },
    h('div', { class: 'toolbar' }, h('label', null, 'Label', label), h('label', null, 'Where', kind), h('label', null, 'Place', place), h('label', null, 'Port', port), add, cancel), note);
  const d = o.draft;
  const details = h('div', { class: 'dv-x', 'data-panel': 'details', hidden: true },
    h('p', null, `${whoFull(o.device)}: a ${o.sensor.name} (reader ${o.reader}).`),
    o.sensor.status === 'verified' ? null : h('p', { class: 'why', id: 'status-note' }, o.sensor.status === 'draft'
      ? 'The page of this model is a draft: no unit of it has been checked, so it is not known to work. Adding the unit is how it gets checked.' : 'The page of this model is retired.'),
    found(o),
    h('dl', { class: 'facts' }, [['Serial', d.serial], ['Firmware', d.firmware], ['Hardware revision', d.hardware_revision], ['Calibration sha256', d.factory_calibration && d.factory_calibration.sha256],
      ['Notes', d.notes]].flatMap(([k, v]) => [h('dt', null, k), h('dd', { class: k === 'Notes' ? '' : 'mono' }, v || 'not read')])));
  return row(o, badge('info', 'not one of your devices yet'), o.sensor, h('span', { 'data-sensor-status': o.sensor.id }, badge(o.sensor.badge, o.sensor.status)),
    [opens(form, opener), opens(details, btn('Details', 'det'))], [form, details]);
}

// the unit's record says a firmware or a calibration the device no longer has: the operator may write the device's into the record (the unit page's button, the same route)
function rerecord(o, why) {
  const b = h('button', { class: 'ui-btn ui-btn--warn', type: 'button', 'data-k': 'rerecord', title: 'Write what the device says now into the record; the old values stay in its history' }, 'Re-record');
  b.addEventListener('click', async () => {
    b.disabled = true;
    try {
      const r = await post(`units/${encodeURIComponent(o.unit)}/record`, {});
      recorded = { unit: o.unit, text: `Recorded from the device: ${r.recorded.map((c) => `${c.name} ${c.was} to ${c.now}`).join('; ')}. The old values are in the history.` };
      await load();
    } catch (e) { why.textContent = e.message; why.classList.add('error'); b.disabled = false; }
  });
  return b;
}

function known(o) {
  const s = o.stale;
  const failed = h('p', { class: 'why dv-note', role: 'status', id: 'rerecord-error' });
  const details = h('div', { class: 'dv-x', 'data-panel': 'details', hidden: true }, h('p', null, `${whoFull(o.device)} (reader ${o.reader}) is one of your devices: nothing to add.`), found(o));
  return row(o, s.stale ? badge('stale', 'stale') : badge('ok', 'matches its record'), o.sensor.name ? o.sensor : null, null,
    [s.stale ? rerecord(o, failed) : null, h('a', { class: 'ui-btn', href: unitHref(o.unit), 'data-k': 'open' }, `Open ${o.unit}`), opens(details, btn('Details', 'det'))], [details, failed],
    s.reasons.length ? h('p', { class: 'why dv-note' }, s.reasons.join('; ')) : null);
}

function newModel(o) {
  const details = h('div', { class: 'dv-x', 'data-panel': 'details', hidden: true },
    h('p', null, `${whoFull(o.device)} (reader ${o.reader}). ${o.summary}.`), found(o),
    h('p', { class: 'why' }, 'The Workshop does not draft the page yet and calls no agent; these are the steps by hand.'),
    h('ol', null, o.steps.map((s) => h('li', null, s))),
    h('ul', { class: 'links', 'data-new-model-links': '' }, o.links.map((l) => h('li', null, link(l.label, l.url, true)))));
  const [steps, det] = [btn('Steps by hand', 'steps', 'ui-btn ui-btn--primary'), btn('Details', 'det')];
  return row(o, badge('warn', 'no page'), null, null, opens(details, steps, det), [details]);
}

function nothing(o) {
  return [
    o.readers.map((r) => h('p', { class: r.reachable ? 'muted' : 'why' }, `Reader ${r.name} (${r.address}): ${r.reachable ? 'reachable, no device' : r.why}`)),
    h('p', null, 'The Workshop does not look at USB itself: a reader that has the device does. These are the drivers each running reader has installed and the kinds they read: if none reads your sensor, it needs a driver (RFC-0046 section 3.3).'),
    (o.drivers || []).map((r) => h('details', { 'data-reader-drivers': r.reader },
      h('summary', null, `Reader ${r.reader}`),
      r.why ? h('p', { class: 'muted' }, r.why)
        : table(['Driver', 'Reads', 'Usable here', 'Kind of driver'], r.drivers.map((d) => [h('span', { class: 'mono' }, d.name), d.kinds.join(', '),
          d.status === 'ok' ? badge('ok', 'installed, its SDK is present') : badge('warn', d.status + (d.detail ? `: ${d.detail}` : '')), d.hardware ? 'a camera' : 'not a camera (a stand-in)'])))),
    h('details', { id: 'how-to-start', open: !o.readers.length }, h('summary', null, 'How to start a reader'), h('p', { class: 'mono' }, o.how)),
  ];
}

const GROUPS = [
  ['new_unit', 'New unit', 'add each to your devices', newUnit],
  ['known_unit', 'Known unit', 'up to date, or stale: open the unit', known],
  ['new_model', 'New model', 'the catalog has no page for it', newModel],
];

function group(key, title, todo, count, kids, attrs = {}) {
  return h('section', { class: 'dv-group card', 'data-group': key, ...attrs }, h('h2', null, title, ' ', h('span', { class: 'dv-cnt num' }, count), h('span', { class: 'dv-todo' }, todo)), kids);
}

function sumline(c) {
  if (!c.devices) return h('p', { class: 'sumline muted', id: 'summary' }, 'no device seen');
  const parts = [[c.devices, c.devices === 1 ? 'device seen' : 'devices seen'], [c.new_unit, 'new'], [c.known_unit, 'known'], [c.new_model, c.new_model === 1 ? 'new model' : 'new models'], [c.stale, 'stale']].filter(([n], i) => !i || n);
  return h('p', { class: 'sumline', id: 'summary' }, parts.flatMap(([n, w], i) => [i ? h('span', { 'aria-hidden': 'true' }, '·') : null, h('span', null, h('b', { class: 'num' }, n), ' ', w)]));
}

async function load() {
  try {
    const r = await api('discover');
    const c = r.counts;
    pills([[c.devices, c.devices === 1 ? 'device seen' : 'devices seen']]);
    const empty = r.offers.find((o) => o.offer === 'nothing');
    put(main,
      h('header', { class: 'dv-head' }, h('h1', null, 'Find devices'), sumline(c), h('span', { class: 'grow' }),
        h('span', { class: 'dv-looked', id: 'looked' }, `Looked at ${clock(r.checked_at)} \u00b7 `, link(r.readers_total ? `${r.readers_answered} of ${r.readers_total} readers answered` : 'no reader configured', 'drivers')),
        h('button', { class: 'ui-btn', type: 'button', id: 'rescan' }, 'Look again')),
      recorded ? h('p', { id: 'dv-recorded', role: 'status' }, h('span', { id: 'rerecorded' }, badge('ok', 'recorded')), ' ', link(recorded.unit, unitHref(recorded.unit)), ': ', recorded.text) : null,
      accepted ? h('p', { id: 'dv-msg', role: 'status' }, h('span', { id: 'accepted' }, badge('ok', 'added')), ' ', link(accepted, unitHref(accepted)), ' is one of your devices now.') : null,
      GROUPS.map(([key, title, todo, make]) => (c[key] ? group(key, title, todo, c[key], r.offers.filter((o) => o.offer === key).map(make)) : null)),
      empty ? group('nothing', 'Nothing seen', empty.summary, c.nothing, nothing(empty), { 'data-offer': 'nothing' }) : null);
    document.getElementById('rescan').addEventListener('click', () => { accepted = null; recorded = null; load(); });
  } catch (e) { fail(main, e); }
}
load();
