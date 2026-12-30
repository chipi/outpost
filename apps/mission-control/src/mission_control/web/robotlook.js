// The front of a robot's page: what needs the operator, in plain words, and the robot's picture with its parts named where they are. It has no rule of its own:
// every row is one or more of readiness.js's checks (the page's "All checks"), and a part says only what the robot reports. Loaded by app.js with the page.
const LIMIT = { stuck: 'stuck', max_speed: 'too fast', time_limit: 'out of time', fall: 'falling', contact: 'touching something', drop_clearance: 'near a drop', no_go_area: 'near a closed area' };
const orList = (w) => (w.length > 1 ? `${w.slice(0, -1).join(', ')} or ${w[w.length - 1]}` : w[0]);
const secs = (r) => (r.state_at != null ? Math.round(Math.max(0, Date.now() - r.state_at) / 1000) : r.last_seen_age_s != null ? Math.round(r.last_seen_age_s) : null);
const age = (s) => (s < 90 ? `${s} seconds` : s < 5400 ? `${Math.round(s / 60)} minutes` : `${Math.round(s / 3600)} hours`);

// r: the robot view; list: readiness.js's checks of it. -> {head, rows: [{id, status, title, line, start?}], of}, what needs a person first.
export function says(r, list, { fresh, up, starting, readers = [], cameraName = (x) => x.name, stranger = null }) {
  const c = Object.fromEntries(list.map((x) => [x.id, x])), rows = [], s = secs(r);
  const add = (id, status, title, line, more) => rows.push({ id, status, title, line, ...more });
  const alive = r.online && c.gate.status !== 'error';
  if (starting) add('answers', 'neutral', 'It is starting', r.environment_progress && r.environment_progress.phase ? String(r.environment_progress.phase) : 'It answers when it is ready.');
  else if (!up) add('answers', r.environment_state === 'failed' ? 'error' : 'warn', r.environment_state === 'failed' ? 'It could not start' : 'It is not started', r.environment_reason || 'Choose where it runs, and start it there.', { start: true });
  else if (!r.online) add('answers', 'error', 'It does not answer', s != null ? `Last heard ${age(s)} ago.` : 'Not heard yet.');
  else if (!alive) add('answers', 'error', 'It cannot be driven', 'The program that passes on its commands does not answer.');
  else if (fresh !== 'fresh') add('answers', 'warn', 'What it says is old', s != null ? `Last heard ${age(s)} ago.` : '');
  if (alive && up) {
    if (stranger) add('free', 'warn', 'Someone else drives it', `Its commands come from ${stranger}.`);
    else if (c.free.status === 'warn') add('free', 'warn', 'Someone else drives it', `Held by ${r.lock.holder}.`);
    else if (c.free.busy) add('free', 'neutral', 'It is driving', 'It works on its own goal.');
    else if (c.free.status === 'ok' && fresh === 'fresh') add('free', 'ok', 'It answers, and nobody else drives it', s == null || s < 3 ? 'Heard just now' : `Last heard ${age(s)} ago`);
    if (c.link.status === 'unknown') add('link', 'unknown', 'How it is connected is not known', '');
    if (c.battery.status === 'error') add('battery', 'error', 'The battery is low', `${Math.round(r.battery.pct)} % left. Charge it before it drives.`);
    else if (c.battery.status === 'ok') add('battery', 'ok', 'The battery is fine', `${Math.round(r.battery.pct)} %`);
    if (c.flags.status === 'error') add('flags', 'error', 'It reports a problem', c.flags.val.replaceAll('_', ' '));
    for (const rd of readers) if (rd.state === 'failed') add('camera', 'warn', 'The camera does not work', `${cameraName(rd)}: ${rd.reason || 'no reason given'}`);
  }
  if (c.alarms.status === 'error') add('alarms', 'error', c.alarms.alarm || 'It raised an alarm', c.alarms.val, { link: true });
  else if (c.alarms.status === 'ok') add('alarms', 'ok', 'No alarms', 'In the last minute');
  const can = ((r.capabilities || {}).guardrails || []).map((g) => LIMIT[g] || String(g).replaceAll('_', ' '));
  if (c.guardrails.status === 'warn') add('guardrails', 'warn', 'It has no limits', 'Nothing stops it by itself when a drive goes wrong.');
  else if (c.guardrails.status === 'ok') add('guardrails', 'ok', 'It has its limits', can.length ? `It can stop when ${orList(can)}` : `${r.guardrails.length} of its own`);
  const RANK = ['error', 'warn', 'neutral', 'unknown', 'ok'];
  rows.sort((a, b) => RANK.indexOf(a.status) - RANK.indexOf(b.status));
  const need = rows.filter((x) => x.status === 'error' || x.status === 'warn').length;
  const head = need === 1 ? 'One thing needs you.' : need ? `${need} things need you.` : starting ? 'It is starting.' : c.free.busy ? 'It is driving.' : rows.some((x) => x.status === 'unknown') ? 'Not everything is known.' : 'It is ready.';
  return { head, rows, of: list.length, live: alive && up && fresh === 'fresh' };
}

