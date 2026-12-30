// The debrief page (RFC-0050 section 2): one finished run told in sentences, each from a versioned rule with its numbers underlined, its
// evidence and its pin. It only shows what GET .../debrief answers; it writes no sentence of its own but what Mission Control's
// record of the goal adds (what is missing). The map is the lab's shared floor plan (parts/plan.js). window.__debrief is the tests' handle: {ready, select(rule), state()}.
import { svgI } from '../shell/icons.js';
import { mountTopBar } from '../../lib/brand.js';
import { floorPlan, roomAt, thingMark, thingWord } from '../../lib/parts/plan.js';
import { mountProvenance } from '../../lib/provenance.js';
import { glyph } from '../../lib/status.js';
import { lazyOpen } from '../../lib/lazy.js';

const API = '../../api/v1/';
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const json = (u) => fetch(u).then(async (r) => ({ status: r.status, body: await r.json().catch(() => null) }));

// /debrief/<robot>/<scene>/<run>: the key is the address's last three parts
const parts = location.pathname.split('/').filter(Boolean).map(decodeURIComponent);
const [robot, sceneId, runName] = parts.slice(-3);
const key = `${robot}/${sceneId}/${runName}`;
const runHref = (t) => `../three/#${new URLSearchParams({ scene: sceneId, run: key, frame: 'world', ...(t != null ? { t: (+t).toFixed(3) } : {}) })}`;
const watchHref = `../../watch/${key.split('/').map(encodeURIComponent).join('/')}`;

// the verdict's status by the ladder (UXS-003): held is ok, weak a warning, a fact (no verdict) neutral; never colour alone, the word is said
const STATUS = { held: 'ok', weak: 'warn' };
const WORD = { held: 'held', weak: 'weak' };
const GROUPS = [['weak', 'What was weak'], ['facts', 'Measured, with no verdict'], ['held', 'What held']];      // what wants a look first; what held is folded

const S = { camaiTries: 0, body: null, run: null, claims: [], sel: null, card: null, asked: null, layout: null, plan: null, lines: { truth: false, belief: false }, ready: false };
window.__debrief = { ready: false, select: (rule) => select(rule), palette: () => palette, state: () => ({ camai: S.camai ? S.camai.state : null, sel: S.sel, pins: pinState(), claims: S.claims.map((c) => c.rule), lines: S.lines }) };

// ---- theme: the lab's one switch (shell.js D1): dark by default, the system's when it says light, a choice remembered ----
const mq = matchMedia('(prefers-color-scheme: light)');
const stored = () => { try { return localStorage.getItem('rl.theme'); } catch (_) { return null; } };
function applyTheme(name, remember) {
  const t = name === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = t;
  if (remember) { try { localStorage.setItem('rl.theme', t); localStorage.setItem('miniview.theme', t); } catch (_) { /* private mode */ } }
  const b = $('themeBtn');
  b.innerHTML = svgI(t === 'dark' ? 'sun' : 'moon', 14);
  b.title = t === 'dark' ? 'Switch to the light theme' : 'Switch to the dark theme';
  b.setAttribute('aria-label', b.title);
}
applyTheme(stored() || (mq.matches ? 'light' : 'dark'));
mq.addEventListener?.('change', () => { if (!stored()) applyTheme(mq.matches ? 'light' : 'dark'); });
$('themeBtn').onclick = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true);

// ---- the bar: Runs / the scene / the run; the page switch Run, Debrief, Watch (no Compare: its own RFC) ----
const bar = mountTopBar($('topbar'), {
  app: 'observatory', themeControl: $('themeBtn'), commands: true,
  crumbs: { path: [{ label: 'Runs', href: '../three/#scenes' }, { label: sceneId, href: `../three/#${new URLSearchParams({ scene: sceneId })}` }, { label: runName }] },
  nav: [{ label: 'Run', href: runHref(null) }, { label: 'Debrief', current: true }, { label: 'Watch', href: watchHref }],
});

// the Commands button and Ctrl/Cmd+K (UXS-003 rule 2): verbs.js loads on the first ask, never with the page
bar.commands.id = 'paletteBtn';
const palette = lazyOpen({
  button: bar.commands, onError: (m) => say(m, true),
  load: () => import('./verbs.js').then((m) => m.mount({
    claims: () => S.claims, sel: () => S.sel, select, fill, body: () => S.body, runHref, watchHref, say,
    theme: () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true),
  })),
});
let sayTimer = 0;
function say(text, err) {
  let m = $('verbmsg');
  if (!m) { m = el('div', 'db-msg'); m.id = 'verbmsg'; document.body.append(m); }
  m.setAttribute('role', err ? 'alert' : 'status'); m.classList.toggle('db-msg--err', !!err); m.textContent = text; m.hidden = false;
  clearTimeout(sayTimer); sayTimer = setTimeout(() => { m.hidden = true; }, err ? 7000 : 3500);
}

