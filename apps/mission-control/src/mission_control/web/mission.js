"use strict";
/* Mission Control's two screens (RFC-0063 section 12): the robots as pictures, and one robot at work: what it was asked at the left, what it does at the right.
   #mission/<robot> is a robot at work and #mission/<robot>/<panel> the same with a panel in the conversation's place, so the map beside it can still be tapped;
   #models, #training and #events are the panels that are no single robot's. Loaded before app.js; it uses app.js's names only when called. */

const MC_PANELS = {        // panel -> its name, its sections, the view it needs
  details: ["About this robot", ["robots", "mc-links"]],
  drive: ["Drive it by hand", ["goal-panel", "runs", "library"], "map"],
  drives: ["Its drives", ["runs", "robot-runs"], "map"],
  places: ["Rooms and maps", ["areas", "maps"], "map"],
  earlier: ["Earlier requests", ["earlier"]],
  models: ["Trained models", ["winners"]],
  training: ["Training requests", ["training"]],
  events: ["Events", ["log"]],
};
const MC = { view: null, live: null, shown: null, kit: null, tools: {}, open: {}, pics: new Map(), line: Promise.resolve(), started: {}, where: null, panel: null };

function mcPlace() {
  if (route()) return { page: "robot", id: routeId() };
  const m = /^#mission\/([^/]+)(?:\/([a-z]+))?$/.exec(location.hash);
  if (m && m[2] === "things") return { page: "things", id: decodeURIComponent(m[1]) };
  if (m) return { page: "mission", id: decodeURIComponent(m[1]), panel: MC_PANELS[m[2]] ? m[2] : null };
  const shared = /^#training(?:\/|$)/.test(location.hash) ? "training" : /^#models?(?:\/|$)/.test(location.hash) ? "models" : location.hash === "#events" ? "events" : null;
  return shared ? { page: "shared", panel: shared } : { page: "fleet" };
}
const missionOf = (id, panel) => "#mission/" + encodeURIComponent(id) + (panel ? "/" + panel : "");
function goPanel(panel) { const at = mcPlace(); if ((at.page === "mission" || at.page === "things") && at.panel !== panel) location.hash = missionOf(at.id, panel); }

/* --- what a robot is doing, in two words. What needs a person comes first, then what is wrong; "Ready" is only what is left --------------------- */
const MC_BRINGING = ["starting", "placing"];
function mcState(r) {
  const open = MC.open[r.id], fr = freshOf(r), env = r.environments ? r.environment_state : "up", holder = (r.lock || {}).holder;
  const bad = S.alarms.filter((x) => x.robot === r.id && nowS() - x.at <= ALARM_WINDOW_S && SEV.indexOf(x.a.severity) >= SEV.indexOf("major"));
  if (env === "unreachable") return ["offline", "Its host does not answer"];
  if (env === "failed") return ["error", "Did not start"];
  if (MC_BRINGING.includes(env)) return ["live", "Starting"];
  if (env === "down") return ["offline", "Not started"];
  if (fr === "offline") return ["offline", "Not answering"];
  if (bad.length) return ["error", "Alarm: " + bad[bad.length - 1].a.anomaly.replace(/_/g, " ")];
  if (fr === "stale") return ["stale", "Its state is old"];
  if (open && open.state === "waiting") return ["warn", "Waits for your yes"];
  if (open && open.state === "asking") return ["warn", "Asks you something"];
  if (drivenBad(r)) return ["warn", "Someone else drives it"];
  if (r.goal_run || (open && open.state === "running")) return ["live", "Driving"];
  return holder ? ["info", `Held by ${holder}`] : ["ok", "Ready"];
}
const mcUp = (r) => !r.environments || r.environment_state === "up";
const mcWhere = (r) => (!r.environments ? (r.real ? "The real robot" : "") : !r.environment ? "" : r.environment === "real" ? `The real robot${r.site ? ", " + placeName(r.site) : ""}`
  : r.environment_world ? `In ${worldName(r.id, r.environment_world)}, simulator` : mcUp(r) ? "In the simulator" : "");

