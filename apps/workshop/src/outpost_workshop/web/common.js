// What every Workshop page shares: the top bar (libs/web's brand.js), the theme switch, the one fetch of the API and the few element
// builders. A page draws what the API returned (ADR-0005): nothing here computes a status, a stage or a filter.
import { mountTopBar } from '../lib/brand.js';
import { mountProvenance } from '../lib/provenance.js';
import { glyph, label } from '../lib/status.js';
import { lazyOpen } from '../lib/lazy.js';

// an API path has no leading slash: it is appended to `api/v1/`, which is relative to the page's <base>
export async function api(path) {
  let r;
  try { r = await fetch('api/v1/' + path); } catch (e) {
    // a GET is safe to ask again, once: the browser fails the requests that are waiting for a connection when the machine's network configuration changes (net::ERR_NETWORK_CHANGED), and a page
    // that took that for the answer showed "could not load" until it was reloaded
    await new Promise((done) => setTimeout(done, 300));
    r = await fetch('api/v1/' + path);
  }
  const body = await r.json();
  if (!r.ok) throw new Error(`${body.error.code}: ${body.error.message}`);
  return body;
}

// The reader's token (ADR-0042's amendment of 2026-12-23), typed once into the unit page of a machine that is not the reader's. It is kept in sessionStorage and nowhere else, so it
// goes with the tab; storage may be refused (a private window, a policy), and then it lives only as long as the page does. A POST that reaches the Workshop through the Observatory's mount
// from another machine carries it as X-Workshop-Token; on loopback the header is not needed and is not sent.
const TOKEN_KEY = 'rl.reader-token';
let heldToken = '';
export function readerToken() {
  try { return sessionStorage.getItem(TOKEN_KEY) || heldToken; } catch (e) { return heldToken; }
}
export function keepReaderToken(token) {
  heldToken = token || '';
  try { if (token) sessionStorage.setItem(TOKEN_KEY, token); else sessionStorage.removeItem(TOKEN_KEY); } catch (e) { /* kept for this page only */ }
}
export const onLoopback = () => ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname);

// the Workshop's few writes (a unit, a preset): a POST of JSON, answered as the API answers
export async function post(path, body) {
  const token = onLoopback() ? '' : readerToken();
  const r = await fetch('api/v1/' + path, { method: 'POST', headers: { 'content-type': 'application/json', ...(token ? { 'x-workshop-token': token } : {}) }, body: JSON.stringify(body) });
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

// a state as a dot and its word, quiet (a status in a list that is fine or merely a fact): the dot is the status colour, the word is never left out
export const dotWord = (status, word, extra = {}) => h('span', { class: 'dotw', 'data-status': status, ...extra }, h('i', { 'aria-hidden': 'true' }), word);

// Under the Observatory's workshop mount the run's page is on this origin, at the Observatory's root (one level above the Workshop's root, the page's base);
// the installation's URL (loopback on the X3) would be wrong there. Anywhere else it is the absolute one.
const WORKSHOP_ROOT = new URL('.', document.baseURI);
export const underMount = (x) => Boolean(x.path) && WORKSHOP_ROOT.pathname.split('/').filter(Boolean).at(-1) === 'workshop';
export const runHref = (x) => (underMount(x) ? new URL(`../${x.path}`, WORKSHOP_ROOT).href : x.href);

// an external link is an https:// one (a sensor page is validated so, a reader's own words are not): anything else is shown as text, never as a link that could run
export const link = (text, href, external = false) => (external && !/^https:\/\/[^\s/?#]/.test(href) ? h('span', { class: 'why' }, text, ' (not a link)')
  : h('a', { href, ...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {}) }, text));
// which catalog a model was read from (RFC-0046 A2): where a page lives decides who sees it, so every model says "shared", "private" or "other:<folder>"
export const catalogTag = (label) => h('span', { class: 'catalog-tag', 'data-catalog': label }, badge('neutral', label));
export const unitHref = (label) => 'units/' + encodeURIComponent(label);
export const sensorHref = (id) => 'sensors/' + encodeURIComponent(id);

// every address in the Workshop is relative to the page's <base> (the Workshop's root: `./` on a page at one level, `../` on /units/x and /sensors/x), so it can be
// mounted under a prefix; a module's own imports are relative to the module
export const SECTIONS = [['Projects', 'projects'], ['Worlds', 'worlds'], ['My devices', './'], ['Sensors', 'sensors'], ['Drivers', 'drivers'], ['Find devices', 'discover'], ['Learn', 'learn']];

// the theme control is an icon (UXS-003): the sun on a dark page, the moon on a light one, both stroked in the text colour
const ICONS = {
  light: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><path d="M13 9.5A5.5 5.5 0 0 1 6.5 3a5.5 5.5 0 1 0 6.5 6.5z"/></svg>',
  dark: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><circle cx="8" cy="8" r="2.8"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1"/></svg>',
};

// compact density on a desk, regular under 720 px where a finger needs the 44 px target (ui.css gives .ui-btn and .ui-input their tap height under regular)
function density() {
  const mq = matchMedia('(max-width: 719.98px)');
  const set = () => { document.documentElement.dataset.density = mq.matches ? 'regular' : 'compact'; };
  set();
  mq.addEventListener('change', set);
}

let bar = null;

// The bar and the footer of every page (UXS-003): the crumbs "<section> / <thing>", the pills, the theme icon, and the provenance footer.
// `thing` is the page's own name (a unit's label, a sensor's name); a page that learns it from the API calls `setThing` once it has it.
// `parts` is what the page shows, in the footer's words: `real` (said as Live), `derived`, `notShown`.
export function shell(section, thing = null, parts = {}) {
  density();
  const theme = h('button', { class: 'ui-btn ui-btn--icon', type: 'button', 'aria-label': 'Switch between light and dark' });
  const effective = () => document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  const paint = () => { theme.innerHTML = ICONS[effective()]; };
  theme.addEventListener('click', () => {
    const next = effective() === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('rl.theme', next); } catch (e) { /* storage may be off */ }
    paint();
  });
  paint();
  bar = mountTopBar(document.querySelector('header.top'), { app: 'workshop', themeControl: theme, nav: [], crumbs: crumbsOf(section, thing), commands: true });
  wireCommands(theme, effective);
  mountProvenance(document.getElementById('prov'), { live: true, ...parts });
  return document.getElementById('app');
}

