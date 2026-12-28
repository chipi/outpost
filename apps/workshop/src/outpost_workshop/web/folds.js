// The folds of a thing's page (a sensor, a device): what stands behind its front, each closed until asked for, each with its own address. `?tab=KEY` names the fold opened last;
// an address with one opens and lands on it. `opened(key)` runs when one opens and may give a promise of what it loads; `extra(key)` adds to its address.
import { h } from './common.js';
import { fold } from '../lib/parts/parts.js';

const MOVED = { record: 'runs' };      // an address from when the page had tabs
const TYPING = 'input, select, textarea, [role=dialog], .vw-pop, .vw-fold-pop';      // what takes Escape itself

export function pageFolds({ opened = () => null, extra = () => '' } = {}) {
  let tab = new URLSearchParams(location.search).get('tab');
  if (tab in MOVED) tab = MOVED[tab];
  const asked = tab;
  const at = (k) => document.getElementById('fold-' + k);
  // only the fold's own words in the address change: whatever else it carries stays
  const keep = (k) => {
    tab = k;
    const q = new URLSearchParams(location.search);
    for (const own of ['tab', 'lesson']) q.delete(own);
    const now = [k ? `tab=${k}${extra(k)}` : '', q.toString()].filter(Boolean).join('&');
    history.replaceState(null, '', location.pathname + (now ? '?' + now : '') + location.hash);
  };

  // brings a fold to the top; what it loads can make a short page longer, so it is brought there again once that is in, unless the person has moved on
  function land(k, loading) {
    const go = () => at(k).scrollIntoView({ block: 'start' });
    go();
    const y = scrollY;
    if (loading) loading.then(() => { if (Math.abs(scrollY - y) < 2) go(); });
  }

  // `hint` is a few words or an element the page keeps up to date; `status` marks words that need a look
  function section(k, title, hint, body, status = null) {
    const own = [body].flat(9).some((x) => x instanceof Element && (x.id === k || x.querySelector(`#${k}`)));      // what is in it has the name already
    const el = fold(title, hint, h('div', { ...(own ? {} : { id: k }), class: 'pane-stack' }, body), { id: 'fold-' + k, open: k === tab, status });
    const head = el.querySelector('summary');
    head.id = 'tab-' + k;
    head.dataset.tab = k;
    el.addEventListener('toggle', () => {
      if (el.dataset.quiet) { delete el.dataset.quiet; return; }      // opened by the page itself: the address stays the person's
      if (el.open) { opened(k); keep(k); } else if (tab === k) keep(null);
    });
    el.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !e.defaultPrevented && el.open && !e.target.closest(TYPING)) { el.open = false; head.focus(); } });
    return el;
  }

  return {
    section, keep, land,
    rename: (k, title) => { const b = at(k)?.querySelector('summary > b'); if (b) b.textContent = title; },
    show: (k) => { const el = at(k); if (el && !el.open) { el.dataset.quiet = '1'; el.open = true; } },
    // once the page is drawn: a fold the page has not (an old address) opens on the page itself
    start: () => { if (tab && !at(tab)) keep(null); else if (tab) land(tab, opened(tab)); },
    // a fold the page learns it needs after it opened, put before the one named
    add: (k, title, hint, body, before) => { if (k === asked && !tab) keep(k); at(before).before(section(k, title, hint, body)); if (k === tab) land(k); },
  };
}
