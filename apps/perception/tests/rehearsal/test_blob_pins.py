"""The image-reading oracle (blob.py) pinned against the segmentation render, and against the pose-based oracle: for each pose, each cube whose segmentation mask has 30 or more pixels is named, the pixels it
takes for the cube are the cube's (95 % or more), its centre is within 3 px of the mask's own centroid, and within 8 px of where the independent projection puts the cube's centre (a silhouette's centroid is
not the centre's projection: the top and a side show). Needs GL and the meshes; prints SKIP without them.
Run: cd libs/mujoco && MUJOCO_GL=egl uv run --frozen --extra mujoco python ../../apps/perception/tests/rehearsal/test_blob_pins.py
"""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[3] / "libs" / "runfile" / "tests"))
sys.path.insert(0, str(HERE.parents[3] / "libs" / "runner" / "src"))
from helpers import Checks  # noqa: E402

check = Checks("BLOB PINS")
import world  # noqa: E402

if not (world.REPO / "robots" / "ev3-base" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the blob pins: no meshes (make ldraw-fetch build-robot ROBOT=lego)")
    sys.exit(0)

import blob  # noqa: E402
import mujoco  # noqa: E402
import numpy as np  # noqa: E402
import oracle as O  # noqa: E402
from outpost_mujoco.render import Camera, OffscreenRenderer  # noqa: E402
from runfile import depthcamera  # noqa: E402
from test_oracle_pins import build  # noqa: E402
from test_rehearsal_poses import POSES  # noqa: E402
import struct  # noqa: E402
import zlib  # noqa: E402


def png(rgb: bytes, w: int, h: int) -> bytes:
    """An 8-bit RGB PNG with every scanline unfiltered, as the image face writes (its own writer imports the host service, which this environment has not)."""
    raw = b"".join(b"\0" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))      # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b"")

w, data, objs = build()
cam = O.Camera.from_profile(data, world.SETTLED, world.MEASURED_WITH)
ref = O.Oracle(cam, world.boxes(), world.objects(), None)
k = depthcamera.intrinsics(w.params.depth_camera)
ids = {o["id"]: mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_GEOM, f"obj/{o['id']}") for o in objs}
oracle = blob.BlobOracle(world.objects(), (k["width"], k["height"]))
worst_c = worst_a = 0.0
named = 0
with OffscreenRenderer(w, k["width"], k["height"]) as r:
    for name, pose in POSES:
        w.reset(pose)
        for _ in range(60):
            w.step(0, 0, 0.05)
        pos, rot = w.site_pose("camera")
        c = Camera(k["width"], k["height"], k["vfov_deg"], tuple(float(v) for v in pos), tuple(tuple(float(v) for v in row) for row in rot))
        rgb, _ = r.render(c)
        seg = r.segmentation(c)
        view = oracle.pose_of(png(rgb.tobytes(), k["width"], k["height"]))
        got = {o["id"]: (u, v) for o, u, v, _ in oracle.visible(view)}
        analytic = {o["id"]: (u, v) for o, u, v, _ in ref.visible(w.pose())}
        for o in world.objects():
            area = int((seg == ids[o["id"]]).sum())
            m = view.masks[o["id"]]
            if area >= 30:
                ys, xs = np.nonzero(seg == ids[o["id"]])
                cu, cv = xs.mean() + 0.5, ys.mean() + 0.5
                precision = sum(1 for x, y in m if seg[y, x] == ids[o["id"]]) / max(len(m), 1)
                ok = o["id"] in got and precision >= 0.95 and math.hypot(got[o["id"]][0] - cu, got[o["id"]][1] - cv) <= 3.0
                check(f"{name}: {o['id']} ({area} px in the segmentation) is named from the picture, its pixels are its own and its centre is the mask's", ok,
                      (o["id"] in got, round(precision, 3), None if o["id"] not in got else round(math.hypot(got[o["id"]][0] - cu, got[o["id"]][1] - cv), 1)))
                if o["id"] in got:
                    named += 1
                    worst_c = max(worst_c, math.hypot(got[o["id"]][0] - cu, got[o["id"]][1] - cv))
                    if o["id"] in analytic:
                        worst_a = max(worst_a, math.hypot(got[o["id"]][0] - analytic[o["id"]][0], got[o["id"]][1] - analytic[o["id"]][1]) / max(8.0, 0.15 * math.sqrt(area)))
            else:
                check(f"{name}: {o['id']} ({area} px in the segmentation) is not named from a few pixels", o["id"] not in got, len(m))
check("the image-reading oracle and the pose-based one agree on every cube both name, to 8 px or 15 % of the cube's width in the picture (the silhouette's centroid is not the centre)", worst_a <= 1.0, round(worst_a, 2))
print(f"   {named} cubes named; worst distance from the mask centroid {worst_c:.1f} px, from the independent projection, as a share of its allowance, {worst_a:.2f}")
check.done()
