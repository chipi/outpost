// A sensor's page (PRD-007 FR2, UXS-003): in front its picture, what it sees drawn from its own facts, and its lessons; behind folds everything else the API gives (`GET /sensors/{id}`): the
// maker's facts with where each comes from, what was measured, your devices of this model (`GET /units?sensor=`), documents, driver, settings and, for a draft, Promote. The fold opened last is
// kept in the address (`?tab=`).
import { api, badge, catalogTag, click, drawing, fail, h, kindLook, link, plural, post, runHref, setThing, shell, table, unitHref, put } from './common.js';
import { coverOf } from './lesson-covers.js';
import { howItWorks } from './lessons.js';
import { seesFigure } from './sensor-view.js';
import { pageFolds } from './folds.js';
import { recognitionParts } from './recognition.js';
import { item, kindWords, pageHead, picture } from '../lib/parts/parts.js';
import { svg } from './sensorviews.js';

const id = decodeURIComponent(location.pathname.split('/').pop());
const main = shell('Sensors', id, {
  real: 'the page as the maker\'s documents were read into it: each fact with its quote, source and date',
  derived: 'the stage and the status badge, the API\'s',
  notShown: 'whether a unit of this model works: only a verified page says so',
});
const text = (v) => (typeof v === 'string' ? v : JSON.stringify(v));

// a fact's key in words (`depth_hfov_vga_deg` is "Depth hfov vga"; the key itself is its tooltip) and its value as a person writes it
const UNIT_END = /_(m|cm|mm|nm|deg|dps|hz|khz|px|ms|pct|g|v|mm|gbps|mp|dpm|modules)$/;
const LONG = { hfov: 'horizontal view', vfov: 'vertical view', dfov: 'diagonal view', fov: 'view', fps: 'pictures a second', res: 'resolution', imu: 'IMU', usb: 'USB', led: 'LED', ir: 'infrared', vga: 'VGA', adc: 'ADC', ai: 'AI', tops: 'TOPS', rvc2: 'RVC2', min: 'nearest', max: 'most' };
const factWords = (k) => { const w = k.replace(UNIT_END, '').split('_').map((x) => LONG[x] ?? x).join(' ').replace('nearest z', 'nearest depth'); return w[0].toUpperCase() + w.slice(1); };
const plainValue = (v) => (v === true ? 'yes' : v === false ? 'no' : Array.isArray(v) ? (v.length === 2 && v.every((x) => typeof x === 'number') ? `${v[0]} to ${v[1]}` : v.map(plainValue).join(', '))
  : v && typeof v === 'object' ? Object.entries(v).map(([k, x]) => `${k.replaceAll('_', ' ')}: ${plainValue(x)}`).join(', ') : String(v));
const plainUnit = (u) => (!u || u === '1' ? '' : u === 'deg' ? '\u00b0' : u.startsWith('deg/') ? '\u00b0' + u.slice(3) : ' ' + u);

// "N facts · N the device can be checked on": a fact that names a `term` is one Promote compares with the device; the numbers are the API's `counts`
function drawFacts(facts, counts) {
  const rows = Object.entries(facts);
  if (!rows.length) return h('p', { class: 'muted' }, 'The page holds no fact.');
  return h('div', { class: 'pane-stack' }, h('p', { class: 'muted' }, h('span', { id: 'facts-summary' }, `${plural(counts.facts, 'fact')} \u00b7 ${counts.facts_checkable} the device can be checked on`), '. Open one to see where it comes from.'),
    h('div', { class: 'factgrid' }, rows.map(([name, f]) => h('details', { class: 'fact-one', 'data-fact': name },
      h('summary', { title: name }, h('span', null, factWords(name)), h('b', null, /_px$/.test(name) && Array.isArray(f.value) ? f.value.join(' \u00d7 ') : plainValue(f.value), plainUnit(f.unit))),
      h('div', null, h('span', { class: 'mono why', 'data-fact-id': '' }, name), h('q', { class: 'fact-quote' }, f.quote), f.locator ? h('span', { class: 'why' }, f.locator) : null,
        h('span', { class: 'why' }, link(new URL(f.source).host, f.source, true), f.official ? ', the maker\u2019s own' : ', not the maker\u2019s own', `, read ${f.read_at}`))))));
}

