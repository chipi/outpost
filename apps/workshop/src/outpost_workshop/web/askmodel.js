// "Ask a model" (RFC-0055, W1a: Compare): an optional drawer on a camera unit's live view. unit.js loads this file, and its stylesheet, only when the unit's answer carries `model_tools`
// (a Workshop with no gateway settings has neither the field nor these files in any page). This page uploads the colour picture it shows and the camera's boxes over it (a copy, nothing computed);
// the server holds the frame, calls the model, and computes the agreement with the camera's own boxes; this page draws what it is told (ADR-0005): the held picture, the camera's boxes solid, the model's answer dashed, the sentence for a no-answer from its reason, the calls and a
// call's record. The only arithmetic here is placing a box as a share of the picture's own size.
import { api, badge, h, post, put } from './common.js';

const STORE = 'rl.workshop.askModel';
const NOT_YET = ['Find in 3D', 'Label', 'Score'];
const secs = (ms) => `${(ms / 1000).toFixed(1)} s`;
const usd = (v) => (v >= 0.0001 ? `$${v.toFixed(4)}` : `$${v.toPrecision(3)}`);
const px = (n) => String(Math.round(n));
const clock = (ns) => new Date(ns / 1e6).toTimeString().slice(0, 8);
const plain = (e) => String(e && e.message ? e.message : e).replace(/^[a-z_]+: /, '');   // the API's `code: message`, as the message alone
const pct = (v, whole) => `${(100 * v / whole).toFixed(3)}%`;
const unitWord = (kind, n) => (kind === 'vision.detect' ? (n === 1 ? 'box' : 'boxes') : (n === 1 ? 'point' : 'points'));

// the words for each no-answer, one sentence each and a smaller one under it; the tone is the ladder (a warning when nothing is wrong with the model or the frame, an error when something broke)
function noAnswer(r, timeout) {
  const m = r.model || 'the model';
  switch (r.reason) {
    case 'timeout': return ['warn', `${m} did not answer within ${timeout} s.`, 'That says nothing about the frame: the model did not say it is empty.'];
    case 'over_budget': return ['warn', 'The key has used up its budget, so the model did not answer.', 'The cap is set in LiteLLM. Raising it is the operator\'s.'];
    case 'parse_failure': return ['error', `${m} answered, but the answer could not be read as points or boxes.`, 'The model\'s own words are kept in the call record.'];
    case 'refused':
      return ['warn', /people_checked/.test(r.detail) ? 'Not sent: a real frame needs “No people in this frame” ticked first.' : `Not sent: ${r.detail}`, 'Nothing left the lab.'];
    case 'cache_miss': return ['warn', 'There is no earlier answer to read back for this frame, question and model.', 'Ask live to make one.'];
    case 'unavailable': return ['error', `${m} could not be reached, or failed.`, 'Nothing was drawn.'];
    default: return ['error', `${m} gave no answer (${r.reason}).`, 'Nothing was drawn.'];
  }
}