// the requests that are not over, of every robot: one that waits for a yes is said on every page
async function loadOpenTasks() {
  const open = {};
  for (const t of (await api("GET", "/tasks?limit=50")).tasks) if (!(t.robot in open)) open[t.robot] = TK_OPEN.includes(t.state) ? t : null;
  MC.open = open;
  renderMission();
}
function paintElsewhere(at) {
  const box = $("elsewhere"), want = at.page === "fleet" ? [] : S.robots.filter((r) => r.id !== (at.page === "mission" ? at.id : null) && MC.open[r.id] && ["waiting", "asking"].includes(MC.open[r.id].state));
  syncKids(box, ...want.map((r) => h("a", { class: "chip mc-asks", href: missionOf(r.id), "data-robot": r.id }, `${r.label} ${MC.open[r.id].state === "waiting" ? "waits for your yes" : "asks you something"}`)));
}

/* --- pictures of worlds: drawn here from the world's own file, one at a time ------------------------------------------------------------------- */
function kit3d() { return MC.kit ||= import(new URL("lib/worldview.js", document.baseURI).href).catch((e) => { MC.kit = null; throw e; }); }
function worldPicture(rid, world, cls) {
  const img = h("img", { class: cls || "", alt: "", "data-world": world });
  if (MC.pics.has(world)) { if (MC.pics.get(world)) img.src = MC.pics.get(world); return img; }
  if (!MC.pics.has(world)) {
    MC.pics.set(world, null);
    MC.line = MC.line.then(async () => {
      const [kit, got] = await Promise.all([kit3d(), api("GET", `/robots/${encodeURIComponent(rid)}/worlds/${encodeURIComponent(world)}/scene`, undefined, { quiet: true })]);
      const url = kit.picture(got.scene, 480, 300);
      MC.pics.set(world, url);
      for (const e of document.querySelectorAll(`img[data-world="${CSS.escape(world)}"]`)) e.src = url;
    }).catch(() => { /* a world whose file cannot be read keeps its name and an empty ground */ });
  }
  return img;
}
const robotPhoto = (r) => (r.image ? h("img", { class: "mc-bot", src: `${API}/robots/${encodeURIComponent(r.id)}/image${S.token ? "?token=" + encodeURIComponent(S.token) : ""}`, alt: "" }) : h("span", { class: "mc-letters", "aria-hidden": "true" }, (r.label || r.id).slice(0, 2).toUpperCase()));

/* --- the robots ------------------------------------------------------------------------------------------------------------------------------------ */
function mark(status, word) { return h("span", { class: "rl-state", "data-status": status }, h("span", { class: "ui-glyph", "aria-hidden": "true" }, KIT.status ? KIT.status.glyph(status) : ""), word); }
function mcSenses(r) {
  const P = KIT.senses, look = P ? P.SENSE_LOOK : {}, seen = new Map();
  for (const k of r.senses || []) if (look[k] && !seen.has(look[k][1])) seen.set(look[k][1], { kind: look[k][0], word: look[k][1] });
  return seen.size ? P.kindWords([...seen.values()].sort((a, b) => P.KINDS.indexOf(a.kind) - P.KINDS.indexOf(b.kind))) : null;
}
function renderFleet() {
  const box = $("fleet-list");
  const tiles = S.robots.map((r) => {
    const [status, word] = mcState(r), w = r.environment_world;
    return h("a", { class: "rl-item rl-item--tile", href: missionOf(r.id), "data-item": r.id },
      h("span", { class: "rl-pic mc-pic" }, robotPhoto(r), w ? worldPicture(r.id, w, "mc-inset") : null, mark(status, word)),
      h("span", { class: "rl-text" }, h("b", null, r.label, r.real ? " " : null, realBadge(r)), h("span", { class: "rl-line mc-model" }, [r.model !== r.label ? r.model : null, mcWhere(r)].filter(Boolean).join(" · ") || r.id),
        r.does ? h("span", { class: "rl-line mc-does" }, r.does) : null, mcSenses(r)));
  });
  if (!tiles.length) { syncKids(box, S.ready ? h("div", { class: "rl-empty" }, h("b", null, "No robots here yet"), h("p", null, "Name one in this machine's installation file.")) : null); return; }
  let grid = box.firstElementChild;
  if (!grid || !grid.classList.contains("rl-grid")) { grid = h("div", { class: "rl-grid", role: "list" }); box.replaceChildren(grid); }
  syncKids(grid, ...tiles.map((t) => h("div", { role: "listitem" }, t)));
}

