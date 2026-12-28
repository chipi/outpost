// A unit's page: its record (`GET /units/{label}`), and, when a reader has the unit, the live view (libs/web/viewer) and the controls. The
// controls are drawn from what the reader declares (`device.settings`, `streams.list`, `device.capabilities`), never from a maker or a model: a
// bool is a switch, an enum a select, a range a slider with its unit, each with a short line (its sentence and its source) and, on demand, the full
// sentence, what it controls in the vocabulary, its values and its source. Learning the camera (V6) is the reader's numbers, a held depth frame and the
// numbers beside the live ones, and a note; the reader computes every number and the difference and verdict of a held one (`stats.compare`), this page only draws them. Whether the unit is stale
// (its firmware or calibration differs from its record) is the API's answer; it never blocks the view. Record and Snapshot open a run (RFC-0042's
// amendment of 2026-12-22): this page names the unit and the preset, the Workshop builds the run's header and the reader writes the run into the data folder.
// The unit's runs are the Workshop's own answer (`GET /units/{label}/runs`, read through the Observatory's API), each opened in the Observatory's page;
// only a plain-file recording from before (the reader's own folder) is replayed here, from the reader's recordings address. The page writes nothing.
// The page is UXS-003's device page: the live picture in a card with its view switch and a sentence from the stats numbers; beside it what the sensor sees and the folds asked for most
// (Streams, Settings, Numbers now, Checks); under both, the rest as folds (folds.js), closed until asked for, each with its own address. What happened holds Moments (the unit's stored events
// and this page session's own, marked so) and Lanes (the stats numbers this page has received since it opened).
import { api, badge, drawing, fail, h, keepReaderToken, kindLook, link, onLoopback, plural, post, readerToken, sensorHref, shell, table, put } from './common.js';
import { howItWorks } from './lessons.js';
import { imuView, tofView } from './sensorviews.js';
import { cameraView, detectionsView } from './cameraviews.js';
import { legoViews } from './legoview.js';
import { pageFolds } from './folds.js';
import { seesFigure } from './sensor-view.js';
import { kindWords, pageHead, picture } from '../lib/parts/parts.js';
import { mount, live as liveSource, recorded } from '../lib/viewer/viewer.js';

const label = decodeURIComponent(location.pathname.split('/').pop());
const main = shell('My devices', label, {
  real: 'the unit\'s record and, when a reader has it, the reader\'s streams, settings and numbers, now; the unit\'s runs from the Observatory; this page session\'s own events, marked',
  derived: 'the stale check and every number\'s difference and verdict, the API\'s and the reader\'s; the lanes, drawn from the stats numbers received since this page opened',
  notShown: 'the live view, the controls and the lanes of a unit no reader has; latency, which nothing measures',
});
// a stream's shape as the page says it: an image has a size and a rate, a stream that is no image (an imu, a pose, a scan) has no size, so its rate only; the reader's width and height 0
// are its honest "no size", never a size to print. A detections stream's size is its image's.
const IMAGE_KINDS = ['image', 'depth_image', 'depth_confidence'];
const shapeText = (m) => (IMAGE_KINDS.includes(m.kind) || m.kind === 'detections' ? `${m.width} x ${m.height}, ${m.fps} fps` : `${m.fps} fps`);

// the vocabulary types a setting of each type may control (the reader checks it too): picks the right definition of a name two kinds define
const FITS = { bool: ['bool'], enum: ['enum', 'text'], range: ['number'] };
// a model's page names the model with its maker in front already for some makers ("SLAMTEC RPLIDAR C1"), for others not ("RPLIDAR C1" alone): the maker is said once either way
const modelName = (maker, name) => (maker && name && !name.toLowerCase().startsWith(maker.toLowerCase()) ? `${maker} ${name}` : name || maker || '');
const text = (v) => (v === null || v === undefined ? 'not recorded' : typeof v === 'string' ? v : JSON.stringify(v));
// made once, not in drawControls: every redraw of the controls (a setting applied, a refresh) would otherwise put back an empty field
// and drop a note being typed
const presetNote = h('input', { class: 'ui-input', id: 'preset-note', placeholder: 'note (optional)', 'aria-label': 'Preset note', maxlength: '200' });

// JSON-RPC to the reader through the Workshop, which holds the controller; a reader's error reaches the caller as an Error with its words
function rpcTo(url) {
  let id = 0;
  return async (method, params) => {
    const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
    const body = await r.json();
    if (body.error && !body.jsonrpc) throw new Error(`${body.error.code}: ${body.error.message}`);
    if (body.error) throw new Error(body.error.data && body.error.data.code ? `${body.error.data.code}: ${body.error.message}` : body.error.message);
    return body.result;
  };
}

const utc = (ms) => new Date(ms).toISOString().slice(0, 19).replace('T', ' ');
// a sha256 is shown in twelve characters, the whole one in its tooltip
const short = (v) => (typeof v === 'string' && /^[0-9a-f]{64}$/.test(v) ? v.slice(0, 12) : v);
const NS = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };

// a stream's name in words: the kind table's short word for its kind (capitalised), or the reader's own stream name when the kind has none; two streams of one kind keep the reader's name too
let KIND_WORDS = {};
const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);
function streamTitle(kind, name, sameKind = 1) {
  const short = KIND_WORDS[kind] && KIND_WORDS[kind].short;
  return short ? (sameKind > 1 ? `${cap(short)} ${name}` : cap(short)) : name;
}
// a setting's name in words: the vocabulary's label when it has one (it has none today), else the reader's own name with its dots and underscores as spaces
const settingTitle = (s, defs) => (defs.find((d) => d.label) || {}).label || cap(s.name.replace(/[._]+/g, ' '));

// the words the bar and the empty view say for a unit no reader has (`live.state`, the Live column's words and `unplugged`)
const DOWN = { offline: 'reader offline', unplugged: 'unit unplugged', no_reader: 'no reader' };

// live (or why not) on the picture's corner, and one stream's rate and dropped count, named, as what the numbers' fold says of itself; the numbers are the reader's stats
function makePills() {
  const word = h('span', { id: 'p-livet' }, 'Waiting'), live = h('span', { class: 'pill live-mark', id: 'p-live', 'data-state': 'idle' }, h('span', { class: 'dot', 'aria-hidden': 'true' }), word);
  const rate = h('b', { class: 'num', id: 'p-rate' }), drops = h('b', { class: 'num', id: 'p-drop' }), of = h('span', { id: 'p-rate-of' });
  const hint = h('span', { class: 'now-hint', hidden: true }, h('span', { title: 'The rate the reader gives for this stream: the first depth stream that is on, else the first stream' }, of, rate, ' fps'), ' \u00b7 ',
    h('span', { title: 'Frames the reader has counted as missing on this stream since it started: a running total, not a rate' }, drops, ' dropped since start'));
  const set = ({ state, stream = null, fps = null, dropped = null }) => {
    of.textContent = stream ? `${stream} ` : '';
    live.dataset.state = state;
    word.textContent = cap(DOWN[state] || state);
    hint.hidden = fps === null;
    rate.textContent = fps === null ? '-' : String(fps);
    drops.textContent = dropped === null ? '-' : String(dropped);
  };
  return Object.assign(set, { live, hint });
}

