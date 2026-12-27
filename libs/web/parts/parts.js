// The list and page parts every app may use (UXS-002 section 4): a picture tile and the same item as a row, the list's filters and its grid or list
// switch, the head of an inner page, a fold, and an empty list. They draw what they are given: text only, never markup, and a state's word and
// status come from the caller. parts.css has the looks; it is linked the first time one is used.
import { STATUS, glyph } from '../status.js';
import { needSheet } from '../sheet.js';
import { createLayoutStore } from '../layout/store.js';

export const KINDS = ['depth', 'picture', 'detect', 'range', 'light', 'motion', 'touch', 'robot'];
export const GROUNDS = ['cut', 'paper', 'dark'];   // how a picture sits: cut out on its kind's colour, a white-backed photo on a tinted card, a dark photo on dark

const SVG = 'http://www.w3.org/2000/svg';
const DRAWN = { grid: 'M2.5 2.5h4.5v4.5h-4.5zM9 2.5h4.5v4.5h-4.5zM2.5 9h4.5v4.5h-4.5zM9 9h4.5v4.5h-4.5z', list: 'M2.5 4h.5M5.5 4h8M2.5 8h.5M5.5 8h8M2.5 12h.5M5.5 12h8', caret: 'M6 3.5l4.5 4.5L6 12.5' };

function el(tag, attrs, ...kids) {
  needSheet(import.meta.url, './parts.css');
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? '' : v);
  e.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false).map((k) => (k instanceof Node ? k : String(k))));
  return e;
}

function drawn(name) {
  const svg = document.createElementNS(SVG, 'svg');
  for (const [k, v] of Object.entries({ viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.4', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', class: 'rl-ico' })) svg.setAttribute(k, v);
  const path = document.createElementNS(SVG, 'path');
  path.setAttribute('d', DRAWN[name]);
  svg.append(path);
  return svg;
}

const known = (kind) => (KINDS.includes(kind) ? kind : null);

// a state: its glyph, its word and its colour together; `status` is one of status.js's. With no status it is a plain word ("You have one"), not a state
export function stateMark({ status = null, word }) {
  if (status !== null && !STATUS.includes(status)) throw new RangeError(`stateMark: no status ${JSON.stringify(status)}`);
  return el('span', { class: 'rl-state', 'data-status': status }, status ? el('span', { class: 'ui-glyph', 'aria-hidden': 'true' }, glyph(status)) : null, word);
}

// what a thing measures, each as its colour and its word: [{kind, word}]
export const kindWords = (kinds) => el('span', { class: 'rl-kinds' }, kinds.map((k) => el('span', { 'data-rl-kind': known(k.kind) }, el('i', { 'aria-hidden': 'true' }), k.word)));

// the picture of an item: {src, alt, ground} for an image, or {art: Node} for a drawing; none gives an empty ground in the kind's colour
export function picture({ kind = null, picture: p = null, state = null } = {}) {
  const ground = p && GROUNDS.includes(p.ground) ? p.ground : null;
  return el('span', { class: 'rl-pic', 'data-rl-kind': known(kind), 'data-ground': p?.art ? 'art' : ground ?? (p?.src ? null : 'none') },
    p?.art ?? (p?.src ? el('img', { src: p.src, alt: p.alt ?? '', loading: 'lazy', decoding: 'async' }) : null), state ? stateMark(state) : null);
}