/* --- one robot at work ---------------------------------------------------------------------------------------------------------------------------- */
function paintSide(at) {
  const side = $("mc-side"), p = at.panel && MC_PANELS[at.panel], key = at.page + "/" + (at.id || "") + "/" + (at.panel || "");
  $("ask").hidden = !!p; side.hidden = !p;
  if (MC.panel === key) return;
  MC.panel = key;
  if (!p) return;
  $("mc-side-name").textContent = p[0];
  $("mc-side-back").href = at.page === "mission" ? missionOf(at.id) : "#";
  $("mc-side-back").textContent = at.page === "mission" ? "Back to the conversation" : "Back to the robots";
  for (const s of side.querySelectorAll(":scope > section")) s.hidden = !p[1].includes(s.id);
  for (const id of p[1]) { const head = $(id + "-head"); if (head && head.dataset.collapse) setOpen(head, true); }
  if (at.panel === "drive") { $("g-manual").open = true; if (S.robot === at.id) guard(loadMapChoices)(); }        // a map may have been stored since the robot was chosen
  if (p[2]) MC.view = p[2];
  if (at.panel === "earlier") guard(loadEarlier)();
  side.scrollTop = 0;
}
async function loadEarlier() {
  const id = S.robot, tasks = (await api("GET", `/tasks?robot=${encodeURIComponent(id)}&limit=30`)).tasks;
  if (S.robot !== id) return;
  setKids($("earlier-list"), tasks.length ? tasks.map((t) => h("details", { class: "fold mc-old", "data-task": t.id },
    h("summary", null, h("b", null, t.text), h("span", { class: "sum" }, new Date(t.created_at * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))),
    h("div", { class: "foldbody" }, h("p", null, t.answer || { proposed: "Planned, not started.", waiting: "It waits for your yes.", asking: "It asks you something." }[t.state] || "It is working on it."),
      t.steps.length ? tkSteps(t) : null,
      h("button", { class: "btn sm", type: "button", onclick: () => { $("say").value = t.text; location.hash = missionOf(id); later("say-read", tkRead, 50); $("say").focus(); } }, "Ask this again")))) : h("p", { class: "dim" }, "Nothing was asked of this robot yet."));
}
function paintLinks(r) {
  const row = (href, name, line) => h("a", { class: "mc-row", href }, h("b", null, name), h("span", null, line));
  syncKids($("mc-links"), row(missionOf(r.id, "things"), "My place", "What it has seen here: correct it, name it, forget it"), row(missionOf(r.id, "drive"), "Drive it by hand", "A point, an area or a thing you choose; saved goals"), row(missionOf(r.id, "places"), "Rooms and maps", "Draw a room, keep a map"),
    row(missionOf(r.id, "drives"), "Its drives", "What it did, and each drive in the Observatory"), row(missionOf(r.id, "models"), "Trained models", "Put one on a simulated robot, or take it off"),
    row(hashOf(r.id), "Its page", "Sensors, camera, body, settings, calibration"), row(missionOf(r.id, "events"), "Events", "Everything Mission Control heard"));
}

