"""The oracle pinned against a MuJoCo render (needs GL and the LDraw meshes; prints SKIP without either). No simulator host, no lock: the world is built in this process.

For each pose the oracle's camera (derived from the profile's stated mount by its own maths) is compared with the world's camera site, and each cube it calls visible is looked for in the render:
the pixel it names must carry that cube's geom id in the segmentation image and its colour in the RGB; each cube it calls hidden must not show its id at its projected pixel. Several poses, turned and
off-centre ones among them, and a second mount (yawed and rolled) to pin the rotation order and signs the real mount (yaw 0, roll 0) cannot.
Run: cd libs/mujoco && MUJOCO_GL=egl uv run --frozen --extra mujoco python ../../apps/perception/tests/rehearsal/test_oracle_pins.py
"""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[3] / "libs" / "runfile" / "tests"))
from helpers import Checks  # noqa: E402

check = Checks("ORACLE PINS")
import world  # noqa: E402

if not (world.REPO / "robots" / "ev3-base" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the oracle pins: no meshes (make ldraw-fetch build-robot ROBOT=lego)")
    sys.exit(0)

import mujoco  # noqa: E402
import numpy as np  # noqa: E402
import oracle as O  # noqa: E402
from outpost_mujoco.mj_world import MjWorld  # noqa: E402
from outpost_mujoco.render import Camera, OffscreenRenderer  # noqa: E402
from outpost_mujoco.world import WorldParams, load_scene  # noqa: E402
from runfile import depthcamera  # noqa: E402
from test_rehearsal_poses import POSES  # noqa: E402

DOMINANT = {"red": lambda r, g, b: r > 1.5 * max(g, b, 1), "green": lambda r, g, b: g > 1.4 * max(r, b, 1), "blue": lambda r, g, b: b > 1.4 * max(r, g, 1),
            "yellow": lambda r, g, b: min(r, g) > 1.5 * max(b, 1) and abs(r - g) < 0.4 * max(r, g, 1)}


def build(edit=None):
    from runfile.profile import load_profile
    prof = load_profile(world.ROBOT / "profile.json", "sim")
    if edit:
        edit(prof.data)
    data = world.profile_data(edit)
    boxes, bounds, meta = load_scene(world.SCENE_FILE)
    xml = (world.ROBOT / "robot.xml").resolve()
    w = MjWorld(boxes, bounds, WorldParams.from_profile(prof), (0.0, 2.3, -math.pi / 2), robot=xml, objects=meta["objects"], scene_id="apartment-objects")
    return w, data, meta["objects"]


def pin(label, edit=None, poses=POSES):
    w, data, objs = build(edit)
    cam = O.Camera.from_profile(data, world.SETTLED, world.MEASURED_WITH)
    model = O.Oracle(cam, world.boxes(), world.objects(), None)
    k = depthcamera.intrinsics(w.params.depth_camera)
    ids = {o["id"]: mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_GEOM, f"obj/{o['id']}") for o in objs}
    seen = hidden_ok = 0
    worst_pos = worst_ang = 0.0
    with OffscreenRenderer(w, k["width"], k["height"]) as r:
        for name, pose in poses:
            try:
                w.reset(pose)
            except ValueError as exc:
                print(f"   {name}: not a valid start in the simulator ({exc}); skipped")
                continue
            for _ in range(60):
                w.step(0, 0, 0.05)      # settle: the kit tips the chassis, and the camera with it (3 s at rest, as the measurement of world.SETTLED)
            pos, rot = w.site_pose("camera")
            sim_pose = w.pose()
            opos, ofwd, oright, odown = cam.frame(sim_pose)
            worst_pos = max(worst_pos, float(np.linalg.norm(np.array(opos) - pos)))
            worst_ang = max(worst_ang, max(math.degrees(math.acos(min(1.0, float(np.dot(np.array(v), rot[:, i]))))) for i, v in enumerate((oright, odown, ofwd))))
            c = Camera(k["width"], k["height"], k["vfov_deg"], tuple(float(v) for v in pos), tuple(tuple(float(v) for v in row) for row in rot))
            rgb, _ = r.render(c)
            seg = r.segmentation(c)
            vis = {o["id"]: (u, v) for o, u, v, _ in model.visible(sim_pose)}
            for o in world.objects():
                u, v, z = cam.project(sim_pose, model.cubes[[x["id"] for x in world.objects()].index(o["id"])].centre)
                inside = z > 0 and 0 <= u < cam.width and 0 <= v < cam.height
                if o["id"] in vis:
                    iu, iv = int(vis[o["id"]][0]), int(vis[o["id"]][1])
                    patch = rgb[max(iv - 2, 0):iv + 3, max(iu - 2, 0):iu + 3].reshape(-1, 3).mean(axis=0)
                    ok = seg[iv, iu] == ids[o["id"]] and DOMINANT[o["label"].split()[0]](*patch)
                    check(f"{label}, {name}: the pixel for {o['id']} ({iu}, {iv}) shows its geom id and its colour", ok, (int(seg[iv, iu]), ids[o["id"]], [round(float(x)) for x in patch]))
                    seen += 1
                elif inside:
                    ok = seg[int(v), int(u)] != ids[o["id"]]
                    check(f"{label}, {name}: {o['id']} the oracle calls hidden does not show its id at its projected pixel ({int(u)}, {int(v)})", ok, int(seg[int(v), int(u)]))
                    hidden_ok += 1
    check(f"{label}: the oracle's camera is the world's camera site: position within 5 mm, axes within 0.5 degree", worst_pos < 0.005 and worst_ang < 0.5, (round(worst_pos, 4), round(worst_ang, 3)))
    check(f"{label}: cubes were seen in the render at several poses", seen >= 12, seen)
    return seen, hidden_ok


