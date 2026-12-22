// A sensor page (PRD-007 FR2): the page as the API validated it, `GET /sensors/{id}`. Every fact shows its value, unit, quote, source and locator.
import { api, badge, catalogTag, fail, h, link, post, setThing, shell, table, unitHref, put } from './common.js';

const id = decodeURIComponent(location.pathname.split('/').pop());
const main = shell('Sensors', id, {
  real: 'the page as the maker\'s documents were read into it: each fact with its quote, source and date',
  derived: 'the stage and the status badge, the API\'s',
  notShown: 'whether a unit of this model works: only a verified page says so',
});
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
    return h('p', { class: 'muted', id: 'status-note' }, `Verified on ${v.at} by ${v.by}: a unit passed outpost-sensor check and a first session. The check's output, serial removed: `, h('span', { class: 'mono' }, v.check), '.',
      (v.differences || []).length ? h('span', { id: 'verified-differences' }, ` The device reported ${v.differences.map((d) => `${d.fact} as ${text(d.device)} (the page says ${text(d.page)})`).join('; ')}.`) : null);
  }
  if (p.status === 'retired') return h('p', { class: 'muted', id: 'status-note' }, 'Retired: no longer made or used; kept so that old runs still resolve.');
  return h('p', { class: 'muted', id: 'status-note' }, 'Draft: written from the maker\'s documents. No unit of this model has been run through outpost-sensor check, so nothing here is known to work yet.');
}

const STATE = { agree: ['ok', 'agrees'], differ: ['error', 'differs'], not_reported: ['warn', 'not reported by the device'], not_checkable: ['neutral', 'not checkable by the device'] };

// RFC-0046 A5 step 3: the person names the report `outpost-sensor check --report` wrote, sees each fact compared with it, and confirms; the API does the comparing and the
// writing (ADR-0005), this only asks and shows
function drawPromote(p, catalog, reload) {
  const report = h('input', { class: 'ui-input', id: 'promote-report', placeholder: '/absolute/path/to/report.json', 'aria-label': 'Path of the check report, on this machine', size: '48' });
  const by = h('input', { class: 'ui-input', id: 'promote-by', placeholder: 'your name', 'aria-label': 'Your name, written into the page' });
  const compare = h('button', { class: 'ui-btn', type: 'button', id: 'promote-compare' }, 'Compare');
  const out = h('div', { id: 'promote-out', 'aria-live': 'polite' });
  const problem = h('div', { id: 'promote-problem', 'aria-live': 'polite' });  // beside the table, so a refused Promote leaves the comparison and the person's name where they were
  const body = (extra) => ({ report: report.value.trim(), ...extra });
  compare.addEventListener('click', async () => {
    put(problem);
    put(out, h('p', { class: 'muted' }, 'Comparing...'));
    try {
      const r = await post('sensors/' + encodeURIComponent(p.id) + '/compare', body({}));
      const accept = h('input', { type: 'checkbox', id: 'promote-accept' });
      const go = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'promote-go' }, 'Promote to verified');
      go.addEventListener('click', async () => {
        put(problem);
        try {
          const done = await post('sensors/' + encodeURIComponent(p.id) + '/promote', body({ by: by.value.trim(), accept_differences: accept.checked }));
          reload(h('p', { class: 'card', id: 'promote-done', role: 'status' }, badge('ok', 'verified'), ' ', done.next, '. Written: ', done.written.map((f) => h('span', { class: 'mono' }, f + ' ')), '(the Workshop runs no git).'));
        } catch (e) { put(problem, h('p', { class: 'error', role: 'alert', id: 'promote-error' }, badge('error', 'not promoted'), ' ', e.message)); }
      });
      put(out,
        h('p', { class: 'muted', id: 'promote-summary' }, `Report of ${r.report.date}: ${r.report.device.maker} ${r.report.device.model}, firmware ${r.report.device.firmware}, driver ${r.report.driver.name}; it passed. `,
          Object.entries(r.counts).map(([k, n]) => `${n} ${STATE[k][1]}`).join(', '), '.'),
        table(['Fact', 'Term', 'Page says', 'Device says', 'Result'], r.rows.map((x) => [
          h('span', { class: 'mono' }, x.fact), x.term ? h('span', { class: 'mono' }, x.term) : '', h('span', { class: 'num' }, text(x.page), x.unit ? ' ' + x.unit : ''),
          x.device === null ? '' : h('span', { class: 'num' }, text(x.device)), h('span', { 'data-fact': x.fact, 'data-result': x.status }, badge(...STATE[x.status]))])),
        r.differences.length ? h('p', { class: 'why' }, 'A fact that differs is not changed here: correct it with evidence in the page, or promote and record it in the page\'s verified block. ',
          h('label', null, accept, ' Record the differences and promote anyway')) : null,
        h('p', null, h('label', null, 'Promoted by ', by), ' ', go, h('span', { class: 'why' }, ` Writes ${r.would_write.check} and sensor.json in ${r.would_write.folder}; you commit it.`)));
    } catch (e) { put(out, h('p', { class: 'error', role: 'alert', id: 'promote-error' }, badge('error', 'cannot compare'), ' ', e.message)); }
  });
  return h('section', { class: 'card', id: 'promote' }, h('h2', null, 'Promote'),
    h('p', { class: 'muted' }, 'After a unit passes ', h('span', { class: 'mono' }, 'outpost-sensor check --device ' + (p.driver || 'DRIVER') + ' --report FILE'),
      ' and a first session, give the report: the Workshop compares each fact that names a term with what the device reported, and on your confirmation marks this page verified in ', h('span', { class: 'mono' }, catalog), '.'),
    h('p', null, h('label', null, 'Report ', report), ' ', compare), out, problem);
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

