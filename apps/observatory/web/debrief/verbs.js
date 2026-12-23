// The debrief's palette verbs (UXS-003 rule 2, on libs/web/palette): pick a sentence by its words, step through the weak ones, open the picked
// moment in Run, open the run in Run or Watch, fit the map, the theme, copy the debrief as JSON. Loaded by the first Ctrl/Cmd+K or press of Commands.
// Nothing here acts on a robot: the Observatory has none to act on.
import { createRegistry } from '../../lib/palette/registry.js';
import { createPalette } from '../../lib/palette/palette.js';

const GROUP = { held: 'What held', weak: 'What was weak', facts: 'Measured' };

export function verbSpecs(app) {
  const out = [];
  const add = (spec, fn) => out.push({ keywords: [], danger: 'none', ...spec, run: async () => { try { await fn(); } catch (e) { app.say(e?.message || String(e), true); } } });
  const claims = app.claims(), body = app.body() || {};
  const group = (c) => (body.held || []).includes(c) ? 'held' : (body.weak || []).includes(c) ? 'weak' : 'facts';
  for (const c of claims) {
    add({ id: `claim.${c.rule}`, title: app.fill(c), section: GROUP[group(c)], keywords: [c.rule.replace(/_/g, ' '), 'sentence', 'claim'] }, () => app.select(c.rule));
  }
  const weak = claims.filter((c) => group(c) === 'weak');
  if (weak.length) {
    const step = (d) => () => {
      const i = weak.findIndex((c) => c.rule === app.sel());
      app.select(weak[(i < 0 ? (d > 0 ? 0 : weak.length - 1) : (i + d + weak.length) % weak.length)].rule);
    };
    add({ id: 'weak.next', title: 'Next weak sentence', section: 'Sentences', keywords: ['weak', 'next'] }, step(1));
    add({ id: 'weak.prev', title: 'Previous weak sentence', section: 'Sentences', keywords: ['weak', 'previous', 'back'] }, step(-1));
  }
  const picked = () => claims.find((c) => c.rule === app.sel());
  add({ id: 'open.moment', title: 'Open the picked moment in Run', section: 'Open', keywords: ['run', 'moment', 'evidence'],
        when: () => { const c = picked(); return !!c && (c.t != null || (c.evidence || []).some((r) => r.t != null)); } }, () => {
    const c = picked(), t = c.t ?? c.evidence.find((r) => r.t != null).t;
    location.href = app.runHref(Array.isArray(t) ? t[0] : t);
  });
  add({ id: 'open.run', title: 'Open this run in Run', section: 'Open', keywords: ['explorer', 'replay', '3d'] }, () => { location.href = app.runHref(null); });
  add({ id: 'open.watch', title: 'Watch this run', section: 'Open', keywords: ['eye', 'watch'] }, () => { location.href = app.watchHref; });
  add({ id: 'map.fit', title: 'Fit the map to the scene', section: 'Map', keywords: ['zoom', 'reset', 'fit'] }, () => app.fitAll());
  add({ id: 'theme', title: 'Switch the theme', section: 'Page', keywords: ['dark', 'light'] }, () => app.theme());
  add({ id: 'copy.json', title: 'Copy the debrief as JSON', section: 'Page', keywords: ['json', 'export', 'copy'] }, async () => {
    await navigator.clipboard.writeText(JSON.stringify(body, null, 1));
    app.say('The debrief is on the clipboard, as JSON.');
  });
  return out;
}

export function mount(app) {
  const registry = {
    list(ctx) { const r = createRegistry(); for (const s of verbSpecs(app)) r.register(s); return r.list(ctx); },
    onChange: () => () => {},
  };
  return createPalette({ registry });
}
