"""The offscreen renderer (outpost_mujoco.render): a known box is found at the pixels the camera model projects it to.
Run: cd libs/mujoco && MUJOCO_GL=egl uv run --extra mujoco python tests/test_render.py

Truth-side code: a navigator may not import it (scripts/check_boundaries.py). Without an OpenGL backend the test prints SKIP and says why."""

import math
import os
import sys

os.environ.setdefault("MUJOCO_GL", "egl")

import mujoco
import numpy as np

from outpost_mujoco import mj_scene
from outpost_mujoco.render import Camera, OffscreenRenderer, look_at, project, render
from outpost_mujoco.world import Box

failures = []
W, H, FOVY = 320, 240, 50.0


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


def rot_of(eye, target):
    return tuple(map(tuple, look_at(eye, target)))


# ---- the camera model, with no GL ------------------------------------------------------------------------------------
cam = Camera(W, H, FOVY, (1.0, 0.0, 0.5), rot_of((1.0, 0.0, 0.5), (0.0, 0.0, 0.5)))
uv, z = project(cam, [(0.0, 0.0, 0.5), (0.0, 0.1, 0.5), (0.0, 0.0, 0.6), (2.0, 0.0, 0.5)])
check("the point looked at is the principal point, at depth = its distance", np.allclose(uv[0], [W / 2, H / 2]) and abs(z[0] - 1.0) < 1e-9, (uv[0], z[0]))
check("world +y is to the right of a camera at +x looking along -x, and +z is up (smaller v)", uv[1][0] > W / 2 and uv[2][1] < H / 2, (uv[1], uv[2]))
check("a point at 0.1 m sideways, 1 m away: fx * 0.1 pixels from the centre", abs(abs(uv[1][0] - W / 2) - cam.fx * 0.1) < 1e-6, uv[1])
check("a point behind the camera has depth <= 0", z[3] < 0, z[3])
check("the fovy is the vertical one: tan(fovy / 2) * fy = height / 2", abs(math.tan(math.radians(FOVY) / 2) * cam.fy - H / 2) < 1e-9)

# ---- a rendered box, found where it projects -------------------------------------------------------------------------
BOX = Box("target", 0.0, 0.0, 0.0, 0.10, 0.06, 0.04, yaw=0.4)     # 12 x 8 x 10 cm on the floor
spec = mj_scene.scene_spec([BOX], [-2, 2, -2, 2])
spec.visual.global_.offwidth, spec.visual.global_.offheight = W, H
for g in spec.geoms:
    g.rgba = [0.9, 0.05, 0.05, 1.0] if g.name == "target" else [0.6, 0.6, 0.6, 1.0]
spec.visual.headlight.ambient = [0.6, 0.6, 0.6]
spec.visual.headlight.diffuse = [0.5, 0.5, 0.5]
model = spec.compile()
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)
gid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "target")

eye, look = (0.45, -0.35, 0.40), (0.0, 0.0, 0.05)
cam = Camera(W, H, FOVY, eye, rot_of(eye, look))
try:
    r = OffscreenRenderer(model, W, H, data)
except Exception as e:                                             # no GL backend on this machine
    print(f"SKIP the rendered box: no offscreen OpenGL here ({type(e).__name__}); set MUJOCO_GL=egl or osmesa")
    print("MJ RENDER", "FAIL " + ", ".join(failures) if failures else "PASS")
    sys.exit(1 if failures else 0)
