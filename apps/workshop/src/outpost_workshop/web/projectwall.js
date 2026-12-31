// The front of a project's page (RFC-0059): who drives (what is used today and every attempt, each with its bar), the test rooms seen from above coloured by how it did in each, and
// one room large. It draws the counts and the rooms the API holds and works out only which rooms differ between two of them: no verdict, no p-value, no ranking.
import { h, plural } from './common.js';
import { advice, lines, roomDrives, whyNot } from './projectends.js';

const SVG = 'http://www.w3.org/2000/svg';
const s = (tag, attrs, ...kids) => { const e = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.append(...kids); return e; };

// a room from above: x to the right, y up, in metres; walls are quieter than the things in the way, and a chair's seat is an outline: a small robot walks under it
// `ways` are the drives to draw in it (projectends.js `lines`)
export function room(r, big = false, ways = []) {
  const pts = [r.start, r.goal, ...r.boxes.flatMap(([, x, y, hx, hy, yaw]) => { const c = Math.cos(yaw), n = Math.sin(yaw); return [[1, 1], [1, -1], [-1, 1], [-1, -1]].map(([i, j]) => [x + i * hx * c - j * hy * n, y + i * hx * n + j * hy * c]); })];
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]), m = 0.1;
  const x0 = Math.min(...xs) - m, x1 = Math.max(...xs) + m, y0 = Math.min(...ys) - m, y1 = Math.max(...ys) + m;
  const grid = [];
  if (big) {
    for (let x = Math.ceil(x0); x <= x1; x++) grid.push(s('path', { d: `M${x} ${-y1}V${-y0}`, class: 'pw-grid' }));
    for (let y = Math.ceil(y0); y <= y1; y++) grid.push(s('path', { d: `M${x0} ${-y}H${x1}`, class: 'pw-grid' }));
  }
  const dot = big ? 0.09 : 0.13;
  return s('svg', { viewBox: `${x0} ${-y1} ${x1 - x0} ${y1 - y0}`, 'aria-hidden': 'true' }, ...grid,
    ...r.boxes.map(([name, x, y, hx, hy, yaw]) => s('rect', { x: -hx, y: -hy, width: 2 * hx, height: 2 * hy, transform: `translate(${x} ${-y}) rotate(${-yaw * 180 / Math.PI})`, class: /^(room|door|wall)/.test(name) ? 'pw-wall' : /seat$/.test(name) ? 'pw-over' : 'pw-box' })),
    s('circle', { cx: r.start[0], cy: -r.start[1], r: dot, class: 'pw-start' }), s('circle', { cx: r.goal[0], cy: -r.goal[1], r: dot, class: 'pw-goal' }), s('circle', { cx: r.goal[0], cy: -r.goal[1], r: 0.04, class: 'pw-goal-dot' }),
    ...ways.flatMap(({ path, run, ...is }) => { const [x, y] = path.at(-1), m = big ? 0.07 : 0.11; return [
      s('polyline', { points: path.map((q) => `${q[0]},${-q[1]}`).join(' '), class: 'pe-way', 'data-line': run, ...is }),
      ...('data-missed' in is ? [s('path', { d: `M${x - m} ${-y - m}l${2 * m} ${2 * m}m0 ${-2 * m}l${-2 * m} ${2 * m}`, class: 'pe-way pe-end', 'data-line': run, ...is })] : [])]; }));
}

const GLYPH = { hit: '✕', yes: '✓', part: '◐', no: '–', up: '▲', down: '▼', near: '≈', both: '✓', some: '◐', neither: '–' };
const mark1 = (x, runs) => (x.contacts ? 'hit' : x.passes === runs ? 'yes' : x.passes ? 'part' : 'no');
const did = (x, runs) => {
  const reached = runs > 1 ? `reached the goal ${x.passes} of ${runs} times` : x.passes ? 'reached the goal' : 'did not get there';
  return x.contacts ? `${reached} and hit something` : reached;
};
const glyph = (m) => h('i', { class: 'pw-gl', 'data-mark': m, 'aria-hidden': 'true' }, GLYPH[m]);
const newest = (scores, set) => scores.filter((x) => x.set === set).at(-1) ?? null;

