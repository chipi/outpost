// Learn (RFC-0049 section 3.4): every lesson stacked in the order of lessons/order.json, each with the sensors it covers (links to their pages), its sections, its numbers and its credits.
// `GET /lessons` is the list and its order; each lesson's content is `GET /lessons/{id}?sensor=ID`, for the sensor chosen (the first it covers, or the one named in `?sensor=`). A lesson over
// several sensors has a button for each: the numbers in its words are that sensor's page's. The page draws what the API answers and computes nothing (ADR-0005).
import { api, badge, click, fail, h, plural, pills, put, shell } from './common.js';
import { lessonView } from './lessons.js';

const main = shell('Learn', null, {
  real: 'each lesson\'s words and the numbers in them as the sensor pages and the constants give them, with where each came from',
  derived: 'the numbers worked out from those by the lesson\'s own formulas, the API\'s',
  notShown: 'a measurement of a unit: the lessons use the pages\' nominal values',
});
const wanted = new URLSearchParams(location.search).get('sensor');

function article(lz) {
  const covered = lz.sensors.map((s) => s.id);
  let sensor = covered.includes(wanted) ? wanted : covered[0];
  let level = null;
  const slot = h('div', { class: 'les-slot' }, h('p', { class: 'muted' }, 'Loading...'));
  const picks = lz.sensors.length > 1 ? h('div', { class: 'fchips les-pick', role: 'group', 'aria-label': 'Numbers for' }, h('span', { class: 'flabel' }, 'Numbers for'),
    lz.sensors.map((s) => click(h('button', { type: 'button', class: 'fchip', 'data-pick': s.id, 'aria-pressed': String(s.id === sensor) }, s.name || s.id), () => { sensor = s.id; paintPicks(); draw(); }))) : null;
  const paintPicks = () => picks && picks.querySelectorAll('[data-pick]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.pick === sensor)));
  async function draw() {
    try {
      const d = await api(`lessons/${encodeURIComponent(lz.id)}?sensor=${encodeURIComponent(sensor)}`);
      put(slot, lessonView(d, { level, onLevel: (id) => { level = id; } }));
      slot.dataset.sensor = sensor;   // the sensor the numbers on show are for
    } catch (e) { put(slot, h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', e.message)); }
  }
  const covers = h('p', { class: 'les-covers' }, h('span', { class: 'flabel' }, 'Covers '),
    lz.sensors.map((s, i) => [i ? ', ' : null, s.href ? h('a', { href: s.href, 'data-sensor': s.id }, s.name || s.id) : h('span', null, s.name || s.id)]));
  return { el: h('article', { class: 'lesson card', id: lz.id, 'data-lesson': lz.id }, h('header', null, h('h2', { class: 'les-title' }, lz.title)), covers, picks, slot), draw };
}

async function load() {
  try {
    const r = await api('lessons');
    document.title = 'Learn · Workshop';
    pills([[r.lessons.length, plural(r.lessons.length, 'lesson').replace(/^\d+ /, '')]]);
    const arts = r.lessons.map(article);
    put(main, h('header', { class: 'pagehead' }, h('h1', null, 'Learn'), h('span', { class: 'muted', id: 'learn-count' }, plural(r.lessons.length, 'lesson'))),
      r.problems.length ? h('div', { class: 'card', id: 'learn-problems' }, r.problems.map((p) => h('p', { class: 'error' }, badge('error', 'not drawn'), ' ', h('span', { class: 'mono' }, p.lesson), ' ', p.reason))) : null,
      h('nav', { class: 'les-index', 'aria-label': 'Lessons' }, h('span', { class: 'flabel' }, 'Lessons'), r.lessons.map((lz) => h('a', { href: `learn#${lz.id}`, 'data-index': lz.id }, lz.title))),
      arts.map((a) => a.el));
    await Promise.all(arts.map((a) => a.draw()));
    if (location.hash.length > 1) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
  } catch (e) { fail(main, e); }
}
load();