const TOOL_WORDS = { find: "find a thing", go_to_area: "go to a room", go_to: "go to a point", go_to_object: "go to a thing you named", explore: "explore", inventory: "list what is here" };
async function loadTools(id) {
  const r = S.robots.find((x) => x.id === id), key = r && `${r.site}/${r.environment_world}`;
  if (!r || (MC.tools[id] && MC.tools[id].key === key)) return;
  MC.tools[id] = { key };
  try { MC.tools[id] = { key, ...(await api("GET", `/robots/${encodeURIComponent(id)}/tools`, undefined, { quiet: true })) }; } catch (e) { delete MC.tools[id]; return; }
  if (S.robot === id) renderMission();
}
const listOf = (words, last = "and") => (words.length < 2 ? words.join("") : words.slice(0, -1).join(", ") + ` ${last} ` + words[words.length - 1]);
function paintHello(r) {
  const T = MC.tools[r.id], up = mcUp(r), kinds = ((T && T.kinds) || []).map((k) => k.replace(/_/g, " ")), box = $("mc-hello"), can = T && T.tools ? T.tools.map((t) => TOOL_WORDS[t] || t) : null;
  if (TK.task) { syncKids(box); return; }
  if (!up) {
    const starting = MC_BRINGING.includes(r.environment_state);
    syncKids(box, h("p", null, starting ? "I'm on my way." : r.environment_state === "unreachable" ? "I can't be started now: the service that starts me does not answer." : "I'm not started. Choose where I should run, then tell me what to do."),
      starting || r.environment_state === "unreachable" ? null : h("button", { class: "btn primary sm", type: "button", id: "mc-choose", onclick: () => openWhere() }, "Choose where it runs"));
    return;
  }
  const tries = !T || !T.tools ? [] : [T.tools.includes("find") && kinds.length ? `Find the ${kinds[0]}` : null, T.tools.includes("go_to_area") && T.areas.length ? `Go to the ${T.areas[T.areas.length - 1].toLowerCase()}` : null, T.tools.includes("explore") ? "Explore" : null].filter(Boolean);
  syncKids(box, h("p", null, !can ? "Tell me what to do." : can.length ? `I can ${listOf(can, "or")}. I can't carry, open or press anything.` : "I have no navigator, so I can't take a request."),
    kinds.length ? h("p", { class: "dim" }, `I can find: ${listOf(kinds)}.`) : null,
    tries.length ? h("div", { class: "row" }, tries.map((w) => h("button", { class: "mc-chip mc-try", type: "button", onclick: (ev) => { $("say").value = ev.currentTarget.textContent; tkRead(); $("say").focus(); } }, w))) : null);
}
function paintLine(r) {
  const T = MC.tools[r.id], n = T && T.tools ? T.tools.length : 0, chip = $("mc-tools"), up = mcUp(r), say = $("say");
  chip.hidden = !n; chip.textContent = plural(n, "tool");
  $("mc-model").textContent = T && T.tools ? (T.model ? `${T.model}, when it is needed` : "no language model") : "";
  $("mc-model").title = $("mc-model").textContent;
  syncKids($("mc-tool-list"), T && T.tools && T.model ? h("div", null, h("b", null, "Language model"), h("code", null, T.model)) : null, ...((T && T.tools) || []).map((t) => h("div", null, h("b", null, tkUpper(TOOL_WORDS[t] || t)), h("code", null, t))));
  const spend = $("say-spend");
  spend.closest("label").hidden = !(T && T.tools && (T.model || T.sees));        // nothing it could spend on: nothing to set
  if (T && T.spend_usd != null && spend.dataset.robot !== r.id) { spend.dataset.robot = r.id; spend.value = T.spend_usd.toFixed(2); }       // what this robot's last request was given, once
  $("mc-earlier").href = missionOf(r.id, "earlier");
  if (say.disabled === up) { say.disabled = !up; $("say-go").disabled = !up || TK.sent; }
  const ph = up ? "What should the robot do?" : "Start the robot first";
  const asks = `What should ${r.label} do?`;
  if ($("say").getAttribute("aria-label") !== asks) $("say").setAttribute("aria-label", asks);
  if (say.placeholder !== ph) say.placeholder = ph;
}
// while its host service starts it: the service's own words, and since when; a start that failed says why, and can be tried again
function paintLive(r) {
  const st = r.environment_state, box = $("mc-live");
  if (!r.environments || !(MC_BRINGING.includes(st) || st === "failed")) { delete MC.started[r.id]; syncKids(box); return; }
  if (st === "failed") {
    syncKids(box, h("div", { class: "mc-stat bad", role: "alert" }, h("span", null, h("b", null, "It did not start"), h("small", null, r.environment_reason || r.offline_reason || "Its host service gave no reason.")),
      h("button", { class: "btn sm", type: "button", id: "mc-again", onclick: guard(() => { const x = robot(); return chooseEnvironment(x.id, null, true, x.environment === "real" ? null : x.environment_world || (MC.asked || {})[x.id] || chosenWorld(x.id)); }) }, "Try again")));
    return;
  }
  const since = (MC.started[r.id] ||= Date.now()), p = r.environment_progress;
  syncKids(box, h("div", { class: "mc-stat" }, h("i", { class: "mc-beat", "aria-hidden": "true" }), h("span", null, h("b", null, p ? tkUpper(p.phase) : st === "placing" ? "Putting the robot at its start" : "Starting"), h("small", null, `${p && p.try ? `try ${p.try} of ${p.of}, ` : ""}${Math.round((Date.now() - since) / 1000)} s`))));
}

