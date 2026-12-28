// The LEGO sensors' views on a unit page (ADR-0042's amendment of 2026-12-23; the operator's mockups of the same day): the echo, proximity, light and touch views, drawn from the numbers the
// API's `lego-view` route gives (GET the page's facts, POST a window of the stream's readings). Nothing here computes a number or a mark: it draws what the API says, with the mark beside it
// (source, assumed, example, measured, derived, not measured), and keeps only what the operator keeps (a held reading, a typed number).
import { h, post, put } from './common.js';

const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}, ...kids) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k instanceof Node ? k : String(k));
  return e;
};

const MARKS = { source: 'source', assumed: 'assumed', example: 'example', measured: 'measured', derived: 'derived', not_measured: 'not measured' };
export const chip = (m, title) => h('span', { class: 'mk', 'data-mark': m.mark, title: title || m.why || MARKS[m.mark] }, MARKS[m.mark] || m.mark);
const num = (v, d = 1) => (typeof v === 'number' ? (Number.isInteger(v) ? String(v) : v.toFixed(d)) : '-');
// a marked number as text and its chip: `45 cm [source]`; a number nobody measured says so in words
const shown = (m, d = 1) => [m.value === null || m.value === undefined ? chip(m) : [h('b', { class: 'n' }, num(m.value, d), m.unit ? ` ${m.unit}` : ''), ' ', chip(m)]];
// a marked sentence (LEGO's own words) rather than a number
const quoted = (m) => (m.value === null ? [chip(m)] : [h('q', { class: 'lv-quote' }, m.value), ' ', chip(m)]);   // a number nobody measured is its chip alone, never the words and the chip
const row = (k, ...v) => h('div', { class: 'lv-row' }, h('span', { class: 'lv-k' }, k), h('span', { class: 'lv-v' }, v));
const card = (id, title, ...kids) => h('section', { class: 'lv-card', id, 'aria-label': title }, h('h3', null, title), kids);
const note = (...t) => h('p', { class: 'lv-note' }, t);
const lesson = (name, text, m) => h('p', { class: 'lv-lesson' }, h('b', null, `Lesson ${name}: `), text, m ? [' ', chip(m)] : null);

// the window the page sends: the viewer's last readings of this unit's stream, each as the row the API reads (`t` seconds as the driver received them)
const VALUE = { echo: 'distance', proximity: 'proximity', light: 'reflected', touch: 'pressed' };
function windowOf(viewer, topic, view, seconds = 4) {
  const all = viewer.readings(topic);
  const end = all.length ? all[all.length - 1].t : 0;
  return all.filter((r) => r.t >= end - seconds).map((r) => ({ t: r.t, valid: r.valid, ...(r.values[VALUE[view]] ? { [VALUE[view]]: r.values[VALUE[view]].value } : {}) }));
}
const lastSecond = (rows, key) => {
  const v = rows.filter((r) => r.valid && typeof r[key] === 'number' && r.t >= rows[rows.length - 1].t - 1).map((r) => r[key]);
  return v.length ? { value: +(v.reduce((a, b) => a + b, 0) / v.length).toFixed(3), spread: +(Math.max(...v) - Math.min(...v)).toFixed(3) } : null;
};

