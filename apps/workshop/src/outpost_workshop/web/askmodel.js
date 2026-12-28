// "Ask a model" (RFC-0055, W1a: Compare, W1b: Find in 3D; RFC-0056, W1c: Label, in labeltab.js): an optional drawer on a camera unit's live view. unit.js loads this file, and its stylesheet, only when the unit's answer carries `model_tools`
// (a Workshop with no gateway settings has neither the field nor these files in any page). This page uploads the colour picture it shows and the camera's boxes over it (a copy, nothing computed);
// the server holds the frame, calls the model, and computes the agreement with the camera's own boxes; this page draws what it is told (ADR-0005): the held picture, the camera's boxes solid, the model's answer dashed, the sentence for a no-answer from its reason, the calls and a
// call's record. The only arithmetic here is placing a box as a share of the picture's own size. Find in 3D uploads the live view's depth image beside the colour picture; the server reads the depth under
// the model's point and projects it (the median, the hole, the position and the difference from the camera's own are all the server's); this page writes down what it is told.
import { closestPair } from './framepair.js';
import { api, badge, h, post, put } from './common.js';

const STORE = 'rl.workshop.askModel';
const NOT_YET = ['Score'];
const secs = (ms) => `${(ms / 1000).toFixed(1)} s`;
const usd = (v) => (v >= 0.0001 ? `$${v.toFixed(4)}` : `$${v.toPrecision(3)}`);
const px = (n) => String(Math.round(n));
const clock = (ns) => new Date(ns / 1e6).toTimeString().slice(0, 8);
const plain = (e) => String(e && e.message ? e.message : e).replace(/^[a-z_]+: /, '');   // the API's `code: message`, as the message alone
const pct = (v, whole) => `${(100 * v / whole).toFixed(3)}%`;
const m3 = (n) => `${n < 0 ? '−' : ''}${Math.abs(n).toFixed(3)}`;   // a minus sign, not a hyphen, for a number the server gave
const cm = (n) => `${n >= 0 ? '+' : '−'}${Math.abs(n).toFixed(1)} cm`;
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
  const { labelTab } = tools.tools.includes('label') ? await import('./labeltab.js') : {};   // the Label tab's script is fetched only where the machine offers it
  const LIVE = tools.stand_in ? 'a stand-in, no AI model' : 'live';      // what answers a call that is made (the installation's `gateway.stand_in`)
  const has3d = tools.tools.includes('find3d'), hasLabel = tools.tools.includes('label');
  const S = { tab: 'compare', fres: null, open: false, held: null, holding: false, holdError: null, res: null, err: null, busy: false, ticked: false, kind: 'point', model: (tools.models.find((m) => m.default) || tools.models[0]).alias,
    layers: { dev: true, mdl: true }, spend: tools.spend, calls: [], query: '' };
  const label = labelTab ? labelTab({ S, unit, enc, onTick: () => draw(), onHold: () => hold() }) : null;

  const button = h('button', { class: 'ui-btn ask-open', type: 'button', id: 'ask-open', 'aria-expanded': 'false', 'aria-controls': 'ask-drawer' }, '◇ Ask a model');
  const drawer = h('aside', { class: 'ask-drawer', id: 'ask-drawer', 'aria-labelledby': 'ask-h', tabindex: '-1', hidden: true });
  const figure = h('div', { id: 'ask-frame' });
  const outcome = h('div', { id: 'ask-outcome' });
  const callsBox = h('div', { id: 'ask-calls', class: 'ask-calls' });
  const rec = h('dialog', { class: 'ask-rec', id: 'ask-rec', 'aria-labelledby': 'ask-rec-h' });

  // ---- the form, made once: a field redrawn under a typing hand would lose its place ----
  const q = h('input', { class: 'ui-input', id: 'ask-q', type: 'text', placeholder: 'the red cube', autocomplete: 'off', 'aria-label': 'What to look for' });
  const chipsOf = (list) => h('div', { class: 'ask-chips' }, list.map((t) => h('button', { class: 'ui-btn', type: 'button', 'data-q': t }, t)));
  const chips = chipsOf(['the red cube', 'all objects']), chips3d = chipsOf(['the red cube', 'the blue block']);
  const hint = h('span', { class: 'ask-line', id: 'ask-hint' });
  const notice = h('p', { class: 'ask-nodet', id: 'ask-find-blocked', role: 'status', hidden: true });
  const kindBox = h('div', { class: 'ask-seg', role: 'radiogroup', 'aria-label': 'Answer as' }, [['point', 'Points'], ['box', 'Boxes']].map(([v, w]) =>
    h('label', null, h('input', { type: 'radio', name: 'ask-kind', value: v, ...(v === S.kind ? { checked: true } : {}) }), w)));
  const kindField = h('div', { class: 'ask-field', id: 'ask-kind-field' }, h('span', { class: 'ask-lab' }, 'Answer as'), kindBox);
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
    notice, h('div', { class: 'ask-field' }, h('label', { for: 'ask-q' }, 'Ask for'), q, chips, chips3d, hint),
    kindField,
    h('div', { class: 'ask-field' }, h('label', { for: 'ask-model' }, 'Model'), model, modelNote, spendLine),
    confirm, h('div', { class: 'ask-row' }, askBtn, askWhy), h('details', null, h('summary', null, 'What is sent'), sends));

  const labels = () => { const t = q.value.trim().toLowerCase(); return t === 'all objects' ? ['*'] : t.split(',').map((s) => s.trim()).filter(Boolean); };
  const find = () => S.tab === 'find';
  const cur = () => (find() ? S.fres : S.res);
  const segment = () => (find() || S.kind !== 'box' ? 'vision.point' : 'vision.detect');
  const noDepth = () => Boolean(S.held && !S.held.frame.depth);
  const blocked = () => (has3d && tools.find3d && !tools.find3d.available ? tools.find3d.why : null);   // the server's own reason, from the reader's statements when the page loaded
  const sync = () => {
    const ls = labels(), one = ls.length === 1 && ls[0] !== '*';
    S.query = q.value;
    chips.hidden = find(); chips3d.hidden = !find(); kindField.hidden = find();
    hint.textContent = find() ? 'One object. Separate nothing with commas: only one is located. The model answers as a point, and the depth under it gives the position.'
      : 'Separate several with commas. “all objects” asks for every object and cannot be mixed.';
    const sim = Boolean(S.held && S.held.frame.origin === 'sim');   // a test frame from a fake reader: nothing to confirm
    const ok = S.ticked || sim;
    const want = find() ? one : ls.length > 0;
    const why = S.busy ? 'Waiting for the model.' : find() && blocked() ? `Find in 3D cannot run on this camera: ${blocked()}` : !S.held ? 'Hold a frame first.' : find() && noDepth() ? 'This frame was held without a depth image: switch the Depth stream on in the live view, then hold a new frame.'
      : !want ? (find() && ls.length ? 'Find one object: no comma, and not “all objects”.' : 'Write what to look for.') : !ok ? 'Tick “No people in this frame” to send it.'
      : `Sends this one frame${find() ? ' and its depth' : ''} to the model. It is given ${tools.timeout_s} s.`;   // only the picture goes to the model; the depth stays on this machine
    askBtn.disabled = !(S.held && want && ok && !S.busy && !(find() && (noDepth() || blocked())));
    notice.hidden = !(find() && blocked());
    notice.textContent = blocked() ? `Find in 3D cannot run on this camera now: ${blocked()}` : '';
    tickLabel.hidden = sim;
    confirmText.textContent = sim ? 'Nothing to confirm: this is a test frame from a fake reader, sent as origin sim. It shows no one.'
      : 'This is a real frame. It goes to a cloud model, on a paid key, and a frame with a person in it must not. Nothing is sent until you confirm. There is no automatic check; you are the check.';
    confirm.toggleAttribute('data-sim', sim);
    askBtn.textContent = find() ? `Find in 3D with ${S.model}` : `Ask ${S.model}`;
    askWhy.textContent = why;
    confirm.toggleAttribute('data-ok', S.ticked && !sim);
    for (const el of [q, tick, model, ...chips.children, ...chips3d.children, ...kindBox.querySelectorAll('input')]) el.disabled = S.busy;
    const spec = tools.models.find((m) => m.alias === S.model);
    modelNote.textContent = spec ? spec.note : '';
    spendLine.textContent = S.spend ? `Key spend: ${usd(S.spend.key_spend_usd)}${S.spend.key_max_budget_usd ? ` of ${usd(S.spend.key_max_budget_usd)}` : ''} used, as LiteLLM last reported it.` : 'Key spend is shown after the first call.';
    sends.textContent = `${segment()} · labels ${ls.length ? JSON.stringify(ls) : '[…]'} · ${S.model} · frame ${S.held ? S.held.frame.id : 'none held'}, origin ${S.held ? S.held.frame.origin : 'real'}, people_checked ${sim ? 'not needed' : S.ticked}`
      + (find() ? ' · the picture only: the depth image stays on this machine' : '');
  };
  q.addEventListener('input', sync);
  chips.addEventListener('click', (e) => { const b = e.target.closest('[data-q]'); if (!b) return; q.value = b.dataset.q; if (q.value === 'all objects') { S.kind = 'box'; kindBox.querySelector('[value=box]').checked = true; } sync(); });
  chips3d.addEventListener('click', (e) => { const b = e.target.closest('[data-q]'); if (!b) return; q.value = b.dataset.q; sync(); });
  kindBox.addEventListener('change', (e) => { S.kind = e.target.value; sync(); });
  model.addEventListener('change', () => { S.model = model.value; sync(); });
  tick.addEventListener('change', () => { S.ticked = tick.checked; sync(); });
  form.addEventListener('submit', (e) => { e.preventDefault(); if (!askBtn.disabled) go('live'); });

  // ---- the held frame and its two layers ----
  function drawFrame() {
    if (S.holding) return put(figure, h('p', { class: 'ask-line', role: 'status' }, 'Holding the live frame…'));
    if (!S.held) {
      return put(figure, h('p', { class: 'ask-line error', id: 'ask-hold-error', role: 'alert' }, S.holdError || 'No frame held.'),
        h('button', { class: 'ui-btn', type: 'button', id: 'ask-hold' }, 'Hold a frame'));
    }
    const { frame, camera } = S.held, W = frame.width, H = frame.height;
    const res = cur(), answered = res && res.status === 'answer';
    const box = (b) => `left:${pct(b.x0, W)};top:${pct(b.y0, H)};width:${pct(b.x1 - b.x0, W)};height:${pct(b.y1 - b.y0, H)}`;
    const flip = (x1) => (x1 > 0.78 * W ? ' ask-r' : '');
    const seen = Array.isArray(camera.boxes);
    const dev = (camera.boxes || []).map((c) => h('div', { class: 'ask-det' + flip(c.box.x1), style: box(c.box), 'data-label': c.label },
      h('span', null, `${c.label} ${c.confidence === null ? '' : c.confidence.toFixed(2)}${c.distance_m === null ? '' : ` · ${c.distance_m.toFixed(2)} m`}`.trim())));
    const items = answered ? (find() ? res.items.slice(0, 1) : res.items) : [];   // Find in 3D locates the first point only
    const tag = (it) => (find() && res.find3d && res.find3d.state === 'found' ? ` · ${res.find3d.depth.median_m.toFixed(2)} m` : find() && res.find3d && res.find3d.state === 'hole' ? ' · no depth' : '');
    const mdl = answered ? items.map((it) => (it.box
      ? h('div', { class: 'ask-mdl-box' + flip(it.box.x1), style: box(it.box), 'data-label': it.label }, h('span', null, it.label))
      : h('div', { class: 'ask-mdl-pt' + (it.x > (find() ? 0.5 : 0.78) * W ? ' ask-r' : ''), style: `left:${pct(it.x, W)};top:${pct(it.y, H)}`, 'data-label': it.label }, h('i'), h('span', null, `${it.label}${tag(it)}`)))) : [];
    const devLayer = h('div', { class: 'ask-layer', id: 'ask-layer-dev', hidden: !S.layers.dev }, dev);
    const mdlLayer = h('div', { class: 'ask-layer', id: 'ask-layer-mdl', hidden: !S.layers.mdl || !answered }, mdl);
    const pill = h('div', { class: 'ask-pill', id: 'ask-pill', hidden: !answered || !S.layers.mdl },
      answered ? `model: ${res.model} · ${res.segment} · ${res.call.mode === 'replay' ? 'replayed' : LIVE}` : '');
    const devBox = h('input', { type: 'checkbox', id: 'ask-t-dev', ...(S.layers.dev ? { checked: true } : {}) });
    const mdlBox = h('input', { type: 'checkbox', id: 'ask-t-mdl', ...(S.layers.mdl ? { checked: true } : {}), ...(answered ? {} : { disabled: true }) });
    devBox.addEventListener('change', () => { S.layers.dev = devBox.checked; devLayer.hidden = !devBox.checked; });
    mdlBox.addEventListener('change', () => { S.layers.mdl = mdlBox.checked; mdlLayer.hidden = !mdlBox.checked; pill.hidden = !mdlBox.checked; });
    const n = items.length;
    const hold = h('button', { class: 'ui-btn', type: 'button', id: 'ask-hold' }, 'Hold a new frame');
    put(figure, h('figure', null,
      h('div', { class: 'ask-stage', id: 'ask-stage', role: 'group', 'aria-label': 'The held frame with its layers', style: `aspect-ratio:${W} / ${H}` },
        h('img', { src: S.image, alt: `The held colour frame of ${unit.label}`, width: W, height: H }), devLayer, mdlLayer, pill),
      h('div', { class: 'ask-legend' },
        camera.detector ? h('label', null, devBox, h('span', { class: 'ask-sw ask-sw-dev' }), seen ? `Camera: its own detector · ${camera.boxes.length} ${camera.boxes.length === 1 ? 'box' : 'boxes'}` : 'Camera: its boxes were not seen for this frame') : null,
        h('label', null, mdlBox, h('span', { class: 'ask-sw ask-sw-mdl' }), answered ? `model: ${res.model} · ${n} ${unitWord(res.segment, n)}` : 'model: no answer yet')),
      h('p', { class: 'ask-line', id: 'ask-frame-line' }, 'Held copy of the live view: frame ', h('span', { class: 'mono' }, frame.id), ` · ${W} x ${H} · origin `, h('span', { class: 'mono' }, frame.origin),
        ` · held at ${clock(frame.held_at_ns)}. The live view keeps moving; this copy does not. `, hold)));
  }

  // ---- the outcome ----
  let timer = null;
  function drawOutcome() {
    clearInterval(timer);
    const r = cur();
    if (S.busy) {
      const elapsed = h('span', { id: 'ask-elapsed' }, '0.0 s'), t0 = Date.now();
      timer = setInterval(() => { elapsed.textContent = `${((Date.now() - t0) / 1000).toFixed(1)} s`; }, 100);
      return put(outcome, h('div', { class: 'ask-outcome', role: 'status', 'aria-live': 'polite' },
        h('div', { class: 'ask-head' }, badge('live', 'waiting'), h('span', { class: 'ask-src' }, `model: ${S.model}`)),
        h('p', { class: 'ask-sentence' }, `Asking ${S.model} about frame `, h('span', { class: 'mono' }, S.held.frame.id), '.'),
        h('p', { class: 'ask-sub' }, elapsed, ` of the ${tools.timeout_s} s it is given. After that the call ends as “timeout” and nothing is drawn.`)));
    }
    if (S.err) return put(outcome, h('div', { class: 'ask-outcome', role: 'alert', id: 'ask-error' }, h('div', { class: 'ask-head' }, badge('error', 'not asked')), h('p', { class: 'ask-sentence' }, S.err)));
    if (!r) return put(outcome, h('div', { class: 'ask-outcome' }, h('p', { class: 'ask-sub' }, find() ? 'No answer yet. The model’s point, the depth under it and a position in metres will appear here.' : 'No answer yet. The answer will be drawn over the frame, labelled with the model that gave it.')));
    const recordLink = h('button', { class: 'ask-link', type: 'button', 'data-rec': r.call_id }, `Call record ${r.call.request_sha256.slice(0, 12)}…`);
    const again = (word) => h('button', { class: 'ui-btn', type: 'button', id: 'ask-again' }, word);
    if (r.status === 'no_answer') {
      const [tone, sentence, sub] = noAnswer(r, tools.timeout_s);
      const b = again('Ask again');
      b.addEventListener('click', () => go('live'));
      return put(outcome, h('div', { class: 'ask-outcome', role: 'alert', id: 'ask-noanswer' },
        h('div', { class: 'ask-head' }, badge(tone, 'no answer'), h('span', { class: 'ask-reason' }, r.reason), h('span', { class: 'ask-src' }, `model: ${r.model || S.model}`)),
        h('p', { class: 'ask-sentence' }, sentence), h('p', { class: 'ask-sub' }, sub), h('p', { class: 'ask-sub' }, 'No overlay is drawn. An earlier answer, if there was one, is for an earlier question and is not shown here.'),
        r.detail ? h('p', { class: 'ask-sends' }, r.detail) : null, h('div', { class: 'ask-row' }, recordLink, r.reason === 'refused' ? null : b)));
    }
    if (find()) return drawFind(r, recordLink, again);
    const replay = r.call.mode === 'replay', o = replay && r.original ? r.original : null, n = r.items.length;
    const lat = o ? o.latency_ms : r.call.latency_ms, cost = o ? o.cost_usd : r.cost_usd, tin = o ? o.tokens_in : r.call.tokens_in, tout = o ? o.tokens_out : r.call.tokens_out;
    const asked = r.what_was_sent.labels[0] === '*' ? 'all objects' : r.what_was_sent.labels.join(', ');
    const b = again(replay ? 'Ask live again' : 'Ask again');
    b.addEventListener('click', () => go(replay ? 'live' : 'replay'));
    const cmp = r.compare;
    const rows = n ? h('table', { class: 'list items' }, h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Label'), h('th', { scope: 'col' }, r.segment === 'vision.detect' ? 'Box, px' : 'Point, px'),
      cmp ? h('th', { scope: 'col' }, 'Camera') : null)), h('tbody', null, r.items.map((it, i) => h('tr', null,
        h('td', { 'data-label': 'Label' }, it.label),
        h('td', { 'data-label': it.box ? 'Box, px' : 'Point, px', class: 'n' }, it.box ? `${px(it.box.x0)}, ${px(it.box.y0)} to ${px(it.box.x1)}, ${px(it.box.y1)}` : `${px(it.x)}, ${px(it.y)}`),
        cmp ? h('td', { 'data-label': 'Camera', class: cmp.rows[i].camera ? '' : 'ask-none' }, cmp.rows[i].camera ? `matched: camera “${cmp.rows[i].camera.label}”${cmp.rows[i].camera.confidence === null ? '' : ` ${cmp.rows[i].camera.confidence.toFixed(2)}`} · model “${it.label}” · ${cmp.rows[i].same_label ? 'same label' : 'labels differ'}` : 'no camera box') : null)))) : null;
    return put(outcome, h('div', { class: 'ask-outcome', role: 'status', 'aria-live': 'polite', id: 'ask-answer' },
      h('div', { class: 'ask-head' }, badge(replay ? 'info' : 'ok', replay ? 'replayed' : 'answer'), h('span', { class: 'ask-src' }, `model: ${r.model}`), replay ? null : h('span', { class: 'ask-reason' }, LIVE)),
      h('p', { class: 'ask-sentence' }, n ? `${r.model} gave ${n} ${unitWord(r.segment, n)} for “${asked}”.` : `${r.model} looked and found no “${asked}”. That is an answer, not a failure.`),
      replay ? h('p', { class: 'ask-sub' }, `No call was made: the same frame, question and model were asked${o ? ` at ${clock(o.started_at_ns)}` : ''}, and this is that answer read back. The numbers below are the original call's.`) : null,
      h('dl', { class: 'ask-nums' },
        h('div', null, h('dt', null, `Latency${replay ? ' (original)' : ''}`), h('dd', null, secs(lat))),
        h('div', null, h('dt', null, `Cost${replay ? ' (original)' : ''}`), h('dd', null, cost === null || cost === undefined ? h('small', null, 'not reported') : usd(cost))),
        h('div', null, h('dt', null, 'Tokens'), h('dd', null, tin === null ? 'not reported' : [`${tin.toLocaleString('en')} in`, h('br'), `${tout.toLocaleString('en')} out`])),
        h('div', null, h('dt', null, 'Mode'), h('dd', null, replay ? 'replayed' : LIVE))),
      cmp ? [h('p', { class: 'ask-agree', id: 'ask-agree' }, h('b', null, `${cmp.matched.length} matched`), ` · ${cmp.only_camera.length} only the camera · ${cmp.only_model.length} only the model`),
        h('p', { class: 'ask-sub' }, 'Matched: a model box that overlaps a camera box (IoU 0.5 or more), or a model point inside one. Camera boxes you did not ask about count as “only the camera”.')]
        : h('p', { class: 'ask-nodet', id: 'ask-nodet' }, tools.camera_detector ? 'The camera\'s own boxes were not seen for this frame, so nothing is compared: only the model\'s layer is drawn.' : 'This camera has no detector of its own, so there is nothing to compare with: only the model\'s layer is drawn.'),
      r.warning ? h('p', { class: 'ask-sub error', id: 'ask-warning', role: 'alert' }, r.warning) : null,
      rows, h('p', { class: 'ask-sub' }, 'The model\'s answer, drawn dashed on the frame. It is not a measurement, and the model gives no confidence.'),
      h('div', { class: 'ask-row' }, recordLink, b)));
  }


  // ---- Find in 3D: the server's find3d, written down (nothing is computed here) ----
  const src = (kind, text) => h('span', { class: `ask-src ask-src-${kind}` }, text);
  const tags = (list, model) => (list || []).map((w) => (w === 'model' ? src('m', `model: ${model}`) : src(w === 'device' ? 'd' : 'x', w)));
  function drawFind(r, recordLink, again) {
    const replay = r.call.mode === 'replay', f = r.find3d, b = again(replay ? 'Ask live again' : 'Ask again');
    b.addEventListener('click', () => go(replay ? 'live' : 'replay'));
    const asked = r.what_was_sent.labels[0];
    const head = h('div', { class: 'ask-head' }, badge(replay ? 'info' : 'ok', replay ? 'replayed' : 'answer'), h('span', { class: 'ask-src' }, `model: ${r.model}`), replay ? null : h('span', { class: 'ask-reason' }, LIVE));
    const tail = [r.warning ? h('p', { class: 'ask-sub error', id: 'ask-warning', role: 'alert' }, r.warning) : null, h('div', { class: 'ask-row' }, recordLink, b)];
    if (f.state === 'nothing') {
      return put(outcome, h('div', { class: 'ask-outcome', role: 'status', 'aria-live': 'polite', id: 'ask-answer' }, head,
        h('p', { class: 'ask-sentence' }, `${r.model} looked and found no “${asked}”. That is an answer, not a failure.`),
        h('p', { class: 'ask-sub', id: 'ask-find-nothing' }, 'The model found nothing, so there is no pixel to read a depth from.'), tail));
    }
    const hole = f.state === 'hole', d = f.depth, p = f.position, k = f.intrinsics, pv = f.provenance;
    const cells = d.patch.flat().map((ok) => h('i', ok ? null : { class: 'hole' }));
    const row = (name, value, tagList, note) => h('div', null, h('dt', null, name), h('dd', null, value, tagList, note ? h('small', null, note) : null));
    const rows = h('dl', { class: 'ask-rows', id: 'ask-find-rows' },
      row('Model’s point', `${px(f.item.x)}, ${px(f.item.y)} px`, tags(pv.point, r.model)),
      row('Depth there', hole ? 'none: a hole' : `${d.median_m.toFixed(3)} m`, tags(hole ? pv.depth.filter((w) => w !== 'derived') : pv.depth, r.model),   // nothing is derived from no depth
        hole ? `No valid depth in the ${d.patch.length} x ${d.patch.length} pixels around the point (${d.valid} of ${d.patch.flat().length}; at least ${d.needed} are needed). The stereo pair could not match this spot, which happens on shiny, plain or very near surfaces. No depth is guessed.`
          : `From the held depth image: the median of the valid pixels in the ${d.patch.length} x ${d.patch.length} around the point (${d.valid} of ${d.patch.flat().length}).`),
      row('Position, camera frame', hole ? 'not computed' : `x ${m3(p.x_m)} m · y ${m3(p.y_m)} m · z ${m3(p.z_m)} m`, hole ? null : tags(pv.position, r.model),
        `x right, y down, z forward.${hole ? '' : ` Projected with the camera’s own intrinsics as its reader gives them: fx ${k.fx}, fy ${k.fy}, cx ${k.cx}, cy ${k.cy} (colour image, ${k.width} x ${k.height}). Lens distortion is not corrected.`}`),
      row('Distance', hole ? 'not computed' : `${f.distance_m.toFixed(3)} m`, hole ? null : tags(pv.distance, r.model)));
    const patch = h('div', { class: 'ask-patchrow' }, h('div', { class: 'ask-patch', id: 'ask-patch', role: 'img', 'aria-label': `Depth samples around the point: ${d.valid} of ${cells.length} valid` }, cells),
      h('span', { class: 'ask-sub' }, `The ${d.patch.length} x ${d.patch.length} depth pixels read around the point.${d.valid < cells.length ? ' Hatched: no depth.' : ''}`));
    let cmp;
    const cam = f.camera;
    if (!tools.camera_detector) cmp = h('p', { class: 'ask-nodet', id: 'ask-find-cam' }, 'This camera has no detector of its own, so it has no position of its own to compare with.');
    else if (hole) cmp = null;
    else if (!Array.isArray(S.held.camera.boxes)) cmp = h('p', { class: 'ask-sub', id: 'ask-find-cam' }, 'The camera’s own boxes were not seen for this frame, so there is nothing to compare with.');
    else if (!cam) cmp = h('p', { class: 'ask-sub', id: 'ask-find-cam' }, 'The camera’s detector has no box at this point, so there is no position of its own to compare with.');
    else {
      const dz = cam.difference_cm.z, d = cam.distance_m;
      cmp = h('div', { id: 'ask-find-cam', class: 'ask-cam' },
        h('h4', { class: 'ask-sub-h' }, `Beside the camera’s own distance (box ${cam.label}${cam.confidence === null ? '' : ` ${cam.confidence.toFixed(2)}`})`),
        h('table', { class: 'list ask-diff' }, h('thead', null, h('tr', null, ['Along the axis', 'Model and depth', 'Camera’s own', 'Difference'].map((t) => h('th', { scope: 'col' }, t)))),
          h('tbody', null, h('tr', null, h('td', { 'data-label': 'Along the axis' }, 'z (forward)'), h('td', { 'data-label': 'Model and depth', class: 'n' }, `${m3(p.z_m)} m`),
            h('td', { 'data-label': 'Camera’s own', class: 'n' }, d === null ? 'not given' : `${m3(d)} m`), h('td', { 'data-label': 'Difference', class: 'n' }, dz === null ? 'not compared' : cm(dz))))),
        h('p', { class: 'ask-sub', id: 'ask-find-cam-note' }, dz === null ? 'The camera’s box has no distance (no depth reading in it), so nothing is compared.'
          : `The two disagree by ${Math.abs(dz).toFixed(1)} cm along the axis. The camera gives a distance for its box, not a position, so only z is compared. Neither is the truth.`),
        h('p', { class: 'ask-sub' }, 'Camera’s own: ', tags(pv.camera, r.model)));
    }
    return put(outcome, h('div', { class: 'ask-outcome', role: 'status', 'aria-live': 'polite', id: 'ask-answer' }, head,
      h('p', { class: 'ask-sentence' }, hole ? `${r.model} found the “${asked}” at ${px(f.item.x)}, ${px(f.item.y)} px, but there is no depth there.` : `${r.model} found the “${asked}”, ${f.distance_m.toFixed(2)} m from the camera.`),
      replay ? h('p', { class: 'ask-sub' }, 'No call was made: the same frame, question and model were asked before, and this is that answer read back. The depth and the position are worked out again from the held frame.') : null,
      h('section', { 'aria-label': 'Position' }, rows, patch), cmp, h('p', { class: 'ask-sub' }, 'The model’s point is not a measurement and it gives no confidence. The depth is the camera’s, read at the same pixel of its colour picture.'), tail));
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

  const draw = () => {
    const on = S.tab === 'label';   // Label has its own picture, list and controls: the Compare and Find parts stand aside
    figure.hidden = form.hidden = outcome.hidden = callsBox.hidden = on;
    if (label) label.el.hidden = !on;
    if (on) label.draw(); else { drawFrame(); drawOutcome(); drawCalls(); }
    sync();
  };

  // ---- the flow ----
  // the page uploads what it shows: a JPEG of the colour picture's canvas and, for a camera with a detector, the boxes the viewer last drew over it (null when it has seen none)
  const ns = (s) => (s === null || s === undefined ? null : Math.round(s * 1e9));   // the viewer's device-clock seconds as the API's integer nanoseconds
  const base64 = (bytes) => { let s = ''; for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000)); return btoa(s); };
  async function snapshot() {
    const v = viewer();
    const canvas = v && typeof v.colourCanvas === 'function' ? v.colourCanvas() : null;
    if (!canvas || !canvas.width) throw Object.assign(new Error('The live view has no colour picture drawn yet. Switch the Colour stream on, show the Colour view, then hold a frame.'), { noPicture: true });
    const time = () => (typeof v.colourDeviceTime === 'function' ? v.colourDeviceTime() : null), depthOf = () => (has3d && typeof v.depthImage === 'function' ? v.depthImage() : null);
    const { picture, colourT, z } = await closestPair(() => {
      const colourT = time(), z = depthOf();
      return { colour: colourT, depth: z ? z.device_s ?? null : null, keep: () => {   // copied in the tick the two times were read
        const picture = h('canvas', { width: canvas.width, height: canvas.height });
        picture.getContext('2d').drawImage(canvas, 0, 0);
        return { picture, colourT, z };
      } };
    });
    const blob = await new Promise((done) => picture.toBlob(done, 'image/jpeg', 0.92));
    if (!blob) throw new Error('The colour picture could not be copied from the live view.');
    const url = await new Promise((done, fail) => { const r = new FileReader(); r.onload = () => done(r.result); r.onerror = () => fail(r.error); r.readAsDataURL(blob); });
    const d = tools.camera_detector && typeof v.detections === 'function' ? v.detections() : null;
    // the depth image as the live view has it (millimetres, 16UC1, little-endian as the browser holds it): a copy, sent as it is
    return { url, body: { encoding: 'jpeg', width: picture.width, height: picture.height, data: url.slice(url.indexOf(',') + 1), captured_at_ns: Date.now() * 1e6,
      camera_boxes: d && d.seen ? d.boxes : null, camera_model_sha256: d && d.seen ? (d.modelSha256 || null) : null, color_device_ns: ns(colourT),
      depth: z ? { encoding: '16UC1', width: z.width, height: z.height, device_ns: ns(z.device_s), data: base64(new Uint8Array(z.u16.buffer, z.u16.byteOffset, z.u16.byteLength)) } : null } };
  }
  async function hold(patience = 0) {   // `patience`: how many more seconds to wait for the live view's first colour picture (a drawer restored open comes before it)
    S.holding = true; S.holdError = null; draw();
    try {
      const { url, body } = await snapshot();
      S.held = await post(`units/${enc}/model/frames`, body);
      S.image = url;
      S.res = null; S.fres = null; S.err = null; S.calls = [];
      if (label) label.reset();
    } catch (e) {
      if (e.noPicture && patience > 0 && S.open) { await new Promise((done) => setTimeout(done, 1000)); return hold(patience - 1); }
      S.held = null; S.holdError = /^too_large/.test(String(e.message)) ? `The frame and its depth are too large to upload (the limit is ${(tools.frame_upload_limit_bytes / 1048576).toFixed(0)} MiB). Switch the Depth or Image stream to a smaller size, then hold the frame again.` : plain(e);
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
  async function findIn3d(mode) {
    S.busy = true; S.err = null; draw();
    try {
      S.fres = await post(`units/${enc}/model/find3d`, { frame: S.held.frame.id, label: labels()[0], model: S.model, mode, people_checked: S.ticked });
      if (S.fres.spend) S.spend = S.fres.spend;
      S.calls = (await api(`units/${enc}/model/calls?frame=${encodeURIComponent(S.held.frame.id)}`)).calls;
    } catch (e) { S.fres = null; S.err = plain(e); }
    S.busy = false; draw();
  }
  const go = (mode) => (find() ? findIn3d(mode) : ask(mode));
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

  const tabBtn = (id, text, selected) => h('button', { role: 'tab', type: 'button', id: `ask-tab-${id}`, 'aria-selected': String(selected), 'aria-controls': 'ask-panel', tabindex: selected ? '0' : '-1' }, text);
  const tabs = h('div', { class: 'ask-tabs', role: 'tablist', 'aria-label': 'Tools' }, tabBtn('compare', 'Compare', true), has3d ? tabBtn('find', 'Find in 3D', false) : null, hasLabel ? tabBtn('label', 'Label', false) : null,
    (has3d ? NOT_YET : ['Find in 3D', ...NOT_YET]).map((n) => h('button', { role: 'tab', type: 'button', 'aria-selected': 'false', 'aria-disabled': 'true', tabindex: '-1', class: 'ask-soon', title: 'Not built yet' }, n, h('small', null, ' coming'))));
  const panel = h('div', { class: 'ask-tp', id: 'ask-panel', role: 'tabpanel', 'aria-labelledby': 'ask-tab-compare' }, figure, form, outcome, callsBox, label ? label.el : null);
  function pick(tab, user) {
    if (S.busy) return;
    S.tab = tab; S.err = null;
    for (const id of ['compare', 'find', 'label']) { const t = tabs.querySelector(`#ask-tab-${id}`); if (t) { t.setAttribute('aria-selected', String(id === tab)); t.tabIndex = id === tab ? 0 : -1; } }
    panel.setAttribute('aria-labelledby', `ask-tab-${tab}`);
    drawer.dataset.tab = tab;
    draw();
    if (tab === 'label') label.refresh();
    if (user) tabs.querySelector(`#ask-tab-${tab}`).focus();
  }
  tabs.addEventListener('click', (e) => { const t = e.target.closest('[role=tab]:not([aria-disabled])'); if (t) pick(t.id.replace('ask-tab-', ''), false); });
  tabs.addEventListener('keydown', (e) => {
    const live = [...tabs.querySelectorAll('[role=tab]:not([aria-disabled])')], i = live.indexOf(document.activeElement);
    if (i < 0 || !['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    pick(live[e.key === 'Home' ? 0 : e.key === 'End' ? live.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : live.length - 1)) % live.length].id.replace('ask-tab-', ''), true);
  });
  const close = h('button', { class: 'ui-btn ask-close', type: 'button', id: 'ask-close' }, 'Close');
  close.addEventListener('click', () => setOpen(false, true));
  put(drawer, h('div', { class: 'ask-dh' }, h('h2', { id: 'ask-h' }, 'Ask a model'), h('span', { class: 'mono ask-unit' }, unit.label), close), tabs, panel);
  main.append(drawer);
  document.body.append(rec);
  toolbar.append(button);
  draw();
  let saved = null;
  try { saved = localStorage.getItem(STORE); } catch (e) { /* storage may be off */ }
  if (saved === 'open') setOpen(true, false);
}
