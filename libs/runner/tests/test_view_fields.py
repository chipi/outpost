"""`range.view`'s additions for a mapper (RFC-0069 step 4, outpost_runner/image_face.py ViewServer): `free`, `low`, `low_clear`, `origin`, `sensor`, `sigma_m` and `field`, beside the `points` that map_fix@1 reads. A stand-in render, a real Unix
socket, no simulator. It shows that: the fields are the profile's and the picture's (a wall in reach leaves no column free, open space leaves them all, a thing nearer than the camera's minimum is not a free ray, a low box is `low`); `sigma_m` is there only
when the profile names it, and `free` and `field` only when it names `range_m`; `points` are what depthslice.points gives and keep their (x, y) form; and map_fix@1, fed the same views with and without the added fields (as the navigator hands them on:
its `points` only), answers the same, pose and events. It also measures what one view costs.
Run: cd libs/runner && uv run python tests/test_view_fields.py"""

import atexit
import base64
import json
import math
import shutil
import socket
import struct
import sys
import tempfile
import time
from pathlib import Path

from outpost_runner import image_face
from runfile import depthcamera, depthslice

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "libs" / "navcore" / "src"))     # the plugin the views are fed to; the runner imports no navcore, this test does
from navcore.plugins.map_fix import MapFix  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="viewfields-"))
atexit.register(shutil.rmtree, tmp, True)
W, H = 160, 120
MOUNT = {"x_m": 0.08, "y_m": 0.0, "z_m": 0.145, "pitch_deg": 0.0}
BLOCK = {"kind": "depth_image", "sensor": "oak", "source": "image", "width_px": W, "height_px": H, "hfov_deg": 69.0, "range_min_m": 0.8, "range_m": 4.0,
         "noise": {"range_sd_m": 0.02}, "mount": MOUNT}
K = depthcamera.intrinsics(BLOCK)


def render_of(wall_x=None, box=None):
    """The gate's answer for a floor, a wall across x = wall_x (if any) and a box (x, y0, y1, top): each pixel's ray met with each plane, float32 metres along the optical axis."""
    rot, out = depthslice._rotation(MOUNT), []
    for v in range(H):
        for u in range(W):
            d = (1.0, -(u + 0.5 - K["cx"]) / K["fx"], -(v + 0.5 - K["cy"]) / K["fy"])
            dx, dy, dz = (sum(r[i] * d[i] for i in range(3)) for r in rot)
            hits = [-MOUNT["z_m"] / dz] if dz < -1e-9 else []
            for x, y0, y1, top in ([(wall_x, -9, 9, 2.0)] if wall_x else []) + ([box] if box else []):
                if dx > 1e-9:
                    t = (x - MOUNT["x_m"]) / dx
                    if y0 <= MOUNT["y_m"] + t * dy <= y1 and 0 <= MOUNT["z_m"] + t * dz <= top:
                        hits.append(t)
            out.append(min(hits) if hits else 0.0)       # t along d, whose z is 1: the depth along the optical axis
    return {"wall_ns": 1_000_000_000, "width": W, "height": H, "rgb": "", "depth": base64.b64encode(struct.pack(f"<{W * H}f", *out)).decode()}


def serve(name, render, block=BLOCK, sensor="oak"):
    face = image_face.ImageServer(tmp / f"{name}-i.sock", render, sensor, block, min_interval_s=0.0)
    return image_face.ViewServer(tmp / f"{name}-v.sock", face)


def ask(path, method):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(30)
        s.connect(str(path))
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}) + "\n").encode())
        return json.loads(s.makefile().readline())["result"]


def view_of(render, block=BLOCK, **kw):
    with serve("a", lambda: render, block, **kw) as vs:
        return ask(vs.path, "range.view")


# ---- what the fields say ---------------------------------------------------------------------------------------------------------
open_space = view_of(render_of())
check("a view carries points, free, low, low_clear, origin, sensor, sigma_m and field",
      {"status", "captured_at_ns", "points", "free", "low", "low_clear", "origin", "sensor", "sigma_m", "field"} == set(open_space), sorted(open_space))
check("origin is the mount's [x, y, z], the sensor its id, sigma_m the profile's noise.range_sd_m", open_space["origin"] == [0.08, 0.0, 0.145] and open_space["sensor"] == "oak" and open_space["sigma_m"] == 0.02, open_space)
check("field is the horizontal view in radians and the camera's near and far limits",
      abs(open_space["field"]["fov_rad"] - math.radians(69.0)) < 1e-9 and open_space["field"]["near_m"] == 0.8 and open_space["field"]["far_m"] == 4.0, open_space["field"])