// `state` {set, who, cmp, room} is the page's, kept in its address; `change` takes what a person chose and draws again
export function wall(P, state, change) {
  const all = [{ id: 'baseline', label: 'Used today', change: P.baseline.used, scores: P.baseline_scores }, ...P.attempts];
  const sets = P.sets.filter((x) => all.some((a) => newest(a.scores, x.name)));
  if (!sets.length) return null;
  const set = (sets.find((x) => x.name === state.set) ?? sets.find((x) => x.role === 'decide_on') ?? sets.find((x) => x.role === 'choose_on') ?? sets[0]).name;
  const drivers = all.map((a) => ({ ...a, score: newest(a.scores, set) }));
  const who = drivers.find((d) => d.id === state.who) ?? drivers.find((d) => d.score) ?? drivers[0];
  const cmp = drivers.find((d) => d.id === state.cmp && d.id !== who.id && d.score?.by_scene) ?? null;
  const shapes = new Map((P.rooms[set] ?? []).map((r) => [r.id, r]));
  const mine = who.score?.by_scene ?? null;
  const theirs = cmp && new Map(cmp.score.by_scene.map((x) => [x.scene, x]));

  const pickSet = sets.length > 1 ? h('label', null, 'Rooms ', h('select', { class: 'ui-input', id: 'pw-set' }, sets.map((x) => h('option', { value: x.name, selected: x.name === set }, x.title ? `${x.title} (${x.name})` : x.name)))) : null;
  pickSet?.querySelector('select').addEventListener('change', (e) => change({ set: e.target.value, room: '', why: '' }));
  const pickCmp = mine ? h('label', null, 'compared with ', h('select', { class: 'ui-input', id: 'pw-cmp' }, h('option', { value: '' }, 'nobody'), drivers.filter((d) => d.id !== who.id && d.score?.by_scene).map((d) => h('option', { value: d.id, selected: d.id === cmp?.id }, d.label)))) : null;
  pickCmp?.querySelector('select').addEventListener('change', (e) => change({ cmp: e.target.value }));

  const share = (x, runs) => x.passes / runs;
  const markOf = (x) => {
    if (!cmp) return mark1(x, who.score.runs_per_scene);
    const y = theirs.get(x.scene);
    if (!y) return 'no';
    const a = share(x, who.score.runs_per_scene), b = share(y, cmp.score.runs_per_scene);
    if (a === b) return a === 1 ? 'both' : a ? 'some' : 'neither';
    if (Math.abs(a - b) * Math.min(who.score.runs_per_scene, cmp.score.runs_per_scene) < 1.5) return 'near';     // one drive apart is no more than luck gives
    return a > b ? 'up' : 'down';
  };
  const legend = cmp ? [['up', `${who.label} got there more often`], ['down', `${cmp.label} got there more often`], ['near', 'one drive apart: may be luck'], ['both', 'both always'], ['some', 'both equally, not always'], ['neither', 'neither got there']]
    : [['yes', 'reached the goal'], ['part', 'sometimes'], ['hit', 'hit something'], ['no', 'did not get there']];
  const counts = {};
  for (const x of mine ?? []) counts[markOf(x)] = (counts[markOf(x)] ?? 0) + 1;

  const bar = h('div', { class: 'pw-now' }, h('b', { id: 'pw-who' }, who.label), pickCmp, pickSet,
    mine ? h('p', { class: 'pw-key', id: 'pw-key' }, legend.filter(([m]) => counts[m] || m !== 'part').map(([m, t]) => h('span', { 'data-key': m }, glyph(m), h('b', { class: 'num' }, counts[m] ?? 0), ` ${t}`))) : null);

  const roving = (box, sel, choose) => box.addEventListener('keydown', (e) => {
    const list = [...box.querySelectorAll(sel)], i = list.indexOf(document.activeElement);
    const cols = getComputedStyle(box).gridTemplateColumns.split(' ').length;
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, ArrowDown: box.dataset.flat ? i + 1 : i + cols, ArrowUp: box.dataset.flat ? i - 1 : i - cols, Home: 0, End: list.length - 1 }[e.key];
    if (i < 0 || to === undefined || !list[to]) return;
    e.preventDefault();
    choose(list[to]);
  });

  const why = mine ? whyNot({ who, cmp, state, change }) : null;
  let body;
  if (!mine) {
    body = h('p', { class: 'pw-none', id: 'pw-totals' }, who.score ? `${who.label}: only the totals were recorded for ${set}, not each room.` : `${who.label} has no result on ${set} yet.`);
  } else {
    const at = mine.find((x) => x.scene === state.room) ?? mine[0];
    const families = new Map();
    for (const x of mine) { const f = shapes.get(x.scene)?.family ?? ''; families.set(f, [...(families.get(f) ?? []), x]); }
    const numbers = new Map([...families.values()].flatMap((l) => l.map((x, i) => [x.scene, i + 1])));
    const ways = (scene) => lines(scene, mine, theirs, why?.on);
    const tile = (x) => {
      const m = markOf(x), b = h('button', { type: 'button', class: 'pw-room', 'data-room': x.scene, 'data-mark': m, 'data-focus': `room-${x.scene}`, 'data-dim': why?.rooms && !why.rooms.has(x.scene) ? '' : null, tabindex: x === at ? '0' : '-1', 'aria-pressed': String(x === at),
        'aria-label': `${shapes.get(x.scene)?.family ? shapes.get(x.scene).family + ', room' : 'Room'} ${numbers.get(x.scene)}: ${who.label} ${did(x, who.score.runs_per_scene)}${cmp && theirs.has(x.scene) ? `, ${cmp.label} ${did(theirs.get(x.scene), cmp.score.runs_per_scene)}` : ''}` },
      shapes.has(x.scene) ? room(shapes.get(x.scene), false, ways(x.scene)) : h('span', { class: 'pw-num' }, numbers.get(x.scene)), glyph(m));
      b.addEventListener('click', () => change({ room: x.scene }));
      return b;
    };
    const most = Math.max(...[...families.values()].map((l) => l.length));
    const rooms = h('div', { class: 'pw-wall', role: 'group', 'aria-label': 'Test rooms, use the arrow keys', id: 'pw-wall' },
      [...families].map(([f, list]) => h('div', { class: 'pw-kind', 'data-named': !!f }, f ? h('div', { class: 'pw-fam' }, h('span', null, f), h('span', { class: 'num' }, `${list.reduce((a, x) => a + x.passes, 0)} of ${list.length * who.score.runs_per_scene}`)) : null, h('div', { class: 'pw-row' }, list.map(tile)))));
    rooms.style.setProperty('--pw-cols', Math.min(10, most));
    rooms.addEventListener('keydown', (e) => {
      const list = [...rooms.querySelectorAll('.pw-room')], i = list.indexOf(document.activeElement);
      if (i < 0) return;
      const near = (down) => {
        const a = list[i].getBoundingClientRect(), rest = list.map((b) => [b, b.getBoundingClientRect()]).filter(([, r]) => (down ? r.top > a.top + 4 : r.top < a.top - 4));
        if (!rest.length) return null;
        const row = down ? Math.min(...rest.map(([, r]) => r.top)) : Math.max(...rest.map(([, r]) => r.top));
        return rest.filter(([, r]) => Math.abs(r.top - row) < 4).sort((p, q) => Math.abs(p[1].left - a.left) - Math.abs(q[1].left - a.left))[0][0];
      };
      const to = { ArrowRight: () => list[i + 1], ArrowLeft: () => list[i - 1], ArrowDown: () => near(true), ArrowUp: () => near(false), Home: () => list[0], End: () => list.at(-1) }[e.key]?.();
      if (!to) return;
      e.preventDefault();
      to.focus();
      to.click();
    });
    const shape = shapes.get(at.scene), played = drivers.filter((d) => d.score?.by_scene).map((d) => [d, d.score.by_scene.find((x) => x.scene === at.scene)]).filter(([, x]) => x);
    const reached = played.filter(([, x]) => x.passes).length;
    body = h('div', { class: 'pw-two' }, rooms, h('aside', { class: 'pw-side', id: 'pw-room', 'aria-live': 'polite' }, shape ? h('div', { class: 'pw-big' }, room(shape, true, ways(at.scene))) : null,
      h('div', { class: 'pw-txt' }, h('b', { title: at.scene }, `${shape?.family ? `${shape.family}, room` : 'Room'} ${numbers.get(at.scene)}`),
        h('p', null, `${who.label} ${did(at, who.score.runs_per_scene)}.`, cmp && theirs.has(at.scene) ? ` ${cmp.label} ${did(theirs.get(at.scene), cmp.score.runs_per_scene)}.` : ''),
        h('span', { class: 'pw-votes', role: 'img', 'aria-label': played.map(([d, x]) => `${d.label} ${did(x, d.score.runs_per_scene)}`).join(', ') }, played.map(([d, x]) => h('i', { 'data-mark': mark1(x, d.score.runs_per_scene), 'data-on': d.id === who.id, title: `${d.label}: ${did(x, d.score.runs_per_scene)}` }))),
        h('p', { class: 'muted' }, reached ? `Reached at least once by ${reached} of ${played.length} drivers` : 'Nobody has reached this goal yet'),
        roomDrives({ pid: P.id, set, scene: at.scene, sides: [[who, at], ...(cmp && theirs.has(at.scene) ? [[cmp, theirs.get(at.scene)]] : [])] }))));
  }

  const dock = h('div', { class: 'pw-dock scrolls', role: 'group', 'aria-label': 'Who drives, use the arrow keys', id: 'pw-dock', 'data-flat': '1' }, drivers.map((d) => {
    const x = d.score, total = x ? x.scenes * x.runs_per_scene : 0;
    const b = h('button', { type: 'button', class: 'pw-try', 'data-who': d.id, 'data-focus': `who-${d.id}`, tabindex: d.id === who.id ? '0' : '-1', 'aria-pressed': String(d.id === who.id), title: d.change },
      h('b', null, d.label), h('span', { class: 'pw-bar' }, x ? h('i', { style: `width:${100 * x.passes / total}%` }) : null),
      x ? h('span', { class: 'pw-res' }, h('span', null, h('b', { class: 'num' }, x.passes), ` of ${total}`), x.contacts ? h('em', null, plural(x.contacts, 'hit')) : null)
        : h('span', { class: 'pw-res' }, d.outcome && d.outcome.state !== 'planned' ? d.outcome.state : 'not played yet'));
    b.addEventListener('click', () => change({ who: d.id, ...(state.cmp === d.id ? { cmp: '' } : {}) }));
    return b;
  }));
  roving(dock, '.pw-try', (b) => { b.focus(); b.click(); });
  const other = who.score && !who.score.comparable ? ' Played with another version of the software than what is used today, so the counts do not compare one to one.' : '';
  const says = h('p', { class: 'pw-says', id: 'pw-says' }, who.id === 'baseline' ? 'What drives today: ' : '', who.change, /[.!?]$/.test(who.change) ? '' : '.', other ? h('span', { 'data-not-same': '' }, other) : null);
  return { el: h('div', { id: 'pw' }, bar, says, advice({ P, set, who, base: drivers[0], change }), why?.el, body), dock };
}

// one sentence of counts for the head: what is used today and the most any attempt reached on the same rooms, at the same version; never which is better
export function headline(P) {
  const set = P.sets.find((x) => x.role === 'decide_on' && newest(P.baseline_scores, x.name)) ?? P.sets.find((x) => x.role === 'choose_on' && newest(P.baseline_scores, x.name));
  const base = set && newest(P.baseline_scores, set.name);
  if (!base) return P.attempts.length ? `${plural(P.attempts.length, 'attempt')} so far` : 'Nothing tried yet';
  const tried = P.attempts.map((a) => newest(a.scores, set.name)).filter((x) => x?.comparable && x.scenes * x.runs_per_scene === base.scenes * base.runs_per_scene);
  const of = base.scenes * base.runs_per_scene;
  return `What is used today reaches ${base.passes} of ${of}.` + (tried.length ? ` The most an attempt has reached is ${Math.max(...tried.map((x) => x.passes))}.` : '');
}
