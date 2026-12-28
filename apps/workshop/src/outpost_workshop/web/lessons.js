// A lesson, drawn (RFC-0049 section 3.4): what `GET /lessons/{id}?sensor=ID` answers, for the Learn page and for "How it works" on a sensor page and a unit page. The words are the lesson's
// own, the numbers in them are the API's (a slot's `text`, its label and its evidence) and so are the numbers table, the physics checks and the credits: nothing here computes (ADR-0005).
// A section the API does not give is not drawn. The Markdown of a level file is the small subset the lessons use (headings, paragraphs, lists, `code`, **bold**, *italic*), with TeX between `$...$` and
// `$$...$$` (KaTeX) and a `:::figure PATH` block (an SVG the API sends with the lesson, and its caption).
import { api, badge, click, h, link, put } from './common.js';
import { needSheet } from '../lib/sheet.js';

const OPEN = '\uE000', CLOSE = '\uE001', MOPEN = '\uE002', MCLOSE = '\uE003';   // a slot or a formula in the text, by its index: its own text is never read as Markdown
const TOKEN = new RegExp(`[${OPEN}${MOPEN}](\\d+)[${CLOSE}${MCLOSE}]`, 'g');

// KaTeX (libs/web/vendor/npm/README.md): a script that sets window.katex and a stylesheet, fetched the first time a lesson is drawn. A formula is its TeX in a node until the script is
// there, then set in type; a lesson read before that (or with the script lost) still shows its TeX, never an empty place.
const KATEX = '../lib/vendor/npm/katex@0.19.1/dist/';
let katexReady = null;
function loadKatex() {
  if (!katexReady) {
    needSheet(import.meta.url, `${KATEX}katex.min.css`);
    katexReady = import('../lib/vendor/npm/katex@0.19.1/dist/katex.min.js').then(() => window.katex);
  }
  return katexReady;
}
function typeset(root) {
  const nodes = [...root.querySelectorAll('[data-tex]')];
  if (!nodes.length) return Promise.resolve();
  return loadKatex().then((k) => {
    for (const n of nodes) k.render(n.dataset.tex, n, { displayMode: n.classList.contains('les-display'), throwOnError: false, strict: false, output: 'htmlAndMathml' });
  }, () => { /* the TeX stays as the node's text */ });
}
const tex = (src, display = false) => h(display ? 'div' : 'span', { class: display ? 'les-math les-display' : 'les-math', 'data-tex': src.trim() }, src.trim());

// "name: text" for a number's tooltip: its label, and for a formula the expression it came from
const slotTitle = (e) => (e.evidence && e.evidence.kind === 'derived' ? `${e.label}: ${e.name} = ${e.evidence.expr}` : e.label);

function slotNode(e) {
  return h('span', { class: 'slot n', 'data-slot': e.name, 'data-label': e.label, title: slotTitle(e) }, e.text);
}

// the lesson's TeX between `$...$` (inline, within a paragraph) and `$$...$$` (display, may span lines); `\$` is a dollar sign. The same reading as lesson.py's `math_spans`, which the lint holds
// every lesson to, so a formula the lint accepts is one found here
function mathSplit(src, maths) {
  let out = '', i = 0;
  const close = (from, delim, para) => {
    for (let j = from; j < src.length; j++) {
      if (src[j] === '\\') { j++; continue; }
      if (src.startsWith(delim, j)) return j;
      if (para && src[j] === '\n' && /^[ \t]*\n/.test(src.slice(j + 1))) return -1;
    }
    return -1;
  };
  while (i < src.length) {
    if (src[i] === '\\') { out += src[i + 1] === '$' ? '$' : src.slice(i, i + 2); i += 2; continue; }
    const display = src.startsWith('$$', i);
    if (display || src[i] === '$') {
      const at = i + (display ? 2 : 1), j = close(at, display ? '$$' : '$', !display);
      if (j >= 0) {
        maths.push({ tex: src.slice(at, j), display });
        out += display ? `\n\n${MOPEN}${maths.length - 1}${MCLOSE}\n\n` : `${MOPEN}${maths.length - 1}${MCLOSE}`;
        i = j + (display ? 2 : 1);
        continue;
      }
    }
    out += src[i++];
  }
  return out;
}

