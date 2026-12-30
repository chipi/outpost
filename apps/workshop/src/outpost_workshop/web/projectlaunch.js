// Launching a training from an attempt (RFC-0059 section 6, P3a). The Workshop checks the job with the lab's rules; this page records it with Mission Control, tells the project which request it
// became, and opens Mission Control's own approval screen. A state here is Mission Control's, asked for when the page opens or comes back into view, and never kept. Nothing on this page
// approves, and it never asks for an approver token. The apps are one origin behind the Observatory; a Workshop opened on its own address has no Mission Control beside it and says so.
import { api, badge, click, h } from './common.js';
import { hrefOf } from '../lib/brand.js';
import { area, day, field, pick, send, short, text, val } from './projectkit.js';

const CONTROL = hrefOf('control').split('/').at(-2) === 'control' ? hrefOf('control') : null;
export const approvalHref = (id) => `${CONTROL}#training/${id}`;
export const promoteHref = (pid, attempt) => (CONTROL ? `${CONTROL}#model/${pid}/${attempt}` : null);      // Mission Control's own screen puts a winner on a robot; nothing here does

// what Mission Control says of a request, and what is next, in a person's words
const STATE = {
  requested: ['info', 'Waiting for your go'], window_given: ['ok', 'Approved'], up: ['live', 'Machine is up'], running: ['live', 'Running'], done: ['ok', 'Finished'],
  stopped_with_checkpoint: ['neutral', 'Stopped on time'], interrupted: ['warn', 'Interrupted'], failed: ['error', 'Failed'], cancelled: ['neutral', 'Cancelled'], expired: ['neutral', 'Time passed'],
};
const ENDED_WITH_RESULT = ['done', 'stopped_with_checkpoint', 'interrupted', 'failed'];

export async function control(method, path, body) {
  let token = null;
  try { token = localStorage.getItem('mc-token'); } catch (e) { /* storage may be off */ }      // Mission Control's ordinary token, for its own API only; an approver token is never stored
  const r = await fetch(`${CONTROL}api/v1/${path}`, { method, headers: { 'x-client': 'operator', ...(body ? { 'content-type': 'application/json' } : {}), ...(token ? { authorization: 'Bearer ' + token } : {}) }, body: body ? JSON.stringify(body) : undefined });
  let out = null;
  try { out = await r.json(); } catch (e) { /* not JSON: said below */ }
  if (r.status === 401) throw new Error('Mission Control asks for its access token. Open Mission Control, enter the token at the top, then come back.');
  if (!r.ok || !out) throw new Error(out?.error?.message ?? `Mission Control answered ${r.status}`);
  return out;
}

// a thing's picture, straight from Mission Control: an <img> sends no header, so its ordinary token goes in the address, as Mission Control's own page does it
export function thingPicture(site, object, sha) {
  let token = null;
  try { token = localStorage.getItem('mc-token'); } catch (e) { /* storage may be off */ }
  return `${CONTROL}api/v1/sites/${encodeURIComponent(site)}/objects/${encodeURIComponent(object)}/picture?v=${sha.slice(0, 12)}${token ? `&token=${encodeURIComponent(token)}` : ''}`;
}
export const controlHere = () => CONTROL !== null;

// request id -> Mission Control's request; `why` is said when it could not be asked
export const asked = { requests: new Map(), why: CONTROL ? null : 'Open the Workshop through the Observatory to launch: on its own address it cannot reach Mission Control.', at: 0 };
export async function askControl() {
  if (!CONTROL) return;
  try {
    asked.requests = new Map((await control('GET', 'training-requests')).requests.map((r) => [r.id, r]));
    asked.why = null;
  } catch (e) { asked.requests = new Map(); asked.why = `Mission Control did not answer: ${e.message}`; }
  asked.at = Date.now();
}
const answered = async () => { for (let i = 0; i < 40 && CONTROL && !asked.at; i += 1) await new Promise((go) => setTimeout(go, 100)); };      // the form starts from the jobs Mission Control has

const say = (cls, words) => h('p', { class: cls, role: cls === 'error' ? 'alert' : null }, words);
const cmd = (words) => h('code', { class: 'mono cmd' }, words);

