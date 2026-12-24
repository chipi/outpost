// The unit page's views of a time-of-flight unit and of an inertial one (the operator's answers 8 and 9 of 2026-12-23). The API computes every number (`GET /units/{label}/tof-view`, `GET` and
// `POST /units/{label}/imu-view`); this draws what it answered, with each value marked source, measured, assumed or not measured, and a panel with nothing to show says what it needs.
// A number is a label on the left and its value on the right, as The Moment pane has them, with its chip after the value, never inside a sentence.
import { h, put, link, table } from './common.js';

const NS = 'http://www.w3.org/2000/svg';
export const svg = (tag, attrs = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.append(...kids); return e; };
export const tagged = (k, words) => h('span', { class: 'tag how', 'data-tag': k }, words ?? k.replace('-', ' '));
export const factLink = (e) => link(e.key, e.source, true);
export const mm = (v) => (v === null || v === undefined ? 'none' : v >= 1000 ? `${(v / 1000).toFixed(2)} m` : `${v < 100 ? v.toFixed(1) : v.toFixed(0)} mm`);
const mm1 = (v) => `${v.toFixed(1)} mm`;
const deg = (v, d = 2) => `${v.toFixed(d)}°`;
export const kv = (...rows) => h('dl', { class: 'kv kvx' }, rows);
export const krow = (k, label, value, ...chips) => h('div', { class: 'krow', 'data-k': k }, h('dt', null, label), h('dd', { class: 'n' }, value, chips.length ? h('span', { class: 'chips' }, ...chips) : null));
export const noData = (panel, title, needs) => h('div', { class: 'panel-none', 'data-panel': panel }, kv(krow(`np-${panel}`, title, 'no data', tagged('not-measured'))), h('p', { class: 'muted' }, 'no data: needs ', needs));

