// The apps' names and addresses: step 5 renames the products by editing this one file.
// href is where the app lives from the Observatory's root, relative like every address in the lab's pages (hrefOf resolves it for the page it is shown on).
export const APPS = { control: { name: 'Mission Control', href: 'control/' }, observatory: { name: 'Observatory', href: './' }, workshop: { name: 'Workshop', href: 'workshop/' } };

// The root of the app that serves this file: the shared library is served at lib/ of every app's own root, so the root is the folder above this one.
const MOUNT = new URL('../', import.meta.url);

// The address of an app from the page it is shown on, worked out from where this library was loaded (never from a root the page assumes): an app mounted
// at .../control/ or .../workshop/ is behind the Observatory, whose root is the folder above; the Observatory is that root, and Mission Control and the
// Workshop are its control/ and workshop/. An app at any other mount is on its own origin or prefix: its own home is its root, and a link to the
// other app is only meaningful behind the Observatory. `root` (a URL) names the mount for a test; the answer is a path.
export function hrefOf(key, root = MOUNT) {
  const behind = /\/(control|workshop)\/$/.test(root.pathname);
  const observatory = behind ? new URL('../', root) : root;
  if (key === 'control' || key === 'workshop') {
    return (behind && !root.pathname.endsWith(`/${key}/`) ? new URL(APPS[key].href, observatory) : root).pathname;
  }
  return observatory.pathname;
}

// The address of an app from the page it is shown on, for the app switcher: null when it cannot be known, and the switcher then shows the entry disabled.
//   - the app itself: its own home (hrefOf);
//   - a page behind the Observatory (mounted at .../control/ or .../workshop/), or the Observatory's own page: the apps are the folders of the
//     Observatory's root, as hrefOf has them;
//   - any other page (an app on its own origin) that was given `observatory`, the installation's address of the Observatory: the Observatory is that
//     address, the other apps its control/ and workshop/. That address is the installation's (loopback on this machine), so such a link works only there;
//   - otherwise null.
export function switchHref(key, app, { root = MOUNT, observatory = null } = {}) {
  if (key === app) return hrefOf(app, root);
  if (app === 'observatory' || /\/(control|workshop)\/$/.test(root.pathname)) {
    return key === 'observatory' ? hrefOf('observatory', root) : new URL(APPS[key].href, app === 'observatory' ? root : new URL('../', root)).pathname;
  }
  if (!observatory) return null;
  return new URL(key === 'observatory' ? '' : APPS[key].href, observatory.replace(/\/+$/, '') + '/').href;
}

const WHY_DISABLED = "This page is not served behind the Observatory and was not given the Observatory's address, so it cannot say where this app is";
const ORDER = ['observatory', 'control', 'workshop'];   // the switcher's order, not APPS's
const NARROW = '(max-width: 719.98px)';

// The app switcher: the three apps as a list of links, the current one aria-current="page". It shows as a segmented control; under 720 px, or when
// the bar has run short of width (it wraps or overflows), it collapses to the current app's name and a caret that opens the same list as a menu
// (Escape closes it). The bar's other children, STOP included, are never touched: the switcher is what gives way, first.
function switcher(bar, app, opts) {
  const root = document.createElement('nav');
  root.className = 'ui-switcher'; root.setAttribute('aria-label', 'Apps');
  const id = `ui-switcher-${app}`;
  const list = document.createElement('ul');
  list.id = id;
  const toggle = document.createElement('button');
  toggle.type = 'button'; toggle.className = 'ui-switcher-toggle';
  toggle.setAttribute('aria-haspopup', 'true'); toggle.setAttribute('aria-expanded', 'false'); toggle.setAttribute('aria-controls', id);
  toggle.append(APPS[app].name, Object.assign(document.createElement('span'), { className: 'ui-switcher-caret', textContent: '▾' }));
  toggle.lastChild.setAttribute('aria-hidden', 'true');
  const links = {};
  for (const key of ORDER) {
    const li = document.createElement('li'), a = document.createElement('a');
    a.textContent = APPS[key].name;
    if (key === app) a.setAttribute('aria-current', 'page');
    links[key] = a; li.append(a); list.append(li);
  }
  root.append(list, toggle);

  const resolve = (observatory) => {
    for (const key of ORDER) {
      const a = links[key], href = switchHref(key, app, { root: opts.root, observatory });
      if (href) { a.href = href; a.removeAttribute('aria-disabled'); a.removeAttribute('title'); }
      else { a.removeAttribute('href'); a.setAttribute('aria-disabled', 'true'); a.title = WHY_DISABLED; }
    }
  };
  resolve(opts.observatory);

  const open = (on) => { toggle.setAttribute('aria-expanded', String(on)); root.toggleAttribute('data-open', on); };
  toggle.addEventListener('click', () => open(toggle.getAttribute('aria-expanded') !== 'true'));
  root.addEventListener('keydown', (e) => { if (e.key === 'Escape' && root.hasAttribute('data-open')) { e.stopPropagation(); open(false); toggle.focus(); } });
  const away = (e) => { if (!root.isConnected) document.removeEventListener('click', away); else if (!root.contains(e.target)) open(false); };
  document.addEventListener('click', away);
  root.addEventListener('focusout', (e) => { if (root.hasAttribute('data-open') && e.relatedTarget && !root.contains(e.relatedTarget)) open(false); });
  list.addEventListener('click', (e) => { if (e.target.closest('a[href]')) open(false); });

  // the bar is short when it overflows sideways, a child of it overflows (a nav squeezed to nothing), something in it is clipped (a run info
  // shortened with an ellipsis), or a child has wrapped to a second row (a fixed-position child, a phone's STOP, is not in the row)
  const pressed = () => {
    if (bar.scrollWidth > bar.clientWidth) return true;
    const kids = [...bar.children].filter((c) => c.getClientRects().length && getComputedStyle(c).position !== 'fixed');
    if ([...bar.querySelectorAll('*')].some((c) => !root.contains(c) && c.clientWidth && c.scrollWidth > c.clientWidth + 1 && getComputedStyle(c).overflowX !== 'visible')) return true;
    if (kids.some((c) => c.clientWidth && c.scrollWidth > c.clientWidth + 1)) return true;
    const rows = kids.map((c) => c.getBoundingClientRect());
    return rows.length > 1 && rows.some((r) => r.top >= rows[0].bottom - 1);
  };
  const set = (on) => { if (root.hasAttribute('data-compact') !== on) { root.toggleAttribute('data-compact', on); open(false); } };
  const mq = matchMedia(NARROW);
  let queued = false;
  const fit = () => {
    queued = false;
    if (mq.matches) return set(true);
    set(false);
    set(pressed());
  };
  const later = () => { if (!queued) { queued = true; requestAnimationFrame(fit); } };
  if (typeof ResizeObserver === 'function') {
    const ro = new ResizeObserver(later);
    ro.observe(bar);
    for (const c of bar.children) ro.observe(c);
  }
  mq.addEventListener('change', later);
  document.fonts?.ready.then(later);
  return { root, resolve, fit };
}