// RFC-0046 amendment A4: what the status says, in words; a draft is never offered as known to work. The short words stand in front, the whole of it is under "About this page"
const statusSays = (p) => (p.status === 'verified' ? `Tried on a real one on ${p.verified.at}.` : p.status === 'retired' ? 'No longer made or used.' : 'From the maker\u2019s documents, not known to work yet.');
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
        h('td', null, w.measured ? [h('span', { class: 'num' }, valueText(w.measured.value, w.measured.unit)), ' ', tag(w.label, w.label)] : tag('not-measured', 'not measured'),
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

let howNow = () => null;   // the lesson chosen under "How it works", kept in the address
let loadHow = () => null;  // asks for the lessons of this model the first time that fold is open
const folds = pageFolds({ opened: (k) => (k === 'how' ? loadHow() : null), extra: (k) => (k === 'how' && howNow() ? '&lesson=' + encodeURIComponent(howNow()) : '') });
const { section } = folds;

// the maker's own product picture on its kind's colour, with its credit (`pictures[].credit`); more than one, a button each. A model with none shows its kind's drawing
function drawPicture(p, r) {
  const look = kindLook(r.kinds[0], r.kind_words);
  const own = p.pictures ?? [];
  const pic = picture({ kind: look.kind, picture: r.pictures.length ? { src: r.pictures[0], alt: `${p.name}, ${own[0].view} view`, ground: r.picture_ground } : r.kind_words[r.kinds[0]] ? drawing(r.kind_words[r.kinds[0]].icon) : null });
  const img = pic.querySelector('img'), credit = h('span', { class: 'why', id: 'credit' }, r.pictures.length ? own[0].credit : 'No picture of it yet.');
  if (img) { img.setAttribute('loading', 'eager'); img.title = own[0].credit; }
  const views = r.pictures.length > 1 ? h('div', { class: 'views' }, own.map((x, i) => click(h('button', { type: 'button', class: 'fchip', 'data-view': x.view, 'aria-pressed': String(i === 0) }, x.view), (e) => {
    img.src = r.pictures[i]; img.alt = `${p.name}, ${x.view} view`; img.title = x.credit; credit.textContent = x.credit;
    for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
  }))) : null;
  return h('figure', { class: 'look', id: 'picture' }, pic, h('figcaption', null, kindWords(r.kinds.map((k) => kindLook(k, r.kind_words))), views, credit));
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
    h('p', { class: 'why' }, h('a', { href: './?sensor=' + encodeURIComponent(id), 'data-inventory': '' }, `${units.length} ${units.length === 1 ? 'unit' : 'units'} in My devices`)));
}