with r:
    rgb, depth = r.render(cam)
    seg = r.segmentation(cam)
    check("rgb is uint8 (H, W, 3), depth float32 (H, W), segmentation int32 (H, W)",
          rgb.shape == (H, W, 3) and rgb.dtype == np.uint8 and depth.shape == (H, W) and depth.dtype == np.float32 and seg.shape == (H, W) and seg.dtype == np.int32,
          (rgb.shape, rgb.dtype, depth.shape, depth.dtype, seg.dtype))
    on = seg == gid
    check("the box is seen: its pixels exist and are red", on.sum() > 500 and rgb[on][:, 0].mean() > 150 and rgb[on][:, 1].mean() < 80, (int(on.sum()), rgb[on].mean(axis=0)))
    ys, xs = np.nonzero(on)

    c = np.array([BOX.cx, BOX.cy, 0.05])
    ca, sa = math.cos(BOX.yaw), math.sin(BOX.yaw)
    corners = np.array([[c[0] + ca * sx * BOX.hx - sa * sy * BOX.hy, c[1] + sa * sx * BOX.hx + ca * sy * BOX.hy, sz * 0.05 + 0.05]
                        for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    uv, z = project(cam, corners)
    lo, hi = uv.min(axis=0), uv.max(axis=0)
    got_lo, got_hi = np.array([xs.min(), ys.min()], dtype=float), np.array([xs.max() + 1, ys.max() + 1], dtype=float)
    check("the box's rendered pixel extent is its projected corners' bounding box, within 2 px", np.abs(got_lo - lo).max() < 2 and np.abs(got_hi - hi).max() < 2,
          (lo.round(1), got_lo, hi.round(1), got_hi))
    centre_uv, centre_z = project(cam, [c])
    got_centre = np.array([xs.mean() + 0.5, ys.mean() + 0.5])
    check("the centre of the box's pixels is within 6 px of its projected centre", np.abs(got_centre - centre_uv[0]).max() < 6, (got_centre, centre_uv[0]))
    check("depth at the box's pixels lies between its nearest and farthest corner", float(depth[on].min()) > z.min() - 0.01 and float(depth[on].max()) < z.max() + 0.01,
          (float(depth[on].min()), float(depth[on].max()), z.min(), z.max()))
    floor = seg == mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    check("the floor is seen around it", floor.sum() > on.sum() * 5, (int(floor.sum()), int(on.sum())))
    check("the data was not changed by rendering", np.allclose(data.qpos, 0.0) and data.time == 0.0)
    try:
        r.render(Camera(W + 1, H, FOVY, eye, cam.rot))
        check("a camera of another size than the renderer is refused", False)
    except ValueError:
        check("a camera of another size than the renderer is refused", True)

rgb2, depth2 = render(model, cam, data)
check("the one-shot render gives the same frame", np.array_equal(rgb2, rgb) and np.allclose(depth2, depth))

# ---- a box right in front of the camera, in a room the size of an apartment -------------------------------------------
# MuJoCo's near plane grows with the model (map.znear times its extent): in a made apartment with loose cubes, whose extent is 18.2 m, it cut the front off a cube 15 cm ahead of the
# robot's camera, and the floor showed through (2026-12-29)
CLOSE = Box("target", 0.0, 0.0, 0.0, 0.10, 0.05, 0.05)
spec = mj_scene.scene_spec([CLOSE], [-6, 6, -5, 5])
spec.visual.global_.offwidth, spec.visual.global_.offheight = W, H
spec.stat.extent = 18.2
wide = spec.compile()
at = mujoco.MjData(wide)
mujoco.mj_forward(wide, at)
gid = mujoco.mj_name2id(wide, mujoco.mjtObj.mjOBJ_GEOM, "target")
near = Camera(W, H, FOVY, (0.11, 0.0, 0.05), rot_of((0.11, 0.0, 0.05), (0.0, 0.0, 0.05)))      # its side is 6 cm away and fills the frame's middle
with OffscreenRenderer(wide, W, H, at) as r:
    _, depth = r.render(near)
    seg = r.segmentation(near)
    check("a box 6 cm ahead in a large room is drawn whole: its side is seen, at its distance", seg[H // 2, W // 2] == gid and abs(float(depth[H // 2, W // 2]) - 0.06) < 0.002
          and float((seg[:, W // 2] == gid).mean()) > 0.95, (int(seg[H // 2, W // 2]), float(depth[H // 2, W // 2])))
    _, depth = r.render(Camera(W, H, FOVY, (5.5, 0.0, 0.05), rot_of((5.5, 0.0, 0.05), (0.0, 0.0, 0.05))))
    check("... and the depth of one 5.45 m away is still right to 1 cm", abs(float(depth[H // 2, W // 2]) - 5.45) < 0.01, float(depth[H // 2, W // 2]))

print("MJ RENDER", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