// One item of a list, a link: {href, id, name, line, kinds: [{kind, word}], picture, state: {status, word}, facts: [text]}.
// as: 'tile' (a picture over its words), 'row' (one line of a list, the facts and the state at its right), 'mini' (a small tile: its picture and name)
export function item(x, as = 'tile') {
  if (!['tile', 'row', 'mini'].includes(as)) throw new RangeError(`item: no form ${JSON.stringify(as)}`);
  const kinds = x.kinds ?? [];
  const lead = { kind: x.kinds?.[0]?.kind, picture: x.picture };
  return el('a', { class: `rl-item rl-item--${as}`, href: x.href, 'data-item': x.id ?? null, 'data-rl-kind': known(lead.kind) },
    picture({ ...lead, state: as === 'row' ? null : x.state }),
    el('span', { class: 'rl-text' }, el('b', null, x.name), as !== 'mini' && x.line ? el('span', { class: 'rl-line' }, x.line) : null, as === 'tile' && kinds.length ? kindWords(kinds) : null),
    as !== 'row' ? null : [kindWords(kinds), (x.facts ?? []).map((f) => el('span', { class: 'rl-fact' }, f)), el('span', { class: 'rl-end' }, x.state ? stateMark(x.state) : null)]);
}

export const items = (list, view) => el('div', { class: view === 'list' ? 'rl-list' : 'rl-grid', role: 'list' }, list.map((x) => el('div', { role: 'listitem' }, item(x, view === 'list' ? 'row' : 'tile'))));

// a filter chip: pressed or not; `kind` gives it its colour's dot, `n` the number of items choosing it gives
export function filterChip({ word, kind = null, n = null, on = false, key = null }) {
  return el('button', { type: 'button', class: 'rl-filter', 'aria-pressed': String(on), 'data-rl-kind': known(kind), 'data-focus': key, 'data-none': n === 0 && !on },
    known(kind) ? el('i', { 'aria-hidden': 'true' }) : null, word, n === null ? null : el('span', { class: 'rl-n' }, n));
}

// The view a list page is in, "<app>/<page>", kept in this browser by layout/store.js in the scope of the views; the grid until one is chosen.
// The scope is never an app's own: the store fits what is saved in a scope to one shape, so a second shape there would drop that app's layouts.
export function keptView(page, storage) {
  if (!/^[a-z-]+\/[a-z-]+$/.test(page)) throw new RangeError(`keptView: a page is "<app>/<page>", not ${JSON.stringify(page)}`);
  const store = createLayoutStore({ app: 'views', storage });
  return { get: () => (store.get().views[page] === 'list' ? 'list' : 'grid'), set: (v) => store.save('default', { views: { ...store.get().views, [page]: v } }) };
}

// the grid or list switch of a page
export function viewSwitch({ page, onChange, storage }) {
  const { get: kept, set } = keptView(page, storage);
  const buttons = [['grid', 'Grid'], ['list', 'List']].map(([v, word]) => el('button', { type: 'button', 'data-view': v, 'data-focus': 'view-' + v }, drawn(v), word));
  const paint = () => { for (const b of buttons) b.setAttribute('aria-pressed', String(b.dataset.view === kept())); };
  for (const b of buttons) {
    b.addEventListener('click', () => {
      if (b.dataset.view === kept()) return;
      set(b.dataset.view);
      paint();
      onChange(kept());
    });
  }
  paint();
  const box = el('span', { class: 'rl-switch', role: 'group', 'aria-label': 'View' }, buttons);
  return { el: box, get view() { return kept(); } };
}

// the head of an inner page: its name, one line, its actions at the right
export const pageHead = (title, line = null, actions = []) => el('header', { class: 'rl-head' }, el('div', null, el('h1', null, title), line ? el('p', null, line) : null), el('div', { class: 'rl-actions' }, actions));

// a fold: a native <details> with its title and, at the right, what it holds or its state in a few words; `status` marks a hint that needs a look
export function fold(title, hint, body, { open = false, id = null, status = null } = {}) {
  return el('details', { class: 'rl-fold', id, open }, el('summary', null, drawn('caret'), el('b', null, title), hint ? (status ? stateMark({ status, word: hint }) : el('span', { class: 'rl-hint' }, hint)) : null), el('div', { class: 'rl-fold-body' }, body));
}

// a list with nothing to show: what is so, and the one thing to do about it
export const empty = (title, line = null, action = null) => el('div', { class: 'rl-empty' }, el('b', null, title), line ? el('p', null, line) : null, action);
