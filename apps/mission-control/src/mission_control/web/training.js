"use strict";
/* The home page's Training panel (RFC-0057 step 4): the ledger of training requests, GET and POST /training-requests in CONTRACT.md. A request is a job.json the
   operator recorded and the state they gave it; nothing here reaches a trainer, there is no STOP (PRD-005 FR1.5), and the operator's press is the go (FR1.6).
   A confirm of an import records that they ran `outpost-runner model import --bundle DIR --confirm` themselves. Loaded before app.js; it uses app.js's h, api, guard,
   toast, plural and $ only when called. The list is read on load and after each action, never on a timer. */

const TR = { requests: [], seq: 0 };
const TR_STATE_WORD = { requested: "requested", window_given: "window given", up: "up", running: "running", done: "done", stopped_with_checkpoint: "stopped with a checkpoint",
  interrupted: "interrupted", failed: "failed", cancelled: "cancelled", expired: "expired" };
// what the press says: the operator enters what happened, for a trainer nothing observes
const TR_ACT = { window_given: "Give the window", up: "It is up", running: "It is running", done: "It finished", stopped_with_checkpoint: "Stopped with a checkpoint",
  interrupted: "Interrupted", failed: "It failed", expired: "The window passed", cancelled: "Cancel" };
const TR_RESULT = ["done", "stopped_with_checkpoint", "interrupted", "failed"];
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