// What happened, in a fold. Moments are real events only: the unit's runs (recordings and snapshots, from the Observatory through the Workshop), its re-records (from
// its history), and this page session's own events (a stream switched, a preset saved or applied, a setting changed), which say so. Lanes draw the stats numbers the
// reader has sent since this page opened: one stream's numbers as received, drawn; the only comparison is whether its dropped count rose between two of them.
const WINDOW_MS = 60000;
const NOW_MS = 60000;   // how long the newest Moment says "now"
function makeStrip() {
  const stored = { explore: [], snapshots: [], history: [], why: null }, session = [];
  let level = 'moments', samples = [], lanesWhy = 'Nothing to show: no frames are coming from the reader.', follow = null;
  const title = h('h2', { id: 'strip-title' });
  const momentsEl = h('div', { class: 'moments', id: 'moments' });
  const lanesEl = h('div', { class: 'lanes', id: 'lanes', hidden: true });
  const nodata = h('p', { class: 'nodata', id: 'nodata', hidden: true });
  const buttons = [['moments', 'Moments'], ['lanes', 'Lanes']].map(([k, t]) => h('button', { type: 'button', 'data-level': k, 'aria-pressed': String(k === level) }, t));
  const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Level' }, buttons);
  const count = h('span', { id: 'happened' });
  const el = h('section', { class: 'u-strip', 'aria-label': 'What happened' }, h('header', null, title, seg), momentsEl, lanesEl, nodata);

  function events() {
    const out = [];
    for (const [rows, what] of [[stored.explore, 'Recording'], [stored.snapshots, 'Snapshot']]) {
      for (const x of rows) {
        if (!x.started_at_ns) continue;
        const bits = [x.status, x.length_s === undefined || x.length_s === null ? null : `${Number(x.length_s).toFixed(1)} s`].filter(Boolean);
        out.push({ t: x.started_at_ns / 1e6, kind: what.toLowerCase(), title: what, text: bits.join(' · '), href: x.href ? runHref(x) : null, key: x.key });
      }
    }
    for (const x of stored.history) if (/re-recorded from the device/.test(x.by || '') && Date.parse(x.at)) out.push({ t: Date.parse(x.at), day: true, kind: 'rerecord', title: 'Re-recorded', text: x.by });
    for (const x of session) out.push({ ...x, kind: 'session' });
    return out.sort((a, b) => b.t - a.t);
  }
  function drawMoments() {
    const list = events();
    count.textContent = list.length ? plural(list.length, 'moment') : 'nothing yet';
    put(momentsEl, list.length ? list.map((m, i) => {
      // today's events are a time of day, as the mockup has them (the whole date is the tooltip); an older one keeps its date
      const when = m.day ? new Date(m.t).toISOString().slice(0, 10) : utc(m.t).slice(0, 10) === new Date().toISOString().slice(0, 10) ? utc(m.t).slice(11) : utc(m.t);
      // the newest is the current card; it says "now" for a minute, which the timer below takes away
      const now = i === 0 && !m.day && Date.now() - m.t < NOW_MS ? h('span', { class: 'now', 'data-t': String(m.t) }, 'now') : null;
      const body = [h('span', { class: 't', title: m.day ? null : `${utc(m.t)} UTC` }, h('i', { 'aria-hidden': 'true' }), when, now, m.kind === 'session' ? h('span', { class: 'tag' }, 'this session') : null), h('b', null, m.title), h('p', { title: m.text }, m.text)];
      const at = { class: 'mo', 'data-moment': m.kind, ...(i === 0 ? { 'aria-current': 'true' } : {}) };
      return m.href ? h('a', { ...at, href: m.href, target: '_blank', rel: 'noopener', title: m.key }, body) : h('div', at, body);
    }) : h('p', { class: 'nodata', id: 'moments-empty' }, stored.why ? `${stored.why} ` : '', 'Nothing has happened to show: no recording or snapshot of this unit, no re-record, and nothing done on this page yet.'));
  }

  const W = 600, H = 100;
  // a lane's line and area over the window, a dot where the dropped count rose between two numbers received, and a tick for each moment of the window
  function lane(name, unit, rows, hi, mark, k) {
    const t0 = Date.now() - WINDOW_MS, shown = rows.filter((p) => p.t >= t0);
    const X = (t) => ((t - t0) / WINDOW_MS) * W, Y = (v) => H - 8 - (Math.min(hi, Math.max(0, v)) / hi) * (H - 16);
    const at = `grid-row:${k + 1}`;
    const chart = h('div', { class: 'ch', 'data-lane': name.toLowerCase(), style: at });
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none', role: 'img', 'aria-label': `${name} over the last 60 s` });
    if (shown.length > 1) {
      const line = 'M' + shown.map((p) => `${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join('L');
      svg.append(svgEl('path', { class: 'la', d: `${line}L${X(shown.at(-1).t).toFixed(1)},${H}L${X(shown[0].t).toFixed(1)},${H}Z` }), svgEl('path', { class: 'lc', d: line }));
    }
    chart.append(svg);
    if (mark) shown.forEach((p, i) => { if (i && p.stream === shown[i - 1].stream && p.drops > shown[i - 1].drops) chart.append(h('i', { class: 'ldrop', title: 'dropped frames: the count rose', style: `left:${(X(p.t) / W * 100).toFixed(2)}%;top:${Y(p.v) / H * 100}%` })); });
    const last = rows.at(-1);
    return [h('div', { class: 'ln', style: at }, name, h('small', null, unit)), chart, h('div', { class: 'lv', style: at }, last ? String(last.v) : '-', h('small', null, unit.split(' ')[0]))];
  }
  function drawLanes() {
    if (level !== 'lanes' || lanesEl.hidden) return;
    const rate = samples.filter((p) => p.rate !== null).map((p) => ({ t: p.t, v: Math.round(p.rate), drops: p.drops, stream: p.stream }));
    const fill = samples.filter((p) => p.fill !== null).map((p) => ({ t: p.t, v: Math.round(p.fill * 100) }));
    const t0 = Date.now() - WINDOW_MS;
    const ticks = events().filter((m) => !m.day && m.t >= t0).map((m) => h('div', { class: 'tk', 'data-moment': m.kind, style: `left:${((m.t - t0) / WINDOW_MS * 100).toFixed(2)}%`, title: `${utc(m.t)} ${m.title}` }));
    const rows = [...lane('Rate', 'fps', rate, Math.max(1, ...rate.map((p) => p.v)), true, 0), ...(fill.length ? lane('Fill', '% valid', fill, 100, false, 1) : [])];
    lanesEl.dataset.samples = String(samples.length);
    lanesEl.style.setProperty('--lanes', String(fill.length ? 2 : 1));
    put(lanesEl, rows, h('div', { class: 'tks' }, ticks), h('div', { class: 'ax' }, [['-60 s', 0], ['-45', 25], ['-30', 50], ['-15', 75], ['now', 100]].map(([t, p]) => h('span', { style: `left:${p}%` }, t))));
  }
  function paint() {
    const down = lanesWhy !== null && level === 'lanes';
    momentsEl.hidden = level !== 'moments';
    lanesEl.hidden = level !== 'lanes' || lanesWhy !== null;
    nodata.hidden = !down;
    nodata.textContent = down ? lanesWhy : '';
    put(title, level === 'moments' ? ['Moments ', h('small', null, 'newest first')]
      : ['The last 60 s ', h('small', null, 'from the stats numbers this page has received since it opened, about two a second · dots mark where the dropped count rose · latency: not measured')]);
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.level === level)));
    if (level === 'moments') drawMoments(); else drawLanes();
  }
  buttons.forEach((b) => b.addEventListener('click', () => { level = b.dataset.level; paint(); }));
  paint();
  setInterval(() => { for (const n of momentsEl.querySelectorAll('.now')) if (Date.now() - Number(n.dataset.t) >= NOW_MS) n.remove(); }, 5000);
  return {
    el, count,
    setRuns(explore, snapshots, why = null) { stored.explore = explore; stored.snapshots = snapshots; stored.why = why; if (level === 'moments') drawMoments(); },
    setHistory(history) { stored.history = history; if (level === 'moments') drawMoments(); },
    // `why` is null once a reader is giving numbers, else the sentence for the empty Lanes
    setLanes(why) { lanesWhy = why; paint(); },
    addSession(titleText, text) { session.push({ t: Date.now(), title: titleText, text }); if (level === 'moments') drawMoments(); },
    // one stats message: one stream's own numbers as the reader sent them (`name`, chosen by the caller)
    addStats(m, name) {
      const s = m.streams[name] || {};
      samples.push({ t: Date.now(), stream: name, rate: typeof s.rate_hz === 'number' ? s.rate_hz : null, fill: typeof s.fill === 'number' ? s.fill : null, drops: s.drops || 0 });
      if (samples.length > 400) samples = samples.filter((p) => p.t >= Date.now() - WINDOW_MS);
      drawLanes();
    },
    get samples() { return samples; },
  };
}

// the unit's runs as the Workshop reads them through the Observatory: recordings (explore) and snapshots, one question for each
async function fetchRuns(unitLabel) {
  const base = `units/${encodeURIComponent(unitLabel)}/runs`;
  const [explore, snaps] = await Promise.all([api(base), api(`${base}?role=snapshot`)]);
  return { explore, snaps };
}

const fact = (k, v, title) => [h('dt', null, k), h('dd', title ? { title } : null, v)];

async function load() {
  try {
    const q = encodeURIComponent(label);
    const [r, lv, all] = await Promise.all([api(`units/${q}`), api(`units/${q}/live`), api(`units?q=${q}&limit=100`)]);
    const u = r.unit, rec = r.record;
    const page = u.sensor_name ? await api(`sensors/${encodeURIComponent(u.sensor)}`).catch(() => null) : null;   // a unit whose model has no page asks for none
    document.title = `${u.label} · Workshop`;
    const setPills = makePills();
    const strip = makeStrip();
    strip.setHistory(r.history);
    const stale = lv.stale;
    const chips = [badge(u.badge, u.problems.length ? 'problem' : u.status), stale ? (stale.stale ? badge('stale', 'stale') : badge('ok', 'matches its record')) : null];
    const dev = lv.reader ? lv.reader.device : null, ident = dev ? dev.identity || {} : {};
    KIND_WORDS = all.kind_words || {};
    const here = onLoopback(), lessons = (page && page.lessons) || [];   // the lessons that cover the unit's model (RFC-0049): its "How it works", none when no lesson does
    const how = lessons.length ? howItWorks(u.sensor, lessons) : null;
    const folds = pageFolds({ opened: (k) => (k === 'how' && how ? how.load() : null), extra: (k) => (k === 'how' && how && how.current() ? '&lesson=' + encodeURIComponent(how.current()) : '') });
    const { section } = folds;
    const hint = (id) => h('span', { id });      // what a fold holds, kept up to date by what fills it
    const streamsBox = h('div', { id: 'streams' }), streamCount = hint('stream-count');

    const fc = rec.factory_calibration;
    const calibration = h('section', { class: 'u-sec', id: 'calibration' }, h('h3', null, 'Calibration ', h('small', null, 'factory file read')),
      fc || r.calibration.length ? h('dl', { class: 'kv' },
        fc ? [fact('File', h('span', { class: 'n' }, fc.file)), fact('sha256', h('span', { class: 'n' }, fc.sha256 ? short(fc.sha256) : `not recorded (${fc.sha256_reason})`), fc.sha256 || undefined), fact('Read', h('span', { class: 'n' }, fc.read_at))] : null,
        r.calibration.map((c) => fact(c.name, h('span', { class: 'n' }, `${text(c.value)}, ${c.evidence} sessions`)))) : h('p', { class: 'muted' }, 'None recorded.'));
    const details = h('section', { class: 'u-sec', id: 'details' }, h('dl', { class: 'kv' },
      fact('Model', u.sensor_name ? link(u.sensor_name, sensorHref(u.sensor)) : text(u.sensor)),
      fact('Serial', h('span', { class: 'n' }, text(u.serial))), fact('Firmware', h('span', { class: 'n' }, text(u.firmware))),
      dev ? fact('Link', linkText(dev.link)) : null,
      lv.reader ? fact('Reader', lv.reader.name, lv.reader.ws || lv.reader.rpc) : null,
      fact('Place', u.where), fact('Since', h('span', { class: 'n' }, text(u.since))),
      page ? fact('Catalog', page.catalog) : null,
      page && (page.sensor.driver || ident.sdk) ? fact('Driver', [page.sensor.driver || null, ident.sdk ? h('span', { class: 'n u', title: 'the SDK the driver is built on' }, ` ${ident.sdk}`) : null]) : null,
      rec.hardware_revision ? fact('Revision', rec.hardware_revision) : null, rec.acquired ? fact('Acquired', rec.acquired) : null),
      rec.notes ? h('p', { class: 'muted', id: 'record-notes' }, h('b', null, 'Notes: '), rec.notes) : null);
    const history = r.history.length ? h('section', { class: 'u-sec', id: 'history' }, h('h3', null, `History (${r.history.length})`), table(['At', 'Where', 'By'], r.history.map((x) => [x.at, x.where, x.by]))) : null;
    const about = section('about', 'About this device', u.where, h('div', { class: 'about-two' }, details, h('div', { class: 'pane-stack' }, calibration, history)));
    const checks = section('checks', 'Checks', !stale ? 'when it is connected' : stale.stale ? 'differs from its record' : 'matches its record',
      stale ? [stale.reasons.map((x) => h('p', { class: 'why', 'data-stale-reason': '' }, cap(x) + '.')), h('div', { id: 'stale-checks' }, staleChecks(stale)), stale.stale && here ? rerecord(u.label) : null]   // Re-record is a POST: from another machine it is refused without the token, and a remote page is view only
        : h('p', { class: 'muted' }, 'Its firmware and calibration are compared with its record while a reader has it.'), stale && stale.stale ? 'stale' : null);

    const view = h('section', { class: 'u-centre look', 'aria-label': `${u.label}'s live picture` });
    const side = h('aside', { class: 'u-side', 'aria-label': 'What it sees, its streams and settings' }), below = h('div', { class: 'folds' });
    const actions = h('span', { class: 'u-actions' }), doing = h('div', { id: 'doing' });      // the buttons at the top, and a line that says what they did
    const notice = takeNotice();
    main.classList.add('wide', 'shelf', 'unit');
    main.dataset.state = lv.state;
    put(main,
      pageHead(u.label, [u.sensor_name ? link(modelName(u.maker, u.sensor_name), sensorHref(u.sensor)) : text(u.sensor), h('span', { id: 'unit-chips' }, chips), h('span', { id: 'unit-kinds' }, kindWords(u.kinds.map((k) => kindLook(k, KIND_WORDS))))], [actions]),
      u.problems.map((p) => h('p', { class: 'why', 'data-problem': '' }, p)),
      notice ? h('p', { id: 'rerecord-done', role: 'status' }, badge('ok', 'recorded'), ' ', notice) : null, doing,
      h('div', { class: 'bench-front' }, view, side), below);
    const parts = { streamsBox, streamCount, checks, about, setPills, strip, how, folds, section, hint, actions, doing, side, below, page, sees: page ? seesFigure(page.sensor, lessons) : null, modelTools: r.model_tools || null };
    parts.start = () => { folds.start(); if (stale && stale.stale) folds.show('checks'); };      // a record that differs: its reasons are open, and first beside the picture
    const howFold = () => (how ? section('how', 'How it works', plural(lessons.length, 'lesson'), how.el) : null);
    parts.howFold = howFold;
    parts.happened = strip.count;

    if (!lv.reader) {
      setPills({ state: lv.state });
      strip.setLanes('Nothing to show: no frames are coming from the reader.');
      const inertial = u.kinds.includes('imu') || u.kinds.includes('gyro');
      const learnBox = h('div', { id: 'sensor-learn', class: 'bench', hidden: true });   // an inertial unit no reader has: what each panel needs, and the lesson's numbers
      const nums = h('div', { class: 'u-nums' }, h('section', { class: 'u-sec' }, h('p', { class: 'muted' }, 'No reader has this unit, so there are no numbers.')));
      const own = page && page.pictures.length ? { src: page.pictures[0], alt: `${u.sensor_name}, picture of its model`, ground: page.picture_ground } : KIND_WORDS[u.kinds[0]] ? drawing(KIND_WORDS[u.kinds[0]].icon) : null;
      put(actions, h('a', { class: 'ui-btn ui-btn--primary', href: 'discover' }, 'Find devices'));
      put(view, picture({ kind: u.kinds.length ? kindLook(u.kinds[0], KIND_WORDS).kind : null, picture: own }), setPills.live,
        h('div', { class: 'look-say', id: 'live-empty', 'data-state': lv.state }, h('h2', { id: 'cap-h' }, 'No live view'), h('p', { class: 'why', id: 'live-why' }, cap(lv.why))));
      put(side, parts.sees, h('div', { class: 'folds' }, offeredStreams(page, lv, section), section('now', 'Numbers now', 'none', nums), checks));
      put(below, inertial ? section('learn', 'Learning the sensor', '', learnBox) : null, section('moments', 'What happened', parts.happened, strip.el), howFold(), about);
      if (inertial) imuView({ unit: u, viewer: null, api, post, learnBox, right: nums });
      folds.start();
      loadRuns(u.label, strip);
      return;
    }
    if (here && page && page.sensor && page.sensor.driver === 'lego' && lv.reader.stream) await legoLive(view, parts, lv, u, rec);
    else await (here ? liveView(view, parts, lv, u) : remoteView(view, parts, lv, u));
  } catch (e) { main.classList.remove('unit', 'wide', 'shelf'); fail(main, e); }
}

// A LEGO sensor's unit (ADR-0042's amendment of 2026-12-23): its reader is the robot's gate's, one stream of it is this unit's, and nothing is switched, set or written: the streams run from the
// reader's start and a setting would be a write to the robot. The view is the API's `lego-view` over the viewer's readings of the unit's stream.
async function legoLive(view, parts, lv, unit, record) {
  const reader = lv.reader, stream = reader.stream, topic = `/${reader.device.name}/${stream}`;
  const { streamsBox, streamCount, setPills, strip, section, side, below, folds } = parts;
  const spec = await api(`units/${encodeURIComponent(unit.label)}/lego-view`);
  const viewerBox = h('div', { id: 'viewer', class: 'lv-viewer' });
  const capHead = h('div', { class: 'view-head' });
  const momentBox = h('dl', { class: 'kv', id: 'moment' });
  put(capHead, caption(h('em', null, spec.title), ` · ${unit.label}`));
  const body = h('div', { class: 'lv-body' }, viewerBox);
  put(view, setPills.live, body, capHead);
  put(streamsBox, h('div', { class: 'stream', 'data-stream': stream }, h('input', { type: 'checkbox', role: 'switch', id: `stream-${stream}`, checked: true, disabled: true, 'aria-label': `${stream}, read through the robot's gate` }),
    h('label', { for: `stream-${stream}`, class: 'sname' }, h('span', { class: 'nm', title: stream }, spec.title), h('span', { class: 'fmt' }, stream)),
    h('span', { class: 'why mode' }, 'runs while the reader runs: reading the gate needs no lease')));
  streamCount.textContent = '1 on';
  put(side, parts.sees, h('div', { class: 'folds' }, section('streams', 'Streams', streamCount, streamsBox), section('settings', 'Settings', 'none', h('p', { class: 'muted', id: 'no-settings' }, 'No settings: nothing is written to the robot from here.')),
    section('now', 'Numbers now', setPills.hint, h('div', { class: 'u-nums' }, h('p', { class: 'why' }, 'As delivered through the gate.'), momentBox)), parts.checks));
  const moreBox = h('div');
  put(below, section('lego-more-fold', 'Worked out from the readings', 'and what the marks mean', moreBox), section('moments', 'What happened', parts.happened, strip.el), parts.howFold(), parts.about);
  parts.start();
  window.viewer = mount(viewerBox, { source: liveSource(reader.ws), chrome: false });
  const viewer = window.viewer;
  // the viewer makes a panel for each reading stream of the gate's device: this unit's is the one shown, and the views below draw the rest
  const only = () => { for (const p of viewerBox.querySelectorAll('.vw-panel')) p.hidden = p.dataset.topic !== topic; };
  new MutationObserver(only).observe(viewerBox, { childList: true, subtree: true });
  const views = legoViews({ label: unit.label, spec, viewer, topic });
  body.append(views.el);
  moreBox.append(views.more);
  const paint = () => {
    const m = viewer.stats, s = m && m.streams[stream], rs = viewer.readings(topic), r = rs[rs.length - 1];
    const dl = (k, v, id) => [h('dt', null, k), h('dd', { class: 'n', ...(id ? { 'data-k': id } : {}) }, v)];
    put(capHead.querySelector('.caption'), h('h2', { id: 'cap-h' }, h('em', null, spec.title), ` · ${unit.label}`), h('p', { id: 'cap-p' },
      `Read through the robot's gate, ${s && typeof s.rate_hz === 'number' ? `${Math.round(s.rate_hz)} readings a second as delivered` : 'waiting for the first readings'}. No serial: the unit on port ${(record.where && record.where.port) || '?'}, confirmed by its label.`));
    put(momentBox, !r ? h('p', { class: 'muted' }, 'Waiting for the reader\'s readings.') : [dl('Reader', reader.name), dl('Stream', stream), dl('Mode', r.mode || 'not given', 'mode'), r.valid ? null : dl('Reading', 'none: nothing in range, or the gate gave none', 'valid'),
      Object.entries(r.values).map(([k, v]) => dl(k === 'edges' ? 'Edges since start' : k[0].toUpperCase() + k.slice(1).replace(/_/g, ' '), `${typeof v.value === 'number' ? +v.value.toFixed(3) : v.value}${v.unit ? ` ${v.unit}` : ''}${v.text ? ` (${v.text})` : ''}`, `v-${k}`)),
      dl('Rate', s && typeof s.rate_hz === 'number' ? `${s.rate_hz.toFixed(1)} Hz, as delivered through the gate` : '-', 'rate'), dl('Dropped', s ? String(s.drops || 0) : '-', 'drops')]);
    setPills({ state: m ? 'live' : 'waiting', stream, fps: s && typeof s.rate_hz === 'number' ? Math.round(s.rate_hz) : null, dropped: s ? s.drops || 0 : null });
  };
  viewer.onStats((m) => { strip.addStats(m, stream); paint(); });
  viewer.onReading(() => { if (!paint.pending) { paint.pending = true; setTimeout(() => { paint.pending = false; paint(); }, 250); } });
  strip.setLanes(null);
  strip.addSession('Streams running', `${stream}, read through the gate`);
  loadRuns(unit.label, strip);
  paint();
}

// a unit no reader has still lists the streams its model provides, as the mockup does, with their switches off and disabled: there is nothing to switch (the reason is under the view, once)
function offeredStreams(page, lv, section) {
  const provides = (page && page.sensor && page.sensor.provides) || [];
  const shown = provides;
  if (!shown.length) return null;
  return section('streams', 'Streams', 'none on', h('div', { id: 'streams-offline', 'data-state': lv.state }, shown.map((p) => h('div', { class: 'stream off', 'data-stream': p.id },
      h('input', { type: 'checkbox', role: 'switch', id: `off-${p.id}`, disabled: true, 'aria-label': `${p.id}, ${DOWN[lv.state] || 'no reader'}` }),
      h('label', { for: `off-${p.id}`, class: 'sname' }, h('span', { class: 'nm', title: p.id }, streamTitle(p.kind, p.id, shown.filter((q) => q.kind === p.kind).length)), h('span', { class: 'fmt' }, p.kind))))));
}

// what a device's link is, as it says it: a driver names the kind and the page never guesses USB
function linkText(l) {
  if (!l) return 'not given';
  if (l.kind === 'usb') return `USB ${l.usb_speed || '-'}, port ${l.port_path || '-'}${l.through_hub ? ', through a hub' : ''}`;
  if (l.kind === 'usb-serial') return `USB serial, port ${l.port_path || '-'}`;
  if (l.kind === 'network') return `network, ${l.address || '-'}`;
  return [l.kind || 'not stated', l.usb_speed && `speed ${l.usb_speed}`, l.port_path && `port ${l.port_path}`, l.address].filter(Boolean).join(', ');
}

// the caption over the view: a line with its subject in strong, and one sentence under it
function caption(head, sentence) {
  return h('div', { class: 'caption', 'aria-live': 'polite' }, h('h2', { id: 'cap-h' }, head), h('p', { id: 'cap-p' }, sentence));
}

// the strip's runs for a unit with no reader on this page: the same two questions the Runs tab asks
async function loadRuns(unitLabel, strip) {
  try { const { explore, snaps } = await fetchRuns(unitLabel); strip.setRuns(explore.runs, snaps.runs, explore.why); } catch (e) { strip.setRuns([], [], e.message); }
}

// the unit's record says a firmware or a calibration the device no longer has: the operator may write the device's into the record (the old ones stay in its history)
function rerecord(unitLabel) {
  const button = h('button', { class: 'ui-btn', type: 'button', id: 'rerecord' }, 'Re-record from the device');
  const status = h('p', { class: 'muted', id: 'rerecord-status', role: 'status' },
    'Writes what the device says now (its firmware and its calibration hash) into this unit\'s record and adds a history entry with the old values. Nothing else is written: no profile, no sensor page.');
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      const r = await post(`units/${encodeURIComponent(unitLabel)}/record`, {});
      try { sessionStorage.setItem('rl.recorded', `Recorded from the device: ${r.recorded.map((c) => `${c.name} ${c.was} to ${c.now}`).join('; ')}. The old values are in the history.`); } catch (e) { /* storage may be off */ }
      location.reload();
    } catch (e) {
      status.textContent = e.message;
      status.classList.add('error');
      button.disabled = false;
    }
  });
  return h('div', { id: 'rerecord-box' }, button, status);
}

