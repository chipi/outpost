"use strict";
/* The Trained models page (RFC-0059 step P4; PRD-005 FR6): which model each simulated robot runs, going back to what it ran before, and, from a Workshop project's
   winner (#model/<project>/<attempt>), the operator's press that puts it on a robot. The project and its numbers are read from the Workshop when the link is opened, never from the
   link. Loaded after training.js: it uses that file's trKey, TR_REFUSED, trShort and trDay, and app.js's h, api, guard, toast, icon, keepFocus and $ only when called. */

const WN = { rows: [], seq: 0, loaded: false, error: null, asked: null, linked: null, project: null, why: null, refused: null, going: null };      // going: the robot whose way back is being written
const wnWanted = () => { const m = /^#model\/([0-9A-Za-z_-]+)\/(a[1-9][0-9]{0,3})$/.exec(location.hash); return m ? { project: m[1], attempt: m[2] } : null; };
const wnSim = () => S.robots.filter((r) => r.profile && r.profile.variant === "sim");
const wnCount = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

async function loadWinners() {
  const seq = ++WN.seq;
  let rows, error = null;
  try { rows = await Promise.all(wnSim().map(async (r) => { const j = await api("GET", `/robots/${encodeURIComponent(r.id)}/promotions`); return { ...j, registered: j.robot, robot: r }; })); } catch (e) { rows = []; error = e.message; }
  if (seq !== WN.seq) return;
  WN.rows = rows; WN.error = error; WN.loaded = true;
  await askProject();
  renderWinners();
}

// the project a link names, from the Workshop beside this page: its numbers are the Workshop's own, so a link cannot bring numbers of its own
async function askProject() {
  const want = wnWanted();
  if (!want) { WN.project = WN.why = null; return; }
  if (WN.asked === location.hash && WN.project) return;
  WN.asked = location.hash; WN.project = WN.why = WN.refused = null;
  if (!behindObservatory()) { WN.why = "Open Mission Control through the Observatory: on its own address it cannot read the project."; return; }
  try {
    const res = await fetch(new URL(`../workshop/api/v1/projects/${encodeURIComponent(want.project)}`, new URL("./", location.href))), j = await res.json().catch(() => null);
    const p = j && (j.project || (j.attempts ? j : null));
    if (!res.ok || !p) throw new Error((j && j.error && j.error.message) || `HTTP ${res.status}`);
    WN.project = p;
  } catch (e) { WN.why = `The Workshop did not give the project ${want.project}: ${e.message}`; }
}

// what a press would do, or why there is none: {attempt, sha, decision, score, base, comparison, rows} or {why}
function wnOffer() {
  const want = wnWanted(), p = WN.project;
  if (!want || !p) return null;
  const a = p.attempts.find((x) => x.id === want.attempt);
  if (!a) return { why: `This project has no attempt ${want.attempt}.` };
  const won = p.conclusion && p.conclusion.outcome === "winner" ? p.conclusion.winner : null;
  if (won !== a.id) return { a, why: won ? `The project's winner is ${won}, not ${a.id}.` : "The project has not been finished with a winner. Finish it in the Workshop first." };
  const sha = (a.refs.filter((r) => r.type === "model").pop() || {}).id;
  if (!sha) return { a, why: "The attempt does not name its trained model. Add the model to the attempt in the Workshop." };
  const d = (p.decisions || []).filter((x) => x.attempt === a.id && x.verdict).pop();
  if (!d) return { a, sha, why: "There is no result on the rooms kept for deciding, so there is nothing to show that it is better." };
  const on = (scores) => scores.find((s) => s.set === d.set), score = on(a.scores), base = on(p.baseline_scores);
  return { a, sha, d, score, base, rows: WN.rows.filter((r) => r.registered === p.robot),
    comparison: { set: d.set, passes: score.passes, scenes: score.scenes, runs_per_scene: score.runs_per_scene, contacts: score.contacts, baseline_passes: base.passes, baseline_contacts: base.contacts,
      p_value: d.p, interval: null, source: `workshop/projects/${p.id}#${a.id}` } };
}

const wnRuns = (row) => (row.on ? ["the trained model ", h("span", { class: "mono", title: row.on.model_sha256 }, trShort(row.on.model_sha256))] : ["its rules"]);
const wnWhen = (t) => trDay(t * 1000), wnDate = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });

