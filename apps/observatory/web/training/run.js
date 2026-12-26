// The training run page (RFC-0057 step 3, PRD-005 FR7): one imported run, its curves as the trainer's recipe exported them to JSON (the lab reads no tfevents),
// its state, the trainer, the late flag, the model's sha. What the trainer says about itself is shown under its own heading, labelled. It only shows what
// GET .../training/<id> answers. window.__trainingRun is the tests' handle: {ready, state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { API, $, STATE_STATUS, badge, el, json, mountPage, num, short, when } from './common.js';

const id = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
const S = { body: null, drawn: [], skipped: [], ready: false };
window.__trainingRun = { ready: false, state: () => ({ id, drawn: S.drawn, skipped: S.skipped }) };
mountPage([{ label: 'Training', href: '../../training' }, { label: short(id, 12) }], 'training');

const MAX_CURVES = 12;
const NS = 'http://www.w3.org/2000/svg';
const mono = (v) => el('span', 'cp-m', String(v));
const row = (dl, k, ...v) => { dl.append(el('dt', null, k)); const dd = el('dd'); dd.append(...v.map((x) => (typeof x === 'string' ? document.createTextNode(x) : x))); dl.append(dd); };

// a curve is [[x, y], ...] of finite numbers; anything else is passed through by the API and not drawn here
const points = (c) => (Array.isArray(c) && c.length > 0 && c.every((p) => Array.isArray(p) && p.length === 2 && p.every((v) => typeof v === 'number' && Number.isFinite(v))) ? c : null);

const MAX_POINTS = 2000;            // a curve of 200k points is thinned to about this many for drawing; its numbers (count, range, last) are of all of them

// every n-th point, and always the last
function thinned(pts) {
  if (pts.length <= MAX_POINTS) return pts;
  const step = Math.ceil(pts.length / MAX_POINTS), out = [];
  for (let i = 0; i < pts.length; i += step) out.push(pts[i]);
  if (out[out.length - 1] !== pts[pts.length - 1]) out.push(pts[pts.length - 1]);
  return out;
}

function drawCurve(name, all) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;       // no Math.min(...all): spreading 200k arguments overflows the stack
  for (const [x, y] of all) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  const pts = thinned(all);
  const W = 300, H = 100, sx = x1 > x0 ? W / (x1 - x0) : 0, sy = y1 > y0 ? H / (y1 - y0) : 0;
  const fig = el('figure', 'tr-curve'); fig.dataset.curve = name;
  const cap = el('figcaption'); cap.append(mono(name), mono(`last ${num(all[all.length - 1][1])}`)); fig.append(cap);
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', `${name}: ${all.length} points, from ${num(all[0][1])} to ${num(all[all.length - 1][1])}`);
  const axis = document.createElementNS(NS, 'line');
  axis.setAttribute('class', 'tr-axis'); axis.setAttribute('x1', 0); axis.setAttribute('x2', W); axis.setAttribute('y1', H); axis.setAttribute('y2', H);
  const line = document.createElementNS(NS, pts.length > 1 ? 'polyline' : 'circle');
  line.setAttribute('class', 'tr-line');
  const X = (x) => (sx ? (x - x0) * sx : W / 2), Y = (y) => (sy ? H - (y - y0) * sy : H / 2);
  if (pts.length > 1) line.setAttribute('points', pts.map(([x, y]) => `${X(x).toFixed(2)},${Y(y).toFixed(2)}`).join(' '));
  else { line.setAttribute('cx', X(pts[0][0])); line.setAttribute('cy', Y(pts[0][1])); line.setAttribute('r', 2); }
  svg.append(axis, line); fig.append(svg);
  fig.append(el('p', 'tr-range', `${all.length} points · x ${num(x0)} to ${num(x1)} · y ${num(y0)} to ${num(y1)}`));
  return fig;
}

function renderCurves(curves) {
  const names = Object.keys(curves);
  const host = $('curves'); host.replaceChildren();
  for (const name of names) {
    const pts = points(curves[name]);
    if (!pts) { S.skipped.push(name); continue; }
    if (S.drawn.length >= MAX_CURVES) { S.skipped.push(name); continue; }
    S.drawn.push(name);
    host.append(drawCurve(name, pts));
  }
  $('curvehint').textContent = names.length
    ? `${S.drawn.length} of ${names.length} curves drawn, as curves.json holds them${S.skipped.length ? `; not drawn: ${S.skipped.join(', ')}` : ''}.`
    : 'curves.json holds no curve.';
}

