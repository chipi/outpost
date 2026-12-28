"use strict";
/* The home page's Training panel (RFC-0057 step 4): the ledger of training requests, GET and POST /training-requests in CONTRACT.md. A request is a job.json the
   operator recorded and the state they gave it; nothing here reaches a trainer, there is no STOP (PRD-005 FR1.5), and the operator's press is the go (FR1.6).
   A confirm of an import records that they ran `outpost-runner model import --bundle DIR --confirm` themselves. Loaded before app.js; it uses app.js's h, api, guard,
   toast, plural and $ only when called. The list is read on load and after each action, never on a timer. */

const TR = { requests: [], seq: 0, tokens: {}, errors: {}, loaded: false, linked: null };      // tokens: request id -> the approval just made, shown once and dropped when the operator says they have it
const TR_STATE = { requested: ["info", "Waiting for your go"], window_given: ["ok", "Approved"], up: ["live", "Machine is up"], running: ["live", "Running"], done: ["ok", "Finished"],
  stopped_with_checkpoint: ["neutral", "Stopped on time"], interrupted: ["warn", "Interrupted"], failed: ["error", "Failed"], cancelled: ["neutral", "Cancelled"], expired: ["neutral", "Time passed"] };
const trState = (s) => TR_STATE[s] || ["unknown", s];
// what the press says: the operator enters what happened, for a trainer nothing observes
const TR_ACT = { window_given: "Approved", up: "It is up", running: "It is running", done: "It finished", stopped_with_checkpoint: "Stopped on time",
  interrupted: "Interrupted", failed: "It failed", expired: "The time passed", cancelled: "Cancel" };
const TR_RESULT = ["done", "stopped_with_checkpoint", "interrupted", "failed"];
const TR_GO = { submit: "Approve the start", cancel: "Approve the cancel", fetch: "Approve bringing it back" };
const TR_DO = { submit: "start", cancel: "cancel", fetch: "bring it back" };
const trShort = (sha) => (sha ? sha.slice(0, 12) + "…" : "none");

async function loadTraining() {
  const seq = ++TR.seq;
  let requests;
  try { requests = (await api("GET", "/training-requests")).requests; } catch (e) {      // the ledger's own failure is said in its panel; the rest of the page loads
    if (seq === TR.seq) { TR.requests = []; $("training-sum").textContent = ""; $("training-list").replaceChildren(h("div", { class: "dim", "data-training-error": "" }, "The training ledger did not answer: " + e.message)); }
    return;
  }
  if (seq !== TR.seq) return;
  TR.requests = requests; TR.loaded = true;
  renderTraining();
}

