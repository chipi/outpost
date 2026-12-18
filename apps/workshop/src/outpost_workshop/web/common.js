// What every Workshop page shares: the top bar (libs/web's brand.js), the theme switch, the one fetch of the API and the few element
// builders. A page draws what the API returned (ADR-0005): nothing here computes a status, a stage or a filter.
import { mountTopBar } from '../lib/brand.js';
import { glyph, label } from '../lib/status.js';

// an API path has no leading slash: it is appended to `api/v1/`, which is relative to the page's <base>
export async function api(path) {
  const r = await fetch('api/v1/' + path);
  const body = await r.json();
  if (!r.ok) throw new Error(`${body.error.code}: ${body.error.message}`);
  return body;
}

// the Workshop's few writes (a unit, a preset): a POST of JSON, answered as the API answers
export async function post(path, body) {
  const r = await fetch('api/v1/' + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const out = await r.json();
  if (!r.ok) throw new Error(`${out.error.code}: ${out.error.message}`);
  return out;
}

// h('a', {href}, 'text', node...): text only, never markup, so a page's or a unit's own words cannot inject any
export function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? '' : v);
  for (const k of kids.flat(Infinity)) if (k !== null && k !== undefined && k !== false) e.append(k instanceof Node ? k : String(k));
  return e;
}

// a state is its glyph, its word and its status colour together (status.js, ui.css), never the colour alone
export function badge(status, word) {
  return h('span', { class: 'ui-badge', 'data-status': status }, h('span', { class: 'ui-glyph', 'aria-hidden': 'true' }, glyph(status)), word ?? label(status));
}

// an external link is an https:// one (a sensor page is validated so, a reader's own words are not): anything else is shown as text, never as a link that could run
export const link = (text, href, external = false) => (external && !/^https:\/\/[^\s/?#]/.test(href) ? h('span', { class: 'why' }, text, ' (not a link)')
  : h('a', { href, ...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {}) }, text));
// which catalog a model was read from (RFC-0046 A2): where a page lives decides who sees it, so every model says "shared", "private" or "other:<folder>"
export const catalogTag = (label) => h('span', { class: 'catalog-tag', 'data-catalog': label }, badge('neutral', label));
export const unitHref = (label) => 'units/' + encodeURIComponent(label);
export const sensorHref = (id) => 'sensors/' + encodeURIComponent(id);

// every address in the Workshop is relative to the page's <base> (the Workshop's root: `./` on a page at one level, `../` on /units/x and /sensors/x), so it can be
// mounted under a prefix; a module's own imports are relative to the module
const NAV = [['Inventory', './'], ['Sensors', 'sensors'], ['Discover', 'discover'], ['Drivers', 'drivers']];

export function shell(current) {
  const theme = h('button', { class: 'ui-btn', type: 'button', 'aria-label': 'Switch between light and dark' });
  const effective = () => document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  const paint = () => { theme.textContent = effective() === 'light' ? 'Dark' : 'Light'; };
  theme.addEventListener('click', () => {
    const next = effective() === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('rl.theme', next); } catch (e) { /* storage may be off */ }
    paint();
  });
  paint();
  mountTopBar(document.querySelector('header.top'), { app: 'workshop', themeControl: theme, nav: NAV.map(([text, href]) => ({ label: text, href, current: text === current })) });
  return document.getElementById('app');
}

// replaceChildren takes its children one by one, not as a list: this flattens, and leaves out what is absent
export function put(el, ...kids) {
  el.replaceChildren(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));
}

export function fail(main, e) {
  put(main, h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', e.message));
}

export function table(headers, rows) {
  return h('table', { class: 'list' }, h('thead', null, h('tr', null, headers.map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', null, rows.map((cells) => h('tr', null, cells.map((c, i) => h('td', { 'data-label': headers[i] }, c))))));
}