// the view: the world in 3D with the robot in it, the map one can tap, or, before it runs anywhere, the robot
function paintView(r) {
  const scene = S.scene && S.scene.scene, placing = r.environment_state === "placing" && scene, idle = r.environments && !mcUp(r) && !placing, panelNeedsMap = MC.view === "map" && !$("mc-side").hidden;
  const reading = r.environments && !idle && !S.scene && MC.view !== "map";       // up, and its world not read yet: the robot stays, not an empty map
  const plan = $("mc-side").hidden && (MC.view === "plan" || !MC.view) && !!tkPlan();       // a search that ended: its floor plan, with the route and what it found
  const view = plan ? "plan" : (idle || reading) && !panelNeedsMap ? "photo" : scene && MC.view !== "map" && !MC.no3d ? "above" : "map";
  $("mc-photo").hidden = view !== "photo"; $("mc-3d").hidden = view !== "above"; $("mapcard").hidden = view !== "map"; $("mc-plan").hidden = view !== "plan";
  $("mc-switch").hidden = idle || view === "photo" || !scene || MC.no3d;
  $("mc-switch").querySelector("[data-mview=plan]").hidden = !tkPlan();
  for (const b of $("mc-switch").children) b.setAttribute("aria-pressed", String(b.dataset.mview === view));
  if (view === "plan") { tkPaintPlan($("mc-plan")); return; }
  if (view === "photo") { syncKids($("mc-photo"), robotPhoto(r)); return; }
  if (view === "map") { requestDraw(); return; }
  const key = r.id + " " + S.scene.scene_id, spot = robotSpot(r);
  const note = `${spot.known ? "" : "The orange mark is where it started. "}${scene.terrain ? "The hills are drawn roughly. " : ""}Drag to turn it.`;
  if ($("mc-3d-note").textContent !== note) $("mc-3d-note").textContent = note;
  if (MC.shown === key) { if (MC.live) MC.live.robot(spot.at); return; }
  MC.shown = key;
  kit3d().then((kit) => {
    if (MC.shown !== key) return;
    MC.live ||= kit.live($("mc-3d"));
    MC.live.show(scene, spot.at);
  }).catch((e) => { MC.no3d = true; MC.shown = null; console.warn("no 3D view:", e.message); renderMission(); });       // no WebGL here: the map is what there is
}
// Where the robot stands in its world, only when its own word can be put there (sceneAligned); else where it was started.
function robotSpot(r) {
  const p = (sceneAligned(r) && poseOf(r)) || tkRest(), s = S.scene.spawn, list = Array.isArray(s) ? s : s ? [s.x, s.y, s.yaw] : null;
  return p ? { at: [p.x, p.y, p.yaw || 0], known: true } : { at: list, known: !list };
}

function renderMission() {
  const at = mcPlace(), mission = at.page === "mission", shared = at.page === "shared";
  $("fleet").hidden = at.page !== "fleet";
  $("mission").hidden = !(mission || shared);
  $("mission").classList.toggle("alone", shared);
  $("mission").classList.toggle("tiles", shared && at.panel === "models");
  $("mc-show").hidden = shared;
  const things = at.page === "things";
  $("place").hidden = !things;
  document.body.classList.toggle("on-mission", mission);
  document.body.classList.toggle("on-place", things);
  document.body.classList.toggle("on-fleet", at.page === "fleet" || shared || things);
  $("stop-robot").hidden = !(mission || things || at.page === "robot");
  $("rp-crumbs").hidden = !(mission || things || at.page === "robot");
  const crumb = shared ? MC_PANELS[at.panel][0] : things ? "My place" : "";
  $("mc-crumb").hidden = !crumb;
  if (at.page === "fleet") $("rp-back").setAttribute("aria-current", "page"); else $("rp-back").removeAttribute("aria-current");
  if (crumb && $("mc-crumb").textContent !== "/" + crumb) setKids($("mc-crumb"), [h("span", { class: "ui-crumbs-sep", "aria-hidden": "true" }, "/"), h("b", null, crumb)]);
  const title = document.querySelector("h1.sr"), here = mission && S.robots.find((x) => x.id === at.id), name = here ? `${here.label}, ${mcState(here)[1]}` : shared ? MC_PANELS[at.panel][0] : things ? "My place" : "Robots";
  if (title.textContent !== name) title.textContent = name;        // the page's heading for a reader that does not see it
  if (mission || things) paintPicker(at.id);
  paintElsewhere(at);
  if (MC.where && !mission) closeWhere();
  if (at.page === "fleet") { renderFleet(); return; }
  if (at.page === "robot") return;
  if (things) {
    if (S.robots.some((x) => x.id === at.id) && S.robot !== at.id) guard(() => selectRobot(at.id, true))(); else renderPlace();
    return;
  }
  paintSide(at);
  if (shared) return;
  const r = S.robots.find((x) => x.id === at.id);
  if (r && S.robot !== at.id) { guard(() => selectRobot(at.id, true))(); return; }
  if (!r) { syncKids($("mc-hello"), h("p", null, S.ready ? `There is no robot "${at.id}" here.` : "Loading")); $("mc-view").hidden = true; return; }
  $("mc-view").hidden = false;
  const [status, word] = mcState(r), pill = $("world-pill");
  $("mc-state").dataset.state = status;
  syncKids($("mc-state"), mark(status, word));
  syncKids($("mc-age"), r.environments && !mcUp(r) ? null : ageEl(r));        // not started: there is no state to have an age
  pill.hidden = !r.environments;
  const where = r.environment === "real" ? "Real robot" : mcUp(r) || MC_BRINGING.includes(r.environment_state) ? (r.environment_world || (MC.asked || {})[r.id] ? worldName(r.id, r.environment_world || MC.asked[r.id]) : "Simulator") : "Choose where it runs";
  syncKids(pill, h("b", null, where), h("span", { "aria-hidden": "true" }, "▾"));
  pill.setAttribute("aria-label", `Where it runs: ${where}. Change`);
  $("mc-dots").href = missionOf(r.id, "details");
  if (r.environments) loadWorlds(r.id);
  loadTools(r.id);
  paintLinks(r); paintHello(r); paintLine(r); paintLive(r); paintView(r);
  if (MC.where) renderWhere();
}