// a claim's words with its numbers: each {name} becomes the number, in Mono, underlined, its evidence rows named in a title
function words(c) {
  const p = el('p', 'db-words');
  const re = /\{(\w+)\}/g;
  let last = 0, m;
  while ((m = re.exec(c.words))) {
    p.append(document.createTextNode(c.words.slice(last, m.index)));
    const n = c.numbers?.[m[1]];
    const s = el('span', 'db-n', n == null ? m[0] : String(n.v));
    if (n?.ev?.length) s.title = `from evidence ${n.ev.map((i) => i + 1).join(', ')}`;
    p.append(s);
    last = re.lastIndex;
  }
  p.append(document.createTextNode(c.words.slice(last)));
  return p;
}

function claimItem(c, verdict) {
  const li = el('li', 'db-claim' + (c.basis === 'scene-unrecorded' ? ' db-dashed' : ''));
  li.tabIndex = 0; li.setAttribute('role', 'button'); li.setAttribute('aria-pressed', 'false'); li.dataset.rule = c.rule;
  const status = STATUS[verdict] || 'neutral';
  const mark = el('span', 'db-mark', glyph(status)); mark.dataset.status = status; mark.setAttribute('aria-hidden', 'true');
  li.append(mark, words(c));
  if (c.pin) { const pin = el('span', 'db-pin', String(c.pin)); pin.setAttribute('aria-label', `pin ${c.pin} on the map`); li.append(pin); }
  const meta = el('div', 'db-meta');
  meta.append(el('span', 'db-word', WORD[verdict] || 'a fact, no verdict'));
  meta.append(el('span', null, `${c.evidence.length} ${c.evidence.length === 1 ? 'record' : 'records'}`));
  if (c.basis === 'scene-unrecorded') meta.append(el('span', 'db-caveat', 'scene file not recorded with the run'));
  li.append(meta);
  li.onclick = () => select(c.rule);
  li.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(c.rule); } };
  return li;
}

function renderStory(d) {
  const h = d.headline || {};
  $('headline').textContent = h.words ? fill(h) : 'No sentence could be written of this run.';
  const ran = (d.how?.ran || []).length, all = Object.keys(d.how?.rules || {}).length;
  $('howline').textContent = `Written by ${ran} of ${all} rules over the run's records, none freehand.`;
  $('sub').textContent = / /.test(S.card?.goal?.name || '') ? S.card.goal.name : '';      // an evaluation's goal is named by its id: nothing to read
  $('note').textContent = `The sentences with a mark come from the run's own records: pick one to see them.${S.asked?.missing.length ? ' What is missing comes from Mission Control\'s record of the goal.' : ''}`;
  const g = $('groups'); g.replaceChildren();
  let pin = 0;
  for (const [k, title] of GROUPS) {
    const list = d[k] || [];
    if (!list.length) continue;
    const fold = k === 'held', sec = el(fold ? 'details' : 'section', fold ? 'db-fold' : 'db-group');
    if (fold) { sec.append(el('summary', null, `${title} (${list.length})`)); sec.open = !(d.weak || []).length && !S.card?.found?.length; } else sec.setAttribute('aria-label', title);
    const ol = el('ol');
    for (const c of list) {
      if (c.at?.p) c.pin = ++pin;
      S.claims.push(c);
      ol.append(claimItem(c, k === 'facts' ? null : c.verdict));
    }
    sec.append(ol); g.append(sec);
  }
  renderNext(d, g);
}

