// The start page: every run as a tile, its route on the floor plan and what it found, newest first by day, or the same as a list. The list comes from GET .../scenes;
// each tile asks for its own route (GET .../card) and its scene when it comes near the screen, so a long list costs nothing until it is scrolled to.
import { empty, filterChip, viewSwitch } from '../../lib/parts/parts.js';
import { floorPlan, thingMark } from '../../lib/parts/plan.js';

const STEP = 60;
const ROBOTS = { duck: 'Microduck', 'nxt-shooterbot': 'NXT', 'ev3-base': 'EV3', 'ev3-track3r': 'EV3 Track3r', 'ev3-base-oak': 'Camera robot' };
const GOAL = { point: 'Drive to a place', route: 'Drive a route', explore: 'Explore', go_to_object: 'Find a thing' };
const NO_SCENE = new Set(['', 'unmapped', 'bench']);
const h = (tag, cls = null, text = null) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== null) e.textContent = text; return e; };
const first = (w) => w.replace(/^./, (c) => c.toUpperCase());
const robotName = (id) => ROBOTS[id] ?? id;
const length = (s) => (s >= 60 ? `${Math.floor(s / 60)} min ${Math.floor(s % 60)} s` : `${Math.round(s)} s`);

// what a run is, in words: what was asked; a test course's own name; else its kind in its place. An evaluation's tag is a code, never shown
export function runWords(r, scene, card = null) {
  const g = card?.goal ?? {};
  if (g.name && !/^evaluation:/.test(g.name)) return first(g.name.trim().replace(/[.]$/, ''));
  if (r.kind === 'challenge') return scene?.name && scene.name !== r.scene ? scene.name : r.title;
  if (GOAL[g.kind]) return GOAL[g.kind];
  if (r.kind === 'exploration') return 'Explore';
  if (r.kind === 'goal-run') return 'Drive to a goal';
  return first(String(r.kind || 'run').replaceAll('-', ' '));
}