function inline(text, ctx) {
  const out = [];
  const expand = (s) => s.split(new RegExp(`([${OPEN}${MOPEN}]\\d+[${CLOSE}${MCLOSE}])`)).map((x) => {
    const m = /^([\uE000\uE002])(\d+)/.exec(x);
    return m ? (m[1] === OPEN ? slotNode(ctx.slots[Number(m[2])]) : tex(ctx.maths[Number(m[2])].tex)) : x;
  }).filter((x) => x !== '');
  const re = new RegExp(`\`([^\`]+)\`|\\*\\*([^*]+)\\*\\*|\\*([^*\\s][^*]*)\\*`, 'g');
  let at = 0, m;
  while ((m = re.exec(text))) {
    out.push(...expand(text.slice(at, m.index)));
    if (m[1] !== undefined) out.push(h('code', { class: 'mono' }, expand(m[1])));
    else if (m[2] !== undefined) out.push(h('strong', null, inline(m[2], ctx)));
    else out.push(h('em', null, inline(m[3], ctx)));
    at = m.index + m[0].length;
  }
  out.push(...expand(text.slice(at)));
  return out;
}

// a paragraph of text as words only (a figure's accessible name): a number is its text, a formula its TeX
const plain = (text, ctx) => text.replace(TOKEN, (_, i, o, k) => (text[o] === OPEN ? ctx.slots[Number(i)].text : ctx.maths[Number(i)].tex.trim()));

// a figure's SVG, drawn inline so it takes the page's colours (currentColor and the tokens' variables); each `data-value` is filled with the API's text of that value, so the figure
// computes nothing either
function figure(path, chart, caption, ctx) {
  const src = chart ? (ctx.charts[path] || {}).svg : ctx.figures[path];
  const holder = h('div', { class: 'les-svg' });
  if (src) {
    const svg = document.importNode(new DOMParser().parseFromString(src, 'image/svg+xml').documentElement, true);
    svg.removeAttribute('width'); svg.removeAttribute('height');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', plain(caption[0] || '', ctx));
    svg.querySelectorAll('[data-value]').forEach((t) => { const e = ctx.values[t.getAttribute('data-value')]; if (e) t.textContent = e.text; });
    holder.append(svg);
  }
  const paras = caption.map((t, i) => h('p', { class: i ? 'les-draws' : 'les-cap' }, inline(t, ctx)));
  return h('figure', { class: chart ? 'les-figure les-chart' : 'les-figure', [chart ? 'data-chart' : 'data-figure']: path }, holder, h('figcaption', null, paras));
}

