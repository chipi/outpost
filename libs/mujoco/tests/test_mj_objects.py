"""A scene's `objects` in the MuJoCo world (the slow loop's (c)): each a coloured box geom named `obj/<id>` standing on the floor at its pose, its size `size_m` and its colour `colour`;
a scene without objects is built as it was; and a camera that looks at a red cube sees red pixels where outpost_mujoco.render.project() puts it.
Run: make test-mujoco, or cd libs/mujoco && MUJOCO_GL=egl uv run --extra mujoco python tests/test_mj_objects.py   (the render step prints SKIP where there is no offscreen OpenGL)"""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")

import mujoco
import numpy as np

from outpost_mujoco import mj_scene
from outpost_mujoco.render import Camera, OffscreenRenderer, look_at, project
from outpost_mujoco.world import load_scene
from runfile import scenefile

failures = []
REPO = Path(__file__).resolve().parents[3]


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


# ---- the scene file's objects reach the world builder ------------------------------------------------------------------------------------------------------------------------
boxes, bounds, meta = load_scene(REPO / "scenes" / "apartment-objects" / "scene.json")
check("load_scene gives the four objects of scenes/apartment-objects with the scene's identity", [o["id"] for o in meta["objects"]] == ["red-cube", "green-cube", "blue-cube", "yellow-cube"]
      and meta["scene_id"] == "apartment-objects", meta.get("scene_id"))
check("a scene with none gives no `objects` key: it is built as it was", "objects" not in load_scene(REPO / "scenes" / "apartment" / "scene.json")[2])
spec = mj_scene.scene_spec(boxes, bounds, meta["objects"])
model = spec.compile()
for o in meta["objects"]:
    gid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, f"obj/{o['id']}")
    p, sz = o["pose"], o["size_m"]
    check(f"obj/{o['id']}: a box geom of size_m, standing on the floor at its pose, in its colour",
          gid >= 0 and model.geom_type[gid] == mujoco.mjtGeom.mjGEOM_BOX and np.allclose(model.geom_size[gid], [v / 2 for v in sz])
          and np.allclose(model.geom_pos[gid], [p["x"], p["y"], sz[2] / 2]) and np.allclose(model.geom_rgba[gid], o["colour"], atol=1e-6), gid)
    q = model.geom_quat[gid]
    check(f"obj/{o['id']}: turned by its yaw about z", abs(2 * math.atan2(q[3], q[0]) - p["yaw"]) < 1e-6 or abs(p["yaw"]) < 1e-9, q)
check("the scene's boxes are there too, unchanged (the apartment's 61 and the floor)", model.ngeom == len(boxes) + 1 + 4, model.ngeom)

# ---- a camera that looks at a red cube sees red where project() puts it --------------------------------------------------------------------------------------------------------
W, H, FOVY = 320, 240, 50.0
objects = [{"id": "red", "kind": "cube", "label": "red cube", "colour": [0.9, 0.05, 0.05, 1.0], "pose": {"x": 0.0, "y": 0.0, "yaw": 0.4}, "size_m": [0.1, 0.1, 0.1]},
           {"id": "green", "kind": "cube", "label": "green cube", "colour": [0.05, 0.8, 0.1, 1.0], "pose": {"x": 0.3, "y": -0.35, "yaw": 0.0}, "size_m": [0.1, 0.1, 0.1]}]
spec = mj_scene.scene_spec([], [-2, 2, -2, 2], objects)
spec.visual.global_.offwidth, spec.visual.global_.offheight = W, H
for g in spec.geoms:
    if g.name == "floor":
        g.rgba = [0.6, 0.6, 0.6, 1.0]
spec.visual.headlight.ambient = [0.6, 0.6, 0.6]
spec.visual.headlight.diffuse = [0.5, 0.5, 0.5]
model = spec.compile()
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)
eye, look = (0.7, -0.5, 0.45), (0.1, -0.15, 0.05)
cam = Camera(W, H, FOVY, eye, tuple(map(tuple, look_at(eye, look))))
try:
    r = OffscreenRenderer(model, W, H, data)