function takeNotice() {
  try { const n = sessionStorage.getItem('rl.recorded'); sessionStorage.removeItem('rl.recorded'); return n; } catch (e) { return null; }
}

// what a check's state says in words; `none` is a device with no calibration to compare (the reader's calibration is empty)
const STATE = { none: 'none: this device has no calibration' };

function staleChecks(stale) {
  return stale.checks.map((c) => h('div', { class: 'chk', 'data-check': c.name },
    h('div', { class: 'r' }, h('span', null, c.name[0].toUpperCase() + c.name.slice(1)), c.state === 'same' ? badge('ok', 'same') : c.state === 'differs' ? badge('stale', 'differs') : badge('unknown', STATE[c.state] || c.state.replace('_', ' '))),
    h('div', { class: 'm', title: `record ${text(c.recorded)} · device ${text(c.device)}` }, `record ${short(text(c.recorded))} · device ${short(text(c.device))}`)));
}

// The reader's browser addresses are opened by this page itself (ADR-0042 decision 5). A loopback one names the machine the page is on, so from a page
// opened at another machine's address it is the viewer's own machine (or mixed content over https): its host:port when that is the case, else null.
const LOOPBACK = ['127.0.0.1', 'localhost', '[::1]'];
function ownMachine(address) {
  try { const u = new URL(address); return LOOPBACK.includes(u.hostname) && !LOOPBACK.includes(location.hostname) ? u.host : null; } catch (e) { return null; }
}
const needsReaderMachine = (what, host) => h('p', { class: 'muted', id: 'remote-gap' },
  `The ${what} needs the machine the reader runs on. This page was opened at ${location.host}, and the reader's browser address (${host}) is that machine's own. Open the Workshop there (http://127.0.0.1:<port>/, or the Observatory's /workshop/ on that machine) to see it. To see it from here, view only, the installation names a public address for the reader (\`ws_public\`, behind a TLS terminator: docs/recipes/reader-behind-caddy.md), and this reader has none.`);

// Under the Observatory's workshop mount the run's page is on this origin, at the Observatory's root (one level above the Workshop's root, the page's base);
// the installation's URL (loopback on the X3) would be wrong there. Anywhere else it is the absolute one.
const WORKSHOP_ROOT = new URL('.', document.baseURI);
const underMount = (x) => Boolean(x.path) && WORKSHOP_ROOT.pathname.split('/').filter(Boolean).at(-1) === 'workshop';
const runHref = (x) => (underMount(x) ? new URL(`../${x.path}`, WORKSHOP_ROOT).href : x.href);

// the unit's runs as tables, each with its link to the Observatory's page for it: what the Runs tab and a remote unit page both draw (a GET of the Observatory through the Workshop, nothing written)
function runTables(unitLabel, explore, snaps) {
  const section = (title, id, answer) => [h('h4', null, title), answer.runs.length ? table(['Run', 'Status', 'Started', 'Length', ''], answer.runs.map((x) => [
    h('span', { class: 'mono', 'data-run': x.key }, x.key), x.status || '', x.started_at_ns ? new Date(x.started_at_ns / 1e6).toISOString().slice(0, 19).replace('T', ' ') + ' UTC' : '',
    x.length_s === undefined || x.length_s === null ? '' : `${Number(x.length_s).toFixed(1)} s`,
    x.href ? h('span', null, h('a', { class: 'ui-btn', href: runHref(x), target: '_blank', rel: 'noopener', 'data-open': x.key }, 'Open in the Observatory'),
      underMount(x) ? '' : [' ', h('small', { class: 'muted', 'data-open-note': x.key }, "opens on the lab's machine")]) : ''])) : h('p', { class: 'muted', id }, `No ${title.toLowerCase()} of ${unitLabel} yet.`)];
  return [h('p', { class: 'muted' }, `Read from the Observatory at ${explore.observatory}; each run opens there.`), ...section('Recordings', 'no-recordings', explore), ...section('Snapshots', 'no-snapshots', snaps)];
}

