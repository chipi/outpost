"""The EV3 gate's render on its truth port (RFC-0039's revision of 2026-12-25, R5): `GET /api/sim/render` on ev3_sim.py with robots/ev3-base-oak's profile gives the depth camera's
RGB and depth, with the chassis pose of the same instant; the floor's depth at the camera's centre ray is the analytic one; several threads asking at once are all answered (one thread owns
the GL context); a robot with no camera (robots/ev3-base) answers 404 `no_camera`. The program runs as a subprocess on a free loopback port, as the host service starts it.

Needs the meshes `make build-robot ROBOT=lego` builds, MuJoCo in nxt-web's venv (make sync-gate) and an offscreen OpenGL (MUJOCO_GL=egl, set here): without them it prints SKIP and says why.
Run: make test-gate ROBOT=ev3-base, or robots/nxt-shooterbot/.venv/bin/python apps/ev3-gate/tests/test_sim_render.py"""

import base64
import json
import re
import math
import os
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from ev3test import SIM_PROGRAM, Wire, check, finish

REPO = Path(__file__).resolve().parents[3]
OAK = REPO / "robots" / "ev3-base-oak"
BASE = REPO / "robots" / "ev3-base"
XML = (OAK / "robot.xml").resolve()          # the host resolves the symlink, so the meshes beside the body's file are found

if not (BASE / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the EV3 gate's render: no meshes in {}/meshes (make ldraw-fetch build-robot ROBOT=lego builds them)".format(BASE))
    sys.exit(0)
try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the EV3 gate's render: this interpreter has no mujoco (nxt-web's venv does: make sync-gate)")
    sys.exit(0)

from runfile import depthcamera  # noqa: E402
from runfile.profile import load_profile  # noqa: E402


TOKEN = "render-test-token"        # the render is served only with a token set, which the host service makes per `up`
NO_GL = re.compile(r"EGL|OpenGL|MUJOCO_GL|GLFW|OSMesa|GLX|GL context|libGL", re.I)      # what a machine with no offscreen OpenGL says; any other render failure is a failure


