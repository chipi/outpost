// The unit page's views of a time-of-flight unit and of an inertial one (the operator's answers 8 and 9 of 2026-12-23). The API computes every number (`GET /units/{label}/tof-view`, `GET` and
// `POST /units/{label}/imu-view`); this draws what it answered, with each value marked source, measured, assumed or not measured, and a panel with nothing to show says what it needs.
import { h, put, link } from './common.js';

const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.append(...kids); return e; };
const tagged = (k, words) => h('span', { class: 'tag how', 'data-tag': k }, words ?? k.replace('-', ' '));
const factLink = (e) => link(e.key, e.source, true);
const mm = (v) => (v === null || v === undefined ? 'none' : v >= 1000 ? `${(v / 1000).toFixed(2)} m` : `${v < 100 ? v.toFixed(1) : v.toFixed(0)} mm`);
const mm1 = (v) => `${v.toFixed(1)} mm`;
const deg = (v, d = 2) => `${v.toFixed(d)}°`;
const noData = (panel, needs) => h('p', { class: 'muted nodata', 'data-panel': panel }, tagged('not-measured'), ' no data: needs ', needs);
const row = (k, title, value, ...tags) => h('div', { class: 'mrow', 'data-k': k }, h('div', { class: 'mrow-top' }, h('span', null, title), h('span', { class: 'n' }, value, ' ', ...tags)));