function saveJob(r) {
  const href = URL.createObjectURL(new Blob([JSON.stringify(r.job, null, 2) + '\n'], { type: 'application/json' }));
  h('a', { href, download: 'job.json' }).click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
const saveButton = (r) => (r.job ? click(h('button', { class: 'ui-btn', type: 'button', 'data-save-job': r.id }, 'Save job.json'), () => saveJob(r)) : null);

// the one thing to do next, from Mission Control's state; a request made with other hands may be ahead of this page
function nextStep(x, r) {
  if (!r) return null;
  if (r.kind === 'manual') {
    if (ENDED_WITH_RESULT.includes(r.state)) return importStep(r, h('p', null, 'Ask for the result folder, then bring it in:'), [cmd('outpost-runner model import --bundle FOLDER --confirm')]);
    if (!r.next.length) return null;
    return h('div', { class: 'pl-next' }, h('p', null, `Give the owner of ${r.trainer} this file. Nothing starts from here, and nothing here can stop it.`), saveButton(r),
      h('p', { class: 'why' }, 'When something happens there, enter it in Mission Control.'));
  }
  if (r.state === 'requested') return null;      // the button says it
  if (r.state === 'window_given') {
    return h('div', { class: 'pl-next' }, h('p', null, 'You approved it. Start it on the machine, with the approval you copied:'), saveButton(r),
      cmd('outpost-learn job make --spec job.json --out job'), cmd('outpost-train submit job'), h('p', { class: 'why' }, 'Then enter in Mission Control what happened: it does not watch the machine yet.'));
  }
  if (ENDED_WITH_RESULT.includes(r.state)) return importStep(r, h('p', null, 'Approve bringing it back, then fetch it. The command prints the one that imports it:'), [cmd(`outpost-train fetch ${r.job_id}`)]);
  return null;
}
function importStep(r, words, commands) {
  if (r.import) return h('p', { class: 'pl-next' }, 'The result is in. ', h('a', { href: `${hrefOf('observatory')}training/${encodeURIComponent(r.job_id)}` }, 'See the training'));
  return h('div', { class: 'pl-next' }, words, commands);
}

function launched(x) {
  const r = asked.requests.get(x.request_id), match = r && r.job_id === x.job_id;
  const [status, word] = match ? (r.kind === 'manual' && r.state === 'requested' ? ['info', 'Asked for'] : STATE[r.state] ?? ['unknown', r.state]) : ['unknown', asked.at || asked.why ? 'State not known' : 'Asking...'];
  const why = match ? null : asked.why ?? (asked.at ? (r ? 'Mission Control\'s request with this number is another job.' : 'Mission Control has no request with this number.') : null);
  const go = match && r.state === 'requested' && r.kind !== 'manual';
  return h('div', { class: 'pl-run', 'data-launch': x.request_id, 'data-state': match ? r.state : 'unknown' },
    h('div', { class: 'pl-line' }, badge(status, word), h('b', null, `on ${x.trainer}`), h('span', { class: 'muted' }, `${day(x.at)}, request ${x.request_id}`),
      CONTROL ? h('a', { class: 'ui-btn' + (go ? ' ui-btn--primary' : ''), href: approvalHref(x.request_id), 'data-open-approval': x.request_id }, go ? 'Review and approve' : 'Open in Mission Control') : null),
    why ? say('why', why) : match ? nextStep(x, r) : null);
}

// ---- the form: where the job comes from, the few things that change, and the rest behind a fold ----
const lines = (s) => s.split('\n').map((x) => x.trim()).filter(Boolean);
function jobForm(P, a, done) {
  const id = `${a.id}-job`;
  const from = [];      // [value, words, job]
  for (const x of P.attempts) for (const l of x.launches) { const r = asked.requests.get(l.request_id); if (r?.job && r.job_id === l.job_id) from.push([`${x.id}:${l.request_id}`, `${x.label}, request ${l.request_id}`, r.job]); }
  from.reverse();
  const own = [a.parent, a.id].filter(Boolean);
  const parentJob = () => from.find(([v]) => a.parent && v.startsWith(a.parent + ':'))?.[2] ?? null;
  const first = from.find(([v]) => own.some((o) => v.startsWith(o + ':'))) ?? from[0];
  const start = pick(`${id}-from`, [...from.map(([v, t]) => [v, `The job of ${t}`]), ['file', 'A job file']], {});
  const file = h('input', { type: 'file', id: `${id}-file`, class: 'ui-input', accept: '.json,application/json' });
  const machine = pick(`${id}-machine`, [['', 'loading...']]), commit = area(`${id}-commit`, { rows: '1', placeholder: '40 characters', class: 'ui-input mono pl-commit', spellcheck: 'false' });
  const seed = text(`${id}-seed`, { inputmode: 'numeric' }), longest = text(`${id}-longest`, { placeholder: 'such as 30m or 2h' }), args = area(`${id}-args`, { rows: '4', class: 'ui-input mono', spellcheck: 'false' });
  const all = area(`${id}-all`, { rows: '14', class: 'ui-input mono', spellcheck: 'false' });
  const out = h('div', { id: `${id}-out`, 'aria-live': 'polite' }), few = h('div', { class: 'pl-few' });
  const checkButton = h('button', { class: 'ui-btn ui-btn--primary', type: 'submit', id: `${id}-check` }, 'Check it');
  const stale = () => { out.replaceChildren(); checkButton.classList.add('ui-btn--primary'); };

  const fill = (doc) => {      // the few fields and the whole text are two views of one job; the text is what is checked
    all.value = JSON.stringify(doc, null, 2);
    show(doc);
  };
  const show = (doc) => {
    if (doc.trainer && ![...machine.options].some((o) => o.value === doc.trainer)) machine.append(h('option', { value: doc.trainer }, `${doc.trainer} (not known here)`));
    machine.value = doc.trainer ?? '';
    commit.value = doc.recipe?.commit ?? '';
    seed.value = String(doc.seed ?? '');
    longest.value = doc.max_runtime ?? '';
    args.value = (doc.recipe?.args?.extra ?? []).join('\n');
    few.hidden = false;
    stale();
  };
  const read = () => { let d; try { d = JSON.parse(all.value); } catch (e) { throw new Error('This is not a job file: it is not JSON.'); } if (!d || typeof d !== 'object' || Array.isArray(d)) throw new Error('This is not a job file.'); return d; };
  const edit = (put) => () => { try { const d = read(); put(d); all.value = JSON.stringify(d, null, 2); stale(); } catch (e) { out.replaceChildren(say('error', e.message)); } };
  machine.addEventListener('change', edit((d) => { d.trainer = machine.value; }));
  commit.addEventListener('input', edit((d) => { d.recipe = { ...d.recipe, commit: val(commit) }; }));
  seed.addEventListener('input', edit((d) => { d.seed = /^-?\d+$/.test(val(seed)) ? Number(val(seed)) : val(seed); }));
  longest.addEventListener('input', edit((d) => { d.max_runtime = val(longest); }));
  args.addEventListener('input', edit((d) => { d.recipe = { ...d.recipe, args: { template: {}, ...d.recipe?.args, extra: lines(args.value) } }; }));
  all.addEventListener('input', () => { try { show(read()); } catch (e) { stale(); } });
  file.addEventListener('change', async () => { try { all.value = await file.files[0].text(); fill(read()); } catch (e) { out.replaceChildren(say('error', e.message)); } });
  const fileField = field('Job file', file, 'The job.json that outpost-learn job make wrote, or the spec you gave it.');
  const choose = () => {
    const picked = from.find(([v]) => v === start.value);
    fileField.hidden = !!picked;
    few.hidden = !picked;
    if (!picked) { all.value = ''; stale(); return; }
    const doc = structuredClone(picked[2]);
    if (picked[0].startsWith(a.id + ':')) doc.attempt = Math.max(...from.filter(([v]) => v.startsWith(a.id + ':')).map(([, , j]) => j.attempt)) + 1;      // the same job again is another try, or it would be the request it already is
    fill(doc);
  };
  start.addEventListener('change', choose);

  const f = h('form', { class: 'pl-form', id, novalidate: true }, from.length ? field('Start from', start) : null, fileField, few);
  few.append(h('div', { class: 'pl-grid' }, field('Machine', machine), field('Longest run', longest), field('Seed', seed)), field('Version of the code', commit), field('Settings', args, 'One a line.'),
    h('details', { class: 'pdetails' }, h('summary', null, 'The whole job'), field('job.json', all)), h('div', { class: 'pactions' }, checkButton));
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    checkButton.disabled = true;
    try {
      const job = read(), parent = parentJob();
      const got = await send(`projects/${P.id}/launch/check`, { attempt: a.id, job, ...(parent ? { parent_job: parent } : {}) });
      out.replaceChildren(checked(P, a, got, parent, done));
      out.scrollIntoView({ block: 'nearest' });
      checkButton.classList.remove('ui-btn--primary');      // one main button at a time: it is Launch now
      out.querySelector('h4').focus({ preventScroll: true });
    } catch (err) { out.replaceChildren(say('error', err.message.replace(/^(job_refused|already_launched): /, ''))); }
    checkButton.disabled = false;
  });
  api('trainers').then(({ trainers }) => {
    const now = machine.value;
    machine.replaceChildren(h('option', { value: '' }, trainers.length ? 'choose one' : 'none is set up on this machine'), ...trainers.map((t) => h('option', { value: t.name }, `${t.name}, ${t.memory_gb} GB${t.accelerator === 'none' ? '' : ', GPU'}`)));
    if (now && !trainers.some((t) => t.name === now)) machine.append(h('option', { value: now }, `${now} (not known here)`));
    machine.value = now;
  }).catch((err) => { machine.replaceChildren(h('option', { value: '' }, 'not known')); out.replaceChildren(say('error', err.message)); });
  if (from.length) { start.value = first[0]; }
  choose();
  return h('div', { class: 'pl-set' }, f, out);
}

