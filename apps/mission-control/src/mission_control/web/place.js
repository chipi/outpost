"use strict";
/* My place (RFC-0066 T1): what a robot has seen where it is, as pictures by room beside the floor from above, and the card of one thing: what it is and who says so, corrected, named, forgotten or taken back here.
   #mission/<robot>/things. Loaded before app.js; it uses app.js's names only when called. Nothing here moves a robot: "Go there" fills the form a person starts. */

const PL = { room: null, card: null, edit: null, gone: null, back: null, world: null, scene: null, over: null };      // the room shown, the open thing, what of it is being written, the last one forgotten, what had the focus, the world whose floor is drawn and its file, the thing pointed at
const plCap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const plWord = (k) => (KIT.plan ? KIT.plan.thingWord(k) : String(k).replace(/_/g, " "));      // as every other screen says it: a "cube" of the camera is a box
const plIs = (t) => (t.note.is.by === "person" ? t.note.is.value : plWord(t.note.is.value));
const plTitle = (t) => t.label || plCap(plIs(t));
const plRoom = (t) => plCap((S.areas.find((a) => a.id === t.area) || {}).name || "outside every room");
const plPost = (t, what, body) => api("POST", `/sites/${S.site}/objects/${t.id}/${what}`, body || {});
function plSeen(at) {
  const s = Math.max(0, nowS() - at), d = new Date(at * 1000), day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(), days = Math.round((day(new Date()) - day(d)) / 864e5);
  if (s < 90) return "seen just now";
  if (s < 3600) return `seen ${Math.round(s / 60)} minutes ago`;
  if (days === 0) return "seen today, " + d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return days === 1 ? "seen yesterday" : days < 7 ? "seen " + d.toLocaleDateString(undefined, { weekday: "long" }) : "seen " + d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
function plPic(t) {
  return h("span", { class: "pl-pic" }, t.picture
    ? h("img", { alt: "", src: `${API}/sites/${S.site}/objects/${t.id}/picture?v=${t.picture.slice(0, 12)}${S.token ? "&token=" + encodeURIComponent(S.token) : ""}` })
    : h("span", { class: "pl-nopic" }, KIT.plan ? KIT.plan.thingMark(`${t.note.colour ? t.note.colour.value + " " : ""}${plIs(t)}`) : null, h("span", null, "No picture yet")));
}
// where it is: the rooms' outlines from above, north up, and a dot
function plMini(t) {
  const pts = [...S.areas.flatMap((a) => a.outline), ...S.objects.map((o) => [o.x, o.y]), [t.x, t.y]], xs = pts.map((p) => p[0]), ys = pts.map((p) => -p[1]);
  const x0 = Math.min(...xs) - 0.4, y0 = Math.min(...ys) - 0.4, w = Math.max(...xs) - x0 + 0.4, hh = Math.max(...ys) - y0 + 0.4, NS = "http://www.w3.org/2000/svg";
  const el = (tag, at) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); return e; };
  const svg = el("svg", { class: "pl-mini", viewBox: `${x0} ${y0} ${w} ${hh}`, "aria-hidden": "true" });
  for (const a of S.areas) svg.append(el("polygon", { points: a.outline.map((p) => `${p[0]},${-p[1]}`).join(" "), "data-on": String(a.id === t.area) }));
  svg.append(el("circle", { cx: t.x, cy: -t.y, r: Math.max(w, hh) * 0.06 }));
  return svg;
}
function plTile(t) {
  return h("button", { class: "rl-item pl-tile" + (t.confirmed ? "" : " unsure"), type: "button", "data-thing": t.id, "data-fk": "thing:" + t.id, "aria-pressed": String(PL.card === t.id), onclick: () => plOpen(t.id), onmouseenter: () => plPoint(t.id), onmouseleave: () => plPoint(null) },
    plPic(t),
    h("span", { class: "rl-text" }, h("b", null, plTitle(t)), h("span", { class: "rl-line" }, (t.confirmed ? "" : "Not sure yet · ") + (t.confirmed ? plCap(plSeen(t.last_seen)) : plSeen(t.last_seen)))));
}
function plPairs() {
  const done = new Set(), out = [];
  for (const t of S.objects) {
    const o = t.maybe_same && S.objects.find((x) => x.id === t.maybe_same);
    if (!o || done.has(t.id) || done.has(o.id)) continue;
    done.add(t.id); done.add(o.id); out.push([t, o]);
  }
  return out;
}
const plTell = async (fn) => { await fn(); await loadSite(); };
function plAsk([a, b]) {
  const say = (same) => guard(() => plTell(() => plPost(a, "same", { as: b.id, same })));
  return h("div", { class: "pl-ask", "data-pair": a.id + " " + b.id }, h("span", { class: "pl-two" }, plPic(a), plPic(b)),
    h("div", null, h("b", null, `Is this one ${plIs(a)}?`), h("p", null, `It noted two, ${Math.round(Math.hypot(a.x - b.x, a.y - b.y) * 100)} cm apart.`)),
    h("span", { class: "row" }, h("button", { class: "btn primary", type: "button", "data-same": "yes", onclick: say(true) }, "It is one"), h("button", { class: "btn", type: "button", "data-same": "no", onclick: say(false) }, "No, two")));
}

