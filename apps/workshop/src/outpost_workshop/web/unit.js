// A unit's page: its record (`GET /units/{label}`), and, when a reader has the unit, the live view (libs/web/viewer) and the controls. The
// controls are drawn from what the reader declares (`device.settings`, `streams.list`, `device.capabilities`), never from a maker or a model: a
// bool is a switch, an enum a select, a range a slider with its unit, each with its sentence and its source. Whether the unit is stale
// (its firmware or calibration differs from its record) is the API's answer; it never blocks the view. Record and Snapshot are the reader's
// (it writes the file, in its recordings folder); this page asks and shows what the reader says, and a replay is the viewer's file source
// reading the reader's recording through the Workshop by byte ranges. The page writes nothing.
import { api, badge, fail, h, link, post, sensorHref, shell, table, put } from './common.js';
import { mount, live as liveSource, recorded } from '/lib/viewer/viewer.js';

const main = shell('Inventory');
const label = decodeURIComponent(location.pathname.split('/').pop());
const text = (v) => (v === null || v === undefined ? 'not recorded' : typeof v === 'string' ? v : JSON.stringify(v));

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
    const [r, lv] = await Promise.all([api('/units/' + encodeURIComponent(label)), api('/units/' + encodeURIComponent(label) + '/live')]);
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
      h('section', { class: 'card', id: 'record' }, h('h2', null, 'Record'), h('dl', { class: 'facts' },
        fact('Sensor', u.sensor_name ? link(u.sensor_name, sensorHref(u.sensor)) : text(u.sensor)), fact('Maker', text(u.maker)), fact('Kind', u.kinds.join(', ') || 'none'),
        fact('Where', u.where), fact('Since', text(u.since)), fact('Serial', text(u.serial)), fact('Firmware', text(u.firmware)),
        fact('Hardware revision', text(rec.hardware_revision)), fact('Acquired', text(rec.acquired)), fact('Notes', text(rec.notes)))),
      h('section', { class: 'card' }, h('h2', null, 'History'), r.history.length
        ? table(['At', 'Where', 'By'], r.history.map((x) => [x.at, x.where, x.by])) : h('p', { class: 'muted' }, 'No history recorded.')),
      h('section', { class: 'card' }, h('h2', null, 'Calibration'),
        r.calibration.length ? table(['Name', 'Value', 'Evidence'], r.calibration.map((c) => [h('span', { class: 'mono' }, c.name), text(c.value), `${c.evidence} sessions`])) : h('p', { class: 'muted' }, 'None recorded.'),
        rec.factory_calibration ? h('p', { class: 'muted' }, `Factory calibration: ${rec.factory_calibration.file}, sha256 ${rec.factory_calibration.sha256 || `not recorded (${rec.factory_calibration.sha256_reason})`}, read ${rec.factory_calibration.read_at}`) : null));
    if (lv.stale) liveCard.append(staleTable(lv.stale));
    if (!lv.reader) return liveCard.append(h('p', { class: 'muted', id: 'live-why' }, lv.why));
    await liveView(liveCard, lv.reader, u);
  } catch (e) { fail(main, e); }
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
  const recordBox = h('div', { id: 'record-controls', class: 'controls' });
  const recordingsBox = h('div', { id: 'recordings' });
  const replayBox = h('div', { id: 'replay' });
  card.append(h('p', { class: 'muted' }, `Reader ${reader.name}: ${dev.maker} ${dev.model}, serial ${dev.serial}.`), viewerBox,
    h('h3', null, 'Controls'), controls, status, h('h3', null, 'Presets'), presets,
    h('h3', null, 'Record'), recordBox, h('h3', null, 'Recordings'), recordingsBox, replayBox);
  if (!reader.ws) viewerBox.append(h('p', { class: 'muted' }, 'This reader has no browser address (--reader NAME=HOST:PORT/WSPORT), so nothing is drawn.'));
  else window.viewer = mount(viewerBox, { source: liveSource(reader.ws), controls: { url: reader.rpc } });

  const say = (msg, bad = false) => { status.textContent = msg; status.classList.toggle('error', bad); };
  const guarded = (fn) => async (...args) => { try { await fn(...args); } catch (e) { say(e.message, true); try { await refresh(); } catch (e2) { /* the reader is gone: the message above says so */ } } };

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
      h('span', { class: 'why' }, s.what, ' ', link('source', s.source, true), s.term ? ` (${s.term})` : ''));
  }

  function drawControls(settings, streams, caps) {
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
      return h('div', { class: 'control', 'data-stream': m.name }, h('label', { for: id }, h('span', { class: 'mono' }, m.name)), box,
        h('span', { class: 'why' }, `${m.kind}, ${m.width} x ${m.height}, ${m.fps} fps, ${m.encoding}`));
    });
    const release = h('button', { class: 'ui-btn', type: 'button', id: 'release' }, 'Release and revert settings');
    release.addEventListener('click', guarded(async () => { await rpc('controller.release'); say('Released: the reader put back the settings it had.'); await refresh(); }));
    const save = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'save-preset' }, 'Save as preset');
    const note = h('input', { class: 'ui-input', id: 'preset-note', placeholder: 'note (optional)', 'aria-label': 'Preset note', maxlength: '200' });
    save.addEventListener('click', guarded(async () => {
      if (!settings.length) throw new Error('this device declares no settings to save');
      const p = await post('/presets', { sensor: unit.sensor, settings: Object.fromEntries(settings.map((s) => [s.name, s.value])), ...(note.value.trim() ? { note: note.value.trim() } : {}) });
      say(`Saved preset ${p.sha256.slice(0, 12)}.`);
      await drawPresets();
    }));
    const capList = Object.entries(caps).map(([k, v]) => [h('dt', { class: 'mono' }, k), h('dd', null, Array.isArray(v) ? v.join(', ') || 'none' : String(v))]);
    put(controls, h('h4', null, 'Streams'), streamControls, h('h4', null, 'Settings'),
      settings.length ? settings.map(setting) : h('p', { class: 'muted', id: 'no-settings' }, 'This device declares no settings.'),
      h('div', { class: 'toolbar' }, note, save, release),
      h('details', { id: 'capabilities' }, h('summary', null, `What the device says it is and can do (${capList.length} terms)`), h('dl', { class: 'facts' }, capList)));
    if (focused) { const again = document.getElementById(focused); if (again) again.focus(); }  // a redraw keeps the keyboard where it was
  }

  async function apply(values) {
    const r = await rpc('settings.apply', { settings: values });
    say(`Applied ${Object.entries(values).map(([k, v]) => `${k} = ${v}`).join(', ')}.`);
    const [streams, caps] = await Promise.all([rpc('streams.list'), rpc('device.capabilities')]);
    drawControls(r.settings, streams, caps);
  }

  async function drawPresets() {
    const r = await api('/presets?sensor=' + encodeURIComponent(unit.sensor));
    put(presets, r.presets.length ? r.presets.map((p) => {
      const go = h('button', { class: 'ui-btn', type: 'button' }, 'Apply');
      go.addEventListener('click', guarded(() => apply(p.settings)));
      return h('div', { class: 'control', 'data-preset': p.sha256 }, h('span', { class: 'mono' }, p.sha256.slice(0, 12)), go,
        h('span', { class: 'why' }, Object.entries(p.settings).map(([k, v]) => `${k} = ${v}`).join(', '), p.note ? ` (${p.note})` : ''));
    }) : h('p', { class: 'muted', id: 'no-presets' }, 'No presets saved for this model yet.'),
    r.problems.length ? h('p', { class: 'error' }, r.problems.map((x) => `${x.file}: ${x.reason}`).join('; ')) : null);
  }

  // ---- Record, Snapshot, the recordings and a replay: the reader writes; this page asks and shows what the reader says
  const rate = h('select', { class: 'ui-input', id: 'rec-rate', 'aria-label': 'Frames recorded a second' },
    [['5', '5 a second (default)'], ['10', '10 a second'], ['2', '2 a second'], ['1', '1 a second'], ['0', 'every frame']].map(([v, t]) => h('option', { value: v }, t)));
  const recNote = h('input', { class: 'ui-input', id: 'rec-note', placeholder: 'note (optional)', 'aria-label': 'Recording note', maxlength: '500' });
  const startBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'rec-start' }, 'Record');
  const stopBtn = h('button', { class: 'ui-btn', type: 'button', id: 'rec-stop', disabled: true }, 'Stop');
  const snapBtn = h('button', { class: 'ui-btn', type: 'button', id: 'snapshot' }, 'Snapshot');
  const recStatus = h('p', { class: 'muted', id: 'rec-status', role: 'status' }, 'Not recording.');
  const mb = (n) => (n === null || n === undefined ? '-' : `${(n / 1e6).toFixed(1)} MB`);
  const frames = (f) => Object.entries(f || {}).map(([k, v]) => `${k} ${v}`).join(', ') || 'no frames yet';
  put(recordBox, h('div', { class: 'toolbar' }, h('label', { for: 'rec-rate' }, 'Frames recorded', rate), recNote, startBtn, stopBtn, snapBtn), recStatus);
  let polling = null, replayer = null;

  const sayRec = (msg, bad = false) => { recStatus.textContent = msg; recStatus.classList.toggle('error', bad); };
  const recording = (s) => {
    startBtn.disabled = s.recording; snapBtn.disabled = false; stopBtn.disabled = !s.recording;
    rate.disabled = recNote.disabled = s.recording;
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
    const params = { streams, decimate_hz: Number(rate.value), ...(recNote.value.trim() ? { note: recNote.value.trim() } : {}) };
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
    if (!r.recordings.length) return put(recordingsBox, h('p', { class: 'muted', id: 'no-recordings' }, `No recordings in ${r.folder}.`));
    put(recordingsBox, h('p', { class: 'muted' }, `In ${r.folder}, on the reader's machine.`), table(['Name', 'Kind', 'Created', 'Length', 'Streams', 'Size', 'Note', ''],
      r.recordings.map((x) => {
        const go = h('button', { class: 'ui-btn', type: 'button', 'data-replay': x.name }, 'Replay');
        go.addEventListener('click', () => replay(x.name));
        return [h('span', { class: 'mono', 'data-recording': x.name }, x.name), x.kind || '', x.created || '', x.duration_s === undefined ? '' : `${x.duration_s.toFixed(1)} s`,
          (x.streams || []).join(', '), mb(x.bytes), x.error ? h('span', { class: 'error' }, x.error) : x.recording ? 'recording now' : x.note || '', x.error || x.recording ? '' : go];
      })));
  }

  function replay(name) {
    if (replayer) replayer.destroy();
    const close = h('button', { class: 'ui-btn', type: 'button', id: 'replay-close' }, 'Close replay');
    const box = h('div', { id: 'replay-viewer' });
    put(replayBox, h('h3', null, `Replay ${name}`), box, close);
    close.addEventListener('click', () => { replayer.destroy(); replayer = window.replay = null; put(replayBox); });
    replayer = window.replay = mount(box, { source: recorded(`${reader.recordings}/${encodeURIComponent(name)}`) });
    box.scrollIntoView({ block: 'nearest' });
  }

  try { await refresh(); await drawPresets(); } catch (e) { say(e.message, true); }
  await pollRecording();
}
load();