// What one part says now: a reading the robot sends, else what its sensor can do, else nothing. {text, bad}
export function partSays(r, part, seen) {
  if (part.sensor) {
    const broken = seen.rows.find((x) => x.id === 'camera'), decl = ((r.capabilities || {}).sensors || []).find((x) => x.id === part.sensor) || {};
    if (broken && ['depth_image', 'image', 'camera'].includes(decl.kind)) return { text: 'does not work', bad: true };
    const now = seen.live && r.status && r.status.sensors ? r.status.sensors[part.sensor] : null;
    if (now && 'range_m' in now) return { text: now.range_m == null ? 'nothing near' : now.range_m < 1 ? `${Math.round(now.range_m * 100)} cm away` : `${now.range_m.toFixed(1)} m away` };
    if (now && (now.label || now.value != null)) return { text: String(now.label ?? now.value) };
    return { text: typeof decl.range_m === 'number' ? `sees up to ${decl.range_m} m` : '' };
  }
  if (!seen.live) return { text: '' };
  if (part.drive) { const v = (r.status || {}).velocity; return { text: !v ? '' : Math.abs(v.vx || 0) < 0.005 && Math.abs(v.vyaw || 0) < 0.02 ? 'standing still' : Math.abs(v.vx || 0) < 0.005 ? 'turning' : `${Math.abs(v.vx).toFixed(2)} m/s` }; }
  return { text: 'running' };
}

const kindOf = (r, part, look) => { const d = ((r.capabilities || {}).sensors || []).find((x) => x.id === part.sensor); return part.drive ? 'motion' : part.sensor ? (look[(d || {}).kind || part.sensor] || [''])[0] : 'robot'; };

export function paint({ says: left, stage, r, seen, h, sync, glyph, look, where, badge, start, image, link }) {
  sync(left, h('h1', null, seen.head), h('p', { class: 'look-where' }, [r.label, where && where[0].toLowerCase() + where.slice(1)].filter(Boolean).join(', '), badge ? ' ' : null, badge),
    h('ul', { class: 'look-rows' }, seen.rows.map((x) => h('li', { 'data-says': x.id, 'data-status': x.status }, h('span', { class: 'ui-glyph', 'aria-hidden': 'true' }, glyph(x.status)),
      h('div', null, h('b', null, x.title), x.line ? h('span', null, x.line) : null, x.link && link ? link : null, x.start ? h('a', { class: 'btn primary', href: start }, 'Start it') : null)))));
  const parts = r.parts || [];
  sync(stage, image ? h('i', { class: 'look-back', 'aria-hidden': 'true', style: `border-image-source:url("${image}")` }) : null, h('div', { class: 'look-robot' }, image ? h('img', { src: image, alt: '' }) : h('span', { class: 'mc-letters', 'aria-hidden': 'true' }, r.label.slice(0, 2)),
    image ? parts.map((p) => { const s = partSays(r, p, seen);
      return h('div', { class: 'look-part' + (p.at[0] < 0.5 ? ' left' : '') + (s.bad ? ' bad' : ''), style: `left:${p.at[0] * 100}%;top:${p.at[1] * 100}%`, 'data-part': p.called, 'data-rl-kind': kindOf(r, p, look) },
        h('i', { 'aria-hidden': 'true' }), h('span', null, h('b', null, p.called), s.text ? h('span', null, s.text) : null)); }) : null));
}
