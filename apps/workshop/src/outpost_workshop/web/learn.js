// Learn (RFC-0049 section 3.4): the lessons in the order of lessons/order.json, as picture tiles or a list; one opens by its anchor (`learn#touch`): what it is about, its sections as steps, the sensors that
// work that way (links to their pages), then its words, its numbers and its credits. `GET /lessons` is the list and its order; a lesson's content is `GET /lessons/{id}?sensor=ID`, for the sensor chosen (the
// first it covers, or the one named in `?sensor=`). A lesson over several sensors has a button for each: the numbers in its words are that sensor's page's. The page draws what the API answers and computes
// nothing (ADR-0005).
import { api, badge, click, drawing, fail, h, kindLook, kindOrder, pills, plural, put, shell } from './common.js';
import { COVERS } from './lesson-covers.js';
import { lessonView } from './lessons.js';
import { empty, filterChip, item, pageHead, picture, viewSwitch } from '../lib/parts/parts.js';

const main = shell('Learn', null, {
  real: 'the sensor pages\' numbers in each lesson, with where each came from',
  derived: 'the numbers worked out from those by the lesson\'s own formulas',
  notShown: 'a measurement of your device: lessons use the maker\'s values',
});
const asked = new URLSearchParams(location.search);
const wanted = asked.get('sensor');
const state = { q: asked.get('q') ?? '', kind: asked.get('kind') ?? '' };
let words = {};
let sensors = new Map();

const nameOf = (lz) => lz.title.split(': ')[0];
const lineOf = (lz) => COVERS[lz.id]?.line ?? lz.title.split(': ').slice(1).join(': ');
const kindOf = (lz) => COVERS[lz.id]?.kind ?? sensors.get(lz.sensors[0]?.id)?.kinds[0] ?? null;
const lookOf = (lz) => (kindOf(lz) ? kindLook(kindOf(lz), words) : { id: null, kind: null, word: 'Other' });