/* --- the card ------------------------------------------------------------------------------------------------------------------------------------- */
function plOpen(id) { PL.back = "thing:" + id; PL.card = id; PL.edit = null; renderPlace(); $("pl-x").focus(); }
function plClose() {
  PL.card = PL.edit = null; renderPlace();
  const e = document.querySelector(`#place [data-fk="${CSS.escape(PL.back || "")}"]`);
  if (e) e.focus();
}
const PL_WHO = { person: "you", camera: "the camera", catalogue: "its kind", assumed: "assumed" };
function plFact(t, key, name, shown, value, who, save, under) {
  if (PL.edit === key) {
    const input = h("input", { "aria-label": name, value: value || "", maxlength: "60", "data-fk": "edit-" + key });
    return h("li", null, h("span", { class: "k" }, name), h("form", { onsubmit: (e) => { e.preventDefault(); guard(async () => { await save(input.value.trim() || null); PL.edit = null; await loadSite(); })(); } },
      input, h("button", { class: "btn", type: "submit" }, "Save"), h("button", { class: "btn quiet", type: "button", onclick: () => { PL.edit = null; renderPlace(); } }, "Cancel")));
  }
  return h("li", null, h("span", { class: "k" }, name),
    h("span", null, save ? h("button", { class: "pl-say", type: "button", "data-edit": key, "data-fk": "say-" + key, onclick: () => { PL.edit = key; renderPlace(); const i = document.querySelector("#pl-card form input"); i.focus(); i.select(); } }, shown) : shown,
      under ? h("small", null, under) : null), h("span", { class: "who", "data-by": who === "you" ? "person" : null }, who));
}
function plCard(t) {
  const n = t.note, note = (f) => (v) => plPost(t, "note", { [f]: v }), camera = plWord(t.kind);
  return [h("button", { id: "pl-x", class: "btn icon sm", type: "button", "aria-label": "Close", "data-fk": "pl-x", onclick: plClose }, icon("x")),
    h("div", { class: "pl-hold" }, plPic(t), plMini(t)),
    h("div", { class: "pl-body" }, h("header", null, h("h2", null, plTitle(t)), h("p", null, `${plRoom(t)} · ${plSeen(t.last_seen)}${t.confirmed ? "" : " · not sure yet"}`)),
      t.confirmed ? h("div", { class: "row" }, h("button", { id: "pl-go", class: "btn primary", type: "button", onclick: () => useObject(t) }, "Go there")) : null,
      h("ul", { class: "pl-facts" },
        plFact(t, "is", "It is a", plCap(plIs(t)), plIs(t), PL_WHO[n.is.by], note("is"), n.is.by === "person" && n.is.value.toLowerCase() !== camera ? `the camera said ${camera}` : null),
        plFact(t, "name", "Called", t.label || "Give it a name", t.label, t.label ? "you" : "", (v) => plPost(t, "label", { label: v })),
        plFact(t, "colour", "Colour", n.colour ? n.colour.value : "Not said", n.colour && n.colour.value, n.colour ? PL_WHO[n.colour.by] : "", note("colour")),
        plFact(t, "room", "Room", plRoom(t), null, "the map"),
        h("li", null, h("span", { class: "k" }, "Moves"), h("span", null, h("button", { class: "pl-say", type: "button", "data-edit": "moves", "data-fk": "say-moves", onclick: guard(() => plTell(() => note("moves")(!n.moves.value))) },
          n.moves.value ? "Can be moved" : "Stays where it is")), h("span", { class: "who", "data-by": n.moves.by === "person" ? "person" : null }, PL_WHO[n.moves.by]))),
      h("p", { class: "pl-n" }, `Seen ${plural(t.n, "time")}${t.records.length > 1 ? `, noted as ${t.records.length} things that you said are one` : ""}.`),
      h("div", { class: "row" }, h("button", { id: "pl-forget", class: "btn", type: "button", onclick: guard(async () => { await plPost(t, "forget"); PL.gone = t.id; PL.card = null; await loadSite(); const u = $("pl-undo"); if (u) u.focus(); }) }, "Forget it"),
        t.records.length > 1 ? h("button", { id: "pl-apart", class: "btn", type: "button", onclick: guard(() => plTell(() => api("POST", `/sites/${S.site}/objects/${t.records[1]}/same`, { as: t.id, same: null }))) }, "They are two") : null))];
}