/* --- where should it run ----------------------------------------------------------------------------------------------------------------------- */
function openWhere() {
  const r = robot();
  if (!r || !r.environments) return;
  MC.back = document.activeElement;
  MC.where = { id: r.id, env: r.environment || r.environments[0], world: r.environment_world || null, q: "", busy: null };
  delete S.worlds[r.id]; loadWorlds(r.id);        // a world made a minute ago is in the list
  $("where").hidden = $("where-veil").hidden = false;
  renderWhere();
  ($("where-q") || $("where-x")).focus();
}
function closeWhere() {
  MC.where = null; $("where").hidden = $("where-veil").hidden = true; $("where").replaceChildren();
  if (MC.back && MC.back.isConnected) MC.back.focus();
}
function renderWhere() {
  const W = MC.where, r = S.robots.find((x) => x.id === W.id), list = S.worlds[W.id] || {}, sims = r.environments.filter((e) => e !== "real"), real = r.environments.includes("real"), here = r.environment_world;
  const words = W.q.toLowerCase().split(/\s+/), worlds = (list.worlds || []).filter((w) => words.every((q) => w.name.toLowerCase().includes(q)));
  const pick = (list.worlds || []).find((w) => w.id === W.world), same = W.env === r.environment && mcUp(r) && (W.env === "real" || W.world === here);
  const envs = [...sims.map((e) => [e, sims.length > 1 ? "Simulator, " + e : "Simulator"]), ...(real ? [["real", "Real robot"]] : [])];
  const go = W.env === "real" ? "Start the real robot" : pick ? `Start in ${pick.name}` : null;
  keepFocus($("where"), () => syncKids($("where"),
    h("header", null, h("h2", { id: "where-name" }, "Where should it run?"), h("button", { id: "where-x", class: "btn icon sm", type: "button", "aria-label": "Close", "data-fk": "where-x", onclick: closeWhere }, icon("x"))),
    h("div", { class: "mc-wtop" },
      h("span", { class: "mc-switch still", role: "group", "aria-label": "Where" }, envs.map(([e, word]) => h("button", { type: "button", "data-env": e, "data-fk": "env-" + e, "aria-pressed": String(W.env === e), onclick: (ev) => { MC.where.env = ev.currentTarget.dataset.env; renderWhere(); } }, word))),
      W.env === "real" ? null : h("input", { id: "where-q", "data-fk": "where-q", type: "search", placeholder: "Search worlds", "aria-label": "Search worlds", autocomplete: "off", value: W.q, oninput: (ev) => { MC.where.q = ev.target.value; renderWhere(); } })),
    W.env === "real"
      ? h("div", { class: "stack" }, h("label", { for: "where-place" }, "The place it is at"), h("select", { id: "where-place", "data-fk": "where-place", onchange: guard((ev) => setPlace(MC.where.id, ev.target.value || null, ev.target)) }, placeOptions(r.site)),
          h("p", { class: "dim" }, "The real robot asks you before every step."))
      : h("div", { class: "mc-worlds" }, list.loading ? h("p", { class: "dim" }, "Reading the worlds") : !worlds.length ? h("p", { class: "dim" }, W.q ? "Nothing matches." : list.why || "There are no worlds to choose: it starts in its host service's own.") : null,
          worlds.map((w) => {
            const no = w.missions === false;
            return h("button", { type: "button", class: "rl-item rl-item--tile", "data-world-pick": w.id, "data-fk": "w-" + w.id, "aria-pressed": String(W.world === w.id), disabled: no, onclick: (ev) => { MC.where.world = ev.currentTarget.dataset.worldPick; renderWhere(); } },
              h("span", { class: "rl-pic" }, worldPicture(r.id, w.id)), h("span", { class: "rl-text" }, h("b", null, w.name), w.id === here ? h("span", { class: "rl-line" }, "It is here now") : no || (w.notes || []).length ? h("span", { class: "rl-line" }, w.notes.join(". ")) : null));
          })),
    list.made_why ? h("p", { class: "dim" }, `The worlds you made are not listed: ${list.made_why}.`) : null,
    h("footer", null, W.env === "real" ? h("span") : h("a", { class: "btn sm", id: "where-new", href: new URL("../workshop/worlds/new", new URL("./", location.href)).href, hidden: !behindObservatory() }, "New world"),
      W.busy ? h("span", { class: "dim", role: "status" }, W.busy) : null,
      h("button", { id: "where-go", class: "btn primary sm", type: "button", "data-fk": "where-go", disabled: !!W.busy || same || (!go && !!(list.worlds || []).length), onclick: guard(startWhere) }, same ? "It runs here" : go || "Start"))));
}
// A robot that is up somewhere is taken down first (refused by its host service while a goal runs), then started where it was asked to be.
async function startWhere() {
  const W = MC.where, id = W.id, now = () => S.robots.find((x) => x.id === id), world = W.env === "real" ? null : W.world;
  (MC.asked ||= {})[id] = world;
  try {
    if (now().environment_state === "up" || now().environment_state === "placing") {
      W.busy = "Taking it out of where it is"; renderWhere();
      await takeDownEnvironment(id);
      for (const until = Date.now() + 120000; !["down", "failed"].includes(now().environment_state);) {
        if (Date.now() > until) throw new Error("It is still being taken down after two minutes, so it was not started anywhere else.");
        await new Promise((ok) => setTimeout(ok, 700));
        await refreshRobot(id);
      }
    }
    S.scene = null; S.sceneOf = null; MC.shown = null;
    await chooseEnvironment(id, W.env, true, world);
    if (MC.where === W) closeWhere();
    if (MC.view === "map" && $("mc-side").hidden) MC.view = null;
  } catch (e) { W.busy = null; if (MC.where === W) renderWhere(); throw e; }
}

function wireMission() {
  $("world-pill").addEventListener("click", openWhere);
  $("where-veil").addEventListener("click", closeWhere);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && MC.where) closeWhere(); });
  $("mc-switch").addEventListener("click", (e) => { const b = e.target.closest("[data-mview]"); if (b) { MC.view = b.dataset.mview; renderMission(); } });
  $("say-spend").addEventListener("change", (e) => { if (e.target.value.trim() !== "" && Number(e.target.value) >= 0) e.target.value = Number(e.target.value).toFixed(2); });
  $("mc-tools").addEventListener("click", () => { const l = $("mc-tool-list"); l.hidden = !l.hidden; $("mc-tools").setAttribute("aria-expanded", String(!l.hidden)); });
  window.addEventListener("hashchange", renderMission);
  new ResizeObserver(() => { if (!$("mc-plan").hidden && tkPlan()) tkPaintPlan($("mc-plan")); }).observe($("mc-plan"));
  new ResizeObserver(() => { if (!$("place").hidden) plPlan(); }).observe($("pl-plan"));
  setInterval(() => { const r = robot(); if (r && mcPlace().page === "mission") paintLive(r); }, 1000);
}
