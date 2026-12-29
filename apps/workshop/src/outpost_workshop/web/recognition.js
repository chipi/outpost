// A camera page's two parts on what a model can recognise (`GET /sensors/{id}/recognition`): what was tested and what was missed, and how big a thing looks from a distance.
// Every number is the server's; the page places a picture by it and computes nothing else.
import { click, h, put } from './common.js';

const on = (e, name, f) => { e.addEventListener(name, f); return e; };

function tested(t) {
  const grid = h('div', { class: 'rec-grid' }), more = h('div', { class: 'rec-more', id: 'rec-more', role: 'region', 'aria-live': 'polite' });
  let open = null;
  const tiles = t.things.map((x) => click(h('button', { type: 'button', class: 'rec-tile', 'data-thing': x.id, 'aria-expanded': 'false', 'aria-controls': 'rec-more' },
    h('span', { class: 'rec-pic' }, h('img', { src: x.picture, alt: '' })),
    h('span', { class: 'rec-text' }, h('b', null, x.name), t.models.map((m) => h('span', { 'data-model': m.id }, `${m.name} ${x.found[m.id]} of ${x.asked}`)))), () => show(x)));
  function show(x) {
    open = open === x ? null : x;
    tiles.forEach((b, i) => b.setAttribute('aria-expanded', String(t.things[i] === open)));
    more.remove();
    if (!open) return;
    const who = t.models.filter((m) => x.missed.some((q) => q.model === m.id));
    put(more, who.length ? who.map((m) => [h('h3', null, `${x.name}: what the ${m.name.toLowerCase()} missed`), h('div', { class: 'rec-missed' }, x.missed.filter((q) => q.model === m.id).map((q) =>
      h('figure', null, h('img', { src: q.picture, alt: `${x.name}, ${q.away_m.toFixed(1)} m away` }), h('figcaption', null, `${q.away_m.toFixed(1)} m away, ${q.wide_px} pixels wide`))))]) : h('h3', null, `${x.name}: nothing missed`));
    const i = t.things.indexOf(x), top = tiles[i].offsetTop, row = tiles.filter((b) => b.offsetTop === top);     // under its own row, however many stand in one
    row[row.length - 1].after(more);
  }
  put(grid, tiles);
  const n = t.not_there;
  return h('section', { class: 'shelf-sec', id: 'recognises' }, h('div', { class: 'rec-head' }, h('h2', null, 'What can it recognise?'),
    h('p', null, t.where === 'simulator' ? 'Tested on drawn things in the simulator, not on a real camera yet' : 'Tested on a real camera')), grid,
  h('p', { class: 'rec-line', id: 'rec-not-there' }, `Asked ${n.asked} times for something that was not there: ${t.models.map((m) => `the ${m.name.toLowerCase()} ${n.made_up[m.id] ? `pointed at something else ${n.made_up[m.id] === 1 ? 'once' : `${n.made_up[m.id]} times`}` : 'never pointed at something else'}`).join(', ')}.`));
}

function seen(s) {
  const img = h('img', { alt: '' }), box = h('i'), px = h('b'), said = h('output'), line = h('p', { id: 'seen-line' });
  const pick = h('select', { class: 'ui-input', id: 'seen-thing' }, s.things.map((t) => h('option', { value: t.id }, t.name)));
  const far = h('input', { type: 'range', id: 'seen-far', min: '0', max: String(s.distances_m.length - 1), step: '1', value: String(s.distances_m.indexOf(2)) });
  pick.value = s.things.some((t) => t.id === 'mug') ? 'mug' : s.things[0].id;
  const draw = () => {
    const t = s.things.find((x) => x.id === pick.value), d = s.distances_m[Number(far.value)], wide = t.wide_px[Number(far.value)], share = 100 * wide / s.width_px, n = Math.round(wide);
    if (img.getAttribute('src') !== t.picture) img.src = t.picture;
    for (const e of [img, box]) { e.style.width = `${share}cqw`; e.style.height = `${share * t.tall_m / t.wide_m}cqw`; }
    said.textContent = `${d.toFixed(1)} m`;
    far.setAttribute('aria-valuetext', `${d.toFixed(1)} metres`);
    px.textContent = String(n);
    line.textContent = n < t.narrowest_px ? `Smaller than anything we tested: the smallest was ${t.narrowest_px} pixels.`
      : t.always ? `We tested it down to ${t.narrowest_px} pixels, and the best model found it every time.` : `We tested it down to ${t.narrowest_px} pixels, and the best model missed it at least once.`;
  };
  on(pick, 'change', draw); on(far, 'input', draw); draw();
  return h('section', { class: 'shelf-sec', id: 'seen-from' }, h('h2', null, 'Can it see it from here?'), h('div', { class: 'seen-two' }, h('div', { class: 'seen-view', 'aria-hidden': 'true' }, img, box),
    h('div', { class: 'seen-side' }, h('label', null, 'Thing', pick), h('label', null, h('span', null, 'Distance ', said), far), h('p', { class: 'seen-num' }, px, ' pixels wide'), line,
      h('p', { class: 'muted' }, `Worked out from this camera\u2019s ${s.angle_deg} degree view and a picture ${s.width_px} pixels wide, the size our simulated robot sends to the model.`))));
}

export const recognitionParts = (r) => (r ? [r.tested ? tested(r.tested) : null, r.seen ? seen(r.seen) : null] : []);