const HEAD = /^(#{1,3})\s+(.*)$/, ITEM = /^[-*]\s+/, FIG = /^:::(figure|chart)\s+(\S+)\s*$/;

function blocks(src, ctx) {
  const lines = src.split('\n'), out = [];
  let i = 0;
  while (i < lines.length) {
    const ln = lines[i];
    if (!ln.trim()) { i++; continue; }
    const fg = FIG.exec(ln.trim());
    if (fg) {
      const body = [];
      i++;
      while (i < lines.length && lines[i].trim() !== ':::') body.push(lines[i++]);
      i++;
      out.push(figure(fg[2], fg[1] === 'chart', body.join('\n').split(/\n\s*\n/).map((p) => p.replace(/\s*\n\s*/g, ' ').trim()).filter(Boolean), ctx));
      continue;
    }
    const hd = HEAD.exec(ln);
    if (hd) { out.push(h(`h${hd[1].length + 2}`, { class: 'les-h' }, inline(hd[2], ctx))); i++; continue; }
    if (ITEM.test(ln)) {
      const items = [];
      while (i < lines.length && ITEM.test(lines[i])) {
        let t = lines[i].replace(ITEM, '');
        i++;
        while (i < lines.length && /^\s+\S/.test(lines[i])) { t += ' ' + lines[i].trim(); i++; }
        items.push(t);
      }
      out.push(h('ul', { class: 'les-list' }, items.map((t) => h('li', null, inline(t, ctx)))));
      continue;
    }
    const buf = [];
    while (i < lines.length && lines[i].trim() && !HEAD.test(lines[i]) && !ITEM.test(lines[i]) && !FIG.test(lines[i].trim())) { buf.push(lines[i].trim()); i++; }
    const text = buf.join(' ');
    const only = new RegExp(`^${MOPEN}(\\d+)${MCLOSE}$`).exec(text);
    if (only && ctx.maths[Number(only[1])].display) out.push(tex(ctx.maths[Number(only[1])].tex, true));
    else out.push(h('p', { class: /^`[^`]+`$/.test(text) ? 'les-eq' : null }, inline(text, ctx)));
  }
  return out;
}

// a level's text from `parts` (the file cut at its slots), without the closing Sources list: the credits are drawn once for the lesson, from `sources`
function levelBody(level, d) {
  const slots = [], maths = [];
  const joined = level.parts.map((p) => {
    if (p.slot === undefined) return p.text;
    if (p.slot === 'sources') return '';
    slots.push(d.values[p.slot] ?? { name: p.slot, text: p.text, label: '' });
    return `${OPEN}${slots.length - 1}${CLOSE}`;
  }).join('');
  const cut = joined.lastIndexOf('\n## Sources');
  return blocks(mathSplit(cut < 0 ? joined : joined.slice(0, cut), maths), { slots, maths, values: d.values, figures: d.figures || {}, charts: d.charts || {} });
}

// where a number comes from, in a table cell: the page's fact, the constant's source, the assumption's reason, the formula
function whereFrom(e) {
  const ev = e.evidence;
  if (ev.kind === 'fact') return [link(ev.document || ev.page, ev.page), ' ', h('span', { class: 'why' }, ev.key)];
  if (ev.kind === 'constant') return link(new URL(ev.source).host, ev.source, true);
  if (ev.kind === 'assumed') return h('span', { class: 'why' }, ev.why);
  return h('span', { class: 'mono why' }, ev.expr);
}

function numbers(values) {
  const rows = Object.values(values);
  if (!rows.length) return null;
  return h('details', { class: 'les-numbers' }, h('summary', null, `Numbers (${rows.length})`),
    h('table', { class: 'list les-table' }, h('thead', null, h('tr', null, ['Name', 'Value', 'What it is', 'Where from'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, rows.map((e) => h('tr', { 'data-name': e.name },
        h('td', { 'data-label': 'Name' }, h('span', { class: 'les-math les-sym', 'data-tex': e.tex || `\\mathrm{${e.name.replace(/_/g, '\\_')}}`, title: e.name }, e.name)),
        h('td', { 'data-label': 'Value' }, h('span', { class: 'n' }, e.text)),
        h('td', { 'data-label': 'What it is' }, e.label),
        h('td', { 'data-label': 'Where from' }, whereFrom(e)))))));
}

// academic and authoritative reading on the lesson's topic, apart from the credits of its numbers: a fold, closed, one entry each with what it covers
function reading(list) {
  if (!list || !list.length) return null;
  return h('details', { class: 'les-reading' }, h('summary', null, `Further reading (${list.length})`),
    h('ul', { class: 'les-readlist' }, list.map((r) => h('li', { 'data-reading': r.url },
      h('div', { class: 'les-credit' }, `${r.authors} (${r.year}). `, link(r.title, r.url, true), `. ${r.venue}.`), h('div', { class: 'why' }, `Covers: ${r.covers}`)))));
}

const VERDICT = { agrees: 'ok', disagrees: 'error', implies: 'neutral', not_computed: 'warn' };

function checks(list) {
  if (!list.length) return null;
  return h('details', { class: 'les-checks' }, h('summary', null, `Checks of the page's facts (${list.length})`),
    h('ul', { class: 'les-list' }, list.map((c) => h('li', { 'data-verdict': c.verdict, 'data-fact': c.fact },
      badge(VERDICT[c.verdict] || 'neutral', c.verdict.replace('_', ' ')), ' ', h('span', { class: 'mono' }, c.fact), ': ',
      c.working ? [h('span', { class: 'n' }, c.working), ', the page says ', h('span', { class: 'n' }, `${c.fact_value} ${c.fact_unit || ''}`.trim())] : c.error,
      c.note ? h('div', { class: 'why' }, c.note) : null))));
}

// one credit as one line: what it is, then the document, its host and the date read; the maker's words are in a fold of their own
function credit(s) {
  if (s.kind === 'text') return h('li', { 'data-source': 'text' }, h('details', { class: 'more' }, h('summary', null, 'The lesson\'s own wording: where it comes from'), h('p', { class: 'why' }, s.text)));
  const ev = s.evidence;
  const line = [h('span', { class: 'mono' }, s.name), ' ', h('span', { class: 'n' }, s.text), ' ', h('span', { class: 'why' }, s.label)];
  if (ev.kind === 'assumed') return h('li', { 'data-source': s.name }, h('div', { class: 'les-credit' }, line, ' \u00b7 ', h('span', { class: 'why' }, ev.why)));
  return h('li', { 'data-source': s.name },
    h('div', { class: 'les-credit' }, line, ' \u00b7 ', ev.kind === 'fact' ? [link(ev.document || ev.page, ev.page), ' \u00b7 '] : null, link(new URL(ev.source).host, ev.source, true), ` \u00b7 read ${ev.read_at}`),
    h('details', { class: 'more' }, h('summary', null, 'Quote'), h('q', { class: 'fact-quote' }, ev.quote), ev.locator ? h('div', { class: 'why' }, ev.locator) : null));
}

// the lesson as the API answered it: its sections (one shown at a time), then its numbers, its checks and its credits. `o.level` is the section shown, `o.onLevel(id)` hears a change
export function lessonView(d, o = {}) {
  const shown = d.levels.some((l) => l.id === o.level) ? o.level : d.levels[0].id;
  const bodies = d.levels.map((l) => h('section', { class: 'les-level', 'data-level': l.id, hidden: l.id !== shown }, levelBody(l, d)));
  const buttons = d.levels.map((l) => click(h('button', { type: 'button', class: 'fchip', 'data-level': l.id, 'aria-pressed': String(l.id === shown) }, l.title), () => {
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.level === l.id)));
    bodies.forEach((s) => { s.hidden = s.dataset.level !== l.id; });
    if (o.onLevel) o.onLevel(l.id);
  }));
  const view = h('div', { class: 'les-content' },
    d.levels.length > 1 ? h('div', { class: 'fchips les-levels', role: 'group', 'aria-label': 'Sections' }, buttons) : null,
    numbers(d.values), h('div', { class: 'les-body' }, bodies), checks(d.checks), reading(d.further_reading),
    d.sources.length ? h('details', { class: 'les-sources-box' }, h('summary', null, `Sources (${d.sources.length})`), h('ul', { class: 'les-sources' }, d.sources.map(credit))) : null);
  typeset(view);
  return view;
}

