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

// The top bar's two content slots. Mission Control keeps STOP as static HTML in the same bar, so this fills the brand and nav slots only and
// refuses (throws) a slot that is, holds or sits in a STOP element: it never renders, moves or hides STOP.
//   el: the bar, holding [data-slot="brand"] and [data-slot="nav"] (and, for the app to fill, [data-slot="theme"])
//   app: a key of APPS; nav: [{label, href, current?}]
//   themeControl: an element the caller hands over to go into the theme slot; left alone when absent
const STOP = '[data-stop], .stops';

function slot(el, name) {
  const s = el.querySelector(`[data-slot="${name}"]`);
  if (!s) throw new Error(`mountTopBar: no [data-slot="${name}"] in the bar`);
  if (s.closest(STOP) || s.querySelector(STOP)) throw new Error(`mountTopBar: the ${name} slot is, holds or sits in a STOP element`);
  return s;
}

export function mountTopBar(el, { app, nav = [], themeControl = null } = {}) {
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
  const mark = document.createElement('span');
  mark.className = 'ui-brand-mark'; mark.setAttribute('aria-hidden', 'true');
  home.append(mark, a.name);
  brand.replaceChildren(home);
  navSlot.replaceChildren(...nav.map((n) => {
    const x = link(n.label, n.href);
    if (n.current) x.setAttribute('aria-current', 'page');
    return x;
  }));
  if (theme) theme.replaceChildren(themeControl);
  return { brand, nav: navSlot, theme: el.querySelector('[data-slot="theme"]') };
}
