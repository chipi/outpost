// What the robot sees, by name: boxes over the camera's live picture and the list beside it. The boxes are the reader's detections (libs/web/viewer, `detections()`): a real camera's own
// recognition and any other source arrive in the same form, so nothing here knows which it is. Green: this home remembers a thing of that name. Blue: recognised, and new here.
// Display only: nothing is sent to the camera, the robot or its memory, and a robot whose reader names nothing has no switch.
const WORDS = { known: "Known", new: "New here" };
const CALLED = { cup: "mug", "sports ball": "ball", "teddy bear": "teddy" };      // a recognition list's word for what the lab's things are called
const STALE_S = 3, EVERY_MS = 200, CROP = 52;

export const nameOf = (label) => { const n = String(label).trim().toLowerCase().replace(/_/g, " "); return CALLED[n] || n; };

// the boxes as the page draws them: what each is called, whether this home remembers one, and in which words
export function named(boxes, things) {
  const count = {}, nth = {};
  for (const t of things) { const n = nameOf(t.note.is.value); count[n] = (count[n] || 0) + 1; }
  return boxes.map((b) => {
    const n = nameOf(b.label), k = count[n] || 0;
    nth[n] = (nth[n] || 0) + 1;
    return { ...b, key: `${n}#${nth[n]}`, name: n[0].toUpperCase() + n.slice(1), state: k ? "known" : "new",
      says: k > 1 ? `This home remembers ${k} of these` : k ? "This home remembers one" : "Not in this home's memory yet" };
  });
}

export function mount(box, viewer, { h, things }) {
  const S = { on: true, show: { known: true, new: true }, drawn: 0 };
  const layer = h("div", { class: "see-layer" }), list = h("div", { class: "see-list" });
  const sw = h("button", { class: "see-sw", type: "button", role: "switch", "aria-checked": "true", onclick: () => { S.on = !S.on; paint(true); } }, h("span", { "aria-hidden": "true" }), "Name what it sees");
  const chips = Object.fromEntries(Object.keys(WORDS).map((k) => [k, h("button", { class: "see-chip", type: "button", "data-see": k, "aria-pressed": "true", onclick: () => { S.show[k] = !S.show[k]; paint(true); } })]));
  const more = h("span", { class: "see-chips" }, ...Object.values(chips)), bar = h("div", { class: "see-bar" }, sw, more);
  const side = h("aside", { class: "see-side", "aria-label": "In view" }, h("h3", null, "In view"), list);
  box.classList.add("see");
  box.prepend(bar);
  box.append(side);
  const say = (text) => { if (list.dataset.says !== text) { list.dataset.says = text; list.replaceChildren(h("p", { class: "see-none" }, text)); } };
  const keep = (parent, rows, make, fill) => {      // one element for each thing while it stays in view, so a box glides and a row keeps its focus
    const old = new Map([...parent.children].filter((e) => e.dataset.key).map((e) => [e.dataset.key, e]));
    for (const r of rows) { const e = old.get(r.key) || parent.appendChild(make(r)); old.delete(r.key); fill(e, r); }
    for (const e of old.values()) e.remove();
  };

  function paint(crops) {
    const d = viewer.detections(), picture = viewer.colourCanvas(), can = Boolean(d && d.seen);
    sw.hidden = !can;
    more.hidden = !can || !S.on;
    sw.setAttribute("aria-checked", String(S.on));
    if (picture && layer.parentNode !== picture.parentNode) picture.parentNode.append(layer);
    const last = can && d.history.length ? d.history[d.history.length - 1] : null, fresh = last && performance.now() / 1000 - last[0] < STALE_S;
    const all = S.on && fresh && picture ? named(last[1], things()) : [], shown = all.filter((r) => S.show[r.state]);
    for (const [k, c] of Object.entries(chips)) { c.setAttribute("aria-pressed", String(S.show[k])); c.textContent = `${WORDS[k]} ${all.filter((r) => r.state === k).length}`; }
    keep(layer, shown, (r) => h("div", { class: "see-box", "data-key": r.key }, h("span", { class: "see-tag" })), (e, r) => {
      const pc = (v, of) => `${(100 * v / of).toFixed(2)}%`;
      e.dataset.see = r.state;
      e.classList.toggle("top", r.y0 < 0.08 * d.height);
      e.classList.toggle("right", r.x0 > 0.75 * d.width);
      Object.assign(e.style, { left: pc(r.x0, d.width), top: pc(r.y0, d.height), width: pc(r.x1 - r.x0, d.width), height: pc(r.y1 - r.y0, d.height) });
      e.firstChild.textContent = r.name + (r.distance_m != null ? ` ${r.distance_m.toFixed(1)} m` : "");
    });
    if (!can) return say(picture ? "Nothing here names what the camera sees. A camera with recognition built in does, or a connected visual AI." : "Waiting for the camera's picture.");
    if (!S.on) return say("Naming is off. The camera shows its plain picture.");
    if (!shown.length) return say(all.length ? "What is in view is hidden by the filters." : "Nothing it can name is in view.");
    if (list.dataset.says) { delete list.dataset.says; list.replaceChildren(); }
    keep(list, shown, (r) => h("div", { class: "see-row", "data-key": r.key }, h("canvas", { width: CROP, height: CROP, "aria-hidden": "true" }), h("span", null, h("b"), h("small")), h("span", { class: "see-m" })), (e, r) => {
      const [cut, text, m] = e.children;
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
  paint(true);
  return { destroy() { clearInterval(timer); } };
}
