// "Put a thing in" (RFC-0066 T6): the tested things as pictures, whether a robot's camera recognised the one picked, and the world from straight above to say where it goes.
// The thing goes in by the same building step a model would write (`POST /worlds/{id}/steps`), so it makes a new version and the builder refuses a place that is taken.
import { api, badge, click, fail, h, post, put } from './common.js';

const NUDGE_M = 0.1;
const EDGE_M = 0.3;       // the plan is drawn this much wider than the world on every side (worlds.cli.plan_svg)
const words = (e) => e.message.replace(/^[a-z_]+: /, '');
const cap = (t) => t[0].toUpperCase() + t.slice(1);
const shot = (src) => h('span', { class: 'wt-pic' }, h('img', { src, alt: '' }));

export async function putThings({ world, changed }) {
  const box = h('dialog', { class: 'wt', id: 'things', 'aria-labelledby': 'things-h' }), body = h('div', { class: 'wt-two' });
  const close = click(h('button', { class: 'ui-btn', type: 'button', id: 'things-close' }, 'Done'), () => box.close());
  put(box, h('header', null, h('div', null, h('h2', { id: 'things-h' }, 'Put a thing in this world'), h('p', null, world().name)), close), body);
  box.addEventListener('close', () => { box.remove(); document.getElementById('put-things')?.focus(); });
  document.body.append(box);
  box.showModal();
  let all;
  try { all = await api('worlds/things'); } catch (e) { return fail(body, e); }
  if (!all.things.length) return put(body, h('p', null, 'No thing has been tested with a camera yet, so there is none to pick.'));

  let thing = all.things.find((t) => t.thing === 'mug') ?? all.things[0], colour = null, spot = null, busy = false;
  const tiles = all.things.map((t) => click(h('button', { type: 'button', class: 'wt-tile', 'data-thing': t.thing }, shot(t.picture), h('b', null, t.name)), () => choose(t)));
  const side = h('div', { class: 'wt-side' }), pic = shot(''), name = h('h3'), swatches = h('div', { class: 'wt-colours', role: 'group', 'aria-label': 'Colour' }), known = h('div', { class: 'wt-known' });
  const plan = h('img', { alt: '', draggable: 'false' }), mark = h('i', { hidden: true }), where = h('p', { id: 'things-where', role: 'status' }), said = h('div', { id: 'things-said', role: 'status' });
  const map = h('div', { class: 'wt-map', id: 'things-map', tabindex: '0', role: 'application', 'aria-label': 'The world from above. The arrow keys move the place, Enter puts the thing there.' }, plan, mark);
  const go = click(h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'things-put' }), putIt);
  put(side, h('div', { class: 'wt-one' }, pic, h('div', null, name, swatches, known)), map, where, h('div', { class: 'wt-do' }, go, said), h('p', { class: 'muted' }, 'A robot is never told what is in here. It has to find it.'));
  put(body, h('div', { class: 'wt-grid' }, tiles), side);

  const full = () => (colour ? `${colour} ${thing.name.toLowerCase()}` : thing.name.toLowerCase());
  const bounds = () => world().scene.bounds;                                        // x from, x to, y from, y to
  // a room inside another is the smaller one: the house's outer walls are a room too
  const roomAt = ([x, y]) => (world().scene.rooms ?? []).filter((r) => x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1).sort((a, b) => (a.x1 - a.x0) * (a.y1 - a.y0) - (b.x1 - b.x0) * (b.y1 - b.y0))[0]?.name;
  function choose(t, c = Object.keys(t.colours)[0] ?? null) {
    thing = t; colour = c;
    for (const b of tiles) b.setAttribute('aria-pressed', String(b.dataset.thing === t.thing));
    pic.firstChild.src = c ? t.colours[c] : t.picture;
    name.textContent = t.name;
    put(swatches, Object.keys(t.colours).length > 1 ? Object.keys(t.colours).map((k) => click(h('button', { type: 'button', 'data-colour': k, 'aria-pressed': String(k === c) }, h('i', { style: `background:var(--thing-${k})` }), cap(k)), () => choose(t, k))) : null);
    put(known, h('b', null, 'Will a robot recognise it?'), all.models.map((m) => h('p', { 'data-model': m.id }, `The ${m.name.toLowerCase()} did in ${t.found[m.id]} of ${t.asked} ${all.where === 'simulator' ? 'simulator ' : ''}pictures`)));
    draw();
  }
  function draw() {
    const [x0, x1, y0, y1] = bounds();
    mark.hidden = !spot;
    if (spot) { mark.style.left = `${100 * (spot[0] - x0 + EDGE_M) / (x1 - x0 + 2 * EDGE_M)}%`; mark.style.top = `${100 * (y1 + EDGE_M - spot[1]) / (y1 - y0 + 2 * EDGE_M)}%`; }
    where.textContent = spot ? `Here: ${roomAt(spot) ?? 'outside the rooms'}` : 'Click the plan where it should stand';
    go.textContent = `Put the ${full()} here`;
    go.disabled = !spot || busy;
  }
  function plant() {
    const [x0, x1, y0, y1] = bounds();
    map.style.aspectRatio = `${x1 - x0 + 2 * EDGE_M} / ${y1 - y0 + 2 * EDGE_M}`;
    map.style.setProperty('--wide', (x1 - x0 + 2 * EDGE_M) / (y1 - y0 + 2 * EDGE_M));
    plan.src = `api/v1/worlds/${encodeURIComponent(world().id)}/plan.svg?version=${world().version}`;
  }
  const settle = (x, y) => { const [x0, x1, y0, y1] = bounds(); spot = [Math.min(Math.max(x, x0), x1), Math.min(Math.max(y, y0), y1)].map((v) => Math.round(v * 100) / 100); put(said); draw(); };
  map.addEventListener('click', (e) => {
    const r = plan.getBoundingClientRect(), [x0, x1, y0, y1] = bounds();
    settle(x0 - EDGE_M + (e.clientX - r.left) / r.width * (x1 - x0 + 2 * EDGE_M), y1 + EDGE_M - (e.clientY - r.top) / r.height * (y1 - y0 + 2 * EDGE_M));
  });
  map.addEventListener('keydown', (e) => {
    const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key], [x0, x1, y0, y1] = bounds();
    if (e.key === 'Enter' && spot) { e.preventDefault(); return putIt(); }
    if (!d) return;
    e.preventDefault();
    const at = spot ?? [(x0 + x1) / 2, (y0 + y1) / 2], k = NUDGE_M * (e.shiftKey ? 5 : 1);
    settle(at[0] + d[0] * k, at[1] + d[1] * k);
  });
  async function putIt() {
    if (busy || !spot) return;
    busy = true; draw();
    const what = full(), room = roomAt(spot), [x0, , y0] = bounds();          // a step counts from the world's corner; the world as drawn has its middle elsewhere
    try {
      await post(`worlds/${encodeURIComponent(world().id)}/steps`, { base: world().version, said: `Put a ${what} in${room ? ` the ${room}` : ''}`, steps: [{ do: 'put', thing: thing.thing, at: [spot[0] - x0, spot[1] - y0].map((v) => Math.round(v * 100) / 100), ...(colour ? { colour } : {}) }] });
      await changed();
      spot = null; plant();
      put(said, badge('ok', 'In'), ` The ${what} is in${room ? ` the ${room}` : ' the world'}`);
    } catch (e) { put(said, badge('warn', 'Not put in'), ' ', words(e)); }
    busy = false; draw();
  }
  choose(thing);
  tiles[all.things.indexOf(thing)].scrollIntoView({ block: 'nearest', inline: 'center' });
  plant();
}
