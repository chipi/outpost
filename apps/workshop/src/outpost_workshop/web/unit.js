// A unit's page: its record (`GET /units/{label}`), and, when a reader has the unit, the live view (libs/web/viewer) and the controls. The
// controls are drawn from what the reader declares (`device.settings`, `streams.list`, `device.capabilities`), never from a maker or a model: a
// bool is a switch, an enum a select, a range a slider with its unit, each with a short line (its sentence and its source) and, on demand, the full
// sentence, what it controls in the vocabulary, its values and its source. Learning the camera (V6) is the reader's numbers, a held depth frame and the
// numbers beside the live ones, and a note; the reader computes every number, this page only subtracts two of them. Whether the unit is stale
// (its firmware or calibration differs from its record) is the API's answer; it never blocks the view. Record and Snapshot are the reader's
// (it writes the file, in its recordings folder); this page asks and shows what the reader says, and a replay is the viewer's file source
// reading the recording from the reader's own recordings address (the Workshop gives the address and forwards nothing). The page writes nothing.
import { api, badge, fail, h, link, post, sensorHref, shell, table, put } from './common.js';
import { mount, live as liveSource, recorded } from '../lib/viewer/viewer.js';

const main = shell('Inventory');
const label = decodeURIComponent(location.pathname.split('/').pop());
// A number the reader measures, and which way is better. `better` is +1 when a higher number is better, -1 when a lower one is, 0 when neither is (a
// wall's distance is not good or bad). `tol` is the change that is too small to call: a reading moves a little by itself, and a colour for that would be noise.
const NUMBERS = [
  { key: 'rate', label: 'Rate', unit: 'Hz', digits: 1, better: +1, tol: 1, get: (d) => d.rate_hz },                        // more frames a second
  { key: 'drops', label: 'Drops, total', unit: 'frames', digits: 0, better: -1, tol: 0, get: (d) => d.drops },             // fewer lost frames
  { key: 'fill', label: 'Fill, whole frame', unit: '%', digits: 1, better: +1, tol: 0.5, get: (d) => pct(d.fill) },       // more of the frame has a reading
  { key: 'valid', label: 'Valid share in the region', unit: '%', digits: 1, better: +1, tol: 0.5, region: true, get: (r) => pct(r.fill) },
  { key: 'mean', label: 'Depth in the region, mean', unit: 'mm', digits: 1, better: 0, tol: 0, region: true, get: (r) => r.mean_mm },
  { key: 'spread', label: 'Spread in the region', unit: 'mm', digits: 2, better: -1, tol: 0.1, region: true, get: (r) => r.std_mm },  // less noise
];
const pct = (v) => (v === null || v === undefined ? null : v * 100);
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