// The top bar's two content slots. Mission Control keeps STOP as static HTML in the same bar, so this fills the brand and nav slots only and
// refuses (throws) a slot that is, holds or sits in a STOP element: it never renders, moves or hides STOP.
//   el: the bar, holding [data-slot="brand"] and [data-slot="nav"] (and, for the app to fill, [data-slot="theme"])
//   app: a key of APPS; nav: [{label, href, current?}]
//   observatory: the Observatory's address as the installation gives it (http://127.0.0.1:8070 on this machine), for a page that is not served behind
//     the Observatory: the app switcher builds the Observatory's and the Workshop's links from it. It is the installation's address, loopback here,
//     so those links work only on the machine it names. With none, and not behind the Observatory, an entry is disabled with its reason as a title.
//     The returned `setObservatory(base)` gives or changes it later (a page learns it from its server after the bar is up).
//   The brand slot holds the brand mark (a link to the app's home) and the app switcher.
//   themeControl: an element the caller hands over to go into the theme slot; left alone when absent
const STOP = '[data-stop], .stops';

function slot(el, name) {
  const s = el.querySelector(`[data-slot="${name}"]`);
  if (!s) throw new Error(`mountTopBar: no [data-slot="${name}"] in the bar`);
  if (s.closest(STOP) || s.querySelector(STOP)) throw new Error(`mountTopBar: the ${name} slot is, holds or sits in a STOP element`);
  return s;
}

export function mountTopBar(el, { app, nav = [], themeControl = null, observatory = null } = {}) {
  const a = Object.hasOwn(APPS, app) ? APPS[app] : null;
  if (!a) throw new Error(`mountTopBar: unknown app ${app}`);
  const brand = slot(el, 'brand'), navSlot = slot(el, 'nav'), theme = themeControl ? slot(el, 'theme') : null;
  if (themeControl && (themeControl.matches(STOP) || themeControl.querySelector(STOP) || themeControl.closest(STOP))) throw new Error('mountTopBar: the theme control is or holds STOP');

  const link = (text, href, cls) => {
    const x = document.createElement('a');
    x.href = href; x.textContent = text;
    if (cls) x.className = cls;
    return x;
  };
  const home = link('', hrefOf(app), 'ui-brand');
  home.setAttribute('aria-label', a.name);
  const mark = document.createElement('span');
  mark.className = 'ui-brand-mark'; mark.setAttribute('aria-hidden', 'true');
  home.append(mark);
  const sw = switcher(el, app, { observatory, root: MOUNT });
  brand.replaceChildren(home, sw.root);
  sw.fit();
  navSlot.replaceChildren(...nav.map((n) => {
    const x = link(n.label, n.href);
    if (n.current) x.setAttribute('aria-current', 'page');
    return x;
  }));
  if (theme) theme.replaceChildren(themeControl);
  return { brand, nav: navSlot, theme: el.querySelector('[data-slot="theme"]'), switcher: sw.root, setObservatory: (base) => { sw.resolve(base); sw.fit(); } };
}
