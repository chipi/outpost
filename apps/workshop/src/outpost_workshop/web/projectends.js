// Why a drive did not count, on a project's page (RFC-0059): the drives of whoever is chosen, counted by how each one ended, and the drives of one room with the way to each in the
// Observatory. It counts what the API holds; the words for the runner's codes (`runfile.ending`) are this page's, and a code it does not know is shown as it is.
import { api, h, runHref } from './common.js';

const WORDS = { reached: 'Reached the goal', right_refusal: 'Refused, and rightly', touch: 'Touched something', fall: 'Fell', drop: 'Came too near a drop', left_the_room: 'Left the room',
  wrong_place: 'Said it was there, and was not', no_closer: 'Gave up: got no closer', marching: 'Walked on the spot', held: 'Its safety stop held it', no_room_to_turn: 'No room to turn',
  no_path: 'Found no way', boxed_in: 'Too close to things to start', timeout: 'Ran out of time', stopped: 'Was stopped', error: 'A program failed', other: 'Another ending' };
export const endWord = (code) => WORDS[code] ?? code.replaceAll('_', ' ');
const HARD = new Set(['touch', 'fall', 'drop']);

// the drives to draw in one room: whose each is where two are compared, else how it ended; a reason that is pressed leaves only its own drives strong. The ones that did not count are drawn last
export function lines(scene, mine, theirs, on) {
  const of = (x, side) => (x?.drives ?? []).filter((d) => d.path).map((d) => ({ path: d.path, run: d.run, 'data-as': theirs ? side : d.contacts ? 'hit' : d.passed ? 'yes' : 'no',
    ...(d.passed ? {} : { 'data-missed': '' }), ...(on && d.ended !== on ? { 'data-faint': '' } : {}) }));
  return [...of(theirs?.get(scene), 'cmp'), ...of(mine.find((x) => x.scene === scene), 'who')].sort((a, b) => ('data-missed' in a) - ('data-missed' in b));
}

const drivesOf = (score) => (score?.by_scene ?? []).flatMap((x) => (x.drives ?? []).map((d) => ({ ...d, scene: x.scene })));

// {el, on, rooms}: the strip, the reason a person pressed, and its rooms (null when none is)
export function whyNot({ who, cmp, state, change }) {
  const mine = drivesOf(who.score), theirs = cmp ? drivesOf(cmp.score) : [];
  if (!mine.length) return null;
  const missed = mine.filter((d) => !d.passed), missedToo = theirs.filter((d) => !d.passed);
  const codes = [...new Set([...missed, ...missedToo].map((d) => d.ended))];
  const n = (list, c) => list.filter((d) => d.ended === c).length;
  codes.sort((a, b) => n(missed, b) - n(missed, a) || n(missedToo, b) - n(missedToo, a) || (a < b ? -1 : 1));
  const on = codes.includes(state.why) ? state.why : null;
  const squares = (k, side) => h('span', { class: 'pe-sq', 'data-side': side, 'aria-hidden': 'true' }, Array.from({ length: Math.min(k, 24) }, () => h('i')));
  const tile = (c) => {
    const a = n(missed, c), b = n(missedToo, c);
    const el = h('button', { type: 'button', class: 'pe-tile', 'data-why': c, 'data-hard': HARD.has(c) ? '' : null, 'data-focus': `why-${c}`, 'aria-pressed': String(c === on),
      'aria-label': `${endWord(c)}: ${who.label} ${a}${cmp ? `, ${cmp.label} ${b}` : ''}. Show the rooms` },
    h('span', { class: 'pe-word' }, endWord(c)), h('span', { class: 'pe-row' }, h('b', { class: 'num' }, a), squares(a, 'who')), cmp && theirs.length ? h('span', { class: 'pe-row' }, h('b', { class: 'num' }, b), squares(b, 'cmp')) : null);
    el.addEventListener('click', () => {
      const first = [...missed, ...missedToo].find((d) => d.ended === c);
      change(c === on ? { why: '' } : { why: c, room: first.scene });
    });
    return el;
  };
  const side = (label, k, of, s) => h('span', { class: 'pe-side' }, cmp ? h('i', { 'data-side': s, 'aria-hidden': 'true' }) : null, h('b', null, label), ` missed ${k} of ${of}`);
  const head = h('div', { class: 'pe-head' }, h('b', null, 'Why it did not get there'), side(who.label, missed.length, mine.length, 'who'),
    cmp ? (theirs.length ? side(cmp.label, missedToo.length, theirs.length, 'cmp') : h('span', { class: 'pe-side' }, `${cmp.label}: how each drive ended was not recorded`)) : null);
  const el = h('section', { class: 'pe', id: 'pe', 'aria-label': 'Why drives did not count' }, head,
    codes.length ? h('div', { class: 'pe-tiles' }, codes.map(tile)) : h('p', { class: 'muted' }, `All ${mine.length} drives counted.`));
  return { el, on, rooms: on ? new Set([...missed, ...missedToo].filter((d) => d.ended === on).map((d) => d.scene)) : null };
}