export async function askModel({ unit, tools, main, toolbar, viewer }) {
  await new Promise((done) => {   // the stylesheet is this tool's own: loaded here, so a page without the tool never asks for it
    const link = h('link', { rel: 'stylesheet', href: 'web/askmodel.css' });
    link.addEventListener('load', done);
    link.addEventListener('error', done);
    document.head.append(link);
  });
  const enc = encodeURIComponent(unit.label);
  const S = { open: false, held: null, holding: false, holdError: null, res: null, err: null, busy: false, ticked: false, kind: 'point', model: (tools.models.find((m) => m.default) || tools.models[0]).alias,
    layers: { dev: true, mdl: true }, spend: tools.spend, calls: [], query: '' };

  const button = h('button', { class: 'ui-btn ask-open', type: 'button', id: 'ask-open', 'aria-expanded': 'false', 'aria-controls': 'ask-drawer' }, '◇ Ask a model');
  const drawer = h('aside', { class: 'ask-drawer', id: 'ask-drawer', 'aria-labelledby': 'ask-h', tabindex: '-1', hidden: true });
  const figure = h('div', { id: 'ask-frame' });
  const outcome = h('div', { id: 'ask-outcome' });
  const callsBox = h('div', { id: 'ask-calls', class: 'ask-calls' });
  const rec = h('dialog', { class: 'ask-rec', id: 'ask-rec', 'aria-labelledby': 'ask-rec-h' });

  // ---- the form, made once: a field redrawn under a typing hand would lose its place ----
  const q = h('input', { class: 'ui-input', id: 'ask-q', type: 'text', placeholder: 'the red cube', autocomplete: 'off', 'aria-label': 'What to look for' });
  const chips = h('div', { class: 'ask-chips' }, ['the red cube', 'all objects'].map((t) => h('button', { class: 'ui-btn', type: 'button', 'data-q': t }, t)));
  const kindBox = h('div', { class: 'ask-seg', role: 'radiogroup', 'aria-label': 'Answer as' }, [['point', 'Points'], ['box', 'Boxes']].map(([v, w]) =>
    h('label', null, h('input', { type: 'radio', name: 'ask-kind', value: v, ...(v === S.kind ? { checked: true } : {}) }), w)));
  const model = h('select', { class: 'ui-input', id: 'ask-model', 'aria-label': 'Model' }, tools.models.map((m) => h('option', { value: m.alias }, m.alias)));
  const modelNote = h('span', { class: 'ask-line', id: 'ask-model-note' });
  const spendLine = h('span', { class: 'ask-line', id: 'ask-spend' });
  const tick = h('input', { type: 'checkbox', id: 'ask-people' });
  const tickLabel = h('label', null, tick, 'No people in this frame');
  const confirmText = h('p', null, 'This is a real frame. It goes to a cloud model, on a paid key, and a frame with a person in it must not. Nothing is sent until you confirm. There is no automatic check; you are the check.');
  const confirm = h('div', { class: 'ask-confirm', id: 'ask-confirm' }, tickLabel, confirmText);
  const askBtn = h('button', { class: 'ui-btn ui-btn--primary', type: 'submit', id: 'ask-go' });
  const askWhy = h('span', { class: 'ask-why', id: 'ask-why', role: 'status' });
  const sends = h('p', { class: 'ask-sends', id: 'ask-sends' });
  const form = h('form', { id: 'ask-form', 'aria-label': 'Ask a model' },
    h('div', { class: 'ask-field' }, h('label', { for: 'ask-q' }, 'Ask for'), q, chips,
      h('span', { class: 'ask-line' }, 'Separate several with commas. “all objects” asks for every object and cannot be mixed.')),
    h('div', { class: 'ask-field' }, h('span', { class: 'ask-lab' }, 'Answer as'), kindBox),
    h('div', { class: 'ask-field' }, h('label', { for: 'ask-model' }, 'Model'), model, modelNote, spendLine),
    confirm, h('div', { class: 'ask-row' }, askBtn, askWhy), h('details', null, h('summary', null, 'What is sent'), sends));

  const labels = () => { const t = q.value.trim().toLowerCase(); return t === 'all objects' ? ['*'] : t.split(',').map((s) => s.trim()).filter(Boolean); };
  const segment = () => (S.kind === 'box' ? 'vision.detect' : 'vision.point');
  const sync = () => {
    const ls = labels();
    S.query = q.value;
    const sim = Boolean(S.held && S.held.frame.origin === 'sim');   // a test frame from a fake reader: nothing to confirm
    const ok = S.ticked || sim;
    const why = S.busy ? 'Waiting for the model.' : !S.held ? 'Hold a frame first.' : !ls.length ? 'Write what to look for.' : !ok ? 'Tick “No people in this frame” to send it.'
      : `Sends this one frame to the model. It is given ${tools.timeout_s} s.`;
    askBtn.disabled = !(S.held && ls.length && ok && !S.busy);
    tickLabel.hidden = sim;
    confirmText.textContent = sim ? 'Nothing to confirm: this is a test frame from a fake reader, sent as origin sim. It shows no one.'
      : 'This is a real frame. It goes to a cloud model, on a paid key, and a frame with a person in it must not. Nothing is sent until you confirm. There is no automatic check; you are the check.';
    confirm.toggleAttribute('data-sim', sim);
    askBtn.textContent = `Ask ${S.model}`;
    askWhy.textContent = why;
    confirm.toggleAttribute('data-ok', S.ticked && !sim);
    for (const el of [q, tick, model, ...chips.children, ...kindBox.querySelectorAll('input')]) el.disabled = S.busy;
    const spec = tools.models.find((m) => m.alias === S.model);
    modelNote.textContent = spec ? spec.note : '';
    spendLine.textContent = S.spend ? `Key spend: ${usd(S.spend.key_spend_usd)}${S.spend.key_max_budget_usd ? ` of ${usd(S.spend.key_max_budget_usd)}` : ''} used, as LiteLLM last reported it.` : 'Key spend is shown after the first call.';
    sends.textContent = `${segment()} · labels ${ls.length ? JSON.stringify(ls) : '[…]'} · ${S.model} · frame ${S.held ? S.held.frame.id : 'none held'}, origin ${S.held ? S.held.frame.origin : 'real'}, people_checked ${sim ? 'not needed' : S.ticked}`;
  };
  q.addEventListener('input', sync);
  chips.addEventListener('click', (e) => { const b = e.target.closest('[data-q]'); if (!b) return; q.value = b.dataset.q; if (q.value === 'all objects') { S.kind = 'box'; kindBox.querySelector('[value=box]').checked = true; } sync(); });
  kindBox.addEventListener('change', (e) => { S.kind = e.target.value; sync(); });
  model.addEventListener('change', () => { S.model = model.value; sync(); });
  tick.addEventListener('change', () => { S.ticked = tick.checked; sync(); });
  form.addEventListener('submit', (e) => { e.preventDefault(); if (!askBtn.disabled) ask('live'); });

  // ---- the held frame and its two layers ----
  function drawFrame() {
    if (S.holding) return put(figure, h('p', { class: 'ask-line', role: 'status' }, 'Holding the live frame…'));
    if (!S.held) {
      return put(figure, h('p', { class: 'ask-line error', id: 'ask-hold-error', role: 'alert' }, S.holdError || 'No frame held.'),
        h('button', { class: 'ui-btn', type: 'button', id: 'ask-hold' }, 'Hold a frame'));
    }
    const { frame, camera } = S.held, W = frame.width, H = frame.height;
    const answered = S.res && S.res.status === 'answer';
    const box = (b) => `left:${pct(b.x0, W)};top:${pct(b.y0, H)};width:${pct(b.x1 - b.x0, W)};height:${pct(b.y1 - b.y0, H)}`;
    const flip = (x1) => (x1 > 0.78 * W ? ' ask-r' : '');
    const seen = Array.isArray(camera.boxes);
    const dev = (camera.boxes || []).map((c) => h('div', { class: 'ask-det' + flip(c.box.x1), style: box(c.box), 'data-label': c.label },
      h('span', null, `${c.label} ${c.confidence === null ? '' : c.confidence.toFixed(2)}${c.distance_m === null ? '' : ` · ${c.distance_m.toFixed(2)} m`}`.trim())));
    const mdl = answered ? S.res.items.map((it) => (it.box
      ? h('div', { class: 'ask-mdl-box' + flip(it.box.x1), style: box(it.box), 'data-label': it.label }, h('span', null, it.label))
      : h('div', { class: 'ask-mdl-pt', style: `left:${pct(it.x, W)};top:${pct(it.y, H)}`, 'data-label': it.label }, h('i'), h('span', null, it.label)))) : [];
    const devLayer = h('div', { class: 'ask-layer', id: 'ask-layer-dev', hidden: !S.layers.dev }, dev);
    const mdlLayer = h('div', { class: 'ask-layer', id: 'ask-layer-mdl', hidden: !S.layers.mdl || !answered }, mdl);
    const pill = h('div', { class: 'ask-pill', id: 'ask-pill', hidden: !answered || !S.layers.mdl },
      answered ? `model: ${S.res.model} · ${S.res.segment} · ${S.res.call.mode === 'replay' ? 'replayed' : 'live'}` : '');
    const devBox = h('input', { type: 'checkbox', id: 'ask-t-dev', ...(S.layers.dev ? { checked: true } : {}) });
    const mdlBox = h('input', { type: 'checkbox', id: 'ask-t-mdl', ...(S.layers.mdl ? { checked: true } : {}), ...(answered ? {} : { disabled: true }) });
    devBox.addEventListener('change', () => { S.layers.dev = devBox.checked; devLayer.hidden = !devBox.checked; });
    mdlBox.addEventListener('change', () => { S.layers.mdl = mdlBox.checked; mdlLayer.hidden = !mdlBox.checked; pill.hidden = !mdlBox.checked; });
    const n = answered ? S.res.items.length : 0;
    const hold = h('button', { class: 'ui-btn', type: 'button', id: 'ask-hold' }, 'Hold a new frame');
    put(figure, h('figure', null,
      h('div', { class: 'ask-stage', id: 'ask-stage', role: 'group', 'aria-label': 'The held frame with its layers', style: `aspect-ratio:${W} / ${H}` },
        h('img', { src: S.image, alt: `The held colour frame of ${unit.label}`, width: W, height: H }), devLayer, mdlLayer, pill),
      h('div', { class: 'ask-legend' },
        camera.detector ? h('label', null, devBox, h('span', { class: 'ask-sw ask-sw-dev' }), seen ? `Camera: its own detector · ${camera.boxes.length} ${camera.boxes.length === 1 ? 'box' : 'boxes'}` : 'Camera: its boxes were not seen for this frame') : null,
        h('label', null, mdlBox, h('span', { class: 'ask-sw ask-sw-mdl' }), answered ? `model: ${S.res.model} · ${n} ${unitWord(S.res.segment, n)}` : 'model: no answer yet')),
      h('p', { class: 'ask-line', id: 'ask-frame-line' }, 'Held copy of the live view: frame ', h('span', { class: 'mono' }, frame.id), ` · ${W} x ${H} · origin `, h('span', { class: 'mono' }, frame.origin),
        ` · held at ${clock(frame.held_at_ns)}. The live view keeps moving; this copy does not. `, hold)));
  }

  // ---- the outcome ----
  let timer = null;
  function drawOutcome() {
    clearInterval(timer);
    const r = S.res;
    if (S.busy) {
      const elapsed = h('span', { id: 'ask-elapsed' }, '0.0 s'), t0 = Date.now();
      timer = setInterval(() => { elapsed.textContent = `${((Date.now() - t0) / 1000).toFixed(1)} s`; }, 100);
      return put(outcome, h('div', { class: 'ask-outcome', role: 'status', 'aria-live': 'polite' },
        h('div', { class: 'ask-head' }, badge('live', 'waiting'), h('span', { class: 'ask-src' }, `model: ${S.model}`)),
        h('p', { class: 'ask-sentence' }, `Asking ${S.model} about frame `, h('span', { class: 'mono' }, S.held.frame.id), '.'),
        h('p', { class: 'ask-sub' }, elapsed, ` of the ${tools.timeout_s} s it is given. After that the call ends as “timeout” and nothing is drawn.`)));
    }
    if (S.err) return put(outcome, h('div', { class: 'ask-outcome', role: 'alert', id: 'ask-error' }, h('div', { class: 'ask-head' }, badge('error', 'not asked')), h('p', { class: 'ask-sentence' }, S.err)));
    if (!r) return put(outcome, h('div', { class: 'ask-outcome' }, h('p', { class: 'ask-sub' }, 'No answer yet. The answer will be drawn over the frame, labelled with the model that gave it.')));
    const recordLink = h('button', { class: 'ask-link', type: 'button', 'data-rec': r.call_id }, `Call record ${r.call.request_sha256.slice(0, 12)}…`);
    const again = (word) => h('button', { class: 'ui-btn', type: 'button', id: 'ask-again' }, word);
    if (r.status === 'no_answer') {
      const [tone, sentence, sub] = noAnswer(r, tools.timeout_s);
      const b = again('Ask again');
      b.addEventListener('click', () => ask('live'));
      return put(outcome, h('div', { class: 'ask-outcome', role: 'alert', id: 'ask-noanswer' },
        h('div', { class: 'ask-head' }, badge(tone, 'no answer'), h('span', { class: 'ask-reason' }, r.reason), h('span', { class: 'ask-src' }, `model: ${r.model || S.model}`)),
        h('p', { class: 'ask-sentence' }, sentence), h('p', { class: 'ask-sub' }, sub), h('p', { class: 'ask-sub' }, 'No overlay is drawn. An earlier answer, if there was one, is for an earlier question and is not shown here.'),
        r.detail ? h('p', { class: 'ask-sends' }, r.detail) : null, h('div', { class: 'ask-row' }, recordLink, r.reason === 'refused' ? null : b)));
    }
    const replay = r.call.mode === 'replay', o = replay && r.original ? r.original : null, n = r.items.length;
    const lat = o ? o.latency_ms : r.call.latency_ms, cost = o ? o.cost_usd : r.cost_usd, tin = o ? o.tokens_in : r.call.tokens_in, tout = o ? o.tokens_out : r.call.tokens_out;
    const asked = r.what_was_sent.labels[0] === '*' ? 'all objects' : r.what_was_sent.labels.join(', ');
    const b = again(replay ? 'Ask live again' : 'Ask again');
    b.addEventListener('click', () => ask(replay ? 'live' : 'replay'));
    const cmp = r.compare;
    const rows = n ? h('table', { class: 'list items' }, h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Label'), h('th', { scope: 'col' }, r.segment === 'vision.detect' ? 'Box, px' : 'Point, px'),
      cmp ? h('th', { scope: 'col' }, 'Camera') : null)), h('tbody', null, r.items.map((it, i) => h('tr', null,
        h('td', { 'data-label': 'Label' }, it.label),
        h('td', { 'data-label': it.box ? 'Box, px' : 'Point, px', class: 'n' }, it.box ? `${px(it.box.x0)}, ${px(it.box.y0)} to ${px(it.box.x1)}, ${px(it.box.y1)}` : `${px(it.x)}, ${px(it.y)}`),
        cmp ? h('td', { 'data-label': 'Camera', class: cmp.rows[i].camera ? '' : 'ask-none' }, cmp.rows[i].camera ? `matched: camera “${cmp.rows[i].camera.label}”${cmp.rows[i].camera.confidence === null ? '' : ` ${cmp.rows[i].camera.confidence.toFixed(2)}`} · model “${it.label}” · ${cmp.rows[i].same_label ? 'same label' : 'labels differ'}` : 'no camera box') : null)))) : null;
    return put(outcome, h('div', { class: 'ask-outcome', role: 'status', 'aria-live': 'polite', id: 'ask-answer' },
      h('div', { class: 'ask-head' }, badge(replay ? 'info' : 'ok', replay ? 'replayed' : 'answer'), h('span', { class: 'ask-src' }, `model: ${r.model}`), replay ? null : h('span', { class: 'ask-reason' }, 'live')),
      h('p', { class: 'ask-sentence' }, n ? `${r.model} gave ${n} ${unitWord(r.segment, n)} for “${asked}”.` : `${r.model} looked and found no “${asked}”. That is an answer, not a failure.`),
      replay ? h('p', { class: 'ask-sub' }, `No call was made: the same frame, question and model were asked${o ? ` at ${clock(o.started_at_ns)}` : ''}, and this is that answer read back. The numbers below are the original call's.`) : null,
      h('dl', { class: 'ask-nums' },
        h('div', null, h('dt', null, `Latency${replay ? ' (original)' : ''}`), h('dd', null, secs(lat))),
        h('div', null, h('dt', null, `Cost${replay ? ' (original)' : ''}`), h('dd', null, cost === null || cost === undefined ? h('small', null, 'not reported') : usd(cost))),
        h('div', null, h('dt', null, 'Tokens'), h('dd', null, tin === null ? 'not reported' : [`${tin.toLocaleString('en')} in`, h('br'), `${tout.toLocaleString('en')} out`])),
        h('div', null, h('dt', null, 'Mode'), h('dd', null, replay ? 'replayed' : 'live'))),
      cmp ? [h('p', { class: 'ask-agree', id: 'ask-agree' }, h('b', null, `${cmp.matched.length} matched`), ` · ${cmp.only_camera.length} only the camera · ${cmp.only_model.length} only the model`),
        h('p', { class: 'ask-sub' }, 'Matched: a model box that overlaps a camera box (IoU 0.5 or more), or a model point inside one. Camera boxes you did not ask about count as “only the camera”.')]
        : h('p', { class: 'ask-nodet', id: 'ask-nodet' }, tools.camera_detector ? 'The camera\'s own boxes were not seen for this frame, so nothing is compared: only the model\'s layer is drawn.' : 'This camera has no detector of its own, so there is nothing to compare with: only the model\'s layer is drawn.'),
      r.warning ? h('p', { class: 'ask-sub error', id: 'ask-warning', role: 'alert' }, r.warning) : null,
      rows, h('p', { class: 'ask-sub' }, 'The model\'s answer, drawn dashed on the frame. It is not a measurement, and the model gives no confidence.'),
      h('div', { class: 'ask-row' }, recordLink, b)));
  }

  function drawCalls() {
    if (!S.held) return put(callsBox);
    if (!S.calls.length) return put(callsBox, h('h3', null, 'Calls on this frame'), h('p', { class: 'ask-line' }, 'None yet. Every call, failed ones too, is recorded.'));
    put(callsBox, h('h3', null, 'Calls on this frame'), h('table', { class: 'list' }, h('thead', null, h('tr', null, ['Time', 'Model', 'Asked', 'Result', 'Record'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, S.calls.map((c) => h('tr', { 'data-call': c.id },
        h('td', { 'data-label': 'Time', class: 'mono' }, clock(c.at_ns)), h('td', { 'data-label': 'Model', class: 'mono' }, c.model),
        h('td', { 'data-label': 'Asked', class: 'mono' }, `${c.asked.segment === 'vision.detect' ? 'box' : 'point'} ${c.asked.labels[0] === '*' ? 'all objects' : c.asked.labels.join(', ')}`),
        h('td', { 'data-label': 'Result' }, c.status === 'answer' ? (c.mode === 'replay' ? 'replayed' : `${c.n_items} ${unitWord(c.asked.segment, c.n_items)} · ${secs(c.latency_ms)}`) : `no answer: ${c.reason}`),
        h('td', { 'data-label': 'Record' }, h('button', { class: 'ask-link', type: 'button', 'data-rec': c.id }, `${c.id.slice(0, 12)}…`)))))));
  }

  const draw = () => { drawFrame(); drawOutcome(); drawCalls(); sync(); };

  // ---- the flow ----
  // the page uploads what it shows: a JPEG of the colour picture's canvas and, for a camera with a detector, the boxes the viewer last drew over it (null when it has seen none)
  async function snapshot() {
    const v = viewer();
    const canvas = v && typeof v.colourCanvas === 'function' ? v.colourCanvas() : null;
    if (!canvas || !canvas.width) throw Object.assign(new Error('The live view has no colour picture drawn yet. Switch the Colour stream on, show the Colour view, then hold a frame.'), { noPicture: true });
    const blob = await new Promise((done) => canvas.toBlob(done, 'image/jpeg', 0.92));
    if (!blob) throw new Error('The colour picture could not be copied from the live view.');
    const url = await new Promise((done, fail) => { const r = new FileReader(); r.onload = () => done(r.result); r.onerror = () => fail(r.error); r.readAsDataURL(blob); });
    const d = tools.camera_detector && typeof v.detections === 'function' ? v.detections() : null;
    return { url, body: { encoding: 'jpeg', width: canvas.width, height: canvas.height, data: url.slice(url.indexOf(',') + 1), captured_at_ns: Date.now() * 1e6,
      camera_boxes: d && d.seen ? d.boxes : null } };
  }
  async function hold(patience = 0) {   // `patience`: how many more seconds to wait for the live view's first colour picture (a drawer restored open comes before it)
    S.holding = true; S.holdError = null; draw();
    try {
      const { url, body } = await snapshot();
      S.held = await post(`units/${enc}/model/frames`, body);
      S.image = url;
      S.res = null; S.err = null; S.calls = [];
    } catch (e) {
      if (e.noPicture && patience > 0 && S.open) { await new Promise((done) => setTimeout(done, 1000)); return hold(patience - 1); }
      S.held = null; S.holdError = plain(e);
    }
    S.holding = false; draw();
  }
  async function ask(mode) {
    S.busy = true; S.err = null; draw();
    try {
      S.res = await post(`units/${enc}/model/ask`, { frame: S.held.frame.id, segment: segment(), labels: labels(), model: S.model, mode, people_checked: S.ticked });
      if (S.res.spend) S.spend = S.res.spend;
      S.calls = (await api(`units/${enc}/model/calls?frame=${encodeURIComponent(S.held.frame.id)}`)).calls;
    } catch (e) { S.res = null; S.err = plain(e); }
    S.busy = false; draw();
  }
  figure.addEventListener('click', (e) => { if (e.target.closest('#ask-hold')) hold(); });
  drawer.addEventListener('click', (e) => { const b = e.target.closest('[data-rec]'); if (b) showRecord(b.dataset.rec); });

  async function showRecord(id) {
    let r;
    try { r = await api(`units/${enc}/model/calls/${encodeURIComponent(id)}`); } catch (e) { put(rec, h('div', { class: 'ask-in' }, h('p', { class: 'error', role: 'alert' }, plain(e)), h('button', { class: 'ui-btn', type: 'button', id: 'ask-rec-close' }, 'Close'))); rec.showModal(); return wireClose(); }
    const c = r.record, row = (k, v) => [h('dt', null, k), h('dd', null, v)];
    put(rec, h('div', { class: 'ask-in' },
      h('header', null, h('h2', { id: 'ask-rec-h' }, 'Call record'), h('button', { class: 'ui-btn', type: 'button', id: 'ask-rec-close' }, 'Close')),
      h('p', { class: 'ask-line' }, `One line of the Workshop's calls file for ${r.unit}. It holds no key and no picture, only what is needed to read the call again.`),
      h('dl', null, row('request_sha256', c.request_sha256), row('image_sha256', c.image_sha256 || 'null'), row('segment', c.segment), row('model', `${c.model} (${c.provider_model_id})`), row('mode', c.mode),
        row('status, reason', `${c.status}, ${c.reason === null ? 'null' : c.reason}`), row('latency_ms', String(c.latency_ms)), row('tokens_in, out', `${c.tokens_in === null ? 'null' : c.tokens_in}, ${c.tokens_out === null ? 'null' : c.tokens_out}`),
        row('cost_usd', c.cost_usd === null ? 'null' : String(c.cost_usd)), row('served_model', c.served_model || 'null'), row('prompt, parser', `${c.prompt_template_version.slice(0, 19)}…, ${c.parser_version}`),
        row('request', JSON.stringify(c.request)), row('response_raw', h('pre', null, c.response_raw || '(empty)')), row('answer', JSON.stringify(c.answer)))));
    if (!rec.open) rec.showModal();
    wireClose();
  }
  const wireClose = () => rec.querySelector('#ask-rec-close').addEventListener('click', () => rec.close());

  // ---- the drawer: closed by default, remembered per viewer, Escape closes ----
  function setOpen(open, user) {
    S.open = open;
    drawer.hidden = !open;
    main.toggleAttribute('data-ask-open', open);
    button.setAttribute('aria-expanded', String(open));
    try { localStorage.setItem(STORE, open ? 'open' : 'closed'); } catch (e) { /* storage may be off */ }
    if (open) { if (user) drawer.focus(); if (!S.held && !S.holding) hold(10); } else if (user) button.focus();
  }
  button.addEventListener('click', () => setOpen(!S.open, true));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.open && !rec.open) setOpen(false, true); });

  const tabs = h('div', { class: 'ask-tabs', role: 'tablist', 'aria-label': 'Tools' },
    h('button', { role: 'tab', type: 'button', id: 'ask-tab-compare', 'aria-selected': 'true', 'aria-controls': 'ask-panel' }, 'Compare'),
    NOT_YET.map((n) => h('button', { role: 'tab', type: 'button', 'aria-selected': 'false', 'aria-disabled': 'true', tabindex: '-1', class: 'ask-soon', title: 'Not built yet' }, n, h('small', null, ' coming'))));
  const close = h('button', { class: 'ui-btn ask-close', type: 'button', id: 'ask-close' }, 'Close');
  close.addEventListener('click', () => setOpen(false, true));
  put(drawer, h('div', { class: 'ask-dh' }, h('h2', { id: 'ask-h' }, 'Ask a model'), h('span', { class: 'mono ask-unit' }, unit.label), close), tabs,
    h('div', { class: 'ask-tp', id: 'ask-panel', role: 'tabpanel', 'aria-labelledby': 'ask-tab-compare' }, figure, form, outcome, callsBox));
  main.append(drawer);
  document.body.append(rec);
  toolbar.append(button);
  draw();
  let saved = null;
  try { saved = localStorage.getItem(STORE); } catch (e) { /* storage may be off */ }
  if (saved === 'open') setOpen(true, false);
}
