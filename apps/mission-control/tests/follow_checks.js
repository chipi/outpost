// web/follow.js: a box stays on its thing between two answers of a slow model, and is dropped when the thing cannot be found again. Pictures are drawn here. test_seeing_page.py runs this in its page
// and checks each row: [what, whether, detail].
async () => {
const { follower } = await import("./follow.js"), rows = [], check = (what, ok, detail = null) => rows.push([what, Boolean(ok), detail]);

const W = 160, H = 120;
const wall = (x, y) => 90 + 25 * Math.sin(x / 11) + 12 * Math.sin(y / 7);
function frame(t, turn, thing = true) {
  const px = new Uint8ClampedArray(4 * W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const wx = x + turn, v = wall(wx, y), on = thing && wx >= 70 && wx < 84 && y >= 50 && y < 66, k = 4 * (y * W + x);
    px.set(on ? [y < 58 ? 200 : 150, 40, 30, 255] : [v, v, v + 8, 255], k);
  }
  return { t, w: W, h: H, px };
}
const ROW = [{ label: "mug", x0: 280, y0: 200, x1: 336, y1: 264 }];      // the thing, in the 640 x 480 picture the model saw
const near = (b, x) => Math.abs(b.x0 - x) <= 8 && Math.abs(b.y0 - 200) <= 8;
let F = follower();
F.frame(frame(1, 0));
F.answered(1, ROW, 640, 480);
check("on the picture the model saw: where it said", near(F.boxes(640, 480)[0], 280));
for (let i = 1; i <= 6; i++) F.frame(frame(1 + i * 0.2, i * 6));
check("followed while the robot turns", F.boxes(640, 480).length === 1 && near(F.boxes(640, 480)[0], 280 - 4 * 36), F.boxes(640, 480));
check("... and it says how old the answer is", Math.abs(F.age() - 1.2) < 1e-6, F.age());

F = follower();
for (let i = 0; i <= 6; i++) F.frame(frame(1 + i * 0.2, i * 6));
F.answered(1.4, [{ ...ROW[0], x0: 280 - 48, x1: 336 - 48 }], 640, 480);
check("an answer about an older picture is brought up to the one on show", F.boxes(640, 480).length === 1 && near(F.boxes(640, 480)[0], 280 - 4 * 36), F.boxes(640, 480));
F.frame(frame(2.4, 36, false));
check("a thing that is gone leaves no box", F.boxes(640, 480).length === 0, F.boxes(640, 480));

F = follower();
F.frame(frame(1, 0)); F.frame(frame(1.2, 0));
F.answered(1.1, ROW, 640, 480);
check("a picture that was not shown, with everything still: placed", F.boxes(640, 480).length === 1);
F = follower();
F.frame(frame(1, 0)); F.frame(frame(1.2, 12));
F.answered(1.1, ROW, 640, 480);
check("... with the robot turning: not placed, for where it was is not known", F.boxes(640, 480).length === 0);
return rows;
}
