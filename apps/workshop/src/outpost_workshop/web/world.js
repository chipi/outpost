// One world (RFC-0063): what was asked and what was done about it at the left, the world at the right, its versions under it. /worlds/new is the same page before there is a world.
// An ask is worked on by the Workshop (worldasks.py); this page reads it until it ends, shows each step, and draws the world as it stands after each build.
import { api, badge, click, fail, h, plural, post, put, setThing, shell } from './common.js';
import { item } from '../lib/parts/parts.js';
import { live, picture } from '../lib/worldview.js';
import { putThings } from './worldthings.js';

const OPEN = ['proposed', 'running', 'asking', 'waiting'];
const DETAIL = [['plain', 'Plain', 'only what you name'], ['furnished', 'Furnished', 'what belongs in such a place'], ['rich', 'Rich', 'furnished, with small things and colour']];
const main = shell('Worlds', 'World', { real: 'what was asked, what was built and what was refused', derived: 'the 3D view, drawn from the world file', notShown: 'what the model costs; how a robot drives there' });
const here = decodeURIComponent(location.pathname.split('/').pop());
let world = null, asks = [], ask = null, about = null, at = null, stage = null, asked = 0, timer = null;

const words = (e) => e.message.replace(/^[a-z_]+: /, '');
const versionScene = (id, v) => api(`worlds/${encodeURIComponent(id)}?version=${v}`);

// ---- the page's parts ----
const log = h('div', { class: 'wd-log', id: 'log', 'aria-live': 'polite' });
const now = h('div', { class: 'wd-now', id: 'now', role: 'status' });
const text = h('textarea', { id: 'text', rows: '2', 'aria-label': 'What should change?', placeholder: 'What should change?' });
const send = h('button', { class: 'ui-btn ui-btn--primary', type: 'submit', id: 'send' }, 'Send');
const form = h('form', { class: 'wd-box', id: 'ask' }, text, h('div', { class: 'wd-line' }, h('span', { id: 'model', class: 'muted' }), send));
const facts = h('div', { class: 'wd-facts', id: 'facts' });
const view = h('div', { class: 'wd-view', id: 'view' });
const strip = h('div', { class: 'wd-strip', id: 'versions', role: 'group', 'aria-label': 'Versions' });
const sides = h('span', { class: 'rl-switch wd-side', role: 'group', 'aria-label': 'View' }, [['above', 'At an angle'], ['top', 'From above']].map(([v, word]) => click(h('button', { type: 'button', 'data-side': v, 'aria-pressed': String(v === 'above') }, word), (e) => {
  for (const b of sides.children) b.setAttribute('aria-pressed', String(b.dataset.side === v));
  stage?.from(v);
})));

function maker() {
  main.className = 'page wide wd-page';
  put(main, h('h1', { class: 'sr', id: 'name' }, world?.name ?? 'New world'), h('div', { class: 'wd' }, h('section', { class: 'wd-talk', 'aria-label': 'Conversation' }, log, now, form), h('section', { class: 'wd-show', 'aria-label': 'The world' }, facts, view, strip)));
  put(view, sides, h('p', { class: 'wd-note', id: 'view-note' }, 'The world appears here after the first build'));
  stage = live(view);
}