def settled():
    """The camera of the robot after 3 s at rest, in the robot's frame, against the test side's own measured numbers (world.SETTLED): pitch within 0.02 degree, x within 1 mm, z within 0.5 mm. The profile's
    standing values are checked against the same numbers in test_rehearsal.py; nothing here reads them."""
    w, data, _ = build()
    out = []
    for start in ((0.0, 2.3, -math.pi / 2), (0.0, 2.3, 0.0), (0.2, -0.4, 0.7), (0.0, 1.0, math.pi / 2)):
        w.reset(start)
        for _ in range(60):
            w.step(0, 0, 0.05)
        pos, rot = w.site_pose("camera")
        x, y, yaw = w.pose()
        f = rot[:, 2]
        dx, dy = pos[0] - x, pos[1] - y
        out.append((math.degrees(math.atan2(-f[2], math.hypot(f[0], f[1]))), dx * math.cos(yaw) + dy * math.sin(yaw), float(pos[2])))
    mean = np.mean(out, axis=0)
    s = world.SETTLED
    check("the settled camera is the measured one (world.SETTLED): pitch, x, z", abs(mean[0] - s["pitch_deg"]) < 0.02 and abs(mean[1] - s["x_m"]) < 0.001 and abs(mean[2] - s["z_m"]) < 0.0005,
          [round(float(v), 4) for v in mean])
    check("... and it does not depend on the start (spread under 0.02 degree)", np.ptp([o[0] for o in out]) < 0.02, [round(o[0], 4) for o in out])
    print(f"settled camera at rest: pitch {mean[0]:.4f} deg (mount {data['sensors']['depth_camera']['mount']['pitch_deg']}), x {mean[1]:.4f} m, z {mean[2]:.4f} m")


def turned(d):
    m = d["sensors"]["depth_camera"]["mount"]
    m["yaw_deg"], m["roll_deg"], m["pitch_deg"] = 12.0, 4.0, 10.0


if __name__ == "__main__":
    pin("the real mount (pitch 15)")
    pin("a yawed and rolled mount (yaw 12, roll 4, pitch 10)", edit=turned)
    settled()
    check.done()