// ---- a time-of-flight unit: the zones now (a top view of one row at each zone's footprint, the range now against the maker), the camera beside it, and what the lesson says
export function tofView({ unit, viewer, api, learnBox, right }) {
  const zoneBox = h('section', { class: 'u-sec', id: 'zone-view', hidden: true });
  const camBox = h('section', { class: 'u-sec', id: 'zone-camera', hidden: true });
  right.insertBefore(zoneBox, right.children[1] || null);
  right.insertBefore(camBox, zoneBox.nextSibling);
  let lastKey = '', asking = false, cam = null, camViewer = null, camAspect = null, camAnswer = null, camKey = '';
  const path = (q) => `units/${encodeURIComponent(unit.label)}/tof-view${q}`;

  function topView(a) {
    const r = a.row, W = 260, H = 150, far = Math.max(1000, Math.ceil(Math.max(...r.zones.filter((z) => z.valid).map((z) => z.d_mm), 1) / 500) * 500) * 1.1, half = far * Math.tan((a.grid.fov_deg.value / 2) * Math.PI / 180);
    const X = (v) => W / 2 + (v / half) * (W / 2 - 4), Y = (d) => 10 + (d / far) * (H - 22);
    const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, id: 'zone-top', class: 'zone-svg', role: 'img', 'aria-label': `Top view of row ${r.index + 1} of the zone grid: each zone at its distance, as wide as its footprint there` });
    box.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${W / 2} 6L${X(-half)} ${H - 12}M${W / 2} 6L${X(half)} ${H - 12}`, class: 'sz-axes' }));
    for (const z of r.zones) {
      if (!z.valid) { box.append(svg('path', { d: `M${X((z.i - 3.5) * (half / 4.5) * 0.45) - 5} 8l10 8m0 -8l-10 8`, class: 'zone-none', 'data-zone': z.zone })); continue; }
      const w = Math.max(2, (z.width_mm / half) * (W / 2 - 4));
      box.append(svg('rect', { x: X(z.centre_mm) - w / 2, y: Y(z.d_mm) - 5, width: w, height: 10, class: 'zone-foot', 'data-zone': z.zone, 'data-d': z.d_mm }));
    }
    const t = svg('text', { x: 4, y: H - 3, class: 'sz-t' }); t.textContent = `depth to ${mm(far)}`;
    box.append(t);
    return box;
  }
  function rangeBar(a) {
    const W = 260, H = 64, top = Math.max(...a.range_now.maker.map((m) => m.mm)) * 1.08, X = (v) => 6 + (v / top) * (W - 12);
    const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, id: 'zone-range', class: 'zone-svg', role: 'img', 'aria-label': 'The range now against the maker\'s ranges for white, grey and sunlit targets' });
    box.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${X(0)} 30H${X(top)}`, class: 'sz-axes' }));
    a.range_now.maker.forEach((m, i) => {
      box.append(svg('path', { d: `M${X(m.mm)} 20V40`, class: 'sz-cross', 'data-maker': m.id }));
      const t = svg('text', { x: X(m.mm), y: i % 2 ? 54 : 14, class: 'sz-t', 'text-anchor': 'middle' }); t.textContent = `${m.mm}`;
      box.append(t);
    });
    const n = a.now;
    if (n && n.farthest_mm !== null) {
      box.append(svg('rect', { x: X(n.nearest_mm), y: 26, width: Math.max(2, X(n.farthest_mm) - X(n.nearest_mm)), height: 8, class: 'zone-now', 'data-now': '' }), svg('circle', { cx: X(n.farthest_mm), cy: 30, r: 4, class: 'sz-dot' }));
    }
    return box;
  }
  function paint(a) {
    if (!a.available) { zoneBox.hidden = camBox.hidden = true; learnBox.hidden = true; return; }
    zoneBox.hidden = camBox.hidden = learnBox.hidden = false;
    const n = a.now;
    put(zoneBox, h('h2', null, 'Zones now ', h('small', null, 'one row, to scale')),
      a.row ? [topView(a), h('p', { class: 'muted', id: 'zone-row' }, `Row ${a.row.index + 1} of ${a.grid.per_side}${a.row.chosen === 'nearest' ? ' (the nearest zone\'s)' : ''}: each zone at its measured distance, as wide as its footprint there `, tagged('measured'), `; a zone with no distance is a cross at the top.`)]
        : h('p', { class: 'muted', id: 'zone-row' }, 'No frame yet: the zones are drawn when the depth stream runs.'),
      h('h3', null, 'Range now against the maker'), rangeBar(a),
      n && n.valid ? row('now', 'Nearest and farthest zone', `${mm(n.nearest_mm)} to ${mm(n.farthest_mm)}`, tagged('measured')) : row('now', 'Nearest and farthest zone', 'none', tagged('not-measured')),
      h('p', { class: 'muted', id: 'zone-ranges' }, a.range_now.maker.map((m) => [`${m.what}: ${m.mm} mm `, tagged('source'), ' ']),
        `The maker's figures are for the datasheet's conditions: the farthest zone now is not the range of this room. A grey target keeps ${(a.range_now.keep_gray * 100).toFixed(0)} % of the dark white range, 5 klux of ambient light ${(a.range_now.keep_ambient * 100).toFixed(0)} %.`),
      h('p', { class: 'muted', id: 'zone-status' }, tagged('not-measured'), ' per-zone status: ', a.range_now.zone_status.why));
  }
  function learn(a) {
    if (!a.available) return;
    put(learnBox, h('h3', null, 'Zones and footprints'),
      h('p', { class: 'muted', id: 'zone-foot' }, `A zone covers ${a.grid.step_deg} degrees of the ${a.grid.fov_deg.value} degree field (`, factLink(a.grid.fov_deg), ' ', tagged('source'), `), so its footprint is ${mm1(a.footprint.per_m_mm)} wide at 1 m and grows in a straight line with the distance `, tagged('derived'), ':'),
      h('ul', { id: 'zone-examples' }, a.footprint.examples.map((e) => h('li', { 'data-d': e.d_m }, `${e.d_m} m: ${mm1(e.mm)}`))),
      h('p', { class: 'muted', id: 'zone-object' }, `An object ${a.object.width_mm} mm wide `, tagged('assumed'), ` fills ${(a.object.fill_at_1m * 100).toFixed(0)} % of a zone at 1 m: the zone reports a mix of it and what is behind it.`));
  }
  async function ask() {
    const g = viewer && viewer.depthGrid && viewer.depthGrid();
    const zones = g && g.width === 8 && g.height === 8 ? g.mm.join(',') : null;
    const key = `${zones || ''}|${camAspect || ''}`;
    if (asking || key === lastKey) return;
    asking = true;
    lastKey = key;
    try {
      const a = await api(path(zones ? `?zones=${zones}${camAspect ? `&aspect=${camAspect.toFixed(4)}` : ''}` : ''));
      paint(a);
      if (!learnBox.dataset.done) { learn(a); learnBox.dataset.done = '1'; }
      paintCamera(a);
    } catch (e) { lastKey = ''; put(zoneBox, h('p', { class: 'error', id: 'zone-why' }, e.message)); zoneBox.hidden = false; } finally { asking = false; }
  }

  // ---- the camera beside the sensor: its own reader's colour image with the zone grid laid over it, from the mount recorded on this unit
  async function paintCamera(a) {
    if (!a.available) return;
    const c = a.camera;
    if (c.state !== 'ok') {
      if (camKey !== c.state) { camKey = c.state; if (camViewer) { camViewer.destroy(); camViewer = null; } put(camBox, h('h2', null, 'Camera beside it'), h('p', { class: 'muted', id: 'zone-camera-state', 'data-state': c.state }, tagged('not-measured'), ' ', c.why)); }
      return;
    }
    camAnswer = c;
    if (!cam) {
      cam = h('div', { class: 'zone-cam', id: 'zone-cam' });
      const live = await api(`units/${encodeURIComponent(c.unit)}/live`).catch(() => null);
      const reader = live && live.reader;
      put(camBox, h('h2', null, 'Camera beside it ', h('small', null, c.unit)),
        reader && reader.ws ? cam : h('p', { class: 'muted', id: 'zone-camera-state', 'data-state': 'no_reader' }, tagged('not-measured'), ` no reader has ${c.unit}: its image is not drawn here.`),
        h('p', { class: 'muted', id: 'zone-mount' }, `Mount: ${c.mount.offset_mm.map((v) => `${v}`).join(', ')} mm, yaw ${c.mount.yaw_deg}°, pitch ${c.mount.pitch_deg}° `, tagged(c.mount.source), ` recorded ${c.mount.recorded}. `, c.mount.why, '. ', c.orientation, '.'),
        h('p', { class: 'muted', id: 'zone-cam-note' }, `${c.note}. Field of view `, factLink(c.fov_deg), ' ', tagged('source'), `. An object 50 mm wide fills a part of one zone, and the zone reports a mix: the grid shows what each zone covers.`));
      if (reader && reader.ws) {
        const { mount, live: liveSource } = await import('../lib/viewer/viewer.js');
        camViewer = mount(cam, { source: liveSource(reader.ws), chrome: false });
        window.camViewer = camViewer;
      }
      return;
    }
    drawGrid(c);
  }
  function drawGrid(c) {
    const stage = cam && cam.querySelector('.vw-panel[data-rank="1"] .vw-stage');
    const canvas = stage && stage.querySelector('canvas');
    if (!canvas || !canvas.width) return;
    const aspect = canvas.width / canvas.height;
    if (Math.abs(aspect - (camAspect || 0)) > 1e-3) { camAspect = aspect; lastKey = ''; return; }
    let over = stage.querySelector('svg.zone-grid');
    if (!over) { over = svg('svg', { class: 'zone-grid', viewBox: `0 0 1 ${1}`, preserveAspectRatio: 'none', 'aria-label': 'The zone grid over the camera image' }); stage.append(over); stage.style.position = 'relative'; }
    over.replaceChildren(...c.quads.filter((q) => q.pts).map((q) => svg('polygon', { points: q.pts.map((p) => `${p[0]},${p[1]}`).join(' '), class: q.outside ? 'zone-quad out' : 'zone-quad', 'data-zone': q.zone })));
    over.dataset.zones = String(c.quads.filter((q) => q.pts && !q.outside).length);
  }
  const timer = setInterval(() => { ask(); if (camAnswer) drawGrid(camAnswer); }, 1000);
  ask();
  return { tick: ask, destroy() { clearInterval(timer); if (camViewer) camViewer.destroy(); } };
}

