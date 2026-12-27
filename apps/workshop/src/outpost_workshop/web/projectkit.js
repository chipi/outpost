// What the two project pages share (RFC-0059, P1): the write (a POST that says who it is from, X-Client), the form pieces and the words for the API's states. Every string a
// person typed reaches the page through h(), which makes text nodes: never as markup.
import { badge, h, onLoopback, readerToken } from './common.js';

// the page's own word for who it is: a record, not a proof (RFC-0059 section 5)
export const CLIENT = 'operator';

export async function send(path, body) {
  const token = onLoopback() ? '' : readerToken();
  const r = await fetch('api/v1/' + path, { method: 'POST', headers: { 'content-type': 'application/json', 'x-client': CLIENT, ...(token ? { 'x-workshop-token': token } : {}) }, body: JSON.stringify(body) });
  const out = await r.json();
  if (!r.ok) throw new Error(`${out.error.code}: ${out.error.message}`);
  return out;
}

export const day = (t) => (t ? t.slice(0, 10) : '');
export const short = (sha) => (sha ? sha.slice(0, 12) : '');

let n = 0;
// a labelled control: the label is a real <label for>, the hint is read with the control
export function field(label, control, hint) {
  const id = control.id || (control.id = `pf-${++n}`);
  const hid = hint ? `${id}-hint` : null;
  if (hid) control.setAttribute('aria-describedby', hid);
  return h('div', { class: 'pfield' }, h('label', { for: id }, label), control, hint ? h('span', { class: 'why', id: hid }, hint) : null);
}
export const text = (id, extra = {}) => h('input', { class: 'ui-input', type: 'text', id, autocomplete: 'off', ...extra });
export const area = (id, extra = {}) => h('textarea', { class: 'ui-input', id, rows: '3', ...extra });
export const pick = (id, options, extra = {}) => h('select', { class: 'ui-input', id, ...extra }, options.map(([v, t]) => h('option', { value: v }, t)));
export const num = (id, value, low, high, extra = {}) => h('input', { class: 'ui-input', type: 'number', id, min: String(low), max: String(high), step: '1', inputmode: 'numeric', value: String(value), ...extra });
export const val = (el) => el.value.trim();
export const orNull = (v) => (v === '' ? null : v);

// A form folded under a summary. `build()` makes the controls; `run(controls)` returns [path, body] or throws; `done(project)` redraws.
// `confirm` adds the tick that lock, amend and conclude need: the button stays off until it is ticked and the body then carries confirm: true.
export function form({ id, summary, intro, fields, button, confirm, run, done }) {
  const say = h('p', { class: 'why', role: 'status', id: `${id}-say` });
  const submit = h('button', { class: 'ui-btn ui-btn--primary', type: 'submit', id: `${id}-go` }, button);
  const tick = confirm ? h('input', { type: 'checkbox', id: `${id}-confirm` }) : null;
  if (confirm) submit.disabled = true;
  tick?.addEventListener('change', () => { submit.disabled = !tick.checked; });
  const f = h('form', { class: 'pform', id, novalidate: true }, intro ? h('p', { class: 'why' }, intro) : null, fields,
    confirm ? h('label', { class: 'check', for: `${id}-confirm` }, tick, ' ', confirm) : null, h('div', { class: 'pactions' }, submit, say));
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    submit.disabled = true;
    say.className = 'why';
    say.textContent = 'Saving...';
    try {
      const [path, body] = run();
      if (confirm) body.confirm = true;
      done(await send(path, body));
    } catch (err) {
      say.className = 'error';
      say.textContent = err.message;
      submit.disabled = !!confirm && !tick.checked;
    }
  });
  return h('details', { class: 'pdetails', 'data-form': id }, h('summary', null, summary), f);
}

const OUTCOME = { planned: ['neutral', 'planned'], done: ['ok', 'done'], failed: ['error', 'failed'], stopped: ['warn', 'stopped'] };
export const outcomeBadge = (o) => badge(...(OUTCOME[o.state] || ['neutral', o.state]));
export const CONCLUSION = { winner: ['ok', 'Winner'], none_good_enough: ['warn', 'None good enough'], stopped: ['neutral', 'Stopped'] };
export const concluded = (c) => badge(...(CONCLUSION[c] || ['neutral', c]));

// a reference is a type and its own id: shown as text, never fetched or copied. An `external` one is marked as outside the lab.
export function refView(r, types) {
  if (r.type === 'external') {
    return h('li', { class: 'ref', 'data-ref': 'external' }, badge('neutral', 'outside the lab'), ' ', r.label, ' ', h('span', { class: 'mono' }, `${r.repository} @ ${r.commit}`), ' ', h('span', { class: 'muted' }, 'record ', h('span', { class: 'mono' }, r.record_id)));
  }
  return h('li', { class: 'ref', 'data-ref': r.type }, h('span', { class: 'muted' }, (types && types[r.type]) || r.type, ' '), h('span', { class: 'mono' }, r.type === 'model' ? short(r.id) : r.id), r.type === 'model' ? h('span', { class: 'muted', title: r.id }, ' (sha256)') : null);
}

// the reference's own fields, one form piece for every place that takes one
export function refFields(prefix, types) {
  const type = pick(`${prefix}-type`, Object.entries(types));
  const id = text(`${prefix}-id`, { placeholder: 'its id, or the model\'s sha256' });
  const label = text(`${prefix}-label`), repo = text(`${prefix}-repo`, { placeholder: 'owner/name' }), commit = text(`${prefix}-commit`, { placeholder: '7 to 40 hex digits' }), record = text(`${prefix}-record`);
  const ext = h('div', { class: 'pgroup', hidden: true }, field('Label', label), field('Repository', repo), field('Commit', commit), field('Record id', record));
  const idField = field('Id', id);
  const sync = () => { ext.hidden = type.value !== 'external'; idField.hidden = type.value === 'external'; };
  type.addEventListener('change', sync);
  sync();
  return {
    nodes: [field('Type', type), idField, ext],
    read: () => (type.value === 'external' ? { type: 'external', label: val(label), repository: val(repo), commit: val(commit), record_id: val(record) } : { type: type.value, id: val(id) }),
  };
}