function render(d) {
  const r = d.result, rc = d.receipt;
  document.title = `${short(id, 12)} · Training · Observatory`;
  $('headline').textContent = `Training run ${short(id, 12)}: ${r.state.replaceAll('_', ' ')}${r.late ? ', late' : ''}`;
  $('sub').textContent = `Trained by ${r.trainer.name} (${r.trainer.kind}), imported ${when(rc.imported_at)}.`;
  const pills = $('pills'); pills.replaceChildren();
  const b = badge(STATE_STATUS[r.state] || 'unknown', r.state); b.id = 'stateBadge'; pills.append(b);
  if (r.late) { const l = badge('warn', 'late'); l.id = 'lateBadge'; pills.append(l); }
  if (d.model_stored === false) { const m = badge('error', 'model not stored'); m.id = 'modelBadge'; pills.append(m); }
  const dl = $('summary'); dl.replaceChildren();
  row(dl, 'Job', mono(id));
  row(dl, 'State', r.state.replaceAll('_', ' ') + (r.state === 'stopped_with_checkpoint' ? ' (a timed run that kept a checkpoint is not a failure)' : ''));
  row(dl, 'Late', r.late ? 'yes: the result arrived after its window' : 'no');
  row(dl, 'Trainer', mono(r.trainer.name), ` · ${r.trainer.kind}`);
  if (r.trainer.owner) row(dl, 'Owner (the trainer\'s entry says)', r.trainer.owner);
  row(dl, 'Robot', mono(rc.robot ?? '—'));
  row(dl, 'Layer', mono(rc.layer ?? '—'));
  row(dl, 'Model', mono(rc.model_sha256));
  if (d.model_note) row(dl, d.model_stored === false ? 'Model not stored' : 'Model stored?', d.model_note);
  if (r.checkpoint_sha256) row(dl, 'Checkpoint', mono(r.checkpoint_sha256), ' (stored, never opened)');
  row(dl, 'Bundle', mono(rc.bundle_sha256 ?? '—'));
  row(dl, 'Lock', mono(d.lock_sha256));
  row(dl, 'Imported', mono(rc.imported_at), ` by ${rc.caller ?? '—'}`);
  renderCurves(d.curves);
  const words = [['Metrics', d.trainer_metrics], ['Hardware it reported', d.reported_hardware]].filter(([, w]) => w);
  $('wordssec').hidden = !words.length;
  if (words.length) {
    $('wordslabel').textContent = words[0][1].label.charAt(0).toUpperCase() + words[0][1].label.slice(1) + '.';
    const w = $('words'); w.replaceChildren();
    for (const [k, v] of words) row(w, k, typeof v.value === 'string' ? v.value : mono(JSON.stringify(v.value)));
  }
  $('recipe').textContent = JSON.stringify(d.recipe, null, 2);
  $('body').hidden = false;
  mountProvenance($('prov'), {
    real: 'the receipt, result.json and curves.json of this import, read only',
    notShown: 'the model, the checkpoint (a pickle, never opened), the log, and the trainer\'s raw curves (TensorBoard\'s)',
  });
}

async function main() {
  const r = await json(`${API}training/${encodeURIComponent(id)}`);
  if (r.status !== 200 || !r.body || r.body.error) {
    const why = r.body?.error || `The training run could not be read (${r.status}).`;
    $('headline').textContent = r.status === 404 ? 'No such training run' : r.status === 409 ? 'This training folder is damaged' : 'The training run could not be shown';
    $('sub').textContent = r.body?.code ? `${r.body.code}: ${why}` : why;
    $('sub').dataset.error = String(r.status);
    mountProvenance($('prov'), { notShown: `the training run: ${why}` });
  } else {
    S.body = r.body;
    render(r.body);
  }
  $('cp').setAttribute('aria-busy', 'false');
  S.ready = window.__trainingRun.ready = true;
}
main().catch((e) => {
  $('headline').textContent = 'The training run could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__trainingRun.ready = true;
});
