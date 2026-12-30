// A floor plan seen from above, small on a run's tile and large beside an answer: the scene's rooms, walls and furniture, the route driven, the things found.
// Positions are metres in the world frame (x right, y up); the drawing is in its own pixels (width x height), so lines and marks keep their size.
const NS = 'http://www.w3.org/2000/svg';
const s = (tag, attrs, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) e.setAttribute(k, v); e.append(...kids.filter(Boolean)); return e; };
const f1 = (v) => v.toFixed(1);
const WALL = /wall|corr|outer/i;
const COLOURS = ['red', 'blue', 'green', 'yellow'];

// a thing's kind as a person reads it, and the colour its name gives it (null: none, drawn in the neutral ink)
export const thingWord = (kind) => String(kind ?? '').replaceAll('_', ' ').replace(/\bcube\b/, 'box');
export const thingColour = (kind) => COLOURS.find((c) => thingWord(kind).split(' ').includes(c)) ?? null;
export function thingMark(kind) {
  const i = document.createElement('i');
  i.className = 'floor-mark'; i.dataset.colour = thingColour(kind) ?? 'none'; i.setAttribute('aria-hidden', 'true');
  return i;
}

// a room that holds other rooms whole is the building's outline, not a room to name
const inside = (a, b) => a !== b && a.x0 >= b.x0 && a.x1 <= b.x1 && a.y0 >= b.y0 && a.y1 <= b.y1;
export const roomsOf = (scene) => { const all = scene?.rooms ?? []; return all.filter((r) => !all.some((o) => inside(o, r))); };
export const roomAt = (scene, p) => (p ? roomsOf(scene).find((r) => p[0] >= r.x0 && p[0] <= r.x1 && p[1] >= r.y0 && p[1] <= r.y1)?.name ?? null : null);

// null when there is nothing to draw. `things`: [{kind, at: [x, y] | null}]; `names` writes the rooms' names; `label` is what a screen reader hears
export function floorPlan(scene, { route = null, belief = null, things = [], names = false, width = 340, height = 196, pad = 14, label = 'Floor plan' } = {}) {
  const boxes = scene?.boxes ?? [], pts = route?.points ?? [], xs = [], ys = [];
  const see = (x, y) => { xs.push(x); ys.push(y); };
  const b = Array.isArray(scene?.bounds) && scene.bounds.length === 4 ? scene.bounds : null;
  if (b) { see(b[0], b[2]); see(b[1], b[3]); } else for (const q of boxes) { const r = Math.hypot(q.hx, q.hy); see(q.cx - r, q.cy - r); see(q.cx + r, q.cy + r); }
  for (const p of pts) see(p[0], p[1]);
  for (const t of things) if (t.at) see(t.at[0], t.at[1]);
  if (!xs.length) return null;
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const k = Math.min((width - 2 * pad) / Math.max(x1 - x0, .5), (height - 2 * pad) / Math.max(y1 - y0, .5));
  if (!(k > 0)) return null;      // a box too small to draw in (a page still being laid out)
  const ox = (width - k * (x1 - x0)) / 2, oy = (height - k * (y1 - y0)) / 2, X = (x) => ox + (x - x0) * k, Y = (y) => height - oy - (y - y0) * k;
  const big = width >= 600, svg = s('svg', { viewBox: `0 0 ${width} ${height}`, class: big ? 'floor floor--big' : 'floor', role: 'img', 'aria-label': label });
  const rect = (cls, a0, a1, c0, c1) => s('rect', { class: cls, x: f1(X(a0)), y: f1(Y(c1)), width: f1((a1 - a0) * k), height: f1((c1 - c0) * k) });
  const rooms = roomsOf(scene);
  svg.append(...rooms.map((r) => rect('floor-room', r.x0, r.x1, r.y0, r.y1)));
  if (!rooms.length && b) svg.append(rect('floor-room', b[0], b[1], b[2], b[3]));
  for (const q of boxes) {
    const wall = WALL.test(q.name ?? '');
    svg.append(s('rect', { class: wall ? 'floor-wall' : 'floor-furn', x: f1(-q.hx * k), y: f1(-q.hy * k), width: f1(2 * q.hx * k), height: f1(2 * q.hy * k), rx: wall ? 0 : f1(Math.min(4, .05 * k)),
      transform: `translate(${f1(X(q.cx))} ${f1(Y(q.cy))}) rotate(${f1(-(q.yaw ?? 0) * 180 / Math.PI)})` }));
  }
  if (names) for (const r of rooms) svg.append(s('text', { class: 'floor-name', x: f1(X(r.x0) + 14), y: f1(Y(r.y1) + 24) }, document.createTextNode(r.name.replace(/^./, (c) => c.toUpperCase()))));
  if (belief?.points?.length > 1) svg.append(s('polyline', { class: 'floor-belief', points: belief.points.map((p) => `${f1(X(p[0]))},${f1(Y(p[1]))}`).join(' ') }));
  if (pts.length) {
    svg.append(s('polyline', { class: 'floor-route', points: pts.map((p) => `${f1(X(p[0]))},${f1(Y(p[1]))}`).join(' ') }));
    const q = big ? 6 : 4, a = pts[0], z = pts.at(-1);
    svg.append(s('circle', { class: 'floor-start', cx: f1(X(a[0])), cy: f1(Y(a[1])), r: q }), s('circle', { class: 'floor-end', cx: f1(X(z[0])), cy: f1(Y(z[1])), r: q }));
  }
  const m = big ? 20 : 13;
  things.forEach((t, i) => {
    if (!t.at) return;
    svg.append(s('g', { class: 'floor-thing', 'data-colour': thingColour(t.kind) ?? 'none', 'data-thing': i, transform: `translate(${f1(X(t.at[0]))} ${f1(Y(t.at[1]))})` },
      s('circle', { r: m * .85 + 4 }), s('rect', { x: -m / 2, y: -m / 2, width: m, height: m, rx: big ? 4 : 3 }), s('title', {}, document.createTextNode(thingWord(t.kind)))));
  });
  svg.place = (p) => [X(p[0]), Y(p[1])];      // where a point of the world is in the drawing, for a page's own marks
  return svg;
}