// a lesson's drawing, or its kind's icon where it has none
function cover(lz, { named = false } = {}) {
  const c = COVERS[lz.id];
  if (!c) return words[kindOf(lz)] ? drawing(words[kindOf(lz)].icon) : null;
  const svg = document.importNode(new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180">${c.art}</svg>`, 'image/svg+xml').documentElement, true);
  if (named) { svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', c.says); } else svg.setAttribute('aria-hidden', 'true');
  return { art: svg };
}

const here = (id) => 'learn' + location.search + (id ? '#' + encodeURIComponent(id) : '');

function entry(lz, as) {
  return item({ href: here(lz.id), id: lz.id, name: nameOf(lz), line: lineOf(lz), kinds: [lookOf(lz)], picture: cover(lz), facts: [plural(lz.levels.length, 'step')] }, as);
}

function shelf(lessons) {
  const search = h('input', { class: 'ui-input', type: 'search', id: 'q', placeholder: 'Search lessons', 'aria-label': 'Search lessons', autocomplete: 'off', value: state.q });
  const chips = h('span', { class: 'rl-filters', id: 'f-kind', role: 'group', 'aria-label': 'Kind' });
  const list = h('div', { id: 'lessons' });
  // several of the API's kinds share a colour and a filter here: what a chip picks is the colour's kind
  const group = (lz) => lookOf(lz).kind ?? '';
  const first = new Map(kindOrder(lessons.map(kindOf).filter(Boolean)).reverse().map((k) => [kindLook(k, words).kind, kindLook(k, words)]));
  const hit = (lz) => [lz.title, lineOf(lz), lookOf(lz).word, ...lz.sensors.map((s) => s.name || s.id)].join(' ').toLowerCase().includes(state.q.trim().toLowerCase());
  const view = viewSwitch({ page: 'workshop/learn', onChange: () => paint() });
  const set = (patch) => { Object.assign(state, patch); search.value = state.q; paint(); };
  const chip = (id, look, n) => click(filterChip({ word: look.word, kind: look.kind, n, on: state.kind === id, key: 'kind=' + id }), () => {
    set({ kind: state.kind === id ? '' : id });
    chips.querySelector(`[data-focus="${CSS.escape('kind=' + id)}"]`)?.focus();
  });
  function paint() {
    const query = new URLSearchParams(Object.entries({ sensor: wanted ?? '', ...state }).filter(([, v]) => v));
    history.replaceState(null, '', location.pathname + (query.size ? '?' + query : '') + location.hash);
    const matching = lessons.filter(hit), shown = matching.filter((lz) => !state.kind || group(lz) === state.kind);
    put(chips, chip('', { word: 'Everything', kind: null }, null), [...first].reverse().map(([k, look]) => chip(k, look, matching.filter((lz) => group(lz) === k).length)));
    put(list, shown.length ? h('div', { class: view.view === 'grid' ? 'rl-grid' : 'rl-list' }, shown.map((lz) => entry(lz, view.view === 'grid' ? 'tile' : 'row')))
      : empty('Nothing matches', 'No lesson has all of what is typed and chosen.', click(h('button', { class: 'ui-btn', type: 'button' }, 'Clear filters'), () => set({ q: '', kind: '' }))));
  }
  search.addEventListener('input', () => set({ q: search.value }));
  paint();
  return { el: h('section', { class: 'shelf-sec', id: 'shelf' }, h('h1', { class: 'sr' }, 'Learn'), h('div', { class: 'rl-tools', id: 'tools' }, search, chips, h('span', { class: 'rl-right' }, view.el)), list), paint };
}

function article(lz) {
  const covered = lz.sensors.map((s) => s.id);
  let sensor = covered.includes(wanted) ? wanted : covered[0];
  let level = null, asking = null;
  const slot = h('div', { class: 'les-slot' }, h('p', { class: 'muted' }, 'Loading...'));
  const picks = lz.sensors.length > 1 ? h('div', { class: 'fchips les-pick', role: 'group', 'aria-label': 'Numbers for' }, h('span', { class: 'flabel' }, 'Numbers for'),
    lz.sensors.map((s) => click(h('button', { type: 'button', class: 'fchip', 'data-pick': s.id, 'aria-pressed': String(s.id === sensor) }, s.name || s.id), () => { sensor = s.id; paintPicks(); asking = draw(); }))) : null;
  const paintPicks = () => picks && picks.querySelectorAll('[data-pick]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.pick === sensor)));
  async function draw() {
    const mine = sensor;
    try {
      const d = await api(`lessons/${encodeURIComponent(lz.id)}?sensor=${encodeURIComponent(mine)}`);
      if (mine !== sensor) return;   // another sensor was chosen while this one was on its way
      put(slot, lessonView(d, { level, onLevel: (id) => { level = id; } }));
      slot.dataset.sensor = mine;   // the sensor the numbers on show are for
    } catch (e) { if (mine === sensor) put(slot, h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', e.message)); }
  }
  // a step opens its section of the text below, by the section's own button
  const step = (l, i) => h('li', null, click(h('button', { type: 'button', 'data-step': l.id }, h('span', { class: 'les-n', 'aria-hidden': 'true' }, i + 1), h('b', null, l.title)), async () => {
    await asking;
    slot.querySelector(`.les-levels [data-level="${CSS.escape(l.id)}"]`)?.click();
    text.scrollIntoView({ block: 'start' });
    text.focus({ preventScroll: true });
  }));
  const minis = lz.sensors.map((s) => {
    const page = sensors.get(s.id), kinds = page?.kinds ?? [];
    if (!s.href) return h('span', null, s.name || s.id);
    return item({ href: s.href, id: s.id, name: s.name || s.id, kinds: kinds.map((k) => kindLook(k, words)),
      picture: page?.pictures[0] ? { src: page.pictures[0], ground: page.picture_ground } : words[kinds[0]] ? drawing(words[kinds[0]].icon) : null }, 'mini');
  });
  const text = h('section', { class: 'les-text', tabindex: '-1', 'aria-label': lz.title }, h('h2', { class: 'les-title sr' }, lz.title), picks, slot);
  const el = h('article', { class: 'lesson', id: lz.id, 'data-lesson': lz.id, hidden: true }, pageHead(nameOf(lz), lineOf(lz), [h('a', { class: 'ui-btn', href: here(null), 'data-k': 'all' }, 'All lessons')]),
    h('div', { class: 'hero' }, h('figure', { class: 'les-cover' }, picture({ kind: lookOf(lz).kind, picture: cover(lz, { named: true }) }), COVERS[lz.id] ? h('figcaption', null, COVERS[lz.id].says + '.') : null),
      h('div', { class: 'hero-say' }, h('ol', { class: 'les-steps' }, lz.levels.map(step)), h('section', { class: 'shelf-sec' }, h('h2', null, 'Sensors that work this way'), h('div', { class: 'rl-minis les-covers' }, minis)))),
    text);
  return { id: lz.id, title: nameOf(lz), el, draw: () => (asking ??= draw()) };
}

async function load() {
  try {
    const [r, cat] = await Promise.all([api('lessons'), api('sensors?limit=100')]);
    words = cat.kind_words;
    sensors = new Map(cat.sensors.map((s) => [s.id, s]));
    pills([[r.lessons.length, plural(r.lessons.length, 'lesson').replace(/^\d+ /, '')]]);
    main.classList.add('wide', 'shelf');
    const arts = r.lessons.map(article), list = shelf(r.lessons);
    const lost = h('p', { class: 'why', role: 'status', id: 'no-lesson', hidden: true });
    put(main, r.problems.length ? h('div', { class: 'card', id: 'learn-problems' }, r.problems.map((p) => h('p', { class: 'error' }, badge('error', 'not drawn'), ' ', h('span', { class: 'mono' }, p.lesson), ' ', p.reason))) : null,
      lost, list.el, arts.map((a) => a.el));
    function show() {
      const id = decodeURIComponent(location.hash.slice(1)), one = arts.find((a) => a.id === id);
      list.el.hidden = !!one;
      lost.hidden = !id || !!one;
      lost.textContent = lost.hidden ? '' : `There is no lesson called ${id}.`;
      arts.forEach((a) => { a.el.hidden = a !== one; });
      document.title = (one ? one.title + ' · ' : '') + 'Learn · Workshop';
      scrollTo(0, 0);
      return one?.draw();
    }
    addEventListener('hashchange', show);
    await show();
    await Promise.all(arts.map((a) => a.draw()));   // the others, so that one opens at once
  } catch (e) { fail(main, e); }
}
load();