// Is this attempt better than what is used today, and where to look next. The verdict is the API's (`decisions`, the rule written with the goal); where the rule has not judged, it says why not. The
// next step is a count: the reason most of its failed drives share.
const VERDICT = { better: ['ok', 'Better'], worse: ['error', 'Worse'], not_shown: ['neutral', 'No difference shown'], good_enough: ['ok', 'Good enough'], not_good_enough: ['error', 'Not good enough'] };
export function advice({ P, set, who, base, change }) {
  if (who.id === 'baseline' || !who.score || !base?.score) return null;
  const verdict = (P.decisions ?? []).find((x) => x.attempt === who.id && x.set === set);
  const judged = (d) => (verdict?.verdict ? d.scores.find((s) => s.set === set) : d.score);     // the rule reads each side's first result on the set
  const a = judged(who), b = judged(base), of = (s) => s.scenes * s.runs_per_scene;
  const enough = P.goal.decision_rule.good_enough;
  const d = verdict, role = P.sets.find((s) => s.name === set).role;
  const [state, word] = VERDICT[d?.verdict] ?? ['neutral', 'Not decided'];
  const why = { better: 'Luck alone would rarely give a difference this large.', worse: 'Luck alone would rarely give a difference this large.', not_shown: 'The difference is small enough to be luck. That does not mean they are equal.' }[d?.verdict]
    ?? d?.words ?? (role === 'decide_on' ? 'No verdict on these rooms yet.' : 'These rooms only show which attempt is promising. A verdict needs rooms kept for deciding.');
  const later = d?.verdict && (a !== who.score || b !== base.score) ? ' It is about the first result on these rooms, not the newer one below.' : '';
  const each = drivesOf(a).length && drivesOf(b).length, touched = (s) => (each ? drivesOf(s).filter((x) => x.contacts).length : s.contacts), most = Math.max(touched(a), touched(b), 1);
  const row = (name, x, y, n, m) => h('div', { class: 'pa-row' }, h('span', null, name), ...[[x, n, 'who'], [y, m, 'cmp']].map(([k, t, side]) => h('span', { class: 'pa-val', 'data-side': side },
    h('b', { class: 'num' }, k), h('span', { class: 'pa-line' }, h('i', { style: `width:${100 * k / t}%` })))));
  const known = drivesOf(who.score), missed = known.filter((x) => !x.passed), n = {};
  for (const x of missed) n[x.ended] = (n[x.ended] ?? 0) + 1;
  const [code, k] = Object.entries(n).sort((x, y) => y[1] - x[1])[0] ?? [];
  const rooms = new Set(missed.filter((x) => x.ended === code).map((x) => x.scene)).size;
  const go = code ? h('button', { type: 'button', class: 'ui-btn', id: 'pa-look', 'data-focus': 'pa-look' }, rooms === 1 ? 'Show the room' : `Show the ${rooms} rooms`) : null;
  go?.addEventListener('click', () => change({ why: code, room: missed.find((x) => x.ended === code).scene }));
  return h('section', { class: 'pa', id: 'pa', 'data-verdict': d?.verdict ?? 'none', 'aria-label': enough ? 'Is it good enough?' : 'Is it better?' },
    h('div', null, h('span', { class: 'pa-q' }, enough ? 'Is it good enough to replace what is used today?' : 'Is it better than what is used today?'), h('b', { class: 'pa-word', 'data-status': state }, word), h('p', null, why, later)),
    h('div', { class: 'pa-rows' }, h('div', { class: 'pa-row pa-top' }, h('span'), h('span', { 'data-side': 'who' }, h('i', { 'aria-hidden': 'true' }), who.label), h('span', { 'data-side': 'cmp' }, h('i', { 'aria-hidden': 'true' }), base.label)),
      row('Goals reached', a.passes, b.passes, of(a), of(b)), row(each ? 'Drives with a touch' : 'Touches', touched(a), touched(b), each ? of(a) : most, each ? of(b) : most)),
    h('div', null, h('span', { class: 'pa-q' }, 'Look at this next'), code ? [h('b', { class: 'pa-next' }, endWord(code)), h('p', null, `${k} of its ${missed.length} failed drives ended this way.`), go] : h('p', null, known.length ? 'No failed drive to look at.' : 'How each drive ended was not recorded.')));
}