/* --- the floor from above ------------------------------------------------------------------------------------------------------------------------- */
// The world's own file, with its walls and furniture: of the world the robot is in, else of its last recorded drive in this place. Any other place is drawn from its rooms.
async function plWorld(r, site) {
  const known = r && site && (site.kind || "").startsWith("world "), w = known ? r.environment_world || "" : null, key = known ? [r.id, site.id, w].join(" ") : null;
  if (PL.world === key) return;
  PL.world = key; PL.scene = null;
  if (!key) return;
  const quiet = (path) => api("GET", path, undefined, { quiet: true });
  let got = null;
  try {
    if (w) got = await quiet(`/robots/${encodeURIComponent(r.id)}/worlds/${encodeURIComponent(w)}/scene`);
    else {
      const last = (await quiet(`/goal-runs?robot=${encodeURIComponent(r.id)}&limit=50`)).runs.find((x) => x.site === site.id && x.run_key);
      if (last) got = await quiet(`/goal-runs/${last.id}/plan`);
    }
  } catch (e) { /* the rooms are drawn instead */ }
  if (PL.world === key && got && got.scene) { PL.scene = got.scene; plPlan(); }
}
const plRooms = () => S.areas.map((a) => { const xs = a.outline.map((p) => p[0]), ys = a.outline.map((p) => p[1]); return { name: a.name, x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) }; });
function plScene() {
  if (PL.scene) return PL.scene;
  const rooms = plRooms();
  const xs = [...rooms.flatMap((q) => [q.x0, q.x1]), ...S.objects.map((o) => o.x)], ys = [...rooms.flatMap((q) => [q.y0, q.y1]), ...S.objects.map((o) => o.y)];
  return xs.length ? { rooms, boxes: [], bounds: [Math.min(...xs) - 0.3, Math.max(...xs) + 0.3, Math.min(...ys) - 0.3, Math.max(...ys) + 0.3] } : null;
}
function plPlan() {
  const box = $("pl-plan"), scene = S.objects.length && KIT.plan ? plScene() : null;
  box.hidden = !scene;
  const w = Math.round(box.clientWidth), hh = Math.round(box.clientHeight);
  if (!scene || !w || !hh) return;
  const all = S.objects.filter((t) => !PL.room || plRoom(t) === PL.room), sig = JSON.stringify([w, hh, PL.world, !!PL.scene, PL.scene ? null : scene, all.map((t) => [t.id, t.x, t.y, plTitle(t), t.confirmed, t.note.colour])]);
  if (box.dataset.sig !== sig) {
    box.dataset.sig = sig;
    const svg = KIT.plan.floorPlan(scene, { things: all.map((t) => ({ kind: `${t.note.colour ? t.note.colour.value + " " : ""}${plIs(t)}`, at: [t.x, t.y] })), names: w >= 480, width: w, height: hh, pad: w >= 600 ? 24 : 14, label: "The floor from above, with what the robot has seen" });
    box.replaceChildren(...(svg ? [svg] : []));
    if (svg) svg.querySelectorAll(".floor-thing").forEach((g) => {
      const t = all[Number(g.dataset.thing)];
      g.dataset.at = t.id; g.classList.toggle("unsure", !t.confirmed); g.removeAttribute("data-thing");
      g.querySelector("title").textContent = plTitle(t);
      g.addEventListener("click", () => plOpen(t.id));
    });
  }
  plPoint(PL.over);
}
// the thing pointed at in the list, else the open one, stands out on the floor
function plPoint(id) { PL.over = id; for (const g of document.querySelectorAll("#pl-plan .floor-thing")) g.classList.toggle("on", g.dataset.at === (id || PL.card)); }

