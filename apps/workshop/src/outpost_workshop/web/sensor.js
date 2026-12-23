// A sensor page (PRD-007 FR2, UXS-003): the page as the API validated it, `GET /sensors/{id}`, in tabs: Facts, Documents, Settings, Units (`GET /units?sensor=`) and Driver. Every
// fact shows its value and unit, and its quote, source and locator when asked. The tab is kept in the address (history.replaceState).
import { api, badge, catalogTag, click, fail, h, icon, link, plural, post, setThing, shell, table, unitHref, put } from './common.js';
import { howItWorks } from './lessons.js';

const id = decodeURIComponent(location.pathname.split('/').pop());
const main = shell('Sensors', id, {
  real: 'the page as the maker\'s documents were read into it: each fact with its quote, source and date',
  derived: 'the stage and the status badge, the API\'s',
  notShown: 'whether a unit of this model works: only a verified page says so',
});
const text = (v) => (typeof v === 'string' ? v : JSON.stringify(v));

// "N facts · N the device can be checked on": a fact that names a `term` is one Promote compares with the device; the numbers are the API's `counts`
function drawFacts(facts, counts) {
  const rows = Object.entries(facts);
  if (!rows.length) return h('p', { class: 'muted' }, 'The page holds no fact.');
  return h('div', { class: 'pane-stack' }, h('p', { class: 'muted', id: 'facts-summary' }, `${plural(counts.facts, 'fact')} \u00b7 ${counts.facts_checkable} the device can be checked on`), table(['Fact', 'Value', 'Read', 'Quote and source'], rows.map(([name, f]) => [
    h('span', { class: 'mono' }, name),
    h('span', { class: 'num' }, text(f.value), f.unit ? ' ' + f.unit : ''),
    f.read_at,
    h('details', { class: 'fact-evidence' }, h('summary', null, 'Quote and source'),
      h('q', { class: 'fact-quote' }, f.quote),
      h('div', null, link(new URL(f.source).host, f.source, true), f.locator ? h('div', { class: 'why' }, f.locator) : null, ' ', badge(f.official ? 'ok' : 'neutral', f.official ? 'official' : 'not official'))),
  ])));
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
  return [
    h('p', { class: 'muted' }, 'After a unit passes ', h('span', { class: 'mono' }, 'outpost-sensor check --device ' + (p.driver || 'DRIVER') + ' --report FILE'),
      ' and a first session, give the report: the Workshop compares each fact that names a term with what the device reported, and on your confirmation marks this page verified in ', h('span', { class: 'mono' }, catalog), '.'),
    h('p', null, h('label', null, 'Report ', report), ' ', compare), out, problem];
}