const asked = new Map();        // one room's answer is kept while the page is open: stepping through the rooms asks once for each
const where = (pid, set, scene) => {
  const q = `projects/${encodeURIComponent(pid)}/drives?${new URLSearchParams({ set, scene })}`;
  if (!asked.has(q)) asked.set(q, api(q).catch((e) => { asked.delete(q); return { runs: null, why: e.message }; }));
  return asked.get(q);
};

// the drives of one room, each with its ending; the Observatory is asked which of them it has, and one it lacks says so in place of a link
export function roomDrives({ pid, set, scene, sides }) {
  const with_ = sides.filter(([, x]) => x.drives?.length);
  if (!with_.length) return null;
  const el = h('div', { class: 'pe-drives', id: 'pe-drives' }, with_.map(([d, x]) => [with_.length > 1 ? h('h4', null, d.label) : null,
    h('ol', null, x.drives.map((r) => h('li', { 'data-run': r.run, 'data-passed': String(r.passed) },
      h('i', { class: 'pw-gl', 'data-mark': r.contacts ? 'hit' : r.passed ? 'yes' : 'no', 'aria-hidden': 'true' }, r.contacts ? '✕' : r.passed ? '✓' : '–'), h('span', null, endWord(r.ended)), h('span', { class: 'pe-go' }))))]),
  h('p', { class: 'why', id: 'pe-note' }));
  const point = (run) => { for (const l of document.querySelectorAll('.pw-big .pe-way')) l.toggleAttribute('data-off', !!run && l.dataset.line !== run); };
  for (const li of el.querySelectorAll('li')) for (const [on, run] of [['mouseenter', li.dataset.run], ['mouseleave', ''], ['focusin', li.dataset.run], ['focusout', '']]) li.addEventListener(on, () => point(run));
  where(pid, set, scene).then(({ runs, why }) => {
    let gone = 0;
    for (const li of el.querySelectorAll('li')) {
      const at = runs?.[li.dataset.run], go = li.querySelector('.pe-go');
      if (at) go.append(h('a', { href: runHref(at), 'aria-label': `Watch: ${li.children[1].textContent}` }, 'Watch'));
      else { gone += 1; go.append(h('span', { class: 'muted' }, 'not here')); }
    }
    if (gone) el.querySelector('#pe-note').textContent = why ? `These drives cannot be opened from here: ${why}.` : 'Not here: this Observatory does not have that drive.';
  });
  return el;
}