// ---- an inertial unit: the window the operator marks as still, its drift, bias and noise, the gravity check, the saturation and the orientation beside the raw integration. A unit whose stream cannot
// reach the reader yet shows each panel's "no data: needs ..." and the maker's figures.
const PANEL_TITLES = { drift: 'Drift of the integrated angle', bias: 'Bias and noise of a still window', gravity: 'Gravity at rest', noise_bias: 'Noise against bias', fusion: 'Orientation beside the raw integration', saturation: 'Rate against the range' };
const AXIS = { x: 'sz-along', y: 'sz-across', z: 'sz-cross' };

function plot(id, label, series, W = 260, H = 130) {
  const all = series.flatMap((s) => s.points), tmax = Math.max(...all.map((p) => p[0]), 1e-9), lo = Math.min(0, ...all.map((p) => p[1])), hi = Math.max(1e-9, ...all.map((p) => p[1]));
  const L = 30, T = 8, B = 16, R = 6, X = (t) => L + (t / tmax) * (W - L - R), Y = (v) => H - B - ((v - lo) / (hi - lo)) * (H - T - B);
  const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, id, class: 'zone-svg', role: 'img', 'aria-label': label });
  box.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${L} ${Y(0)}H${W - R}`, class: 'sz-axes' }));
  for (const s of series) box.append(svg('path', { d: s.points.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join(''), class: `${s.cls} imu-line`, 'data-line': s.name, ...(s.dash ? { 'stroke-dasharray': '4 3' } : {}) }));
  for (const [v, y] of [[hi, T + 4], [lo, H - B]]) { const t = svg('text', { x: 2, y, class: 'sz-t' }); t.textContent = `${v.toFixed(Math.abs(v) < 10 ? 2 : 0)}\u00b0`; box.append(t); }
  const t = svg('text', { x: W - R, y: H - 3, class: 'sz-t', 'text-anchor': 'end' }); t.textContent = `${tmax.toFixed(1)} s`;
  box.append(t);
  return box;
}

export function imuView({ unit, viewer, api, post, learnBox, right }) {
  const box = h('section', { class: 'u-sec', id: 'imu-view', hidden: true });
  right.insertBefore(box, right.children[1] || null);
  const status = h('p', { class: 'muted', id: 'imu-status', role: 'status' }, 'Hold the unit still, press Start, then End: the window between is used. The Workshop cannot tell that the unit was still.');
  const startBtn = h('button', { class: 'ui-btn', type: 'button', id: 'imu-start' }, 'Start still window');
  const lastBtn = h('button', { class: 'ui-btn', type: 'button', id: 'imu-last' }, 'Use the last 10 s');
  const results = h('div', { id: 'imu-results' });
  let marked = null, answer = null;
  const path = `units/${encodeURIComponent(unit.label)}/imu-view`;

  function paintStatic(a) {
    box.hidden = learnBox.hidden = !a.available;
    if (!a.available) return;
    const live = !!viewer;
    put(box, h('h2', null, 'Held still ', h('small', null, 'the operator marks the window')),
      live ? [h('div', { class: 'toolbar' }, startBtn, lastBtn), status, results] : '',
      !live ? Object.entries(a.panels).map(([k, p]) => noData(k, p.needs)) : '');
    if (live) put(results, Object.entries(a.panels).map(([k, p]) => noData(k, p.needs)));   // until a window is marked every panel says what it needs
    put(learnBox, h('h3', null, 'Bias, noise and fusion'),
      h('p', { class: 'muted', id: 'imu-assumed' }, 'A gyro reads a rate, so a bias adds up as bias times time. No maker of the sensors read states a zero rate offset, so the bias is ', tagged('assumed'), ` at ${a.assumed.bias_dps.value} deg/s: `,
        a.assumed.errors.map((e) => `${e.deg.toFixed(e.deg < 10 ? 1 : 0)}\u00b0 in ${e.t_s} s`).join(', '), '.'),
      a.maker_fusion ? h('p', { class: 'muted', id: 'imu-maker' }, 'The maker\'s rotation vector error is ', `${a.maker_fusion.rot_dyn_deg.value}\u00b0 dynamic`, ' ', tagged('source'), ' (', factLink(a.maker_fusion.rot_dyn_deg), `), typical ${a.maker_fusion.rot_typ_deg.value}\u00b0; the raw integration at the assumed bias passes it after ${a.maker_fusion.t_cross_s.toFixed(0)} s and the typical after ${a.maker_fusion.t_cross_typ_s.toFixed(0)} s; the game rotation vector's drift of ${a.maker_fusion.drift_fused_dpm.value}\u00b0 a minute would need ${a.maker_fusion.t_game_s.toFixed(0)} s `, tagged('derived'), '. The maker\'s figures are its own simulation.') : '',
      a.ev3 ? h('p', { class: 'muted', id: 'imu-ev3' }, `LEGO states ${a.ev3.accuracy_deg.value}\u00b0 within ${a.ev3.span_deg.value}\u00b0 and no drift rate `, tagged('source'), `: at the assumed bias that is used up in ${a.ev3.budget_s.toFixed(0)} s `, tagged('derived'), '. ', a.ev3.why, ' ', tagged('not-measured'), ' time since reset: no data, needs ', a.ev3.time_since_reset.needs, '.') : '',
      live ? '' : h('div', { id: 'imu-learn-panels' }, Object.entries(a.panels).map(([k, p]) => h('div', { 'data-panel-title': k }, h('b', null, PANEL_TITLES[k], ' '), noData(k, p.needs)))));
  }
  function paintWindow(a) {
    const w = a.window, b = a.bias.headline, g = a.gravity, s = a.saturation, f = a.fusion;
    const ax = (n) => ({ name: n, cls: AXIS[n], points: a.drift.axes[n].points });
    put(results,
      row('window', 'Window', `${w.seconds.toFixed(1)} s, ${w.n} samples, ${w.rate_hz.toFixed(0)} Hz`, tagged('measured')),
      h('h3', null, PANEL_TITLES.drift), plot('imu-drift', 'The integrated angle of each axis over the window, with the assumed bias as a dashed line', [ax('x'), ax('y'), ax('z'), { name: 'assumed', cls: 'imu-assumed', points: a.drift.assumed_line, dash: true }]),
      h('p', { class: 'muted' }, 'x, y and z in their colours; dashed: the assumed ', `${a.assumed.bias_dps.value} deg/s `, tagged('assumed'), '. A still unit with a steady bias is a straight line from zero.'),
      row('bias', `Bias, axis ${b.axis}`, `${b.mean_dps.toFixed(3)} \u00b0/s \u00b1 ${b.std_dps.toFixed(3)}`, tagged('measured')),
      row('error', 'Angle error after 1 min and 10 min', `${deg(b.error_1min_deg, 1)} and ${deg(b.error_10min_deg, 0)}`, tagged('measured')),
      row('walk', 'Noise alone after 1 min', deg(b.walk_1min_deg, 3), tagged('measured')),
      row('noise-bias', 'Bias outdoes noise after', a.noise_bias.bias_dominates_after_s === null ? 'never' : `${a.noise_bias.bias_dominates_after_s.toFixed(3)} s`, tagged('measured')),
      row('gravity', 'Mean |acceleration|', `${g.mean_ms2.toFixed(3)} m/s\u00b2, ${g.deviation_pct >= 0 ? '+' : ''}${g.deviation_pct.toFixed(2)} % from ${g.expected_ms2.value}`, tagged('measured'), tagged('source', 'gravity: source')),
      h('p', { class: g.level === 'warning' ? 'error' : 'muted', id: 'imu-gravity-note', 'data-level': g.level }, `${g.level === 'ok' ? 'ok' : 'warning'}: ${g.note} (flag beyond ${g.tolerance_pct.value} %, `, tagged('assumed'), ').'),
      s.range_dps ? row('saturation', 'Largest rate against the range', `${s.max_abs_dps.toFixed(1)} of ${s.range_dps.value} \u00b0/s`, tagged('measured'), tagged('source')) : row('saturation', 'Largest rate seen', `${s.max_abs_dps.toFixed(1)} \u00b0/s`, tagged('measured')),
      s.range_dps ? (s.reached ? h('p', { class: 'error', id: 'imu-saturated' }, `The rate reached the range in ${s.samples_at_range} samples: those stretches are not integrated as if they were true.`) : '') : h('p', { class: 'muted', id: 'imu-range-why' }, tagged('not-measured'), ' range: ', s.why),
      h('h3', null, PANEL_TITLES.fusion),
      f.state === 'data' ? [plot('imu-fusion', 'The angle turned: the unit\'s orientation and its gyro added up', [{ name: 'raw', cls: 'sz-along', points: f.raw }, { name: 'orientation', cls: 'sz-across', points: f.orientation }]),
        row('fusion', 'Apart after the window', deg(f.separation_deg, 2), tagged('measured')), h('p', { class: 'muted' }, f.what, '.')] : noData('fusion', f.needs));
    status.textContent = `Window of ${w.seconds.toFixed(1)} s, ${w.n} samples, drawn.`;
  }
  async function useWindow(t0, t1) {
    let samples = viewer.imuSamples(t0, t1);
    if (!samples || samples.length < 2) { status.textContent = 'Too few samples in that window: wait for the stream (the unit\'s imu stream must be running) and try again.'; return; }
    samples = samples.slice(-6000).map((s) => s.map((v, i) => (i === 0 ? +v.toFixed(4) : +v.toFixed(6))));
    try { answer = await post(path, { samples }); paintWindow(answer); } catch (e) { status.textContent = e.message; status.classList.add('error'); }
  }
  startBtn.addEventListener('click', async () => {
    if (marked === null) {
      const c = viewer && viewer.imuClock();
      if (c === null || c === undefined) { status.textContent = 'No imu samples yet: switch the imu stream on under Streams, with the unit held still.'; return; }
      marked = c; startBtn.textContent = 'End the window and use it'; status.textContent = 'Window started: hold the unit still.';
    } else {
      const t0 = marked; marked = null; startBtn.textContent = 'Start still window';
      await useWindow(t0, viewer.imuClock());
    }
  });
  lastBtn.addEventListener('click', async () => { const c = viewer && viewer.imuClock(); if (c === null || c === undefined) { status.textContent = 'No imu samples yet: switch the imu stream on under Streams.'; return; } marked = null; startBtn.textContent = 'Start still window'; await useWindow(c - 10, c); });
  api(path).then(paintStatic).catch((e) => put(box, h('p', { class: 'error', id: 'imu-why' }, e.message), (box.hidden = false)));
  return { destroy() {} };
}