// The newest bench that moved a target sideways, for the simulated sensor and for each of your own: at each distance the last bearing where the target was still read and the first where it was not
function drawBenched({ sessions, why }) {
  const side = (s, d, which) => s.width.find((w) => w.distance_m === d && w.side === which), one = (v) => `${v.toFixed(1)}\u00b0`;
  const said = (w) => (!w ? 'not tried' : w.last_seen_deg === null ? 'never read' : h('span', null, `read to ${one(w.last_seen_deg)}, `, w.first_lost_deg === null ? 'never lost' : `lost at ${one(w.first_lost_deg)}`,
    w.gaps.length ? h('span', { class: 'warn-ink' }, `; missed at ${w.gaps.map(one).join(', ')}`) : null));
  const drawn = (s, ds) => {
    const W = 320, H = 190, mid = H / 2, top = Math.max(...ds), wide = Math.max(...s.width.map((w) => w.first_lost_deg ?? w.last_seen_deg ?? 0)), k = Math.min(W - 40, (mid - 8) / Math.sin(Math.min(90, wide) * Math.PI / 180)) / top;
    const at = (d, a) => `${20 + d * k * Math.cos(a * Math.PI / 180)} ${mid - d * k * Math.sin(a * Math.PI / 180)}`, arc = (d, a, b, cls) => svg('path', { d: `M${at(d, a)}A${d * k} ${d * k} 0 0 1 ${at(d, b)}`, class: cls });
    const parts = ds.flatMap((d) => [['left', 1], ['right', -1]].flatMap(([name, sign]) => {
      const w = side(s, d, name);
      if (!w || w.last_seen_deg === null) return [];
      const order = (a, b) => (sign > 0 ? [b, a] : [-a, -b]);
      return [arc(d, ...order(0, w.last_seen_deg), 'bench-read'), w.first_lost_deg === null ? null : arc(d, ...order(w.last_seen_deg, w.first_lost_deg), 'bench-edge')].filter(Boolean);
    }));
    return h('figure', { class: 'wide-fig' }, svg('svg', { viewBox: `0 0 ${top * k + 44} ${H}`, role: 'img', 'aria-label': `Seen from above: at ${ds.map((d) => `${d} m`).join(' and ')}, how far to each side the target was read` },
      svg('path', { d: `M20 ${mid}H${20 + top * k}`, class: 'wide-maker' }), ...parts, svg('circle', { cx: 20, cy: mid, r: 5, class: 'wide-dot' })),
      h('figcaption', { class: 'muted' }, h('span', { class: 'wide-key', 'data-k': 'robot' }, 'read'), h('span', { class: 'wide-key', 'data-k': 'edge' }, 'where it was lost')));
  };
  return h('div', { id: 'benched' }, h('h3', null, 'On a bench'),
    sessions.length ? sessions.map((s) => {
      const ds = [...new Set(s.width.map((w) => w.distance_m))].sort((a, b) => a - b), made = s.mode === 'sim';
      return h('div', { class: 'wide-two', 'data-bench': s.unit }, drawn(s, ds), h('div', null,
        h('p', null, h('strong', null, made ? 'Simulated' : s.unit), ` \u00b7 a target ${s.target_is?.width_m ? `${Math.round(s.target_is.width_m * 1000) / 10} cm wide` : ''}${s.target_is?.material ? `, ${s.target_is.material}` : ''} moved to each side`),
        table(['Distance', 'To the left', 'To the right'], ds.map((d) => [`${d} m`, said(side(s, d, 'left')), said(side(s, d, 'right'))])),
        h('p', { class: 'muted' }, 'The angle is to the target\u2019s nearer edge. ', made ? 'A simulated sensor gives back the width it was given, so this shows that the bench works and says nothing of a real one. ' : null, (s.notes ?? []).map((n) => `${n.text[0].toUpperCase()}${n.text.slice(1)}. `)),
        h('p', null, h('a', { class: 'ui-btn', href: runHref(s), target: '_blank', rel: 'noopener', 'data-open': s.key }, 'Open in the Observatory'))));
    }) : h('p', { class: 'muted' }, why ?? 'No bench has measured this sensor yet.'));
}