// Try next run and Ready for (RFC-0050 step D-3): the API's fixed words; a suggestion for a weak claim picks that claim
const READY = { yes: ['ok', 'Ready'], partly: ['warn', 'Partly ready'], no: ['neutral', 'Not ready'] };
function renderNext(d, g) {
  const tries = d.try || [];
  const sec = el('details', 'db-fold db-next'); sec.append(el('summary', null, 'Next run'));
  if (!tries.length) sec.append(el('p', 'db-empty', 'Nothing to try: no claim is weak and no input was missing.'));
  else {
    const ol = el('ol', 'db-try');
    tries.forEach((x, i) => {
      const li = el('li'); li.dataset.id = x.id; li.dataset.for = x.for;
      li.append(el('span', 'db-tn', String(i + 1)), el('p', 'db-tw', x.words));
      if (x.for !== 'input' && S.claims.some((c) => c.rule === x.for)) {
        const b = el('button', 'db-for', `for: ${x.for.replace(/_/g, ' ')}`); b.type = 'button';
        b.onclick = () => select(x.for);
        li.append(b);
      } else li.append(el('span', 'db-for db-for--input', 'an input this run went without'));
      ol.append(li);
    });
    sec.append(ol);
  }
  g.append(sec);
  const rd = d.ready;
  if (!rd) return;
  const rs = el('div', 'db-ready'); rs.append(el('h3', 'db-h', 'Ready for'));
  const dl = el('dl', 'db-kv');
  for (const [k, name] of [['comparison', 'A before-and-after comparison'], ['map', 'A map to keep']]) {
    const v = rd[k] || {}, [st, word] = READY[v.state] || ['unknown', 'Unknown'];
    const dt = el('dt', null, name), dd = el('dd'); dd.dataset.ready = k; dd.dataset.state = v.state || 'unknown';
    const badge = el('span', 'ui-badge'); badge.dataset.status = st;
    badge.append(el('span', 'ui-glyph', glyph(st)), el('span', 'ui-word', word));
    dd.append(badge);
    if (v.missing?.length) dd.append(el('span', 'db-why', `Missing: ${v.missing.join('; ')}`));
    dl.append(dt, dd);
  }
  rs.append(dl); sec.append(rs);
}

// the headline's words are the outcome then the chosen claim's, with its numbers filled in (text only: the claim below carries the underlines)
const fill = (c) => c.words.replace(/\{(\w+)\}/g, (_, n) => (c.numbers?.[n] ? String(c.numbers[n].v) : `{${n}}`));
const fmtT = (t) => (Array.isArray(t) ? `${(+t[0]).toFixed(1)}–${(+t[1]).toFixed(1)} s` : t == null ? '—' : `${(+t).toFixed(1)} s`);
const firstT = (t) => (Array.isArray(t) ? t[0] : t);

function select(rule) {
  const c = S.claims.find((x) => x.rule === rule);
  if (!c) return false;
  S.sel = rule;
  for (const li of document.querySelectorAll('.db-claim')) {
    const on = li.dataset.rule === rule, fold = on && li.closest('details');
    li.setAttribute('aria-pressed', String(on)); if (fold) fold.open = true;
  }
  $('evh').replaceChildren(document.createTextNode('Evidence'), el('span', 'db-rule', `${c.rule} v${c.version}`));
  $('evidence').hidden = false;
  const rows = $('evrows'); rows.replaceChildren();
  for (const r of c.evidence) {
    const li = el('li');
    li.append(el('span', 'db-t', fmtT(r.t)), el('span', 'db-ev', r.words), el('span', 'db-from', (r.from || []).join(' · ').replace(/\./g, ' · ')));
    rows.append(li);
  }
  if (!c.evidence.length) rows.append(el('li', null, 'The rule kept no record for this sentence.'));
  const t = c.t ?? firstT(c.evidence.find((r) => r.t != null)?.t);
  const open = $('openRun');
  open.hidden = t == null; open.href = runHref(t);
  drawPins();
  return true;
}
function unselect() {
  S.sel = null; $('evidence').hidden = true;
  for (const li of document.querySelectorAll('.db-claim')) li.setAttribute('aria-pressed', 'false');
  drawPins();
}
$('evclose').onclick = () => { const li = document.querySelector('.db-claim[aria-pressed="true"]'); unselect(); li?.focus(); };
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.sel && !document.querySelector('.pal:not([hidden])')) unselect(); });

