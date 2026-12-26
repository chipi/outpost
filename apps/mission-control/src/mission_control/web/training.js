"use strict";
/* The home page's Training panel (RFC-0057 step 4): the ledger of training requests, GET and POST /training-requests in CONTRACT.md. A request is a job.json the
   operator recorded and the state they gave it; nothing here reaches a trainer, there is no STOP (PRD-005 FR1.5), and the operator's press is the go (FR1.6).
   A confirm of an import records that they ran `outpost-runner model import --bundle DIR --confirm` themselves. Loaded before app.js; it uses app.js's h, api, guard,
   toast, plural and $ only when called. The list is read on load and after each action, never on a timer. */

const TR = { requests: [], seq: 0, tokens: {} };      // tokens: request id -> the approval just made, shown once and dropped when the operator says they have it
const TR_STATE_WORD = { requested: "requested", window_given: "window given", up: "up", running: "running", done: "done", stopped_with_checkpoint: "stopped with a checkpoint",
  interrupted: "interrupted", failed: "failed", cancelled: "cancelled", expired: "expired" };
// what the press says: the operator enters what happened, for a trainer nothing observes
const TR_ACT = { window_given: "Give the window", up: "It is up", running: "It is running", done: "It finished", stopped_with_checkpoint: "Stopped with a checkpoint",
  interrupted: "Interrupted", failed: "It failed", expired: "The window passed", cancelled: "Cancel" };
const TR_RESULT = ["done", "stopped_with_checkpoint", "interrupted", "failed"];
const TR_GO = { submit: "Approve the submit", cancel: "Approve the cancel", fetch: "Approve the fetch" };
const trShort = (sha) => (sha ? sha.slice(0, 12) + "…" : "none");

async function loadTraining() {
  const seq = ++TR.seq;
  let requests;
  try { requests = (await api("GET", "/training-requests")).requests; } catch (e) {      // the ledger's own failure is said in its panel; the rest of the page loads
    if (seq === TR.seq) { TR.requests = []; $("training-sum").textContent = ""; $("training-list").replaceChildren(h("div", { class: "dim", "data-training-error": "" }, "The training ledger did not answer: " + e.message)); }
    return;
  }
  if (seq !== TR.seq) return;
  TR.requests = requests;
  renderTraining();
}

function trCaps(r) {
  const caps = [r.cap_usd != null ? `USD ${r.cap_usd}` : null, r.cap_gpu_h != null ? `${r.cap_gpu_h} GPU-hours` : null].filter(Boolean);
  return caps.length ? caps.join(" and ") : "no cap";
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

function trApprove(r) {
  if (r.needs_job) {
    return h("div", { class: "dim", style: "font-size:12px", "data-training-needs-job": r.id },
      "This request has no stored job (it was made before the job was kept), so what a go would approve cannot be shown: record the same job.json again, below, and it is filled in.");
  }
  if (!(r.approve && r.approve.length)) return null;
  const made = TR.tokens[r.id];
  const covers = `${r.trainer} · commit ${r.commit} · USD cap ${r.cap_usd != null ? r.cap_usd : "none"} · GPU-hours cap ${r.cap_gpu_h != null ? r.cap_gpu_h : "none"} · window ${r.window_end || "none"}`;
  return h("div", { class: "foldbody", "data-training-approve": r.id },
    h("div", { class: "dim mono", style: "white-space:pre-wrap;overflow-wrap:anywhere", "data-approve-details": r.id }, covers),
    h("dl", { class: "dim mono", style: "margin:4px 0;font-size:12px", "data-approve-job": r.id },
      trJobLines(r.job).flatMap(([k, v]) => [h("dt", { style: "font-weight:600" }, k), h("dd", { style: "margin:0 0 4px 0;white-space:pre-wrap;overflow-wrap:anywhere", "data-job-field": k }, v)])),
    h("div", { class: "row" }, r.approve.map((action) => h("button", { class: "btn sm primary", type: "button", "data-action": "approve", "data-approve": action,
      onclick: guard(async () => {
        if (!S.token) {      // the go makes a credential, so it is never open (even when this server asks for no tokens): say what to do, in the page
          $("tokenbox").hidden = false;
          throw new Error("The go needs an approver token. Paste one in the Access token box at the top (the host makes it: mission-control token create --client NAME --approver --out FILE), press Use, then press again.");
        }
        const j = await api("POST", `/training-requests/${r.id}/approve`, { action });
        TR.tokens[r.id] = { action, token: j.token, nonce: j.nonce, expires_at: j.expires_at };
        toast(`The go to ${action} is given. The approval is shown once.`); await loadTraining();
      }) }, TR_GO[action] || action))),
    made ? h("div", { "data-approve-token": r.id },
      h("div", { class: "dim", style: "font-size:12px" }, `Approval to ${made.action}, valid until ${new Date(made.expires_at * 1000).toLocaleString()}, one use. It is shown once and is not kept: hand it to the trainer service with the call.`),
      h("textarea", { class: "w mono", rows: "3", readonly: "", "aria-label": `Approval token for request ${r.id}`, "data-approve-text": r.id }, made.token),
      h("button", { class: "btn sm", type: "button", "data-action": "approve-done", onclick: () => { delete TR.tokens[r.id]; renderTraining(); } }, "I have it")) : null);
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
  const note = h("input", { class: "w", placeholder: "note (optional)", "aria-label": `Note for request ${r.id}`, "data-fk": `trn:${r.id}`, maxlength: "2000" });
  const last = r.events[r.events.length - 1];
  return h("li", { "data-training": r.id, "data-training-state": r.state },
    h("div", { class: "row" },
      h("b", {}, `#${r.id} ${r.trainer}`), h("span", { class: "dim" }, `(${r.kind})`),
      h("span", { class: "state " + r.state, "data-role": "state" }, TR_STATE_WORD[r.state] || r.state)),
    h("div", { class: "dim mono" }, `commit ${r.commit.slice(0, 12)} · job ${trShort(r.job_id)} · ${trCaps(r)}${r.window_end ? " · window ends " + r.window_end : ""}`),
    h("div", { class: "dim", style: "font-size:12px" }, `${last.client} set ${TR_STATE_WORD[last.to_state] || last.to_state}${last.note ? ": " + last.note : ""}`),
    r.next.length ? h("div", { class: "row" }, note, r.next.map((to) => h("button", { class: "btn sm" + (to === "cancelled" ? " danger" : ""), type: "button", "data-action": "state", "data-to": to,
      onclick: guard(async () => {
        await api("POST", `/training-requests/${r.id}/state`, { state: to, from: r.state, ...(note.value.trim() ? { note: note.value.trim() } : {}) });
        await loadTraining();
      }) }, TR_ACT[to] || to))) : null,
    trApprove(r),
    r.kind === "manual" && r.next.length ? h("div", { class: "dim", style: "font-size:12px" }, "A manual trainer has no cancel and nothing observes it: you enter each state.") : null,
    trConfirm(r));
}

function renderTraining() {
  const box = $("training-list"), live = TR.requests.filter((r) => r.next.length).length;
  $("training-sum").textContent = `${plural(TR.requests.length, "request")}${live ? `, ${live} live` : ""}`;
  keepFocus(box, () => box.replaceChildren(...(TR.requests.length ? [h("ul", { class: "list" }, TR.requests.map(trRequest))] : [h("div", { class: "dim" }, "No training request yet.")])));
}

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
