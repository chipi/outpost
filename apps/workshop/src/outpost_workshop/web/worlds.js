// Worlds (RFC-0063): the worlds people made, as tiles or rows. A tile's picture is drawn here from the world's own file, the first time the tile comes into view.
import { api, badge, click, fail, h, pills, plural, put, shell } from './common.js';
import { empty, filterChip, item, viewSwitch } from '../lib/parts/parts.js';
import { picture } from '../lib/worldview.js';
import { start } from './worldstart.js';

const main = shell('Worlds', null, { real: 'the worlds you made, as they were built', derived: 'their pictures, drawn from the world files', notShown: 'which robots have driven in them' });
const state = { q: '', away: '', ...Object.fromEntries([...new URLSearchParams(location.search)].filter(([k]) => ['q', 'away'].includes(k))) };
let answer = null;

const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'Search worlds', 'aria-label': 'Search worlds', autocomplete: 'off', value: state.q });
const chips = h('span', { class: 'rl-filters', id: 'f-away', role: 'group', 'aria-label': 'Which worlds' });
const list = h('div', { id: 'worlds-list' });
const count = h('span', { id: 'worlds-count', role: 'status' });
const view = viewSwitch({ page: 'workshop/worlds', onChange: () => draw() });

const drawn = new Map();        // a world file's id -> its picture; a world file never changes
let line = Promise.resolve();   // one at a time, so the page stays quick while they are drawn
const seen = new IntersectionObserver((rows) => {
  for (const r of rows) {
    if (!r.isIntersecting) continue;
    seen.unobserve(r.target);
    const { scene, from } = r.target.dataset;
    line = line.then(() => still(scene, from, r.target)).catch(() => { r.target.dataset.failed = ''; });
  }
}, { rootMargin: '200px' });
async function still(scene, from, img) {
  if (!img.isConnected) return;
  if (!drawn.has(scene)) drawn.set(scene, picture((await api(from)).scene));
  img.src = drawn.get(scene);
}
export function art(scene, from) {
  const img = h('img', { alt: '', class: 'world-pic', 'data-scene': scene, 'data-from': from });
  if (drawn.has(scene)) img.src = drawn.get(scene); else seen.observe(img);
  return img;
}

const day = (t) => new Date(typeof t === 'number' ? t * 1000 : t).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
const fits = (w) => state.q.toLowerCase().split(/\s+/).every((x) => `${w.name} ${w.said}`.toLowerCase().includes(x));

function draw() {
  if (!answer) return;
  const here = answer.worlds.filter((w) => w.away === (state.away === '1')), shown = here.filter(fits), away = answer.worlds.filter((w) => w.away).length;
  put(chips, away || state.away ? [['', 'In use'], ['1', 'Put away']].map(([v, word]) => click(filterChip({ word, on: state.away === v, n: v ? away : answer.worlds.length - away, key: 'away=' + v }), () => change({ away: v }))) : null);
  count.textContent = shown.length === here.length ? plural(here.length, 'world') : `${shown.length} of ${plural(here.length, 'world')}`;
  if (!shown.length) return put(list, empty('Nothing matches', null, click(h('button', { class: 'ui-btn', type: 'button' }, 'Show everything'), () => { search.value = ''; change({ q: '', away: '' }); })));
  const grid = view.view === 'grid';
  put(list, h('div', { class: grid ? 'rl-grid' : 'rl-list', role: 'list' }, shown.map((w) => h('div', { role: 'listitem' },
    item({ href: 'worlds/' + encodeURIComponent(w.id), id: w.id, name: w.name, line: w.said || null, picture: { art: art(w.scene, 'worlds/' + encodeURIComponent(w.id)) }, facts: [day(w.changed), `Version ${w.version}`] }, grid ? 'tile' : 'row')))));
}

function change(what) {
  Object.assign(state, what);
  const query = new URLSearchParams(Object.entries(state).filter(([, v]) => v));
  history.replaceState(null, '', location.pathname + (query.size ? '?' + query : ''));
  draw();
}
search.addEventListener('input', () => change({ q: search.value }));

try {
  answer = await api('worlds');
  if (!answer.worlds.length && !answer.problems.length) {      // nothing made yet: the page asks, and shows what a world can be
    const [about, shown] = await Promise.all([api('worlds/asks'), api('worlds/examples')]);
    start(main, about, shown.examples, { begin: (q) => location.assign('worlds/new?ask=' + q.id), open: (id) => location.assign('worlds/' + encodeURIComponent(id)) });
  } else {
    pills([[answer.worlds.filter((w) => !w.away).length, answer.worlds.length === 1 ? 'world' : 'worlds']]);
    main.classList.add('wide', 'shelf');
    put(main, h('h1', { class: 'sr' }, 'Worlds'),
      h('div', { class: 'rl-tools', id: 'tools' }, search, chips, h('span', { class: 'rl-right' }, view.el, h('a', { class: 'ui-btn ui-btn--primary', href: 'worlds/new', id: 'new-world' }, 'New world'))),
      answer.problems.map((p) => h('p', { class: 'error' }, badge('error', 'not listed'), ' ', p)), list, h('div', { class: 'inv-foot' }, count));
    draw();
  }
} catch (e) { fail(main, e); }
