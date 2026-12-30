// Keeps a box on its thing between two answers of a model that takes seconds: from the picture the model saw, through every picture since, by looking for the same patch of colours near where it was.
// A patch that is not found again is dropped, never drawn where it was. Small pictures (GRID wide) are enough, and cheap.
const GRID = 160, KEEP_S = 12, POINTS = 12, MARGIN = 0.25;
const SIDE = 72, UP = 14, STEP = 2, SCALES = [1, 0.9, 1.1];      // how far a thing moves in half a second of turning, in small pixels; the camera does not tilt, so it moves sideways
const SAME = 14, EXACT_S = 0.02, STILL = 1.5;      // the mean difference of a colour channel (0 to 255) that is still the same thing; two times that are one picture's; small pixels a thing at rest may move

const at = (f, x, y, c) => f.px[4 * (Math.min(f.h - 1, Math.max(0, Math.round(y))) * f.w + Math.min(f.w - 1, Math.max(0, Math.round(x)))) + c];

function off(a, ba, b, bb, stop) {
  let sum = 0, n = 0;
  for (let j = 0; j < POINTS; j++) {
    for (let i = 0; i < POINTS; i++) {
      const u = -MARGIN + (1 + 2 * MARGIN) * (i + 0.5) / POINTS, v = -MARGIN + (1 + 2 * MARGIN) * (j + 0.5) / POINTS;
      const xa = ba.x + u * ba.w, ya = ba.y + v * ba.h, xb = bb.x + u * bb.w, yb = bb.y + v * bb.h;
      if (xa < 0 || ya < 0 || xa >= a.w || ya >= a.h || xb < 0 || yb < 0 || xb >= b.w || yb >= b.h) continue;
      for (let c = 0; c < 3; c++) sum += Math.abs(at(a, xa, ya, c) - at(b, xb, yb, c));
      n += 3;
    }
    if (n && sum > stop * 3 * POINTS * POINTS) return Infinity;
  }
  return n < 3 * POINTS * POINTS * 0.4 ? Infinity : sum / n;       // mostly out of the picture: not to be followed
}

// where the patch `box` of picture `a` is in picture `b`, or null
export function moved(a, box, b) {
  let best = SAME, found = null;
  const search = (cx, cy, dx, dy, step, scales) => {
    for (const s of scales) {
      const w = box.w * s, h = box.h * s;
      for (let y = -dy; y <= dy; y += step) {
        for (let x = -dx; x <= dx; x += step) {
          const c = { x: cx + x - w / 2, y: cy + y - h / 2, w, h }, d = off(a, box, b, c, best) + 0.01 * (Math.abs(x) + Math.abs(y)) / GRID;
          if (d < best) { best = d; found = c; }
        }
      }
    }
  };
  const cx = box.x + box.w / 2, cy = box.y + box.h / 2;
  search(cx, cy, 2, 2, 1, [1]);
  if (best > SAME / 4) search(cx, cy, SIDE, UP, STEP, SCALES);
  if (found) search(found.x + found.w / 2, found.y + found.h / 2, 1, 1, 0.5, [found.w / box.w]);
  return found;
}

export function follower() {
  const frames = [];
  let sheet = null, answer = null, boxes = [];
  const step = (rows, a, b) => rows.map((r) => ({ ...r, at: moved(a, r.at, b) })).filter((r) => r.at);
  return {
    // the picture on show and its time on the camera's clock; one already held is not taken again
    picture(canvas, t) {
      if (t == null || (frames.length && frames[frames.length - 1].t >= t)) return;
      const w = GRID, h = Math.round(GRID * canvas.height / canvas.width);
      sheet ||= new OffscreenCanvas(w, h);
      if (sheet.height !== h) sheet.height = h;
      const ctx = sheet.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(canvas, 0, 0, w, h);
      this.frame({ t, w, h, px: ctx.getImageData(0, 0, w, h).data });
    },
    frame(f) {
      const last = frames[frames.length - 1];
      frames.push(f);
      while (frames.length && frames[0].t < f.t - KEEP_S) frames.shift();
      if (last && boxes.length) boxes = step(boxes, last, f);
    },
    // a model's answer about the picture taken at `t`: its boxes brought up to the picture on show
    answered(t, rows, width, height) {
      if (answer === t) return;
      answer = t;
      boxes = [];
      let i = -1;
      frames.forEach((f, k) => { if (i < 0 || Math.abs(f.t - t) < Math.abs(frames[i].t - t)) i = k; });
      if (i < 0) return;
      const f = frames[i], exact = Math.abs(f.t - t) <= EXACT_S;
      let out = rows.map((r) => ({ row: r, at: { x: r.x0 * f.w / width, y: r.y0 * f.h / height, w: (r.x1 - r.x0) * f.w / width, h: (r.y1 - r.y0) * f.h / height } }));
      if (!exact) {        // the picture the model saw was not shown here: only what stood still from the picture before it to the one after it can be placed
        const after = frames.findIndex((q) => q.t > t);
        if (after < 1) return;
        const still = step(out, frames[after - 1], frames[after]);
        out = out.filter((o) => still.some((s) => s.row === o.row && Math.hypot(s.at.x - o.at.x, s.at.y - o.at.y) <= STILL));
        i = after - 1;
      }
      for (let k = i + 1; k < frames.length; k++) out = step(out, frames[k - 1], frames[k]);
      boxes = out;
    },
    boxes(width, height) {
      const f = frames[frames.length - 1];
      return f ? boxes.map(({ row, at: b }) => ({ ...row, x0: b.x * width / f.w, y0: b.y * height / f.h, x1: (b.x + b.w) * width / f.w, y1: (b.y + b.h) * height / f.h })) : [];
    },
    // seconds since the answer on show, by the camera's clock
    age() { return answer == null || !frames.length ? Infinity : frames[frames.length - 1].t - answer; },
  };
}
