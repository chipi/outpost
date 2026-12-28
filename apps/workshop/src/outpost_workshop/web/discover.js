// Find devices ("plug it in", RFC-0046 section 3.5, UXS-003): what every configured reader sees, against the inventory and the catalog (`GET /discover`), as rows with a picture in four groups:
// a new unit of a known model (a record filled from the device, to be given a label and a place), a unit the inventory knows (with its stale check), a model the catalog
// lacks, and nothing seen. Each group's count is the API's `counts`. Accepting a new unit is one POST to /units: the Workshop writes the units file and, with it, the
// factory calibration as a file beside it (the reader's file, named by its sha256); no offer touches a robot profile or a sensor page.
import { api, badge, fail, h, kindLook, link, pills, plural, post, put, readerStart, sensorHref, shell, table, unitHref } from './common.js';
import { fold, pageHead, picture, stateMark } from '../lib/parts/parts.js';

const main = shell('Find devices', null, {
  real: 'what each reader sees now',
  derived: 'which are new, yours or unknown, and how many of each',
  notShown: 'a device on a computer with no reader running',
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

// one device: its model's picture, its name, why it is here, its state and what can be done. `name` is the device's label, its model's name or what the device calls itself
function row(o, { name, why, state, sensor = null, status = null, actions, panels, note = null }) {
  const how = o.found_by_kind ? h('span', { class: 'tag how', title: o.found_by }, HOW[o.found_by_kind] ?? o.found_by_kind) : null;
  const d = o.device, kinds = sensor?.kinds ?? [], look = kinds.length ? kindLook(kinds[0]) : { kind: null };
  return h('div', { class: 'dv-item', 'data-offer': o.offer, 'data-reader': o.reader, 'data-rl-kind': look.kind },
    h('div', { class: 'dv-row' },
      picture({ kind: look.kind, picture: sensor?.pictures[0] ? { src: sensor.pictures[0], ground: sensor.picture_ground } : null }),
      h('div', { class: 'dv-dev' }, h('b', null, name), h('span', { class: 'dv-why' }, why, status ? [' ', status] : null),
        h('small', null, who(d), ' · ', h('span', { class: 'mono' }, d.identity.serial), ` · reader ${o.reader} `, h('span', { class: 'dv-how' }, how))),
      h('span', { class: 'dv-state' }, stateMark(state)),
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
  const opener = btn('Add it', 'add', 'ui-btn ui-btn--primary');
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
  return row(o, { name: o.sensor.name, why: 'Not one of your devices yet', state: { status: 'info', word: 'New' }, sensor: o.sensor,
    status: o.sensor.status === 'verified' ? null : h('span', { 'data-sensor-status': o.sensor.id }, badge(o.sensor.badge, o.sensor.status)),
    actions: [opens(form, opener), h('a', { class: 'ui-btn', href: sensorHref(o.sensor.id), 'data-k': 'about' }, 'About it'), opens(details, btn('Details', 'det'))], panels: [form, details] });
}

// the unit's record says a firmware or a calibration the device no longer has: the operator may write the device's into the record (the unit page's button, the same route)
function rerecord(o, why) {
  const b = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', 'data-k': 'rerecord', title: 'Write what the device says now into the record; the old values stay in its history' }, 'Re-record');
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
  return row(o, { name: o.unit, why: s.stale ? s.reasons.join('; ') : o.sensor.name ? link(o.sensor.name, sensorHref(o.sensor.id)) : 'One of your devices',
    state: s.stale ? { status: 'stale', word: 'Changed since recorded' } : { status: 'ok', word: 'Matches its record' }, sensor: o.sensor.name ? o.sensor : null,
    actions: [s.stale ? rerecord(o, failed) : null, h('a', { class: 'ui-btn', href: unitHref(o.unit), 'data-k': 'open' }, `Open ${o.unit}`), opens(details, btn('Details', 'det'))], panels: [details, failed] });
}

function newModel(o) {
  const details = h('div', { class: 'dv-x', 'data-panel': 'details', hidden: true },
    h('p', null, `${whoFull(o.device)} (reader ${o.reader}). ${o.summary}.`), found(o),
    h('p', { class: 'why' }, 'The Workshop does not draft the page yet and calls no agent; these are the steps by hand.'),
    h('ol', null, o.steps.map((s) => h('li', null, s))),
    h('ul', { class: 'links', 'data-new-model-links': '' }, o.links.map((l) => h('li', null, link(l.label, l.url, true)))));
  const [steps, det] = [btn('Steps by hand', 'steps', 'ui-btn ui-btn--primary'), btn('Details', 'det')];
  return row(o, { name: who(o.device), why: 'The catalog has no page for this model', state: { status: 'warn', word: 'No page yet' }, actions: opens(details, steps, det), panels: [details] });
}

function nothing(o) {
  if (!o.readers.length) return h('div', { class: 'card first-steps', id: 'how-to-start' }, h('p', null, 'The Workshop finds a device through a reader: the program that talks to the sensor.'), readerStart());
  return [
    o.readers.map((r) => h('p', { class: r.reachable ? 'muted' : 'why' }, `Reader ${r.name} (${r.address}): ${r.reachable ? 'reachable, no device' : r.why}`)),
    h('p', null, 'The Workshop does not look at USB itself: a reader that has the device does. These are the drivers each running reader has installed and the kinds they read: if none reads your sensor, it needs a driver (RFC-0046 section 3.3).'),
    (o.drivers || []).map((r) => h('details', { 'data-reader-drivers': r.reader },
      h('summary', null, `Reader ${r.reader}`),
      r.why ? h('p', { class: 'muted' }, r.why)
        : table(['Driver', 'Reads', 'Usable here', 'Kind of driver'], r.drivers.map((d) => [h('span', { class: 'mono' }, d.name), d.kinds.join(', '),
          d.status === 'ok' ? badge('ok', 'installed, its SDK is present') : badge('warn', d.status + (d.detail ? `: ${d.detail}` : '')), d.hardware ? 'a camera' : 'not a camera (a stand-in)'])))),
    h('details', { id: 'how-to-start' }, h('summary', null, 'How to start a reader'), readerStart()),
  ];
}

const GROUPS = [
  ['new_unit', 'New', 'add each to your devices', newUnit],
  ['known_unit', 'Yours', null, known],
  ['new_model', 'Unknown model', 'the catalog has no page for it', newModel],
];

function group(key, title, todo, count, kids, attrs = {}) {
  return h('section', { class: 'dv-group', 'data-group': key, ...attrs }, h('h2', null, title, ' ', h('span', { class: 'dv-cnt num' }, count), todo ? h('span', { class: 'dv-todo' }, todo) : null), kids);
}

function sumline(c) {
  if (!c.devices) return h('span', { class: 'sumline', id: 'summary' }, 'Nothing is plugged in, or no reader sees it');
  const parts = [[c.new_unit, 'new'], [c.known_unit, 'yours'], [c.stale, 'changed since recorded'], [c.new_model, c.new_model === 1 ? 'unknown model' : 'unknown models']].filter(([n]) => n);
  return h('span', { class: 'sumline', id: 'summary' }, parts.flatMap(([n, w], i) => [i ? h('span', { 'aria-hidden': 'true' }, '·') : null, h('span', null, h('b', { class: 'num' }, n), ' ', w)]));
}

// under the devices, folded: what could keep a device from being found (a driver whose software is missing), and which readers looked
function folds(r, answer) {
  const need = (answer?.readers ?? []).flatMap((x) => (x.drivers ?? []).filter((d) => d.status !== 'ok').map((d) => ({ reader: x.name, ...d })));
  return h('div', { class: 'rl-folds' },
    fold('Something missing?', need.length ? `${plural(need.length, 'driver')} ${need.length === 1 ? 'needs' : 'need'} software` : null, [
      h('p', null, 'A device shows here when a reader on its computer has the driver for it. ', link('All drivers', 'drivers')),
      need.length ? h('ul', { class: 'links' }, need.map((d) => h('li', null, link(d.name, 'drivers?driver=' + encodeURIComponent(d.name)), h('span', { class: 'muted' }, ` on reader ${d.reader}${d.detail ? ': ' + d.detail : ''}`)))) : null,
    ], { id: 'missing', status: need.length ? 'warn' : null }),
    fold('Who looked', null, h('ul', { class: 'links' }, r.readers.map((x) => h('li', null, link(x.name, 'drivers?reader=' + encodeURIComponent(x.name)), ' ',
      h('span', { class: 'mono muted' }, x.address), ' ', h('span', { class: x.reachable ? 'muted' : 'why' }, x.reachable ? plural(x.devices, 'device') : x.why)))), { id: 'who-looked' }));
}

async function load() {
  try {
    const [r, readers] = await Promise.all([api('discover'), api('drivers').catch(() => null)]);
    const c = r.counts;
    pills([[c.devices, c.devices === 1 ? 'device seen' : 'devices seen']]);
    main.classList.add('wide', 'shelf');
    const empty = r.offers.find((o) => o.offer === 'nothing');
    put(main,
      pageHead(c.devices ? `${plural(c.devices, 'device')} found` : 'No device found', sumline(c), [
        h('span', { class: 'dv-looked', id: 'looked' }, `Looked at ${clock(r.checked_at)} \u00b7 `, link(r.readers_total ? `${r.readers_answered} of ${r.readers_total} readers answered` : 'no reader configured', 'drivers')),
        h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'rescan' }, 'Look again')]),
      recorded ? h('p', { id: 'dv-recorded', role: 'status' }, h('span', { id: 'rerecorded' }, badge('ok', 'recorded')), ' ', link(recorded.unit, unitHref(recorded.unit)), ': ', recorded.text) : null,
      accepted ? h('p', { id: 'dv-msg', role: 'status' }, h('span', { id: 'accepted' }, badge('ok', 'added')), ' ', link(accepted, unitHref(accepted)), ' is one of your devices now.') : null,
      GROUPS.map(([key, title, todo, make]) => (c[key] ? group(key, title, todo, c[key], r.offers.filter((o) => o.offer === key).map(make)) : null)),
      empty ? group('nothing', 'Nothing seen', empty.summary, c.nothing, nothing(empty), { 'data-offer': 'nothing' }) : folds(r, readers));
    document.getElementById('rescan').addEventListener('click', () => { accepted = null; recorded = null; load(); });
  } catch (e) { fail(main, e); }
}
load();