class SimBrick:
    def __init__(self, model, profile, start=(0.0, 0.0, 0.0)):
        env = dict(os.environ, MUJOCO_GL=os.environ.get("MUJOCO_GL", "egl"), OUTPOST_TRUTH_TOKEN=TOKEN)
        self.proc = subprocess.Popen([sys.executable, SIM_PROGRAM, "--model", str(model), "--profile", str(profile), "--start", str(start[0]), str(start[1]), str(start[2]),
                                      "--port", "0", "--truth-port", "0"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        ports = {}
        for line in [self.proc.stdout.readline(), self.proc.stdout.readline()]:
            for what in ("truth on ", "listening on "):
                if what in line:
                    ports[what] = int(line.split(what)[1].split()[0].rsplit(":", 1)[1])
        if len(ports) != 2:
            raise RuntimeError("the program did not start: {!r}".format(self.proc.stdout.read()))
        self.truth_port, self.port = ports["truth on "], ports["listening on "]

    def get(self, path, token=TOKEN):
        try:
            with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:{}{}".format(self.truth_port, path), headers={"Authorization": "Bearer " + token} if token else {}), timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc.stdout.close()


def floor_depth(camera, u, v, k):
    """The z of the camera frame at which the ray through pixel (u, v)'s centre meets the floor z = 0, from the camera's own pose: the analytic value."""
    pos, rot = camera["pos"], camera["rot"]
    ray = [(u + 0.5 - k["cx"]) / k["fx"], (v + 0.5 - k["cy"]) / k["fy"], 1.0]
    world_z = sum(rot[2][j] * ray[j] for j in range(3))             # rot's columns are the camera's axes: world = rot @ ray
    return -pos[2] / world_z if world_z < -1e-9 else None


PROFILE = load_profile(OAK / "profile.json", "sim")
K = depthcamera.intrinsics(PROFILE.get("sensors.depth_camera"))
brick = SimBrick(XML, OAK / "profile.json")
try:
    status, r = brick.get("/api/sim/render")
    if status == 500 and r.get("error") == "render_failed" and NO_GL.search(r.get("detail") or ""):
        print("SKIP the EV3 gate's render: no offscreen OpenGL here ({}); set MUJOCO_GL=egl or osmesa".format(r.get("detail")))
        sys.exit(0)
    check("a render without the token is 401 (the truth's rule)", brick.get("/api/sim/render", token=None)[0] == 401)
    check("the render answers 200 with the frame's size and the pose of the instant", status == 200 and (r["width"], r["height"]) == (640, 480)
          and set(r) >= {"wall_ns", "pose", "z", "rgb", "depth", "camera"}, status)
    rgb, depth_raw = base64.b64decode(r["rgb"]), base64.b64decode(r["depth"])
    check("rgb is height x width x 3 uint8 bytes and depth height x width float32", len(rgb) == 640 * 480 * 3 and len(depth_raw) == 640 * 480 * 4, (len(rgb), len(depth_raw)))
    depth = struct.unpack("<{}f".format(640 * 480), depth_raw)
    check("the image is a picture, not zeros: the floor is lit and the sky is not", max(rgb) > 50 and min(rgb) < max(rgb), (min(rgb), max(rgb)))

    cam = r["camera"]
    cx, cy = cam["pos"][0], cam["pos"][1]
    check("the camera is at the mount: 0.08 m ahead of the chassis and about 0.145 m above the floor (the chassis rocks a degree on its caster)",
          abs(cx - 0.08) < 0.01 and abs(cy) < 0.01 and abs(cam["pos"][2] - 0.145) < 0.01, cam["pos"])
    errs = []
    for v in range(130, 300, 10):
        for u in (320, 100, 540):
            want, got = floor_depth(cam, u, v, K), depth[v * 640 + u]
            if want is not None and want < 3.5:
                errs.append((u, v, round(want, 4), round(got, 4)))
    off = max(abs(a[2] - a[3]) for a in errs)
    check("the floor's depth below the horizon matches the analytic z along the optical axis, within 2 mm, over {} pixels of the centre and two side columns".format(len(errs)),
          len(errs) > 30 and off < 0.002, (len(errs), off, errs[:3]))
    centre = floor_depth(cam, 320, 240, K)
    check("the pixel at the centre (320, 240) reads about 0.55 m (the ray 15 degrees down from 0.145 m), and its depth is the analytic one within 2 mm",
          0.5 < centre < 0.6 and abs(depth[240 * 640 + 320] - centre) < 0.002, (centre, depth[240 * 640 + 320]))
    check("above the horizon the depth is 0, no return (the far plane's pixels are mapped to 0)", all(depth[v * 640 + 320] == 0.0 for v in range(0, 100, 10)), [depth[v * 640 + 320] for v in range(0, 100, 20)])

    # --- one instant: the pose and the image are the same state, while the robot moves ----------------------------------------------------
    w = Wire(brick.port, "render-test")
    w.call("gate.acquire")
    end, worst, n = time.monotonic() + 1.5, 0.0, 0
    while time.monotonic() < end:
        w.call("robot.move", {"left": 100, "right": 100})
        s, m = brick.get("/api/sim/render")
        if s != 200:
            break
        x, y, yaw = m["pose"]
        ahead = (m["camera"]["pos"][0] - x, m["camera"]["pos"][1] - y)
        worst = max(worst, math.hypot(ahead[0] - 0.08 * math.cos(yaw), ahead[1] - 0.08 * math.sin(yaw)))
        n += 1
    check("while it drives at full power the camera is 0.08 m ahead of the pose of the same answer, within 6 mm (a stale pose would be centimetres off), over {} renders".format(n),
          n >= 3 and worst < 0.006, (n, worst))
    moved = brick.get("/api/sim/truth")[1]["pose"][0]
    check("and it did drive", moved > 0.2, moved)
    w.call("gate.release")

    # --- several threads at once: the one render thread answers each ---------------------------------------------------------------------------
    answers = []
    ts = [threading.Thread(target=lambda: answers.append(brick.get("/api/sim/render")[0])) for _ in range(4)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    check("four threads asking at once are all answered 200", answers == [200] * 4, answers)
    w.close()
finally:
    brick.stop()

# --- a robot with no camera --------------------------------------------------------------------------------------------------------------------
vanilla = SimBrick(BASE / "robot.xml", BASE / "profile.json")
try:
    status, r = vanilla.get("/api/sim/render")
    check("a robot whose profile declares no depth camera answers 404 no_camera, not a server error", status == 404 and r == {"error": "no_camera"}, (status, r))
    check("and its truth is as ever", vanilla.get("/api/sim/truth")[0] == 200)
finally:
    vanilla.stop()

finish("test_sim_render")