// what was checked, before anything is recorded: what differs from the parent, what the press does, what nobody could check
function checked(P, a, got, parent, done) {
  const manual = got.trainer.kind === 'manual', words = h('p', { class: 'why', role: 'status', id: `${a.id}-launch-say` });
  const go = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: `${a.id}-launch` }, manual ? 'Record request' : 'Launch');
  const learns = (got.differences ?? []).filter((d) => d.learns), others = (got.differences ?? []).filter((d) => !d.learns);
  const row = (d) => h('li', { 'data-part': d.part }, h('b', null, d.word), h('span', { class: 'mono pl-was' }, d.was ?? 'none'), h('span', { class: 'mono' }, d.now ?? 'none'));
  const name = P.attempts.find((x) => x.id === a.parent)?.label;
  click(go, async () => {
    go.disabled = true;
    words.className = 'why';
    words.textContent = 'Recording it with Mission Control...';
    try {
      const { request, created } = await control('POST', 'training-requests', { job: got.job, note: got.note });
      if (!created && request.note !== got.note) throw new Error(`Mission Control already has this exact job, as request ${request.id}, and not for this attempt and goal. Raise the job's "attempt" number to ask for it again.`);
      const p = await send(`projects/${P.id}/launch`, { attempt: a.id, job: got.job, ...(parent ? { parent_job: parent } : {}), request_id: request.id, goal_sha256: got.goal_sha256, confirm: true });
      asked.requests.set(request.id, request);
      if (manual) done(p); else location.assign(approvalHref(request.id));
    } catch (err) {
      words.className = 'error';
      words.textContent = err.message;
      go.disabled = false;
    }
  });
  if (!CONTROL) go.disabled = true;
  return h('section', { class: 'pl-check', 'data-changes': got.changes ?? 'none' }, h('h4', { tabindex: '-1' }, 'Ready'),
    got.differences == null ? h('p', { class: 'why' }, a.parent ? `The job of ${name} is not known here, so what changed cannot be listed.` : 'Its parent is what is used today, which has no job to compare with.')
      : learns.length ? [h('p', null, learns.length === 1 ? `One change from ${name}:` : [badge('warn', `${learns.length} changes`), ` from ${name}. If it does better, you will not know which one did it.`]), h('ul', { class: 'pl-diff' }, learns.map(row))]
        : h('p', null, badge('info', 'no change'), ` The same training as ${name}.`),
    others.length ? h('details', { class: 'pdetails' }, h('summary', null, 'Where and how it runs also differs'), h('ul', { class: 'pl-diff' }, others.map(row))) : null,
    got.locks_goal ? h('p', null, badge('info', 'locks the goal'), ' This is the first launch, so the goal is fixed from now on. Later changes are dated and shown.') : null,
    h('p', { class: 'why' }, manual ? `${got.trainer.name} is run by its owner: this records the request and gives you the file to hand over.` : 'Next: Mission Control shows the job, and you approve it there. Nothing starts before that.'),
    h('div', { class: 'pactions' }, go, CONTROL ? words : say('why', asked.why)),
    h('details', { class: 'pdetails' }, h('summary', null, 'Details'), got.unchecked.length ? [h('p', null, 'Not checked here:'), h('ul', { class: 'plist' }, got.unchecked.map((x) => h('li', null, x)))] : null, h('p', { class: 'mono' }, `job ${got.job_id}`)));
}

const opened = new Set();
export function launchView(P, a, can, done) {
  const may = can && a.outcome.state === 'planned';
  if (!a.launches.length && !may) return null;
  const again = a.launches.length > 0, key = `${P.id}/${a.id}`;
  const slot = h('div');
  const open = () => { opened.add(key); slot.replaceChildren(jobForm(P, a, (p) => { opened.delete(key); done(p); })); button.hidden = true; };
  const button = click(h('button', { class: 'ui-btn' + (again ? '' : ' ui-btn--primary'), type: 'button', id: `${a.id}-train` }, again ? 'Train again' : 'Train it'), async () => { button.disabled = true; if (P.attempts.some((x) => x.launches.length)) await answered(); button.disabled = false; open(); slot.querySelector('select, input')?.focus(); });
  if (may && opened.has(key)) open();
  return h('div', { class: 'pl', 'data-training': a.id }, a.launches.map(launched).reverse(), may ? [button, slot] : null);
}
