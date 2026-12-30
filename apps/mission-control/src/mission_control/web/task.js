"use strict";
/* What should the robot do (RFC-0061 S4): one sentence at the top of the page, read back while it is typed, then a plan that nothing has started, then the same
   plan ticked off as the robot works, and the answer in words. Every fact is the server's: POST /tasks/read, /tasks, /tasks/{id}/start and the `task` event. The
   floor the camera saw and the objects it found are each step's own `progress.looks` and `progress.seen_objects`: this page works out no geometry. Loaded before
   app.js; it uses app.js's h, $, api, S, guard, toast, setKids, keepFocus, robot, loadRuns, pressTwiceIf, startBody, mapBody, poly, toScreen and requestDraw, only
   when called. */

const TK = { task: null, readAt: 0, seq: 0, readSeq: 0, trail: [], trailRun: null, plan: null, things: null, dismissed: null, sent: false };
const TK_OPEN = ["running", "waiting", "asking"];
const TK_ICONS = {
  done: ["Done", [["circle", { cx: 11, cy: 11, r: 9 }], ["path", { d: "M7 11.3l2.8 2.7L15 8.4" }]]],
  now: ["Now", [["circle", { cx: 11, cy: 11, r: 9 }], ["circle", { cx: 11, cy: 11, r: 3.2, class: "dot" }]]],
  next: ["Next", [["circle", { cx: 11, cy: 11, r: 8.5 }]]],
  dropped: ["Dropped", [["circle", { cx: 11, cy: 11, r: 8.5 }], ["path", { d: "M7.5 11h7" }]]],
  failed: ["Did not work", [["circle", { cx: 11, cy: 11, r: 9 }], ["path", { d: "M8 8l6 6M14 8l-6 6" }]]],
};
function tkIcon(state) {
  const [title, shapes] = TK_ICONS[state] || TK_ICONS.next, ns = "http://www.w3.org/2000/svg", el = document.createElementNS(ns, "svg");
  el.setAttribute("viewBox", "0 0 22 22"); el.setAttribute("role", "img"); el.setAttribute("aria-label", title); el.setAttribute("class", "tk-ico");
  for (const [tag, attrs] of shapes) { const s = document.createElementNS(ns, tag); for (const k in attrs) s.setAttribute(k, attrs[k]); el.append(s); }
  return el;
}
const tkClock = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
const tkUpper = (s) => s.replace(/^./, (c) => c.toUpperCase());

/* --- the sentence, read back as it is typed ------------------------------------------------------------- */
async function tkRead() {
  const text = $("say").value.trim(), r = robot(), box = $("say-read"), seq = ++TK.readSeq;
  if (!text || !r) { setKids(box, "Say it in your own words. You see the plan before anything moves."); return; }
  let got;
  try { got = (await api("POST", "/tasks/read", { text, robot: r.id, ...(S.site ? { site: S.site } : {}) })).read; } catch (e) { got = { steps: [], why_not: e.message }; }
  if (seq !== TK.readSeq) return;
  if (got.model) { setKids(box, "Press Plan and I'll work out the steps. You see them before anything moves."); return; }
  if (got.why_not) { setKids(box, h("span", { class: "tk-no" }, tkUpper(got.why_not) + ".")); return; }
  setKids(box, "It will ", got.steps.flatMap((s, i) => [i ? ", then " : null, h("b", {}, s)]), ".");
}

const TK_AGAIN_MS = 10000;      // a task that runs is read again this often without an event: its end is said once, and that one read may fail
/* --- the task --------------------------------------------------------------------------------------------- */
async function loadTask() {
  const rid = S.robot, seq = ++TK.seq;
  TK.readAt = Date.now();
  if (!rid) return;
  const task = (await api("GET", `/tasks?robot=${encodeURIComponent(rid)}&limit=1`)).tasks[0] || null;
  if (S.robot !== rid || seq !== TK.seq) return;
  const now = task && ((task.id === TK.dismissed && task.ended_at) || (task.state === "stopped" && !task.started_at)) ? null : task;
  // A plan that waits for a press, read again and unchanged, is not drawn again: a new button would forget the first press of two. A changed one is, and does.
  const same = now && ["proposed", "waiting"].includes(now.state) && JSON.stringify(now) === JSON.stringify(TK.task);
  TK.task = now;
  if (!same) renderTask();
  requestDraw();
}
// The server's reply to something this page did: newer than any read under way, and only for the robot still chosen.
function tkTake(rid, task) {
  if (S.robot !== rid) return;
  TK.seq++; TK.task = task; renderTask(); requestDraw();
}
function resetTask() { TK.seq++; TK.task = null; TK.trail = []; TK.trailRun = null; TK.readSeq++; renderTask(); later("say-read", tkRead, 50); }

