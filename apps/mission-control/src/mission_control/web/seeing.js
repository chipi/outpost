// What the robot sees, by name: boxes over the camera's live picture and the list beside it. The boxes are the reader's detections (libs/web/viewer, `detections()`): a real camera's own
// recognition and any other source arrive in the same form, so nothing here knows which it is. Green: this home remembers a thing of that name. Blue: recognised, and new here.
// Nothing is sent to the camera or the robot, and a robot whose reader names nothing has no switch. A click on a box says what is known of it; one that is new can be remembered, by a person's
// own click and under the name they give (`remember`), and by nothing else. A new thing whose place is known stays in "Just seen" for a while after the robot turned away: a model answers seconds
// after the picture. That list is this page's alone.
import { follower } from "./follow.js";

// Orange: something stands there that nobody has named (`standing`, from the distance picture, no model); one at a remembered place has that thing's name.
const WORDS = { known: "Known", new: "New here", unknown: "Unknown" };
const SUGGESTED = ["Mug", "Shoe", "Toy"];
const CALLED = { cup: "mug", "sports ball": "ball", "teddy bear": "teddy" };      // a recognition list's word for what the lab's things are called
const STALE_S = 3, EVERY_MS = 200, CROP = 52;
const PAST_S = 300, PAST_MAX = 5, SAME_M = 0.3;      // chosen: how long and how many things that left the view are kept, and how near two of one name are one thing
const SHOT_W = 320, SHOTS_S = 15, SHOT_OFF_S = 0.3, PHOTO = 132;       // the pictures of the last seconds, small: a thing is shown as it was in the picture the model saw
const ASK_MS = 1000, ASKED_STALE_S = 12, STANDS_STALE_S = 4;       // how often a connected visual AI is asked for its latest answer; how old that may get, its boxes followed from picture to picture meanwhile

export const nameOf = (label) => { const n = String(label).trim().toLowerCase().replace(/_/g, " "); return CALLED[n] || n; };

// far enough from each other to be two things
const away = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) > SAME_M;

// the boxes as the page draws them: what each is called, whether this home remembers one, and in which words
export function named(boxes, things) {
  const count = {}, nth = {};
  for (const t of things) { const n = nameOf(t.note.is.value); count[n] = (count[n] || 0) + 1; }
  return boxes.map((b) => {
    const n = nameOf(b.label), k = count[n] || 0;
    nth[n] = (nth[n] || 0) + 1;
    if (b.known) return { ...b, key: `${n}#${nth[n]}`, name: b.known[0].toUpperCase() + b.known.slice(1), state: "known", says: "This home remembers it here" };
    return { ...b, key: `${n}#${nth[n]}`, name: n[0].toUpperCase() + n.slice(1), state: k ? "known" : "new",
      says: k > 1 ? `This home remembers ${k} of these` : k ? "This home remembers one" : "Not in this home's memory yet" };
  });
}

