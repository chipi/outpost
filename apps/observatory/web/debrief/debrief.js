// The debrief page (RFC-0050 section 2): one finished run told in sentences, each from a versioned rule with its numbers underlined, its
// evidence and its pin. It only shows what GET .../debrief answers; it writes no sentence of its own. The map is the run view's top view
// (three/views.js, three/build.js), shared, not copied. window.__debrief is the tests' handle: {ready, select(rule), state()}.
import * as THREE from 'three';
import { Views } from '../three/views.js';
import { buildScene, readPalette, C } from '../three/build.js';
import { createStage } from '../../lib/stage/stage.js';
import { withCorners } from '../shell/shell.js';
import { svgI } from '../shell/icons.js';
import { mountTopBar } from '../../lib/brand.js';
import { mountProvenance } from '../../lib/provenance.js';
import { glyph, label, statusOf } from '../../lib/status.js';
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
const GROUPS = [['held', 'What held'], ['weak', 'What was weak'], ['facts', 'Measured, with no verdict']];

const S = { camaiTries: 0, body: null, run: null, claims: [], sel: null, views: null, renderer: null, scene: null, stage: null, ready: false };
window.__debrief = { ready: false, select: (rule) => select(rule), palette: () => palette, state: () => ({ camai: S.camai ? S.camai.state : null, sel: S.sel, pins: pinState(), claims: S.claims.map((c) => c.rule), lines: { truth: !!trackObj, belief: !!beliefObj } }) };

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
  if (S.renderer) { readPalette(); S.stage?.setTokens?.(); rebuildMap(); }
}
applyTheme(stored() || (mq.matches ? 'light' : 'dark'));
mq.addEventListener?.('change', () => { if (!stored()) applyTheme(mq.matches ? 'light' : 'dark'); });
$('themeBtn').onclick = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true);

// ---- the bar: Scenes / the scene / the run; the page switch Run, Debrief, Watch (no Compare: its own RFC) ----
const bar = mountTopBar($('topbar'), {
  app: 'observatory', themeControl: $('themeBtn'), commands: true,
  crumbs: { path: [{ label: 'Scenes', href: '../three/#scenes' }, { label: sceneId, href: `../three/#${new URLSearchParams({ scene: sceneId })}` }, { label: runName }] },
  nav: [{ label: 'Run', href: runHref(null) }, { label: 'Debrief', current: true }, { label: 'Watch', href: watchHref }],
});