/* --- the page ------------------------------------------------------------------------------------------------------------------------------------- */
function plForgotten() {
  const list = S.forgotten || [];
  return list.length ? h("details", { class: "fold pl-gone" }, h("summary", null, `Forgotten (${list.length})`), h("ul", null, list.map((t) => h("li", { "data-gone": t.id }, plPic(t), h("span", null, h("b", null, plTitle(t)), h("small", null, (t.forgotten_by === "robot" ? "The robot looked again and did not find it there. " : "") + "It comes back by itself when the robot sees it again.")),
    h("button", { class: "btn", type: "button", onclick: guard(() => plTell(() => plPost(t, "remember"))) }, "Take it back"),
    dangerous(h("button", { class: "btn danger", type: "button" }, "Delete for good"), () => plTell(() => plPost(t, "forget", { forever: true }))))))) : null;
}
function renderPlace() {
  const at = mcPlace();
  if (at.page !== "things") return;
  const box = $("place-main"), r = S.robots.find((x) => x.id === at.id), site = S.sites.find((s) => s.id === S.site), all = S.objects;
  const find = h("a", { class: "btn primary", href: missionOf(at.id), "data-fk": "pl-find" }, "Find something");
  const open = all.find((t) => t.id === PL.card) || null;
  if (!open) PL.card = null;
  const sig = JSON.stringify([S.site, site && site.name, S.ready, all.map((t) => [t, plSeen(t.last_seen)]), S.areas, S.forgotten, PL.room, PL.card, PL.edit, PL.gone]);
  plWorld(r, site);
  if (box.dataset.sig === sig) { plPlan(); return; }
  box.dataset.sig = sig;
  const rooms = [...new Set(all.map(plRoom))].sort((a, b) => (a === "Outside every room") - (b === "Outside every room") || a.localeCompare(b));
  if (PL.room && !rooms.includes(PL.room)) PL.room = null;
  const bare = (KIT.plan ? KIT.plan.roomsOf({ rooms: plRooms() }) : []).map((a) => a.name).filter((name) => !rooms.includes(plCap(name))), or = (l) => (l.length > 1 ? l.slice(0, -1).join(", ") + " or " + l.at(-1) : l[0]);
  const gone = PL.gone && (S.forgotten || []).find((t) => t.id === PL.gone), empty = !all.length;
  keepFocus(box, () => setKids(box,
    h("div", { class: "pl-head" }, h("div", null, h("h2", null, "My place"), h("p", null, !S.site ? "No place yet" : `${site ? site.name : S.site} · ${empty ? "nothing here yet" : plural(all.length, "thing") + " the robot has seen"}`)), empty ? null : find),
    gone ? h("div", { class: "pl-ask" }, h("div", null, h("b", null, `Forgot ${gone.label || "the " + plIs(gone)}.`), h("p", null, "Nobody looks for it now. It comes back when it is seen again.")),
      h("span", { class: "row" }, h("button", { id: "pl-undo", class: "btn primary", type: "button", onclick: guard(() => plTell(async () => { await plPost(gone, "remember"); PL.gone = null; })) }, "Undo"))) : null,
    empty ? h("div", { class: "pl-none" }, h("h3", null, S.site ? "The robot has not seen anything here yet" : `${r ? r.label : "This robot"} is not in a place yet`),
      h("p", null, S.site ? "Ask it to find something. What it sees on the way shows up here." : "Start it in a world, or choose its place on its card."), S.site ? find : h("a", { class: "btn primary", href: missionOf(at.id) }, "To the robot")) : null,
    rooms.length > 1 && all.length > 4 ? h("div", { class: "pl-rooms", role: "group", "aria-label": "Rooms" }, [null, ...rooms].map((name) => h("button", { class: "mc-chip", type: "button", "data-room": name || "", "data-fk": "room:" + (name || ""), "aria-pressed": String(PL.room === name),
      onclick: () => { PL.room = name; renderPlace(); } }, name || "All"))) : null,
    plPairs().filter(([a]) => !PL.room || plRoom(a) === PL.room).map(plAsk),
    rooms.filter((name) => !PL.room || name === PL.room).map((name) => h("section", { class: "pl-room", "aria-label": name }, h("h3", null, name),
      h("div", { class: "pl-grid" }, all.filter((t) => plRoom(t) === name).sort((a, b) => b.confirmed - a.confirmed).map(plTile)))),
    !empty && !PL.room && bare.length ? h("p", { class: "pl-bare" }, `Nothing seen in ${or(bare.map((name) => (/\d/.test(name) ? "" : "the ") + name.replace(/^./, (c) => c.toLowerCase())))}.`) : null,
    plForgotten()));
  const card = $("pl-card");
  card.hidden = !open;
  card.setAttribute("aria-label", open ? plTitle(open) : "");
  keepFocus(card, () => setKids(card, open ? plCard(open) : []));
  plPlan();
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && PL.card && mcPlace().page === "things") { if (PL.edit) { PL.edit = null; renderPlace(); } else plClose(); } });