// Fit to screen (the mockup's): the centre, the view and its tools, takes the whole screen and the frame grows to it; the browser's full screen, or, where it refuses, a class that does the same
function fitButton(view, { actions, doing }) {
  const btn = h('button', { class: 'ui-btn ui-btn--icon', type: 'button', id: 'fit', 'aria-label': 'Fit to screen', title: 'Fit to screen', 'aria-pressed': 'false' });
  const svg = svgEl('svg', { viewBox: '0 0 16 16', width: '16', height: '16', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.4', 'aria-hidden': 'true' });
  svg.append(svgEl('path', { d: 'M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4' }));
  btn.append(svg);
  const home = actions.parentElement;
  const paint = () => {
    const on = document.fullscreenElement === view || view.classList.contains('fit');
    btn.setAttribute('aria-pressed', String(on));
    if (on) btn.after(actions, doing); else { home.append(actions); main.querySelector('.bench-front').before(doing); }      // a recording is stopped from here too
  };
  document.addEventListener('fullscreenchange', paint);
  btn.addEventListener('click', async () => {
    if (document.fullscreenElement === view) { await document.exitFullscreen().catch(() => {}); return; }
    if (view.classList.contains('fit')) { view.classList.remove('fit'); paint(); return; }
    try { await view.requestFullscreen(); } catch (e) { view.classList.add('fit'); paint(); }
  });
  return btn;
}

// A unit page opened at a machine that is not the reader's (not loopback): view only (ADR-0042's amendment of 2026-12-23, the operator's decisions Q3 and Q4). Nothing here asks the Workshop for a
// POST: no settings, no stream switches, no recording, no snapshot, no presets: those are on the machine the reader runs on. With the reader's public address (`ws_public`) the live picture is
// drawn, through the viewer with no controls and the reader's token, typed here once; without one the page says what it cannot show and why. The unit's runs are a read, and are listed.
async function remoteView(view, parts, lv, unit) {
  const reader = lv.reader;
  const { streamsBox, streamCount, setPills, strip, section, side, below, folds } = parts;
  const viewerBox = h('div', { id: 'viewer' });
  const gate = h('div', { id: 'remote-token-box' });
  const sentence = h('p', { class: 'muted pad', id: 'remote-view-only', role: 'note' },
    `View only. This page is opened at ${location.host}, not on the machine the reader runs on: the settings, the stream switches, recording and snapshots are on that machine, and the reader has no control seam here.`);
  const runsBox = h('div', { id: 'recordings' });
  setPills({ state: lv.state });
  strip.setLanes('Nothing to show here: the numbers come with the live view on the reader\'s machine.');
  put(streamsBox, h('p', { class: 'muted' }, 'Stream switches are on the machine the reader runs on.'));
  // "How it works" is a read of the lessons (GETs), so it stays on a view-only page
  streamCount.textContent = 'on its own machine';
  put(view, setPills.live, gate, viewerBox, h('div', { class: 'view-head' }, caption(h('em', null, 'Live'), 'view only')), sentence);
  put(side, parts.sees, h('div', { class: 'folds' }, section('streams', 'Streams', streamCount, streamsBox), section('settings', 'Settings', 'on its own machine', h('p', { class: 'muted', id: 'remote-no-settings' }, 'The settings are on the machine the reader runs on.')), parts.checks));
  put(below, section('runs', 'Recordings and runs', parts.runCount = parts.hint('run-count'), runsBox), section('moments', 'What happened', parts.happened, strip.el), parts.howFold(), parts.about);
  parts.start();
  if (!reader.ws) put(gate, h('p', { class: 'muted' }, 'This reader has no browser address (`ws` in the installation file), so nothing is drawn.'));
  else if (!reader.ws_public) put(gate, needsReaderMachine('live view', ownMachine(reader.ws) || reader.ws));
  else {
    let mounted = null;
    const show = (token) => {
      keepReaderToken(token);
      if (mounted) mounted.destroy();
      put(viewerBox);
      // no `controls`: the viewer is view only, with no header from the device and nothing sent anywhere (libs/web/viewer/CONTRACT.md)
      mounted = window.viewer = mount(viewerBox, { source: liveSource(reader.ws_public, { token }), views: true, overlays: { nearest: true }, chrome: false });
      const forget = h('button', { class: 'ui-btn', type: 'button', id: 'remote-token-forget' }, 'Use another token');
      forget.addEventListener('click', () => { keepReaderToken(''); if (mounted) mounted.destroy(); mounted = window.viewer = null; put(viewerBox); ask(); });
      put(gate, h('p', { class: 'muted' }, 'Drawn from ', h('span', { class: 'n' }, reader.ws_public), ' with the reader\'s token. ', forget));
    };
    const ask = (why = '') => {
      const field = h('input', { class: 'ui-input', id: 'remote-token', type: 'password', autocomplete: 'off', spellcheck: 'false', 'aria-label': 'The reader\'s token', required: true });
      const form = h('form', { id: 'remote-token-form', class: 'controls' },
        h('label', { for: 'remote-token' }, 'This reader asks for its token to show its picture here. It is kept in this tab only. '), field,
        h('button', { class: 'ui-btn', type: 'submit', id: 'remote-token-go' }, 'Show the live view'), why ? h('span', { class: 'error', role: 'alert' }, why) : null);
      form.addEventListener('submit', (e) => { e.preventDefault(); const t = field.value.trim(); if (t) show(t); });
      put(gate, form);
    };
    if (readerToken()) show(readerToken()); else ask();
  }
  try {
    const { explore, snaps } = await fetchRuns(unit.label);
    strip.setRuns(explore.runs, snaps.runs, explore.why);
    parts.runCount.textContent = explore.why ? 'not read' : String(explore.runs.length + snaps.runs.length);
    put(runsBox, explore.why ? h('p', { class: 'muted', id: 'recordings-why' }, explore.why) : runTables(unit.label, explore, snaps));
  } catch (e) { strip.setRuns([], [], e.message); put(runsBox, h('p', { class: 'error', id: 'recordings-why' }, e.message)); }
}

async function liveView(view, parts, lv, unit) {
  const reader = lv.reader;
  const { streamsBox, streamCount, setPills, strip, section, hint, side, below, folds } = parts;
  const rpc = rpcTo(reader.rpc);
  const viewerBox = h('div', { id: 'viewer' });
  const controls = h('div', { id: 'controls', class: 'controls' });
  const presets = h('div', { id: 'presets' });
  const status = h('p', { class: 'muted', id: 'control-status', role: 'status' });
  const learnBox = h('div', { id: 'learn', class: 'controls' });
  const benchBox = h('section', { id: 'bench', class: 'bench', hidden: true });   // a stereo unit's bench against the maker (Learning the camera)
  const scanBox = h('section', { id: 'scan-errors', class: 'bench', hidden: true });   // a lidar unit's errors, along the beam against across it: three zooms and a chart (Learning the lidar)
  const scanSide = h('section', { class: 'u-sec', id: 'scan-view', hidden: true });   // and its switches, the step and the blind range, in the right pane beside the scan
  const sensorLearn = h('div', { id: 'sensor-learn', class: 'bench', hidden: true });   // a time-of-flight or inertial unit's lesson numbers (Learning the sensor)
  const measureBox = h('div', { id: 'measure', class: 'bench' });   // a phone's Measure tab: the LiDAR bench, the smallest object, the camera ruler
  const nowBox = h('section', { class: 'u-sec', id: 'stream-now', hidden: true });   // a phone's depth stream as it gives itself now, with Keep as measured facts (right pane)
  const spinBox = h('section', { class: 'u-sec', id: 'scan-spin', hidden: true });   // a lidar unit's spin rate beside the maker's, in the right pane
  const recordBox = h('div', { id: 'record-controls', class: 'controls' });
  const right = h('div', { class: 'u-nums' });      // the numbers: this moment's, and what each kind of sensor adds
  const settingCount = hint('setting-count'), presetCount = hint('preset-count'), runCount = parts.runCount = hint('run-count');
  const recordingsBox = h('div', { id: 'recordings' });
  const olderBox = h('div', { id: 'older-recordings' });
  const replayBox = h('div', { id: 'replay' });
  const faultNote = h('p', { class: 'error pad', id: 'reader-fault', role: 'alert', hidden: true });
  const snapBtn = h('button', { class: 'ui-btn', type: 'button', id: 'snapshot' }, 'Snapshot');
  const momentBox = h('dl', { class: 'kv', id: 'moment' });
  const capHead = h('div', { class: 'view-head' });
  // the view's toolbar, under the frame: the viewer's own switch (Colour, Depth, Point cloud, Wipe, Side by side) and Overlays button in the slot, and Snapshot
  const viewModes = h('span', { 'data-slot': 'view-modes' });
  put(capHead, caption('', ''));
  put(view, faultNote, setPills.live, viewerBox, h('div', { class: 'viewtools' }, viewModes, fitButton(view, parts)), capHead);
  // "Ask a model" (RFC-0055): only when the unit's answer says this machine offers it; the drawer and its stylesheet are loaded then and not otherwise
  if (parts.modelTools) import('./askmodel.js').then(({ askModel }) => askModel({ unit, tools: parts.modelTools, main: view.parentElement, toolbar: view.querySelector('.viewtools'), viewer: () => window.viewer })).catch((e) => console.error('askmodel', e));
  put(right, nowBox, h('section', { class: 'u-sec' }, momentBox), scanSide, spinBox);
  put(side, parts.sees, status, h('div', { class: 'folds' }, section('streams', 'Streams', streamCount, streamsBox),
    section('settings', 'Settings', settingCount, [h('p', { class: 'muted' }, 'Settings last until you release them or the Workshop stops.'), controls]),
    section('now', 'Numbers now', setPills.hint, right), parts.checks));
  put(below, section('runs', 'Recordings and runs', runCount, [recordBox, recordingsBox, olderBox, replayBox]),
    section('presets', 'Presets', presetCount, [h('p', { class: 'muted' }, 'Saved settings of this model, each named by its checksum. Save the settings in force under Settings.'), presets]),
    section('learn', 'Learning the camera', '', [scanBox, sensorLearn, learnBox, benchBox]),
    section('moments', 'What happened', parts.happened, strip.el), parts.howFold(), parts.about);
  parts.start();
  if (!reader.ws) viewerBox.append(h('p', { class: 'muted' }, 'This reader has no browser address (`ws` in the installation file), so nothing is drawn.'));
  else {
    // `chrome: false`: the page has its own caption, Details and moment, so the viewer draws no identity line, titles or Stats, and holds the depth and confidence controls in its popovers
    window.viewer = mount(viewerBox, { source: liveSource(reader.ws), controls: { url: reader.rpc }, views: true, overlays: { nearest: true }, chrome: false, imuHistory: unit.kinds.includes('imu') ? { seconds: 60 } : null,
      detectionHistory: unit.kinds.includes('detections') ? { seconds: 10 } : null, modelPicture: unit.kinds.includes('detections') });
    const bar = viewerBox.querySelector('.vw-viewbar');   // the viewer makes its toolbar first in its own box; the unit page puts it under the frame
    if (bar) viewModes.append(bar);
  }
  const viewer = window.viewer instanceof HTMLElement ? null : window.viewer || null;   // a bare `window.viewer` is the #viewer element when nothing was mounted
  // a time-of-flight or an inertial unit (the operator's answers 8 and 9 of 2026-12-23): the zones now and the camera beside it, or the window held still; both ask the API for every number
  if (viewer && (unit.kinds.includes('tof8x8') || unit.kinds.includes('imu') || unit.kinds.includes('gyro'))) {
    folds.rename('learn', 'Learning the sensor');
    window.sensorViews = unit.kinds.includes('tof8x8') ? tofView({ unit, viewer, api, learnBox: sensorLearn, right }) : imuView({ unit, viewer, api, post, learnBox: sensorLearn, right });
  }
  let kinds = {};   // stream name -> its kind, from streams.list
  let offered = [];   // the streams the reader offers, with their size and encoding, from streams.list
  const titleOf = (n) => (n === 'model_input' ? 'Model picture' : streamTitle(kinds[n], n, Object.entries(kinds).filter(([m, k]) => k === kinds[n] && m !== 'model_input').length));   // the network's picture is an opt-in image beside the colour one: it must not turn "Image" into "Image color"
  let active = null;   // the streams the reader has running now (streams.list), for the pill and the caption
  const chosenMode = new Map();   // stream -> the mode the operator picked for it (a mode's key), for a stream that is not running
  let vocabulary = {};   // term -> [definition] from the reader's vocabulary.terms; empty when the reader cannot say
  let hasSettings = true;   // false for a device that declares none (the lidar): no preset can be saved, and the Presets section says so
  let appliedPreset = null;   // the sha256 of the preset the operator applied and has not changed since: a recording names it in its run
  let askedStreams = false;      // the Streams fold was opened once for a device with nothing running
  let depthless = false;   // true for a device that offers no depth stream: Hold and the numbers compare a depth frame and a region of it
  let lastCaps = {}, lastSettings = [];   // what the device declared and its settings at the latest redraw, for the views that read the model and its threshold
  // an on-camera detector and a colour camera (the operator's answers 10 and 11 of 2026-12-23): the detections beside their model, the pixel footprint and the blur; each asks the API for every number
  if (viewer && (unit.kinds.includes('detections') || unit.kinds.includes('image'))) {
    const part = (id) => { const e = h('div', { id }); sensorLearn.append(e); return e; };
    sensorLearn.hidden = false;
    if (unit.kinds.includes('detections')) window.detectionsView = detectionsView({ unit, viewer, api, post, learnBox: part('learn-detections'), right, caps: () => lastCaps, offered: () => offered, settings: () => lastSettings });
    if (unit.kinds.includes('image')) window.cameraView = cameraView({ unit, viewer, api, learnBox: part('learn-camera'), right, offered: () => offered });
  }

  const say = (msg, bad = false) => { status.textContent = msg; status.classList.toggle('error', bad); };
  const guarded = (fn) => async (...args) => { try { await fn(...args); } catch (e) { say(e.message, true); try { await refresh(); } catch (e2) { /* the reader is gone: the message above says so */ } } };

  // the reader stops the streams when its device fails and says why in streams.list; the streams switch off here, so the reason is shown, not left to be guessed
  const paintFault = (f) => {
    faultNote.hidden = !f;
    faultNote.textContent = f ? `The reader stopped reading: ${f.reason}. Switch a stream on again under Streams to start it.` : '';
  };
  async function pollFault() {
    try { const s = await rpc('streams.list'); if (!!s.fault !== !faultNote.hidden || (s.fault && !faultNote.textContent.includes(s.fault.reason))) await refresh(); } catch (e) { /* the reader is gone: the rest of the page says so */ }
    setTimeout(pollFault, 2000);
  }

  // where each capability's value comes from (RFC-0046 section 3.6): the device, or a maker's document with its quote; a reader that cannot say leaves it unsaid
  const originsOf = () => rpc('device.origins').catch(() => ({}));
  // the maker's own dump of the settings in force (R10), by its hash: a recording and a preset keep the file, this shows which one is in force
  const dumpOf = () => rpc('device.dump').catch(() => null);

  // the origin beside a value: "from the device", or the maker's document (a link, its quote and where in it on demand)
  function originOf(o) {
    if (o === 'device') return h('span', { class: 'why origin', 'data-origin': 'device' }, 'from the device');
    if (o && o.url) {
      return h('span', { class: 'why origin', 'data-origin': 'maker' }, 'from the maker\'s document: ', link(o.url.replace(/^https:\/\//, '').split('/')[0], o.url, true),
        h('details', { class: 'more' }, h('summary', null, 'Quote'), h('q', { 'data-k': 'quote' }, o.quote), o.locator ? h('span', { class: 'muted' }, ` (${o.locator})`) : null));
    }
    return h('span', { class: 'why origin', 'data-origin': 'unknown' }, 'origin not given by the reader');
  }

  // only the redraw started last may draw: two in flight (an action's own refresh, the fault poll's) could otherwise land out of order, and the
  // older one's answer would put back a stream the person had just switched off
  let drawSeq = 0;
  // and none draws while a stream switch is with the reader: its answer is the reader's state from before the switch, so the switch would come back on and
  // the next change, which reads the switches, would start the stream again (CI run 50311501151); the switch's own redraw comes after the reader's answer
  let switching = 0, startQueue = Promise.resolve();
  const mayDraw = (seq) => seq === drawSeq && switching === 0;
  async function refresh() {
    const seq = ++drawSeq;
    const [settings, streams, caps, origins, dump] = await Promise.all([rpc('device.settings'), rpc('streams.list'), rpc('device.capabilities'), originsOf(), dumpOf()]);
    if (mayDraw(seq)) drawControls(settings, streams, caps, origins, dump);
  }

  function setting(s) {
    const id = 'set-' + s.name.replace(/[^A-Za-z0-9_-]/g, '_');
    let input, aside;
    if (s.type === 'bool') {
      const box = h('input', { type: 'checkbox', role: 'switch', id, 'aria-label': s.what });
      box.checked = !!s.value;
      box.addEventListener('change', guarded(() => apply({ [s.name]: box.checked })));
      input = h('label', { class: 'tap' }, box);   // the label is the target a finger finds: 44 px on a phone
      aside = input;
    } else if (s.type === 'enum') {
      input = h('select', { class: 'ui-input', id, 'aria-label': s.what }, s.values.map((v) => h('option', { value: v }, v)));
      aside = input;
      input.value = s.value;
      input.addEventListener('change', guarded(() => apply({ [s.name]: input.value })));
    } else {
      const slider = h('input', { type: 'range', id, 'aria-label': s.what, min: s.minimum, max: s.maximum, step: s.step ?? 'any' });
      slider.value = s.value;
      const out = h('output', { for: id }, `${s.value} ${s.unit}`);
      slider.addEventListener('input', () => { out.textContent = `${slider.value} ${s.unit}`; });
      slider.addEventListener('change', guarded(() => apply({ [s.name]: Number(slider.value) })));
      input = h('span', { class: 'ctl' }, slider);
      aside = out;
    }
    // as the mockup has a setting: its name in words with the control (or, for a range, its value) on the right, the slider under it, then its sentence and source
    const defs = (vocabulary[s.term] || []).filter((d) => FITS[s.type].includes(d.type));
    return h('div', { class: 'setting', 'data-setting': s.name, 'data-type': s.type, title: s.name },
      h('div', { class: 'srow' }, h('span', { class: 'snm' }, settingTitle(s, defs)), aside), s.type === 'range' ? input : null, help(s));
  }

  // a short line (the sentence, which the stylesheet cuts to one line, and the source) and the rest on demand
  function help(s) {
    const defs = (vocabulary[s.term] || []).filter((d) => FITS[s.type].includes(d.type));
    const shape = s.type === 'enum' ? `one of ${s.values.join(', ')}` : s.type === 'range' ? `${s.minimum} to ${s.maximum} ${s.unit}${s.step ? `, in steps of ${s.step}` : ''}` : 'on or off';
    const term = !s.term ? 'none: this setting is not in the vocabulary'
      : defs.length ? `${s.term}: ${[...new Set(defs.map((d) => d.meaning))].join(' ')}` : `${s.term} (the reader gave no meaning for it)`;
    return h('div', { class: 'why-box' },
      h('span', { class: 'why why-line' }, h('span', { class: 'what' }, s.what), link('source', s.source, true)),
      h('details', { class: 'more', 'data-more': s.name }, h('summary', null, 'More'),
        h('dl', { class: 'facts' }, h('dt', null, 'What it does'), h('dd', { 'data-k': 'what' }, s.what), h('dt', null, 'Vocabulary term'), h('dd', { 'data-k': 'term' }, term),
          h('dt', null, 'Values'), h('dd', null, shape), h('dt', null, 'Source'), h('dd', { class: 'mono', 'data-k': 'source' }, s.source))));
  }

  function drawControls(settings, streams, caps, origins = {}, dump = null) {
    paintFault(streams.fault);
    active = streams.active;
    lastCaps = caps;
    lastSettings = settings;
    kinds = Object.fromEntries(streams.offered.map((o) => [o.name, o.kind]));
    offered = streams.offered;
    depthView(streams.offered);
    const seg = viewModes.querySelector('.vw-seg');   // the view switch is for a colour picture beside the depth one: a device with no image stream (a lidar, a time-of-flight grid) has nothing to switch between
    if (seg) seg.hidden = !streams.offered.some((o) => o.kind === 'image');
    scanTick();
    // the frame's own aspect, from the stream's width and height as the reader declares them: the picture a running colour stream gives, else depth, else the first that has one
    const shaped = streams.offered.filter((o) => o.width > 0 && o.height > 0 && ['image', 'depth_image'].includes(o.kind));
    const shape = ['image', 'depth_image'].map((k) => shaped.find((o) => o.kind === k && streams.active.includes(o.name))).find(Boolean) || shaped[0];
    if (shape) view.style.setProperty('--frame-ar', (shape.width / shape.height).toFixed(4)); else view.style.removeProperty('--frame-ar');
    paintLive();
    hasSettings = settings.length > 0;
    settingCount.textContent = settings.length ? String(settings.length) : 'none';
    if (!streams.active.length && !askedStreams) folds.show('streams');      // nothing runs when the page opens: the switches are what is needed
    askedStreams = true;
    depthless = !streams.offered.some((o) => o.kind === 'depth_image');
    if (depthless) {
      put(learnBox,
        h('p', { class: 'muted', id: 'no-learning' }, 'This device offers no depth stream, so there is nothing to hold or to compare here: Hold and the numbers table work on a depth frame and a region of it, and a scan has neither. The reader still counts the stream\'s rate and drops in its stats message; nothing is written.'),
        h('div', { class: 'toolbar' }, h('label', { for: 'note', class: 'grow' }, 'Note', note)),
        h('p', { class: 'muted', id: 'note-help' }, 'A note is attached to the next recording you start.'), heldNote);
    }
    const focused = document.activeElement && document.activeElement.id;
    const running = new Set(streams.active);
    const modeKey = (m) => `${shapeText(m)}, ${m.encoding}`;
    // the modes the reader says each stream has (`streams.list` `available`), one select for a stream that has more than one; what is chosen for a stream not running
    // is kept in the page until it is switched on
    const selectedModes = () => Object.fromEntries(streams.offered.filter((o) => document.getElementById('mode-' + o.name)).map((o) => {
      const m = JSON.parse(document.getElementById('mode-' + o.name).value);
      return [o.name, { width: m.width, height: m.height, fps: m.fps, encoding: m.encoding }];
    }));
    const wantedNames = (changed, on) => streams.offered.map((o) => o.name).filter((n) => (n === changed ? on : document.getElementById('stream-' + n).checked));
    // each switch sends the whole set it wants, and the sets are sent one after the other: the Workshop answers requests in threads, so two switches clicked within a few milliseconds
    // could reach the reader the wrong way round and leave the older set running; `switching` counts the ones not yet answered, so the page does not redraw from a half-done change
    const start = (names) => {
      switching += 1;
      const run = startQueue.then(async () => {
        const modes = selectedModes();
        try {
          await (names.length ? rpc('streams.start', { names, modes: Object.fromEntries(Object.entries(modes).filter(([n]) => names.includes(n) && n !== 'detections')) }) : rpc('streams.stop'));
        } finally {
          switching -= 1;
        }
        say(`Streams running: ${names.join(', ') || 'none'}.`);
        strip.addSession('Streams switched', `Streams running: ${names.join(', ') || 'none'}`);
        await refresh();
      });
      startQueue = run.catch(() => {});
      return run;
    };
    const streamControls = streams.offered.map((m) => {
      const id = 'stream-' + m.name;
      const box = h('input', { type: 'checkbox', role: 'switch', id });
      box.checked = running.has(m.name);
      box.addEventListener('change', guarded(() => start(wantedNames(m.name, box.checked))));
      const refused = streams.refused && streams.refused[m.name];   // the reader's reason when it will not publish a stream (a model it cannot name by its checksum)
      const options = (streams.available && streams.available[m.name]) || [];
      let pick = null;
      if (options.length > 1) {
        pick = h('select', { class: 'ui-input', id: 'mode-' + m.name, 'aria-label': `Mode of ${m.name}`, 'data-mode-of': m.name },
          options.map((o) => h('option', { value: JSON.stringify(o) }, modeKey(o))));
        pick.value = JSON.stringify(options.find((o) => modeKey(o) === (running.has(m.name) ? modeKey(m) : chosenMode.get(m.name) || modeKey(m))) || options[0]);
        pick.addEventListener('change', guarded(async () => {
          chosenMode.set(m.name, modeKey(JSON.parse(pick.value)));
          if (running.has(m.name)) await start(wantedNames(m.name, true));   // a running stream is restarted in its new mode: the others restart with it
        }));
      }
      // the note line: what a stream is made of when the mode select does not say it (a detections stream: the picture its boxes are over)
      const note = m.image ? `boxes over the ${m.image} picture, ${shapeText(m)}` : shapeText(m);   // under a mode select the select says it already
      return h('div', { class: `stream${running.has(m.name) ? '' : ' off'}`, 'data-stream': m.name }, box,
        h('label', { for: id, class: 'sname' }, h('span', { class: 'nm', title: m.name }, titleOf(m.name)), h('span', { class: 'fmt', title: `${m.kind}, ${shapeText(m)}, ${m.encoding}` }, `${m.kind}, ${m.encoding}`)), pick ? h('div', { class: 'mode' }, pick) : null,
        h('span', { class: `why mode${pick && !m.image ? ' dup' : ''}` }, note), refused ? h('span', { class: 'error mode', 'data-refused': m.name }, `refused: ${refused}`) : null);
    });
    // Detection (FR10): only for a device that declares it runs a model; its threshold is the device's own setting, drawn like any other, here and not in the list
    const inference = caps['compute.inference'] === true;
    const threshold = inference ? settings.find((s) => s.term === 'threshold') : null;
    const others = settings.filter((s) => s !== threshold);
    const release = h('button', { class: 'ui-btn', type: 'button', id: 'release' }, 'Release and revert settings');
    release.addEventListener('click', guarded(async () => { await rpc('controller.release'); say('Released: the reader put back the settings it had.'); await refresh(); }));
    const save = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'save-preset' }, 'Save as preset');
    save.addEventListener('click', guarded(async () => {
      // what the device holds now, asked at the click: the settings this button was drawn with can be a step old, since an apply
      // says "Applied" before the controls are redrawn
      const now = await rpc('device.settings');
      if (!now.length) throw new Error('this device declares no settings to save');
      // `reader`: the Workshop asks the reader for the maker's own dump of the settings in force and keeps it beside the preset (R10)
      const p = await post('presets', { sensor: unit.sensor, settings: Object.fromEntries(now.map((s) => [s.name, s.value])), reader: reader.name, ...(presetNote.value.trim() ? { note: presetNote.value.trim() } : {}) });
      const saved = `Saved preset ${p.sha256.slice(0, 12)}${p.maker_dump ? `, with the maker's dump ${p.maker_dump.sha256.slice(0, 12)}` : ', without a maker\'s dump (this device gave none)'}.`;
      say(saved);
      strip.addSession('Preset saved', saved);
      await drawPresets();
    }));
    refreshNumbers();   // a setting that changed is named against the held ones by the reader
    const capList = Object.entries(caps).map(([k, v]) => [h('dt', { class: 'mono' }, k), h('dd', { 'data-cap': k }, Array.isArray(v) ? v.join(', ') || 'none' : String(v), ' ', originOf(origins[k]))]);
    put(streamsBox, streamControls);
    streamCount.textContent = `${running.size} on`;
    put(controls,
      others.length ? others.map(setting) : h('p', { class: 'muted', id: 'no-settings' }, 'This device declares no settings, so there is nothing to change here and no preset to save.'),
      h('p', { class: 'muted', id: 'maker-dump' }, dump && dump.available
        ? ['The maker\'s own dump of these settings: ', h('span', { class: 'mono', 'data-k': 'dump-sha256', title: dump.sha256 }, dump.sha256.slice(0, 12)), ` (${dump.format}, ${dump.size} bytes). A recording and a saved preset keep the file.`]
        : 'This device gives no maker\'s dump of its settings, so a recording and a preset hold our name and value list only.'),
      inference ? detection(caps, threshold) : null,
      h('div', { class: 'toolbar' }, settings.length ? [presetNote, save] : null, release),
      h('details', { id: 'capabilities' }, h('summary', null, `What the device says it is and can do (${capList.length} terms)`), h('dl', { class: 'facts' }, capList)));
    if (focused) { const again = document.getElementById(focused); if (again) again.focus(); }  // a redraw keeps the keyboard where it was
  }

  // the model by what the device declares of it: its name, its checksum (twelve characters, the whole one on demand), its classes and input, where it runs
  function detection(caps, threshold) {
    const sha = caps['model.sha256'], classes = caps['model.classes'], px = caps['model.input_px'];
    const fact = (k, id, v) => [h('dt', null, k), h('dd', { 'data-k': id }, v)];
    return h('div', { id: 'detection' }, h('h4', null, 'Detection'),
      h('dl', { class: 'facts' },
        fact('Model', 'model-name', text(caps['model.name'])),
        fact('Checksum', 'model-sha256', sha
          ? [h('span', { class: 'mono', title: sha }, sha.slice(0, 12)), h('details', { id: 'model-sha256-full' }, h('summary', null, 'Full sha256'), h('span', { class: 'mono' }, sha))]
          : 'the device does not name its model by a checksum'),
        fact('Classes', 'model-classes', classes ? h('details', { id: 'model-classes-list' }, h('summary', null, `${classes.length} classes`), classes.join(', ')) : 'not known yet (the device reads them from the model when it loads it)'),
        fact('Input', 'model-input', px ? `${px[0]} x ${px[1]} px` : 'not known yet'),
        fact('Runs on', 'model-where', text(caps['compute.where'])),
        fact('Distance per box', 'model-depth', caps['depth.per_box'] === true ? 'from depth' : 'not given')),
      threshold ? setting(threshold) : h('p', { class: 'muted', id: 'no-threshold' }, 'This device declares no threshold setting.'),
      h('p', { class: 'muted' }, 'This threshold is the device\'s: it changes which boxes the camera sends. The viewer\'s own confidence floor only hides boxes in the page.'));
  }

  async function apply(values, presetSha = null) {
    const r = await rpc('settings.apply', { settings: values });
    appliedPreset = presetSha;
    const applied = Object.entries(values).map(([k, v]) => `${k} = ${v}`).join(', ');
    say(`Applied ${applied}.`);
    strip.addSession(presetSha ? 'Preset applied' : 'Setting changed', presetSha ? `${presetSha.slice(0, 12)}: ${applied}` : applied);
    const seq = ++drawSeq;
    const [streams, caps, origins, dump] = await Promise.all([rpc('streams.list'), rpc('device.capabilities'), originsOf(), dumpOf()]);
    if (mayDraw(seq)) drawControls(r.settings, streams, caps, origins, dump);
  }

  async function drawPresets() {
    const r = await api('presets?sensor=' + encodeURIComponent(unit.sensor));
    presetCount.textContent = r.presets.length ? String(r.presets.length) : 'none';
    put(presets, r.presets.length ? r.presets.map((p) => {
      const go = h('button', { class: 'ui-btn', type: 'button' }, 'Apply');
      go.addEventListener('click', guarded(() => apply(p.settings, p.sha256)));
      return h('div', { class: 'control', 'data-preset': p.sha256 }, h('span', { class: 'mono' }, p.sha256.slice(0, 12)), go,
        h('span', { class: 'why' }, Object.entries(p.settings).map(([k, v]) => `${k} = ${v}`).join(', '), p.note ? ` (${p.note})` : ''),
        p.maker_dump ? h('span', { class: 'why', 'data-k': 'preset-dump', title: p.maker_dump.sha256 }, `maker's dump ${p.maker_dump.sha256.slice(0, 12)} (${p.maker_dump.format})`) : null);
    }) : h('p', { class: 'muted', id: 'no-presets' }, hasSettings ? 'No presets saved for this model yet.' : 'This device declares no settings, so it has no presets.'),
    r.problems.length ? h('p', { class: 'error' }, r.problems.map((x) => `${x.file}: ${x.reason}`).join('; ')) : null);
  }

  // ---- Learning the camera: the reader's numbers, a held frame, the difference, a note. The reader keeps the hold (`stats.hold`) and answers the
  // difference and the verdict (`stats.compare`); this page draws the rows. Nothing here is written; the hold is gone when the connection closes.
  const note = h('input', { class: 'ui-input', id: 'note', placeholder: 'note (optional)', 'aria-label': 'Note', maxlength: '500' });
  const holdBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'hold' }, 'Hold');
  const learnStatus = h('p', { class: 'muted', id: 'learn-status', role: 'status' });
  const heldInfo = h('p', { class: 'muted', id: 'held-info' });
  const heldSettingsEl = h('p', { class: 'muted', id: 'held-settings' });
  const heldNote = h('p', { id: 'held-note' });
  const numbersBody = h('tbody');
  const numberRows = new Map();
  const numbersTable = h('table', { class: 'list', id: 'numbers' },
    h('thead', null, h('tr', null, ['Number', 'Live', 'Held', 'Difference', 'Verdict'].map((t) => h('th', { scope: 'col' }, t)))), numbersBody);
  let busy = false;

  const fmt = (n, v) => (v === null || v === undefined ? '-' : `${v.toFixed(n.digits)} ${n.unit}`);
  const signed = (n, d) => `${d > 0 ? '+' : ''}${d.toFixed(n.digits)} ${n.unit}`;

  function rowOf(n) {
    if (!numberRows.has(n.key)) {
      const c = Object.fromEntries(['live', 'held', 'diff', 'verdict'].map((k) => [k, h('td', { 'data-label': { live: 'Live', held: 'Held', diff: 'Difference', verdict: 'Verdict' }[k], 'data-k': k })]));
      numberRows.set(n.key, c);
      numbersBody.append(h('tr', { 'data-key': n.key }, h('td', { 'data-label': 'Number' }, n.label), c.live, c.held, c.diff, c.verdict));
    }
    return numberRows.get(n.key);
  }

  function paintHeldSettings(r) {
    if (!r || !r.held) { put(heldSettingsEl); return; }
    const was = Object.entries(r.held.settings).map(([k, v]) => `${k} = ${v}`).join(', ');
    const changed = r.held.changed.map((c) => `${c.name}: ${c.was} to ${c.now}`);
    put(heldSettingsEl, `Held with ${was || 'no settings'}. `, changed.length ? `Changed since: ${changed.join('; ')}.` : 'No setting has changed since.');
  }

  function paintNumbers(r) {
    for (const n of r.rows) {
      const c = rowOf(n);
      c.live.textContent = fmt(n, n.live);
      if (!r.held) { c.held.textContent = c.diff.textContent = '-'; put(c.verdict); c.verdict.parentElement.removeAttribute('data-verdict'); continue; }
      c.held.textContent = fmt(n, n.held);
      c.diff.textContent = n.difference === null ? '-' : signed(n, n.difference);
      put(c.verdict, badge(n.verdict.status, n.verdict.word));
      c.verdict.parentElement.dataset.verdict = n.verdict.word;
    }
    holdBtn.textContent = r.held ? 'Release hold' : 'Hold';
    if (!r.held) put(heldInfo);
    paintHeldSettings(r);
    learnStatus.textContent = !viewer ? 'The live view is not drawn on this page (the reader has no browser address, or it is on another machine), so there are no numbers.'
      : !r.stream ? 'Waiting for the reader\'s numbers (a depth stream must be running).'
        : r.region ? `Region ${r.region.x0},${r.region.y0} to ${r.region.x1},${r.region.y1}.` : 'No region: drag on the depth image or type its corners under it, then Set region. Without one the table has the whole-frame numbers only.';
  }

  // one question at a time: a stats message arrives twice a second and the reader answers each, so a slow answer is not queued behind
  async function refreshNumbers() {
    if (busy || depthless) return;
    busy = true;
    try { paintNumbers(await rpc('stats.compare')); } catch (e) { learnStatus.textContent = e.message; } finally { busy = false; }
  }

  holdBtn.addEventListener('click', async () => {
    try {
      if (holdBtn.textContent === 'Release hold') {
        if (viewer) viewer.release();
        await rpc('stats.release');
        busy = false;
        await refreshNumbers();
        return;
      }
      const f = viewer && viewer.hold();
      if (!f) { learnStatus.textContent = 'Nothing to hold yet: a depth frame and the reader\'s numbers must have arrived.'; return; }
      try { await rpc('stats.hold'); } catch (e) { viewer.release(); throw e; }
      put(heldInfo, `Held ${new Date().toLocaleTimeString()}: the depth frame (${f.width} x ${f.height}) beside the live one, and the numbers above. The numbers are the reader's, kept for this connection; nothing is written.`);
      busy = false;
      await refreshNumbers();
    } catch (e) { learnStatus.textContent = e.message; }
  });
  const paintNote = () => put(heldNote, note.value.trim() ? `Note: ${note.value.trim()}` : null);
  note.addEventListener('input', paintNote);
  put(learnBox,
    h('p', { class: 'muted' }, 'The reader measures these at the camera and compares a held reading with the live one; this page only shows them. Hold keeps the depth frame and the numbers now; change a setting, and the table shows what moved and whether it is better or worse.'),
    numbersTable, learnStatus,
    h('div', { class: 'toolbar' }, holdBtn, h('label', { for: 'note', class: 'grow' }, 'Note', note)),
    h('p', { class: 'muted', id: 'note-help' }, 'A note is attached to the next recording you start. Without a recording it is kept with the held comparison in this page only, and is gone when you close the page.'),
    heldInfo, heldSettingsEl, heldNote);
  if (viewer) viewer.onStats(refreshNumbers); else holdBtn.disabled = true;
  refreshNumbers();

  // ---- what the stats numbers say: the caption, the moment (right), the pills and the lanes. The numbers are the reader's; the words are put around them here.
  const num = (v, d = 0) => (typeof v === 'number' ? v.toFixed(d) : '-');
  const b = (v) => h('b', null, v);
  // the one stream the pills, the caption and the lanes show: the first depth stream the reader is sending, else the first stream; its numbers as received
  const focus = (m) => { const n = Object.keys(m.streams); return n.find((x) => kinds[x] === 'depth_image') ?? n[0] ?? null; };
  // the viewer's readouts (`overlays`: "nearest 0.53 m, left", "best box ...") are its own elements, made when the first numbers come; the page places them, the nearest in the
  // caption and the best box in the moment, and writes nothing in them
  const readouts = {};
  const readout = (k) => (readouts[k] ??= viewerBox.querySelector(`[data-readout="${k}"]`));
  // The caption's sentence is those received values, worded: the best box's label and distance ("A block 1.00 m ahead, the camera's best box"), else the nearest ("Nearest 0.99 m, centre").
  // Nothing is computed. A readout is the viewer's last text for a stream, which stays when the stream is switched off, so it counts only while its stream is running.
  // The label's shape is the viewer's own ("block 0.94 · 1.00 m": the reader writes the confidence and the distance into the text, there is no field for them).
  const BOX = /^(.+) [01](?:\.\d+)?(?: · (\d+(?:\.\d+)?) m)?$/;
  const NEAREST = /^nearest (\d+(?:\.\d+)? m)(?:, (left|centre|right))?$/;
  const running = (kind) => (active || []).some((n) => kinds[n] === kind);
  function sentence() {
    const best = running('detections') && /^best box (.+)$/.exec(readout('best')?.textContent ?? '');
    const box = best && (BOX.exec(best[1]) || [null, best[1]]);
    if (box) return { nodes: [h('em', null, `${/^[aeiou]/i.test(box[1]) ? 'An' : 'A'} ${box[1]}`), `${box[2] ? ` ${box[2]} m ahead` : ''}, the camera's best box`] };
    const near = nearest();
    return near ? { nodes: [h('em', null, `Nearest ${near[1]}`), near[2] ? `, ${near[2]}` : ''], nearest: true } : null;
  }
  // the viewer's nearest readout as words: its metres and where, only while the depth stream it is from is running
  const nearest = () => running('depth_image') && NEAREST.exec(readout('nearest')?.textContent ?? '');
  function paintLive() {
    const m = viewer && viewer.stats, names = m ? Object.keys(m.streams) : [];
    const idle = active !== null && active.length === 0;
    const name = m ? focus(m) : null, one = (name && m.streams[name]) || {};
    setPills({ state: idle ? 'idle' : m ? 'live' : 'waiting', stream: !idle ? name : null, fps: !idle && typeof one.rate_hz === 'number' ? Math.round(one.rate_hz) : null, dropped: !idle && m && name ? one.drops || 0 : null });
    const overlay = viewer && viewer.debug.overlay;
    const fill = typeof one.fill === 'number' ? one : null;
    const said = viewer && !idle && m ? sentence() : null;
    const head = !viewer ? [h('em', null, 'No live view'), ' on this page'] : idle ? [h('em', null, 'Nothing is streaming')]
      : !m ? [h('em', null, 'Waiting'), ' for the reader\'s numbers'] : said ? said.nodes : [h('em', null, names.join(', ') || 'no stream'), ' running'];
    // the viewer makes one nearest element: in the stats line unless the headline already says it, else parked in its own (hidden) Stats panel, where the page does not repeat it
    const nearEl = readout('nearest');
    const nearInLine = nearEl && !(said && said.nearest) ? nearEl : null;
    if (nearEl && !nearInLine && !nearEl.isConnected) viewerBox.querySelector('.vw-stats').append(nearEl);
    const line = !viewer ? 'The reader has no browser address, or it is on the machine the reader runs on.' : idle ? 'Switch a stream on under Streams.'
      : !m ? 'The reader sends its stats twice a second.'
        : [typeof one.rate_hz === 'number' ? [b(num(one.rate_hz)), ` fps (${name})`] : null, fill ? [b(num(fill.fill * 100)), ' % valid'] : null, nearInLine,
          overlay ? [b(overlay.shown), ` of ${overlay.total} boxes shown (confidence from ${overlay.min})`] : null,
          [b(one.drops || 0), ' dropped since start']].filter(Boolean).flatMap((x, i) => (i ? [' · ', x] : [x]));
    put(capHead.querySelector('.caption'), h('h2', { id: 'cap-h' }, head), h('p', { id: 'cap-p' }, line));
    const dl = (k, v) => [h('dt', null, k), h('dd', { class: 'n' }, v)];
    const derived = (k, v, key) => [h('dt', key ? { 'data-k': key } : null, k, ' ', h('span', { class: 'derived', title: 'worked out by the reader from the picture, not a reading' }, 'derived')), h('dd', { class: 'n' }, v)];
    const near = nearest();
    put(momentBox, !m ? h('p', { class: 'muted' }, 'Waiting for the reader\'s numbers.') : [
      name ? dl('Frame', `#${Number(one.frames || 0).toLocaleString('en')}`) : null,
      dl('Time', m.time_ns ? new Date(m.time_ns / 1e6).toISOString().slice(11, 23) : '-'),
      Object.entries(m.streams).map(([n, x]) => {
        const o = offered.find((q) => q.name === n), t = titleOf(n);
        return [o && IMAGE_KINDS.includes(o.kind) ? dl(t, `${o.width} \u00d7 ${o.height} ${o.encoding}`) : null, dl(`${t} rate`, `${num(x.rate_hz, 1)} Hz`), dl(`${t} dropped`, String(x.drops)),
          typeof x.fill === 'number' ? derived(`${t} valid`, `${num(x.fill * 100)} %`) : null];
      }),
      near ? derived('Nearest', `${near[1]}${near[2] ? `, ${near[2]}` : ''}`, 'nearest-row') : null,
      overlay ? dl('Boxes', `${overlay.shown} of ${overlay.total}`) : null, readout('best') ? h('dd', { class: 'wide' }, readout('best')) : null]);
  }
  if (viewer) viewer.onStats((m) => { strip.addStats(m, focus(m)); paintLive(); scanTick(); nowTick(); });
  strip.setLanes(viewer ? null : 'Nothing to show: this page draws no live view, so it receives no numbers.');
  paintLive();

  // ---- Record, Snapshot, the unit's runs and older recordings: the reader writes a run, this page names the unit and shows what the Workshop says
  const rate = h('select', { class: 'ui-input', id: 'rec-rate', 'aria-label': 'Frames recorded a second' },
    [['5', '5 a second (default)'], ['10', '10 a second'], ['2', '2 a second'], ['1', '1 a second'], ['0', 'every frame']].map(([v, t]) => h('option', { value: v }, t)));
  const startBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'rec-start' }, 'Record');
  const stopBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'rec-stop', disabled: true, hidden: true }, 'Stop');
  const recStatus = h('p', { class: 'muted', id: 'rec-status', role: 'status' });      // said once something is done: a recording, a snapshot, or a reason it did not start
  const mb = (n) => (n === null || n === undefined ? '-' : `${(n / 1e6).toFixed(1)} MB`);
  const frames = (f) => Object.entries(f || {}).map(([k, v]) => `${k} ${v}`).join(', ') || 'no frames yet';
  put(recordBox, h('div', { class: 'toolbar' }, h('label', { for: 'rec-rate' }, 'Frames recorded', rate)));
  put(parts.actions, snapBtn, startBtn, stopBtn);
  put(parts.doing, recStatus);
  let polling = null, replayer = null;

  let acted = false;
  const sayRec = (msg, bad = false) => { recStatus.textContent = bad || acted ? msg : ''; recStatus.classList.toggle('error', bad); };
  const recording = (s) => {
    const held = [startBtn, stopBtn].includes(document.activeElement);
    startBtn.disabled = startBtn.hidden = s.recording; snapBtn.disabled = false; stopBtn.disabled = stopBtn.hidden = !s.recording;
    if (held) (s.recording ? stopBtn : startBtn).focus();      // the two take turns: the one that goes gives its place to the other
    if (s.recording) acted = true;
    rate.disabled = s.recording;
  };
  const describe = (s) => s.recording
    ? `Recording ${s.run || s.name}: ${s.elapsed_s.toFixed(1)} s of at most ${s.cap_s} s, ${s.decimate_hz ? `${s.decimate_hz} a second` : 'every frame'}; ${frames(s.frames)}${s.dropped_frames ? `; ${s.dropped_frames} dropped (the disk is slow)` : ''}; ${mb(s.bytes)} so far.`
    : s.compacting ? 'Stopped: the run is being compressed; it is listed when it is done.'
      : s.last ? `${s.last.run || s.last.name}: ${s.last.why} (${s.last.reason}) after ${s.last.duration_s.toFixed(1)} s; ${frames(s.last.frames)}; ${mb(s.last.bytes)}${s.last.error ? `; ${s.last.error}` : ''}.`
        : 'Not recording. A recording is a run: it is written to the data folder and listed under Recordings and runs.';

  async function pollRecording() {
    clearTimeout(polling);
    try {
      const s = await rpc('record.status');
      recording(s);
      sayRec(describe(s), !s.recording && !!s.last && s.last.reason !== 'stopped' && s.last.reason !== 'cap');
      if (s.recording || s.compacting) polling = setTimeout(pollRecording, 500);
      else await drawRuns(s.last && s.last.run);
    } catch (e) { sayRec(e.message, true); }
  }

  // what a recording or a snapshot is told: the unit it is of, the preset in force and the note (the Workshop builds the run's header from them)
  const runParams = () => ({ unit: unit.label, ...(appliedPreset ? { preset: appliedPreset } : {}), ...(note.value.trim() ? { note: note.value.trim() } : {}) });   // the note of Learning the camera
  startBtn.addEventListener('click', guardedRec(async () => {
    const streams = (await rpc('streams.list')).active;
    if (!streams.length) throw new Error('no stream is running: switch one on under Streams first');
    recording(await rpc('record.start', { streams, decimate_hz: Number(rate.value), ...runParams() }));
    await pollRecording();
  }));
  stopBtn.addEventListener('click', guardedRec(async () => { await rpc('record.stop'); await pollRecording(); }));
  snapBtn.addEventListener('click', guardedRec(async () => {
    const streams = (await rpc('streams.list')).active;
    if (!streams.length) throw new Error('no stream is running: switch one on under Streams first');
    const s = await rpc('snapshot', { streams, ...runParams() });
    sayRec(`Snapshot ${s.run}: ${s.streams.join(', ')}, ${mb(s.bytes)}.`);
    await drawRuns(s.run);
  }));
  function guardedRec(fn) { return async () => { acted = true; try { await fn(); } catch (e) { sayRec(e.message, true); await drawRuns().catch(() => {}); } }; }

  // the unit's runs, as the Workshop reads them from the Observatory: explore runs, then the snapshots (a snapshot is a run of its own role). The Observatory
  // looks at its data folder every two seconds, so a run this page has just made may not be listed yet (`expect`, its key), and one it still calls live has not
  // yet been seen compacted: either is asked again in a moment, a few times
  let runsTimer = null;
  async function drawRuns(expect = null, tries = 8) {
    clearTimeout(runsTimer);
    let explore, snaps;
    try { ({ explore, snaps } = await fetchRuns(unit.label)); } catch (e) { strip.setRuns([], [], e.message); return put(recordingsBox, h('p', { class: 'error', id: 'recordings-why' }, e.message)); }
    strip.setRuns(explore.runs, snaps.runs, explore.why);
    if (explore.why) return put(recordingsBox, h('p', { class: 'muted', id: 'recordings-why' }, explore.why));
    const listed = [...explore.runs, ...snaps.runs];
    if (tries > 0 && (listed.some((x) => x.status === 'live') || (expect && !listed.some((x) => x.key === expect)))) runsTimer = setTimeout(() => drawRuns(expect, tries - 1).catch(() => {}), 1500);
    runCount.textContent = listed.length ? String(listed.length) : 'none';
    put(recordingsBox, runTables(unit.label, explore, snaps));
    await drawOlder();
  }

  // a plain-file recording from before runs (the reader's own folder, no import): listed only while some are there, and replayed from the reader's recordings address
  async function drawOlder() {
    let r;
    try { r = await rpc('record.list'); } catch (e) { return put(olderBox); }   // no folder, or none readable: nothing older to list
    const files = (r.recordings || []).filter((x) => !x.error && !x.recording);
    if (!files.length) return put(olderBox);
    put(olderBox, h('h4', null, 'Older recordings (files)'), h('p', { class: 'muted' }, `Plain files in ${r.folder}, on the reader's machine, made before a recording was a run.`), table(['Name', 'Created', 'Length', 'Streams', 'Size', ''],
      files.map((x) => {
        const go = h('button', { class: 'ui-btn', type: 'button', 'data-replay': x.name }, 'Replay');
        go.addEventListener('click', () => replay(x.name));
        return [h('span', { class: 'mono', 'data-recording': x.name }, x.name), x.created || '', x.duration_s === undefined ? '' : `${x.duration_s.toFixed(1)} s`, (x.streams || []).join(', '), mb(x.bytes), go];
      })));
  }

  function replay(name) {
    if (replayer) replayer.destroy();
    if (!reader.recordings) { put(replayBox, h('p', { class: 'error', id: 'replay-why' }, 'This reader has no recordings address (`recordings` in the installation file), so a recording cannot be replayed here.')); return; }
    const close = h('button', { class: 'ui-btn', type: 'button', id: 'replay-close' }, 'Close replay');
    const box = h('div', { id: 'replay-viewer' });
    put(replayBox, h('h3', null, `Replay ${name}`), box, close);
    close.addEventListener('click', () => { replayer.destroy(); replayer = window.replay = null; put(replayBox); });
    replayer = window.replay = mount(box, { source: recorded(`${reader.recordings}${encodeURIComponent(name)}`) });
    box.scrollIntoView({ block: 'nearest' });
  }

  // ---- the depth view of a stereo unit (the operator's answers of 2026-12-23): the API's per-pixel error model, the maker's useful range and the bench rows, asked for the depth
  // stream's width. The viewer is given the scale and the error coefficients as display parameters (ADR-0005: the Workshop computed them, from the stereo lesson's formula); the bench against the maker is drawn from the same answer.
  let depthKey = null;
  async function depthView(streams) {
    const d = streams.find((o) => o.kind === 'depth_image' && o.width > 0);
    if (!d || !viewer) return;
    if (depthKey === d.width) return;
    depthKey = d.width;
    await askDepth(d.width, null);
  }
  async function askDepth(width, dd) {
    let a;
    try { a = await api(`units/${encodeURIComponent(unit.label)}/depth-error?width=${width}${dd === null ? '' : `&dd=${dd}`}`); } catch (e) {
      if (dd !== null) throw e;
      depthKey = null;
      return put(benchBox, h('p', { class: 'error', id: 'bench-why' }, e.message), (benchBox.hidden = false));
    }
    if (!a.available) { benchBox.hidden = true; viewer.setDepthScale(null); viewer.setDepthError(null); return; }
    viewer.setDepthScale({ mode: 'inverse', near_m: a.range.near_m, far_m: a.range.far_m });
    viewer.setDepthError({ dd_px: a.dd.value, label: a.dd.label, models: a.models.map((m) => ({ label: m.label, error_at_1m_mm: m.error_at_1m_mm })), onDd: (v) => askDepth(width, v) });
    await paintBench(a);
  }
  const mm = (v) => `\u00b1 ${v < 100 ? v.toFixed(1) : v.toFixed(0)} mm`;
  const tagged = (k, words) => h('span', { class: 'tag how', 'data-tag': k }, words);
  async function paintBench(a) {
    let runs = [], why = null;
    try { const r = await api(`units/${encodeURIComponent(unit.label)}/runs?role=bench`); runs = r.runs; why = r.why; } catch (e) { why = e.message; }
    const cal = a.models.find((m) => m.label === 'calibrated'), nom = a.models.find((m) => m.label === 'nominal'), maker = a.bench.maker, r = a.range;
    const heads = ['Tape distance', 'Model, nominal', ...(cal ? ['Model, calibrated'] : []), ...(maker ? ['Maker\'s line'] : []), 'Measured'];
    const rows = a.bench.rows.map((x) => [`${x.z_m} m`, mm(x.models.nominal), ...(cal ? [mm(x.models.calibrated)] : []), ...(maker ? [x.maker_mm === null ? '' : mm(x.maker_mm)] : []),
      x.measured_mm === null ? tagged('not-measured', 'not measured') : mm(x.measured_mm)]);
    const fact = (e) => link(e.key, e.source, true);
    const limit = r.far ? h('span', null, 'near ', b1(`${r.near_m} m`), ' and far ', b1(`${r.far_m} m`), ' ', tagged('source', 'source'), ' the maker\'s ideal range, fact ', fact(r.near), '.')
      : h('span', null, 'near ', b1(`${r.near_m} m`), ' only ', tagged('source', 'source'), ' the maker\'s figure, fact ', fact(r.near), '. The page gives no far limit, so none is drawn.');
    const calWords = cal ? h('span', null, 'calibrated f ', b1(cal.f_px.text), ', B ', b1(cal.B_m.text), ' ', tagged('calibrated', 'calibrated'), ' from the unit\'s saved factory calibration (', h('span', { class: 'mono', title: cal.evidence.sha256 }, short(cal.evidence.sha256)), ').')
      : h('span', null, 'Calibrated: ', tagged('not-measured', 'not read'), ' ', a.calibration.why);
    const sessions = runs.length
      ? h('div', { id: 'bench-sessions' }, h('p', null, `${runs.length} bench session${runs.length === 1 ? '' : 's'} of this unit in the Observatory:`),
        h('ul', null, runs.map((x) => h('li', null, h('a', { href: runHref(x) || '#', 'data-session': x.key, class: 'mono' }, x.key), ` (${x.status || 'status unknown'}${typeof x.length_s === 'number' ? `, ${x.length_s.toFixed(1)} s` : ''})`))),
        h('p', { class: 'muted' }, 'The cells stay "not measured": the bench\'s result format (what a session records for each tape distance) is not built yet (RFC-0049 step L-4), so this panel reads no number from a session.'))
      : h('p', { id: 'bench-empty', class: 'muted' }, 'No bench session of this unit yet. ', why ? `The Observatory was not read (${why}). ` : '',
        'A bench session is a run of kind bench with role bench and this unit in its session, from a flat target at a measured tape distance. The depth bench that makes one is not built yet (RFC-0049 step L-4); until it is, every cell is not measured.');
    benchBox.dataset.state = runs.length ? 'sessions' : 'empty';
    benchBox.hidden = false;
    put(benchBox,
      h('h3', null, 'Bench against the maker'),
      h('p', { class: 'muted' }, `Error at the tape-measure distances: the lesson's model (${a.formula}) at dd ${a.dd.value} px `, tagged('assumed', a.dd.label), `, f ${nom.f_px.text} and B ${nom.B_m.text} `, tagged('nominal', 'nominal'), ' from the page\'s facts.'),
      table(heads, rows),
      h('p', { class: 'muted', id: 'bench-cal' }, calWords),
      maker
        ? h('p', { class: 'muted', id: 'bench-maker' }, 'Maker\'s line ', tagged('source', 'source'), ` ${maker.text}. It implies a disparity error of ${maker.implied_dd_px.toFixed(3)} px: an implication, not a test of the claim.`)
        : h('p', { class: 'muted', id: 'bench-maker' }, 'The page states no accuracy for this camera, so there is no maker\'s line: the measured points are its first error figures.'),
      h('p', { class: 'muted', id: 'bench-range' }, 'The depth colours are spaced by 1 / distance over the useful range: ', limit, ' A pixel outside it is shaded and gives no number.'),
      sessions);
  }
  const b1 = (t) => h('b', null, t);

  // ---- the scan view of a lidar unit (the operator's answer 6 of 2026-12-23): the API's numbers (`GET /units/{label}/scan-view`, the scanning-lidar lesson's formulas over the page's facts)
  // given to the viewer as display parameters, and drawn beside it: the step and where it is from, the blind range, three zoom panels and a chart of the range accuracy against half the spacing between samples, and, in the right pane,
  // the spin rate the reader measured beside the maker's. The page asks again when the measured rate changes (to 0.1 Hz). It computes no number: a zoom's pixels are the API's millimetres.
  const scanOn = { rings: true, blind: true, along: true, spacing: true };
  let scanKey, scanAnswer = null, scanAsking = false;
  const sign = (mm) => `±${mm < 10 ? mm.toFixed(1) : mm.toFixed(0)} mm`;
  const mmText = (mm) => `${mm < 10 ? mm.toFixed(1) : mm.toFixed(0)} mm`;
  const factLink = (e) => link(e.key, e.source, true);
  const WORDS = { accuracy: 'The range accuracy is the larger.', spacing: 'Half the spacing is the larger.', equal: 'The two are equal.' };
  async function scanTick() {
    const sc = offered.find((o) => o.kind === 'scan2d');
    if (!viewer || !sc) return;
    const one = viewer.stats && viewer.stats.streams[sc.name], running = (active || []).includes(sc.name);
    const hz = running && one && one.rate_hz > 0 ? Math.round(one.rate_hz * 10) / 10 : null;
    const key = hz === null ? 'none' : String(hz);
    if (key === scanKey || scanAsking) return;
    scanAsking = true;
    scanKey = key;
    try {
      const a = await api(`units/${encodeURIComponent(unit.label)}/scan-view${hz === null ? '' : `?rate_hz=${hz}`}`);
      if (!a.available) { scanBox.hidden = scanSide.hidden = spinBox.hidden = true; viewer.setScanView(null); return; }
      scanAnswer = a;
      paintScan(a);
    } catch (e) {
      scanKey = undefined;
      put(scanBox, h('p', { class: 'error', id: 'scan-why' }, e.message));
      scanBox.hidden = false;
    } finally { scanAsking = false; }
  }
  function applyScan() {
    const a = scanAnswer;
    if (!a) return;
    viewer.setScanView({ gap_at_1m_mm: a.gap_at_1m_mm, along_mm: a.along.mm, blind_m: a.blind.m, rings: scanOn.rings, blind: scanOn.blind, along: scanOn.along, spacing: scanOn.spacing,
      label: a.step.source === 'maker' ? `the maker's ${a.step.text} step` : `the measured ${a.step.text} step (${a.step.points} points a scan)` });
  }
  function zoomSvg(z) {
    const W = 200, H = 130, cx = W / 2, cy = H / 2, box = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, class: 'scan-zoom', role: 'img', 'aria-label': `A ${W} by ${H} mm view around a point at ${z.d_m.toFixed(2)} m: range accuracy ${z.along_mm} mm along the beam, spacing between samples ${z.gap_mm.toFixed(1)} mm` });
    const a = Math.min(z.along_mm, cy - 2), x = Math.min(z.half_gap_mm, cx - 2);   // one pixel is one millimetre; a length past the view is cut at its edge
    box.append(svgEl('rect', { width: W, height: H, class: 'sz-bg' }), svgEl('path', { d: `M${cx} 0V${H}M0 ${cy}H${W}`, class: 'sz-axes' }));
    for (let k = -3; k <= 3; k++) { const px = cx + k * z.gap_mm; if (px > 3 && px < W - 3) box.append(svgEl('circle', { cx: px, cy, r: 3.2, class: 'sz-dot' })); }
    box.append(svgEl('rect', { x: cx - x, y: cy - a, width: 2 * x, height: 2 * a, class: 'sz-box' }), svgEl('path', { d: `M${cx} ${cy - a}V${cy + a}`, class: 'sz-along' }), svgEl('path', { d: `M${cx - x} ${cy}H${cx + x}`, class: 'sz-across' }));   // the dashed box is the range accuracy by half the spacing; the horizontal line is half the spacing each side of the dot: how far a feature can lie from the nearer sample
    return box;
  }
  function errorChart(a) {
    const W = 420, H = 190, L = 34, T = 14, R = 8, B = 26, xmax = a.range_max.m, ymax = Math.max(a.along.mm, (a.gap_at_1m_mm / 2) * xmax) * 1.08;
    const X = (d) => L + (d / xmax) * (W - L - R), Y = (v) => H - B - (v / ymax) * (H - T - B);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, class: 'scan-chart', role: 'img', 'aria-label': `The range accuracy and half the spacing between samples against distance, equal at ${a.crossing.m.toFixed(2)} m` });
    svg.append(svgEl('rect', { width: W, height: H, class: 'sz-bg' }));
    for (let d = 0; d <= xmax + 1e-9; d += 2) { const t = svgEl('text', { x: X(d), y: H - 10, class: 'sz-t', 'text-anchor': 'middle' }); t.textContent = String(d); svg.append(t); }
    for (let i = 0; i <= 4; i++) { const v = (ymax * i) / 4, t = svgEl('text', { x: L - 4, y: Y(v) + 4, class: 'sz-t', 'text-anchor': 'end' }); t.textContent = v.toFixed(0); svg.append(t); }
    svg.append(svgEl('path', { d: `M${X(0)} ${Y(a.along.mm)}H${X(xmax)}`, class: 'sz-along' }), svgEl('path', { d: `M${X(0)} ${Y(0)}L${X(xmax)} ${Y((a.gap_at_1m_mm / 2) * xmax)}`, class: 'sz-across' }),
      svgEl('path', { d: `M${X(a.crossing.m)} ${T}V${H - B}`, class: 'sz-cross' }), svgEl('circle', { cx: X(a.crossing.m), cy: Y(a.along.mm), r: 4, class: 'sz-dot' }));
    const lab = svgEl('text', { x: X(a.crossing.m) + 4, y: T + 10, class: 'sz-t' });
    lab.textContent = `${a.crossing.m.toFixed(2)} m`;
    svg.append(lab);
    return svg;
  }
  // the switches are made once: the spin rate the reader measures moves by a tenth of a hertz on a loaded machine, which draws the panel again, and a control replaced under a click takes the click with it
  const sw = (k, words) => h('label', { class: 'tap' }, h('input', { type: 'checkbox', id: `sv-${k}`, checked: scanOn[k] }), ' ', words);
  const switches = h('div', { class: 'scan-toggles', id: 'scan-toggles' }, sw('rings', 'Rings labelled with the point spacing'), sw('blind', 'Blind range as a dead circle'), sw('along', 'Range-accuracy bars along the beam'), sw('spacing', 'Spacing bars across the beam (what can hide)'));
  switches.addEventListener('change', (e) => { scanOn[e.target.id.slice(3)] = e.target.checked; applyScan(); });

  function paintScan(a) {
    folds.rename('learn', 'Learning the lidar');
    applyScan();
    const st = a.step, across = tagged(a.crossing.label, a.crossing.label);
    const zooms = h('div', { class: 'scan-zooms' }, a.zoom.map((z) => h('div', { class: 'scan-zoom-cell', 'data-zoom': z.id },
      h('p', null, h('b', null, z.id === 'crossing' ? `Where they are equal, ${z.d_m.toFixed(2)} m` : z.id === 'max' ? `At ${z.d_m} m (white target)` : `At ${z.d_m} m`), `: range accuracy ${sign(z.along_mm)} along the beam; neighbouring samples ${mmText(z.gap_mm)} apart, so ${mmText(z.half_gap_mm)} is how far a feature can lie from the nearer of the two. `,
        h('span', { class: z.larger === 'equal' ? 'good' : null }, WORDS[z.larger])), zoomSvg(z))));
    put(scanSide, h('h2', null, 'Scan view ', h('small', null, 'on the scan')),
      switches,
      h('p', { class: 'muted', id: 'scan-step' }, 'The spacing between samples rests on the ', st.source === 'maker' ? h('span', null, `maker's angular step, ${st.text} `, tagged('source', 'source'), ' (fact ', factLink({ key: st.fact, source: st.source_url }), ')') : h('span', null, `measured step, ${st.text} `, tagged('measured', 'measured')),
        `. ${cap(st.why)}.`),
      h('p', { class: 'muted', id: 'scan-blind' }, 'Nothing nearer than ', h('b', null, `${+(a.blind.m * 100).toPrecision(2)} cm`), ' is measured ', tagged('source', 'source'), ' (fact ', factLink(a.blind), '): drawn as a dead circle, with the inset at a 0.25 m view.'));
    scanSide.hidden = false;
    put(scanBox,
      h('h3', null, 'Range accuracy against the spacing between samples'),
      zooms,
      h('div', { class: 'scan-chartbox' }, h('div', { id: 'scan-chart' }, errorChart(a)),
        h('div', { class: 'stack' },
          h('p', { class: 'muted', id: 'scan-cross' }, `Half the spacing between samples equals the range accuracy at ${a.crossing.m.toFixed(2)} m, where each is ${a.along.mm} mm. Beyond it, half the spacing is larger than the maker's ±${a.along.mm} mm range accuracy: what can hide between two points is wider than what the range gets wrong. These are two different quantities, not two errors.`),
          h('p', { class: 'muted' }, h('span', { class: 'sz-key along' }), `range accuracy, along the beam: ${sign(a.along.mm)}, the same at every distance `, tagged('source', 'source'), ' (fact ', factLink(a.along), '). The maker gives the along-beam figure only, with no statement of how it was measured.'),
          h('p', { class: 'muted' }, h('span', { class: 'sz-key across' }), 'across the beam: the spacing between samples on a wall facing the sensor, ', across, ' counted from the step; half of it is how far a feature can lie from the nearer sample; a feature narrower than the spacing can hide between two points. The maker gives no bearing error, so the across-beam position error is not given.'))));
    scanBox.hidden = false;
    paintSpin(a.spin);
  }
  function paintSpin(sp) {
    const m = sp.maker, hz = (v) => `${+v.toFixed(2)} Hz`, row = (k, title, value, tags, maker) => h('div', { class: 'mrow', 'data-k': k },
      h('div', { class: 'mrow-top' }, h('span', null, title), h('span', { class: 'n' }, value, ' ', tags)), h('span', { class: 'muted' }, 'maker: ', maker, ' ', tagged('source', 'source')));
    const deg = (v) => `${+v.toFixed(3)}°`;
    const have = !!sp.measured;
    const pending = () => tagged('not-measured', 'not measured');
    put(spinBox, h('h2', null, 'Spin rate ', h('small', null, 'against the maker\'s')),
      row('rate', 'Spin rate', have ? hz(sp.measured.rate_hz) : '', have ? tagged('measured', 'measured') : pending(), `${m.min_hz} to ${m.max_hz} Hz, typical ${m.typical_hz} Hz`),
      row('points', 'Points a turn', have ? `${sp.points_per_turn.value.toFixed(0)}` : '', have ? tagged('assumed', 'assumed') : pending(), `${m.points_typical} at typical; ${m.points_slow} to ${m.points_fast.toFixed(0)}`),
      row('step', 'Angular step', have ? deg(sp.step_at_rate.deg) : '', have ? tagged('assumed', 'assumed') : pending(), `${deg(m.step_typical_deg)} at typical; ${deg(m.step_slow_deg)} to ${deg(m.step_fast_deg)}`),
      h('p', { id: 'spin-verdict', class: `spin-verdict ${sp.level === 'warning' ? 'warning' : sp.level === 'note' ? 'note' : ''}`, 'data-level': sp.level },
        have ? `The rate ${sp.verdict}.` : `Not measured: ${sp.why}.`,
        sp.level === 'note' || sp.level === 'warning' ? ` The rings keep the maker's step; at this rate every gap in them would be ${Math.abs((sp.gap_ratio - 1) * 100).toFixed(0)} % ${sp.gap_ratio >= 1 ? 'wider' : 'narrower'}.` : ''),
      have ? h('p', { class: 'muted' }, 'The points a turn and the step assume the maker\'s sample rate of ', `${m.sample_rate_hz} a second`, ' holds at this spin rate: the reader gives no point count of its own.') : null);
    spinBox.hidden = false;
  }


  // ---- what a unit's own numbers and a ruler can tell us that its maker does not (the operator's answer 7 of 2026-12-23): the depth stream as it gives itself now with "Keep as measured facts", and a
  // Measure tab: the LiDAR bench and the smallest object (every cell not measured: no bench exists), and the camera ruler (two clicks on the colour frame, the API computes). Measured facts are kept
  // by the API in the Workshop's state, apart from the maker's facts. The page keeps what the reader said and the API computed; it computes nothing.
  let measurePlan = null, measuredList = null, rulerPts = null, rulerResult = null;
  const kept = (k) => measuredList && measuredList.wanted.find((w) => w.key === k && w.measured);
  const fmtVal = (v, unit) => (Array.isArray(v) ? v.join(' × ') : String(+v.toPrecision(4))) + (unit ? ` ${unit}` : '');
  const nowRows = {};
  function nowRow(k, title) {
    const v = h('span', { class: 'n', 'data-v': '' }), tags = h('span', { 'data-tags': '' }), keptLine = h('span', { class: 'muted', 'data-kept-line': '' });
    nowRows[k] = { v, tags, keptLine, el: h('div', { class: 'mrow', 'data-k': k }, h('div', { class: 'mrow-top' }, h('span', null, title), h('span', null, v, ' ', tags)), keptLine) };
    return nowRows[k].el;
  }
  const keepStream = h('button', { class: 'ui-btn', type: 'button', id: 'keep-stream', disabled: true }, 'Keep as measured facts');
  const nowConditions = h('input', { class: 'ui-input', id: 'stream-conditions', placeholder: 'conditions, e.g. a desk, daylight', 'aria-label': 'Conditions of this measurement', maxlength: '200' });
  const nowStatus = h('p', { class: 'muted', id: 'stream-now-status', role: 'status' });
  function nowValues() {
    const d = offered.find((o) => o.kind === 'depth_image');
    const st = d && viewer && viewer.stats && viewer.stats.streams[d.name], on = d && (active || []).includes(d.name);
    return { d, st: on ? st : null, on };
  }
  // Keep is enabled while the depth stream runs and a reading has been seen in the last 3 s, not on each stats message: a message that carries no rate or fill for a second (a loaded machine, a
  // frame late) must not flip the button off and on, because a click that lands on a button that has just been disabled is dropped by the browser without an event
  let lastReading = null;
  function nowTick() {
    if (!measurePlan || !measurePlan.available) return;
    const { d, st, on } = nowValues();
    const set = (k, text, tag) => { const r = nowRows[k]; r.v.textContent = text; put(r.tags, tag ? tagged(tag, tag === 'not-measured' ? 'not measured' : tag) : null); };
    set('size', d && st ? `${d.width} × ${d.height} px` : '', d && st ? 'device' : 'not-measured');   // the size the stream declares: reported by the device, not measured here
    set('rate', st && st.rate_hz > 0 ? `${st.rate_hz.toFixed(1)} Hz` : '', st && st.rate_hz > 0 ? 'measured' : 'not-measured');
    set('valid', st && typeof st.fill === 'number' ? `${(st.fill * 100).toFixed(0)} %` : '', st && typeof st.fill === 'number' ? 'measured' : 'not-measured');
    if (d && st && st.rate_hz > 0 && typeof st.fill === 'number') lastReading = { width: d.width, height: d.height, rate_hz: st.rate_hz, fill: st.fill, at: performance.now() };
    if (!on) lastReading = null;
    keepStream.disabled = !(lastReading && performance.now() - lastReading.at < 3000);
    nowStatus.textContent = d && st ? 'Read from the stream now.' : 'Switch the depth stream on under Streams to read it.';
  }
  function nowKept() {
    for (const [row, key] of [['size', 'lidar_depth_size_px'], ['rate', 'lidar_depth_rate_hz'], ['valid', 'lidar_depth_valid_pct'], ['range', 'lidar_range_m'], ['fov', 'main_camera_hfov_deg']]) {
      const w = kept(key), r = nowRows[row];
      if (row === 'range' || row === 'fov') { r.v.textContent = w ? fmtVal(w.measured.value, w.measured.unit) : ''; put(r.tags, w ? tagged('measured', 'measured') : tagged('not-measured', 'not measured')); }
      put(r.keptLine, w ? h('span', { 'data-kept': '' }, `kept ${w.measured.date}: ${fmtVal(w.measured.value, w.measured.unit)}${w.measured.conditions ? `, ${w.measured.conditions}` : ''}`) : null);
    }
  }
  keepStream.addEventListener('click', async () => {
    const r = lastReading;
    if (!r || performance.now() - r.at > 3000) { nowStatus.textContent = 'No reading of the depth stream in the last 3 s: it is not running, or the reader sent no numbers. Nothing was kept.'; return; }
    try {
      const out = await post(`units/${encodeURIComponent(unit.label)}/measured`, { from: 'stream', width: r.width, height: r.height, rate_hz: r.rate_hz, valid_pct: r.fill * 100, conditions: nowConditions.value.trim() });
      measuredList = await api(`sensors/${encodeURIComponent(unit.sensor)}/measured?unit=${encodeURIComponent(unit.label)}`);
      nowKept();
      nowStatus.textContent = `Kept ${out.kept.length} measured facts of ${unit.label}. They are listed on the sensor's page under Measured on a real one, apart from the maker's.`;
    } catch (e) { nowStatus.textContent = e.message; nowStatus.classList.add('error'); }
  });
  const rulerMm = h('input', { class: 'ui-input', id: 'ruler-mm', type: 'number', min: '1', step: 'any', inputmode: 'decimal', 'aria-label': 'The ruler\'s width at the target, millimetres' });
  const rulerDist = h('input', { class: 'ui-input', id: 'ruler-dist', type: 'number', min: '1', step: 'any', inputmode: 'decimal', 'aria-label': 'The taped distance to the target, millimetres' });
  const rulerColour = h('button', { class: 'ui-btn', type: 'button', id: 'ruler-colour' }, 'Show the colour view');
  const rulerPoints = h('p', { class: 'muted', id: 'ruler-points', role: 'status' }, 'Click the two ends of the ruler on the colour frame.');
  const rulerOut = h('div', { id: 'ruler-result', 'aria-live': 'polite' });
  const rulerKeep = h('button', { class: 'ui-btn', type: 'button', id: 'ruler-keep', disabled: true }, 'Keep as measured facts');
  const rulerKeptNote = h('span', { 'data-ruler-note': '' });
  async function rulerCompute() {
    put(rulerOut);
    if (!rulerPts || !(+rulerMm.value > 0) || !(+rulerDist.value > 0)) { rulerResult = null; rulerKeep.disabled = true; return; }   // while a new answer is asked for, the last one stays and Keep stays as it was: a button that flips off and on drops a click
    const q = new URLSearchParams({ ruler_mm: rulerMm.value, distance_mm: rulerDist.value, x1: rulerPts.x1, y1: rulerPts.y1, x2: rulerPts.x2, y2: rulerPts.y2, width: rulerPts.width, height: rulerPts.height });
    try {
      const r = await api(`units/${encodeURIComponent(unit.label)}/camera-ruler?${q}`);
      if (!r.available) { rulerResult = null; rulerKeep.disabled = true; put(rulerOut, h('p', { class: 'muted' }, r.why)); return; }
      rulerResult = r;
      const row = (k, title, v) => h('tr', { 'data-k': k }, h('th', { scope: 'row' }, title), h('td', { class: 'n' }, v, ' ', tagged('measured', 'measured')));
      put(rulerOut, h('table', { class: 'list' }, h('tbody', null,
        row('hfov', 'Horizontal field of view', `${r.hfov_deg.toFixed(1)}°`), row('vfov', 'Vertical field of view', `${r.vfov_deg.toFixed(1)}°`),
        row('footprint', 'One pixel covers', `${r.footprint_mm.toFixed(3)} mm at ${r.inputs.distance_mm.value} mm`), row('angle', 'Angle of one pixel', `${r.pixel_angle_mrad.toFixed(3)} mrad`),
        row('scene', 'The whole image covers', `${r.scene_mm.width.toFixed(0)} × ${r.scene_mm.height.toFixed(0)} mm there`))));
      rulerKeep.disabled = false;
    } catch (e) { rulerResult = null; rulerKeep.disabled = true; put(rulerOut, h('p', { class: 'error', role: 'alert' }, e.message)); }
  }
  rulerMm.addEventListener('input', rulerCompute);
  rulerDist.addEventListener('input', rulerCompute);
  // the ruler is far under the picture it is clicked on: its button goes up to the picture, and the second click comes back to the result
  let sentUp = false;
  rulerColour.addEventListener('click', () => { viewer.setView('colour'); sentUp = true; (view.querySelector('.vw-panel[data-rank="1"]') || view).scrollIntoView({ block: 'center' }); });
  rulerKeep.addEventListener('click', async () => {
    try {
      const body = { from: 'ruler', ruler_mm: +rulerMm.value, distance_mm: +rulerDist.value, ...rulerPts, conditions: `a ${rulerMm.value} mm ruler at ${rulerDist.value} mm` };
      const out = await post(`units/${encodeURIComponent(unit.label)}/measured`, body);
      measuredList = await api(`sensors/${encodeURIComponent(unit.sensor)}/measured?unit=${encodeURIComponent(unit.label)}`);
      nowKept();
      put(rulerKeptNote, h('span', { id: 'ruler-kept', role: 'status' }, `Kept ${out.kept.length} measured facts.`));
    } catch (e) { put(rulerKeptNote, h('span', { class: 'error', role: 'alert' }, e.message)); }
  });
  function paintMeasure(plan, runs, why) {
    const b = plan.bench, o = plan.smallest, nm = () => tagged('not-measured', 'not measured');
    const sessions = runs.length
      ? h('div', { id: 'bench-sessions' }, h('p', null, `${runs.length} bench session${runs.length === 1 ? '' : 's'} of this unit in the Observatory:`),
        h('ul', null, runs.map((x) => h('li', null, h('a', { href: runHref(x) || '#', 'data-session': x.key, class: 'mono' }, x.key), ` (${x.status || 'status unknown'}${typeof x.length_s === 'number' ? `, ${x.length_s.toFixed(1)} s` : ''})`))),
        h('p', { class: 'muted' }, 'The cells stay "not measured": the bench\'s result format is not built yet (RFC-0049 step L-4), so this panel reads no number from a session.'))
      : h('p', { id: 'bench-empty', class: 'muted' }, 'No bench session of this unit yet. ', why ? `The Observatory was not read (${why}). ` : '',
        'A bench session is a run with role bench and this unit in its session: a flat target square to the phone at a tape-measured distance, the depth stream recorded. The bench that makes one is not built yet; until it is, every cell is not measured.');
    put(measureBox,
      h('section', { id: 'measure-bench', class: 'bench', 'data-state': runs.length ? 'sessions' : 'empty' },
        h('h3', null, 'Measure the LiDAR against a tape'),
        h('p', { class: 'muted' }, 'Apple publishes no range, accuracy or behaviour in light for the phone\'s LiDAR, and the page has none. The way to learn them is a flat target at tape distances, a light and a dark one, indoors and in daylight. Nothing is measured yet, so no figure is held.'),
        h('table', { class: 'list' }, h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Tape distance'), b.conditions.map((c) => h('th', { scope: 'col' }, c.target, h('br'), c.light)))),
          h('tbody', null, b.rows.map((r) => h('tr', { 'data-distance': r.distance_m }, h('td', { class: 'n' }, `${r.distance_m} m`), b.conditions.map((c) => h('td', null, r.cells[c.id] === null ? nm() : String(r.cells[c.id]))))))),
        sessions),
      h('section', { id: 'measure-smallest', class: 'bench' },
        h('h3', null, 'The smallest object seen'),
        h('p', { class: 'muted' }, 'A pixel that covers two surfaces mixes them, so how soon a small object is lost has to be measured: the pixels an object fills at 1 and 2 m, and where it goes into the background. Apple gives no field of view for the depth, so no footprint is computed. The widths are ones to try ', tagged('assumed', 'assumed'), '.'),
        h('table', { class: 'list' }, h('thead', null, h('tr', null, ['Object width', 'Pixels at 1 m', 'Pixels at 2 m', 'Gone at'].map((t) => h('th', { scope: 'col' }, t)))),
          h('tbody', null, o.rows.map((r) => h('tr', { 'data-object': r.object_mm }, h('td', { class: 'n' }, `${r.object_mm} mm `, tagged('assumed', 'assumed')), h('td', null, nm()), h('td', null, nm()), h('td', null, nm())))))),
      h('section', { id: 'measure-ruler', class: 'bench' },
        h('h3', null, 'Camera ruler'),
        h('p', { class: 'muted' }, 'Apple publishes no field of view or pixel size for the main camera. Lay a ruler across the target at a taped distance, show the colour view, click the ruler\'s two ends on the frame, and type the ruler\'s width and the distance. The Workshop works out the field of view and what one pixel covers from the pixels between your two points.'),
        h('div', { class: 'toolbar' }, h('label', null, 'Ruler width, mm ', rulerMm), h('label', null, 'Distance by tape, mm ', rulerDist), rulerColour),
        rulerPoints, rulerOut, h('p', null, rulerKeep, ' ', rulerKeptNote)));
  }
  async function measureInit() {
    if (!viewer) return;
    try { measurePlan = await api(`units/${encodeURIComponent(unit.label)}/measure`); } catch (e) { return; }
    if (!measurePlan.available) return;
    let runs = [], why = null;
    try { const r = await api(`units/${encodeURIComponent(unit.label)}/runs?role=bench`); runs = r.runs; why = r.why; } catch (e) { why = e.message; }
    try { measuredList = await api(`sensors/${encodeURIComponent(unit.sensor)}/measured?unit=${encodeURIComponent(unit.label)}`); } catch (e) { measuredList = null; }
    paintMeasure(measurePlan, runs, why);
    folds.add('measure', 'Measure', 'with a tape and a ruler', measureBox, 'presets');
    put(nowBox, h('h2', null, 'What the stream gives now ', h('small', null, 'the phone\'s own numbers')),
      nowRow('size', 'Depth image size'), nowRow('rate', 'Stream rate, as delivered by the reader'), nowRow('valid', 'Valid pixels, as delivered by the reader'), nowRow('range', 'Range'), nowRow('fov', 'Field of view'),
      h('div', { class: 'toolbar' }, h('label', { for: 'stream-conditions', class: 'grow' }, 'Conditions', nowConditions)),
      h('p', { class: 'muted', id: 'now-basis' }, 'The rate and the valid pixels are measured as the reader delivers them: counted by the reader in the frames it received, not the sensor\'s own rate or figure.'),
      h('p', null, keepStream), nowStatus,
      h('p', { class: 'muted' }, 'Apple publishes no range, resolution or field of view for the LiDAR. What the stream says of itself is kept as a measured fact of this unit, apart from the maker\'s: the date and the conditions go with it.'));
    nowBox.hidden = false;
    nowKept();
    nowTick();
    viewer.setRuler({ onPoints: (p) => { rulerPts = p; rulerPoints.textContent = `Points marked on the ${p.width} × ${p.height} px image: (${p.x1.toFixed(0)}, ${p.y1.toFixed(0)}) and (${p.x2.toFixed(0)}, ${p.y2.toFixed(0)}) px, ${Math.hypot(p.x2 - p.x1, p.y2 - p.y1).toFixed(0)} px apart.`; rulerCompute(); if (sentUp) { sentUp = false; rulerPoints.scrollIntoView({ block: 'center' }); } } });
  }

  try { vocabulary = await rpc('vocabulary.terms'); } catch (e) { /* a reader without the method: the controls say the meaning is not given */ }
  try { await refresh(); await drawPresets(); } catch (e) { say(e.message, true); }
  measureInit();
  setTimeout(pollFault, 2000);
  await pollRecording();
}
load();