// What was measured on units of this model, kept apart from the maker's facts (the operator's answer 7 of 2026-12-23): what is worth measuring, each `not measured` until a fact is kept, with the
// unit, the date and the conditions of the newest. The Workshop keeps them in its state folder; none is ever written into the page's own facts.
const MEASURED_WORDS = { stream: 'the unit page\'s "Keep as measured facts", from the reader\'s own numbers', ruler: 'the camera ruler on a unit\'s page (Measure), on a real image', bench: 'the LiDAR bench on a unit\'s page (Measure): not built yet' };
const valueText = (v, unit) => (Array.isArray(v) ? v.join(' \u00d7 ') : typeof v === 'number' ? String(+v.toPrecision(4)) : String(v)) + (unit ? ' ' + unit : '');
function drawMeasured(m) {
  const tag = (k, words) => h('span', { class: 'tag how', 'data-tag': k }, words);
  const heads = ['Fact', 'Value', 'What the maker says', 'How it is found', 'Measured on'];
  return h('div', { class: 'pane-stack' },
    h('p', { class: 'muted', id: 'measured-summary' }, 'Facts found on a unit of this model, not read from the maker. Each carries the unit it was measured on, the date, the conditions and how it was found, and sits beside the maker\'s facts: it is never mixed into them. Until one is kept the row says not measured.'),
    h('table', { class: 'list' }, h('thead', null, h('tr', null, heads.map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, m.wanted.map((w) => h('tr', { 'data-measured': w.key },
        h('td', null, h('span', { class: 'mono' }, w.key), h('div', { class: 'why' }, w.title)),
        h('td', null, w.measured ? [h('span', { class: 'num' }, valueText(w.measured.value, w.measured.unit)), ' ', tag('measured', 'measured')] : tag('not-measured', 'not measured'),
          w.basis ? h('div', { class: 'muted', 'data-basis': w.key, title: w.basis_why }, `${w.basis}: ${w.basis_why}`) : null),
        h('td', null, w.maker_says, ' ', tag('source', 'source')),
        h('td', null, MEASURED_WORDS[w.how]),
        h('td', null, w.measured ? [w.measured.unit_label, ', ', w.measured.date, w.measured.conditions ? `, ${w.measured.conditions}` : '', w.count > 1 ? ` (${w.count} kept)` : ''] : ''))))));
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

// the tabs, each with the summary the API's counts give (UXS-003): the Promote tab is a draft's alone, the thing that clears the draft
const tabsOf = (p, lessons, measured) => [['facts', 'Facts'], ...(measured.wanted.length ? [['measured', 'Measured']] : []), ['units', 'Units'], ['documents', 'Documents'], ['driver', 'Driver and match'], ['settings', 'Settings'], ...(lessons.length ? [['how', 'How it works']] : []),
  ...(p.status === 'draft' ? [['promote', 'Promote']] : [])];
let tab = new URLSearchParams(location.search).get('tab');
let TABS = [];
let loadHow = () => {};
let howNow = () => null;   // the lesson chosen on that tab, kept in the address   // asks for the lessons of this model the first time "How it works" is shown

function showTab(k) {
  tab = k;
  for (const [t] of TABS) {
    document.getElementById('tab-' + t)?.setAttribute('aria-selected', String(t === k));
    document.getElementById('tab-' + t)?.setAttribute('tabindex', t === k ? '0' : '-1');
    const panel = document.getElementById(t);
    if (panel) panel.hidden = t !== k;
  }
  if (k === 'how') loadHow();
  history.replaceState(null, '', location.pathname + (k === 'facts' ? '' : '?tab=' + k + (k === 'how' && howNow() ? '&lesson=' + encodeURIComponent(howNow()) : '')));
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

const kv = (k, v, o = {}) => h('div', null, h('dt', null, k), h('dd', { class: o.mono ? 'mono' : null, title: o.title ?? null }, v));

async function load(notice) {
  try {
    const [r, owned, measured] = await Promise.all([api('sensors/' + encodeURIComponent(id)), api('units?sensor=' + encodeURIComponent(id)).catch((e) => e), api('sensors/' + encodeURIComponent(id) + '/measured').catch(() => ({ wanted: [], facts: [] }))]);
    const p = r.sensor, c = r.counts;
    document.title = `${p.name} · Workshop`;
    setThing('Sensors', p.name);
    const lessons = r.lessons || [];   // the lessons that cover this model (RFC-0049); none, and the page has no "How it works"
    const how = lessons.length ? howItWorks(p.id, lessons) : null;
    loadHow = how ? how.load : () => {};
    howNow = how ? how.current : () => null;
    TABS = tabsOf(p, lessons, measured);
    if (!TABS.some(([k]) => k === tab)) tab = 'facts';  // an address naming a tab this page has not (Promote on a verified page) opens on Facts
    const ok = !(owned instanceof Error);
    const stale = ok ? owned.facets_matching.live?.stale ?? 0 : 0;
    const unitsSum = !ok ? '–' : owned.matched ? `${owned.matched}${stale ? ` · ${stale} stale` : ''}` : 'none';
    const match = p.match ? `${p.match.model}${p.match.usb ? ' · USB ' + Object.entries(p.match.usb).map(([k, v]) => `${k} ${v}`).join(', ') : ''}` : 'none';
    const summary = {
      facts: String(c.facts), units: unitsSum, documents: String(c.documents), driver: p.driver || 'none',
      settings: c.settings ? `${c.settings_set} of ${c.settings} set` : 'none', measured: `${measured.wanted.filter((w) => w.measured).length} of ${measured.wanted.length}`, how: plural(lessons.length, 'lesson'), promote: 'draft',
    };
    const panel = (k, ...kids) => h('section', { class: 'card', id: k, role: 'tabpanel', 'aria-labelledby': 'tab-' + k, hidden: k !== tab }, kids);
    const tabBtn = ([k, t], i) => click(h('button', { type: 'button', role: 'tab', id: 'tab-' + k, 'aria-controls': k, 'aria-selected': String(k === tab), tabindex: k === tab ? '0' : '-1', 'data-tab': k, class: k === 'promote' ? 'warn' : null },
      t, ' ', h('small', null, summary[k])), () => showTab(k));
    const promote = p.status !== 'draft' ? null
      : !r.catalog.startsWith('other:') ? panel('promote', drawPromote(p, r.catalog, (n) => load(n)))
        : panel('promote', h('p', { class: 'muted' }, `This page is in ${r.catalog}, someone else's catalog, which the Workshop only reads: take a copy into your own catalog to promote it.`));
    const tablist = h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'The page' }, TABS.map(tabBtn));
    tablist.addEventListener('keydown', (e) => {  // the arrow keys move between the tabs, as a tab strip does
      const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
      if (!d) return;
      const n = TABS[(TABS.findIndex(([k]) => k === tab) + d + TABS.length) % TABS.length][0];
      showTab(n);
      document.getElementById('tab-' + n).focus();
      e.preventDefault();
    });
    put(main,
      h('header', { class: 'card sensor-head' }, drawPicture(p, r.pictures),
        h('div', { class: 'sensor-id' },
          h('div', { class: 'sensor-title' }, h('h1', null, p.name), h('span', { class: 'muted' }, p.maker), h('span', { class: 'grow' }), h('span', { id: 'status' }, badge(r.badge, r.status)), catalogTag(r.catalog)),
          h('div', { class: 'sensor-kinds', 'aria-label': 'Kinds' }, r.kinds.map((k) => h('span', { class: 'kind-tag', title: k, 'data-kind': k }, r.kind_words[k] ? icon(r.kind_words[k].icon, 12) : null, r.kind_words[k]?.short ?? k))),
          drawStatus(p),
          h('dl', { class: 'kvgrid', id: 'sensor-details' },
            kv('Id', p.id, { mono: true }), kv('Driver', p.driver || 'none named', { mono: !!p.driver }), kv('Stage', `${r.stage.n} of ${r.stage.of}: ${r.stage.name}`, { title: 'The furthest of eight onboarding stages (RFC-0042), computed, never stored' }),
            kv('Revision', String(p.revision)), kv('Match', match, { mono: !!p.match }), kv('Units', unitsSum === 'none' ? 'none yet' : unitsSum),
            kv('Maker', p.maker), kv('Catalog', r.catalog), kv('Documents', String(c.documents))))),
      notice,
      tablist,
      panel('facts', drawFacts(p.facts, c)),
      measured.wanted.length ? panel('measured', drawMeasured(measured)) : null,
      panel('units', owned instanceof Error ? h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', owned.message) : drawUnits(p.id, owned.units)),
      panel('documents', p.documents.length
        ? table(['Title', 'Kind', 'Read', 'Archived'], p.documents.map((d) => [link(d.title, d.url, true), d.kind, d.read_at, d.archive ? 'yes' : 'no'])) : h('p', { class: 'muted' }, 'None listed.')),
      panel('driver', drawDriver(p)),
      panel('settings', drawSettings(p.settings)),
      promote,
      how ? panel('how', how.el) : null);
    if (tab === 'how') loadHow();
  } catch (e) { fail(main, e); }
}
load(null);