except Exception as e:
    print(f"SKIP the rendered cubes: no offscreen OpenGL here ({type(e).__name__}); set MUJOCO_GL=egl or osmesa")
    print("MJ OBJECTS", "FAIL " + ", ".join(failures) if failures else "PASS")
    sys.exit(1 if failures else 0)
with r:
    rgb, depth = r.render(cam)
for o, want in zip(objects, ("red", "green")):
    top = [o["pose"]["x"], o["pose"]["y"], o["size_m"][2] * 0.75]            # a point on the cube's side / top region, well inside its silhouette
    uv, z = project(cam, [[o["pose"]["x"], o["pose"]["y"], o["size_m"][2] / 2]])
    u, v = int(uv[0][0]), int(uv[0][1])
    px = rgb[v - 1:v + 2, u - 1:u + 2].reshape(-1, 3).mean(axis=0)
    red_ok, green_ok = px[0] > 130 and px[1] < 70 and px[2] < 70, px[1] > 100 and px[0] < 70 and px[2] < 70
    check(f"the {want} cube's centre projects to pixel ({u}, {v}) and the image there is {want} (mean RGB {px.round(0)})", red_ok if want == "red" else green_ok, px)
    check(f"... at the depth project() gives, to within the cube's size (z {float(z[0]):.2f} m, the rendered {float(depth[v, u]):.2f} m)", abs(float(depth[v, u]) - float(z[0])) < 0.08, (float(depth[v, u]), float(z[0])))
red = (rgb[:, :, 0] > 130) & (rgb[:, :, 1] < 70) & (rgb[:, :, 2] < 70)
ys, xs = np.nonzero(red)
check("the red pixels are one blob around the red cube's projected centre, within 10 px", len(xs) > 200 and abs(xs.mean() - project(cam, [[0, 0, 0.05]])[0][0][0]) < 10
      and abs(ys.mean() - project(cam, [[0, 0, 0.05]])[0][0][1]) < 10, (len(xs), xs.mean() if len(xs) else None, ys.mean() if len(ys) else None))

# ---- the world as it is built, lit by the scene and with a rangefinder on board: a frame shows the room, not the sensor's rays ------------------
# (the c9 frames, 2026-12-26: the ultrasonic's 9 rays drawn yellow into every frame, and the cubes' sides near black under the default headlight)
spec = mj_scene.scene_spec([], [-2, 2, -2, 2], objects)                 # no headlight set here: the scene's own light is what is tested
spec.visual.global_.offwidth, spec.visual.global_.offheight = W, H
mount = spec.worldbody.add_body(name="mount", pos=[0.5, 0.0, 0.05])        # its ray runs along -x into the red cube, in the frame
mount.add_site(name="us", pos=[0, 0, 0], quat=[0.7071, 0, -0.7071, 0])
sensor = spec.add_sensor(name="us0", type=mujoco.mjtSensor.mjSENS_RANGEFINDER, objtype=mujoco.mjtObj.mjOBJ_SITE, objname="us")
sensor.intprm[0] = 1                                                     # one value, the distance, as mj_world does
model2 = spec.compile()
data2 = mujoco.MjData(model2)
mujoco.mj_forward(model2, data2)
with OffscreenRenderer(model2, W, H, data2) as r2:
    rgb2, _ = r2.render(cam)
yellow = (rgb2[:, :, 0] > 200) & (rgb2[:, :, 1] > 200) & (rgb2[:, :, 2] < 80)
check("a frame of a world with a rangefinder shows no ray lines (no pure-yellow pixels)", int(yellow.sum()) == 0, int(yellow.sum()))
uv, _ = project(cam, [[0.0, 0.0, 0.05]])
u, v = int(uv[0][0]), int(uv[0][1])
cube = rgb2[v - 1:v + 2, u - 1:u + 2].reshape(-1, 3).mean(axis=0)
floor_px = rgb2[H - 12:H - 2, 4:14].reshape(-1, 3).mean(axis=0)
check(f"under the scene's own light the red cube reads red, not near black (mean RGB {cube.round(0)})", cube[0] > 110 and cube[1] < 60 and cube[2] < 60, cube)
check(f"... and its red is at least half the floor's brightness (floor {floor_px.round(0)})", cube[0] >= 0.5 * float(floor_px.mean()), (cube, floor_px))

print("MJ OBJECTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