export function createRunsPage({ host, api, json, badge, open, robot, setRobot }) {
  const S = { q: '', shown: STEP, rows: [], pictures: new Set() }, cards = new Map(), scenes = new Map();
  const once = (map, key, url) => { if (!map.has(key)) map.set(key, json(url).catch(() => { map.delete(key); return null; })); return map.get(key); };
  const cardOf = (r) => (r.status === 'live' ? json(`${api}runs/${r.key}/card`).catch(() => null) : once(cards, r.key, `${api}runs/${r.key}/card`));
  const sceneOf = (r) => (r.sceneOf.kind === 'no layout' ? null : once(scenes, r.scene, `${api}scenes/${encodeURIComponent(r.scene)}`));

  const search = h('input', 'ui-input'); search.type = 'search'; search.id = 'runSearch'; search.placeholder = 'Search runs'; search.setAttribute('aria-label', 'Search runs');
  const chips = h('span', 'rl-filters'); chips.id = 'robotFilter'; chips.setAttribute('role', 'group'); chips.setAttribute('aria-label', 'Robot');
  const view = viewSwitch({ page: 'observatory/runs', onChange: () => paint() });
  const tools = h('div', 'rl-tools'), right = h('span', 'rl-right'), body = h('div', 'runs-body');
  right.append(view.el); tools.append(search, chips, right);
  search.addEventListener('input', () => { S.q = search.value; S.shown = STEP; paint(); });

  const seen = typeof IntersectionObserver === 'function' ? new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting) { seen.unobserve(e.target); e.target.fill(); } }, { root: host, rootMargin: '300px' }) : null;

  // the robot's picture; a robot with none has none asked for
  function face(r, cls) {
    if (!S.pictures.has(r)) return '';
    const box = h('span', cls), img = h('img');
    img.alt = ''; img.decoding = 'async'; img.loading = 'lazy'; img.src = `${api}robots/${encodeURIComponent(r)}/picture`;
    box.append(img);
    return box;
  }

  function entry(r, as) {
    const a = h('a', `rl-item rl-item--${as}`);
    a.href = '#' + new URLSearchParams({ scene: r.scene, run: r.key }); a.dataset.scene = r.scene; a.dataset.run = r.key; a.dataset.rlKind = 'robot'; a.title = r.key;
    a.addEventListener('click', (e) => { if (e.button || e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); open(r.scene, r.key); });
    const pic = h('span', 'rl-pic runs-pic'), plan = h('span', 'runs-plan'), text = h('span', 'rl-text'), name = h('b', 'runs-title', runWords(r, r.sceneOf)), end = h('span', 'runs-end');
    const place = NO_SCENE.has(r.scene) || r.sceneOf.name === r.scene ? null : r.kind === 'challenge' ? 'Test course' : r.sceneOf.name;
    const at = r.started_at_ns ? new Date(r.started_at_ns / 1e6).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : null;
    pic.append(plan, face(r.robot, 'runs-face'), h('span', 'runs-len', length(r.length_s)));
    text.append(name, h('span', 'rl-line', [robotName(r.robot), place, at].filter(Boolean).join(' · ')));
    end.innerHTML = badge(r);
    if (as === 'tile') { text.append(end); a.append(pic, text); } else a.append(pic, text, h('span', 'rl-fact', length(r.length_s)), end);
    a.fill = async () => {
      if (r.status === 'broken') { plan.dataset.none = ''; return; }
      const [card, scene] = await Promise.all([cardOf(r), sceneOf(r)]);
      name.textContent = runWords(r, r.sceneOf, card);
      const found = card?.found ?? [], svg = floorPlan(scene, { route: card?.route, things: found, label: `The route${found.length ? ' and what was found' : ''}` });
      if (svg) plan.replaceChildren(svg); else plan.dataset.none = '';
      if (!found.length) return;
      // a search that found things ends "not found" when it still looked for more: what it found is the news, the navigator's word stays in the tooltip
      const line = h('span', 'runs-found'); line.title = found.map((f) => f.kind.replaceAll('_', ' ')).join(', ');
      line.append(...found.slice(0, 6).map((f) => thingMark(f.kind)), h('span', null, `Found ${found.length}`));
      if (r.verdict === 'not_found' && !r.outcome) { line.title += `; the navigator's word: ${r.verdict}`; end.replaceChildren(line); } else end.prepend(line);
    };
    if (seen) seen.observe(a); else a.fill();
    const li = h('div'); li.setAttribute('role', 'listitem'); li.append(a);
    return li;
  }

  function dayOf(ns) {
    if (!ns) return 'No date';
    const d = new Date(ns / 1e6), now = new Date(), days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5);
    return days === 0 ? 'Today' : days === 1 ? 'Yesterday' : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', ...(d.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) });
  }

  const words = (r) => `${r.key} ${r.title} ${runWords(r, r.sceneOf)} ${robotName(r.robot)} ${r.sceneOf.name} ${r.verdict} ${r.outcome ?? ''}`.toLowerCase();
  function paint() {
    seen?.disconnect();
    const hit = S.rows.filter((r) => S.q.toLowerCase().split(/\s+/).every((w) => words(r).includes(w))), ids = [...new Set(S.rows.map((r) => r.robot).filter(Boolean))].sort();
    const want = ids.includes(robot()) ? robot() : '', at = document.activeElement?.dataset?.focus;
    chips.hidden = ids.length < 2;
    chips.replaceChildren(...['', ...ids].map((id) => {
      const b = filterChip({ word: id ? robotName(id) : 'Everything', n: id ? hit.filter((r) => r.robot === id).length : hit.length, on: id === want, key: `robot-${id}` });
      b.dataset.robot = id;
      if (id) b.prepend(face(id, 'runs-chip'));
      b.addEventListener('click', () => { setRobot(id); S.shown = STEP; paint(); });
      return b;
    }));
    if (at) chips.querySelector(`[data-focus="${CSS.escape(at)}"]`)?.focus();
    const rows = hit.filter((r) => !want || r.robot === want), kids = [];
    tools.hidden = !S.rows.length;
    if (!rows.length) {
      if (!S.rows.length) return body.replaceChildren(empty('No runs yet', 'A run shows here as soon as a robot starts one.'));
      const clear = h('button', 'ui-btn', 'Show everything'); clear.type = 'button';
      clear.addEventListener('click', () => { search.value = S.q = ''; setRobot(''); paint(); });
      return body.replaceChildren(empty('Nothing matches', null, clear));
    }
    const as = view.view === 'list' ? 'row' : 'tile';
    let day = null, box = null;
    for (const r of rows.slice(0, S.shown)) {
      const d = dayOf(r.started_at_ns);
      if (d !== day) { day = d; box = h('div', as === 'row' ? 'rl-list' : 'rl-grid'); box.setAttribute('role', 'list'); kids.push(h('h2', 'runs-day', d), box); }
      box.append(entry(r, as));
    }
    if (rows.length > S.shown) {
      const more = h('button', 'ui-btn runs-more', `Show ${Math.min(STEP, rows.length - S.shown)} more of ${rows.length - S.shown}`); more.type = 'button';
      more.addEventListener('click', () => { S.shown += STEP; paint(); });
      kids.push(more);
    }
    body.replaceChildren(...kids);
  }

  return {
    show(index) {
      S.pictures = new Set(index.pictures ?? []);
      S.rows = index.scenes.flatMap((s) => s.runs.map((r) => ({ ...r, scene: s.id, sceneOf: s }))).sort((a, b) => (b.started_at_ns || 0) - (a.started_at_ns || 0));
      if (tools.parentNode !== host) host.replaceChildren(tools, body);
      paint();
    },
    focus: () => search.focus(),
  };
}
