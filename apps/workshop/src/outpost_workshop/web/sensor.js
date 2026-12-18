// A sensor page (PRD-007 FR2): the page as the API validated it, `GET /sensors/{id}`. Every fact shows its value, unit, quote, source and locator.
import { api, badge, catalogTag, fail, h, link, shell, table, unitHref, put } from './common.js';

const main = shell('Sensors');
const id = decodeURIComponent(location.pathname.split('/').pop());
const text = (v) => (typeof v === 'string' ? v : JSON.stringify(v));

function drawFacts(facts) {
  const rows = Object.entries(facts);
  if (!rows.length) return h('p', { class: 'muted' }, 'The page holds no fact.');
  return table(['Fact', 'Value', 'Quote', 'Source', 'Read'], rows.map(([name, f]) => [
    h('span', { class: 'mono' }, name),
    h('span', { class: 'num' }, text(f.value), f.unit ? ' ' + f.unit : ''),
    h('q', { class: 'fact-quote' }, f.quote),
    h('span', null, link(new URL(f.source).host, f.source, true), f.locator ? h('div', { class: 'why' }, f.locator) : null, ' ', badge(f.official ? 'ok' : 'neutral', f.official ? 'official' : 'not official')),
    f.read_at,
  ]));
}

// RFC-0046 amendment A4: what the status says, in words; a draft is never offered as known to work
function drawStatus(p) {
  if (p.status === 'verified') {
    const v = p.verified;
    return h('p', { class: 'muted', id: 'status-note' }, `Verified on ${v.at} by ${v.by}: a unit passed outpost-sensor check and a first session. The check's output, serial removed: `, h('span', { class: 'mono' }, v.check), '.');
  }
  if (p.status === 'retired') return h('p', { class: 'muted', id: 'status-note' }, 'Retired: no longer made or used; kept so that old runs still resolve.');
  return h('p', { class: 'muted', id: 'status-note' }, 'Draft: written from the maker\'s documents. No unit of this model has been run through outpost-sensor check, so nothing here is known to work yet.');
}

function drawDriver(page) {
  if (!page.driver) return h('p', { class: 'muted' }, 'No driver is named: this model is data only until one reads it.');
  const m = page.match;
  return h('dl', { class: 'facts' }, h('dt', null, 'Driver'), h('dd', { class: 'mono' }, page.driver),
    m ? [h('dt', null, 'Matched by model'), h('dd', { class: 'mono' }, m.model)] : null,
    m && m.usb ? [h('dt', null, 'Matched by USB'), h('dd', { class: 'mono' }, Object.entries(m.usb).map(([k, v]) => `${k} ${v}`).join(', '))] : null);
}

function drawSettings(settings) {
  const rows = Object.entries(settings).flatMap(([group, block]) => Object.entries(block).map(([name, s]) => [group, h('span', { class: 'mono' }, name), s.value === null ? 'not set' : text(s.value), `${s.evidence.length} sessions`, s.why]));
  return rows.length ? table(['Kind', 'Setting', 'Value', 'Evidence', 'Why'], rows) : h('p', { class: 'muted' }, 'The page holds no setting yet.');
}

async function load() {
  try {
    const r = await api('sensors/' + encodeURIComponent(id));
    const p = r.sensor;
    document.title = `${p.name} · Workshop`;
    put(main, 
      h('header', { class: 'card' }, h('h1', null, p.name),
        h('div', { class: 'chips' }, h('span', { class: 'muted' }, p.maker), h('span', { class: 'mono muted' }, p.id), h('span', { class: 'muted' }, `revision ${p.revision}`),
          r.kinds.map((k) => h('span', { class: 'mono' }, k)), badge('info', `stage ${r.stage.n} of ${r.stage.of}: ${r.stage.name}`), h('span', { id: 'status' }, badge(r.badge, r.status)), catalogTag(r.catalog)),
        drawStatus(p)),
      h('section', { class: 'card', id: 'driver' }, h('h2', null, 'Driver and match'), drawDriver(p)),
      h('section', { class: 'card', id: 'facts' }, h('h2', null, 'Facts'), drawFacts(p.facts)),
      h('section', { class: 'card' }, h('h2', null, 'Documents'), p.documents.length
        ? table(['Title', 'Kind', 'Read', 'Archived'], p.documents.map((d) => [link(d.title, d.url, true), d.kind, d.read_at, d.archive ? 'yes' : 'no'])) : h('p', { class: 'muted' }, 'None listed.')),
      h('section', { class: 'card' }, h('h2', null, 'Settings'), drawSettings(p.settings)),
      h('section', { class: 'card', id: 'units' }, h('h2', null, 'Units'), r.units.length
        ? h('div', { class: 'chips' }, r.units.map((u) => link(u, unitHref(u)))) : h('p', { class: 'muted' }, 'No unit of this model in the units file.')));
  } catch (e) { fail(main, e); }
}
load();