function renderHow(d) {
  const how = d.how || {}, kv = $('howkv'); kv.replaceChildren();
  const row = (k, ...v) => { kv.append(el('dt', null, k)); const dd = el('dd'); dd.append(...v); kv.append(dd); };
  row('Read', document.createTextNode((how.read || []).join(', ') || 'nothing'));
  row('Ran', document.createTextNode((how.ran || []).map((r) => `${r} v${how.rules?.[r]?.version ?? '?'}`).join(', ') || 'no rule'));
  const skipped = Object.entries(how.not_applied || {});
  if (skipped.length) row('Not applied', ...skipped.map(([r, why]) => { const s = el('span'); s.append(el('code', null, r), el('span', 'db-why', why)); return s; }));
  const failed = Object.entries(how.failed || {});
  if (failed.length) row('Failed', ...failed.map(([r, why]) => { const s = el('span'); s.append(el('code', null, r), el('span', 'db-why', why)); return s; }));
  const jb = how.judged_by;
  row('Judged by', jb ? el('code', null, `${(jb.path || '').split('/').slice(-2).join('/')} ${String(jb.checksum || '').slice(0, 15)}`) : document.createTextNode('no profile recorded: no threshold gives a verdict'));
  row('Not built', document.createTextNode(how.not_built || '—'));
}

function renderFooter(d, run) {
  const when = run?.started_at_ns ? new Date(run.started_at_ns / 1e6).toISOString().slice(0, 16).replace('T', ' ') : null;
  const ticks = d.track?.ticks;
  const skipped = Object.entries(d.how?.not_applied || {}).map(([r, why]) => `${r}: ${why}`);
  mountProvenance($('prov'), {
    real: `${key}${when ? `, ${when} UTC` : ''}${ticks ? `, ${ticks} ticks of truth` : ''}`,
    derived: `the sentences: ${(d.how?.ran || []).length} rules over the run's records (RFC-0050); the map's track thinned to ${d.track?.points?.length ?? 0} points`,
    notShown: [skipped.length ? skipped.join('; ') : null, 'the comparison itself (Ready for says whether this run can serve one)'].filter(Boolean).join('; '),
  });
}

// ---- the map: the whole floor from above, the route, what it found, the pins ----
const xy = (track) => (track?.points?.length > 1 ? { points: track.points.map(([, x, y]) => [x, y]) } : null);
function drawMap() {
  const stage = $('stage'), w = Math.round(stage.clientWidth), h = Math.round(stage.clientHeight);
  stage.querySelector('.floor')?.remove(); S.plan = null;
  if (!w || !h || !S.body) return;
  const truth = xy(S.body.track), belief = xy(S.body.belief_track);
  S.lines = { truth: !!truth, belief: !!belief };
  S.plan = floorPlan(S.layout, { route: truth ?? belief, belief: truth ? belief : null, things: S.card?.found ?? [], names: w >= 600, width: w, height: h, pad: w >= 600 ? 26 : 14, label: 'The floor from above, with the route it drove' });
  if (S.plan) stage.prepend(S.plan);
  drawPins();
}
function pinState() {
  return [...document.querySelectorAll('.db-dot')].map((d) => ({ n: d.textContent.split(', ').map(Number), x: parseFloat(d.style.left), y: parseFloat(d.style.top), current: d.getAttribute('aria-current') === 'true' }));
}
function drawPins() {
  const host = $('pins');
  host.replaceChildren();
  if (!S.plan) return;
  // claims at one place (a goal not reached and the refusal there) share one dot that names them all: none hides under another
  const dots = [];
  for (const c of S.claims) {
    if (!c.pin) continue;
    const [x, y] = S.plan.place(c.at.p);
    const near = dots.find((o) => Math.hypot(o.x - x, o.y - y) < 14);
    if (near) near.claims.push(c); else dots.push({ x, y, claims: [c] });
  }
  for (const o of dots) {
    const d = el('button', 'db-dot', o.claims.map((c) => c.pin).join(', '));
    d.type = 'button'; d.style.left = `${o.x}px`; d.style.top = `${o.y}px`;
    d.setAttribute('aria-label', o.claims.map((c) => `pin ${c.pin}: ${fill(c)}`).join('; '));
    const cur = o.claims.findIndex((c) => c.rule === S.sel);
    d.setAttribute('aria-current', String(cur >= 0));
    d.onclick = () => select(o.claims[(cur + 1) % o.claims.length].rule);
    host.append(d);
  }
}