// `ask`: what a connected visual AI says it sees (`GET /robots/{id}/seen`), for a camera that names nothing itself; asked only while this panel is open, the switch is on and the page is in view
export function mount(box, viewer, { h, things, ask = null, remember = null, page = null }) {
  const S = { pop: null, on: true, show: { known: true, new: true, unknown: true }, drawn: 0, said: null, asking: false, past: [], shots: [], nth: 0 };
  const F = follower(), G = follower();
  const own = () => { const d = viewer.detections(); return d && d.seen ? d : null; };
  async function look() {
    if (!ask || S.asking || !S.on || own() || document.hidden || !viewer.colourCanvas()) return;
    S.asking = true;
    try {
      S.said = await ask();
      if (S.said.status === "answer") F.answered(S.said.captured_at_ns / 1e9, S.said.boxes.map((b) => ({ ...b, captured_at_ns: S.said.captured_at_ns })), S.said.width, S.said.height);
      if (S.said.status === "answer") passed(S.said);
      const st = S.said.standing;
      if (st) G.answered(st.captured_at_ns / 1e9, st.boxes.map((b) => ({ ...b, captured_at_ns: st.captured_at_ns })), st.width, st.height);
    } catch (e) { S.said = { status: "unavailable", reason: "failed" }; }
    finally { S.asking = false; }
  }
  function shot(picture, t) {
    if (t == null || (S.shots.length && S.shots[S.shots.length - 1].t >= t)) return;
    const c = new OffscreenCanvas(SHOT_W, Math.round(SHOT_W * picture.height / picture.width));
    c.getContext("2d").drawImage(picture, 0, 0, c.width, c.height);
    S.shots.push({ t, c });
    while (S.shots[0].t < t - SHOTS_S) S.shots.shift();
  }
  // the new things of an answer whose place is known, each with its piece of the picture the model saw
  function passed(said) {
    const t = said.captured_at_ns / 1e9;
    if (S.last === t) return;
    S.last = t;
    const near = S.shots.reduce((a, f) => (!a || Math.abs(f.t - t) < Math.abs(a.t - t) ? f : a), null), from = near && Math.abs(near.t - t) <= SHOT_OFF_S ? near : null;      // two pictures a second come here: the model's own is seldom one of them
    for (const r of named(said.boxes, things())) {
      if (r.state !== "new" || !r.place) continue;
      const cut = h("canvas", { width: PHOTO, height: PHOTO }), k = SHOT_W / said.width, side = 1.4 * k * Math.max(r.x1 - r.x0, r.y1 - r.y0, 8 / k);
      if (from) cut.getContext("2d").drawImage(from.c, k * (r.x0 + r.x1) / 2 - side / 2, k * (r.y0 + r.y1) / 2 - side / 2, side, side, 0, 0, PHOTO, PHOTO);
      const old = S.past.find((p) => p.name === r.name && !away(p.place, r.place));
      S.past = [{ ...r, key: old ? old.key : `past#${S.nth += 1}`, captured_at_ns: said.captured_at_ns, t, cut, past: true }, ...S.past.filter((p) => p !== old)].slice(0, PAST_MAX);
    }
  }
  const layer = h("div", { class: "see-layer" }), list = h("div", { class: "see-list" }), gone = h("div", { class: "see-list" });
  const before = h("section", { class: "see-past", "aria-label": "Just seen", hidden: true }, h("div", { class: "see-past-head" }, h("h3", null, "Just seen"), h("button", { type: "button", class: "see-clear", onclick: () => { S.past = []; if (S.pop && S.pop.past) close(); paint(false); } }, "Clear")), gone);
  const sw = h("button", { class: "see-sw", type: "button", role: "switch", "aria-checked": "true", onclick: () => { S.on = !S.on; close(); paint(true); } }, h("span", { "aria-hidden": "true" }), "Name what it sees");
  const chips = Object.fromEntries(Object.keys(WORDS).map((k) => [k, h("button", { class: "see-chip", type: "button", "data-see": k, "aria-pressed": "true", onclick: () => { S.show[k] = !S.show[k]; paint(true); } })]));
  const more = h("span", { class: "see-chips" }, ...Object.values(chips)), bar = h("div", { class: "see-bar" }, sw, more);
  const side = h("aside", { class: "see-side", "aria-label": "In view" }, h("h3", null, "In view"), list, before);
  box.classList.add("see");
  box.prepend(bar);
  box.append(side);
  const within = (a, b) => { const x = (a.x0 + a.x1) / 2, y = (a.y0 + a.y1) / 2; return x >= b.x0 && x <= b.x1 && y >= b.y0 && y <= b.y1; }, same = (a, b) => within(a, b) || within(b, a);
  // what stands there beside what is named: a thing both see is one, by its remembered name when it has one
  function joined(named, standing) {
    const st = [...standing].sort((a, b) => a.x0 - b.x0).map((b, i) => (b.known
      ? { ...b, key: `stands#${i}`, name: b.known[0].toUpperCase() + b.known.slice(1), state: "known", says: "This home remembers it here" }
      : { ...b, key: `stands#${i}`, name: "Unknown", state: "unknown", says: "Something stands here. Click to name it" }));
    const kept = named.filter((n) => n.state === "known" || !st.some((q) => q.state === "known" && same(n, q)));
    return [...kept, ...st.filter((q) => !kept.some((n) => same(n, q)))];
  }
  const close = () => { if (!S.pop) return; const { from, el } = S.pop, inside = el.contains(document.activeElement); el.remove(); S.pop = null; paint(false); if (inside && from.isConnected) from.focus(); };
  // the thing as it was when it was clicked: its box moves on, and what is remembered is what the person pointed at
  function open(r, from) {
    const again = S.pop && S.pop.key === r.key;
    close();
    if (again) return;
    const button = (text, props = {}) => h("button", { type: "button", class: "btn", ...props }, text), shut = button("Close", { onclick: close });
    const el = h("div", { class: "see-pop", role: "dialog", "aria-label": r.state === "unknown" ? "What is this?" : r.name, "data-see": r.state, onkeydown: (e) => { if (e.key === "Escape") close(); } }, h("h4", null, r.state === "unknown" ? "What is this?" : r.name));
    if (r.past) { r.cut.setAttribute("aria-hidden", "true"); el.classList.add("past"); el.prepend(r.cut); }
    const able = r.state !== "known" && remember && r.at && r.place && r.captured_at_ns, what = r.state === "unknown" ? "Something stands here, and nobody has named it." : "Recognised, but not in this home's memory yet.";
    if (!able) el.append(h("p", null, r.state === "known" ? `${r.says}.` : `${what} ${r.at ? "It can be remembered during a mission: the robot knows then where it is." : "It has no distance here, so it cannot be remembered from this picture."}`),
      h("div", { class: "row" }, r.state === "known" && page ? h("a", { class: "btn", href: page() }, "What the robot knows") : null, shut));
    else {
      const field = h("input", { type: "text", value: r.state === "unknown" ? "" : r.name, placeholder: "Type a name", maxlength: 40, "aria-label": "What is it?", required: true }), wrong = h("p", { class: "see-wrong", role: "alert", hidden: true }), go = button("Remember it", { type: "submit", class: "btn primary" });
      el.append(h("p", null, r.state === "unknown" ? what : r.past ? `Seen ${ago(r)}, ${r.distance_m.toFixed(1)} m from the robot. Change the name if it is something else.` : `${what} Change the name if it is something else.`), h("form", { onsubmit: async (e) => {
        e.preventDefault();
        go.disabled = true;
        wrong.hidden = true;
        try { await remember({ label: r.label || field.value.trim().toLowerCase(), at: r.at, captured_at_ns: r.captured_at_ns, name: field.value.trim() }); S.past = S.past.filter((p) => away(p.place, r.place)); close(); }
        catch (x) { wrong.textContent = x.message; wrong.hidden = false; go.disabled = false; }
      } }, field, r.state === "unknown" ? h("div", { class: "see-say" }, ...SUGGESTED.map((w) => h("button", { type: "button", class: "see-chip plain", onclick: () => { field.value = w; field.focus(); } }, w))) : null, wrong, h("div", { class: "row" }, go, shut)));
    }
    S.pop = { key: r.key, past: r.past, from, el };
    const d = viewer.colourCanvas(), right = r.x1 > 0.68 * d.width;
    el.style.setProperty("--pop-x", right ? `${(100 - 100 * r.x0 / d.width).toFixed(1)}%` : `${(100 * r.x1 / d.width).toFixed(1)}%`);
    el.classList.toggle("left", right);
    layer.append(el);
    (el.querySelector("input") || shut).focus({ preventScroll: true });
    paint(false);
  }
  const ago = (r) => { const s = Math.max(0, Math.round((viewer.colourDeviceTime() ?? r.t) - r.t)); return s < 60 ? `${s} s ago` : `${Math.round(s / 60)} min ago`; };
  const say = (text) => { if (list.dataset.says !== text) { list.dataset.says = text; list.replaceChildren(h("p", { class: "see-none" }, text)); } };
  const keep = (parent, rows, make, fill) => {      // one element for each thing while it stays in view, so a box glides and a row keeps its focus
    const old = new Map([...parent.children].filter((e) => e.dataset.key).map((e) => [e.dataset.key, e]));
    for (const r of rows) { const e = old.get(r.key) || parent.appendChild(make(r)); old.delete(r.key); fill(e, r); }
    for (const e of old.values()) e.remove();
  };

  function paint(crops) {
    const mine = own(), picture = viewer.colourCanvas(), asked = !mine && S.said && S.said.status !== "off", can = Boolean(mine || asked);
    if (asked && picture) { F.picture(picture, viewer.colourDeviceTime()); G.picture(picture, viewer.colourDeviceTime()); shot(picture, viewer.colourDeviceTime()); }
    const d = mine || (picture ? { width: picture.width, height: picture.height } : null);
    sw.hidden = !can;
    more.hidden = !can || !S.on;
    sw.setAttribute("aria-checked", String(S.on));
    if (picture && layer.parentNode !== picture.parentNode) picture.parentNode.append(layer);
    const last = mine && mine.history.length ? mine.history[mine.history.length - 1] : null, fresh = last && performance.now() / 1000 - last[0] < STALE_S;
    const now = fresh ? last[1] : asked && picture && F.age() < ASKED_STALE_S ? F.boxes(d.width, d.height) : [];
    const st = asked && picture && S.said.standing && G.age() < STANDS_STALE_S ? G.boxes(d.width, d.height) : [];
    const all = S.on && picture ? joined(named(now, things()), st) : [], shown = all.filter((r) => S.show[r.state]);
    chips.unknown.hidden = !(asked && S.said.standing);
    for (const [k, c] of Object.entries(chips)) { c.setAttribute("aria-pressed", String(S.show[k])); c.textContent = `${WORDS[k]} ${all.filter((r) => r.state === k).length}`; }
    keep(layer, shown, (r) => h("button", { class: "see-box", type: "button", "data-key": r.key }, h("span", { class: "see-tag" })), (e, r) => {
      e.onclick = () => open(r, e);
      e.classList.toggle("on", Boolean(S.pop && S.pop.key === r.key));
      const pc = (v, of) => `${(100 * v / of).toFixed(2)}%`;
      e.dataset.see = r.state;
      e.classList.toggle("top", r.y0 < 0.08 * d.height);
      e.classList.toggle("right", r.x0 > 0.75 * d.width);
      Object.assign(e.style, { left: pc(r.x0, d.width), top: pc(r.y0, d.height), width: pc(r.x1 - r.x0, d.width), height: pc(r.y1 - r.y0, d.height) });
      e.firstChild.textContent = r.name + (r.distance_m != null ? ` ${r.distance_m.toFixed(1)} m` : "");
    });
    const then = viewer.colourDeviceTime(), here = new Set(all.map((r) => r.name)), known = new Set(things().map((t) => nameOf(t.note.is.value)));
    S.past = S.past.filter((r) => then == null || then - r.t < PAST_S);
    const left = S.on && S.show.new && asked ? S.past.filter((r) => !here.has(r.name) && !known.has(nameOf(r.label)) && things().every((t) => !t.confirmed || away([t.x, t.y], r.place))) : [];
    before.hidden = !left.length;
    keep(gone, left, () => h("button", { class: "see-row", type: "button", "data-see": "new" }, h("canvas", { width: CROP, height: CROP, "aria-hidden": "true" }), h("span", null, h("b"), h("small", null, "Not in this home's memory yet")), h("span", { class: "see-m" })), (e, r) => {
      e.dataset.key = r.key;
      e.onclick = () => open(r, e);
      e.querySelector("b").textContent = r.name;
      e.lastChild.textContent = ago(r);
      if (e.dataset.cut !== String(r.t)) { e.firstChild.getContext("2d").drawImage(r.cut, 0, 0, CROP, CROP); e.dataset.cut = String(r.t); }
    });
    if (!can) return say(picture ? "Nothing here names what the camera sees. A camera with recognition built in does, or a connected visual AI." : "Waiting for the camera's picture.");
    if (!S.on) return say("Naming is off. The camera shows its plain picture.");
    if (!shown.length) return say(all.length ? "What is in view is hidden by the filters." : asked && S.said.status === "starting" ? "The visual AI is looking." : asked && S.said.reason === "goal_asking" ? "The mission has just started to look. The camera's picture is live." : asked && S.said.reason === "day_spent" ? `Today's $${S.said.limit_usd.toFixed(2)} for naming things is used up. A mission still names what it sees.` : asked && S.said.status !== "answer" ? "The visual AI does not answer now. The camera's picture is live." : "Nothing it can name is in view.");
    if (list.dataset.says) { delete list.dataset.says; list.replaceChildren(); }
    keep(list, shown, (r) => h("button", { class: "see-row", type: "button", "data-key": r.key }, h("canvas", { width: CROP, height: CROP, "aria-hidden": "true" }), h("span", null, h("b"), h("small")), h("span", { class: "see-m" })), (e, r) => {
      const [cut, text, m] = e.children;
      e.onclick = () => open(r, e);
      e.dataset.see = r.state;
      text.firstChild.textContent = r.name;
      text.lastChild.textContent = r.says;
      m.textContent = r.distance_m != null ? `${r.distance_m.toFixed(1)} m` : "";
      if (!crops && e.dataset.cut) return;
      const side = Math.max(r.x1 - r.x0, r.y1 - r.y0, 8), x = (r.x0 + r.x1 - side) / 2, y = (r.y0 + r.y1 - side) / 2, ctx = cut.getContext("2d");
      ctx.clearRect(0, 0, CROP, CROP);
      ctx.drawImage(picture, x, y, side, side, 0, 0, CROP, CROP);
      e.dataset.cut = "1";
    });
  }
  const timer = setInterval(() => paint(S.drawn++ % 5 === 0), EVERY_MS);      // a row's small picture once a second
  const asks = setInterval(look, ASK_MS);
  look();
  paint(true);
  return { destroy() { clearInterval(timer); clearInterval(asks); } };
}
