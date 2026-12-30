// "What to practise" of a vision project (RFC-0066 T6): the things a test's model missed and the things a person corrected in Mission Control, as pictures to pick from. Nothing is picked by itself.
// What is kept is the names. A test's own pictures are never practised on: a model that has seen them passes the test and shows nothing.
import { api, badge, click, h, plural, put } from './common.js';
import { control, controlHere, thingPicture } from './projectlaunch.js';
import { send } from './projectkit.js';

const key = (t) => `${t.from}:${t.object ?? t.name}`;
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const plain = (t) => ({ name: t.name, from: t.from, ...(t.object ? { object: t.object } : {}), ...(t.taken_for ? { taken_for: t.taken_for } : {}) });

async function missed() {
  const r = await api('worlds/things'), m = r.models.at(-1);
  return r.things.filter((t) => t.found[m.id] < t.asked).sort((a, b) => a.found[m.id] / a.asked - b.found[m.id] / b.asked)
    .map((t) => ({ name: t.name, from: 'test', picture: t.picture, line: `the ${m.name.toLowerCase()} missed ${t.asked - t.found[m.id]} of ${t.asked}` }));
}

// what a person called something else than the camera did, on every site of this Mission Control
async function corrected() {
  const sites = (await control('GET', 'sites')).sites, out = [];
  for (const s of sites) {
    for (const o of (await control('GET', `sites/${encodeURIComponent(s.id)}/objects`)).objects) {
      const was = o.kind.replaceAll('_', ' ').toLowerCase(), is = o.note.is.value.toLowerCase();
      if (o.note.is.by === 'camera' || was === is || was.endsWith(` ${is}`)) continue;        // a red cube called a cube is no correction
      out.push({ name: cap(o.note.is.value), from: 'corrected', object: `${s.id}/${o.id}`, taken_for: was, picture: o.picture ? thingPicture(s.id, o.id, o.picture) : null, line: `it said ${was}` });
    }
  }
  return out;
}

export function practice(P, can, done) {
  const kept = new Map((P.practice?.things ?? []).map((t) => [key(t), t])), picked = new Map(kept);
  const lists = h('div', { class: 'pp-lists' }), said = h('span', { id: 'practice-said', role: 'status' });
  const save = click(h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'practice-save', disabled: true }, 'Save'), async () => {
    save.disabled = true;
    try { done(await send(`projects/${P.id}/practice`, { things: [...picked.values()].map(plain) })); } catch (e) { put(said, badge('error', 'not saved'), ' ', e.message.replace(/^[a-z_]+: /, '')); save.disabled = false; }
  });
  const changed = () => picked.size !== kept.size || [...picked.keys()].some((k) => !kept.has(k));
  const words = () => { save.disabled = !changed(); put(said, picked.size ? `${plural(picked.size, 'thing')} picked${changed() ? ', not saved yet' : ''}` : 'Nothing picked yet'); };
  const tile = (t) => {
    const b = h('button', { type: 'button', class: 'pp-tile', 'data-practice': key(t), 'aria-pressed': String(picked.has(key(t))), disabled: !can },
      h('span', { class: 'pp-pic' }, t.picture ? h('img', { src: t.picture, alt: '' }) : h('span', { class: 'muted' }, 'No picture here')), h('i', { 'aria-hidden': 'true' }), h('span', { class: 'pp-text' }, h('b', null, t.name), h('span', null, t.line)));
    return click(b, () => { picked.has(key(t)) ? picked.delete(key(t)) : picked.set(key(t), t); b.setAttribute('aria-pressed', String(picked.has(key(t)))); words(); });
  };
  const list = (id, title, things, none) => h('section', { id }, h('h3', null, title), things.length ? h('div', { class: 'pp-grid' }, things.map(tile)) : h('p', { class: 'muted' }, none));
  const el = h('section', { class: 'shelf-sec pp', id: 'practice' }, h('div', { class: 'pp-head' }, h('div', null, h('h2', null, 'What to practise'), h('p', { class: 'muted' }, 'Pick the things. New pictures are made of them, never the test\u2019s own')), h('span', { class: 'grow' }), said, can ? save : null), lists);
  words();
  (async () => {
    const [a, b] = await Promise.allSettled([controlHere() ? corrected() : Promise.resolve(null), missed()]);
    const mine = a.value ?? [], test = b.value ?? [], shown = new Set([...mine, ...test].map(key)), gone = [...kept.values()].filter((t) => !shown.has(key(t)));       // picked before, and not on either list now
    const rest = (from) => gone.filter((t) => t.from === from).map((t) => ({ ...t, line: t.taken_for ? `it said ${t.taken_for}` : 'picked before' }));
    put(lists, list('practice-corrected', 'You corrected these', [...mine, ...rest('corrected')], a.status === 'rejected' ? `Mission Control did not answer: ${a.reason.message}` : a.value === null ? 'Open the Workshop through the Observatory to see what you corrected in My place.' : 'Nothing yet. When you correct a thing in My place, it shows here.'),
      list('practice-test', 'The test missed these', [...test, ...rest('test')], b.status === 'rejected' ? `The test could not be read: ${b.reason.message}` : 'The test missed nothing.'));
  })();
  return el;
}
