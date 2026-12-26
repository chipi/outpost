// The training runs page (RFC-0057 step 3): what `outpost-runner model import --bundle` stored under the data folder's training folder, newest import first.
// It only shows what GET .../training answers. window.__training is the tests' handle: {ready, state()}.
import { mountProvenance } from '../../lib/provenance.js';
import { API, $, STATE_STATUS, badge, el, json, mountPage, short, when } from './common.js';

const S = { rows: [], ready: false };
window.__training = { ready: false, state: () => ({ rows: S.rows.map((r) => r.job_id) }) };
mountPage([{ label: 'Training' }], 'training');

const mono = (v, cls) => el('span', cls ? `cp-m ${cls}` : 'cp-m', String(v));
const th = (t, cls) => el('th', cls, t);
const td = (cls, ...kids) => { const c = el('td', cls); c.append(...kids); return c; };
const href = (id) => `../../training/${encodeURIComponent(id)}`;

function link(id) {
  const a = el('a', 'tr-link cp-m', short(id, 12)); a.href = href(id); a.title = id;
  return a;
}

function renderList() {
  const t = $('list'); t.replaceChildren();
  const head = el('tr');
  head.append(th('Job'), th('State'), th('Trainer'), th('Robot'), th('Layer'), th('Imported'), th('Model'));
  const h = el('thead'); h.append(head); t.append(h);
  const body = el('tbody'); t.append(body);
  for (const r of S.rows) {
    const tr = el('tr'); tr.dataset.id = r.job_id;
    if (r.damaged) {
      tr.className = 'tr-damaged'; tr.dataset.damaged = 'true';
      const c = el('td'); c.colSpan = 6; c.append(badge('error', 'damaged'), document.createTextNode(` ${r.code}: ${r.why}`));
      tr.append(td(null, link(r.job_id)), c);
    } else {
      const state = el('td'); state.append(badge(STATE_STATUS[r.state] || 'unknown', r.state));
      if (r.late) { const l = badge('warn', 'late'); l.classList.add('tr-flag'); l.dataset.flag = 'late'; state.append(l); }
      if (r.model_stored === false) { const m = badge('error', 'model not stored'); m.classList.add('tr-flag'); m.dataset.flag = 'model-not-stored'; m.title = 'The model is not stored yet: the import is still running or it stopped; running it again finishes it.'; state.append(m); }
      const who = el('td'); who.append(mono(r.trainer.name), el('span', 'cp-why', r.trainer.kind + (r.owner ? ` · ${r.owner}` : '')));
      tr.append(td(null, link(r.job_id)), state, who, td(null, mono(r.robot ?? '—')), td(null, mono(r.layer ?? '—')), td(null, mono(when(r.imported_at))), td(null, mono(short(r.model_sha256, 12))));
    }
    body.append(tr);
  }
}

async function main() {
  const r = await json(`${API}training`);
  if (r.status !== 200 || !r.body) {
    const why = r.body?.error || `The training runs could not be read (${r.status}).`;
    $('headline').textContent = 'No training runs to show';
    $('sub').textContent = why;
    mountProvenance($('prov'), { notShown: `the training runs: ${why}` });
    $('cp').setAttribute('aria-busy', 'false');
    S.ready = window.__training.ready = true;
    return;
  }
  S.rows = r.body.training;
  const n = S.rows.length, bad = S.rows.filter((x) => x.damaged).length;
  $('headline').textContent = n ? `${n} ${n === 1 ? 'training run' : 'training runs'} imported` : 'No training runs imported';
  $('sub').textContent = n ? 'A training run is what a trainer brought back, held to the lab\'s checks at import. Its state and metrics are the trainer\'s to report; the lab shows them as it stored them.'
    : 'Import one with `outpost-runner model import --bundle DIR --confirm`; it lands under the data folder\'s training folder.';
  $('pills').replaceChildren(el('span', 'cp-pill', `${n} runs`));
  renderList();
  mountProvenance($('prov'), {
    real: `${n - bad} receipts and results under the data folder's training folder, read only`,
    notShown: `the models, the checkpoints and the logs${bad ? `; ${bad} damaged ${bad === 1 ? 'folder' : 'folders'}, listed with why` : ''}`,
  });
  $('cp').setAttribute('aria-busy', 'false');
  S.ready = window.__training.ready = true;
}
main().catch((e) => {
  $('headline').textContent = 'The training runs could not be shown';
  $('sub').textContent = String(e.message || e);
  S.ready = window.__training.ready = true;
});
