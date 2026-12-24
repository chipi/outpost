// The unit page's views of an on-camera detector and of a colour camera (the operator's answers 10 and 11 of 2026-12-23): the detections beside the model that made them, and the pixel footprint
// and blur of a colour image. The API computes every number (`POST /units/{label}/detections-view`, `GET /units/{label}/camera-view`); this draws what it answered, each value marked source,
// measured, derived, assumed or not measured. What the page does itself is a display transform: a number in a unit it was given in, a corner of a box scaled to the picture it is drawn on, and
// the viewer's own multiply of the API's metre coefficient by a depth (CONTRACT.md "The pixel footprint"). The two-camera comparison is not built: a sensor's views are about that sensor only.
import { h, put } from './common.js';
import { svg, tagged, factLink, kv, krow } from './sensorviews.js';

const px = (v, d = 1) => `${v.toFixed(d)} px`;
const mdist = (v) => `${v.toFixed(2)} m`;
const err = (mmv) => `± ${mmv < 100 ? mmv.toFixed(1) : mmv.toFixed(0)} mm`;
const signed = (v) => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(2)}`;
const sentence = (t) => (t ? `${t.charAt(0).toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t) ? '' : '.'}` : '');   // the API's reasons are fragments: shown as sentences
const WINDOW_S = 10;   // the detections the viewer keeps for the flicker, in seconds

// ---- an OAK unit's detections: each box beside the width it should have, its two distances, its margin over the camera's threshold, the flicker, and the picture the network sees
export function detectionsView({ unit, viewer, api, post, learnBox, right, caps, offered, settings }) {
  const box = h('section', { class: 'u-sec', id: 'detections-view', hidden: true });
  right.insertBefore(box, right.children[1] || null);
  const widths = new Map();   // class -> the width in metres the operator typed; page state, kept for this page only, and a class with none has no expected width
  const fields = new Map();   // class -> its input, made once so a redraw never takes the focus from a field
  const widthBox = h('div', { id: 'det-widths' });
  const modelBox = h('div', { id: 'det-model' });
  const boxesBox = h('div', { id: 'det-boxes' });
  const chartBox = h('div', { id: 'det-chart' });
  const flickerBox = h('div', { id: 'det-flicker' });
  const pictureBox = h('div', { id: 'det-picture' });
  const status = h('p', { class: 'muted', id: 'det-status', role: 'status' }, 'Waiting for the reader\'s numbers.');   // a section never shows a heading with nothing under it
  const picture = h('canvas', { id: 'model-picture', class: 'model-pic', role: 'img', 'aria-label': 'The picture the network reads' });
  const over = svg('svg', { class: 'model-over', id: 'model-over', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  const labels = h('div', { class: 'model-labels', 'aria-hidden': 'true' });   // the box widths as page text over the picture, not SVG text scaled up: crisp at any size
  const pictureWrap = h('div', { class: 'model-wrap', hidden: true }, picture, over, labels);
  const path = `units/${encodeURIComponent(unit.label)}/detections-view`;
  let asking = false, answered = false;

  const thresholdSetting = () => (settings() || []).find((s) => s.term === 'threshold');

  function modelRows() {
    const c = caps() || {}, sha = c['model.sha256'], th = thresholdSetting(), inp = c['model.input_px'];
    put(modelBox, kv(
      krow('model-name', 'Model', c['model.name'] ? String(c['model.name']) : 'not named', tagged(c['model.name'] ? 'device' : 'not-measured')),
      sha ? h('div', { class: 'krow', 'data-k': 'model-sha' }, h('dt', null, 'Checksum'), h('dd', { class: 'n', title: sha }, sha.slice(0, 12), h('span', { class: 'chips' }, tagged('device'))))
        : krow('model-sha', 'Checksum', 'not named', tagged('not-measured')),
      krow('model-threshold', 'Threshold', th ? String(th.value) : 'not known', tagged(th ? 'device' : 'not-measured')),
      krow('model-input', 'Model input', inp ? `${inp[0]} × ${inp[1]} px` : 'not known yet', tagged(inp ? 'device' : 'not-measured'))),
    h('p', { class: 'muted' }, sha ? 'The model is named by its checksum: the same checksum is the same network. It comes from the reader (the channel\'s metadata and a recording\'s header carry it too).'
      : 'The reader names no checksum for this model, so nothing says which network made the boxes.'));
  }

  let widthKey = '';
  function widthFields(labels) {
    if (labels.join('\n') === widthKey) return;   // the fields are drawn once for a set of classes: a redraw would take the focus from the one being typed in
    widthKey = labels.join('\n');
    for (const l of labels) {
      if (fields.has(l)) continue;
      const input = h('input', { type: 'number', min: '0.01', max: '100', step: '0.01', class: 'ui-input det-w', id: `det-w-${fields.size}`, 'data-class': l, placeholder: 'none', 'aria-label': `Width of a ${l} in metres` });
      input.addEventListener('input', () => { const v = parseFloat(input.value); if (v > 0) widths.set(l, v); else widths.delete(l); chip(l); });
      fields.set(l, { input, chip: h('span', { class: 'chips' }) });
      chip(l);
    }
    put(widthBox, [...fields].map(([l, f]) => h('div', { class: 'fieldrow', 'data-k': `w-${l}` }, h('label', { for: f.input.id }, l), h('span', { class: 'n' }, f.input, ' m', f.chip))));
  }
  function chip(l) { fields.get(l).chip.replaceChildren(tagged(widths.has(l) ? 'assumed' : 'not-measured')); }

  function boxRows(a) {
    return a.boxes.map((b) => {
      const e = b.expected, bs = b.by_size, bd = b.by_depth, m = b.margin;
      return h('div', { class: 'det-box', 'data-box': b.index, 'data-class': b.label }, h('h3', null, `${b.label} ${b.confidence.toFixed(2)}`),
        kv(krow('width', 'Drawn', px(b.width_px, 0), tagged('measured')),
          e.state === 'ok' ? krow('expected', 'Expected', px(e.width_px), tagged('derived')) : krow('expected', 'Expected', 'none', tagged('not-measured')),
          e.state === 'ok' ? krow('ratio', 'Ratio', e.ratio.toFixed(2), tagged('derived')) : null,
          bs.state === 'ok' ? krow('by-size', 'By size', `${mdist(bs.z_m)} ${err(bs.error_mm)}`, tagged('derived')) : krow('by-size', 'By size', 'none', tagged('not-measured')),
          bd.state === 'ok' ? krow('by-depth', 'By depth', `${mdist(bd.z_m)} ${err(bd.error_mm)}`, tagged('source'))
            : bd.state === 'beyond_claim' ? krow('by-depth', 'By depth', mdist(bd.z_m), tagged('measured')) : krow('by-depth', 'By depth', 'none', tagged('not-measured')),
          m.state === 'given' ? krow('margin', 'Margin', signed(m.value), tagged('derived'), m.near ? tagged('near', 'near') : null) : krow('margin', 'Margin', 'not known', tagged('not-measured')),
          krow('model-width', 'In model', px(b.model_width_px, 0), tagged(a.model.label === 'measured' ? 'derived' : 'assumed'))),
        e.state !== 'ok' ? h('p', { class: 'muted' }, sentence(e.why)) : null, bd.state === 'beyond_claim' ? h('p', { class: 'muted' }, sentence(bd.why)) : null);
    });
  }

  // the box's width against its depth: the expected curve for each width typed, a dot for each box that has a distance (its own width, from the API's `boxes`)
  function chart(a) {
    const W = 260, H = 130, L = 34, T = 8, B = 18, R = 6, zmax = 6, wmax = Math.max(60, ...a.boxes.map((b) => b.width_px), ...a.curves.flatMap((c) => c.points.map((p) => p[1])).filter((v) => v < 400));
    const X = (z) => L + (z / zmax) * (W - L - R), Y = (w) => H - B - (Math.min(w, wmax) / wmax) * (H - T - B);
    const g = svg('svg', { viewBox: `0 0 ${W} ${H}`, id: 'det-chart-svg', class: 'zone-svg', role: 'img', 'aria-label': 'Box width in pixels against depth in metres: the expected curve for each width typed and a dot for each box' });
    g.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${L} ${T}V${H - B}H${W - R}`, class: 'sz-axes' }));
    for (const z of [0, 2, 4, 6]) { const t = svg('text', { x: X(z), y: H - 4, class: 'sz-t', 'text-anchor': z === 0 ? 'start' : z === 6 ? 'end' : 'middle' }); t.textContent = `${z} m`; g.append(t); }
    for (const w of [0, Math.round(wmax / 2), Math.round(wmax)]) { const t = svg('text', { x: 2, y: Y(w) + 3, class: 'sz-t' }); t.textContent = String(w); g.append(t); }
    a.curves.forEach((c, i) => g.append(svg('path', { d: c.points.map((p, j) => `${j ? 'L' : 'M'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join(''), class: `det-curve det-curve-${i % 3}`, 'data-object': c.object_m })));
    for (const b of a.boxes) if (b.distance_m !== null) g.append(svg('circle', { cx: X(b.distance_m), cy: Y(b.width_px), r: 3.5, class: 'sz-dot', 'data-box': b.index }));
    return g;
  }

  function flicker(a) {
    const f = a.flicker;
    if (f.state !== 'measured') return [kv(krow('flicker', 'Appearing and vanishing', 'not measured', tagged('not-measured'))), h('p', { class: 'muted', id: 'det-flicker-why' }, sentence(f.why))];
    const names = Object.keys(f.classes);
    return [kv(krow('flicker-window', 'Window', `${f.window_s.toFixed(1)} s`, tagged('measured')), krow('flicker-frames', 'Messages', String(f.frames), tagged('measured')),
      ...names.slice(0, 4).map((k) => krow(`flicker-${k}`, k, `${f.classes[k].appeared} on, ${f.classes[k].vanished} off`, tagged('derived'))),
      names.length > 4 ? krow('flicker-total', 'All classes', `${f.total.appeared} on, ${f.total.vanished} off`, tagged('derived')) : null),
      h('p', { class: 'muted' }, 'A box that comes and goes is one near the camera\'s threshold. ', sentence(f.why))];
  }

  function paintPicture(a, snap) {
    const src = viewer.modelPictureCanvas();
    pictureWrap.hidden = !src;
    if (!src) {
      put(pictureBox, h('p', { class: 'muted', id: 'det-picture-off' }, 'The picture the network reads is off: switch the model_input stream on under Streams (it is off until you do). It is the colour image shrunk to the model\'s input size.'), pictureWrap);
      return;
    }
    if (picture.width !== src.width || picture.height !== src.height) { picture.width = src.width; picture.height = src.height; }
    picture.getContext('2d').drawImage(src, 0, 0);
    over.setAttribute('viewBox', `0 0 ${src.width} ${src.height}`);
    // a corner of a box in the colour image's pixels, scaled to the picture it is drawn on: the same box in the model's picture, with its width there from the API
    const sx = snap && snap.width ? src.width / snap.width : 0, sy = snap && snap.height ? src.height / snap.height : 0;
    const boxes = snap ? snap.boxes : [];
    over.replaceChildren(...boxes.map((b, i) => svg('rect', { x: b.x0 * sx, y: b.y0 * sy, width: (b.x1 - b.x0) * sx, height: (b.y1 - b.y0) * sy, class: 'model-box', 'data-box': i })));
    labels.replaceChildren(...boxes.map((b, i) => h('span', { class: 'model-t', style: `left:${((b.x0 * sx) / src.width) * 100}%;top:${((b.y0 * sy) / src.height) * 100}%` }, a && a.boxes[i] ? `${a.boxes[i].model_width_px.toFixed(0)} px` : '')));
    put(pictureBox, h('p', { class: 'muted', id: 'det-picture-size' }, `The network reads ${src.width} × ${src.height} px: a box is ${a ? a.model.scale.toFixed(2) : '?'} of its colour width here (${a ? a.model.label : ''}). ${a && a.model.shape ? sentence(a.model.shape.why) : ''}`), pictureWrap,
      h('p', { class: 'muted', id: 'det-region-why' }, 'The depth region the camera took each distance from is not published by the camera, so it cannot be drawn.'));
  }

  async function ask() {
    if (asking) return;
    asking = true;
    try {
      const snap = viewer.detections();
      const c = caps() || {}, th = thresholdSetting();
      const colour = (offered() || []).find((o) => o.kind === 'image' && o.name !== 'model_input');
      const width = snap && snap.width ? snap.width : colour ? colour.width : null;
      const height = snap && snap.width ? snap.height || null : colour && colour.height ? colour.height : null;   // the height of the same image the width is of
      const boxes = snap ? snap.boxes.map((b) => ({ label: b.label, confidence: b.confidence ?? 0, distance_m: b.distance_m, x0: b.x0, y0: b.y0, x1: b.x1, y1: b.y1 })) : [];
      const calib = viewer.colourCalibration ? viewer.colourCalibration() : null;
      const history = snap ? snap.history.slice(-300).map(([t, bs]) => [+(t - snap.clock).toFixed(3), bs.map((b) => ({ label: b.label, confidence: b.confidence ?? 0 }))]) : [];
      const body = { ...(width ? { width } : {}), ...(height ? { height } : {}), ...(calib && calib.width === width ? { fx: calib.fx } : {}), ...(th ? { threshold: +th.value } : {}), object_m: Object.fromEntries(widths),
        boxes, history, ...(Array.isArray(c['model.input_px']) ? { model_px: c['model.input_px'] } : {}) };
      const a = await post(path, body);
      box.hidden = learnBox.hidden = !a.available;
      if (!a.available) return;
      answered = true;
      modelRows();
      const seen = [...new Set([...boxes.map((b) => b.label), ...widths.keys()])].sort();
      widthFields(seen);
      const running = !!snap && snap.width > 0;
      status.hidden = running;
      put(status, running ? '' : 'The detections stream is off or has sent nothing yet: switch it on under Streams.');
      put(boxesBox, running ? (a.boxes.length ? boxRows(a) : h('p', { class: 'muted', id: 'det-none' }, 'No box above the camera\'s threshold in the latest message.')) : []);
      put(chartBox, a.boxes.length || a.curves.length ? [h('h3', null, 'Box width against depth'), chart(a), h('p', { class: 'muted' }, 'A curve is the width a box of one typed object width should have at each depth; a dot is a box: its width and the distance the depth image gave it. A dot off its curve means the width is not that, or the box is not the whole object.')] : []);
      put(flickerBox, flicker(a));
      paintPicture(a, snap);
      const x = a.crossing[0];
      put(learnBox, h('h3', null, 'Boxes, widths and distances'),
        h('p', { class: 'muted', id: 'det-learn' }, `A box's width falls as one over the distance: for an object ${x.object_m} m wide it is ${a.examples.map((e) => `${px(e.width_px, 0)} at ${e.z_m} m`).join(', ')} (nominal focal length ${px(a.f.px)}, ${a.f.label}).`),
        kv(krow('f', 'Focal length', px(a.f.px), tagged(a.f.label)), krow('maker', 'Depth error claimed', `${a.maker.pct} % below ${mdist(4)}`, tagged('source')), krow('dw', 'Box edge off by', px(a.dw.px, 0), tagged('assumed')),
          ...a.crossing.map((c, i) => krow(`cross-${i}`, 'Size and depth agree at', mdist(c.z_m), tagged('derived')))),
        h('p', { class: 'muted', id: 'det-cross-note' }, a.crossing.map((c, i) => `${i ? '; ' : ''}for a ${c.object_m} m object`).join('') + '.'), h('p', { class: 'muted facts' }, 'Fact: ', factLink(a.maker)), h('p', { class: 'muted' }, 'Nearer than that distance the box\'s size gives the smaller error, if the width is exactly known; farther, the depth image does. The maker gives no accuracy for a box: the edge error is assumed.'));
    } catch (e) { put(status, e.message); } finally { asking = false; }
  }

  put(box, h('h2', null, 'Boxes now ', h('small', null, 'the camera\'s detections')), status, modelBox, h('h3', null, 'Object widths'),
    h('p', { class: 'muted' }, 'Type the width of an object of each class to see the width its box should have. A width you type is assumed: nothing here measured it.'), widthBox, boxesBox, chartBox, h('h3', null, 'Flicker'), flickerBox, h('h3', null, 'The network\'s picture'), pictureBox);
  const timer = setInterval(ask, 1000);
  ask();
  return { tick: ask, destroy() { clearInterval(timer); }, get answered() { return answered; } };
}

// ---- a colour camera's image: the patch of scene one pixel covers (hovering the colour image reads it at the depth under the pointer) and the blur an assumed speed makes in the frame's exposure
export function cameraView({ unit, viewer, api, right, learnBox, offered }) {
  const box = h('section', { class: 'u-sec', id: 'camera-view', hidden: true });
  right.insertBefore(box, right.children[1] || null);
  const dist = h('input', { type: 'number', min: '0.1', max: '100', step: '0.1', value: '2', class: 'ui-input det-w', id: 'cam-distance', 'aria-label': 'Distance in metres where there is no depth' });
  const speed = h('input', { type: 'number', min: '0.01', max: '10', step: '0.05', value: '0.5', class: 'ui-input det-w', id: 'cam-speed', 'aria-label': 'Speed across the view in metres a second' });
  const rows = h('div', { id: 'cam-rows' }, h('p', { class: 'muted', id: 'cam-waiting' }, 'Waiting for the colour stream and the reader\'s numbers.'));   // a section never shows a heading with nothing under it
  const note = h('div', { id: 'cam-note' });
  let asking = false, pending = false, lastKey = '';
  const colourStream = () => (offered() || []).find((o) => o.kind === 'image' && o.name !== 'model_input');

  async function ask(force = false) {
    const colour = colourStream();
    if (!colour) return;
    if (asking) { pending = pending || force; return; }   // a change made while an answer is on its way is asked again when it lands: its own ask would otherwise be lost
    const calib = viewer.colourCalibration ? viewer.colourCalibration() : null;
    const width = calib && calib.width ? calib.width : colour.width;
    const stats = viewer.stats && viewer.stats.streams && viewer.stats.streams[colour.name];
    const exposure = stats && typeof stats.exposure_us === 'number' ? stats.exposure_us : null;
    const q = new URLSearchParams({ width: String(width), ...(calib && calib.fx ? { fx: String(calib.fx) } : {}), ...(exposure !== null ? { exposure_us: String(exposure) } : {}),
      speed_mps: speed.value || '0.5', distance_m: dist.value || '2' });
    const key = q.toString();
    if (!force && key === lastKey) return;
    asking = true;
    lastKey = key;
    try {
      const a = await api(`units/${encodeURIComponent(unit.label)}/camera-view?${q}`);
      box.hidden = learnBox.hidden = !a.available;
      if (!a.available) return;
      viewer.setPixelFootprint({ mm_per_m: a.footprint.mm_per_m, f_text: `f ${a.f.px.toFixed(1)} px`, f_label: a.f.label, fallback_m: a.footprint.at ? a.footprint.at.z_m : a.fallback.z_m, fallback_label: 'assumed' });
      const typing = document.activeElement === dist || document.activeElement === speed;   // a redraw would take the focus from the field: the numbers are drawn when it is let go
      const fp = (v) => (v < 10 ? `${v.toFixed(2)} mm` : v < 1000 ? `${v.toFixed(1)} mm` : `${(v / 1000).toFixed(2)} m`);
      if (typing && !force) return;
      const field = (k, text, input, unitText) => h('div', { class: 'fieldrow', 'data-k': k }, h('label', { for: input.id }, text), h('span', { class: 'n' }, input, ` ${unitText}`, h('span', { class: 'chips' }, tagged('assumed'))));
      put(rows, kv(krow('f', 'Focal length', px(a.f.px), tagged(a.f.label)), a.f.nominal ? krow('f-nominal', 'Nominal f', px(a.f.nominal.px), tagged(a.f.nominal.label)) : null, krow('foot1', 'Pixel at 1 m', fp(a.footprint.mm_per_m), tagged('derived'))),
        field('distance', 'Distance without depth', dist, 'm'),
        kv(a.footprint.at ? krow('foot-at', `Pixel at ${mdist(a.footprint.at.z_m)}`, fp(a.footprint.at.mm), tagged('derived')) : null,
          a.exposure.state === 'given' ? krow('exposure', 'Exposure', `${(a.exposure.us / 1000).toFixed(a.exposure.us < 10000 ? 2 : 1)} ms`, tagged('measured')) : krow('exposure', 'Exposure', 'not given', tagged('not-measured'))),
        field('speed', 'Speed across the view', speed, 'm/s'),
        kv(a.blur.state === 'ok' ? krow('blur', `Blur at ${mdist(a.blur.z_m)}`, px(a.blur.px), tagged('derived')) : krow('blur', 'Blur', 'not given', tagged('not-measured'))));
      put(note, h('p', { class: 'muted', id: 'cam-from-set' }, 'The footprint at your distance and the blur are derived from the distance you set.'), h('p', { class: 'muted' }, `Focal length: ${a.f.why}.`), h('p', { class: 'muted' }, a.blur.state === 'ok' ? `Blur: ${a.blur.why}.` : `Blur: ${a.blur.why}. ${a.exposure.why.charAt(0).toUpperCase()}${a.exposure.why.slice(1)}.`));
      put(learnBox, h('h3', null, 'Pixels and blur'),
        h('p', { class: 'muted', id: 'cam-learn' }, `One pixel covers more of the scene with distance: ${a.footprint.examples.map((e) => `${fp(e.mm)} at ${e.z_m} m`).join(', ')} for this stream (${a.width_px} px wide). Motion blur is the speed times the exposure over what a pixel covers: it is smaller for a coarser pixel.`),
        a.f.hfov_deg ? h('p', { class: 'muted facts' }, 'Fact: ', factLink(a.f.hfov_deg)) : a.f.focal_mm ? h('p', { class: 'muted facts' }, 'Fact: ', factLink(a.f.focal_mm)) : null);
    } catch (e) { lastKey = ''; put(rows, h('p', { class: 'error', id: 'cam-why' }, e.message)); box.hidden = false; } finally {   // lastKey cleared: the next tick asks again, as the scan view does
      asking = false;
      if (pending) { pending = false; ask(true); }
    }
  }
  for (const f of [dist, speed]) f.addEventListener('change', () => ask(true));
  put(box, h('h2', null, 'Pixels and blur ', h('small', null, 'hover the colour image')), rows, note);
  const timer = setInterval(() => ask(), 1000);
  ask();
  return { tick: ask, destroy() { clearInterval(timer); if (viewer.setPixelFootprint) viewer.setPixelFootprint(null); } };
}