// the Commands button and Ctrl/Cmd+K (UXS-003 rule 2): verbs.js loads on the first ask, never with the page
bar.commands.id = 'paletteBtn';
const palette = lazyOpen({
  button: bar.commands, onError: (m) => say(m, true),
  load: () => import('./verbs.js').then((m) => m.mount({
    claims: () => S.claims, sel: () => S.sel, select, fill, body: () => S.body, runHref, watchHref, fitAll, say,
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
  $('sub').textContent = `Written by ${ran} of ${all} rules over the run's records, none freehand. Each number is underlined; pick a sentence for its evidence.`;
  const g = $('groups'); g.replaceChildren();
  let pin = 0;
  for (const [k, title] of GROUPS) {
    const list = d[k] || [];
    if (!list.length && k === 'facts') continue;
    const sec = el('section', 'db-group'); sec.append(el('h2', null, title));
    if (!list.length) { sec.append(el('p', 'db-empty', k === 'weak' ? 'Nothing the rules judge weak.' : 'Nothing the rules judge held.')); g.append(sec); continue; }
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
  const sec = el('section', 'db-group db-next'); sec.append(el('h2', null, 'Try next run'));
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
  const rs = el('section', 'db-group db-ready'); rs.append(el('h2', null, 'Ready for'));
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
  rs.append(dl); g.append(rs);
}

// the headline's words are the outcome then the chosen claim's, with its numbers filled in (text only: the claim below carries the underlines)
const fill = (c) => c.words.replace(/\{(\w+)\}/g, (_, n) => (c.numbers?.[n] ? String(c.numbers[n].v) : `{${n}}`));
const fmtT = (t) => (Array.isArray(t) ? `${(+t[0]).toFixed(1)}–${(+t[1]).toFixed(1)} s` : t == null ? '—' : `${(+t).toFixed(1)} s`);
const firstT = (t) => (Array.isArray(t) ? t[0] : t);

function select(rule) {
  const c = S.claims.find((x) => x.rule === rule);
  if (!c) return false;
  S.sel = rule;
  for (const li of document.querySelectorAll('.db-claim')) li.setAttribute('aria-pressed', String(li.dataset.rule === rule));
  $('evh').replaceChildren(document.createTextNode('Evidence'), el('span', 'db-rule', `${c.rule} v${c.version}`));
  $('evhint').hidden = true;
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
  if (c.at?.p) focusOn(c.at.p); else fitAll();
  drawPins();
  return true;
}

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

// ---- the map: the run view's top view of the scene, the truth's track, the pins ----
let trackObj = null, beliefObj = null, sceneObj = null, sceneData = null;
const line = (pts, color, z) => {
  const g = new THREE.BufferGeometry().setFromPoints(pts.map(([, x, y]) => new THREE.Vector3(x, y, z)));
  const o = new THREE.Line(g, new THREE.LineBasicMaterial({ color, toneMapped: false, depthTest: false }));
  o.renderOrder = 5; return o;
};
function rebuildMap() {
  if (!S.scene) return;
  if (sceneObj) S.scene.remove(sceneObj);
  if (sceneData) { sceneObj = buildScene(sceneData); S.scene.add(sceneObj); }
  for (const o of [trackObj, beliefObj]) if (o) { S.scene.remove(o); o.geometry.dispose(); }
  trackObj = beliefObj = null;
  // the belief under the truth, in its own colour (the run view's): where the two part is the drift belief_drift measures
  const bel = S.body?.belief_track?.points || [], pts = S.body?.track?.points || [];
  if (bel.length > 1) { beliefObj = line(bel, C.belief, 0.015); S.scene.add(beliefObj); }
  if (pts.length > 1) { trackObj = line(pts, C.truth, 0.02); S.scene.add(trackObj); }
  render();
}
function render() { if (S.views) { S.views.render(); drawPins(); } }
function slot() { return S.views?.slots?.[0]; }
function fitAll() { const s = slot(); if (!s) return; s.held = false; S.views.resetCamera(s); render(); }
function focusOn(p) {
  const s = slot(); if (!s) return;
  S.views.resetCamera(s);
  // about three metres round the pin, never closer than the whole scene: near enough to read, far enough to see where it is
  const b = S.views.bounds, span = Math.max(b[1] - b[0], b[3] - b[2]), cam = s.camera;
  cam.zoom = Math.min(3, Math.max(1, span / 3)); cam.position.set(p[0], p[1], cam.position.z); s.controls.target.set(p[0], p[1], 0);
  cam.updateProjectionMatrix(); s.controls.update(); s.held = true;
  render();
}
function pinState() {
  return [...document.querySelectorAll('.db-dot')].map((d) => ({ n: d.textContent.split(', ').map(Number), x: parseFloat(d.style.left), y: parseFloat(d.style.top), current: d.getAttribute('aria-current') === 'true' }));
}
function drawPins() {
  const host = $('pins'), r = $('stage').getBoundingClientRect();
  host.replaceChildren();
  if (!S.views) return;
  // claims at one place (a goal not reached and the refusal there) share one dot that names them all: none hides under another
  const dots = [];
  for (const c of S.claims) {
    if (!c.pin) continue;
    const q = S.views.project([c.at.p[0], c.at.p[1], 0]);
    if (!q) continue;
    const x = q[0] - r.left, y = q[1] - r.top;
    if (x < -10 || y < -10 || x > r.width + 10 || y > r.height + 10) continue;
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

async function initMap(scene) {
  sceneData = scene;
  const stage = $('stage');
  const canvas = document.createElement('canvas');
  stage.prepend(canvas);
  S.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  S.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  S.scene = new THREE.Scene();
  readPalette();
  const bounds = scene?.bounds ?? [-4, 4, -3, 3];
  S.stage = createStage(THREE, S.scene, S.renderer, { bounds });
  S.views = new Views(stage, S.renderer, S.scene, () => render());
  S.views.coords = false;
  S.views.setup('top', bounds, 'world');
  rebuildMap();
  new ResizeObserver(() => { S.views.resize(); render(); }).observe(stage);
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
  renderStory(S.body);
  renderHow(S.body);
  renderFooter(S.body, S.run);
  const v = S.run?.verdict;
  if (v) {
    // number first (UXS-003 rule 4), the verdict's status by the ladder with its glyph and word
    const st = statusOf('verdict', v), p = el('span', 'ui-badge'), end = S.body.track?.points?.slice(-1)[0]?.[0];
    p.dataset.status = st;
    p.append(el('span', 'ui-glyph', glyph(st)), el('span', 'ui-word', `${end != null ? `${(+end).toFixed(1)} s ` : ''}${String(v).replace(/_/g, ' ')}`));
    p.title = `the run's end: ${label(st)}`;
    $('pills').append(p);
  }
  // the index says which scenes have a layout (as the run view reads it): no request for one it does not have
  const index = await json(`${API}scenes`);
  const listed = (Array.isArray(index.body) ? index.body : index.body?.scenes || []).find((x) => x.id === sceneId);
  const sc = listed && listed.kind !== 'no layout' ? await json(`${API}scenes/${encodeURIComponent(sceneId)}`) : { status: 404 };
  const scene = sc.status === 200 && sc.body ? withCorners({ boxes: [], hazards: [], ...sc.body }) : null;
  if (/^world-[0-9a-f]{16}$/.test(sceneId) && scene?.name) $('topbar').querySelector('.ui-crumbs a[href*="scene="]').textContent = scene.name;      // a made world's id says nothing (as the run view)
  const n = S.claims.filter((c) => c.pin).length;
  const hasT = !!S.body.track?.points?.length, hasB = !!S.body.belief_track?.points?.length;
  const swatch = (cls, word) => { const k = el('span', 'db-key'); k.append(el('i', `db-swatch ${cls}`), document.createTextNode(word)); return k; };
  $('mapcap').replaceChildren(document.createTextNode(scene ? '' : 'No scene layout. '),
    ...(hasT ? [swatch('db-sw-truth', 'the truth')] : [el('b', null, 'No truth recorded')]), ...(hasB ? [swatch('db-sw-belief', 'where it believed it was')] : []),
    document.createTextNode(`${n ? `${n} ${n === 1 ? 'pin' : 'pins'}. ` : ''}Pick a sentence or a pin to fly to its evidence.`));
  try { await initMap(scene); } catch (e) { $('mapcap').textContent = `The map could not be drawn: ${e.message}`; }
  const first = S.body.weak?.[0] || S.body.held?.[0];
  if (first) select(first.rule);
  $('db').setAttribute('aria-busy', 'false');
  requestAnimationFrame(() => { S.ready = window.__debrief.ready = true; });
}

main().catch((e) => {
  $('headline').textContent = 'The debrief could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__debrief.ready = true;
});