export function legoViews({ label, spec, viewer, topic }) {
  const view = spec.view;
  const root = h('div', { class: 'legov', id: 'lego-view', 'data-view': view });      // the reading and its picture: whole in the first screen
  const more = h('div', { class: 'legov', id: 'lego-more', 'data-view': view });      // what is worked out from it, under the view
  const state = { options: {}, kept: {} };
  let last = null, stopped = false, busy = false;
  const f = spec.facts;

  const input = (id, labelText, value, onChange, attrs = {}) => {
    const i = h('input', { type: 'number', id, class: 'ui-input lv-in', value, 'aria-label': labelText, step: 'any', ...attrs });
    i.addEventListener('input', () => { if (i.value !== '' && Number.isFinite(+i.value)) onChange(+i.value); });
    return i;
  };
  const keepBtn = (name, text) => {
    const b = h('button', { type: 'button', class: 'ui-btn lv-keep', 'data-keep': name }, text);
    b.addEventListener('click', () => {
      const rows = windowOf(viewer, topic, view, 1.5), v = lastSecond(rows, VALUE[view]);
      if (v) { state.kept[name] = v; paintKept(); refresh(); }
    });
    return b;
  };
  const kept = {};
  const keptOut = (name) => (kept[name] ??= h('output', { class: 'n lv-kept', 'data-kept': name }, 'not kept'));
  const paintKept = () => { for (const [n, o] of Object.entries(kept)) o.textContent = state.kept[n] ? `${num(state.kept[n].value)} % (spread ${num(state.kept[n].spread)})` : 'not kept'; };

  // ---- echo
  const echo = () => {
    const cone = h('div', { class: 'lv-fig', id: 'lv-cone' });
    const display = h('div', { id: 'lv-display' });
    const temp = h('div', { id: 'lv-temp' });
    const paint = (o) => {
      const angle = f.beam_angle_deg, dead = f.dead_zone_cm;
      const W = 560, H = 210, ox = 330, oy = H - 14, scale = (H - 30) / 3;     // 3 m up the page
      const half = angle.value ? (angle.value / 2) * Math.PI / 180 : null;
      const g = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': 'Top view of the sensor and where its receiver is sensitive' });
      if (half !== null) {
        const reach = 3 * scale;
        g.append(svg('path', { d: `M${ox} ${oy} L${ox - Math.min(ox - 4, reach * Math.tan(half))} ${oy - reach} L${ox + Math.min(ox - 4, reach * Math.tan(half))} ${oy - reach} Z`, fill: 'var(--accent-soft)', stroke: 'var(--accent-ring)' }));
        // the shape is the receiver's sensitivity width, not a sharp edge; the labels are in the left margin, clear of its edges, each led to its distance by a dashed line across the cone
        for (const c of f.cone) {
          const y = oy - c.distance_m * scale, w = Math.min(ox - 4, c.distance_m * scale * Math.tan(half));
          g.append(svg('line', { x1: ox - w, y1: y, x2: ox + w, y2: y, stroke: 'var(--accent-ring)', 'stroke-dasharray': '3 3' }), svg('text', { x: 8, y: y + 4, class: 't1', 'data-cone': c.distance_m }, `${c.distance_m} m: up to ${num(c.width_m)} m wide`));
        }
      }
      g.append(svg('line', { x1: ox, y1: oy, x2: ox, y2: oy - 3 * scale, stroke: 'var(--data-plan)', 'stroke-width': 2 }), svg('circle', { cx: ox, cy: oy, r: 5, fill: 'var(--data-plan)' }));
      if (typeof dead.value === 'number') g.append(svg('text', { x: ox - 22, y: oy - 1, class: 't1', 'text-anchor': 'end' }, `dead zone ${dead.value} cm`));
      if (o && o.reading) g.append(svg('circle', { cx: ox, cy: oy - Math.min(3, o.reading.cm.value / 100) * scale, r: 5, fill: 'var(--accent)', 'data-now': '' }));
      put(cone, g, half === null ? note('LEGO gives no beam angle for this sensor, so no cone is drawn: ', chip(angle), ` (${angle.why}).`)
        : note(`Up to about ${num(f.cone[0].width_m)} m wide at 1 m and ${num(f.cone[1].width_m)} m at 2.5 m: the ${angle.value}° is the receiver's sensitivity width at a level LEGO does not state, `, chip(angle), '. It is not a sharp edge, and the usable cone is narrower: the sent sound\'s pattern (not published) multiplies the receiver\'s. A narrow post may not be heard; a wall behind it is.'));
    };
    const side = (o) => {
      const r = o && o.reading;
      put(display, row('Distance', r ? [h('span', { class: 'lv-big n', id: 'lv-distance' }, r.lead, h('span', { class: 'lv-grey' }, r.grey), ' cm'), ' ', chip(r.cm)] : h('span', { class: 'muted' }, 'no reading')),
        r && r.inside_dead_zone ? row('', h('span', { class: 'lv-flag', id: 'lv-dead' }, 'inside the dead zone'), ' ', h('span', { class: 'muted' }, `under ${f.dead_zone_cm.value} cm the reading is not trusted`)) : null,
        row('Accuracy', ...shown(f.accuracy_cm)), row('Resolution', ...shown(f.resolution_cm)),
        note(r ? `Shown to the accuracy: the last digit is greyed, so the display does not claim more than the maker does. ` : '', `${o ? o.seen.valid : 0} of ${o ? o.seen.of : 0} readings in the window were valid. `, o && o.interval && o.interval.value !== null ? ['Delivered every ', h('b', { class: 'n' }, `${num(o.interval.value)} ms`), ' ', chip(o.interval), '.'] : ''));
      const t = o && o.temperature;
      put(temp, row('Air temperature', input('lv-temperature', 'Air temperature in degrees Celsius', state.options.temperature_c ?? 20, (v) => { state.options.temperature_c = v; refresh(); }), ' °C'),
        row('Speed of sound', ...(t ? shown(t.speed_m_s) : ['-'])), row('Assumed by the sensor', ...shown(f.speed_of_sound_m_s)),
        row('If it does not correct', ...(t ? [h('b', { class: 'n', id: 'lv-error' }, `${num(Math.abs(t.error_cm.value))} cm ${t.error_cm.value > 0 ? 'short' : t.error_cm.value < 0 ? 'long' : 'off'} at ${num(t.celsius, 0)} °C`), ' ', chip(t.error_cm)] : ['-'])),
        note('If the sensor does not correct for temperature, warm air makes it read short. ', t ? ['Whether it corrects: ', chip(t.corrects), ' ', t.corrects.why, '.'] : ''));
    };
    root.append(card('lv-p1', 'Where the receiver is sensitive', cone, lesson('echo-ranging', 'the 90° is a sensitivity width, up to 2 m wide at 1 m and 5 m at 2.5 m for the EV3; the usable cone is narrower.')),
      card('lv-p2', 'Distance to the accuracy', display, lesson('echo-ranging', 'absolute readings are good to about 1 cm; the 0.1 step lets small changes show, but not accurately (LEGO gives no unit for the 0.1: cm is inferred).')));
    more.append(card('lv-p3', 'Temperature', temp, lesson('echo-ranging', 'warm air moves the reading: 8.5 cm short at 2.5 m, 40 °C.')));
    return (o) => { paint(o); side(o); };
  };

  // ---- proximity
  const proximity = () => {
    const level = h('div', { id: 'lv-level' }), bench = h('div', { id: 'lv-bench' }), rate = h('div', { id: 'lv-rate' });
    const drawBench = () => {
      const b = f.bench, W = 460, H = 200, X = (d) => 36 + d * 4, Y = (v) => H - 26 - v * 150;
      const g = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': 'The reflected level against distance for a light and a dark target, from the lesson\'s model' });
      g.append(svg('line', { x1: 36, y1: H - 26, x2: W - 8, y2: H - 26, stroke: 'var(--line-strong)' }), svg('text', { x: W / 2, y: H - 6, class: 't1', 'text-anchor': 'middle' }, 'distance, cm (the model)'));
      b.targets.forEach((t, i) => {
        const pts = []; for (let d = 8; d <= 100; d += 2) pts.push(`${X(d).toFixed(1)},${Y(Math.min(1, (t.value / (d * d)) * 60) ).toFixed(1)}`);
        g.append(svg('polyline', { points: pts.join(' '), fill: 'none', stroke: i ? 'var(--data-plan)' : 'var(--accent)', 'stroke-width': 2, 'data-target': t.name }));
      });
      put(bench, g, note('A dark surface reads like a light one from ', h('b', { class: 'n' }, `${b.same_reading_distance_ratio}`), ' of the distance, in the lesson\'s model: ', b.targets.map((t) => [`${t.name} ${t.value} `, chip(t), ' ']), '.'),
        row('Measured points', ...shown(b.measured)));
    };
    const side = (o) => {
      const l = o && o.level;
      put(level, row('Proximity', l ? [h('span', { class: 'lv-big n', id: 'lv-proximity' }, num(l.value.value, 0)), ' ', h('span', { class: l.far_or_absent ? 'lv-flag' : 'lv-says', id: 'lv-says' }, l.says), ' ', chip(l.value)] : h('span', { class: 'muted' }, 'no reading')),
        note(`The value is a reflected level on a scale of ${num(f.scale.value && f.scale.value[0], 0)} to ${num(f.scale.value && f.scale.value[1], 0)}, not a distance, and ${num(f.undetected_value.value, 0)} also means "not detected", so it is drawn as "far or absent", not as a far distance. `, chip(f.undetected_value), ' ', `Nearer than about ${num(f.blind_range_cm.value, 0)} cm LEGO states no value. `, chip(f.blind_range_cm)));
      put(rate, row("Maker's interval", ...shown(f.interval_ms)), row('Delivered every', ...(o ? shown(o.interval) : ['-'])),
        row('Speed', input('lv-speed', 'Speed of the object in metres per second', state.options.speed_m_s ?? f.speed_m_s.value, (v) => { state.options.speed_m_s = v; refresh(); }), ' m/s ', chip(o ? o.speed_m_s : f.speed_m_s)),
        row('Moves between readings', ...(o ? shown(o.moved_mm.maker) : ['-'])), row('... as delivered', ...(o ? shown(o.moved_mm.delivered) : ['-'])),
        note(`The delivered interval is the driver's poll of the gate, not the sensor's own rate: the stream's rate is the path's, which nothing here measures for the sensor.`));
    };
    drawBench();
    root.append(card('lv-p1', 'A level, not a distance', level, lesson('ir-proximity', 'the proximity value is a level, not a distance, and 100 also means not detected.')),
      card('lv-p2', 'Light and dark targets', bench, lesson('ir-proximity', 'the same wall reads differently by colour.', f.bench.measured)));
    more.append(card('lv-p3', 'Reading rate', rate, lesson('ir-proximity', 'a new reading arrives every 50 ms, so an object moves 15 mm between two readings at an assumed 0.3 m/s.')));
    return side;
  };

  // ---- light
  const light = () => {
    const reflected = h('div', { id: 'lv-reflected' }), heights = h('div', { id: 'lv-heights' }), lights = h('div', { id: 'lv-lights' }), cal = h('div', { id: 'lv-cal' });
    const chart = (hts) => {
      const W = 460, H = 200, X = (mm) => 40 + ((mm - hts.curve[0].mm) / (hts.curve[hts.curve.length - 1].mm - hts.curve[0].mm)) * (W - 60), Y = (s) => H - 30 - (s / 100) * (H - 50);
      const g = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': 'The share of the light that comes back against the height above the surface, the lesson\'s idealised model' });
      g.append(svg('line', { x1: 40, y1: H - 30, x2: W - 10, y2: H - 30, stroke: 'var(--line-strong)' }), svg('polyline', { fill: 'none', stroke: 'var(--accent)', 'stroke-width': 2, 'stroke-dasharray': '5 4', points: hts.curve.map((p) => `${X(p.mm).toFixed(1)},${Y(p.share).toFixed(1)}`).join(' ') }));
      for (const [mm, s, id] of [[hts.a_mm.value, 100, 'a'], [hts.b_mm.value, hts.ideal_share.value, 'b']]) g.append(svg('circle', { cx: X(mm), cy: Y(s), r: 4, fill: 'var(--data-plan)', 'data-point': id }), svg('text', { x: X(mm), y: H - 12, class: 't1', 'text-anchor': 'middle' }, `${num(mm)} mm`));
      g.append(svg('text', { x: 54, y: 18, class: 't1' }, 'share of the light back, %'));
      return g;
    };
    const side = (o) => {
      const r = o && o.reflected;
      put(reflected, row('Reflected light', r ? [h('span', { class: 'lv-big n', id: 'lv-reflected-value' }, num(r.value.value, 0), ' %'), ' ', chip(r.value)] : h('span', { class: 'muted' }, 'no reflected reading: this sensor gives a colour number, not a level')),
        r ? row('Spread in the window', ...shown(r.spread)) : null,
        note('A reflected reading is the lamp\'s light that came back, not a distance: the same number comes from a near grey and a far white. The gate reads one mode, reflected light, so the ambient level is not read here. ', chip(f.ambient)));
      if (!o) return;
      const hts = o.heights;
      put(heights, chart(hts), row('Heights', ...shown(hts.a_mm), ' and ', ...shown(hts.b_mm)),
        row('Three times the height keeps', ...shown(hts.ideal_share), h('span', { class: 'muted' }, ' (the lesson\'s model, not a measurement)')),
        row('Measured', ...(hts.measured_share ? shown(hts.measured_share) : [h('span', { class: 'muted' }, 'keep a reading at each height')])),
        h('div', { class: 'lv-buttons' }, keepBtn('height_a', 'Keep at the first height'), keepOutWrap('height_a'), keepBtn('height_b', 'Keep at the second height'), keepOutWrap('height_b')));
      const l = o.lights;
      put(lights, row('LEGO kit says', ...quoted(f.kit_says)), row('LEGO help page says', ...quoted(f.help_says)),
        row('Lights on', keepBtn('lights_on', 'Keep lights on'), keepOutWrap('lights_on')), row('Lights off', keepBtn('lights_off', 'Keep lights off'), keepOutWrap('lights_off')),
        l ? [row('Difference', ...shown(l.difference), ' beyond ', ...shown(l.noise)), h('p', { class: 'lv-verdict', id: 'lv-lights-verdict' }, 'Agrees with ', l.agrees_with, '.'), note(l.note)] : note('Read one surface twice, the room\'s lights on and then off, and the difference is compared with each statement.'));
      const c = o.calibration;
      put(cal, row('Black', ...shown(c.black), keepBtn('black', 'Keep black'), keepOutWrap('black')), row('White', ...shown(c.white), keepBtn('white', 'Keep white'), keepOutWrap('white')),
        row('Surface', ...shown(c.surface), keepBtn('surface', 'Keep surface'), keepOutWrap('surface')), row('Calibrated', ...shown(c.calibrated)),
        row('Room light shift', input('lv-shift', 'Change of the room light, in percent of the scale', state.options.room_light_shift ?? c.room_light_shift.value, (v) => { state.options.room_light_shift = v; refresh(); }), ' % ', chip(c.room_light_shift)),
        row('Same surface, old references', ...shown(c.after_shift), ' ', h('span', { class: c.stale ? 'lv-flag' : 'lv-says', id: 'lv-stale' }, c.stale ? 'calibration is stale' : 'calibration holds')),
        row('Black read again', keepBtn('black_again', 'Read black again'), keepOutWrap('black_again'), c.black_again ? [' moved ', ...shown(c.black_again.moved), ' ', h('span', { class: c.black_again.stale ? 'lv-flag' : 'lv-says', id: 'lv-black-stale' }, c.black_again.stale ? 'stale' : 'unchanged')] : ''),
        note('A calibration is judged stale here only by reading the black reference again: the ambient reading that would flag it is not read.'));
      paintKept();
    };
    const keepOutWrap = (name) => keptOut(name);
    root.append(card('lv-p0', 'Reflected light', reflected), card('lv-p1', 'The same surface at two heights', heights, lesson('light-and-colour', 'three times the height is one part in nine of the light.')));
    more.append(h('div', { class: 'lv-two' }, card('lv-p2', 'Lights on, lights off', lights, lesson('light-and-colour', 'LEGO\'s kit and help page disagree about the room\'s light.')),
        card('lv-p3', 'Calibration', cal, lesson('light-and-colour', 'calibrating with a black and a white reference goes wrong when the light changes (50 becomes 65.6).'))));
    return side;
  };

  // ---- touch
  const touch = () => {
    const log = h('div', { id: 'lv-edges' }), pb = h('div', { id: 'lv-pb' }), deb = h('div', { id: 'lv-debounce' });
    const trace = (edges, example) => {
      const W = 460, H = 56, t1 = Math.max(100, ...edges.map((e) => e.t_ms)) * 1.05;
      const X = (t) => 12 + (t / t1) * (W - 24), lo = H - 16, hi = 8;
      let d = `M${X(0)} ${lo}`, y = lo;
      for (const e of edges) { d += ` L${X(e.t_ms)} ${y}`; y = e.to === 'closed' ? hi : lo; d += ` L${X(e.t_ms)} ${y}`; }
      d += ` L${W - 12} ${y}`;
      return svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': example ? 'The lesson\'s example press' : 'The polled state of the sensor' }, svg('path', { d, fill: 'none', stroke: example ? 'var(--data-plan)' : 'var(--accent)', 'stroke-width': 2 }),
        svg('text', { x: 12, y: H - 2, class: 't1' }, '0 ms'), svg('text', { x: W - 12, y: H - 2, class: 't1', 'text-anchor': 'end' }, `${Math.round(t1)} ms`));
    };
    const side = (o) => {
      if (!o) return;
      put(log, h('span', { class: 'lbl' }, 'The sensor as polled'), o.edges.length ? trace(o.edges) : null, o.edges.length ? h('ol', { class: 'lv-edges', id: 'lv-edge-list' }, o.edges.slice(-8).map((e) => h('li', { class: 'n' }, `${e.t_ms} ms  ${e.to}`))) : note('No change in this window: press the sensor.'),
        row('Polled every', ...shown(o.poll)), row('Bounce', ...shown(f.bounce)),
        note('The gate gives the sensor\'s state, polled: a bounce shorter than the poll cannot be seen, and LEGO gives no bounce time. The lesson\'s example press, 3 closings in 5 ms, is below. ', h('span', null, chip({ mark: 'example' }))),
        trace(f.example_press.map((e) => ({ t_ms: e.t_ms, to: e.to })), true));
      const p = o.pressed_bumped;
      put(pb, row('Tap', ...shown(p.tap_ms)), row('Program loop', input('lv-loop', 'Program loop in milliseconds', state.options.loop_ms ?? p.loop_ms.value, (v) => { state.options.loop_ms = v; refresh(); }), ' ms ', chip(p.loop_ms)),
        row('Pressed seen', ...shown(p.pressed_seen_pct)), row('Bumped kept', ...shown(p.bumped_kept_pct)), row('Edges in this window', h('b', { class: 'n' }, p.edges_in_log)),
        note('A press shorter than the program\'s loop is missed by Pressed and kept by Bumped. The Bumped memory is the EV3 software\'s: it is not read here.'));
      const d = o.debounce;
      const sel = h('select', { id: 'lv-window', class: 'ui-input', 'aria-label': 'Debounce window' }, [1, 5, 10, 20, 50].map((v) => h('option', { value: v, selected: v === (state.options.debounce_ms ?? d.window_ms.value) }, `${v} ms`)));
      sel.addEventListener('change', () => { state.options.debounce_ms = +sel.value; refresh(); });
      put(deb, row('Debounce window', sel, ' ', chip(d.window_ms)), row('Presses counted', h('b', { class: 'n', id: 'lv-counted' }, d.presses_counted)), row('Most press cycles a second', ...shown(d.most_cycles_per_s)),
        note('A window trades delay for a clean edge: closings nearer than the window are one press.'));
    };
    root.append(card('lv-p1', 'The edges of a press', log, lesson('touch', 'LEGO gives no bounce time, debounce or sample rate, so any count of presses depends on both.', f.bounce)),
      card('lv-p2', 'Pressed and Bumped against the edges', pb, lesson('touch', 'a press shorter than the program\'s loop is missed by Pressed and kept by Bumped.')));
    more.append(card('lv-p3', 'Debounce window', deb, lesson('touch', 'a debounce window trades delay for a clean edge.')));
    return side;
  };

  const paint = { echo, proximity, light, touch }[view]();
  more.append(h('p', { class: 'lv-legend', id: 'lv-legend' }, Object.entries(MARKS).map(([k, w]) => [h('span', { class: 'mk', 'data-mark': k }, w), ` ${spec.marks[k]}; `]), `readings are ${spec.poll}.`));

  async function refresh() {
    if (stopped || busy) return;
    busy = true;
    try {
      const rows = windowOf(viewer, topic, view);
      const out = await post(`units/${encodeURIComponent(label)}/lego-view`, { window: rows, ...state.options, ...state.kept });
      last = out;
      paint(out);
    } catch (e) { root.dataset.error = e.message; } finally { busy = false; }
  }
  paint(null);
  const timer = setInterval(refresh, 500);
  refresh();
  return { el: root, more, stop() { stopped = true; clearInterval(timer); }, get last() { return last; } };
}