// How wide it senses: the maker's angle and the one each robot's profile assumes. They are different quantities, so each is drawn and named on its own and none is called wrong.
function drawWide({ maker, robots }, benched) {
  const W = 320, H = 190, mid = H / 2, angles = [...maker.map((m) => m.angle_deg), ...robots.flatMap((r) => [r.sim, r.real]).filter((v) => v && v.angle_deg !== null).map((v) => v.angle_deg)];
  // one radius for all: only the angles are compared, never a distance
  const far = Math.min(W - 40, (mid - 6) / Math.sin((Math.min(Math.max(0, ...angles), 180) / 2) * Math.PI / 180));
  const wedge = (a, cls) => { const t = (a / 2) * Math.PI / 180, x = 20 + far * Math.cos(t), y = far * Math.sin(t); return svg('path', { d: `M20 ${mid}L${x} ${mid - y}A${far} ${far} 0 0 1 ${x} ${mid + y}z`, class: cls, 'data-angle': a }); };
  const seen = [...new Set(robots.flatMap((r) => [r.sim, r.real]).filter((v) => v && v.angle_deg !== null).map((v) => v.angle_deg))];
  const said = (v) => (!v ? 'no such sensor' : v.angle_deg === null ? 'not given' : h('span', null, `${v.angle_deg}\u00b0`, v.from ? h('span', { class: 'muted' }, ` ${v.from}`) : null));
  const same = (r) => r.sim && r.real && r.sim.angle_deg === r.real.angle_deg && r.sim.from === r.real.from;
  return h('div', { class: 'pane-stack', id: 'wide' }, h('div', { class: 'wide-two' },
    maker.length || seen.length ? h('figure', { class: 'wide-fig' },
      svg('svg', { viewBox: `0 0 ${far + 40} ${H}`, role: 'img', 'aria-label': [...maker.map((m) => `The maker's angle, ${m.angle_deg} degrees`), ...seen.map((a) => `a robot's angle, ${a} degrees`)].join('; ') },
        ...maker.map((m) => wedge(m.angle_deg, 'wide-maker')), ...seen.map((a) => wedge(a, 'wide-robot')), svg('circle', { cx: 20, cy: mid, r: 5, class: 'wide-dot' })),
      h('figcaption', { class: 'muted' }, maker.length ? h('span', { class: 'wide-key', 'data-k': 'maker' }, 'the maker\'s') : null, seen.length ? h('span', { class: 'wide-key', 'data-k': 'robot' }, 'a robot\'s') : null)) : null,
    h('div', null,
      h('h3', null, 'What the maker gives'),
      maker.length ? maker.map((m) => h('div', { 'data-maker': m.key }, h('p', null, h('strong', null, `${m.angle_deg}\u00b0`), ' ', link(factWords(m.key), m.source, true)), h('p', { class: 'muted' }, `\u201c${m.quote}\u201d`)))
        : h('p', { class: 'muted' }, 'The maker\'s pages do not say how wide it senses.'),
      h('h3', null, 'What each robot assumes'),
      robots.length ? table(['Robot', 'In the simulator', 'On the real robot'], robots.map((r) => [r.robot, said(r.sim), same(r) ? 'the same' : said(r.real)]))
        : h('p', { class: 'muted' }, 'No robot registered here says in its profile that it carries this sensor.'),
      h('p', { class: 'muted' }, (maker.length && robots.length ? 'These are not two answers to one question. The maker describes a part of the sensor; a robot\'s angle is the width within which its program expects a reading to come from. ' : '') + 'How wide this sensor really senses a thing depends on the thing, and only a bench can say. A robot whose profile does not name its sensor is not listed.'))), benched);
}

const kv = (k, v, o = {}) => h('div', null, h('dt', null, k), h('dd', { class: o.mono ? 'mono' : null, title: o.title ?? null }, v));

