// A unit's page: its record (`GET /units/{label}`), and, when a reader has the unit, the live view (libs/web/viewer) and the controls. The
// controls are drawn from what the reader declares (`device.settings`, `streams.list`, `device.capabilities`), never from a maker or a model: a
// bool is a switch, an enum a select, a range a slider with its unit, each with a short line (its sentence and its source) and, on demand, the full
// sentence, what it controls in the vocabulary, its values and its source. Learning the camera (V6) is the reader's numbers, a held depth frame and the
// numbers beside the live ones, and a note; the reader computes every number and the difference and verdict of a held one (`stats.compare`), this page only draws them. Whether the unit is stale
// (its firmware or calibration differs from its record) is the API's answer; it never blocks the view. Record and Snapshot open a run (RFC-0042's
// amendment of 2026-12-22): this page names the unit and the preset, the Workshop builds the run's header and the reader writes the run into the data folder.
// The unit's runs are the Workshop's own answer (`GET /units/{label}/runs`, read through the Observatory's API), each opened in the Observatory's page;
// only a plain-file recording from before (the reader's own folder) is replayed here, from the reader's recordings address. The page writes nothing.
import { api, badge, fail, h, link, post, sensorHref, shell, table, put } from './common.js';
import { mount, live as liveSource, recorded } from '../lib/viewer/viewer.js';

const label = decodeURIComponent(location.pathname.split('/').pop());
const main = shell('Inventory', label, {
  real: 'the unit\'s record and, when a reader has it, the reader\'s streams and numbers, now',
  derived: 'the stale check and every number\'s difference and verdict, the API\'s and the reader\'s',
  notShown: 'the live view and the controls of a unit no reader has',
});
// the vocabulary types a setting of each type may control (the reader checks it too): picks the right definition of a name two kinds define
const FITS = { bool: ['bool'], enum: ['enum', 'text'], range: ['number'] };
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