function wnCompare(o, today) {
  const runs = o.score.scenes * o.score.runs_per_scene, line = (word, passes, contacts, cls) => h("div", { class: "wn-side " + cls }, h("span", {}, word), h("b", {}, String(passes), h("small", {}, ` of ${runs}`)),
    h("i", { class: "wn-bar", "aria-hidden": "true" }, h("i", { style: `width:${(100 * passes / runs).toFixed(1)}%` })), h("span", { class: contacts ? "wn-touch" : "" }, contacts ? `touched something ${wnCount(contacts, "time")}` : "touched nothing"));
  return h("div", { class: "wn-compare", "data-verdict": o.d.verdict }, line("This model", o.score.passes, o.score.contacts, "wn-new"), line(today, o.base.passes, o.base.contacts, "wn-old"));
}

function wnOfferCard() {
  const want = wnWanted();
  if (!want) return null;
  const p = WN.project, o = wnOffer(), card = (...kids) => h("article", { class: "wn-card wn-offer", id: "winner-offer", tabindex: "-1", "data-project": want.project, "data-attempt": want.attempt }, kids.flat(2));
  if (!p) return card(h("p", { class: WN.why ? "tr-err" : "tr-hint", role: WN.why ? "alert" : null, "data-winner-why": "" }, WN.why || "Reading the project…"));
  const head = [h("div", { class: "tr-top" }, h("b", {}, p.title), o.d ? badge(o.d.verdict === "better" ? "ok" : "warn", o.d.verdict === "better" ? "Better than today" : o.d.verdict === "worse" ? "Worse than today" : "No difference shown") : null),
    o.a ? h("p", { class: "tr-hint" }, `Attempt ${o.a.label === o.a.id ? o.a.id : `${o.a.label} (${o.a.id})`}`) : null];
  if (o.why) return card(head, h("p", { class: "tr-err", role: "alert", "data-winner-why": "" }, o.why));
  const facts = [wnCompare(o, p.baseline.used), h("p", { class: "tr-note" }, o.d.words)];
  if (!o.rows.length) return card(head, facts, h("p", { class: "tr-err", role: "alert", "data-winner-why": "" }, `No simulated ${p.robot} is set up here to put it on.`));
  return card(head, facts, o.rows.map((row) => wnPut(row, o)));
}

