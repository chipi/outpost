// Discover ("plug it in", RFC-0046 section 3.5): what every configured reader sees, against the inventory and the catalog (`GET /discover`).
// Four offers: a unit the inventory knows (with its stale check), a new unit of a known model (a record filled from the device, to be given a
// label and a place), a model the catalog lacks, and nothing seen. Accepting a new unit is one POST to /units: the Workshop writes the units
// file and, with it, the factory calibration as a file beside it (the reader's file, named by its sha256); no offer touches a robot profile or a sensor page.
import { api, badge, fail, h, link, pills, post, put, shell, table, unitHref } from './common.js';

const main = shell('Discover', null, {
  real: 'what each reader sees now, against the units file and the catalog',
  derived: 'which offer a device gets (a known unit, a new unit, a new model, nothing), the API\'s',
  notShown: 'USB: the Workshop does not look at it, a reader that has the device does',
});
const who = (d) => `${d.identity.maker} ${d.identity.model}, serial ${d.identity.serial}`;

function whereOf(kind, place, port) {
  if (kind === 'robot') return { robot: place, port };
  return { [kind]: place };
}

function newUnit(o) {
  const label = h('input', { class: 'ui-input', id: 'new-label', required: true, placeholder: 'e.g. DESK-2' });
  const kind = h('select', { class: 'ui-input', id: 'new-where-kind' }, ['desk', 'shelf', 'robot'].map((k) => h('option', { value: k }, k)));
  const place = h('input', { class: 'ui-input', id: 'new-where', required: true, placeholder: 'the desk, the shelf, or the robot' });
  const port = h('input', { class: 'ui-input', id: 'new-port', placeholder: 'port (a robot only)' });
  const note = h('p', { class: 'muted', id: 'accept-status', role: 'status' });
  const add = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'accept' }, 'Add to the inventory');
  add.addEventListener('click', async () => {
    try {
      if (!label.value.trim() || !place.value.trim()) throw new Error('give the unit a label and say where it is');
      if (kind.value === 'robot' && !port.value.trim()) throw new Error('a unit on a robot needs its port');
      const where = whereOf(kind.value, place.value.trim(), port.value.trim());
      const r = await post('units', { label: label.value.trim(), unit: { ...o.draft, where }, reader: o.reader });   // the reader's calibration file is saved beside the units file
      put(card, h('p', { id: 'accepted' }, badge('ok', 'added'), ' ', link(r.unit.label, unitHref(r.unit.label)), ' is in the inventory.'));
    } catch (e) { note.textContent = e.message; note.classList.add('error'); }
  });
  const d = o.draft;
  const card = h('section', { class: 'card', 'data-offer': 'new_unit' },
    h('header', null, h('h2', null, 'A new unit'), badge('info', 'not in the inventory')),
    h('p', null, `${who(o.device)}: a ${o.sensor.name} (reader ${o.reader}). `, h('span', { 'data-sensor-status': o.sensor.id }, badge(o.sensor.badge, o.sensor.status))),
    o.sensor.status === 'verified' ? null : h('p', { class: 'why', id: 'status-note' }, o.sensor.status === 'draft'
      ? 'The page of this model is a draft: no unit of it has been checked, so it is not known to work. Adding the unit is how it gets checked.' : 'The page of this model is retired.'),
    o.found_by ? h('p', { class: 'why', id: 'found-by' }, `How it was found: ${o.found_by}.`) : null,
    h('dl', { class: 'facts' }, [['Serial', d.serial], ['Firmware', d.firmware], ['Hardware revision', d.hardware_revision], ['Calibration sha256', d.factory_calibration && d.factory_calibration.sha256],
      ['Notes', d.notes]].flatMap(([k, v]) => [h('dt', null, k), h('dd', { class: k === 'Notes' ? '' : 'mono' }, v || 'not read')])),
    h('div', { class: 'toolbar' },
      h('label', null, 'Label', label), h('label', null, 'Where', kind), h('label', null, 'Place', place), h('label', null, 'Port', port), add),
    note);
  return card;
}

function offer(o) {
  if (o.offer === 'known_unit') {
    const s = o.stale;
    return h('section', { class: 'card', 'data-offer': 'known_unit' },
      h('header', null, h('h2', null, link(o.unit, unitHref(o.unit))), s.stale ? badge('stale', 'stale') : badge('ok', 'matches its record')),
      h('p', null, `${who(o.device)} (reader ${o.reader}) is in the inventory: nothing to add.`),
      s.reasons.map((r) => h('p', { class: 'why' }, r)));
  }
  if (o.offer === 'new_unit') return newUnit(o);
  if (o.offer === 'new_model') {
    return h('section', { class: 'card', 'data-offer': 'new_model' },
      h('header', null, h('h2', null, 'A model the catalog lacks'), badge('warn', 'no page')),
      h('p', null, `${who(o.device)} (reader ${o.reader}). ${o.summary}.`),
      o.found_by ? h('p', { class: 'why', id: 'found-by' }, `How it was found: ${o.found_by}.`) : null,
      h('p', { class: 'why' }, 'The Workshop does not draft the page yet and calls no agent; these are the steps by hand.'),
      h('ol', null, o.steps.map((s) => h('li', null, s))),
      h('ul', { class: 'links', 'data-new-model-links': '' }, o.links.map((l) => h('li', null, link(l.label, l.url, true)))));
  }
  return h('section', { class: 'card', 'data-offer': 'nothing' },
    h('header', null, h('h2', null, 'Nothing seen'), badge('neutral', o.summary)),
    o.readers.map((r) => h('p', { class: r.reachable ? 'muted' : 'error' }, `Reader ${r.name} (${r.address}): ${r.reachable ? 'reachable, no device' : r.why}`)),
    h('p', null, 'The Workshop does not look at USB itself: a reader that has the device does. These are the drivers each running reader has installed and the kinds they read: if none reads your sensor, it needs a driver (RFC-0046 section 3.3).'),
    (o.drivers || []).map((r) => h('div', { 'data-reader-drivers': r.reader },
      h('h3', null, `Reader ${r.reader}`),
      r.why ? h('p', { class: 'muted' }, r.why)
        : table(['Driver', 'Reads', 'Usable here', 'Kind of driver'], r.drivers.map((d) => [h('span', { class: 'mono' }, d.name), d.kinds.join(', '),
          d.status === 'ok' ? badge('ok', 'installed, its SDK is present') : badge('warn', d.status + (d.detail ? `: ${d.detail}` : '')), d.hardware ? 'a camera' : 'not a camera (a stand-in)'])))),
    h('p', null, o.how));
}

async function load() {
  try {
    const r = await api('discover');
    pills([[r.offers.length, r.offers.length === 1 ? 'offer' : 'offers']]);
    put(main, h('header', { class: 'toolbar' }, h('h1', null, 'Discover'), h('button', { class: 'ui-btn', type: 'button', id: 'rescan' }, 'Look again')), r.offers.map(offer));
    document.getElementById('rescan').addEventListener('click', load);
  } catch (e) { fail(main, e); }
}
load();