// "How it works" (a sensor page's tab and a unit page's): the lessons that cover one sensor, one at a time. A chip for each lesson (a link to `?tab=how&lesson=ID`, the first open); the one
// shown is asked for as `GET /lessons/{id}?sensor=` when chosen and kept. `listed` is the sensor answer's `lessons`; a lesson that cannot be drawn says why
export function howItWorks(sensorId, listed) {
  const asked = new URLSearchParams(location.search).get('lesson');
  let shown = listed.some((l) => l.id === asked) ? asked : listed[0].id, chosen = listed.some((l) => l.id === asked) ? asked : null;
  const cache = new Map();
  const slot = h('div', { class: 'how-slot' });
  const href = (id) => `${location.pathname}?tab=how&lesson=${encodeURIComponent(id)}`;
  const chips = listed.map((lz) => click(h('a', { class: 'fchip', href: href(lz.id), 'data-lesson': lz.id, 'aria-current': String(lz.id === shown) }, lz.title), (e) => {
    e.preventDefault();
    chosen = lz.id;
    history.replaceState(null, '', href(lz.id));
    show(lz.id);
  }));
  const el = h('div', { class: 'how-lessons', 'data-sensor': sensorId }, h('nav', { class: 'fchips les-chips', 'aria-label': 'Lessons' }, chips), slot);
  async function article(lz) {
    const head = h('header', null, h('h3', { class: 'les-title' }, lz.title),
      h('a', { class: 'les-learn', 'data-learn': '', href: `learn?sensor=${encodeURIComponent(sensorId)}#${lz.id}` }, 'On the Learn page'));
    try { return h('article', { class: 'lesson', id: lz.id, 'data-lesson': lz.id }, head, lessonView(await api(`lessons/${encodeURIComponent(lz.id)}?sensor=${encodeURIComponent(sensorId)}`))); } catch (e) {
      return h('article', { class: 'lesson', id: lz.id, 'data-lesson': lz.id }, head, h('p', { class: 'error', role: 'alert' }, badge('error', 'could not load'), ' ', e.message));
    }
  }
  async function show(id) {
    shown = id;
    chips.forEach((c) => c.setAttribute('aria-current', String(c.dataset.lesson === id)));
    if (!cache.has(id)) {
      put(slot, h('p', { class: 'muted' }, 'Loading...'));
      cache.set(id, await article(listed.find((l) => l.id === id)));
    }
    if (shown === id) put(slot, cache.get(id));
  }
  let started = false;
  return { el, current: () => chosen, choose(id) { chosen = id; started = true; return show(id); }, load() { if (started) return null; started = true; return show(shown); } };
}
