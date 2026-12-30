// A camera page's two parts on what a model can recognise (`GET /sensors/{id}/recognition`): what was tested and what was missed, and how big a thing looks from a distance.
// Every number is the server's; the page places a picture by it and computes nothing else.
import { api, click, h, put } from './common.js';

const on = (e, name, f) => { e.addEventListener(name, f); return e; };

const SAME_M = 0.05;       // two pictures from closer together than this share a place on the line: their dots stand one above the other
const metres = (d) => `${d.toFixed(1)} m`;

// the dots of one thing's pictures: along the line by the distance they were taken from
function dots(looks, model, lo, hi) {
  const groups = [];
  for (const k of looks) (groups.length && k.away_m - groups.at(-1)[0].away_m < SAME_M ? groups.at(-1) : groups[groups.push([]) - 1]).push(k);
  return h('span', { class: 'rec-line', 'aria-hidden': 'true' }, groups.flatMap((g) => g.map((k, i) => h('i', { class: k.found[model] ? null : 'no', title: `${metres(k.away_m)} away, ${k.wide_px} pixels wide: ${k.found[model] ? 'recognised' : 'missed'}`,
    style: `left:${(100 * (g[0].away_m - lo) / (hi - lo)).toFixed(2)}%;--up:${i - (g.length - 1) / 2}` }))));
}

function tested(t) {
  const all = t.things.flatMap((x) => x.looks.map((k) => k.away_m)), lo = Math.floor(Math.min(...all)), hi = Math.ceil(Math.max(...all));
  const list = h('div', { class: 'rec-list' }), more = h('div', { class: 'rec-more', id: 'rec-more', role: 'region', 'aria-live': 'polite' }), about = h('p', { class: 'rec-note', id: 'rec-not-there' });
  let model = t.models.at(-1), open = null;
  const pick = h('span', { class: 'rl-switch', role: 'group', 'aria-label': 'Model' }, t.models.map((m) => click(h('button', { type: 'button', 'data-model': m.id }, m.name), () => { model = m; draw(); })));
  function misses(x) {
    const its = x.missed.filter((q) => q.model === model.id).sort((a, b) => a.away_m - b.away_m);
    put(more, its.length ? [h('h3', null, `${x.name}: what the ${model.name.toLowerCase()} missed`), h('div', { class: 'rec-missed' }, its.map((q) =>
      h('figure', null, h('img', { src: q.picture, alt: `${x.name}, ${metres(q.away_m)} away` }), h('figcaption', null, `${metres(q.away_m)} away, ${q.wide_px} pixels wide`))))] : h('h3', null, `${x.name}: nothing missed`));
    return more;
  }
  function draw() {
    const had = document.activeElement?.dataset?.thing;
    for (const b of pick.children) b.setAttribute('aria-pressed', String(b.dataset.model === model.id));
    const share = (x) => x.found[model.id] / x.asked, rows = [...t.things].sort((a, b) => share(a) - share(b) || a.name.localeCompare(b.name));       // what it misses most is first
    put(list, rows.flatMap((x) => {
      const missed = x.looks.filter((k) => !k.found[model.id]);
      const row = click(h('button', { type: 'button', class: 'rec-row', 'data-thing': x.id, 'aria-expanded': String(open === x), 'aria-controls': 'rec-more',
        'aria-label': `${x.name}: recognised in ${x.found[model.id]} of ${x.asked} pictures${missed.length ? `, missed from ${missed.map((k) => metres(k.away_m)).join(', ')}` : ''}` },
      h('span', { class: 'rec-pic' }, h('img', { src: x.picture, alt: '' })), h('b', null, x.name), dots(x.looks, model.id, lo, hi), h('span', { class: 'rec-n' }, `${x.found[model.id]} of ${x.asked}`)), () => { open = open === x ? null : x; draw(); });
      return open === x ? [row, misses(x)] : [row];
    }));
    if (had) list.querySelector(`[data-thing="${had}"]`)?.focus();
    const n = t.not_there.made_up[model.id];
    about.textContent = `Asked ${t.not_there.asked} times for something that was not there, it ${n ? `pointed at something else ${n === 1 ? 'once' : `${n} times`}` : 'never pointed at something else'}.`;
  }
  draw();
  api('projects').then((r) => {       // the newest open vision project, where a person picks what to practise; without one, the list, where one is started
    const p = r.projects.find((x) => x.kind === 'vision' && x.status === 'open');
    if (p) document.getElementById('rec-practise')?.setAttribute('href', `projects/${encodeURIComponent(p.id)}#practice`);
  }).catch(() => {});
  const marks = Array.from({ length: hi - lo + 1 }, (_, i) => h('span', { style: `left:${100 * i / (hi - lo)}%` }, i ? `${lo + i} m` : `${lo} m away`));
  return h('section', { class: 'shelf-sec', id: 'recognises' }, h('div', { class: 'rec-head' }, h('h2', null, 'What can it recognise?'),
    h('p', null, t.where === 'simulator' ? 'Tested on drawn things in the simulator, not on a real camera yet' : 'Tested on a real camera'), h('span', { class: 'grow' }),
    h('span', { class: 'rec-key' }, h('span', null, h('i'), 'recognised'), h('span', null, h('i', { class: 'no' }), 'missed')), pick), list,
  h('div', { class: 'rec-scale', 'aria-hidden': 'true' }, h('div', null, marks)), h('div', { class: 'rec-do' }, h('a', { class: 'ui-btn ui-btn--primary', id: 'rec-practise', href: 'projects' }, 'Practise what it missed'), about));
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