// ---- before there is a world ----
function start(examples) {
  main.className = 'page wide shelf';
  const say = h('textarea', { id: 'text', rows: '3', 'aria-label': 'Describe the world', placeholder: 'A small café with six tables and a bar', maxlength: '4000' });
  const style = h('input', { class: 'ui-input', id: 'style', type: 'text', maxlength: '500', placeholder: 'Style, if it matters: warm, old, bright colours', 'aria-label': 'Style' });
  const why = h('p', { class: 'error', id: 'start-error', role: 'alert', hidden: true });
  const build = h('button', { class: 'ui-btn ui-btn--primary', type: 'submit', id: 'build', disabled: !about.model }, 'Build it');
  let detail = 'furnished';
  const line = h('span', { class: 'muted', id: 'detail-line' });
  const pick = h('span', { class: 'rl-switch', role: 'group', 'aria-label': 'How much is in it' }, DETAIL.map(([v, word]) => click(h('button', { type: 'button', 'data-detail': v }, word), () => paint(v))));
  function paint(v) {
    detail = v;
    for (const b of pick.children) b.setAttribute('aria-pressed', String(b.dataset.detail === v));
    line.textContent = DETAIL.find((d) => d[0] === v)[2];
  }
  paint(detail);
  const f = h('form', { class: 'wd-box', id: 'make' }, say, style, h('div', { class: 'wd-line' }, pick, line, build));
  const bad = (e) => { why.hidden = false; put(why, badge('error', 'not started'), ' ', words(e)); build.disabled = !about.model; };
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!say.value.trim()) return say.focus();
    build.disabled = true;
    try { begin(await post('worlds/asks', { text: say.value.trim(), detail, ...(style.value.trim() ? { style: style.value.trim() } : {}) })); } catch (err) { bad(err); }
  });
  const ideas = h('div', { class: 'wd-ideas', id: 'examples' });
  put(main, h('div', { class: 'wd-start' }, h('h1', null, 'What world do you want?'), about.model ? null : h('p', { id: 'no-model' }, badge('warn', 'No model'), ' ', about.why_none), f, why, h('p', { class: 'muted' }, 'Or start from one of these'), ideas));
  setThing('Worlds', 'New world');
  document.title = 'New world · Workshop';
  if (about.model) say.focus();
  (async () => {
    for (const x of examples) {
      const img = h('img', { alt: '', class: 'world-pic' });
      const a = item({ href: '#', id: x.id, name: x.name, picture: { art: img } });
      a.addEventListener('click', async (e) => {
        e.preventDefault();
        try { open((await post('worlds', { example: x.id })).id); } catch (err) { bad(err); }
      });
      ideas.append(a);
      try { img.src = picture((await api('worlds/examples/' + x.id)).scene, 480, 270); } catch (e) { img.remove(); }
    }
  })();
}

// ---- an ask at work ----
function begin(q) {
  if (!stage) maker();
  ask = q;
  if (!world) history.replaceState(null, '', 'worlds/new?ask=' + q.id);
  asked = -1;
  at = null;
  drawAll();
  poll();
}

async function poll() {
  clearTimeout(timer);
  try {
    const q = await api('worlds/asks/' + ask.id);
    ask = q;
    const made = q.steps.filter((s) => s.result?.world).length;
    if (made && made !== asked) { asked = made; paint(await api(`worlds/asks/${q.id}/scene`)); }
    if (!OPEN.includes(q.state) && (q.state !== 'done' || q.over !== false)) {
      ask = null;
      if (q.version) { if (world) await load(world.id); else return open(q.world); } else { asks = [q, ...asks.filter((x) => x.id !== q.id)]; }
      if (!world && !q.version) ended = q;
      return drawAll();
    }
  } catch (e) { put(now, badge('warn', 'No answer'), ' ', words(e), '. Asking again.'); timer = setTimeout(poll, 3000); return; }
  drawAll();
  timer = setTimeout(poll, 800);
}
let ended = null;       // a new world's ask that ended with nothing saved: it stays on the page, with its reasons

const open = (id) => location.assign('worlds/' + encodeURIComponent(id));

// ---- the conversation ----
function steps(q) {
  if (!q.steps?.length) return null;
  return h('details', { class: 'wd-steps', open: OPEN.includes(q.state) }, h('summary', null, plural(q.steps.length, 'step')), h('ol', null, q.steps.map((s) => {
    const r = s.result, bad = r && r.state !== 'done', w = r?.world ?? {};
    return h('li', { 'data-state': r ? (bad ? 'refused' : 'done') : 'now' }, h('span', null, s.say || 'Build'), h('code', null, s.tool), bad && r.reason ? h('p', { class: 'wd-no', title: r.reason }, 'Refused: ', r.reason.length > 180 ? r.reason.split('; there are ')[0].slice(0, 180) : r.reason) : null,
      s.why ? h('p', { class: 'muted' }, 'Its reason: ', s.why) : null, (w.fixed ?? []).map((x) => h('p', { class: 'muted' }, 'Put right: ', x)), (w.left_out ?? []).map((x) => h('p', { class: 'wd-no' }, 'Left out: ', x)));
  })));
}

function plan(q) {
  if (!q.plan?.places?.length) return null;
  return h('details', { class: 'wd-steps' }, h('summary', null, `The plan: ${plural(q.plan.places.length, 'place')}`), h('ul', null, q.plan.places.map((p) => h('li', null, h('b', null, p.name), ' ', Object.entries(p.things).map(([t, n]) => (n > 1 ? `${n} × ${t}` : t)).join(', ')))));
}