// ---- what it found: a card each (its picture where Mission Control kept one, else its colour), what it did not find, and when ----
const clock = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
const cap = (w) => w.replace(/^./, (c) => c.toUpperCase());
function renderFinds() {
  const ul = $('finds'), found = S.card?.found || [];
  ul.hidden = !found.length;
  ul.replaceChildren(...found.map((f) => {
    const li = el('li', 'db-find'), a = el('a'), face = el('span', 'db-face'), room = cap(roomAt(S.layout, f.at) || ''), word = cap(thingWord(f.kind));
    a.href = runHref(f.t); a.title = `Open the moment it stood at the ${thingWord(f.kind)} in Run`;
    if (f.picture) { const img = el('img'); img.alt = ''; img.src = f.picture; img.onerror = () => img.replaceWith(thingMark(f.kind)); face.append(img); } else face.append(thingMark(f.kind));
    a.append(face, el('b', null, word), el('span', null, [room, clock(f.t)].filter(Boolean).join(' · '))); li.append(a); return li;
  }));
  const miss = $('missing'), gone = S.asked?.missing || [];
  miss.hidden = !gone.length;
  miss.replaceChildren(...gone.map((kind, i) => {
    const li = el('li'), p = el('p'), m = thingMark(kind); m.classList.add('db-gone');
    p.append(el('b', null, `No ${thingWord(kind)}.`));
    if (i === 0) p.append(` It ${[S.asked.places ? `looked from ${S.asked.places} place${S.asked.places === 1 ? '' : 's'}` : null, S.asked.share != null ? `saw ${Math.round(S.asked.share * 100)}% of the floor` : null].filter(Boolean).join(' and ') || 'did not see one'}.`);
    li.append(m, p); return li;
  }));
}
function renderTimeline() {
  const t1 = S.run?.t1 ?? S.body.track?.points?.at(-1)?.[0], box = $('timeline');
  box.hidden = !(t1 > 0); if (box.hidden) return;
  const line = el('div', 'db-line');
  for (const f of S.card?.found || []) {
    const a = el('a', 'db-tick'); a.href = runHref(f.t); a.style.left = `${Math.min(100, f.t / t1 * 100)}%`;
    a.setAttribute('aria-label', `${cap(thingWord(f.kind))} at ${clock(f.t)}: open in Run`); a.title = `${cap(thingWord(f.kind))}, ${clock(f.t)}`;
    a.append(thingMark(f.kind)); line.append(a);
  }
  box.replaceChildren(el('span', null, '0:00'), line, el('span', null, clock(t1)));
}

// Mission Control's own record of the goal, when it is behind this Observatory: what is missing, how much of the floor was seen, and the small pictures. The run
// has none of these; without Mission Control the page says only what the run says.
async function askControl(found) {
  const h = await json(`${API}health`);
  if (!h.body?.control) return;
  const C = '../../control/api/v1/', q = await json(`${C}goal-runs?run=${encodeURIComponent(key)}`), g = q.body?.runs?.[0];
  if (!g) return;
  const r = g.result || {}, places = /looked from (\d+) places?/.exec(g.reason || '');
  if (Array.isArray(r.missing)) S.asked = { missing: r.missing, places: places ? +places[1] : null, share: typeof r.seen_share === 'number' ? r.seen_share : null };
  const site = g.site_id ?? g.site, objects = (r.found || []).map((x) => x.object).filter((o) => o?.id && o.kind);
  if (!site || !objects.length) return;
  const s = await json(`${C}sites/${encodeURIComponent(site)}/objects`), has = new Set((s.body?.objects || []).filter((o) => o.picture).map((o) => o.id));
  for (const kind of new Set(found.map((f) => f.kind))) {      // the same things in the same order, only where both list as many of a kind
    const mine = found.filter((f) => f.kind === kind), theirs = objects.filter((o) => o.kind === kind);
    if (mine.length === theirs.length) mine.forEach((f, i) => { if (has.has(theirs[i].id)) f.picture = `${C}sites/${encodeURIComponent(site)}/objects/${encodeURIComponent(theirs[i].id)}/picture`; });
  }
}

