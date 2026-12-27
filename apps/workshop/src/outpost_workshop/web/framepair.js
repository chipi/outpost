// A held frame needs a colour picture and a depth image of the same moment: Find in 3D reads the depth under a point of the picture, and the server refuses two frames taken more than
// one frame interval apart. The live view draws the two streams on their own, so on a busy machine its latest two may be some frames apart. `closestPair` looks for up to `most` ms.
const TOGETHER_S = 0.010;   // the same moment: stop at once
const NEAR_S = 0.034;       // within one frame at 30 per second: good enough once a closer pair had `settle` ms to come

// read() -> { colour, depth, keep } in one tick: the two device times in seconds (null when a stream gives none) and keep(), which copies the pictures as they are now.
// Returns what keep() gave for the closest pair seen; with a time missing there is nothing to compare, and the first reading is kept.
export async function closestPair(read, { now = () => performance.now(), tick = () => new Promise((done) => setTimeout(done, 15)), settle = 300, most = 3000 } = {}) {
  const t0 = now();
  let best = null;
  for (;;) {
    const r = read(), gap = r.colour === null || r.depth === null ? null : Math.abs(r.colour - r.depth);
    if (gap === null) { if (!best) return r.keep(); } else if (!best || gap < best.gap) best = { gap, kept: r.keep() };
    const spent = now() - t0;
    if (best && (best.gap <= TOGETHER_S || (best.gap <= NEAR_S && spent >= settle) || spent >= most)) return best.kept;
    await tick();
  }
}