check("open space: no point, every column free to the far limit", open_space["points"] == [] and len(open_space["free"]) == depthslice.COLUMNS
      and all(abs(math.hypot(x - 0.08, y) - 4.0) < 0.1 for x, y in open_space["free"]), open_space["free"][:3])
wall = view_of(render_of(wall_x=2.0))
check("a wall in reach: points on it and no free column", len(wall["points"]) > 20 and all(abs(x - 2.0) < 0.02 for x, _ in wall["points"]) and wall["free"] == [], wall["free"])
check("points keep their (x, y) form: two numbers each", all(len(p) == 2 for p in wall["points"]) and all(len(p) == 2 for p in open_space["free"]))
near = view_of(render_of(wall_x=0.5))
check("a wall nearer than the camera's minimum (the depth gives 0 there) is no free ray", near["free"] == [], near["free"])
box = view_of(render_of(box=(1.2, -0.2, 0.2, 0.07)))
check("a low box is in `low`, at its distance, and is no point", box["low"] and all(abs(x - 1.2) < 0.02 for x, _ in box["low"]) and box["points"] == [], box["low"])
check("the floor seen clear beside it is in `low_clear`", box["low_clear"] and all(math.hypot(x, y) > 1.5 for x, y in box["low_clear"]), box["low_clear"][:3])
check("points are depthslice.points on the same depth, as before", [tuple(q) for q in wall["points"]] == depthslice.points(struct.unpack(f"<{W * H}H", image_face.depth_mm(base64.b64decode(render_of(wall_x=2.0)["depth"]), 0.8, 4.0)), W, H, K, MOUNT))
bare = {k: v for k, v in BLOCK.items() if k not in ("noise", "range_m")}
b = view_of(render_of(wall_x=2.0), bare)
check("a profile that names no noise gives no sigma_m, and one with no range_m no free and no field", "sigma_m" not in b and "free" not in b and "field" not in b and b["points"], sorted(b))

# ---- map_fix@1 answers the same with and without them ----------------------------------------------------------------------------
RES, GW, GH = 0.05, 60, 40
GRID = {"res_m": RES, "origin": (0.0, 0.0), "width": GW, "height": GH, "cells": "".join("#" if (x == 51 or y in (0, GH - 1)) else "." for y in range(GH) for x in range(GW))}
TICK = 50_000_000
render = render_of(wall_x=1.55)


def fix_with(answer):
    """map_fix@1 as the navigator feeds it (navigator._ask_views): `captured_at_ns` and `points` of the answer, the robot standing 0.1 m behind where its odometry puts it."""
    p, events = MapFix(), []
    p.know(GRID)
    p.on_odom(0, (0.0, 0.0, 0.0))
    p.place((0.9, 1.0, 0.0))
    for i in range(1, 13):
        p.on_odom(i * TICK, (0.0, 0.0, 0.0))
    p.sight(6 * TICK, [tuple(q) for q in answer["points"]])
    taken = p.fix(lambda **e: events.append(e))
    return taken, p.pose(), events


with serve("m", lambda: render) as vs:
    full = ask(vs.path, "range.view")
    again = ask(vs.path, "range.view")
old = {k: full[k] for k in ("status", "captured_at_ns", "points")}
a, b2 = fix_with(full), fix_with(old)
check("the same view with the added fields and without them: map_fix takes it or not alike, puts the pose where it did, and records the same", a == b2 and a[0] is True, (a, b2))
check("... and that fix moved the belief (the test is not of two do-nothings)", abs(a[1][0] - 0.9) > 0.03, a[1])
check("two views of the same picture are the same answer", full["points"] == again["points"] and full["free"] == again["free"] and full["low"] == again["low"])

# ---- what one view costs --------------------------------------------------------------------------------------------------------
big = {**BLOCK, "width_px": 640, "height_px": 480}
bw, bh = 640, 480
rows = struct.pack(f"<{bw * bh}f", *[1.5] * (bw * bh))
rend = {"wall_ns": 1, "width": bw, "height": bh, "rgb": "", "depth": base64.b64encode(rows).decode()}
vs = serve("t", lambda: rend, big)
vs.view()
t0 = time.perf_counter()
for _ in range(10):
    vs.view()
ms = (time.perf_counter() - t0) * 100
print(f"INFO one view of the profile's 640 by 480 picture takes {ms:.1f} ms here (conversion, points, free and low)")
check("LOW_REACH_M is the chosen 1.8", image_face.LOW_REACH_M == 1.8)

print(f"VIEW FIELDS {'FAIL' if failures else 'PASS'}")
sys.exit(1 if failures else 0)