function turn(q, version) {
  const missing = Object.entries(q.missing ?? {}).map(([t, n]) => `${n} × ${t}`).join(', ');
  return [h('div', { class: 'wd-you' }, q.text), h('div', { class: 'wd-turn', 'data-state': q.state },
    q.answer && !OPEN.includes(q.state) ? h('p', null, q.answer, version ? [' ', chip(version)] : null) : null,
    q.unfinished ? h('p', null, badge('warn', 'Not finished'), ' ', missing ? `Not in it: ${missing}` : 'It ran out of tries') : null,
    !OPEN.includes(q.state) && q.state !== 'done' ? h('p', null, badge(q.state === 'stopped' ? 'neutral' : 'warn', world ? 'The world is as it was' : 'Nothing was saved')) : null,
    q.problem ? h('p', null, badge('error', 'Not saved'), ' ', q.problem) : null,
    plan(q), steps(q))];
}

const chip = (n) => click(h('button', { type: 'button', class: 'wd-ver', 'data-version': n, 'aria-pressed': String(n === shownVersion()), 'aria-label': `Show version ${n}` }, 'v' + n), () => show(n));
const shownVersion = () => at ?? world?.version;

function talk() {
  const out = [];
  if (world) {
    const rows = world.versions.map((v) => ({ t: v.time, v, q: asks.find((q) => q.version === v.version && q.state === 'done') })).concat(asks.filter((q) => !OPEN.includes(q.state) && !q.version).map((q) => ({ t: q.created_at, q })));
    const time = (t) => (typeof t === 'number' ? t : Date.parse(t) / 1000);
    rows.sort((a, b) => time(a.t) - time(b.t));
    for (const { v, q } of rows) {
      if (q) out.push(turn(q, v?.version));
      else out.push(v.said ? h('div', { class: 'wd-you' }, v.said) : null, h('div', { class: 'wd-turn' }, h('p', null, v.back_to ? `Back to version ${v.back_to}` : v.version === 1 ? 'Started from an example' : 'Changed by hand', ' ', chip(v.version))));
    }
  } else if (ended) out.push(turn(ended));
  if (ask) out.push(turn(ask));
  return out;
}

function working() {
  if (!ask) { delete now.dataset.question; return put(now, ended ? h('div', { class: 'wd-line' }, h('a', { class: 'ui-btn', href: 'worlds/new' }, 'Start again')) : null); }
  const stop = click(h('button', { class: 'ui-btn', type: 'button', id: 'stop-ask' }, 'Stop'), async () => { try { await post(`worlds/asks/${ask.id}/stop`, {}); poll(); } catch (e) { poll(); } });
  if (ask.state === 'asking') {
    const q = ask.asked, turnOf = String(ask.questions.length);
    const reply = async (answer) => { try { ask = await post(`worlds/asks/${ask.id}/reply`, { answer }); poll(); } catch (e) { put(now, badge('error', 'not sent'), ' ', words(e)); } };
    const own = h('input', { class: 'ui-input', id: 'reply', 'aria-label': 'Your answer', placeholder: 'Your answer' });
    own.addEventListener('keydown', (e) => { if (e.key === 'Enter' && own.value.trim()) { e.preventDefault(); reply(own.value.trim()); } });
    if (now.dataset.question === turnOf) return;       // it is being answered: leave what is typed alone
    now.dataset.question = turnOf;
    return put(now, h('p', null, h('b', null, q.question)), h('div', { class: 'wd-line' }, (q.options ?? []).map((o) => click(h('button', { class: 'ui-btn', type: 'button' }, o), () => reply(o))), own, stop));
  }
  delete now.dataset.question;
  const made = ask.steps.filter((s) => s.result?.world).length;
  put(now, h('div', { class: 'wd-line' }, h('span', { class: 'wd-dot', 'aria-hidden': 'true' }), h('span', null, !made ? (ask.detail && !ask.plan ? 'Planning the place' : 'Thinking about the first build') : `Built ${made === 1 ? 'once' : made + ' times'}, looking at what is left`), stop));
}

// ---- the world ----
async function show(n) {
  at = n === world.version ? null : n;
  drawAll();
  try { const s = await versionScene(world.id, n); if (shownVersion() === n) { paint(s); drawWorld(); } } catch (e) { put(now, badge('error', 'could not load'), ' ', words(e)); }
}

// what is drawn, and what there is to say about it: its size, and that hills are drawn roughly
function paint({ scene, size_m }) {
  size = `${size_m[0]} × ${size_m[1]} m`;
  stage.show(scene);
  const note = document.getElementById('view-note');
  note.hidden = !scene.terrain;
  note.textContent = scene.terrain ? 'The hills are drawn roughly' : '';
}
let size = null;