const TR_KIND = { policy: "driving model", vision: "vision model", detector: "vision model" };
const trDay = (t) => { const d = new Date(t); return Number.isNaN(+d) ? String(t) : d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC"; };

// what it may cost at most: money, GPU time and the end, side by side
function trLimits(r) {
  const cell = (value, word, key) => h("div", { "data-limit": key, "data-none": value == null }, h("b", { class: "mono" }, value ?? "No limit"), h("span", {}, word));
  return h("div", { class: "tr-limits" }, cell(r.cap_usd != null ? `$${r.cap_usd}` : null, "at most", "usd"), cell(r.cap_gpu_h != null ? `${r.cap_gpu_h} h` : null, "GPU time, at most", "gpu"),
    cell(r.window_end ? trDay(r.window_end) : null, "ends by", "end"));
}

// the go (RFC-0057 section 4): the operator's own press, with what it covers in front of them: trainer, full commit, the USD cap and the GPU-hours ceiling side by side, the window,
// and the stored job's repository, entry, arguments, inputs and out_dir. Everything here is text (h() makes text nodes), never HTML: a job.json is not trusted markup.
function trJobLines(job) {
  const r = job.recipe, a = r.args || { template: {}, extra: [] };
  const template = Object.entries(a.template || {}).map(([field, flag]) => `${flag} <${field}>`);
  return [
    ["repo", r.repo], ["entry", r.entry + (r.smoke_entry ? `  (smoke: ${r.smoke_entry})` : "")],
    ["args", [...template, ...(a.extra || [])].join(" ") || "none"],
    ["inputs", Object.entries(job.inputs || {}).map(([name, sha]) => `${name} ${sha}`).join("\n") || "none"],
    ["out_dir", job.out_dir], ["environment", Object.entries(r.environment).map(([k, v]) => `${k} ${v}`).join("\n")],
    ["kind", job.kind], ["attempt", String(job.attempt)],
    ["max_runtime", job.max_runtime], ["smoke_runtime", job.smoke_runtime || "none"], ["gates", (job.gates || []).join(", ") || "none"],
    ["seed", String(job.seed)], ["checkpoint_interval", String(job.checkpoint_interval)], ["resume_from", job.resume_from || "none"],
    ["profile", job.profile ? JSON.stringify(job.profile) : "none"], ["requirements", JSON.stringify(job.requirements)],
  ];
}

const TR_FIELD = { repo: "Code", entry: "Runs", args: "With", inputs: "Data", out_dir: "Writes to", environment: "Packages", kind: "Kind", attempt: "Attempt", max_runtime: "Longest run", smoke_runtime: "Trial run",
  gates: "Checks", seed: "Seed", checkpoint_interval: "Saves every", resume_from: "Continues from", profile: "Robot profile", requirements: "Needs" };

function trApprove(r) {
  if (r.needs_job) {
    return h("div", { class: "dim", style: "font-size:12px", "data-training-needs-job": r.id },
      "This request has no stored job (it was made before the job was kept), so what a go would approve cannot be shown: record the same job.json again, below, and it is filled in.");
  }
  if (!(r.approve && r.approve.length)) return null;
  const made = TR.tokens[r.id];
  return h("div", { class: "tr-go", "data-training-approve": r.id },
    made ? h("div", { class: "tr-made", "data-approve-token": r.id },
      h("h4", {}, `Your approval to ${TR_DO[made.action] || made.action}`),
      h("p", { class: "tr-hint" }, `Give it to the trainer with the call. It works once, until ${new Date(made.expires_at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}, and is shown only now.`),
      h("textarea", { class: "w mono", rows: "4", readonly: "", "aria-label": `Approval token for request ${r.id}`, "data-approve-text": r.id }, made.token),
      h("button", { class: "btn", type: "button", "data-action": "approve-done", onclick: () => { delete TR.tokens[r.id]; renderTraining(); } }, "I have it")) : null,
    h("h4", {}, "What you approve"),
    h("dl", { class: "tr-job", "data-approve-job": r.id },
      h("dt", {}, "Machine"), h("dd", { "data-approve-details": r.id }, r.trainer), h("dt", {}, "Version"), h("dd", { class: "mono", "data-job-field": "commit" }, r.commit),
      trJobLines(r.job).flatMap(([k, v]) => [h("dt", { title: k }, TR_FIELD[k] || k), h("dd", { class: "mono", "data-job-field": k, "data-none": v === "none" }, v)])),
    trKeyForm(r, made));
}

// The approver token (RFC-0059 section 6.5) lives in this closure, in the page's memory, and nowhere else: not S.token, not a URL, not the event stream, not storage. It is sent
// on the approve call alone, dropped when the page is left, when the operator says so, and when the server refuses it.
const trKey = (() => { let held = null; return { get: () => held, set: (t) => { held = t; }, forget: () => { held = null; } }; })();
window.addEventListener("pagehide", trKey.forget);
const TR_REFUSED = { unauthorized: "The server does not know that token: it may have been revoked.", approver_required: "That token cannot give the go: only an approval token can.",
  scope_forbids_approval: "That token is limited to simulators and cannot give the go." };

async function trGive(ev, r, pressed) {
  ev.preventDefault();
  const action = pressed || (ev.submitter && ev.submitter.dataset.approve), field = document.getElementById("trk-" + r.id);
  if (!action) return;
  const token = trKey.get() || (field ? field.value.trim() : "");
  const say = (text) => { TR.errors[r.id] = text; renderTraining(); };
  if (!token) { say("Enter your approval token first."); const again = document.getElementById("trk-" + r.id); if (again) again.focus(); return; }
  let j;
  try { j = await api("POST", `/training-requests/${r.id}/approve`, { action }, { token, quiet: true }); } catch (e) {
    if (e.status !== 401 && e.status !== 403) throw e;
    trKey.forget();
    const now = document.getElementById("trk-" + r.id); if (now) now.value = "";      // a refused token is not kept, on the page either
    say((TR_REFUSED[e.code] || e.message) + " Enter it again.");
    return;
  }
  trKey.set(token);
  delete TR.errors[r.id];
  TR.tokens[r.id] = { action, token: j.token, nonce: j.nonce, expires_at: j.expires_at };
  toast(`The go to ${action} is given. The approval is shown once.`); await loadTraining();
}

// one form, so that a password manager fills the field; the buttons submit it
function trKeyForm(r, made) {
  const held = trKey.get() != null, err = TR.errors[r.id];
  return h("form", { class: "tr-key", "data-approve-form": r.id, autocomplete: "on", onsubmit: guard((ev) => trGive(ev, r)) },
    held ? h("div", { class: "tr-held", "data-approve-held": r.id }, h("p", { class: "tr-hint" }, "Your approval token is held in this page until you leave it."),
      h("button", { class: "btn sm", type: "button", "data-action": "forget-key", onclick: () => { trKey.forget(); renderTraining(); } }, "Forget it"))
      : [h("input", { class: "tr-user", type: "text", name: "username", autocomplete: "username", value: "Mission Control approval", tabindex: "-1", "aria-hidden": "true" }),
        h("label", { class: "fld", for: "trk-" + r.id }, "Your approval token",
          h("input", { class: "w mono", id: "trk-" + r.id, type: "password", name: "password", autocomplete: "current-password", "data-fk": "trk:" + r.id, "data-approve-key": r.id, spellcheck: "false" })),
        h("p", { class: "tr-hint" }, "Made on the host: mission-control token create --approver. It stays in this page until you leave it.")],
    err ? h("p", { class: "tr-err", role: "alert", "data-approve-error": r.id }, err) : null,
    h("div", { class: "row" }, r.approve.map((action) => h("button", { class: "btn" + (action === "cancel" ? " danger" : made || r.state !== "requested" ? "" : " primary"), type: action === "submit" ? "submit" : "button", "data-action": "approve", "data-approve": action,
      onclick: action === "submit" ? null : guard((ev) => trGive(ev, r, action)) },      // Enter in the field gives the go to start and no other: a stop or an import is pressed
      TR_GO[action] || action))));
}

function trConfirm(r) {
  if (r.import) {
    return h("div", { class: "dim", "data-training-import": r.id }, `Import recorded by ${r.import.client}: model ${trShort(r.import.model_sha256)}, bundle ${trShort(r.import.bundle_sha256)}.`);
  }
  if (!TR_RESULT.includes(r.state)) return null;
  const bundle = h("input", { class: "w mono", placeholder: "bundle sha256", "aria-label": `Bundle sha256 of request ${r.id}`, "data-fk": `trb:${r.id}`, autocomplete: "off" });
  const model = h("input", { class: "w mono", placeholder: "model sha256", "aria-label": `Model sha256 of request ${r.id}`, "data-fk": `trm:${r.id}`, autocomplete: "off" });
  return h("details", { class: "fold", "data-training-confirm": r.id },
    h("summary", {}, icon("chev", "chev"), h("b", {}, "Record the import")),
    h("div", { class: "foldbody" },
      h("div", { class: "dim", style: "font-size:12px" }, "Run outpost-runner model import --bundle DIR --confirm yourself first. This records that you did, once the Observatory shows the same bundle and model for this job."),
      h("label", { class: "fld" }, "Bundle sha256", bundle), h("label", { class: "fld" }, "Model sha256", model),
      h("button", { class: "btn sm primary", type: "button", "data-action": "confirm-import",
        onclick: guard(async () => {
          await api("POST", `/training-requests/${r.id}/confirm-import`, { bundle_sha256: bundle.value.trim(), model_sha256: model.value.trim() });
          toast("The import is recorded."); await loadTraining();
        }) }, "Record the import")));
}

function trRequest(r) {
  const note = h("input", { class: "w", placeholder: "Note (optional)", "aria-label": `Note for request ${r.id}`, "data-fk": `trn:${r.id}`, maxlength: "2000" });
  // the last note a person wrote; an approval's own record is in the history
  const note0 = r.events.map((e) => e.note).filter((n) => n && !n.startsWith("approved ")).pop(), [status, word] = trState(r.state), hands = r.next.length ? h("div", { class: "tr-hands" }, note,
    h("div", { class: "row" }, r.next.map((to) => h("button", { class: "btn sm" + (to === "cancelled" ? " danger" : ""), type: "button", "data-action": "state", "data-to": to,
      onclick: guard(async () => {
        await api("POST", `/training-requests/${r.id}/state`, { state: to, from: r.state, ...(note.value.trim() ? { note: note.value.trim() } : {}) });
        await loadTraining();
      }) }, TR_ACT[to] || to)))) : null, go = trApprove(r);
  return h("li", { "data-training": r.id, tabindex: "-1", "data-training-state": r.state, "data-live": !!r.next.length },
    h("div", { class: "tr-top" }, h("b", { title: `Request ${r.id}, job ${r.job_id}` }, `${(TR_KIND[r.job && r.job.kind] || "training").replace(/^./, (c) => c.toUpperCase())} on ${r.trainer}`), badge(status, word, {}, { "data-role": "state" })),
    note0 ? h("p", { class: "tr-note" }, note0) : null,
    trLimits(r), r.approve && r.approve.length && !r.needs_job ? null : h("p", { class: "tr-hint mono", "data-training-version": r.id }, `version ${r.commit.slice(0, 12)} · job ${trShort(r.job_id)}`), go,
    hands ? (r.kind === "manual" ? h("div", {}, h("p", { class: "tr-hint" }, `Nothing watches ${r.trainer} and it has no cancel: say here what happened.`), hands)
      : h("details", { class: "fold", "data-training-hands": r.id }, h("summary", {}, icon("chev", "chev"), h("b", {}, "Enter the state yourself")), h("div", { class: "foldbody" }, hands))) : null,
    trConfirm(r),
    h("details", { class: "fold", "data-training-history": r.id }, h("summary", {}, icon("chev", "chev"), h("b", {}, "History")),
      h("ol", { class: "tr-past" }, r.events.map((e) => h("li", {}, h("b", {}, trState(e.to_state)[1]), ` by ${e.client}`, e.note ? h("span", {}, e.note) : null)))));
}

// #training/<request id> (the Workshop's Launch links here): the panel unfolds, that request's card is scrolled to and focused once per link; an id the ledger does not hold is said in the panel
const trWanted = () => { const m = /^#training\/([0-9A-Za-z_-]*)$/.exec(location.hash); return m ? m[1] : null; };

function renderTraining() {
  const box = $("training-list"), live = TR.requests.filter((r) => r.next.length).length, want = TR.loaded ? trWanted() : null;
  const typed = [...box.querySelectorAll("[data-approve-key]")].filter((e) => e.value).map((e) => [e.id, e.value]);      // a repaint does not empty a field someone is filling
  const missing = want != null && !TR.requests.some((r) => String(r.id) === want);
  $("training-sum").textContent = `${plural(TR.requests.length, "request")}${live ? `, ${live} open` : ""}`;
  keepFocus(box, () => box.replaceChildren(...(missing ? [h("p", { class: "tr-err", role: "alert", "data-training-unknown": want }, `There is no training request ${want} here.`)] : []),
    ...(TR.requests.length ? [h("ul", { class: "tr-list" }, TR.requests.map(trRequest))] : [h("div", { class: "dim" }, "No training request yet.")])));
  for (const [id, value] of typed) { const again = document.getElementById(id); if (again) again.value = value; }
  if (want != null && TR.linked !== location.hash) {
    TR.linked = location.hash;
    const head = $("training-head");
    if (head.getAttribute("aria-expanded") !== "true") setOpen(head, true);      // not saved: a link is not the operator's choice of fold
    const card = box.querySelector(`[data-training="${CSS.escape(want)}"]`);
    if (card) { card.scrollIntoView({ block: "start" }); card.focus({ preventScroll: true }); }
    else head.scrollIntoView({ block: "start" });
  }
}
window.addEventListener("hashchange", () => { if (trWanted() == null) TR.linked = null; else if (TR.loaded) renderTraining(); });

function wireTrainingForm() {
  $("training-record").addEventListener("click", guard(async () => {
    let job;
    try { job = JSON.parse($("training-job").value); } catch (e) { throw new Error("That is not JSON: paste the job.json that outpost-learn job make wrote."); }
    const note = $("training-note").value.trim();
    const j = await api("POST", "/training-requests", { job, ...(note ? { note } : {}) });
    toast(j.created ? `Request #${j.request.id} recorded.` : `That job is already request #${j.request.id}.`);
    $("training-job").value = ""; $("training-note").value = "";
    await loadTraining();
  }));
}