// ---- a time-of-flight unit: the zones now (a top view of one row at each zone's footprint, the range now against the maker), the camera beside it, and what the lesson says
export function tofView({ unit, viewer, api, learnBox, right }) {
  const zoneBox = h('section', { class: 'u-sec', id: 'zone-view', hidden: true });
  const camBox = h('section', { class: 'u-sec', id: 'zone-camera', hidden: true });
  right.insertBefore(zoneBox, right.children[1] || null);
  right.insertBefore(camBox, zoneBox.nextSibling);
  let lastKey = '', asking = false, cam = null, camViewer = null, camAspect = null, camAnswer = null, camKey = '';
  const path = (q) => `units/${encodeURIComponent(unit.label)}/tof-view${q}`;

  function topView(a) {
    const r = a.row, W = 260, H = 120, far = Math.max(1000, Math.ceil(Math.max(...r.zones.filter((z) => z.valid).map((z) => z.d_mm), 1) / 500) * 500) * 1.1, half = far * Math.tan((a.grid.fov_deg.value / 2) * Math.PI / 180);
    const X = (v) => W / 2 + (v / half) * (W / 2 - 4), Y = (d) => 10 + (d / far) * (H - 22);
    const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, id: 'zone-top', class: 'zone-svg', role: 'img', 'aria-label': `Top view of row ${r.index + 1} of the zone grid: each zone at its distance, as wide as its footprint there` });
    box.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${W / 2} 6L${X(-half)} ${H - 12}M${W / 2} 6L${X(half)} ${H - 12}`, class: 'sz-axes' }));
    for (const z of r.zones) {
      if (!z.valid) {   // a zone with no distance: a cross on its own ray (its column's angle, from the grid's size and step) a third of the way down, inside the wedge
        const n = a.grid.per_side, d = far * 0.3, cx = X(d * Math.tan(((z.i - (n - 1) / 2) * a.grid.step_deg * Math.PI) / 180)), cy = Y(d);
        box.append(svg('path', { d: `M${cx - 5} ${cy - 5}l10 10m0 -10l-10 10`, class: 'zone-none', 'data-zone': z.zone, 'data-col': z.i }));
        continue;
      }
      const w = Math.max(2, (z.width_mm / half) * (W / 2 - 4));
      box.append(svg('rect', { x: X(z.centre_mm) - w / 2, y: Y(z.d_mm) - 5, width: w, height: 10, class: 'zone-foot', 'data-zone': z.zone, 'data-d': z.d_mm }));
    }
    const t = svg('text', { x: 4, y: H - 3, class: 'sz-t' }); t.textContent = `depth to ${mm(far)}`;
    box.append(t);
    return box;
  }
  // one axis in millimetres with ticks and numbers under it, the maker's three ranges as marks on it (numbers above, all on one line) and the measured nearest-to-farthest span as a band on it
  function rangeBar(a) {
    const maker = a.range_now.maker, W = 260, H = 76, ax = 38, top = Math.ceil((Math.max(...maker.map((m) => m.mm), (a.now && a.now.farthest_mm) || 0) * 1.05) / 1000) * 1000, X = (v) => 8 + (v / top) * (W - 16);
    const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, id: 'zone-range', class: 'zone-svg', role: 'img', 'aria-label': 'The distance now, from the nearest to the farthest zone, on an axis in millimetres with the maker\'s three ranges marked' });
    box.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${X(0)} ${ax}H${X(top)}`, class: 'sz-axes' }));
    for (let v = 0; v <= top; v += 1000) {
      box.append(svg('path', { d: `M${X(v)} ${ax}v5`, class: 'sz-axes', 'data-tick': v }));
      const t = svg('text', { x: X(v), y: ax + 17, class: 'sz-t', 'text-anchor': v === 0 ? 'start' : v === top ? 'end' : 'middle' }); t.textContent = String(v);
      box.append(t);
    }
    const unitText = svg('text', { x: W - 8, y: H - 3, class: 'sz-t', 'text-anchor': 'end' }); unitText.textContent = 'mm';
    const title = svg('text', { x: 8, y: H - 3, class: 'sz-t' }); title.textContent = 'band: now, marks: maker';
    box.append(unitText, title);
    const n = a.now;
    if (n && n.farthest_mm !== null) box.append(svg('rect', { x: X(n.nearest_mm), y: ax - 5, width: Math.max(2, X(n.farthest_mm) - X(n.nearest_mm)), height: 10, class: 'zone-now', 'data-now': '' }));
    for (const m of maker) {
      box.append(svg('path', { d: `M${X(m.mm)} ${ax - 14}l4 6h-8z`, class: 'zone-mark', 'data-maker': m.id }));
      const t = svg('text', { x: X(m.mm), y: ax - 18, class: 'sz-t', 'text-anchor': 'middle' }); t.textContent = String(+m.mm.toFixed(0));
      box.append(t);
    }
    return box;
  }
  function paint(a) {
    if (!a.available) { zoneBox.hidden = camBox.hidden = true; learnBox.hidden = true; return; }
    zoneBox.hidden = camBox.hidden = learnBox.hidden = false;
    const n = a.now;
    put(zoneBox, h('h2', null, 'Zones now ', h('small', null, 'one row, to scale')),
      a.row ? [topView(a), h('div', { id: 'zone-row' }, kv(krow('row', 'Row', `${a.row.index + 1} of ${a.grid.per_side}`, tagged('measured')),
        krow('width-equal-angle', 'Equal angle', `${a.footprint.mapping.equal_angle.inner_per_m_mm.toFixed(1)} to ${mm1(a.footprint.mapping.equal_angle.edge_per_m_mm)}`, tagged('assumed')),
        krow('width-rectilinear', 'Rectilinear', mm1(a.footprint.mapping.rectilinear.per_m_mm), tagged('assumed'))),
        h('p', { class: 'muted' }, `Row ${a.row.index + 1} of ${a.grid.per_side}: ${a.row.chosen === 'nearest' ? 'the row with the nearest zone' : 'the row asked for'}. Each zone is at its measured distance. Its width is assumed: the maker does not give how the zones map to angle, so the row is drawn equal in angle (the edge zones wider), the mapping the maker's 65 degree diagonal is nearer to (a hint, not a proof); a rectilinear view would make every zone the same width, as the Rectilinear line gives. At 1 m the widths above are the innermost to the outermost zone if equal in angle, and every zone if rectilinear. A zone with no distance is a cross at the top.`))]
        : h('p', { class: 'muted', id: 'zone-row' }, 'No frame yet: the zones are drawn when the depth stream runs.'),
      h('h3', null, 'Range now against the maker'), rangeBar(a),
      kv(n && n.valid ? krow('now', 'Nearest to farthest', `${mm(n.nearest_mm)} to ${mm(n.farthest_mm)}`, tagged('measured')) : krow('now', 'Nearest to farthest', 'none', tagged('not-measured'))),
      h('div', { id: 'zone-ranges' },
        table(['Target', 'Light', 'Range', 'Source'], a.range_now.maker.map((m) => [m.target, m.light, `${+m.mm.toFixed(0)} mm`, tagged('source')])),
        h('p', { class: 'muted facts' }, 'Facts: ', a.range_now.maker.map((m, i) => [i ? ', ' : '', factLink(m)])),
        h('p', { class: 'muted' }, `The maker's figures are for the datasheet's conditions: the farthest zone now is not the range of this room. A grey target keeps ${(a.range_now.keep_gray * 100).toFixed(0)} % of the dark white range, 5 klux of ambient light ${(a.range_now.keep_ambient * 100).toFixed(0)} %.`)),
      h('div', { id: 'zone-status' }, kv(krow('status', 'Per-zone status', 'not given', tagged('not-measured'))), h('p', { class: 'muted' }, a.range_now.zone_status.why)));
  }
  function learn(a) {
    if (!a.available) return;
    put(learnBox, h('h3', null, 'Zones and footprints'),
      h('p', { class: 'muted', id: 'zone-foot' }, `A zone covers ${a.grid.step_deg} degrees of the ${a.grid.fov_deg.value} degree field of view. The maker does not give how the zones map to angle, so the patch of a zone is between two assumptions. If the zones are equal in angle, a zone at the edge covers a wider patch than the innermost one: ${mm1(a.footprint.inner_per_m_mm)} for the innermost and ${mm1(a.footprint.edge_per_m_mm)} for the outermost at 1 m; if the view is rectilinear every zone is the average, ${mm1(a.footprint.per_m_mm)}. Each grows in a straight line with the distance:`),
      kv(krow('fov', 'Field of view', `${a.grid.fov_deg.value}°`, tagged('source')), krow('foot1', 'Average footprint at 1 m', mm1(a.footprint.per_m_mm), tagged('derived')), krow('foot1-inner', 'Innermost zone at 1 m, if equal in angle', mm1(a.footprint.inner_per_m_mm), tagged('derived')), krow('foot1-edge', 'Outermost zone at 1 m, if equal in angle', mm1(a.footprint.edge_per_m_mm), tagged('derived'))),
      h('p', { class: 'muted', id: 'zone-fov-check' }, `The maker's 65 degree diagonal would make the field ${a.footprint.fov_check.implied_deg.toFixed(1)} degrees a side for a rectilinear view, ${a.footprint.fov_check.gap_deg.toFixed(1)} more than the ${a.grid.fov_deg.value} the footprints use. The two disagree, so, if the view is rectilinear, the footprints are good to about ${a.footprint.fov_check.wider_pct.toFixed(0)} % on that account alone (this figure assumes the rectilinear mapping). The 65 degrees is nearer the equal-angle diagonal, ${a.footprint.fov_check.diag_equal_angle_deg.toFixed(1)}, than the rectilinear one, ${a.footprint.fov_check.diag_rectilinear_deg.toFixed(1)}.`),
      h('p', { class: 'muted facts' }, 'Fact: ', factLink(a.grid.fov_deg)),
      h('ul', { id: 'zone-examples' }, a.footprint.examples.map((e) => h('li', { 'data-d': e.d_m }, `${e.d_m} m: ${mm1(e.mm)} on average (${mm1(e.inner_mm)} for the innermost, ${mm1(e.edge_mm)} for the outermost)`))),
      h('div', { id: 'zone-object' }, kv(krow('object', 'Object width', `${a.object.width_mm} mm`, tagged('assumed')), krow('fill', 'Fills of a zone at 1 m', `${(a.object.fill_at_1m * 100).toFixed(0)} %`, tagged('derived'))),
        h('p', { class: 'muted' }, 'The zone reports a mix of the object and what is behind it.')));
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
      if (camKey !== c.state) { camKey = c.state; if (camViewer) { camViewer.destroy(); camViewer = null; } put(camBox, h('h2', null, 'Camera beside it'), kv(krow('camera', 'Camera', 'none', tagged('not-measured'))), h('p', { class: 'muted', id: 'zone-camera-state', 'data-state': c.state }, c.why)); }
      return;
    }
    camAnswer = c;
    if (!cam) {
      cam = h('div', { class: 'zone-cam', id: 'zone-cam' });
      const live = await api(`units/${encodeURIComponent(c.unit)}/live`).catch(() => null);
      const reader = live && live.reader;
      put(camBox, h('h2', null, 'Camera beside it ', h('small', null, c.unit)),
        reader && reader.ws ? cam : h('p', { class: 'muted', id: 'zone-camera-state', 'data-state': 'no_reader' }, `No reader has ${c.unit}: its image is not drawn here.`),
        h('div', { id: 'zone-mount' },
          kv(krow('mount', 'Mount offset', `${c.mount.offset_mm.join(', ')} mm`, tagged(c.mount.source)), krow('mount-angles', 'Mount angles', `yaw ${c.mount.yaw_deg}°, pitch ${c.mount.pitch_deg}°`, tagged(c.mount.source)),
            krow('recorded', 'Recorded', c.mount.recorded), krow('cfov', 'Camera field of view', `${c.fov_deg.value}°`, tagged('source'))),
          h('p', { class: 'muted facts' }, 'Fact: ', factLink(c.fov_deg)),
          h('p', { class: 'muted' }, c.mount.why, '. ', c.orientation, '. ', c.note, '. A zone with part of an object in it reports a mix: the grid shows what each zone covers.')));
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
    if (!over) { over = svg('svg', { class: 'zone-grid', viewBox: '0 0 1 1', preserveAspectRatio: 'none', 'aria-label': 'The zone grid over the camera image' }); stage.append(over); stage.style.position = 'relative'; }
    over.replaceChildren(...c.quads.filter((q) => q.pts).map((q) => svg('polygon', { points: q.pts.map((p) => `${p[0]},${p[1]}`).join(' '), class: q.outside ? 'zone-quad out' : 'zone-quad', 'data-zone': q.zone })));
    over.dataset.zones = String(c.quads.filter((q) => q.pts && !q.outside).length);
  }
  const timer = setInterval(() => { ask(); if (camAnswer) drawGrid(camAnswer); }, 1000);
  ask();
  return { tick: ask, destroy() { clearInterval(timer); if (camViewer) camViewer.destroy(); } };
}