const thumbs = new Map();
async function thumb(img, v) {
  if (!thumbs.has(v.scene)) thumbs.set(v.scene, picture((await versionScene(world.id, v.version)).scene, 240, 135));
  img.src = thumbs.get(v.scene);
}

function drawWorld() {
  const wide = size ? h('b', { id: 'size' }, size) : null;
  strip.hidden = !world || world.versions.length < 2;
  if (!world) return put(facts, wide, h('span', { class: 'muted' }, size ? 'Not saved yet' : ask ? 'Nothing built yet' : 'Nothing was built'));
  const v = world.versions[shownVersion() - 1];
  put(facts, wide, h('span', { class: 'muted', id: 'saved' }, `Version ${v.version}, saved`), h('span', { class: 'grow' }),
    at ? click(h('button', { class: 'ui-btn', type: 'button', id: 'back', disabled: !!ask }, `Go on from version ${at}`), async () => { try { await post(`worlds/${world.id}/back`, { base: world.version, to: at }); await load(world.id); } catch (e) { put(now, badge('error', 'not done'), ' ', words(e)); } }) : null,
    at ? null : click(h('button', { class: 'ui-btn', type: 'button', id: 'put-things', disabled: !!ask }, 'Put a thing in'), () => putThings({ world: () => world, changed: () => load(world.id) })),
    click(h('button', { class: 'ui-btn', type: 'button', id: 'copy' }, 'Make a copy'), async () => { try { open((await post('worlds', { copy: { world: world.id, version: shownVersion() } })).id); } catch (e) { put(now, badge('error', 'not copied'), ' ', words(e)); } }),
    click(h('button', { class: 'ui-btn', type: 'button', id: 'away' }, world.away ? 'Bring back' : 'Put away'), async () => { try { world.away = (await post(`worlds/${world.id}/away`, { away: !world.away })).away; drawWorld(); } catch (e) { put(now, badge('error', 'not done'), ' ', words(e)); } }));
  if (strip.childElementCount !== world.versions.length) {
    put(strip, world.versions.map((x) => { const img = h('img', { alt: '' }); thumb(img, x).catch(() => img.remove()); return click(h('button', { type: 'button', 'data-version': x.version, 'aria-label': `Version ${x.version}${x.said ? ': ' + x.said : ''}` }, img, h('span', null, 'v' + x.version)), () => show(x.version)); }));
  }
  for (const b of strip.children) b.setAttribute('aria-pressed', String(Number(b.dataset.version) === shownVersion()));
}

let said = '';
function drawAll() {
  const key = JSON.stringify([ask, asks.length, world?.version, at, ended?.id]);
  if (key !== said) {
    said = key;
    const low = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    const opened = [...log.querySelectorAll('details')].map((d) => d.open);
    put(log, talk());
    log.querySelectorAll('details').forEach((d, i) => { if (i < opened.length) d.open = opened[i]; });
    if (low) log.scrollTop = log.scrollHeight;
  }
  working();
  drawWorld();
  const why = !about.model ? about.why_none : at ? `You are looking at version ${at}. Go on from it to change it.` : null;
  text.disabled = send.disabled = !!ask || !!why || !world;
  document.getElementById('model').textContent = why ?? `Model: ${about.model}`;
  form.hidden = !world;
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const t = text.value.trim();
  if (!t) return text.focus();
  send.disabled = true;
  try { begin(await post('worlds/asks', { text: t, world: world.id, base: world.version })); text.value = ''; } catch (err) { put(now, badge('error', 'not sent'), ' ', words(err)); send.disabled = false; }
});
text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });

async function load(id) {
  const [w, mine] = await Promise.all([api('worlds/' + encodeURIComponent(id)), api('worlds/asks?world=' + encodeURIComponent(id))]);
  about = mine;
  world = w; at = null;
  asks = await Promise.all(mine.asks.map((q) => api('worlds/asks/' + q.id)));
  ask = asks.find((q) => OPEN.includes(q.state)) ?? null;
  setThing('Worlds', w.name);
  document.title = `${w.name} · Workshop`;
  if (!stage) maker();
  document.getElementById('name').textContent = w.name;
  paint(w);
  drawAll();
  log.scrollTop = log.scrollHeight;
}

try {
  if (here === 'new') {
    about = await api('worlds/asks');
    const id = new URLSearchParams(location.search).get('ask');
    if (id) begin(await api('worlds/asks/' + encodeURIComponent(id)));
    else start((await api('worlds/examples')).examples);
  } else {
    await load(here);
    if (ask) poll();
  }
} catch (e) { fail(main, e); }