async function load() {
  try {
    const [r, lv] = await Promise.all([api(`units/${encodeURIComponent(label)}`), api(`units/${encodeURIComponent(label)}/live`)]);
    const u = r.unit, rec = r.record;
    document.title = `${u.label} · Workshop`;
    const fact = (k, v) => [h('dt', null, k), h('dd', null, v)];
    const chips = [badge(u.badge, u.problems.length ? 'problem' : u.status), u.problems.map((p) => h('span', { class: 'why' }, p))];
    if (lv.stale) {
      chips.push(lv.stale.stale ? badge('stale', 'stale') : badge('ok', 'matches its record'));
      chips.push(lv.stale.reasons.map((s) => h('span', { class: 'why', 'data-stale-reason': '' }, s)));
    }
    const liveCard = h('section', { class: 'card', id: 'live' }, h('h2', null, 'Live view'));
    put(main,
      h('header', { class: 'card' }, h('h1', null, u.label), h('div', { class: 'chips', id: 'unit-chips' }, chips)),
      liveCard,
      h('section', { class: 'card', id: 'record' }, h('h2', null, 'Unit record'), h('dl', { class: 'facts' },
        fact('Sensor', u.sensor_name ? link(u.sensor_name, sensorHref(u.sensor)) : text(u.sensor)), fact('Maker', text(u.maker)), fact('Kind', u.kinds.join(', ') || 'none'),
        fact('Where', u.where), fact('Since', text(u.since)), fact('Serial', text(u.serial)), fact('Firmware', text(u.firmware)),
        fact('Hardware revision', text(rec.hardware_revision)), fact('Acquired', text(rec.acquired)), fact('Notes', text(rec.notes)))),
      h('section', { class: 'card' }, h('h2', null, 'History'), r.history.length
        ? table(['At', 'Where', 'By'], r.history.map((x) => [x.at, x.where, x.by])) : h('p', { class: 'muted' }, 'No history recorded.')),
      h('section', { class: 'card' }, h('h2', null, 'Calibration'),
        r.calibration.length ? table(['Name', 'Value', 'Evidence'], r.calibration.map((c) => [h('span', { class: 'mono' }, c.name), text(c.value), `${c.evidence} sessions`])) : h('p', { class: 'muted' }, 'None recorded.'),
        rec.factory_calibration ? h('p', { class: 'muted' }, `Factory calibration: ${rec.factory_calibration.file}, sha256 ${rec.factory_calibration.sha256 || `not recorded (${rec.factory_calibration.sha256_reason})`}, read ${rec.factory_calibration.read_at}`) : null));
    if (lv.stale) liveCard.append(staleTable(lv.stale));
    if (lv.stale && lv.stale.stale) liveCard.append(rerecord(u.label));
    const recorded = takeNotice();
    if (recorded) liveCard.append(h('p', { class: 'muted', id: 'rerecord-done', role: 'status' }, recorded));
    if (!lv.reader) return liveCard.append(h('p', { class: 'muted', id: 'live-why' }, lv.why));
    await liveView(liveCard, lv.reader, u);
  } catch (e) { fail(main, e); }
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

function staleTable(stale) {
  return h('details', { id: 'stale-checks' }, h('summary', null, 'What was checked against the unit record'),
    table(['Check', 'Record', 'Device', 'State'], stale.checks.map((c) => [c.name, h('span', { class: 'mono' }, text(c.recorded)), h('span', { class: 'mono' }, text(c.device)), STATE[c.state] || c.state])));
}

// The reader's browser addresses are opened by this page itself (ADR-0042 decision 5). A loopback one names the machine the page is on, so from a page
// opened at another machine's address it is the viewer's own machine (or mixed content over https): its host:port when that is the case, else null.
const LOOPBACK = ['127.0.0.1', 'localhost', '[::1]'];
function ownMachine(address) {
  try { const u = new URL(address); return LOOPBACK.includes(u.hostname) && !LOOPBACK.includes(location.hostname) ? u.host : null; } catch (e) { return null; }
}
const needsReaderMachine = (what, host) => h('p', { class: 'muted', id: 'remote-gap' },
  `The ${what} needs the machine the reader runs on. This page was opened at ${location.host}, and the reader's browser address (${host}) is that machine's own. Open the Workshop there (http://127.0.0.1:<port>/, or the Observatory's /workshop/ on that machine) to see it. Reaching it from another machine needs the remote entrance, which is not built yet. The controls below still work: they go through the Workshop.`);

// Under the Observatory's workshop mount the run's page is on this origin, at the Observatory's root (one level above the Workshop's root, the page's base);
// the installation's URL (loopback on the X3) would be wrong there. Anywhere else it is the absolute one.
const WORKSHOP_ROOT = new URL('.', document.baseURI);
const underMount = (x) => Boolean(x.path) && WORKSHOP_ROOT.pathname.split('/').filter(Boolean).at(-1) === 'workshop';
const runHref = (x) => (underMount(x) ? new URL(`../${x.path}`, WORKSHOP_ROOT).href : x.href);

async function liveView(card, reader, unit) {
  const rpc = rpcTo(reader.rpc);
  const dev = reader.device.identity;
  const viewerBox = h('div', { id: 'viewer' });
  const controls = h('div', { id: 'controls', class: 'controls' });
  const presets = h('div', { id: 'presets' });
  const status = h('p', { class: 'muted', id: 'control-status', role: 'status' }, 'Settings last until you release them or the Workshop stops.');
  const learnBox = h('div', { id: 'learn', class: 'controls' });
  const recordBox = h('div', { id: 'record-controls', class: 'controls' });
  const recordingsBox = h('div', { id: 'recordings' });
  const olderBox = h('div', { id: 'older-recordings' });
  const replayBox = h('div', { id: 'replay' });
  const faultNote = h('p', { class: 'error', id: 'reader-fault', role: 'alert', hidden: true });
  // the order of the work: look, change a setting, see what moved, keep it (record), and the saved presets; the unit's own record, its history and its calibration follow the card
  card.append(h('p', { class: 'muted' }, `Reader ${reader.name}: ${dev.maker} ${dev.model}, serial ${dev.serial}.`), faultNote, viewerBox,
    h('h3', null, 'Controls'), controls, status, h('h3', null, 'Learning the camera'), learnBox,
    h('h3', null, 'Record'), recordBox, h('h3', null, 'This unit\'s runs'), recordingsBox, olderBox, replayBox, h('h3', null, 'Presets'), presets);
  if (!reader.ws) viewerBox.append(h('p', { class: 'muted' }, 'This reader has no browser address (`ws` in the installation file), so nothing is drawn.'));
  else if (ownMachine(reader.ws)) viewerBox.append(needsReaderMachine('live view', ownMachine(reader.ws)));
  else window.viewer = mount(viewerBox, { source: liveSource(reader.ws), controls: { url: reader.rpc } });
  const viewer = window.viewer instanceof HTMLElement ? null : window.viewer || null;   // a bare `window.viewer` is the #viewer element when nothing was mounted
  const chosenMode = new Map();   // stream -> the mode the operator picked for it (a mode's key), for a stream that is not running
  let vocabulary = {};   // term -> [definition] from the reader's vocabulary.terms; empty when the reader cannot say
  let hasSettings = true;   // false for a device that declares none (the lidar): no preset can be saved, and the Presets section says so
  let appliedPreset = null;   // the sha256 of the preset the operator applied and has not changed since: a recording names it in its run
  let depthless = false;   // true for a device that offers no depth stream: Hold and the numbers compare a depth frame and a region of it

  const say = (msg, bad = false) => { status.textContent = msg; status.classList.toggle('error', bad); };
  const guarded = (fn) => async (...args) => { try { await fn(...args); } catch (e) { say(e.message, true); try { await refresh(); } catch (e2) { /* the reader is gone: the message above says so */ } } };

  // the reader stops the streams when its device fails and says why in streams.list; the streams switch off here, so the reason is shown, not left to be guessed
  const paintFault = (f) => {
    faultNote.hidden = !f;
    faultNote.textContent = f ? `The reader stopped reading: ${f.reason}. Switch a stream on again under Controls to start it.` : '';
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
  let switching = 0;
  const mayDraw = (seq) => seq === drawSeq && switching === 0;
  async function refresh() {
    const seq = ++drawSeq;
    const [settings, streams, caps, origins, dump] = await Promise.all([rpc('device.settings'), rpc('streams.list'), rpc('device.capabilities'), originsOf(), dumpOf()]);
    if (mayDraw(seq)) drawControls(settings, streams, caps, origins, dump);
  }

  function setting(s) {
    const id = 'set-' + s.name.replace(/[^A-Za-z0-9_-]/g, '_');
    let input;
    if (s.type === 'bool') {
      input = h('input', { type: 'checkbox', role: 'switch', id });
      input.checked = !!s.value;
      input.addEventListener('change', guarded(() => apply({ [s.name]: input.checked })));
    } else if (s.type === 'enum') {
      input = h('select', { class: 'ui-input', id }, s.values.map((v) => h('option', { value: v }, v)));
      input.value = s.value;
      input.addEventListener('change', guarded(() => apply({ [s.name]: input.value })));
    } else {
      const slider = h('input', { type: 'range', id, min: s.minimum, max: s.maximum, step: s.step ?? 'any' });
      slider.value = s.value;
      const out = h('output', { for: id }, `${s.value} ${s.unit}`);
      slider.addEventListener('input', () => { out.textContent = `${slider.value} ${s.unit}`; });
      slider.addEventListener('change', guarded(() => apply({ [s.name]: Number(slider.value) })));
      input = h('span', { class: 'ctl' }, slider, out);
    }
    return h('div', { class: 'control', 'data-setting': s.name, 'data-type': s.type },
      h('label', { for: id }, h('span', { class: 'mono' }, s.name)), input,
      help(s));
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
    hasSettings = settings.length > 0;
    depthless = !streams.offered.some((o) => o.kind === 'depth_image');
    if (depthless) {
      put(learnBox,
        h('p', { class: 'muted', id: 'no-learning' }, 'This device offers no depth stream, so there is nothing to hold or to compare here: Hold and the numbers table work on a depth frame and a region of it, and a scan has neither. The reader still counts the stream\'s rate and drops in its stats message; nothing is written.'),
        h('div', { class: 'toolbar' }, h('label', { for: 'note', class: 'grow' }, 'Note', note)),
        h('p', { class: 'muted', id: 'note-help' }, 'A note is attached to the next recording you start.'), heldNote);
    }
    const focused = document.activeElement && document.activeElement.id;
    const running = new Set(streams.active);
    const modeKey = (m) => `${m.width} x ${m.height}, ${m.fps} fps, ${m.encoding}`;
    // the modes the reader says each stream has (`streams.list` `available`), one select for a stream that has more than one; what is chosen for a stream not running
    // is kept in the page until it is switched on
    const selectedModes = () => Object.fromEntries(streams.offered.filter((o) => document.getElementById('mode-' + o.name)).map((o) => {
      const m = JSON.parse(document.getElementById('mode-' + o.name).value);
      return [o.name, { width: m.width, height: m.height, fps: m.fps, encoding: m.encoding }];
    }));
    const wantedNames = (changed, on) => streams.offered.map((o) => o.name).filter((n) => (n === changed ? on : document.getElementById('stream-' + n).checked));
    const start = async (names) => {
      const modes = selectedModes();
      switching += 1;
      try {
        await (names.length ? rpc('streams.start', { names, modes: Object.fromEntries(Object.entries(modes).filter(([n]) => names.includes(n) && n !== 'detections')) }) : rpc('streams.stop'));
      } finally {
        switching -= 1;
      }
      say(`Streams running: ${names.join(', ') || 'none'}.`);
      await refresh();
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
      return h('div', { class: 'control', 'data-stream': m.name }, h('label', { for: id }, h('span', { class: 'mono' }, m.name)), box, pick,
        h('span', { class: 'why' }, `${m.kind}, ${m.width} x ${m.height}, ${m.fps} fps, ${m.encoding}`), refused ? h('span', { class: 'error', 'data-refused': m.name }, `refused: ${refused}`) : null);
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
      say(`Saved preset ${p.sha256.slice(0, 12)}${p.maker_dump ? `, with the maker's dump ${p.maker_dump.sha256.slice(0, 12)}` : ', without a maker\'s dump (this device gave none)'}.`);
      await drawPresets();
    }));
    refreshNumbers();   // a setting that changed is named against the held ones by the reader
    const capList = Object.entries(caps).map(([k, v]) => [h('dt', { class: 'mono' }, k), h('dd', { 'data-cap': k }, Array.isArray(v) ? v.join(', ') || 'none' : String(v), ' ', originOf(origins[k]))]);
    put(controls, h('h4', null, 'Streams'), streamControls, h('h4', null, 'Settings'),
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
    say(`Applied ${Object.entries(values).map(([k, v]) => `${k} = ${v}`).join(', ')}.`);
    const seq = ++drawSeq;
    const [streams, caps, origins, dump] = await Promise.all([rpc('streams.list'), rpc('device.capabilities'), originsOf(), dumpOf()]);
    if (mayDraw(seq)) drawControls(r.settings, streams, caps, origins, dump);
  }

  async function drawPresets() {
    const r = await api('presets?sensor=' + encodeURIComponent(unit.sensor));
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

  // ---- Record, Snapshot, the unit's runs and older recordings: the reader writes a run, this page names the unit and shows what the Workshop says
  const rate = h('select', { class: 'ui-input', id: 'rec-rate', 'aria-label': 'Frames recorded a second' },
    [['5', '5 a second (default)'], ['10', '10 a second'], ['2', '2 a second'], ['1', '1 a second'], ['0', 'every frame']].map(([v, t]) => h('option', { value: v }, t)));
  const startBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'rec-start' }, 'Record');
  const stopBtn = h('button', { class: 'ui-btn', type: 'button', id: 'rec-stop', disabled: true }, 'Stop');
  const snapBtn = h('button', { class: 'ui-btn', type: 'button', id: 'snapshot' }, 'Snapshot');
  const recStatus = h('p', { class: 'muted', id: 'rec-status', role: 'status' }, 'Not recording.');
  const mb = (n) => (n === null || n === undefined ? '-' : `${(n / 1e6).toFixed(1)} MB`);
  const frames = (f) => Object.entries(f || {}).map(([k, v]) => `${k} ${v}`).join(', ') || 'no frames yet';
  put(recordBox, h('div', { class: 'toolbar' }, h('label', { for: 'rec-rate' }, 'Frames recorded', rate), startBtn, stopBtn, snapBtn), recStatus);
  let polling = null, replayer = null;

  const sayRec = (msg, bad = false) => { recStatus.textContent = msg; recStatus.classList.toggle('error', bad); };
  const recording = (s) => {
    startBtn.disabled = s.recording; snapBtn.disabled = false; stopBtn.disabled = !s.recording;
    rate.disabled = s.recording;
  };
  const describe = (s) => s.recording
    ? `Recording ${s.run || s.name}: ${s.elapsed_s.toFixed(1)} s of at most ${s.cap_s} s, ${s.decimate_hz ? `${s.decimate_hz} a second` : 'every frame'}; ${frames(s.frames)}${s.dropped_frames ? `; ${s.dropped_frames} dropped (the disk is slow)` : ''}; ${mb(s.bytes)} so far.`
    : s.compacting ? 'Stopped: the run is being compressed; it is listed when it is done.'
      : s.last ? `${s.last.run || s.last.name}: ${s.last.why} (${s.last.reason}) after ${s.last.duration_s.toFixed(1)} s; ${frames(s.last.frames)}; ${mb(s.last.bytes)}${s.last.error ? `; ${s.last.error}` : ''}.`
        : 'Not recording. A recording is a run: it is written to the data folder and listed below.';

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
    if (!streams.length) throw new Error('no stream is running: switch one on under Controls first');
    recording(await rpc('record.start', { streams, decimate_hz: Number(rate.value), ...runParams() }));
    await pollRecording();
  }));
  stopBtn.addEventListener('click', guardedRec(async () => { await rpc('record.stop'); await pollRecording(); }));
  snapBtn.addEventListener('click', guardedRec(async () => {
    const streams = (await rpc('streams.list')).active;
    if (!streams.length) throw new Error('no stream is running: switch one on under Controls first');
    const s = await rpc('snapshot', { streams, ...runParams() });
    sayRec(`Snapshot ${s.run}: ${s.streams.join(', ')}, ${mb(s.bytes)}.`);
    await drawRuns(s.run);
  }));
  function guardedRec(fn) { return async () => { try { await fn(); } catch (e) { sayRec(e.message, true); await drawRuns().catch(() => {}); } }; }

  // the unit's runs, as the Workshop reads them from the Observatory: explore runs, then the snapshots (a snapshot is a run of its own role). The Observatory
  // looks at its data folder every two seconds, so a run this page has just made may not be listed yet (`expect`, its key), and one it still calls live has not
  // yet been seen compacted: either is asked again in a moment, a few times
  let runsTimer = null;
  async function drawRuns(expect = null, tries = 8) {
    clearTimeout(runsTimer);
    const base = `units/${encodeURIComponent(unit.label)}/runs`;
    let explore, snaps;
    try { [explore, snaps] = await Promise.all([api(base), api(`${base}?role=snapshot`)]); } catch (e) { return put(recordingsBox, h('p', { class: 'error', id: 'recordings-why' }, e.message)); }
    if (explore.why) return put(recordingsBox, h('p', { class: 'muted', id: 'recordings-why' }, explore.why));
    const section = (title, id, answer) => [h('h4', null, title), answer.runs.length ? table(['Run', 'Status', 'Started', 'Length', ''], answer.runs.map((x) => [
      h('span', { class: 'mono', 'data-run': x.key }, x.key), x.status || '', x.started_at_ns ? new Date(x.started_at_ns / 1e6).toISOString().slice(0, 19).replace('T', ' ') + ' UTC' : '',
      x.length_s === undefined || x.length_s === null ? '' : `${Number(x.length_s).toFixed(1)} s`,
      x.href ? h('span', null, h('a', { class: 'ui-btn', href: runHref(x), target: '_blank', rel: 'noopener', 'data-open': x.key }, 'Open in the Observatory'),
        underMount(x) ? '' : [' ', h('small', { class: 'muted', 'data-open-note': x.key }, "opens on the lab's machine")]) : ''])) : h('p', { class: 'muted', id }, `No ${title.toLowerCase()} of ${unit.label} yet.`)];
    const listed = [...explore.runs, ...snaps.runs];
    if (tries > 0 && (listed.some((x) => x.status === 'live') || (expect && !listed.some((x) => x.key === expect)))) runsTimer = setTimeout(() => drawRuns(expect, tries - 1).catch(() => {}), 1500);
    put(recordingsBox, h('p', { class: 'muted' }, `Read from the Observatory at ${explore.observatory}; each run opens there.`), ...section('Recordings', 'no-recordings', explore), ...section('Snapshots', 'no-snapshots', snaps));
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
    const away = ownMachine(reader.recordings);
    if (away) { put(replayBox, needsReaderMachine('replay of a recording', away)); return; }
    const close = h('button', { class: 'ui-btn', type: 'button', id: 'replay-close' }, 'Close replay');
    const box = h('div', { id: 'replay-viewer' });
    put(replayBox, h('h3', null, `Replay ${name}`), box, close);
    close.addEventListener('click', () => { replayer.destroy(); replayer = window.replay = null; put(replayBox); });
    replayer = window.replay = mount(box, { source: recorded(`${reader.recordings}${encodeURIComponent(name)}`) });
    box.scrollIntoView({ block: 'nearest' });
  }

  try { vocabulary = await rpc('vocabulary.terms'); } catch (e) { /* a reader without the method: the controls say the meaning is not given */ }
  try { await refresh(); await drawPresets(); } catch (e) { say(e.message, true); }
  setTimeout(pollFault, 2000);
  await pollRecording();
}
load();