// The Commands palette (commands.js, with libs/web/palette): loaded the first time it is asked for, by the bar's button or Ctrl/Cmd+K, never by the first paint
// (lazy.js is small and has no import). The units and the sensor pages it offers are asked for each time it opens, from the API.
function wireCommands(theme, themeNow) {
  const module = () => import('./commands.js');
  lazyOpen({
    button: bar.commands,
    before: async () => (await module()).refresh(),
    load: async () => (await module()).mount({ theme: () => theme.click(), themeNow }),
    onError: (message) => document.getElementById('app').prepend(h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', message)),
  });
}

const crumbsOf = (section, thing) => ({
  section: { label: section, items: SECTIONS.map(([label, href]) => ({ label, href, current: label === section })) },
  path: thing ? [{ label: thing }] : [],
});

export function setThing(section, thing) { bar.setCrumbs(crumbsOf(section, thing)); }

// the bar's pills, number first (UXS-003): [[number, words]]; the numbers are the API's
export function pills(list) {
  document.querySelector('[data-slot="pills"]').replaceChildren(...list.map(([n, words]) => h('span', { class: 'pill' }, h('b', { class: 'num' }, n), ' ' + words)));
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

// h() sets attributes only, so a click is attached after the element is made
export const click = (el, fn) => { el.addEventListener('click', fn); return el; };

// what stands where a thing has no photo: its kind's icon (`words`: the API's kind_words), or a given path, drawn large on the kind's ground
export function drawing(path) {
  const art = icon(path, 72);
  art.classList.add('kind-art');
  return { art };
}

// A kind as a list shows it: the colour it belongs to (parts.js's KINDS) and its plain word. The API's kinds are finer than the colours: three of them measure a distance.
// One the table does not know shows the API's own short word and no colour.
const KIND_LOOK = { depth_image: ['depth', 'Depth'], image: ['picture', 'Pictures'], camera: ['picture', 'Camera'], detections: ['detect', 'Finds objects'], range: ['range', 'Distance'], tof8x8: ['range', 'Distance grid'],
  scan2d: ['range', 'All round'], colour: ['light', 'Colour'], imu: ['motion', 'Motion'], gyro: ['motion', 'Turning'], odometry: ['motion', 'Travel'], touch: ['touch', 'Touch'] };
const rank = (k) => (k in KIND_LOOK ? Object.keys(KIND_LOOK).indexOf(k) : 99);
export const kindOrder = (kinds) => [...kinds].sort((a, b) => rank(a) - rank(b));
const plain = (id) => (id[0]?.toUpperCase() ?? '') + id.slice(1).replaceAll('_', ' ');
export const kindLook = (k, words = {}) => ({ id: k, kind: KIND_LOOK[k]?.[0] ?? null, word: KIND_LOOK[k]?.[1] ?? words[k]?.short ?? plain(k) });

// a kind's glyph is the kind table's own path data (`icon`), drawn in a 16 px box in the text colour
export function icon(d, size = 14) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  for (const [k, v] of Object.entries({ viewBox: '0 0 16 16', width: size, height: size, fill: 'none', stroke: 'currentColor', 'stroke-width': '1.2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', class: 'kind-icon' })) svg.setAttribute(k, v);
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', d);
  svg.append(path);
  return svg;
}

// a chip says how many rows choosing it gives (the API's `facets_matching`: each facet counted with the other filters applied); none is dimmed, not hidden.
// `state` is the page's view and `change` its way to a new one
export function chipOf(state, change) {
  return (key, value, text, n, extra = {}) => {
    const on = state[key] === value;
    return click(h('button', { type: 'button', class: 'fchip' + (n === 0 && !on ? ' zero' : ''), 'aria-pressed': String(on), 'data-fk': `${key}=${value}`, 'data-focus': `${key}=${value}`, title: extra.title ?? null },
      extra.icon ?? null, text, n === null ? null : h('span', { class: 'n' }, n)), () => change({ [key]: on ? '' : value }));
  };
}

// the pager's buttons from the API's `page` and `pages`: the first, the last and the neighbours of the current page; `go(page)` changes the view
export function pageButtons(r, go) {
  const cur = r.page, n = r.pages;
  const num = (p) => click(h('button', { type: 'button', class: 'ui-btn', 'aria-current': p === cur ? 'page' : null, 'data-page': p, 'data-focus': 'page-' + p }, p), () => go(p));
  const shown = [...new Set([1, cur - 1, cur, cur + 1, n].filter((p) => p >= 1 && p <= n))].sort((a, b) => a - b);
  const items = shown.flatMap((p, i) => [i && p - shown[i - 1] > 1 ? h('span', { class: 'gap', 'aria-hidden': 'true' }, '…') : null, num(p)]);
  return [click(h('button', { type: 'button', class: 'ui-btn', id: 'prev', 'data-focus': 'prev', disabled: cur <= 1 }, 'Previous'), () => go(cur - 1)), items,
    click(h('button', { type: 'button', class: 'ui-btn', id: 'next', 'data-focus': 'next', disabled: cur >= n }, 'Next'), () => go(cur + 1))];
}

// a count with its noun, the noun in the singular for 1: plural(1, 'model') is "1 model", plural(2, 'model') "2 models"
export const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;

// How a reader is started and named, for the first-run steps of My devices and Drivers: the command with its placeholders (DRIVER, NAME and the three ports are the
// operator's to choose), the installation file's `readers` entry that names it, and the docs. The Workshop serves no docs, so the link is the docs site's.
const READER_COMMAND = 'outpost-sensor serve --device DRIVER --name NAME --control-port P --ws-port P --recordings-port P --installation FILE';
const READER_ENTRY = '{"readers": {"NAME": {"control": P, "ws": P, "recordings": P}}}';
export function readerStart() {
  return h('div', { class: 'reader-start', 'data-reader-start': '' },
    h('ol', { class: 'reader-steps' },
      h('li', null, h('b', null, 'Plug the sensor in and start its reader'), h('p', { class: 'why' }, 'You choose the driver, the name and three free ports.'), h('code', { class: 'mono cmd', 'data-cmd': 'start' }, READER_COMMAND)),
      h('li', null, h('b', null, 'Tell the Workshop about it'), h('p', { class: 'why' }, 'In the installation file the Workshop is started with (--installation), under "readers".'), h('code', { class: 'mono cmd', 'data-cmd': 'entry' }, READER_ENTRY))),
    h('p', { class: 'why' }, link('The command-line guide', 'https://chipi.github.io/outpost/guides/command-line/', true), ' (the lab\'s docs site) has every flag.'));
}
