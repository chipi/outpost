// The provenance footer (UXS-003): where every number on the page comes from, in four fixed words, in this order. A page names only the words it has.
//   real      what the page shows as recorded (a run, its date, its source); `live: true` says Live instead, on a page that shows a robot now
//   derived   what the page computed from the real data
//   notShown  what the page could show and does not, with the reason
//   example   what is invented (a mockup, a fixture, a demo); a page with real data has none
//   keys      [[key, what]] the page's own keyboard keys, shown at the end
// mountProvenance(el, parts) fills el (a <footer> or a div) and returns update(parts), which replaces it. Every value is text, never markup.
export const WORDS = [['real', 'Real'], ['derived', 'Derived'], ['notShown', 'Not shown'], ['example', 'Example']];

function fill(el, { live = false, keys = [], ...parts }) {
  const out = [];
  for (const [k, word] of WORDS) {
    if (parts[k] == null || parts[k] === '') continue;
    const s = document.createElement('span'), b = document.createElement('b');
    s.dataset.prov = k;
    b.textContent = (k === 'real' && live ? 'Live' : word) + ':';
    s.append(b, ' ' + parts[k]);
    out.push(s);
  }
  if (keys.length) {
    const k = document.createElement('span');
    k.className = 'ui-prov-keys';
    for (const [key, what] of keys) {
      const kb = document.createElement('kbd');
      kb.className = 'ui-kbd'; kb.textContent = key;
      k.append(kb, ' ' + what);
    }
    out.push(k);
  }
  el.replaceChildren(...out);
}

export function mountProvenance(el, parts) {
  el.classList.add('ui-prov');
  if (!el.hasAttribute('aria-label')) el.setAttribute('aria-label', 'Where the numbers come from');
  fill(el, parts);
  return (next) => fill(el, next);
}
