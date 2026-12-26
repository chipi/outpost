// "Label" (RFC-0056, W1c): the third tab of the "Ask a model" drawer. askmodel.js loads this file, and only when the unit's `model_tools.tools` lists `label` (a Workshop with no gateway settings,
// or no writable data folder, has neither the tab nor this script in any page). The tab works on the frame the drawer holds: the model's boxes from the last Compare answer arrive as proposals, a person
// accepts, rejects, moves, resizes or draws boxes, names their classes, ticks "No people in this frame", and saves the frame into a dataset's draft; a draft is frozen into a numbered revision and
// exported as COCO or YOLO. The server decides everything that is kept (the entry, the provenance, the revision's sha256, what an export drops); this page keeps the person's decisions until they
// press Save and writes down what it is told. The only arithmetic here is placing a box as a share of the picture's own size, and turning a pointer's place into the picture's pixels.
import { api, badge, h, post, put } from './common.js';

const STORE = 'rl.workshop.labelDataset';
const MIN_PX = 4;                         // the smallest box a drag leaves, in the picture's pixels
const DRAG_PX = 3;                        // a press that moves less than this on empty picture draws nothing: it only deselects
const px1 = (n) => Math.round(n * 10) / 10;   // a corner is kept to a tenth of a pixel
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const pct = (v, whole) => `${(100 * v / whole).toFixed(3)}%`;
const plain = (e) => String(e && e.message ? e.message : e).replace(/^[a-z_]+: /, '');
const place = (b, W, H) => `left:${pct(b.x0, W)};top:${pct(b.y0, H)};width:${pct(b.x1 - b.x0, W)};height:${pct(b.y1 - b.y0, H)}`;
const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
const WORD = { proposed: ['info', 'proposed'], accepted: ['ok', 'accepted'], rejected: ['neutral', 'rejected'] };