function wnPut(row, o) {
  const id = row.robot.id, version = (row.models.find((m) => m.model_sha256 === o.sha) || {}).version;
  if (row.on && row.on.model_sha256 === o.sha) return h("p", { class: "tr-note", "data-winner-on": id }, icon("check", "wn-ok"), ` ${row.robot.label} runs this model.`);
  if (version == null) {
    return h("div", { class: "wn-need", "data-winner-need": id }, h("p", { class: "tr-note" }, `${row.robot.label} does not have this model yet. Bring it in on the machine, with these two commands:`),
      h("code", { class: "mono" }, "outpost-runner model import --bundle DIR --confirm"), h("code", { class: "mono" }, `outpost-runner profile candidate --robot ${row.registered} --from ${row.current ?? 1} --model ${o.sha}`),
      h("button", { class: "btn sm", type: "button", "data-action": "winners-again", onclick: guard(loadWinners) }, "Look again"));
  }
  const held = trKey.get() != null;
  return h("form", { class: "tr-key wn-put", "data-winner-put": id, autocomplete: "on", onsubmit: guard((ev) => wnPromote(ev, row, o, version)) },
    h("p", { class: "tr-note" }, `${row.robot.label} runs `, wnRuns(row), ` now. You can go back to that in one press.`),
    h("label", { class: "fld", for: "wnr-" + id }, "Why", h("textarea", { class: "w", id: "wnr-" + id, rows: "2", maxlength: "2000", "data-keep": "", "data-fk": "wnr:" + id }, WN.project.conclusion.reason)),
    held ? h("div", { class: "tr-held" }, h("p", { class: "tr-hint" }, "Your approval token is held in this page until you leave it."), h("button", { class: "btn sm", type: "button", "data-action": "winner-forget", onclick: () => { trKey.forget(); renderWinners(); } }, "Forget it"))
      : [h("input", { class: "tr-user", type: "text", name: "username", autocomplete: "username", value: "Mission Control approval", tabindex: "-1", "aria-hidden": "true" }),
        h("label", { class: "fld", for: "wnk-" + id }, "Your approval token", h("input", { class: "w mono", id: "wnk-" + id, type: "password", name: "password", autocomplete: "current-password", spellcheck: "false", "data-keep": "", "data-secret": "", "data-fk": "wnk:" + id })),
        h("p", { class: "tr-hint" }, "Made on the host: mission-control token create --approver. It stays in this page until you leave it.")],
    WN.refused ? h("p", { class: "tr-err", role: "alert", "data-winner-refused": "" }, WN.refused) : null,
    h("button", { class: "btn primary", type: "submit", "data-action": "promote" }, `Put it on ${row.robot.label}`));
}

async function wnPromote(ev, row, o, version) {
  ev.preventDefault();
  const id = row.robot.id, field = $("wnk-" + id), token = trKey.get() || (field ? field.value.trim() : ""), say = (text) => { WN.refused = text; renderWinners(); };
  if (!token) { say("Enter your approval token first."); const again = $("wnk-" + id); if (again) again.focus(); return; }
  WN.refused = null;
  for (const e of $("winner-offer").querySelectorAll("[data-winner-refused]")) e.remove();      // an old refusal does not stand beside a new press
  try {
    await api("POST", `/robots/${encodeURIComponent(id)}/promotions`, { version, reason: $("wnr-" + id).value.trim(), project: WN.project.id, attempt: o.a.id, comparison: o.comparison }, { token, quiet: true });
  } catch (e) {
    if (["unauthorized", "approver_required", "scope_forbids_approval"].includes(e.code)) {      // a refused token is not kept, on the page either
      trKey.forget();
      const now = $("wnk-" + id); if (now) now.value = "";
      say((e.code === "unauthorized" ? TR_REFUSED.unauthorized : e.code === "approver_required" ? "That token cannot do this: only an approval token can." : e.message) + " Enter it again.");
    } else say(e.message);
    return;
  }
  trKey.set(token); WN.refused = null;
  toast(`${row.robot.label} runs the trained model from its next goal.`);
  await loadRobots(); await loadWinners();
}