async function load(notice) {
  try {
    const [r, owned, measured, known] = await Promise.all([api('sensors/' + encodeURIComponent(id)), api('units?sensor=' + encodeURIComponent(id)).catch((e) => e), api('sensors/' + encodeURIComponent(id) + '/measured').catch(() => ({ wanted: [], facts: [] })), api('sensors/' + encodeURIComponent(id) + '/recognition').catch(() => null)]);
    const p = r.sensor, c = r.counts;
    document.title = `${p.name} · Workshop`;
    setThing('Sensors', p.name);
    main.classList.add('wide', 'shelf');
    const lessons = r.lessons || [];   // the lessons that cover this model (RFC-0049); none, and the page has no "How it works"
    const how = lessons.length ? howItWorks(p.id, lessons) : null;
    loadHow = how ? how.load : () => null;
    howNow = how ? how.current : () => null;
    const ok = !(owned instanceof Error), units = ok ? owned.units : [];
    const stale = ok ? owned.facets_matching.live?.stale ?? 0 : 0;
    const unitsSum = !ok ? 'could not load' : owned.matched ? `${owned.matched}${stale ? `, ${stale} stale` : ''}` : 'none yet';
    const match = p.match ? `${p.match.model}${p.match.usb ? ' · USB ' + Object.entries(p.match.usb).map(([k, v]) => `${k} ${v}`).join(', ') : ''}` : 'none';
    const promote = p.status !== 'draft' ? null
      : !r.catalog.startsWith('other:') ? drawPromote(p, r.catalog, (n) => load(n))
        : h('p', { class: 'muted' }, `This page is in ${r.catalog}, someone else's catalog, which the Workshop only reads: take a copy into your own catalog to promote it.`);
    const view = seesFigure(p, r.lessons), openLesson = (lid) => {
      const f = document.getElementById('fold-how');
      const loading = how.choose(lid);
      f.open = true;
      folds.keep('how');
      folds.land('how', loading);
    };
    const minis = lessons.map((lz) => {
      const cv = coverOf(lz);
      const a = item({ href: `${location.pathname}?tab=how&lesson=${encodeURIComponent(lz.id)}`, id: lz.id, name: cv?.name ?? lz.title, kinds: cv ? [{ kind: cv.kind, word: '' }] : [], picture: cv ? { art: cv.art } : null }, 'mini');
      return click(a, (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey) return;
        e.preventDefault();
        openLesson(lz.id);
      });
    });
    // a single lesson whose drawing stands in front already is opened from there, not shown twice
    const once = view?.dataset.of === 'lesson' && lessons.length === 1;
    if (once) view.querySelector('figcaption').append(h('div', null, click(h('button', { type: 'button', class: 'ui-btn', 'data-lesson': lessons[0].id }, 'Open the lesson'), () => openLesson(lessons[0].id))));
    put(main,
      pageHead(p.name, [p.maker, ' \u00b7 ', h('span', { id: 'status' }, badge(r.badge, r.status)), ' ', h('span', { id: 'status-say' }, statusSays(p))],
        [units.length ? h('a', { class: 'ui-btn ui-btn--primary', href: units.length === 1 ? unitHref(units[0].label) : './?sensor=' + encodeURIComponent(id) }, units.length === 1 ? `Open your ${units[0].label}` : `Your ${owned.matched} of them`)
          : h('a', { class: 'ui-btn ui-btn--primary', href: 'discover' }, 'Find devices')]),
      notice,
      h('div', { class: 'looks', 'data-one': !view }, drawPicture(p, r), view),
      recognitionParts(known),
      lessons.length && !once ? h('section', { class: 'shelf-sec', id: 'sensor-lessons' }, h('h2', null, 'Learn how it works'), h('div', { class: 'rl-minis' }, minis)) : null,
      h('div', { class: 'folds' },
        section('facts', 'Everything the maker says', plural(c.facts, 'fact'), drawFacts(p.facts, c)),
        how ? section('how', 'How it works', plural(lessons.length, 'lesson'), how.el) : null,
        r.carried ? section('wide', 'How wide it senses', r.carried.robots.length ? plural(r.carried.robots.length, 'robot') : 'no robot', drawWide(r.carried, h('div', { id: 'benched-here' }))) : null,
        measured.wanted.length ? section('measured', 'Measured on a real one', `${measured.wanted.filter((w) => w.measured).length} of ${measured.wanted.length}`, drawMeasured(measured)) : null,
        section('units', 'Your devices', unitsSum, ok ? drawUnits(p.id, units) : h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', owned.message), stale ? 'warn' : null),
        section('driver', 'Driver', p.driver || 'none yet', drawDriver(p)),
        section('settings', 'Settings', c.settings ? `${c.settings_set} of ${c.settings} set` : 'none', drawSettings(p.settings)),
        section('documents', 'Documents', String(c.documents), p.documents.length
          ? table(['Title', 'Kind', 'Read', 'Archived'], p.documents.map((d) => [link(d.title, d.url, true), d.kind, d.read_at, d.archive ? 'yes' : 'no'])) : h('p', { class: 'muted' }, 'None listed.')),
        promote ? section('promote', 'Mark it as working', 'after a real one passed its check', promote) : null,
        section('about', 'About this page', `${r.status}, ${r.catalog}`, [drawStatus(p), h('dl', { class: 'kvgrid', id: 'sensor-details' },
          kv('Id', p.id, { mono: true }), kv('Kinds', r.kinds.join(', '), { mono: true }), kv('Driver', p.driver || 'none named', { mono: !!p.driver }), kv('Stage', `${r.stage.n} of ${r.stage.of}: ${r.stage.name}`, { title: 'The furthest of eight onboarding stages (RFC-0042), computed, never stored' }),
          kv('Revision', String(p.revision)), kv('Match', match, { mono: !!p.match }), kv('Units', unitsSum), kv('Maker', p.maker), kv('Catalog', catalogTag(r.catalog)), kv('Documents', String(c.documents)))])));
    folds.start();
    const here = document.getElementById('benched-here');        // read apart: the page never waits for the Observatory
    if (here) api('sensors/' + encodeURIComponent(id) + '/width').then((b) => put(here, drawBenched(b)), (e) => put(here, h('h3', null, 'On a bench'), h('p', { class: 'error', role: 'alert' }, e.message)));
  } catch (e) { fail(main, e); }
}
load(null);
