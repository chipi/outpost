// A sensor page (PRD-007 FR2, UXS-003): the page as the API validated it, `GET /sensors/{id}`, in tabs: Facts, Documents, Settings, Units (`GET /units?sensor=`) and Driver. Every
// fact shows its value and unit, and its quote, source and locator when asked. The tab is kept in the address (history.replaceState).
import { api, badge, catalogTag, click, fail, h, link, post, setThing, shell, table, unitHref, put } from './common.js';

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
  return table(['Fact', 'Value', 'Read', 'Quote and source'], rows.map(([name, f]) => [
    h('span', { class: 'mono' }, name),
    h('span', { class: 'num' }, text(f.value), f.unit ? ' ' + f.unit : ''),
    f.read_at,
    h('details', { class: 'fact-evidence' }, h('summary', null, 'Quote and source'),
      h('q', { class: 'fact-quote' }, f.quote),
      h('div', null, link(new URL(f.source).host, f.source, true), f.locator ? h('div', { class: 'why' }, f.locator) : null, ' ', badge(f.official ? 'ok' : 'neutral', f.official ? 'official' : 'not official'))),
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
      const go = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'promote-go', disabled: !by.value.trim() }, 'Promote to verified');
      by.addEventListener('input', () => { go.disabled = !by.value.trim(); });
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
        h('p', null, h('label', null, 'Promoted by ', by), ' ', go, h('span', { class: 'why' }, ` Add your name to promote. Writes ${r.would_write.check} and sensor.json in ${r.would_write.folder}; you commit it.`)));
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

const TABS = [['facts', 'Facts'], ['documents', 'Documents'], ['settings', 'Settings'], ['units', 'Units'], ['driver', 'Driver']];
let tab = new URLSearchParams(location.search).get('tab');
if (!TABS.some(([k]) => k === tab)) tab = 'facts';

function showTab(k) {
  tab = k;
  for (const [t] of TABS) {
    document.getElementById('tab-' + t)?.setAttribute('aria-selected', String(t === k));
    const panel = document.getElementById(t);
    if (panel) panel.hidden = t !== k;
  }
  history.replaceState(null, '', location.pathname + (k === 'facts' ? '' : '?tab=' + k));
}

// the maker's own product picture, credited in the page (`pictures[].credit`): the credit is under it and its tooltip; more than one, a button each
function drawPicture(p, urls) {
  if (!urls.length) return null;
  const img = h('img', { src: urls[0], alt: `${p.name}, ${p.pictures[0].view} view`, title: p.pictures[0].credit, decoding: 'async' });
  const credit = h('figcaption', { class: 'why' }, p.pictures[0].credit);
  const pick = (i) => {
    img.setAttribute('src', urls[i]);
    img.setAttribute('alt', `${p.name}, ${p.pictures[i].view} view`);
    img.setAttribute('title', p.pictures[i].credit);
    credit.textContent = p.pictures[i].credit;
  };
  return h('figure', { class: 'picture', id: 'picture' }, h('div', { class: 'frame' }, img),
    urls.length > 1 ? h('div', { class: 'views' }, p.pictures.map((x, i) => click(h('button', { type: 'button', class: 'fchip', 'data-view': x.view }, x.view), () => pick(i)))) : null, credit);
}

// the units of this model, as the Inventory lists them (`GET /units?sensor=`): the place and the status each has
function drawUnits(id, units) {
  if (!units.length) return h('p', { class: 'muted' }, 'No unit of this model in the units file.');
  const heads = ['Unit', 'Place', 'Status', 'Since'];
  return h('div', null,
    h('table', { class: 'list' }, h('thead', null, h('tr', null, heads.map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, units.map((u) => h('tr', { 'data-unit': u.label },
        h('td', { 'data-label': 'Unit', class: 'c-label' }, link(u.label, unitHref(u.label))),
        h('td', { 'data-label': 'Place', class: 'c-where' }, u.where),
        h('td', { 'data-label': 'Status', class: 'c-status', title: u.problems.join('\n') || null }, badge(u.badge, u.problems.length ? 'problem' : u.status)),
        h('td', { 'data-label': 'Since', class: 'c-since' }, u.since ?? ''))))),
    h('p', { class: 'why' }, h('a', { href: './?sensor=' + encodeURIComponent(id), 'data-inventory': '' }, `${units.length} ${units.length === 1 ? 'unit' : 'units'} in Inventory`)));
}

async function load(notice) {
  try {
    const [r, owned] = await Promise.all([api('sensors/' + encodeURIComponent(id)), api('units?sensor=' + encodeURIComponent(id)).catch((e) => e)]);
    const p = r.sensor;
    document.title = `${p.name} · Workshop`;
    setThing('Sensors', p.name);
    const panel = (k, ...kids) => h('section', { class: 'card', id: k, role: 'tabpanel', 'aria-labelledby': 'tab-' + k, hidden: k !== tab }, kids);
    put(main,
      h('header', { class: 'card sensor-head' }, drawPicture(p, r.pictures),
        h('div', { class: 'sensor-id' }, h('h1', null, p.name),
          h('div', { class: 'chips' }, h('span', { class: 'muted' }, p.maker), h('span', { class: 'mono muted' }, p.id), h('span', { class: 'muted' }, `revision ${p.revision}`),
            r.kinds.map((k) => h('span', { class: 'mono' }, k)), badge('info', `stage ${r.stage.n} of ${r.stage.of}: ${r.stage.name}`), h('span', { id: 'status' }, badge(r.badge, r.status)), catalogTag(r.catalog)),
          drawStatus(p))),
      notice,
      p.status === 'draft' && !r.catalog.startsWith('other:') ? drawPromote(p, r.catalog, (n) => load(n))
        : p.status === 'draft' ? h('section', { class: 'card', id: 'promote' }, h('h2', null, 'Promote'), h('p', { class: 'muted' }, `This page is in ${r.catalog}, someone else's catalog, which the Workshop only reads: take a copy into your own catalog to promote it.`)) : null,
      h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'The page' }, TABS.map(([k, t]) => click(h('button', { type: 'button', role: 'tab', id: 'tab-' + k, 'aria-controls': k, 'aria-selected': String(k === tab) }, t), () => showTab(k)))),
      panel('facts', drawFacts(p.facts)),
      panel('documents', p.documents.length
        ? table(['Title', 'Kind', 'Read', 'Archived'], p.documents.map((d) => [link(d.title, d.url, true), d.kind, d.read_at, d.archive ? 'yes' : 'no'])) : h('p', { class: 'muted' }, 'None listed.')),
      panel('settings', drawSettings(p.settings)),
      panel('units', owned instanceof Error ? h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', owned.message) : drawUnits(p.id, owned.units)),
      panel('driver', drawDriver(p)),
      // The place of "How it works" (RFC-0049: the lessons that cover this model, `lessons` in this answer). It lands after the UXS-003 rebuild, in the operator's order:
      // reserved here, empty and hidden, so nothing else takes the spot; the lessons API exists and is not drawn.
      h('section', { id: 'how', hidden: true }));
  } catch (e) { fail(main, e); }
}
load(null);