// one robot, as a picture with what drives it: a trained model with its numbers and the way back, or its own rules
function wnRobot(row) {
  const on = row.on, r = row.robot, id = r.id, c = on && on.comparison, before = on && row.models.some((m) => m.version === on.from_version);
  const past = (p) => h("li", {}, h("b", {}, p.kind === "promote" ? "Trained model put on" : "Went back"), ` ${wnWhen(p.at)}, by ${p.client}`, h("span", {}, p.reason),
    p.comparison ? h("span", {}, `${p.comparison.passes} of ${p.comparison.scenes * p.comparison.runs_per_scene} passed on ${p.comparison.set}, against ${p.comparison.baseline_passes}; from project ${p.project}, attempt ${p.attempt}`) : null);
  const back = on ? h("form", { class: "wn-back", id: "wnf-" + id, "data-winner-back": id, onsubmit: guard(async (ev) => {
    ev.preventDefault();
    const field = $("wnb-" + id);
    if (field.hidden) { WN.going = id; field.hidden = false; }
    if (!field.value.trim()) { field.focus(); throw new Error("Say why, in a few words: it is kept with the record."); }
    await api("POST", `/robots/${encodeURIComponent(id)}/promotions/back`, { reason: field.value.trim() });
    field.value = ""; WN.going = null;
    toast(`${r.label} is back on what it ran before, from its next goal.`); await loadRobots(); await loadWinners();
  }) }, h("input", { class: "w", id: "wnb-" + id, hidden: WN.going !== id, maxlength: "2000", placeholder: "Why (it is kept with the record)", "aria-label": `Why ${r.label} goes back`, "data-keep": "", "data-fk": "wnb:" + id }),
    h("button", { class: "btn", type: "submit", "data-action": "promotion-back" }, before ? "Go back to the model before" : "Go back to its rules"),
    on.project && behindObservatory() ? h("a", { class: "btn", href: `../workshop/projects/${encodeURIComponent(on.project)}` }, "How it was trained") : null) : null;
  return h("article", { class: "rl-item rl-item--tile wn-tile", "data-winner-robot": id, "data-model": on ? on.model_sha256 : "" },
    h("span", { class: "rl-pic mc-pic" }, robotPhoto(r), h("span", { class: "wn-what", "data-on": String(!!on) }, on ? "Trained model" : "Rules")),
    h("div", { class: "rl-text" }, h("b", {}, r.label), h("p", { class: "wn-line" }, on ? on.reason : "Its own rules"),
      h("p", { class: "tr-hint" }, c ? `Passed ${c.passes} of ${c.scenes * c.runs_per_scene} on the rooms kept for deciding. ${before ? "The model before" : "Its rules"} passed ${c.baseline_passes}. On it since ${wnDate(on.at)}.` : on ? `On it since ${wnDate(on.at)}.`
        : !(r.profile && r.profile.variant === "sim") ? "Not simulated: it keeps its rules." : row.models.length ? `${wnCount(row.models.length, "trained model")} saved for it, not in use.` : "No trained model fits it yet."),
      back,
      row.promotions.length ? h("details", { class: "fold", "data-winner-history": id }, h("summary", {}, icon("chev", "chev"), h("b", {}, "History")), h("ol", { class: "tr-past" }, row.promotions.map(past))) : null));
}

function renderWinners() {
  const box = $("winners-list"), kept = [...box.querySelectorAll("[data-keep]")].filter((e) => e.value !== e.defaultValue).map((e) => [e.id, e.value]);      // a repaint does not empty a field someone is filling
  const opened = [...box.querySelectorAll("details[open]")].map((e) => e.dataset.winnerHistory), on = WN.rows.filter((r) => r.on).length;
  $("winners-sum").textContent = on ? `on ${wnCount(on, "robot")}` : "none on a robot";
  keepFocus(box, () => setKids(box, WN.error ? h("p", { class: "tr-err", role: "alert", "data-winners-error": "" }, `The record of trained models did not answer: ${WN.error}`) : null, wnOfferCard(),
    WN.error ? null : S.robots.length ? h("div", { class: "rl-grid wn-robots" }, S.robots.map((r) => WN.rows.find((x) => x.robot.id === r.id) || { robot: r, on: null, models: [], promotions: [] }).sort((a, b) => !!b.on - !!a.on).map(wnRobot)) : h("div", { class: "dim" }, "No robot is set up here.")));
  for (const [id, value] of kept) { const again = $(id); if (again) again.value = value; }
  for (const id of opened) { const again = box.querySelector(`[data-winner-history="${CSS.escape(id)}"]`); if (again) again.open = true; }
  if (wnWanted() && WN.linked !== location.hash && WN.loaded) {
    WN.linked = location.hash;
    const head = $("winners-head");
    if (head.getAttribute("aria-expanded") !== "true") setOpen(head, true);      // not saved: a link is not the operator's choice of fold
    const card = $("winner-offer");
    card.scrollIntoView({ block: "start" }); card.focus({ preventScroll: true });
  }
}
window.addEventListener("hashchange", () => { if (!wnWanted()) WN.linked = null; if (WN.loaded) askProject().then(renderWinners); });      // askProject says its own failure in the card