export function labelTab({ S, unit, enc, onTick, onHold }) {
  let stored = '';
  try { stored = localStorage.getItem(STORE) || ''; } catch (e) { /* storage may be off */ }
  const L = { boxes: [], n: 0, sel: null, seen: new Set(), dataset: stored, last: '', frameId: null, listing: null, busy: false, msg: null, drag: null, dev: true };

  const el = h('section', { id: 'lab', class: 'lab', 'aria-label': 'Label', hidden: true });
  const stageBox = h('div', { id: 'lab-frame' });
  const rowsBox = h('div', { id: 'lab-rows' });
  const classes = h('datalist', { id: 'lab-classes' });
  const names = h('datalist', { id: 'lab-names' });
  const dataset = h('input', { class: 'ui-input', id: 'lab-dataset', type: 'text', list: 'lab-names', autocomplete: 'off', placeholder: 'desk-blocks', value: stored, 'aria-label': 'Dataset' });
  const tick = h('input', { type: 'checkbox', id: 'lab-people' });
  const confirm = h('div', { class: 'ask-confirm', id: 'lab-confirm' }, h('label', null, tick, 'No people in this frame'),
    h('p', null, 'A saved frame is a picture of a real room and stays on this machine, in its data folder, where a detector may later be trained on it. A frame with a person in it must not be saved. There is no automatic check; you are the check.'));
  const save = h('button', { class: 'ui-btn ui-btn--primary', type: 'button', id: 'lab-save' }, 'Save this frame');
  const why = h('span', { class: 'ask-why', id: 'lab-why', role: 'status' });
  const msg = h('div', { id: 'lab-msg', class: 'lab-msg', role: 'status', 'aria-live': 'polite' });
  const draft = h('div', { id: 'lab-draft', class: 'lab-draft' });
  const freeze = h('button', { class: 'ui-btn', type: 'button', id: 'lab-freeze' }, 'Freeze the draft');
  const revs = h('div', { id: 'lab-revs' });
  put(el, stageBox, rowsBox, classes, names,
    h('div', { class: 'ask-field' }, h('label', { for: 'lab-dataset' }, 'Dataset'), dataset,
      h('span', { class: 'ask-line' }, 'A name for a set of labelled frames: lower-case letters, digits, dots, hyphens and underscores. Saved under datasets/ in this machine’s data folder; a new name makes a new dataset.')),
    confirm, h('div', { class: 'ask-row' }, save, why), msg, h('h3', { class: 'ask-sub-h' }, 'The draft'), draft, h('div', { class: 'ask-row' }, freeze), revs);

  const W = () => S.held.frame.width, H = () => S.held.frame.height;
  const sel = () => L.boxes.find((b) => b.id === L.sel) || null;
  const accepted = () => L.boxes.filter((b) => b.state === 'accepted');
  const current = () => (L.listing || []).find((d) => d.name === dataset.value.trim()) || null;

  // ---- the proposals: the boxes of the last Compare answer, once for each request ----
  function proposals() {
    const r = S.res;
    if (!S.held || !r || r.status !== 'answer' || r.segment !== 'vision.detect' || L.seen.has(r.call.request_sha256)) return;
    L.seen.add(r.call.request_sha256);
    for (const it of r.items) {
      if (!it.box) continue;
      const box = { x0: it.box.x0, y0: it.box.y0, x1: it.box.x1, y1: it.box.y1 };
      L.boxes.push({ id: ++L.n, class: it.label, ...box, orig: { ...box }, proposer: `model:${r.model}`, call: { request_sha256: r.call.request_sha256, started_at_ns: r.call.started_at_ns }, state: 'proposed', edited: false });
    }
  }
  function reset() { L.boxes = []; L.sel = null; L.seen = new Set(); L.msg = null; L.frameId = null; }

  // ---- the picture and its boxes: one stage for a held frame, its boxes redrawn, the picture itself kept ----
  function stage() {
    const { frame, camera } = S.held;
    L.img = h('img', { src: S.image, alt: `The held colour frame of ${unit.label}, to label`, width: frame.width, height: frame.height, draggable: 'false' });
    const dev = h('div', { class: 'ask-layer', id: 'lab-layer-dev', hidden: !L.dev }, (camera.boxes || []).map((c) => h('div', { class: 'ask-det', style: place(c.box, frame.width, frame.height) }, h('span', null, c.label))));
    L.layer = h('div', { class: 'lab-layer', id: 'lab-layer' });
    L.layer.addEventListener('pointerdown', down);
    L.layer.addEventListener('pointermove', move);
    L.layer.addEventListener('pointerup', up);
    L.layer.addEventListener('pointercancel', up);
    L.layer.addEventListener('keydown', key);
    L.layer.addEventListener('focusin', (e) => { const q = e.target.closest('.lab-box'); if (q && Number(q.dataset.id) !== L.sel) { L.sel = Number(q.dataset.id); markSelected(); drawRows(); } });
    const devBox = h('input', { type: 'checkbox', id: 'lab-t-dev', ...(L.dev ? { checked: true } : {}) });
    devBox.addEventListener('change', () => { L.dev = devBox.checked; dev.hidden = !L.dev; });
    L.stage = h('div', { class: 'ask-stage lab-stage', id: 'lab-stage', role: 'group', 'aria-label': 'The held frame: drag on it to draw a box, drag a box to move it, drag its handles to resize it', style: `aspect-ratio:${frame.width} / ${frame.height}` }, L.img, dev, L.layer);
    L.frameId = frame.id;
    put(stageBox, h('figure', null, L.stage,
      h('div', { class: 'ask-legend' }, camera.detector && Array.isArray(camera.boxes) ? h('label', null, devBox, h('span', { class: 'ask-sw ask-sw-dev' }), `Camera: its own detector · ${camera.boxes.length} ${camera.boxes.length === 1 ? 'box' : 'boxes'}`) : null,
        h('span', { class: 'lab-key' }, h('span', { class: 'ask-sw lab-sw-prop' }), 'proposed'), h('span', { class: 'lab-key' }, h('span', { class: 'ask-sw lab-sw-acc' }), 'accepted'), h('span', { class: 'lab-key' }, h('span', { class: 'ask-sw lab-sw-rej' }), 'rejected')),
      h('p', { class: 'ask-line' }, 'Held copy of the live view: frame ', h('span', { class: 'mono' }, frame.id), ` · ${frame.width} x ${frame.height} · origin `, h('span', { class: 'mono' }, frame.origin), '. ',
        h('button', { class: 'ui-btn', type: 'button', id: 'lab-hold' }, 'Hold a new frame'))));
    stageBox.querySelector('#lab-hold').addEventListener('click', () => onHold());
  }
  function drawBoxes() {
    if (!L.layer) return;
    L.layer.replaceChildren(...L.boxes.map((b) => {
      const on = b.id === L.sel && b.state !== 'rejected';
      const e = h('div', { class: 'lab-box' + (on ? ' lab-sel' : ''), 'data-id': String(b.id), 'data-state': b.state, 'data-class': b.class, tabindex: b.state === 'rejected' ? null : '0', style: place(b, W(), H()),
        role: 'button', 'aria-label': `Box ${b.id}, ${b.class || 'no class'}, ${b.state}` }, h('span', null, b.class || '?'), on ? HANDLES.map((k) => h('i', { class: 'lab-h', 'data-h': k })) : null);
      return e;
    }));
  }

  // ---- the pointer: draw on empty picture, move a box, resize by a handle ----
  const at = (e) => { const r = L.layer.getBoundingClientRect(); return [clamp((e.clientX - r.left) / r.width * W(), 0, W()), clamp((e.clientY - r.top) / r.height * H(), 0, H())]; };
  function down(e) {
    if (e.button !== undefined && e.button > 0) return;
    const [x, y] = at(e), hit = e.target.closest('.lab-box'), hd = e.target.closest('.lab-h');
    L.layer.setPointerCapture(e.pointerId);
    if (hit && hit.dataset.state !== 'rejected') {
      const b = L.boxes.find((q) => q.id === Number(hit.dataset.id));
      L.sel = b.id;
      L.drag = { kind: hd ? 'size' : 'move', b, h: hd ? hd.dataset.h : null, x, y, from: { x0: b.x0, y0: b.y0, x1: b.x1, y1: b.y1 }, moved: false };
      drawRows();
      markSelected();
    } else {
      L.drag = { kind: 'draw', x, y, b: null, moved: false };
    }
    e.preventDefault();
  }
  function markSelected() { for (const q of L.layer.querySelectorAll('.lab-box')) q.classList.toggle('lab-sel', Number(q.dataset.id) === L.sel); }
  function move(e) {
    const d = L.drag;
    if (!d) return;
    const [x, y] = at(e), dx = x - d.x, dy = y - d.y;
    if (d.kind === 'draw') {
      if (!d.b && Math.hypot((x - d.x) * L.layer.clientWidth / W(), (y - d.y) * L.layer.clientHeight / H()) < DRAG_PX) return;
      if (!d.b) {   // a person's own box is accepted as it is drawn: they made it
        d.b = { id: ++L.n, class: L.last, x0: d.x, y0: d.y, x1: d.x, y1: d.y, orig: null, proposer: 'person', call: null, state: 'accepted', edited: false };
        L.boxes.push(d.b); L.sel = d.b.id; drawBoxes();
      }
      Object.assign(d.b, { x0: Math.min(d.x, x), y0: Math.min(d.y, y), x1: Math.max(d.x, x), y1: Math.max(d.y, y) });
    } else if (d.kind === 'move') {
      const w = d.from.x1 - d.from.x0, hh = d.from.y1 - d.from.y0, nx = clamp(d.from.x0 + dx, 0, W() - w), ny = clamp(d.from.y0 + dy, 0, H() - hh);
      Object.assign(d.b, { x0: nx, y0: ny, x1: nx + w, y1: ny + hh });
    } else {
      const f = d.from, b = d.b;
      if (d.h.includes('w')) b.x0 = clamp(f.x0 + dx, 0, f.x1 - MIN_PX);
      if (d.h.includes('e')) b.x1 = clamp(f.x1 + dx, f.x0 + MIN_PX, W());
      if (d.h.includes('n')) b.y0 = clamp(f.y0 + dy, 0, f.y1 - MIN_PX);
      if (d.h.includes('s')) b.y1 = clamp(f.y1 + dy, f.y0 + MIN_PX, H());
    }
    d.moved = true;
    const node = L.layer.querySelector(`.lab-box[data-id="${d.b.id}"]`);
    if (node) node.setAttribute('style', place(d.b, W(), H()));
  }
  function up() {
    const d = L.drag;
    L.drag = null;
    if (!d) return;
    if (d.kind === 'draw' && !d.b) { L.sel = null; drawRows(); return drawBoxes(); }   // a press on empty picture only deselects
    if (d.b && d.kind === 'draw') { grow(d.b); }
    if (d.b) settle(d.b);
    drawBoxes(); drawRows();
    if (d.kind === 'draw' && d.b) { const i = rowsBox.querySelector(`[data-row="${d.b.id}"] input`); if (i && !d.b.class) i.focus(); }
  }
  function grow(b) {   // a drawn box is never thinner than MIN_PX
    if (b.x1 - b.x0 < MIN_PX) b.x1 = Math.min(W(), b.x0 + MIN_PX), b.x0 = b.x1 - MIN_PX;
    if (b.y1 - b.y0 < MIN_PX) b.y1 = Math.min(H(), b.y0 + MIN_PX), b.y0 = b.y1 - MIN_PX;
  }
  // a model's box a person moved is `edited`; a person's own box never is (RFC-0056 section 1)
  function settle(b) { b.edited = b.orig !== null && ['x0', 'y0', 'x1', 'y1'].some((k) => px1(b[k]) !== px1(b.orig[k])); }
  // the keyboard: the arrows move the box in focus a pixel (ten with Shift); with Alt they move its right and bottom edges
  function key(e) {
    const b = sel();
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (e.key === 'Delete' || e.key === 'Backspace') { if (b && b.proposer === 'person') { remove(b); e.preventDefault(); } return; }
    if (!b || !step || b.state === 'rejected') return;
    const k = e.shiftKey ? 10 : 1, dx = step[0] * k, dy = step[1] * k;
    if (e.altKey) { b.x1 = clamp(b.x1 + dx, b.x0 + MIN_PX, W()); b.y1 = clamp(b.y1 + dy, b.y0 + MIN_PX, H()); }
    else { const w = b.x1 - b.x0, hh = b.y1 - b.y0, nx = clamp(b.x0 + dx, 0, W() - w), ny = clamp(b.y0 + dy, 0, H() - hh); Object.assign(b, { x0: nx, y0: ny, x1: nx + w, y1: ny + hh }); }
    settle(b); e.preventDefault(); drawBoxes(); drawRows();
    const again = L.layer.querySelector(`.lab-box[data-id="${b.id}"]`);
    if (again) again.focus();
  }

  // ---- the list: the decision on each box ----
  function remove(b) { L.boxes = L.boxes.filter((q) => q !== b); if (L.sel === b.id) L.sel = null; drawBoxes(); drawRows(); }
  function decide(b, state) { b.state = state; if (state === 'rejected' && L.sel === b.id) L.sel = null; drawBoxes(); drawRows(); }
  function drawRows() {
    const asked = S.res && S.res.what_was_sent ? S.res.what_was_sent.labels.filter((x) => x !== '*') : [];
    const known = [...new Set([...Object.keys((current() || { draft: { classes: {} } }).draft.classes), ...L.boxes.map((b) => b.class.trim()).filter(Boolean), ...asked])].sort();
    put(classes, known.map((c) => h('option', { value: c })));
    if (!L.boxes.length) {
      put(rowsBox, h('p', { class: 'ask-nodet', id: 'lab-none' }, 'No boxes yet. Draw one by dragging on the picture, or ask for boxes in Compare (Answer as Boxes): the model’s boxes arrive here as proposals.'));
      return syncControls();
    }
    const btn = (text, fn, id) => { const b = h('button', { class: 'ui-btn', type: 'button', ...(id ? { 'data-act': id } : {}) }, text); b.addEventListener('click', (e) => { e.stopPropagation(); fn(); }); return b; };
    put(rowsBox, h('table', { class: 'list lab-rows' }, h('thead', null, h('tr', null, ['#', 'Class', 'Place, px', 'State', ''].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, L.boxes.map((b) => {
        const cls = h('input', { class: 'ui-input', type: 'text', list: 'lab-classes', autocomplete: 'off', value: b.class, 'aria-label': `Class of box ${b.id}`, disabled: b.state === 'rejected' ? true : null });
        cls.addEventListener('input', () => { b.class = cls.value; L.last = cls.value.trim() || L.last; const q = L.layer.querySelector(`.lab-box[data-id="${b.id}"] span`); if (q) q.textContent = b.class.trim() || '?'; syncControls(); });
        cls.addEventListener('focus', () => { if (L.sel !== b.id && b.state !== 'rejected') { L.sel = b.id; markSelected(); } });
        const [tone, word] = WORD[b.state];
        const acts = b.state === 'proposed' ? [btn('Accept', () => decide(b, 'accepted'), 'accept'), btn('Reject', () => decide(b, 'rejected'), 'reject')]
          : b.state === 'accepted' ? (b.proposer === 'person' ? [btn('Remove', () => remove(b), 'remove')] : [btn('Reject', () => decide(b, 'rejected'), 'reject')])
            : [btn('Restore', () => decide(b, 'proposed'), 'restore')];
        const tr = h('tr', { 'data-row': String(b.id), 'data-state': b.state, class: b.id === L.sel ? 'lab-row-sel' : null },
          h('td', { 'data-label': 'Box', class: 'n' }, String(b.id)),
          h('td', { 'data-label': 'Class' }, cls, h('small', { class: 'lab-by' }, `${b.proposer === 'person' ? 'drawn by you' : `proposed by ${b.proposer.replace('model:', '')}`}${b.edited ? ' · moved' : ''}`)),
          h('td', { 'data-label': 'Place, px', class: 'n place' }, `${Math.round(b.x0)}, ${Math.round(b.y0)} to ${Math.round(b.x1)}, ${Math.round(b.y1)}`),
          h('td', { 'data-label': 'State' }, badge(tone, word)), h('td', { class: 'lab-acts' }, acts));
        tr.addEventListener('click', () => { if (b.state !== 'rejected') { L.sel = b.id; markSelected(); for (const r of rowsBox.querySelectorAll('tr[data-row]')) r.classList.toggle('lab-row-sel', r === tr); } });
        return tr;
      }))));
    syncControls();
  }

  // ---- the draft: what the server says it holds ----
  function drawDraft() {
    put(names, (L.listing || []).map((d) => h('option', { value: d.name })));
    const d = current(), name = dataset.value.trim();
    if (!d) {
      put(draft, h('p', { class: 'ask-line', id: 'lab-draft-none' }, name ? `No dataset called ${name} yet: saving a frame makes it.` : 'Name a dataset to see its draft.'));
      put(revs);
      freeze.disabled = true;
      return;
    }
    const c = d.draft, cls = Object.entries(c.classes);
    put(draft, h('p', { class: 'ask-sentence', id: 'lab-counts' }, `${c.frames} ${c.frames === 1 ? 'frame' : 'frames'} · ${c.accepted} accepted ${c.accepted === 1 ? 'box' : 'boxes'} · ${c.rejected} rejected`),
      cls.length ? h('p', { class: 'ask-sub', id: 'lab-classlist' }, cls.map(([k, n]) => `${k} ${n}`).join(' · ')) : null,
      h('p', { class: 'ask-sub' }, 'Only accepted boxes are labels. A rejected box is kept as a recorded negative: it says a person turned this proposal down, not that nothing is there. An export leaves it out.'));
    freeze.disabled = L.busy || c.frames === 0;
    put(revs, d.revisions.length ? h('table', { class: 'list' }, h('thead', null, h('tr', null, ['Revision', 'sha256', 'Frames', 'Export'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, d.revisions.map((r) => h('tr', { 'data-rev': String(r.rev) },
        h('td', { 'data-label': 'Revision' }, `${d.name} · rev ${r.rev}`), h('td', { 'data-label': 'sha256', class: 'mono', title: r.sha256 }, `${r.sha256.slice(0, 12)}…`),
        h('td', { 'data-label': 'Frames' }, `${r.frames} · ${r.accepted} boxes`),
        h('td', { 'data-label': 'Export' }, ['coco', 'yolo'].map((f) => h('a', { href: `api/v1/units/${enc}/model/datasets/${encodeURIComponent(d.name)}/export?rev=${r.rev}&format=${f}`, 'data-format': f, download: '' }, f === 'coco' ? 'COCO' : 'YOLO')).flatMap((a, i) => (i ? [' · ', a] : [a]))))))
    ) : h('p', { class: 'ask-line', id: 'lab-revs-none' }, 'No revision yet. Freezing the draft makes revision 1; a revision is never edited, and a fix is a new one.'));
  }

  // ---- what Save needs, said ----
  function syncControls() {
    const name = dataset.value.trim(), acc = accepted(), open = L.boxes.filter((b) => b.state === 'proposed').length;
    const classless = acc.find((b) => !b.class.trim());
    const reason = L.busy ? 'Working.' : !S.held ? 'Hold a frame first.' : !name ? 'Name the dataset.' : !acc.length ? 'Accept or draw at least one box: a frame with none is not saved.'
      : classless ? `Give box ${classless.id} a class.` : !S.ticked ? 'Tick “No people in this frame” to save it.'
        : `Saves this frame, ${acc.length} accepted ${acc.length === 1 ? 'box' : 'boxes'}${L.boxes.some((b) => b.state === 'rejected') ? ` and ${L.boxes.filter((b) => b.state === 'rejected').length} rejected` : ''}, into ${name}.${open ? ` ${open} undecided ${open === 1 ? 'proposal is' : 'proposals are'} not saved.` : ''} Nothing leaves this machine.`;
    save.disabled = Boolean(L.busy || !S.held || !name || !acc.length || classless || !S.ticked);
    why.textContent = reason;
    tick.checked = S.ticked;
    confirm.toggleAttribute('data-ok', S.ticked);
    for (const e of [dataset, tick]) e.disabled = L.busy;
    const d = current();
    freeze.disabled = L.busy || !d || d.draft.frames === 0;
  }
  function drawMsg() {
    put(msg, L.msg ? h('div', { class: 'ask-outcome', role: L.msg[0] === 'error' ? 'alert' : 'status' }, badge(L.msg[0], L.msg[0] === 'error' ? 'not saved' : 'done'), h('p', { class: 'ask-sentence' }, L.msg[1])) : null);
  }

  async function refresh() {
    try { L.listing = (await api(`units/${enc}/model/datasets`)).datasets; } catch (e) { L.listing = null; L.msg = ['error', plain(e)]; }
    drawDraft(); drawMsg(); syncControls();
  }
  async function saveFrame() {
    L.busy = true; L.msg = null; syncControls(); drawMsg();
    const name = dataset.value.trim();
    try {
      const out = await post(`units/${enc}/model/labels`, { frame: S.held.frame.id, dataset: name, people_checked: S.ticked,
        boxes: L.boxes.filter((b) => b.state !== 'proposed').map((b) => ({ class: b.class.trim(), x0: px1(b.x0), y0: px1(b.y0), x1: px1(b.x1), y1: px1(b.y1), state: b.state, proposer: b.proposer, edited: b.edited, ...(b.call ? { call: b.call } : {}) })) });
      try { localStorage.setItem(STORE, name); } catch (e) { /* storage may be off */ }
      const f = out.frame;
      L.msg = ['ok', `${out.replaced ? 'Saved again, replacing the earlier entry of this picture' : 'Saved'} in ${name}: ${f.boxes.length} accepted ${f.boxes.length === 1 ? 'box' : 'boxes'}, ${f.rejected.length} rejected. The draft now has ${out.draft.frames} ${out.draft.frames === 1 ? 'frame' : 'frames'}.`];
    } catch (e) { L.msg = ['error', plain(e)]; }
    L.busy = false;
    await refresh();
  }
  async function freezeDraft() {
    L.busy = true; L.msg = null; syncControls(); drawMsg();
    const name = dataset.value.trim();
    try {
      const r = await post(`units/${enc}/model/datasets/${encodeURIComponent(name)}/freeze`, {});
      L.msg = ['ok', `Froze ${name} as revision ${r.rev}: ${r.frames} ${r.frames === 1 ? 'frame' : 'frames'}, ${r.accepted} accepted ${r.accepted === 1 ? 'box' : 'boxes'}, sha256 ${r.sha256}.`];
    } catch (e) { L.msg = ['error', plain(e)]; }
    L.busy = false;
    await refresh();
  }

  dataset.addEventListener('input', () => { drawDraft(); syncControls(); });
  tick.addEventListener('change', () => { S.ticked = tick.checked; onTick(); });
  save.addEventListener('click', () => { if (!save.disabled) saveFrame(); });
  freeze.addEventListener('click', () => { if (!freeze.disabled) freezeDraft(); });

  // draw(): the tab's whole face, from the drawer's state; the picture is rebuilt only for a new held frame
  function draw() {
    if (S.holding) return put(stageBox, h('p', { class: 'ask-line', role: 'status' }, 'Holding the live frame…'));
    if (!S.held) {
      L.frameId = null; L.layer = null;
      put(stageBox, h('p', { class: 'ask-line error', id: 'lab-hold-error', role: 'alert' }, S.holdError || 'No frame held.'), h('button', { class: 'ui-btn', type: 'button', id: 'lab-hold' }, 'Hold a frame'));
      stageBox.querySelector('#lab-hold').addEventListener('click', () => onHold());
      drawRows(); drawDraft(); drawMsg();
      return;
    }
    if (L.frameId !== S.held.frame.id) { reset(); stage(); }
    proposals();
    drawBoxes(); drawRows(); drawDraft(); drawMsg();
  }
  return { el, draw, reset, refresh };
}