// What a step found and went up to: one object, or (a search for several kinds) each of them.
const tkFound = (s) => { const r = s.result || {}; return r.found || (r.object ? [{ ...r.object, area: r.area }] : []); };
function tkStep(s) {
  const r = s.result || {}, found = tkFound(s), at = (o) => o.area ? `in the ${o.area}` : `at ${o.x.toFixed(1)}, ${o.y.toFixed(1)}`;
  const note = [...found.map((o) => found.length > 1 || r.found ? `${o.kind.replace(/_/g, " ")} ${at(o)}` : at(o)), s.state === "failed" || r.state === "not_found" ? s.note || r.reason : null].filter(Boolean).join("; ");
  const said = s.state === "now" ? (s.said || []) : [];
  return h("li", { "data-step": s.state }, tkIcon(s.state), h("div", {},
    h("div", { class: "tk-say" }, s.say),
    note ? h("div", { class: "tk-note" }, note) : null,
    s.why && TK.task && TK.task.planner !== "phrases" ? h("div", { class: "tk-note" }, s.why) : null,
    said.length ? h("div", { class: "tk-said" }, said.map((d) => h("div", {}, d.text))) : null));
}
function tkSpent(t) {
  const s = t.spent, most = (t.budget || {}).usd;
  if (!s || most == null) return "";
  if (s.unknown) return ", cost not known";
  const step = t.steps.find((x) => x.state === "now" && x.run != null), run = step && tkRuns().find((x) => x.id === step.run);      // the ended steps are in `spent`, the one that runs is not yet
  const live = (run && (run.progress || {}).spend) || {}, usd = s.usd + (live.usd || 0);
  if (!usd) return "";
  return `, ${s.unpriced || live.unpriced ? "about " : ""}$${usd.toFixed(usd < 0.1 ? 3 : 2)} of at most $${most.toFixed(2)} spent`;
}
/* --- the answer of a search for several things: what it found, with a picture and a room each; what it did not find; what it took ----------------- */
const tkThing = (kind) => (KIT.plan ? KIT.plan.thingWord(kind) : String(kind).replace(/_/g, " "));
const tkCount = (n) => (n < 10 ? ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"][n] : String(n));
const tkSearched = (t) => (t && t.ended_at && t.started_at ? t.steps.filter((s) => ((s.result || {}).found || []).length) : []);
function tkHeadline(found) {
  const words = found.map((o) => tkThing(o.kind)), last = words.map((w) => w.split(" ").pop());
  if (found.length === 1) return `I found the ${words[0]}.`;
  const noun = last.every((w) => w === last[0]) ? last[0] : "thing";
  return `I found ${found.length} ${noun}${/(x|s|ch|sh)$/.test(noun) ? "es" : "s"}.`;
}
function tkFinds(t, steps) {
  const things = new Map((S.siteData ? S.siteData.objects || [] : []).concat(TK.things || []).map((o) => [o.id, o])), site = (t.run || {}).site;
  return h("ul", { class: "tk-finds", "aria-label": "What it found" }, steps.flatMap(tkFound).map((o) => {
    const kept = site && things.get(o.id), mark = () => (KIT.plan ? KIT.plan.thingMark(o.kind) : null);
    const src = kept && kept.picture ? `${API}/sites/${encodeURIComponent(site)}/objects/${encodeURIComponent(o.id)}/picture?v=${kept.picture.slice(0, 12)}${S.token ? "&token=" + encodeURIComponent(S.token) : ""}` : null;
    return h("li", { "data-found": o.id }, h("span", { class: "tk-face" }, src ? h("img", { alt: "", src, onerror: (e) => e.target.replaceWith(mark() || "") }) : mark()),
      h("span", {}, h("b", {}, tkUpper(tkThing(o.kind))), h("small", {}, o.area ? tkUpper(o.area) : `At ${o.x.toFixed(1)}, ${o.y.toFixed(1)}`)));
  }));
}
function tkMissing(steps) {
  return steps.filter((s) => (s.result.missing || []).length).map((s) => {
    const why = s.result.reason || s.note || "", looked = /looked from (\d+) places?/.exec(why), saw = /saw (\d+)%/.exec(why), lost = /(\d+) places? could not be reached/.exec(why);
    const line = [[looked ? `I looked from ${looked[1]} place${looked[1] === "1" ? "" : "s"}` : null, saw ? `${looked ? "" : "I "}saw ${saw[1]}% of the floor` : null].filter(Boolean).join(" and "), lost ? `${tkCount(+lost[1])} place${lost[1] === "1" ? "" : "s"} I could not reach` : null].filter(Boolean);
    return h("ul", { class: "tk-missing", "aria-label": "What it did not find" }, s.result.missing.map((kind, i) => {
      const mark = KIT.plan ? KIT.plan.thingMark(kind) : null;
      if (mark) mark.classList.add("gone");
      return h("li", {}, mark, h("span", {}, h("b", {}, `No ${tkThing(kind)}`), i === 0 && line.length ? h("small", {}, line.join(". ") + ".") : null));
    }));
  });
}
function tkTook(t) {
  const s = Math.max(0, t.ended_at - t.started_at), looks = tkRuns().reduce((n, x) => n + (((x.progress || {}).looks) || []).length, 0), c = t.spent || {};
  const cost = c.unknown ? "cost not known" : c.usd ? `${c.unpriced ? "about " : ""}$${c.usd.toFixed(c.usd < 0.1 ? 3 : 2)}` : null;
  return h("div", { class: "tk-meta", id: "task-meta" }, [s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`, looks ? plural(looks, "picture") : null, cost].filter(Boolean).join(" · "));
}
function tkAgain(t, steps) {
  const gone = [...new Set(steps.flatMap((s) => s.result.missing || []))], plan = TK.plan && TK.plan.task === t.id ? TK.plan : null, watch = plan && plan.watch ? obsHref(S.observatory, plan.watch) : null;
  const one = gone.length === 1 ? tkThing(gone[0]).split(" ") : [];
  return [watch ? h("a", { class: "btn", href: watch, "data-action": "task-watch" }, "Watch it again") : null,
    gone.length ? h("button", { class: "btn", type: "button", "data-action": "task-again", onclick: () => {
      $("say").value = `Find ${listOf(gone.map((k) => "the " + k.replace(/_/g, " ")))}.`; later("say-read", tkRead, 50);
      if (robot() && !mcUp(robot())) openWhere(); else $("say").focus();       // it is not started: where it should run comes first, and what was asked waits in the box
    } }, `Look again for ${one.length === 2 ? one[0] : one.length ? "the " + one.join(" ") : "the rest"}`) : null];
}
// The ended run on its world's floor plan, and the pictures of what it found: asked once for each task.
async function tkLoadPlan(t) {
  const steps = tkSearched(t), last = steps.length && [...steps].reverse().find((s) => s.run != null);
  if (!last || (TK.plan && TK.plan.task === t.id)) return;
  TK.plan = { task: t.id };
  const site = (t.run || {}).site, [plan, things] = await Promise.all([api("GET", `/goal-runs/${last.run}/plan`, undefined, { quiet: true }).catch(() => null), site ? api("GET", `/sites/${encodeURIComponent(site)}/objects`, undefined, { quiet: true }).catch(() => null) : null]);
  if (!TK.task || TK.task.id !== t.id) { TK.plan = null; return; }
  TK.things = things ? things.objects : [];
  TK.plan = { task: t.id, ...(plan || {}) };
  renderTask(); renderMission();
}
const tkPlan = () => { const p = TK.plan, t = TK.task; return p && t && p.task === t.id && KIT.plan && (p.scene || p.route) ? p : null; };
function tkPaintPlan(box) {
  const p = tkPlan(), w = Math.round(box.clientWidth), hh = Math.round(box.clientHeight), key = [p.task, w, hh].join(" ");
  if (box.dataset.drawn === key || !w || !hh) return;
  const svg = KIT.plan.floorPlan(p.scene, { route: p.route, things: p.found, names: w >= 600, width: w, height: hh, pad: w >= 600 ? 26 : 14, label: "The floor from above, with the route it drove and what it found" });
  box.dataset.drawn = key;
  box.replaceChildren(...(svg ? [svg] : []));
}

const tkSteps = (t) => h("ol", { class: "tk-steps" }, t.steps.map(tkStep));
function tkMeta(t) {
  if (!t.started_at) return null;
  const s = (t.ended_at || nowS()) - t.started_at, looks = tkRuns().reduce((n, x) => n + (((x.progress || {}).looks) || []).length, 0);
  return h("div", { class: "tk-meta", id: "task-meta" }, tkClock(Math.max(0, s)) + (looks ? `, ${plural(looks, "picture")} looked at` : "") + tkSpent(t));
}
function tkStart(t, words) {
  const b = h("button", { class: "btn primary", type: "button", "data-action": "task-start", "data-fk": "task-start", "data-needs-fresh": "1" }, words);
  const step = t.steps.find((s) => s.state === "now") || t.steps.find((s) => s.state === "next");
  return pressTwiceIf(b, () => t.confirm_each || !!(robot() || {}).real, async () => {
    const now = robot();
    if (!now || now.id !== t.robot) throw new Error("This was planned for another robot: plan it again.");
    b.disabled = true;
    try { tkTake(t.robot, (await api("POST", `/tasks/${t.id}/start`, { step: step && step.id })).task); }
    catch (e) { loadTask().catch(() => {}); throw e; }        // refused: show the task as it is, not as this button remembers it
  });
}
function renderTask() {
  const box = $("task"), t = TK.task, typed = $("task-reply") ? $("task-reply").value : "", note = $("task-status");
  const words = !t ? "" : t.state === "asking" ? t.asked.question : t.state === "waiting" ? "The robot waits for your yes" : t.state === "running" ? "Working on it: " + ((t.steps.find((s) => s.state === "now") || {}).say || "") : t.state === "proposed" ? (t.thinking ? "Working out the steps" : "The plan is ready") : t.answer;
  if (note.textContent !== words) note.textContent = words;       // what a screen reader says: a change of state, never the clock
  keepFocus(box, () => {
    if (robot()) { paintHello(robot()); paintLine(robot()); }
    if (!t) { delete box.dataset.state; setKids(box); return; }
    const next = t.steps.find((s) => s.state === "now") || t.steps.find((s) => s.state === "next");
    const answer = (words) => guard(async () => {
      if (!words) { $("task-reply").focus(); throw new Error("Type an answer first."); }
      const got = (await api("POST", `/tasks/${t.id}/answer`, { answer: words })).task;
      if ($("task-reply")) $("task-reply").value = "";
      tkTake(t.robot, got);
    });
    const drop = (words) => h("button", { class: "btn", type: "button", "data-action": "task-drop", onclick: guard(async () => {
      if (!t.ended_at) await api("POST", `/tasks/${t.id}/stop`, {});
      TK.dismissed = t.id;           // only once it is over: a task that could not be stopped stays in sight
      TK.seq++; TK.task = null; TK.trail = []; $("say").value = ""; renderTask(); requestDraw(); tkRead(); $("say").focus();
    }) }, words);
    box.dataset.state = t.state === "proposed" && t.thinking ? "thinking" : t.state;        // answered, and the plan is not made yet: there is nothing to start
    const said = h("div", { class: "mc-you", id: "task-said" }, t.text);
    if (t.state === "proposed" && t.thinking) setKids(box, said, h("h3", {}, "Working out the steps"), h("div", { class: "tk-meta" }, "Nothing moves before you have seen the plan."), h("div", { class: "row" }, drop("Not this")));
    else if (t.state === "proposed") setKids(box, said, h("h3", {}, "The plan"),
      h("div", { class: "tk-meta" }, t.confirm_each ? "The robot is real: it asks you before every step." : "One Start runs all of it. STOP ends it at any moment.",
        !t.confirm_each && t.run && t.run.start_pose ? ` It is first placed at ${t.run.start_pose.x.toFixed(1)}, ${t.run.start_pose.y.toFixed(1)}.` : null),
      tkSteps(t), h("div", { class: "row" }, tkStart(t, t.confirm_each ? "Start step 1" : "Start"), drop("Not this")));
    else if (t.state === "asking") setKids(box, said, h("h3", {}, t.asked.question), h("div", { class: "tk-meta" }, t.started_at ? "The robot stands still until you answer." : "Nothing moves before you have answered and seen the plan."),
      t.asked.options.length ? h("div", { class: "row tk-options" }, t.asked.options.map((o) => h("button", { class: "btn", type: "button", "data-action": "task-option", onclick: answer(o) }, o))) : null,
      h("form", { class: "askbox tk-reply", onsubmit: (e) => { e.preventDefault(); answer($("task-reply").value.trim())(); } },
        h("input", { id: "task-reply", "data-fk": "task-reply", type: "text", autocomplete: "off", "aria-label": "Your answer", placeholder: t.asked.options.length ? "Or say it yourself" : "Your answer" }), h("button", { class: "btn primary", type: "submit" }, "Answer")),
      t.steps.length ? tkSteps(t) : null, t.started_at ? null : h("div", { class: "row" }, drop("Not this")));
    else if (t.state === "waiting") setKids(box, said, h("h3", {}, "Next step?"), h("div", { class: "tk-meta" }, "The robot stands still until you say yes."),
      tkSteps(t), h("div", { class: "row" }, tkStart(t, `Yes, ${next ? next.say : "go on"}`)));
    else if (t.state === "running") setKids(box, said, h("h3", {}, t.thinking ? "Thinking about the next step" : "Working on it"), tkMeta(t), tkSteps(t));
    else if (tkSearched(t).length) {
      const steps = tkSearched(t);
      setKids(box, said, h("p", { class: "tk-answer", id: "task-answer" }, tkHeadline(steps.flatMap(tkFound))), tkFinds(t, steps), tkMissing(steps), tkTook(t),
        h("div", { class: "row" }, tkAgain(t, steps)),
        h("details", { class: "fold tk-how", "data-fk": "task-how" }, h("summary", {}, "How it went"), h("div", { class: "foldbody" }, h("p", {}, t.answer), tkSteps(t))),
        h("div", { class: "row" }, drop("Ask for something else")));
      tkLoadPlan(t);
    } else setKids(box, said, h("p", { class: "tk-answer", id: "task-answer" }, t.answer), t.started_at ? tkMeta(t) : h("div", { class: "tk-meta" }, "Nothing moved."),
      t.steps.length ? tkSteps(t) : null, h("div", { class: "row" }, drop("Ask for something else")));
  });
  if (typed && $("task-reply")) $("task-reply").value = typed;
  applyFreshness();
}

// What the request may cost. Sent before the robot's own answer about it was here, it asks: what was set last time is never put back to the default by being quick.
async function tkLimit(r) {
  const el = $("say-spend");
  if (el.dataset.robot !== r.id) { const got = await api("GET", `/robots/${encodeURIComponent(r.id)}/tools`); el.dataset.robot = r.id; el.value = got.spend_usd.toFixed(2); }
  if (el.value.trim() === "" || !(Number(el.value) >= 0)) { el.focus(); throw new Error("Say the most it may cost, in dollars: 0 or more."); }
  return Number(el.value);
}

/* --- on the map ------------------------------------------------------------------------------------------- */
const tkRuns = () => (TK.task ? TK.task.steps.filter((s) => s.run).map((s) => S.runs.find((x) => x.id === s.run)).filter(Boolean) : []);
// The task's own poses are on the world when its first step was placed there: the steps after it carry on from where the robot believes it is.
const tkPlaced = () => !!(TK.task && TK.task.run && TK.task.run.start_pose && tkRuns().length);
function tkFollow(e) {
  const p = e.progress && e.progress.pose, t = TK.task;
  if (!p || !t || e.robot !== S.robot || !t.steps.some((s) => s.run === e.goal_run)) return;
  const last = TK.trail[TK.trail.length - 1];
  if (!last || Math.hypot(p.x - last[0], p.y - last[1]) > 0.03) TK.trail.push([p.x, p.y]);
  const run = S.runs.find((x) => x.id === e.goal_run);
  if (run) run.progress = e.progress;
}
const TK_HUES = { red: "--status-error", green: "--data-object", blue: "--data-belief", yellow: "--status-live" };
// What a navigator reports is drawn if it can be; a point it sent wrong never takes the map down with it.
function tkPaint(paint, ctx, col) { ctx.save(); try { paint(ctx, col); } catch (e) { console.warn("not drawn:", e.message); } ctx.restore(); }
function tkPaintFloor(ctx, col) {
  if (!tkPlaced()) return;
  const shapes = new Path2D();
  for (const x of tkRuns()) for (const o of ((x.progress || {}).looks || [])) {
    o.forEach((p, i) => { const [sx, sy] = toScreen(p[0], p[1]); if (i) shapes.lineTo(sx, sy); else shapes.moveTo(sx, sy); });
    shapes.closePath();
  }
  ctx.save(); ctx.globalAlpha = 0.28; ctx.fillStyle = col("--data-object"); ctx.fill(shapes, "nonzero"); ctx.restore();
}
function tkPaintFound(ctx, col) {
  if (!tkPlaced()) return;
  ctx.save();
  if (TK.trail.length > 1) {
    ctx.strokeStyle = col("--data-belief"); ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.setLineDash([1, 7]); poly(ctx, TK.trail, true); ctx.stroke(); ctx.setLineDash([]);
  }
  const hits = TK.task.steps.flatMap(tkFound), all = tkRuns().flatMap((x) => (x.progress || {}).seen_objects || []);
  const others = all.filter((o, i) => !hits.some((k) => k.kind === o.kind) && all.findIndex((q) => q.kind === o.kind && Math.hypot(q.x - o.x, q.y - o.y) < 0.3) === i);
  ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.lineJoin = "round";
  for (const [o, hit] of [...others.map((q) => [q, false]), ...hits.map((q) => [q, true])]) {
    const [sx, sy] = toScreen(o.x, o.y), words = o.kind.replace(/_/g, " "), hue = TK_HUES[words.split(" ")[0]] || "--data-object";
    ctx.fillStyle = col(hue); ctx.fillRect(sx - 6, sy - 6, 12, 12); ctx.strokeStyle = col("--scene-bg"); ctx.lineWidth = 1.5; ctx.strokeRect(sx - 6, sy - 6, 12, 12);
    if (hit) { ctx.strokeStyle = col("--text-1"); ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(sx, sy, 17, 0, 7); ctx.stroke(); }
    ctx.font = `${hit ? "600 14px" : "12px"} ${col("--font-ui")}`; ctx.lineWidth = 4; ctx.strokeStyle = col("--scene-bg");
    const y = sy + (hit ? 30 : 17); ctx.strokeText(words, sx, y); ctx.fillStyle = col(hit ? "--text-1" : "--text-2"); ctx.fillText(words, sx, y);
  }
  ctx.restore();
}
// Where the last step left the robot, once its run has ended: the robot's own pose is in its odometry frame again, so the map would not show it at all.
const tkRest = () => { const t = TK.task; return t && tkPlaced() && !TK_OPEN.includes(t.state) ? ([...t.steps].reverse().find((s) => (s.result || {}).pose) || { result: {} }).result.pose || null : null; };

function wireTask() {
  $("say").addEventListener("input", () => later("say-read", tkRead, 250));
  $("say").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("say-go").click(); } });
  $("say-go").addEventListener("click", guard(async () => {
    const r = robot(), text = $("say").value.trim();
    if (!r) throw new Error("Choose a robot first.");
    if (!text) { $("say").focus(); throw new Error("Say what the robot should do."); }
    if (TK.sent) return;
    TK.sent = true; $("say-go").disabled = true; $("say-go").textContent = "Planning";       // a language model may take some seconds
    try {
      const m = mapBody(), spend = await tkLimit(r);
      const t = (await api("POST", "/tasks", { text, robot: r.id, spend_usd: spend, ...(S.site ? { site: S.site } : {}), ...startBody(), ...(m.map_mode === "live" ? {} : m) })).task;
      if (S.robot !== r.id) return;
      TK.seq++; TK.task = t; TK.trail = []; $("say").value = ""; tkRead(); renderTask(); requestDraw();       // what was said stands over the plan now
    } finally { TK.sent = false; $("say-go").disabled = !!robot() && !mcUp(robot()); $("say-go").textContent = "Plan"; }
  }));
  setInterval(() => { const t = TK.task, m = $("task-meta"); if (t && t.state === "running" && m) m.replaceWith(tkMeta(t)); if (t && t.state === "running" && Date.now() - TK.readAt > TK_AGAIN_MS) loadTask().catch(() => {}); }, 1000);
}