// ---- an inertial unit: the window the operator marks as still, its drift, bias and noise, the gravity check, the saturation and the orientation beside the raw integration. The API judges the window
// first: a unit that turned has no bias, and a zero spread is no noise. A unit whose stream cannot reach the reader yet shows each panel's "no data: needs ..." and the maker's figures.
const PANEL_TITLES = { drift: 'Drift of the integrated angle', bias: 'Bias and noise of a still window', gravity: 'Gravity at rest', noise_bias: 'Noise against bias', fusion: 'Orientation beside the raw integration', saturation: 'Rate against the range' };
const AXIS = { x: 'sz-along', y: 'sz-across', z: 'sz-cross' };

function plot(id, label, series, W = 260, H = 130) {
  const all = series.flatMap((s) => s.points), tmax = Math.max(...all.map((p) => p[0]), 1e-9), lo = Math.min(0, ...all.map((p) => p[1])), hi = Math.max(1e-9, ...all.map((p) => p[1]));
  const L = 30, T = 8, B = 16, R = 6, X = (t) => L + (t / tmax) * (W - L - R), Y = (v) => H - B - ((v - lo) / (hi - lo)) * (H - T - B);
  const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, id, class: 'zone-svg', role: 'img', 'aria-label': label });
  box.append(svg('rect', { width: W, height: H, class: 'sz-bg' }), svg('path', { d: `M${L} ${Y(0)}H${W - R}`, class: 'sz-axes' }));
  for (const s of series) box.append(svg('path', { d: s.points.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join(''), class: `${s.cls} imu-line`, 'data-line': s.name, ...(s.dash ? { 'stroke-dasharray': '4 3' } : {}) }));
  for (const [v, y] of [[hi, T + 4], [lo, H - B]]) { const t = svg('text', { x: 2, y, class: 'sz-t' }); t.textContent = `${v.toFixed(Math.abs(v) < 10 ? 2 : 0)}°`; box.append(t); }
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
  let marked = null, panelsNow = null;
  const path = `units/${encodeURIComponent(unit.label)}/imu-view`;

  function paintStatic(a) {
    box.hidden = learnBox.hidden = !a.available;
    if (!a.available) return;
    const live = !!viewer;
    panelsNow = a.panels;
    const needs = () => Object.entries(a.panels).map(([k, p]) => noData(k, PANEL_TITLES[k], p.needs));
    put(box, h('h2', null, 'Held still ', h('small', null, 'the operator marks the window')), live ? [h('div', { class: 'toolbar' }, startBtn, lastBtn), status, results] : needs());
    if (live) put(results, needs());   // until a window is marked every panel says what it needs
    put(learnBox, h('h3', null, 'Bias, noise and fusion'),
      h('p', { class: 'muted', id: 'imu-assumed' }, 'A gyro reads a rate, so a bias adds up as bias times time. No maker of the sensors read states a zero rate offset, so the bias is assumed:'),
      kv(krow('assumed-bias', 'Assumed bias', `${a.assumed.bias_dps.value} °/s`, tagged('assumed')),
        ...a.assumed.errors.map((e) => krow(`assumed-${e.t_s}`, `Angle error after ${e.t_s} s`, `${e.deg.toFixed(e.deg < 10 ? 1 : 0)}°`, tagged('derived')))),
      a.maker_fusion ? h('div', { id: 'imu-maker' }, kv(krow('rot-dyn', 'Rotation vector error, dynamic', `${a.maker_fusion.rot_dyn_deg.value}°`, tagged('source')),
        krow('rot-typ', 'Rotation vector error, typical', `${a.maker_fusion.rot_typ_deg.value}°`, tagged('source')), krow('game', 'Game rotation vector drift', `${a.maker_fusion.drift_fused_dpm.value}° a minute`, tagged('source')),
        krow('t-cross', 'Raw integration reaches dynamic', `${a.maker_fusion.t_cross_s.toFixed(0)} s`, tagged('derived')), krow('t-cross-typ', 'and the typical', `${a.maker_fusion.t_cross_typ_s.toFixed(0)} s`, tagged('derived')),
        krow('t-game', 'Game rotation vector reaches dynamic, extrapolated in a straight line', `${a.maker_fusion.t_game_s.toFixed(0)} s`, tagged('derived'))), h('p', { class: 'muted facts' }, 'Fact: ', factLink(a.maker_fusion.rot_dyn_deg), '. The maker\'s figures are its own simulation.')) : '',
      a.ev3 ? h('div', { id: 'imu-ev3' }, kv(krow('ev3-acc', 'LEGO\'s angle accuracy', `${a.ev3.accuracy_deg.value}° within ${a.ev3.span_deg.value}°`, tagged('source')),
        krow('ev3-budget', 'Used up at the assumed bias after', `${a.ev3.budget_s.toFixed(0)} s`, tagged('derived')), krow('ev3-reset', 'Time since reset', 'no data', tagged('not-measured'))),
        h('p', { class: 'muted facts' }, 'Fact: ', factLink(a.ev3.accuracy_deg), '. ', a.ev3.why, ' Time since reset: no data, needs ', a.ev3.time_since_reset.needs, '.')) : '',
      live ? '' : h('div', { id: 'imu-learn-panels' }, needs()));
  }
  function paintWindow(a) {
    const w = a.window, b = a.bias, g = a.gravity, s = a.saturation, f = a.fusion, st = a.still;
    const ax = (n) => ({ name: n, cls: AXIS[n], points: a.drift.axes[n].points });
    const head = [kv(krow('window', 'Window', `${w.seconds.toFixed(1)} s`, tagged('measured')), krow('window-n', 'Samples', `${w.n}`, tagged('measured')), krow('window-rate', 'Sample rate', `${w.rate_hz.toFixed(0)} Hz`, tagged('measured')))];
    const stillNote = h('p', { class: st.is_still ? 'muted' : 'error', id: 'imu-still', 'data-still': String(st.is_still) }, st.verdict, ' ', st.is_still ? '' : '(limits: mean ', `${st.mean_limit_dps.value} and spread ${st.spread_limit_dps.value} deg/s, assumed).`);
    let still;
    if (!st.is_still) still = [h('p', { class: 'muted', id: 'imu-nobias' }, 'No bias, drift or noise is given for a window the unit turned in.')];
    else {
      const hd = b.headline;
      still = [
        h('h3', null, PANEL_TITLES.drift), plot('imu-drift', 'The integrated angle of each axis over the window, with the assumed bias as a dashed line', [ax('x'), ax('y'), ax('z'), { name: 'assumed', cls: 'imu-assumed', points: a.drift.assumed_line, dash: true }]),
        h('p', { class: 'muted' }, 'x, y and z in their colours; dashed: the assumed bias. A still unit with a steady bias is a straight line from zero.'),
        kv(krow('assumed', 'Assumed bias', `${a.assumed.bias_dps.value} °/s`, tagged('assumed')),
          krow('bias', `Bias, axis ${hd.axis}`, `${hd.mean_dps.toFixed(3)} °/s`, tagged('measured')),
          hd.noise_measurable ? krow('spread', 'Spread of the rate', `± ${hd.std_dps.toFixed(3)} °/s`, tagged('measured')) : krow('spread', 'Spread of the rate', 'none', tagged('not-measured')),
          krow('error', 'Angle error after 1 min', deg(hd.error_1min_deg, 1), tagged('derived')), krow('error10', 'and after 10 min', deg(hd.error_10min_deg, 0), tagged('derived')),
          hd.noise_measurable ? krow('walk', 'Noise alone after 1 min', deg(hd.walk_1min_deg, 3), tagged('derived')) : krow('walk', 'Noise alone after 1 min', 'not measurable', tagged('not-measured')),
          hd.noise_measurable ? krow('noise-bias', 'Bias outdoes noise after', a.noise_bias.bias_dominates_after_s === null ? 'never' : `${a.noise_bias.bias_dominates_after_s.toFixed(3)} s`, tagged('derived')) : krow('noise-bias', 'Bias outdoes noise after', 'not measurable', tagged('not-measured'))),
        h('p', { class: 'muted', id: 'imu-derived' }, 'Derived: ', hd.whys.error_1min_deg, '; the noise from the window\'s spread; when the bias outdoes the noise from both.'),
        hd.noise_measurable ? '' : h('p', { class: 'muted', id: 'imu-nonoise' }, hd.noise_why),
        kv(krow('gravity', 'Mean |acceleration|', `${g.mean_ms2.toFixed(3)} m/s\u00b2`, tagged('measured')), krow('gravity-dev', 'From standard gravity', `${g.deviation_pct >= 0 ? '+' : ''}${g.deviation_pct.toFixed(2)} %`, tagged('derived')), krow('gravity-std', 'Standard gravity', `${g.expected_ms2.value} m/s\u00b2`, tagged('source'))),
        h('p', { class: g.level === 'warning' ? 'error' : 'muted', id: 'imu-gravity-note', 'data-level': g.level }, `${g.level === 'ok' ? 'ok' : 'warning'}: ${g.note} (flag beyond ${g.tolerance_pct.value} %, assumed).`)];
    }
    put(results, head, stillNote, still,
      kv(s.range_dps ? krow('saturation', 'Largest rate', `${s.max_abs_dps.toFixed(1)} of ${s.range_dps.value} °/s`, tagged('measured'), tagged('source')) : krow('saturation', 'Largest rate seen', `${s.max_abs_dps.toFixed(1)} °/s`, tagged('measured'))),
      s.range_dps ? (s.reached ? h('p', { class: 'error', id: 'imu-saturated' }, `The rate reached the range in ${s.samples_at_range} samples: those stretches are not integrated as if they were true.`) : '') : h('p', { class: 'muted', id: 'imu-range-why' }, 'Range not measured: ', s.why),
      h('h3', null, PANEL_TITLES.fusion),
      f.state === 'data' ? [plot('imu-fusion', 'The angle turned: the unit\'s orientation and its gyro added up', [{ name: 'raw', cls: 'sz-along', points: f.raw }, { name: 'orientation', cls: 'sz-across', points: f.orientation }]),
        kv(krow('fusion', 'Apart after the window', deg(f.separation_deg, 2), tagged('measured'))), h('p', { class: 'muted' }, f.what, '.')] : noData('fusion', PANEL_TITLES.fusion, f.needs));
    status.textContent = `Window of ${w.seconds.toFixed(1)} s, ${w.n} samples, drawn.`;
  }
  async function useWindow(t0, t1) {
    let samples = viewer.imuSamples(t0, t1);
    if (!samples || samples.length < 2) { status.textContent = 'Too few samples in that window: wait for the stream (the unit\'s imu stream must be running) and try again.'; return; }
    status.classList.remove('error');
    status.textContent = 'Asking the Workshop about the window...';
    samples = samples.slice(-6000).map((s) => s.map((v, i) => (i === 0 ? +v.toFixed(4) : +v.toFixed(6))));
    try { paintWindow(await post(path, { samples })); } catch (e) { status.textContent = e.message; status.classList.add('error'); }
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