function staleTable(stale) {
  return h('details', { id: 'stale-checks' }, h('summary', null, 'What was checked against the unit record'),
    table(['Check', 'Record', 'Device', 'State'], stale.checks.map((c) => [c.name, h('span', { class: 'mono' }, text(c.recorded)), h('span', { class: 'mono' }, text(c.device)), c.state])));
}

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
  const replayBox = h('div', { id: 'replay' });
  const faultNote = h('p', { class: 'error', id: 'reader-fault', role: 'alert', hidden: true });
  // the order of the work: look, change a setting, see what moved, keep it (record), and the saved presets; the unit's own record, its history and its calibration follow the card
  card.append(h('p', { class: 'muted' }, `Reader ${reader.name}: ${dev.maker} ${dev.model}, serial ${dev.serial}.`), faultNote, viewerBox,
    h('h3', null, 'Controls'), controls, status, h('h3', null, 'Learning the camera'), learnBox,
    h('h3', null, 'Record'), recordBox, h('h3', null, 'Recordings'), recordingsBox, replayBox, h('h3', null, 'Presets'), presets);
  if (!reader.ws) viewerBox.append(h('p', { class: 'muted' }, 'This reader has no browser address (`ws` in the installation file), so nothing is drawn.'));
  else window.viewer = mount(viewerBox, { source: liveSource(reader.ws), controls: { url: reader.rpc } });
  const viewer = window.viewer || null;
  let vocabulary = {};   // term -> [definition] from the reader's vocabulary.terms; empty when the reader cannot say
  let currentSettings = [];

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

  async function refresh() {
    const [settings, streams, caps] = await Promise.all([rpc('device.settings'), rpc('streams.list'), rpc('device.capabilities')]);
    drawControls(settings, streams, caps);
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

  function drawControls(settings, streams, caps) {
    paintFault(streams.fault);
    const focused = document.activeElement && document.activeElement.id;
    const running = new Set(streams.active);
    const streamControls = streams.offered.map((m) => {
      const id = 'stream-' + m.name;
      const box = h('input', { type: 'checkbox', role: 'switch', id });
      box.checked = running.has(m.name);
      box.addEventListener('change', guarded(async () => {
        const wanted = streams.offered.map((o) => o.name).filter((n) => (n === m.name ? box.checked : document.getElementById('stream-' + n).checked));
        await (wanted.length ? rpc('streams.start', { names: wanted }) : rpc('streams.stop'));
        say(`Streams running: ${wanted.join(', ') || 'none'}.`);
        await refresh();
      }));
      const refused = streams.refused && streams.refused[m.name];   // the reader's reason when it will not publish a stream (a model it cannot name by its checksum)
      return h('div', { class: 'control', 'data-stream': m.name }, h('label', { for: id }, h('span', { class: 'mono' }, m.name)), box,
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
      const p = await post('presets', { sensor: unit.sensor, settings: Object.fromEntries(now.map((s) => [s.name, s.value])), ...(presetNote.value.trim() ? { note: presetNote.value.trim() } : {}) });
      say(`Saved preset ${p.sha256.slice(0, 12)}.`);
      await drawPresets();
    }));
    currentSettings = settings;
    paintHeldSettings();
    const capList = Object.entries(caps).map(([k, v]) => [h('dt', { class: 'mono' }, k), h('dd', null, Array.isArray(v) ? v.join(', ') || 'none' : String(v))]);
    put(controls, h('h4', null, 'Streams'), streamControls, h('h4', null, 'Settings'),
      others.length ? others.map(setting) : h('p', { class: 'muted', id: 'no-settings' }, 'This device declares no settings.'),
      inference ? detection(caps, threshold) : null,
      h('div', { class: 'toolbar' }, presetNote, save, release),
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

  async function apply(values) {
    const r = await rpc('settings.apply', { settings: values });
    say(`Applied ${Object.entries(values).map(([k, v]) => `${k} = ${v}`).join(', ')}.`);
    const [streams, caps] = await Promise.all([rpc('streams.list'), rpc('device.capabilities')]);
    drawControls(r.settings, streams, caps);
  }

  async function drawPresets() {
    const r = await api('presets?sensor=' + encodeURIComponent(unit.sensor));
    put(presets, r.presets.length ? r.presets.map((p) => {
      const go = h('button', { class: 'ui-btn', type: 'button' }, 'Apply');
      go.addEventListener('click', guarded(() => apply(p.settings)));
      return h('div', { class: 'control', 'data-preset': p.sha256 }, h('span', { class: 'mono' }, p.sha256.slice(0, 12)), go,
        h('span', { class: 'why' }, Object.entries(p.settings).map(([k, v]) => `${k} = ${v}`).join(', '), p.note ? ` (${p.note})` : ''));
    }) : h('p', { class: 'muted', id: 'no-presets' }, 'No presets saved for this model yet.'),
    r.problems.length ? h('p', { class: 'error' }, r.problems.map((x) => `${x.file}: ${x.reason}`).join('; ')) : null);
  }

  // ---- Learning the camera: the reader's numbers, a held frame, the difference, a note. Nothing here is written; it is gone when the page closes.
  const note = h('input', { class: 'ui-input', id: 'note', placeholder: 'note (optional)', 'aria-label': 'Note', maxlength: '500' });
  const holdBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'hold' }, 'Hold');
  const learnStatus = h('p', { class: 'muted', id: 'learn-status', role: 'status' });
  const heldInfo = h('p', { class: 'muted', id: 'held-info' });
  const heldSettingsEl = h('p', { class: 'muted', id: 'held-settings' });
  const heldNote = h('p', { id: 'held-note' });
  const numberRows = new Map();
  const numbersTable = h('table', { class: 'list', id: 'numbers' },
    h('thead', null, h('tr', null, ['Number', 'Live', 'Held', 'Difference', 'Verdict'].map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', null, NUMBERS.map((n) => {
      const c = Object.fromEntries(['live', 'held', 'diff', 'verdict'].map((k) => [k, h('td', { 'data-label': { live: 'Live', held: 'Held', diff: 'Difference', verdict: 'Verdict' }[k], 'data-k': k })]));
      numberRows.set(n.key, c);
      return h('tr', { 'data-key': n.key }, h('td', { 'data-label': 'Number' }, n.label), c.live, c.held, c.diff, c.verdict);
    })));
  let heldReading = null, heldSettings = null;

  // what the reader measured now: the depth stream's numbers and this connection's region (the viewer asks the reader for it), or null before any arrived
  function reading() {
    const st = viewer && viewer.stats;
    const name = st && Object.keys(st.streams).find((k) => st.streams[k].fill !== undefined);
    if (!name) return null;
    const r = viewer.region;
    return { depth: st.streams[name], region: r && r.stream === name ? r : null };
  }
  const valueOf = (n, rd) => { const src = n.region ? rd && rd.region : rd && rd.depth; const v = src ? n.get(src) : null; return v === undefined ? null : v; };
  const fmt = (n, v) => (v === null ? '-' : `${v.toFixed(n.digits)} ${n.unit}`);
  const sameRegion = (a, b) => a && b && a.x0 === b.x0 && a.y0 === b.y0 && a.x1 === b.x1 && a.y1 === b.y1;

  // the difference of two readings and, with the number's direction, whether it is better or worse: [status, word, text]
  function verdict(n, was, now, a, b) {
    if (was === null || now === null) return ['unknown', 'not comparable', '-'];
    if (n.region && !sameRegion(a.region, b.region)) return ['unknown', 'different region', '-'];
    const d = now - was;
    const shown = `${d > 0 ? '+' : ''}${d.toFixed(n.digits)} ${n.unit}`;
    if (Math.abs(d) <= n.tol) return ['neutral', 'unchanged', shown];
    if (n.better === 0) return ['info', 'changed', shown];
    return n.better * d > 0 ? ['ok', 'better', shown] : ['warn', 'worse', shown];
  }

  function paintNumbers() {
    const now = reading();
    for (const n of NUMBERS) {
      const c = numberRows.get(n.key), v = valueOf(n, now);
      c.live.textContent = fmt(n, v);
      if (!heldReading) { c.held.textContent = c.diff.textContent = '-'; put(c.verdict); c.verdict.parentElement.removeAttribute('data-verdict'); continue; }
      const was = valueOf(n, heldReading), [status, word, diff] = verdict(n, was, v, heldReading, now);
      c.held.textContent = fmt(n, was);
      c.diff.textContent = diff;
      put(c.verdict, badge(status, word));
      c.verdict.parentElement.dataset.verdict = word;
    }
    const r = now && now.region;
    learnStatus.textContent = !viewer ? 'This reader has no browser address, so there are no numbers.'
      : !now ? 'Waiting for the reader\'s numbers (a depth stream must be running).'
        : r ? `Region ${r.x0},${r.y0} to ${r.x1},${r.y1}.` : 'No region: drag on the depth image or type its corners under it, then Set region. Without one the table has the whole-frame numbers only.';
  }

  function paintHeldSettings() {
    if (!heldSettings) { put(heldSettingsEl); return; }
    const was = Object.entries(heldSettings).map(([k, v]) => `${k} = ${v}`).join(', ');
    const changed = currentSettings.filter((s) => heldSettings[s.name] !== undefined && heldSettings[s.name] !== s.value).map((s) => `${s.name}: ${heldSettings[s.name]} to ${s.value}`);
    put(heldSettingsEl, `Held with ${was || 'no settings'}. `, changed.length ? `Changed since: ${changed.join('; ')}.` : 'No setting has changed since.');
  }

  holdBtn.addEventListener('click', () => {
    if (heldReading) {
      viewer.release();
      heldReading = heldSettings = null;
      holdBtn.textContent = 'Hold';
      put(heldInfo); paintHeldSettings(); paintNumbers();
      return;
    }
    const rd = reading(), f = viewer && rd && viewer.hold();
    if (!f) { learnStatus.textContent = 'Nothing to hold yet: a depth frame and the reader\'s numbers must have arrived.'; return; }
    heldReading = rd;
    heldSettings = Object.fromEntries(currentSettings.map((s) => [s.name, s.value]));
    holdBtn.textContent = 'Release hold';
    put(heldInfo, `Held ${new Date().toLocaleTimeString()}: the depth frame (${f.width} x ${f.height}) beside the live one, and the numbers above. Held in this page only; nothing is written.`);
    paintHeldSettings(); paintNumbers();
  });
  const paintNote = () => put(heldNote, note.value.trim() ? `Note: ${note.value.trim()}` : null);
  note.addEventListener('input', paintNote);
  put(learnBox,
    h('p', { class: 'muted' }, 'The reader measures these at the camera; this page only shows them and subtracts two. Hold keeps the depth frame and the numbers now; change a setting, and the table shows what moved and whether it is better or worse.'),
    numbersTable, learnStatus,
    h('div', { class: 'toolbar' }, holdBtn, h('label', { for: 'note', class: 'grow' }, 'Note', note)),
    h('p', { class: 'muted', id: 'note-help' }, 'A note is attached to the next recording you start. Without a recording it is kept with the held comparison in this page only, and is gone when you close the page.'),
    heldInfo, heldSettingsEl, heldNote);
  if (viewer) viewer.onStats(paintNumbers); else holdBtn.disabled = true;
  paintNumbers();

  // ---- Record, Snapshot, the recordings and a replay: the reader writes; this page asks and shows what the reader says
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
    ? `Recording ${s.name}: ${s.elapsed_s.toFixed(1)} s of at most ${s.cap_s} s, ${s.decimate_hz ? `${s.decimate_hz} a second` : 'every frame'}; ${frames(s.frames)}${s.dropped_frames ? `; ${s.dropped_frames} dropped (the disk is slow)` : ''}; ${mb(s.bytes)} so far.`
    : s.last ? `${s.last.name}: ${s.last.why} (${s.last.reason}) after ${s.last.duration_s.toFixed(1)} s; ${frames(s.last.frames)}; ${mb(s.last.bytes)}${s.last.error ? `; ${s.last.error}` : ''}.`
      : `Not recording. Recordings go to ${s.folder}${s.folder_set ? ' (set with --recordings)' : ''}${s.folder_exists ? '' : ' (not there yet)'}.`;

  async function pollRecording() {
    clearTimeout(polling);
    try {
      const s = await rpc('record.status');
      recording(s);
      sayRec(describe(s), !s.recording && !!s.last && s.last.reason !== 'stopped' && s.last.reason !== 'cap');
      if (s.recording) polling = setTimeout(pollRecording, 500);
      else await drawRecordings();
    } catch (e) { sayRec(e.message, true); }
  }

  startBtn.addEventListener('click', guardedRec(async () => {
    const streams = (await rpc('streams.list')).active;
    if (!streams.length) throw new Error('no stream is running: switch one on under Controls first');
    const params = { streams, decimate_hz: Number(rate.value), ...(note.value.trim() ? { note: note.value.trim() } : {}) };   // the note of Learning the camera
    recording(await rpc('record.start', params));
    await pollRecording();
  }));
  stopBtn.addEventListener('click', guardedRec(async () => { await rpc('record.stop'); await pollRecording(); }));
  snapBtn.addEventListener('click', guardedRec(async () => {
    const streams = (await rpc('streams.list')).active;
    if (!streams.length) throw new Error('no stream is running: switch one on under Controls first');
    const s = await rpc('snapshot', { streams });
    sayRec(`Snapshot ${s.name}: ${s.streams.join(', ')}, ${mb(s.bytes)}.`);
    await drawRecordings();
  }));
  function guardedRec(fn) { return async () => { try { await fn(); } catch (e) { sayRec(e.message, true); await drawRecordings().catch(() => {}); } }; }

  async function drawRecordings() {
    let r;
    try { r = await rpc('record.list'); } catch (e) { return put(recordingsBox, h('p', { class: 'error', id: 'recordings-why' }, e.message)); }
    const folderWarning = reader.recordings_folder && reader.recordings_folder.warning ? h('p', { class: 'error', id: 'recordings-folder-warning' }, reader.recordings_folder.warning) : null;
    if (!r.recordings.length) return put(recordingsBox, folderWarning, h('p', { class: 'muted', id: 'no-recordings' }, `No recordings in ${r.folder}.`));
    put(recordingsBox, folderWarning, h('p', { class: 'muted' }, `In ${r.folder}, on the reader's machine.`), table(['Name', 'Kind', 'Created', 'Length', 'Streams', 'Size', 'Note', ''],
      r.recordings.map((x) => {
        const go = h('button', { class: 'ui-btn', type: 'button', 'data-replay': x.name }, 'Replay');
        go.addEventListener('click', () => replay(x.name));
        return [h('span', { class: 'mono', 'data-recording': x.name }, x.name), x.kind || '', x.created || '', x.duration_s === undefined ? '' : `${x.duration_s.toFixed(1)} s`,
          (x.streams || []).join(', '), mb(x.bytes), x.error ? h('span', { class: 'error' }, x.error) : x.recording ? 'recording now' : x.note || '', x.error || x.recording ? '' : go];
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

  try { vocabulary = await rpc('vocabulary.terms'); } catch (e) { /* a reader without the method: the controls say the meaning is not given */ }
  try { await refresh(); await drawPresets(); } catch (e) { say(e.message, true); }
  setTimeout(pollFault, 2000);
  await pollRecording();
}
load();