async function load(notice) {
  try {
    const r = await api('sensors/' + encodeURIComponent(id));
    const p = r.sensor;
    document.title = `${p.name} · Workshop`;
    setThing('Sensors', p.name);
    put(main, 
      h('header', { class: 'card' }, h('h1', null, p.name),
        h('div', { class: 'chips' }, h('span', { class: 'muted' }, p.maker), h('span', { class: 'mono muted' }, p.id), h('span', { class: 'muted' }, `revision ${p.revision}`),
          r.kinds.map((k) => h('span', { class: 'mono' }, k)), badge('info', `stage ${r.stage.n} of ${r.stage.of}: ${r.stage.name}`), h('span', { id: 'status' }, badge(r.badge, r.status)), catalogTag(r.catalog)),
        drawStatus(p)),
      notice,
      p.status === 'draft' && !r.catalog.startsWith('other:') ? drawPromote(p, r.catalog, (n) => load(n))
        : p.status === 'draft' ? h('section', { class: 'card', id: 'promote' }, h('h2', null, 'Promote'), h('p', { class: 'muted' }, `This page is in ${r.catalog}, someone else's catalog, which the Workshop only reads: take a copy into your own catalog to promote it.`)) : null,
      h('section', { class: 'card', id: 'driver' }, h('h2', null, 'Driver and match'), drawDriver(p)),
      h('section', { class: 'card', id: 'facts' }, h('h2', null, 'Facts'), drawFacts(p.facts)),
      h('section', { class: 'card' }, h('h2', null, 'Documents'), p.documents.length
        ? table(['Title', 'Kind', 'Read', 'Archived'], p.documents.map((d) => [link(d.title, d.url, true), d.kind, d.read_at, d.archive ? 'yes' : 'no'])) : h('p', { class: 'muted' }, 'None listed.')),
      h('section', { class: 'card' }, h('h2', null, 'Settings'), drawSettings(p.settings)),
      h('section', { class: 'card', id: 'units' }, h('h2', null, 'Units'), r.units.length
        ? h('div', { class: 'chips' }, r.units.map((u) => link(u, unitHref(u)))) : h('p', { class: 'muted' }, 'No unit of this model in the units file.')));
  } catch (e) { fail(main, e); }
}
load(null);