// The camera AI's score (GET .../perception, observatory.camera_ai): the API's words and numbers, none of the page's own; no pass or fail, since the check sets no threshold.
// A run with no camera AI record shows nothing, unless its profile has a perception sensor: then it says why there is no score.
const NUM = (v, unit) => (v == null ? 'none' : unit ? `${(+v).toFixed(2)} ${unit}` : String(v));
function renderCameraAi(p) {
  S.camai = p;
  if (!p || (p.state === 'none' && !p.expected)) return;
  const pane = $('camai'), kv = $('camaikv');
  pane.hidden = false;
  kv.replaceChildren();
  const add = (k, v) => { kv.append(el('dt', null, k), el('dd', null, v)); };
  const s = p.score;
  $('camailine').textContent = p.state === 'scored' ? p.note : p.state === 'off' ? `The camera AI was off for this run: ${p.reason}` : p.state === 'pending' ? `Score not ready: ${p.reason}` : `No score: ${p.reason}`;
  pane.dataset.state = p.state;
  if (s) {
    add('Asks', `${NUM(s.asks)} (${NUM(s.answers)} answered)`);
    add('Found', NUM(s.found));
    add('Matched', NUM(s.matched));
    add('Wrong', s.wrong_words);
    add('Missed', s.missed == null ? 'not known' : NUM(s.missed));
    add('Median error', NUM(s.median_error_m, 'm'));
    add('Largest error', NUM(s.largest_error_m, 'm'));
  }
  if (p.answered_by) add('Answers from', p.answered_by.words);
  // the referee writes the score a moment after the run closes: ask again until it is there (never a "no score" kept in the meantime)
  if (p.state === 'pending' && S.camaiTries++ < 40) setTimeout(() => json(`${API}runs/${key}/perception`).then((r) => { if (r.status === 200) renderCameraAi(r.body); }), 3000);
}

async function main() {
  const [d, run, cam] = await Promise.all([json(`${API}runs/${key}/debrief`), json(`${API}runs/${key}`), json(`${API}runs/${key}/perception`)]);
  S.run = run.body;
  renderCameraAi(cam.status === 200 ? cam.body : null);
  if (d.status !== 200 || !d.body?.available) {
    const why = d.status === 409 ? 'This run is still being written: a debrief is of a finished run.' : (d.body?.why || d.body?.error || `The debrief could not be read (${d.status}).`);
    $('headline').textContent = 'No debrief for this run';
    $('sub').textContent = why;
    mountProvenance($('prov'), { real: key, notShown: `the debrief: ${why}` });
    $('db').setAttribute('aria-busy', 'false');
    S.ready = window.__debrief.ready = true;
    return;
  }
  S.body = d.body;
  const card = await json(`${API}runs/${key}/card`);
  S.card = card.status === 200 ? card.body : null;
  await askControl(S.card?.found || []).catch(() => {});
  renderStory(S.body);
  renderHow(S.body);
  renderFooter(S.body, S.run);
  // the index says which scenes have a layout (as the run view reads it): no request for one it does not have
  const index = await json(`${API}scenes`);
  const listed = (Array.isArray(index.body) ? index.body : index.body?.scenes || []).find((x) => x.id === sceneId);
  const sc = listed && listed.kind !== 'no layout' ? await json(`${API}scenes/${encodeURIComponent(sceneId)}`) : { status: 404 };
  const scene = sc.status === 200 && sc.body ? sc.body : null;
  // the names a person knows it by: the world's, and when it was driven; the ids stay in the tooltips
  const crumb = $('topbar').querySelector('.ui-crumbs a[href*="scene="]'), here = $('topbar').querySelector('.ui-crumbs [aria-current]'), at = S.run?.started_at_ns ? new Date(S.run.started_at_ns / 1e6) : null;
  if (scene?.name) { crumb.textContent = scene.name; crumb.title = sceneId; }
  if (here && at) {
    const today = at.toDateString() === new Date().toDateString();
    here.textContent = `${today ? 'Today' : at.toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })} ${at.toTimeString().slice(0, 5)}`; here.title = runName;
  }
  const n = S.claims.filter((c) => c.pin).length;
  const hasT = !!S.body.track?.points?.length, hasB = !!S.body.belief_track?.points?.length;
  const swatch = (cls, word) => { const k = el('span', 'db-key'); k.append(el('i', `db-swatch ${cls}`), document.createTextNode(word)); return k; };
  $('mapcap').replaceChildren(document.createTextNode(scene ? '' : 'No scene layout. '),
    ...(hasT ? [swatch('db-sw-route', 'where it drove (the truth)')] : [el('b', null, 'No truth recorded')]), ...(hasB ? [swatch(hasT ? 'db-sw-belief' : 'db-sw-route', 'where it believed it was')] : []),
    document.createTextNode(`${n ? `${n} ${n === 1 ? 'pin' : 'pins'}. ` : ''}Pick a sentence or a pin for its evidence.`));
  S.layout = scene;
  renderFinds(); renderTimeline(); drawMap();
  new ResizeObserver(drawMap).observe($('stage'));
  $('db').setAttribute('aria-busy', 'false');
  requestAnimationFrame(() => { S.ready = window.__debrief.ready = true; });
}

main().catch((e) => {
  $('headline').textContent = 'The debrief could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__debrief.ready = true;
});
