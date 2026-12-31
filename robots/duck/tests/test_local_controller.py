"""The local-controller seam (RFC-0025 section 3.7, R3): a fifth plugin interface between the follower and the guards. `rules@1` hands the
follower's command back as it is (the default, both profiles); `learned@<sha8>` runs an ONNX residual policy with NVIDIA's observation and
`microduck-nav`'s residual action (limits, never faster than asked, slew, stale gives zero), brakes on a non-finite input, and is refused on
a real robot. The guards stay above it. A tiny random-weight ONNX is written here, by hand, so no extra package is needed. No simulator.
Run: cd robots/duck && uv run python tests/test_local_controller.py"""

import argparse
import atexit
import collections
import hashlib
import io
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import numpy as np

from duck import payload, plugins
from duck.nav import run as nav_run
HOME = __import__("sys").modules[nav_run.Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
from duck.nav import server
from navcore.follow import Twist
from duck.nav.run import Navigator
from duck.nav.runlog import JOINTS
from navcore.side_drops import SuspectMemory
from navcore import interfaces
from duck.plugins.learned import NAV_JOINTS, Learned, ResidualCommand, axial_factors, brake_action, far_floor, observation
from navcore.plugins.rules import Rules
from duck.plugins.tof8x8 import Tof8x8, rotate
from duck.profile import load
from runfile import build, modelrecord
from runfile.profile import Profile, merge_variant, validate_profile

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


SIM, REAL = load("sim"), load(None)
tmp = Path(tempfile.mkdtemp(prefix="local-controller-"))
atexit.register(shutil.rmtree, tmp, True)
NS = 1_000_000_000


from handonnx import DECLARED, write_onnx  # noqa: E402  (a tiny ONNX, written by hand)


rng = random.Random(0)
RANDOM = write_onnx(tmp / "random.onnx", [rng.uniform(-0.05, 0.05) for _ in range(1343 * 3)], [0.0, 0.0, 0.0])
PUSH = write_onnx(tmp / "push.onnx", [0.0] * (1343 * 3), [1.0, 1.0, 1.0], input_name="observations", output_name="residuals")
SHORT = write_onnx(tmp / "short.onnx", [0.0] * (10 * 3), [0.0, 0.0, 0.0], width=10)

# the numbers the models trained so far were trained with, as `outpost-runner model import` writes them into a record (runfile.modelrecord)
DEFAULT = np.array([modelrecord.DEFAULT_POSE[n] for n in NAV_JOINTS])
FLOOR_VALIDITY_M = modelrecord.FLOOR_VALIDITY_M
RESIDUAL = {"limits": modelrecord.LIMITS, "slew": modelrecord.SLEW, "max_age": modelrecord.MAX_AGE_S, "max_lateral_ratio": modelrecord.LATERAL_RATIO}
RATES = {50: ("Mjlab-Nav-MicroDuck", 0.02, 0.12), 10: ("Mjlab-Nav-Deploy-MicroDuck", 0.1, 0.0)}      # M2a and M2b: task, policy step s, lateral limit m/s
RAWP = json.loads(Path(SIM.meta["path"]).read_text())


def sha_of(model):
    return hashlib.sha256(Path(model).read_bytes()).hexdigest()


def with_record(model, rate=50):
    """A copy of `model` in its own folder with the record `outpost-runner model import` writes for a model trained at `rate` (50 or 10 Hz) beside it."""
    dest = tmp / f"r{rate}" / Path(model).name
    if not dest.exists():
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(model, dest)
        Path(str(dest) + ".json").write_text(json.dumps(modelrecord.for_model(sha_of(model), "duck", "local_controller", *RATES[rate])))
    return dest


def naming(model, options=None, raw=None):
    """The duck's sim profile naming `model` by its sha256, with `models.local_controller.options` as given (None: the key left out)."""
    raw = json.loads(json.dumps(raw or RAWP))
    sha = sha_of(model)
    entry = {"sha256": sha, **({} if options is None else {"options": options})}
    raw["variants"]["sim"].update({"plugins": {**raw["plugins"], "local_controller": f"learned@{sha[:8]}"}, "models": {"local_controller": entry}})
    return Profile(merge_variant(validate_profile(raw), "sim"), "sim")


def learned(model, rate=50, **options):
    """The learned controller as a run builds it: the model the profile names, its record beside it, the options the profile's."""
    return Learned(naming(model, options or None), with_record(model, rate))

# ---- the interface, and rules@1 as the identity ---------------------------------------------------------------------------------
check("a fifth interface: LocalController, in the plugins' INTERFACES", plugins.INTERFACES.get("local_controller") is interfaces.LocalController)
check("rules@1 is registered", plugins.REGISTRY.get("rules@1") is Rules)
for variant, p in (("sim", SIM), ("real", REAL)):
    check(f"the {variant} profile names rules@1 for the local controller", p.plugins.data.get("local_controller") == "rules@1", p.plugins.data)
    loaded = plugins.load(p)
    check(f"... and loads it as a LocalController ({variant})", isinstance(loaded["local_controller"], interfaces.LocalController)
          and loaded["local_controller"].ident == "rules@1", loaded.get("local_controller"))
raw = json.loads((Path(SIM.meta["path"])).read_text())
old = json.loads(json.dumps(raw))
del old["plugins"]["local_controller"]
check("a stored profile that names none still validates (absent means rules@1)", validate_profile(old) is not None)
tw = Twist(0.21, -0.4)
ctrl = Rules(SIM)
check("rules@1 returns the follower's command itself, whatever it is handed",
      ctrl.command(tw, [({"distance_mm": [1] * 64}, 0.0)], {"imu": {}}, Twist(9.0, 9.0)) is tw and ctrl.command(Twist(), [], None, Twist()) == Twist())
check("rules@1's identity string and record", ctrl.ident == "rules@1" and ctrl.describe()["ident"] == "rules@1")


# ---- a navigator from the duck's real plugins, its sockets replaced (as test_anomaly does) ----------------------------------------
class Rpc:
    def __init__(self, grid=None):
        self.calls, self.grid, self.status = [], grid, {"state": {}}

    def call(self, method, params=None):
        self.calls.append((method, params))
        if method == "map.grid":
            return dict(self.grid)
        if method == "map.status":
            return self.status
        return {}


def make_grid(width, height, res=0.05):
    return {"res_m": res, "origin": [0.0, 0.0], "width": width, "height": height, "cells": "." * (width * height)}


def navigator(controller=None, pose=(1.0, 2.5, 0.0), nearest_mm=600, cap=None, profile=REAL):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(), Rpc(make_grid(100, 100))
    nav.configure(profile)
    nav.localisation.bind(nav.mapd)
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], [], [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = nearest_mm
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    nav.speed_cap = cap
    if controller is not None:
        nav.controller = controller
    return nav


def rows(nav):
    return [json.loads(line) for line in nav._log.getvalue().splitlines()]


def sent(nav):
    return [p for m, p in nav.robot.calls if m == "robot.move"]


class Push:
    """A controller that pushes forward whatever it is told, and notes what it was handed."""
    name, version, ident, lateral = "push", 1, "push@1", False

    def __init__(self, vx=0.3, vyaw=0.0):
        self.out, self.seen = Twist(vx, vyaw), []

    def bind(self, profile): pass
    def reset(self): self.seen.append("reset")
    def describe(self): return {"name": "push", "ident": self.ident}

    def command(self, requested, ranges, body, applied):
        self.seen.append((requested, list(ranges), body, applied))
        return self.out


plain = navigator()
check("a navigator built with no override has rules@1 as its controller", plain.controller.ident == "rules@1", plain.controller)
out = plain.go_to((4.0, 2.5), 1.0)
tick = [r for r in rows(plain) if "applied" in r]
check("rules@1: a tick records requested and applied only, as before (no `local`), the two equal when nothing caps them",
      tick and all("local" not in r and r["requested"]["vx"] == r["applied"]["vx"] for r in tick), tick[:1])
check("rules@1: the calibration event is the one it was (no controller entry)", "local_controller" not in json.dumps([r for r in rows(plain) if r.get("event") == "calibration"]))

# ---- the guards stay above it ----------------------------------------------------------------------------------------------------
push = Push(0.3)
nav = navigator(push, nearest_mm=100)        # a return inside the emergency distance: the reflex must fire
nav.go_to((4.0, 2.5), 1.5)
ev = [r.get("event") for r in rows(nav)]
check("the controller pushes 0.3 m/s forward, a return 0.1 m ahead: the reflex fires", "reflex_stop" in ev, collections.Counter(ev))
check("... and no forward command was ever sent", sent(nav) and all(c["vx"] == 0.0 for c in sent(nav)), sent(nav)[:3])
check("the controller was handed the follower's command, the range history and the last applied command",
      any(isinstance(s, tuple) and s[0].vx > 0 and s[3] == Twist() for s in push.seen), push.seen[:2])

nav = navigator(Push(0.25), cap=0.1)
nav.go_to((4.0, 2.5), 1.0)
tick = [r for r in rows(nav) if r.get("applied", {}).get("vx") not in (None,) and r["requested"]["vx"] > 0]
check("a controller that is not rules@1: the tick records the follower's command as requested, the controller's as local, the capped one as applied",
      tick and all(r["local"] == {"vx": 0.25, "vyaw": 0.0} and r["applied"]["vx"] == 0.1 and r["requested"]["vx"] == 0.3 for r in tick), tick[:1])
check("the speed cap still applies to what the controller asked for", all(c["vx"] <= 0.1 + 1e-9 for c in sent(nav)), sent(nav)[:3])
nxt = [s for s in nav.controller.seen if isinstance(s, tuple)]
check("the next tick's `applied` is what was sent (0.1), not what the controller asked", any(abs(s[3].vx - 0.1) < 1e-9 for s in nxt[1:]), [s[3] for s in nxt[:4]])
check("a goal's start resets the controller", nav.controller.seen[0] == "reset", nav.controller.seen[:1])

# ---- the residual action: microduck-nav's hand cases (test_c5_residual_action.py), ported ------------------------------------------
DT = 0.02


def term(prev=None, dt=DT):
    t = ResidualCommand(dt, **RESIDUAL)
    t.previous = np.array(prev if prev is not None else [0.0, 0.0, 0.0], dtype=np.float64)
    return t


def run(t, requested, action, age=0.0, have=True):
    return t.process(np.array(requested, dtype=np.float64), np.array(action, dtype=np.float64), have, age)


t = ResidualCommand(DT, **RESIDUAL)
check("the record's numbers today are the contract: limits (0.35, 0.12, 0.75), slew (1, 1, 3), 0.25 s, lateral 0.35 of forward",
      list(t.limits) == [0.35, 0.12, 0.75] and list(t.slew) == [1.0, 1.0, 3.0] and t.max_age == 0.25 and t.max_lateral_ratio == 0.35)
norm = math.hypot(0.35, 0.12)
scale = 0.3 / norm
c = run(term(prev=[0.35 * scale, 0.12 * scale, 0.75]), [0.3, 0.0, 0.5], [1.0, 1.0, 1.0])
check("each axis is clamped and the speed cap scales translation to the request",
      abs(c[0] - 0.35 * scale) < 1e-6 and abs(c[1] - 0.12 * scale) < 1e-6 and abs(c[2] - 0.75) < 1e-6 and abs(math.hypot(c[0], c[1]) - 0.3) < 1e-6, c)
check("an action is clipped to [-1, 1]", np.array_equal(run(term(prev=[0.2, 0, 0]), [0.2, 0, 0], [5.0, 0, 0]), run(term(prev=[0.2, 0, 0]), [0.2, 0, 0], [1.0, 0, 0])))
check("never faster than requested when unslewed", all(math.hypot(*run(term(prev=[0.15, 0, 0]), [0.15, 0, 0], [f, l, 0.0])[:2]) <= 0.15 + 1e-6
                                                       for f in (-1.0, 0.0, 0.4, 1.0) for l in (-1.0, 0.0, 1.0)))
check("no reverse", run(term(prev=[0, 0, 0]), [0.1, 0, 0], [-1.0, 0, 0])[0] == 0.0)
check("forward slews at 1 m/s^2: 0.02 in one 20 ms step", abs(run(term(), [0.3, 0, 0], [0, 0, 0])[0] - 0.02) < 1e-9)
check("yaw slews at 3 rad/s^2: 0.06 in one step", abs(run(term(), [0.2, 0, 0.75], [0, 0, 0])[2] - 0.06) < 1e-9)
t = term()
for _ in range(10):
    c = run(t, [0.2, 0, 0], [0, 0, 0])
check("the request is reached after ten ticks", abs(c[0] - 0.2) < 1e-6, c)
check("a brake slews down, not jumps: 0.3 to 0.28", abs(run(term(prev=[0.3, 0, 0]), [0.3, 0, 0], [-1.0, 0, 0])[0] - 0.28) < 1e-9)
check("a slewed speed can exceed a lowered request: 0.3 held at 0.28 against a 0.1 request", abs(run(term(prev=[0.3, 0, 0]), [0.1, 0, 0], [0, 0, 0])[0] - 0.28) < 1e-9)
c = run(term(prev=[0.1, 0.12, 0.0]), [0.1, 0, 0], [0, 1.0, 0])
check("lateral stays inside 0.35 of forward", abs(c[1]) <= 0.35 * c[0] + 1e-7 and run(term(prev=[0, 0, 0]), [0, 0.1, 0], [0, 0, 0])[1] == 0.0, c)
t = term(prev=[0.3, 0.1, 0.5])
check("a zero request stops at once, even while moving, and the next one restarts from zero",
      run(t, [0, 0, 0], [1, 1, 1]).tolist() == [0.0, 0.0, 0.0] and abs(run(t, [0.2, 0, 0], [0, 0, 0])[0] - 0.02) < 1e-9)
check("a frame older than 0.25 s, or none, stops at once",
      run(term(prev=[0.3, 0, 0]), [0.3, 0, 0], [0, 0, 0], age=0.26).tolist() == [0.0, 0.0, 0.0]
      and run(term(prev=[0.3, 0, 0]), [0.3, 0, 0], [0, 0, 0], have=False).tolist() == [0.0, 0.0, 0.0])
check("exactly 0.25 s is still fresh", abs(run(term(prev=[0.3, 0, 0]), [0.3, 0, 0], [0, 0, 0], age=0.25)[0] - 0.3) < 1e-9)
t = term(prev=[0.3, 0, 0])
run(t, [0.3, 0, 0], [0, 0, 0], age=1.0)
check("after a stop the next command restarts from zero", abs(run(t, [0.3, 0, 0], [0, 0, 0], age=0.0)[0] - 0.02) < 1e-9)


def deployed(action, requested, prev, have, age, dt):
    """NVIDIA's command_from_action (nav_pad.py:104-116) as microduck-nav's test states it."""
    lim, slew = np.array([0.35, 0.12, 0.75]), np.array([1.0, 1.0, 3.0])
    cmd = requested + np.clip(action, -1.0, 1.0) * lim
    cmd = np.clip(cmd, [0.0, -lim[1], -lim[2]], lim)
    req_speed, speed = np.linalg.norm(requested[:2]), max(np.linalg.norm(cmd[:2]), 1e-6)
    cmd[:2] *= min(req_speed / speed, 1.0)
    cmd = prev + np.clip(cmd - prev, -slew * dt, slew * dt)
    cmd[1] = np.clip(cmd[1], -0.35 * cmd[0], 0.35 * cmd[0])
    if not requested.any() or not have or age > 0.25:
        cmd[:] = 0.0
    return cmd


g = np.random.default_rng(0)
worst = 0.0
for _ in range(300):
    rq = np.array([g.uniform(0, 0.35), g.uniform(-0.1, 0.1), g.uniform(-0.75, 0.75)])
    ac, pv, age = g.uniform(-1.5, 1.5, 3), np.array([g.uniform(0, 0.35), g.uniform(-0.12, 0.12), g.uniform(-0.75, 0.75)]), float(g.uniform(0, 0.4))
    worst = max(worst, float(np.abs(term(prev=pv).process(rq, ac, True, age) - deployed(ac, rq, pv, True, age, DT)).max()))
check("300 random cases equal the deployment function's", worst < 1e-9, worst)
check("the brake is a full back-off with no steering residual", list(brake_action()) == [-1.0, 0.0, 0.0])


# ---- the observation: NVIDIA's 1343 -----------------------------------------------------------------------------------------------
def frame(mm=1000, status=5, seq=0):
    return {"rows": 8, "cols": 8, "distance_mm": [mm] * 64, "status": [status] * 64, "t_ns": seq, "seq": seq}


def body_state(gyro=(0.1, 0.2, 0.3), quat=(1.0, 0.0, 0.0, 0.0), vel=0.0):
    return {"imu": {"quat": list(quat), "gyro": list(gyro)}, "joints": [0.01 * i for i in range(len(JOINTS))], "velocities": [vel] * len(JOINTS),
            "odom": {"position": [0.0, 0.0, 0.2]}, "frames": {"tof": {"pos": [0.08, 0.0, 0.11], "quat": [1.0, 0.0, 0.0, 0.0]}}}


valid = set(SIM.sensors.tof8x8.valid_status)
o = observation(Twist(0.25, 0.4), [(frame(1000), 0.0)], body_state(), Twist(0.1, 0.2), valid, step_s=0.1, previous_action=np.array([0.5, -0.5, 0.25]),
                joint_velocity=np.zeros(14), axial=None, floor=None, default=DEFAULT, floor_validity_m=FLOOR_VALIDITY_M)
check("the vector is 1343 floats, all finite", o.shape == (1343,) and np.isfinite(o).all(), o.shape)
check("0-2 the gyro, 3-5 the gravity in the body frame (down, level)", o[0:3].tolist() == [np.float32(0.1), np.float32(0.2), np.float32(0.3)]
      and np.allclose(o[3:6], [0.0, 0.0, -1.0], atol=1e-6), o[:6])
check("6-19 fourteen joints less the default pose, the mouth dropped (left hip roll 0.01 - (-0.0873); right hip yaw is the 10th of robotd's 15)",
      abs(o[7] - 0.0973) < 1e-6 and abs(o[6 + 9] - 0.10) < 1e-6 and abs(o[6 + 13] - (0.14 + 0.4530)) < 1e-6, o[6:20])
check("34-36 the previous action, 37-39 the request (vx, 0, vyaw), 40-49 zeros, 50-52 the applied command",
      o[34:37].tolist() == [0.5, -0.5, 0.25] and np.allclose(o[37:40], [0.25, 0.0, 0.4]) and not o[40:50].any() and np.allclose(o[50:53], [0.1, 0.0, 0.2]), o[34:53])
check("the newest tick is last: its 64 ranges in metres (1.0) then its 64 valid flags (1.0)",
      np.allclose(o[53 + 9 * 128:53 + 9 * 128 + 64], 1.0) and np.allclose(o[53 + 9 * 128 + 64:53 + 10 * 128], 1.0), o[53 + 9 * 128:53 + 9 * 128 + 4])
check("the nine ticks before it have no frame: zeros, not valid, aged 1 s", not o[53:53 + 9 * 128].any() and np.allclose(o[1333:1342], 1.0) and abs(o[1342]) < 1e-9, o[1333:])
bad = frame(5000, status=5)
bad["distance_mm"][1] = 100
bad["status"][2] = 255
o = observation(Twist(0.25, 0), [(bad, 0.0)], body_state(), Twist(), valid, step_s=0.1, previous_action=np.zeros(3), joint_velocity=np.zeros(14), axial=None, floor=None, default=DEFAULT, floor_validity_m=FLOOR_VALIDITY_M)
last = o[53 + 9 * 128:53 + 10 * 128]
check("a return under 0.12 m, over 4 m or with a no-target status is written 0 and its flag 0 (a missing return is not free space)",
      last[0] == 0 and last[64] == 0 and last[1] == 0 and last[65] == 0 and last[2] == 0 and last[66] == 0, last[:3])
hist = [(frame(1000 + 100 * k, seq=k), 0.05 + 0.1 * (4 - k)) for k in range(5)]
o = observation(Twist(0.25, 0), hist, body_state(), Twist(), valid, step_s=0.1, previous_action=np.zeros(3), joint_velocity=np.zeros(14), axial=None, floor=None, default=DEFAULT, floor_validity_m=FLOOR_VALIDITY_M)
ages = o[1333:1343]
check("a history of frames 0.1 s apart fills the ticks oldest first, each with its own age (0.05 s for the newest)",
      abs(ages[9] - 0.05) < 1e-6 and abs(ages[8] - 0.05) < 1e-6 and ages[:5].min() >= 0 and abs(o[53 + 9 * 128] - 1.4) < 1e-5, (ages, o[53 + 9 * 128]))

# ---- parity with microduck-nav's training observation (R4): the golden vectors the training code builds, rebuilt here ----------------
GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "obs_parity.json").read_text())
DEPLOY = json.loads((Path(__file__).parent / "fixtures" / "obs_parity_deploy.json").read_text())


def golden_frame(axial_m, profile, golden=GOLDEN):
    """A training frame (optical-axis metres, 0 where the zone gave nothing) as this profile's sensor would report it."""
    t = profile.sensors.tof8x8
    factor = np.array(golden["zone_axial_factor"]) if t.mount.range_kind == "radial" else np.ones(64)
    mm = np.array(axial_m) / factor * 1000.0
    status = [t.valid_status[0] if m > 0 else t.no_target_status for m in axial_m]
    return {"rows": 8, "cols": 8, "distance_mm": mm.tolist(), "status": status, "t_ns": 0, "seq": 0}


for golden, label in ((GOLDEN, "50 Hz"), (DEPLOY, "10 Hz")):
    for profile in (SIM, REAL):
        kind = profile.sensors.tof8x8.mount.range_kind
        axial = axial_factors(Tof8x8(profile))
        for st in golden["states"]:
            enc = [p + b for p, b in zip(st["joint_pos"], st["backlash"])]
            enc.insert(JOINTS.index("mouth"), 0.0)
            vel = list(st["joint_vel"])
            vel.insert(JOINTS.index("mouth"), 0.0)
            body = {"imu": {"quat": st["quat"], "gyro": st["gyro"]}, "joints": enc, "velocities": vel}
            ranges = [(golden_frame(f["axial_m"], profile, golden), f["age_s"]) for f in st["frames"]]
            got = observation(Twist(st["requested"][0], st["requested"][2]), ranges, body, Twist(st["applied"][0], st["applied"][2]),
                              set(profile.sensors.tof8x8.valid_status), step_s=golden["step_s"], previous_action=np.array(st["previous_action"]),
                              joint_velocity=np.array(st["joint_vel"]), axial=axial, floor=None, default=DEFAULT, floor_validity_m=FLOOR_VALIDITY_M)
            want = np.array(st["observation"])
            worst = int(np.abs(got - want).argmax())
            check(f"parity with the training observation at {label}, {st['name']} state, {kind} ranges: all 1343 within 1e-6",
                  np.abs(got - want).max() <= golden["tolerance"], f"worst slot {worst}: {got[worst]} vs {want[worst]}")

# ---- the learned controller ------------------------------------------------------------------------------------------------------------
check("the model's control step is the training env's step_dt (50 Hz), the history's spacing", abs(RATES[50][1] - GOLDEN["step_s"]) < 1e-9, GOLDEN["step_s"])
check("the 14 joints are the training env's, in its order, less the mouth", list(NAV_JOINTS) == GOLDEN["joints"], (NAV_JOINTS, GOLDEN["joints"]))
check("their default pose is the training env's", np.allclose(DEFAULT, GOLDEN["default_pose"], atol=1e-6), (DEFAULT, GOLDEN["default_pose"]))
check("the simulator's radial ranges become optical-axis depths by the training grid's own factors, the real duck's (axial) are left alone",
      np.allclose(learned(RANDOM, 50).axial, GOLDEN["zone_axial_factor"], atol=1e-6) and np.allclose(axial_factors(Tof8x8(REAL)), 1.0))

sha = hashlib.sha256(RANDOM.read_bytes()).hexdigest()
ln = learned(RANDOM, 50)
check("it names itself learned@<8 of the model's sha256>", ln.ident == f"learned@{sha[:8]}" and isinstance(ln, interfaces.LocalController), ln.ident)
d = ln.describe()
check("it records the model's full sha256 and its input and output", d["model"]["sha256"] == sha and d["model"]["input"] == {"name": "obs", "shape": [1, 1343]}
      and d["model"]["output"] == {"name": "action", "shape": [1, 3]} and d["ident"] == ln.ident, d)
check("the input's name is read from the file, not assumed", learned(PUSH, 50).describe()["model"]["input"]["name"] == "observations")
try:
    learned(SHORT, 50)
    wrong = False
except ValueError as e:
    wrong = "1343" in str(e)
check("a model whose input is not 1343 wide is refused, naming it", wrong)
try:
    learned(tmp / "missing.onnx", 50)
    gone = False
except (OSError, ValueError):
    gone = True
check("a model file that is not there is refused", gone)

ln = learned(RANDOM, 50)
applied, outs = Twist(), []
for i in range(6):
    body = body_state(vel=0.01 * i)
    rngs = [(frame(800 + 20 * k + i), 0.04 + 0.066 * (3 - k)) for k in range(4)]
    out = ln.command(Twist(0.3, 0.2), rngs, body, applied)
    outs.append(out)
    applied = out
check("a random-weight model runs six ticks: finite, never faster than asked (0.3), no reverse, within the yaw limit",
      all(isinstance(x, Twist) and math.isfinite(x.vx) and math.isfinite(x.vyaw) and 0.0 <= x.vx <= 0.3 + 1e-9 and abs(x.vyaw) <= 0.75 for x in outs), outs)
check("... slewed from standing: no tick jumps more than 0.1 m/s (1 m/s^2 over a 0.1 s tick)",
      all(abs(b.vx - a.vx) <= 0.1 + 1e-9 for a, b in zip([Twist()] + outs, outs)), outs)
push = learned(PUSH, 50)
out = push.command(Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist(0.3, 0.0))
check("a model that pushes every residual to +1 cannot go faster than the follower: vx stays at or under 0.3", 0.0 < out.vx <= 0.3 + 1e-9, out)
side_on = learned(PUSH, 50, lateral=True)
args_on = (Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist(0.3, 0.0))
out_on = side_on.command(*args_on)
check("lateral off (the default): vy is 0 and vx, vyaw are what they were; Twist(vx, vyaw) still reads as it did",
      out.vy == 0.0 and Twist(0.1, 0.2) == Twist(0.1, 0.2, 0.0) and Twist(0.1, 0.2).vy == 0.0 and learned(PUSH, 50).lateral is False, out)
check("lateral on: the same vx and vyaw, and the residual's sideways reaches the command, inside 0.12 and 0.35 of vx",
      out_on.vx == out.vx and out_on.vyaw == out.vyaw and 0.0 < out_on.vy <= 0.12 and out_on.vy <= 0.35 * out_on.vx + 1e-9, (out, out_on))
check("lateral on, the 10 Hz model (lateral limit 0): vy is 0", learned(PUSH, 10, lateral=True).command(*args_on).vy == 0.0)
check("the applied vy is in the observation (50-52: vx, vy, vyaw); the request's lateral stays 0",
      np.allclose(observation(Twist(0.25, 0.4), [(frame(1000), 0.0)], body_state(), Twist(0.1, 0.2, 0.03), valid, step_s=0.1, previous_action=np.zeros(3),
                  joint_velocity=np.zeros(14), axial=None, floor=None, default=DEFAULT, floor_validity_m=FLOOR_VALIDITY_M)[[37, 38, 39, 50, 51, 52]], [0.25, 0.0, 0.4, 0.1, 0.03, 0.2]))
check("lateral off and on name themselves differently: the ident and describe say lateral only when on",
      side_on.ident == f"learned@{side_on.sha256[:8]}-lateral" and side_on.describe()["lateral"] is True
      and "lateral" not in push.describe() and push.ident == f"learned@{push.sha256[:8]}")
slow_args = (Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist())
slow_off, slow_on = push.command(*slow_args), learned(PUSH, 50, floor=True).command(*slow_args)
check("floor on lifts a forward command under the walker's slowest speed (0.1 from standing) to it (0.2, the profile's); off leaves it",
      abs(slow_off.vx - 0.1) < 1e-9 and slow_on.vx == SIM.locomotion.slowest_mps == 0.2 and slow_on.vyaw == slow_off.vyaw and slow_on.vy == 0.0, (slow_off, slow_on))
floored = learned(PUSH, 50, floor=True)
check("floor on leaves a command at or over the floor as it is: 0.2838 stays (the same as off), and so does 0.25 and exactly 0.2",
      floored.command(*args_on).vx == out.vx and all(floored._twist([v, 0.0, 0.1], floored=True).vx == v for v in (0.25, 0.2)), floored.command(*args_on))
check("... and a zero or a backward one: 0 stays 0, -0.05 stays -0.05; yaw and vy are untouched (lateral on: 0.03 stays)",
      [floored._twist([v, 0.0, 0.0], floored=True).vx for v in (0.0, -0.05)] == [0.0, -0.05]
      and (lambda t: (t.vyaw, t.vy))(learned(PUSH, 50, lateral=True, floor=True)._twist([0.1, 0.03, 0.4], floored=True)) == (0.4, 0.03))
check("floor does not touch the brake or a pivot or an idle tick: the brake from a crawl still reaches zero, a pivot passes, no request is zero",
      floored._twist([0.1, 0.0, 0.0]).vx == 0.1 and floored.command(Twist(0.0, 1.2), [(frame(), 0.0)], body_state(), Twist()) == Twist(0.0, 1.2)
      and floored.command(Twist(0.0, 0.0), [(frame(), 0.0)], body_state(), Twist()) == Twist(0.0, 0.0), floored.decision)
PULL = write_onnx(tmp / "pull.onnx", [0.0] * (1343 * 3), [-1.0, 0.0, 0.0], input_name="observations", output_name="residuals")
stopper, sent, speeds = learned(PULL, 50, floor=True), Twist(0.3, 0.0), []
for _ in range(5):
    sent = stopper.command(Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), sent)
    speeds.append(round(sent.vx, 3))
check("floor on, a model that asks for a stop gets one: the lift is on the way to the legs only, its own command goes on falling under 0.2",
      speeds == [0.2, 0.2, 0.0, 0.0, 0.0], speeds)
capped = learned(PULL, 50, floor=True)
capped.command(Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist(0.2, 0.0))
check("... and when what was applied is not what it sent (a guard's stop), the applied is what it goes on from",
      capped.command(Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist(0.3, 0.0)).vx == 0.2)
check("floor off and on name themselves differently: the ident and describe say floor only when on, after lateral",
      floored.ident == f"learned@{floored.sha256[:8]}-floor" and floored.describe()["floor"] is True and "floor" not in push.describe()
      and learned(PUSH, 50, lateral=True, floor=True).ident == f"learned@{floored.sha256[:8]}-lateral-floor")
hold = (Twist(-0.06, 0.8), [(frame(), 0.0)], body_state(), Twist(0.0, 1.2))
held_off = learned(PUSH, 50)
held_off.command(*hold)
check("pivot off: the turn's hold (vx -0.06, 0.8 rad/s) goes to the model, as before (only the kick, vx 0 at 1.1 rad/s or more, passes)",
      held_off.decision == "model", held_off.decision)
pv = learned(PUSH, 50, pivot=True)
check("pivot on: the hold passes to the walker exactly as the follower sent it, the model not asked; so does the hold the other way",
      pv.command(*hold) == Twist(-0.06, 0.8) and pv.decision == "pivot"
      and pv.command(Twist(-0.06, -0.8), [(frame(), 0.0)], body_state(), Twist(0.0, -1.2)) == Twist(-0.06, -0.8), (pv.decision,))
check("pivot on leaves the kick as it was and a slow hold too (vx 0, 0.5 rad/s, under the kick's 1.1): both pass, vx 0",
      pv.command(Twist(0.0, 1.2), [(frame(), 0.0)], body_state(), Twist()) == Twist(0.0, 1.2)
      and pv.command(Twist(0.0, 0.5), [(frame(), 0.0)], body_state(), Twist()) == Twist(0.0, 0.5))
pv.command(Twist(0.2, 0.8), [(frame(), 0.0)], body_state(), Twist(0.2, 0.0))
pv_turnwalk = pv.decision
pv.command(Twist(0.0, 0.0), [(frame(), 0.0)], body_state(), Twist())
check("pivot on does not take a walking turn (vx 0.2, 0.8 rad/s: the model) or a zero request (idle)", (pv_turnwalk, pv.decision) == ("model", "idle"),
      (pv_turnwalk, pv.decision))
check("pivot off and on name themselves differently: -pivot last in the ident, describe says pivot only when on",
      pv.ident == f"learned@{pv.sha256[:8]}-pivot" and pv.describe()["pivot"] is True and "pivot" not in push.describe()
      and learned(PUSH, 50, lateral=True, floor=True, pivot=True).ident == f"learned@{pv.sha256[:8]}-lateral-floor-pivot")
check("no frame at all: zero (the model is not run on nothing)", ln.command(Twist(0.3, 0.2), [], body_state(), Twist(0.2, 0.0)) == Twist(0.0, 0.0))
check("a frame older than 0.25 s: zero", ln.command(Twist(0.3, 0.2), [(frame(), 0.3)], body_state(), Twist(0.2, 0.0)) == Twist(0.0, 0.0))
check("a stopped follower (zero request): zero", ln.command(Twist(0.0, 0.0), [(frame(), 0.0)], body_state(), Twist(0.2, 0.0)) == Twist(0.0, 0.0))
ln.command(Twist(0.0, 0.0), [(frame(), 0.0)], body_state(vel=0.7), Twist())
check("the joint velocities are kept on a tick the model does not run on, so the first tick after a pause is not a stale one", np.allclose(ln.joint_velocity, 0.7), ln.joint_velocity)
check("no robot state: zero", ln.command(Twist(0.3, 0.0), [(frame(), 0.0)], None, Twist(0.2, 0.0)) == Twist(0.0, 0.0))

# ---- the model's rate and lateral limit travel with the model, in its record; none is refused (RFC-0044 step 6b) ------------------------
import duck.plugins.learned as learned_mod
from duck.nav import controller_args

META_10 = {"task": "Mjlab-Nav-Deploy-MicroDuck", "policy_step_s": "0.1", "lateral_limit": "0.0", "obs_layout": "nav-1343-v1"}
META_50 = {"task": "Mjlab-Nav-MicroDuck", "policy_step_s": "0.02", "lateral_limit": "0.12", "obs_layout": "nav-1343-v1"}
bare = write_onnx(tmp / "bare.onnx", [0.0] * (1343 * 3), [0.0, 0.0, 0.0])


def refused_with(*words, model=None, profile=None):
    try:
        Learned(profile or naming(model or bare), model or bare)
    except ValueError as e:
        return all(w in str(e) for w in words) or str(e)
    return False


check("must fail: a model with no record is refused, saying what writes one (never guessed from a flag or the constants)",
      refused_with("record", "outpost-runner model import", model=write_onnx((tmp / "norec").mkdir() or tmp / "norec" / "bare.onnx", [0.0] * (1343 * 3), [0.0, 0.0, 0.0])) is True)
check("must fail: learned.py keeps no rate table and no numbers of its own (RATES, LIMITS, SLEW, FLOOR_VALIDITY_M, DEFAULT_POSE are gone)",
      not any(hasattr(learned_mod, n) for n in ("RATES", "LIMITS", "SLEW", "MAX_AGE_S", "LATERAL_RATIO", "FLOOR_VALIDITY_M", "DEFAULT_POSE", "DEFAULT", "MODEL_STEP_S")))
for rate, (task, step, lat) in RATES.items():
    sp = learned(bare, rate).spec
    check(f"the record of a {rate} Hz model: policy step {step} s, lateral limit {lat}, its task, from the record",
          sp == {"task": task, "policy_step_s": step, "lateral_limit": lat, "obs_layout": "nav-1343-v1", "source": "record"}, sp)
meta = write_onnx(tmp / "meta.onnx", [0.0] * (1343 * 3), [0.0, 0.0, 0.0], meta=META_10)
check("ONNX metadata that agrees with the record is fine", learned(meta, 10).spec["policy_step_s"] == 0.1)
check("must fail: ONNX metadata that disagrees with the record is refused, naming both", refused_with("ONNX metadata", "record", model=with_record(meta, 50)) is True)
m50 = write_onnx(tmp / "m50.onnx", [0.0] * (1343 * 3), [0.0, 0.0, 0.0], meta=META_50)
rec = json.loads(Path(str(with_record(m50)) + ".json").read_text())
other = tmp / "layout" / "m50.onnx"
other.parent.mkdir()
shutil.copyfile(m50, other)
Path(str(other) + ".json").write_text(json.dumps({**rec, "obs_layout": "nav-9999-v9"}))
check("must fail: a record for another observation layout is refused", refused_with("obs_layout", model=other) is not False)

ten, fifty = learned(meta, 10), learned(m50, 50)
check("the residual takes the lateral limit from the model: 0 for the 10 Hz one, 0.12 for the 50 Hz one", ten.residual.limits[1] == 0.0 and fifty.residual.limits[1] == 0.12
      and list(ten.residual.limits[[0, 2]]) == [0.35, 0.75], (ten.residual.limits, fifty.residual.limits))
steps, real_observation = [], learned_mod.observation
learned_mod.observation = lambda *a, **kw: (steps.append(a[5]), real_observation(*a, **kw))[1]
try:
    for ctrl in (ten, fifty):
        ctrl.command(Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist(0.2, 0.0))
finally:
    learned_mod.observation = real_observation
check("the history is spaced by the model's own step: 0.1 s for the 10 Hz model, 0.02 s for the 50 Hz one", steps == [0.1, 0.02], steps)
d = ten.describe()["model"]
check("describe records the task, the rate, the lateral limit, the layout and where they came from", d["task"] == "Mjlab-Nav-Deploy-MicroDuck" and d["policy_step_s"] == 0.1
      and d["lateral_limit"] == 0.0 and d["obs_layout"] == "nav-1343-v1" and d["spec_source"] == "record", d)

ap = argparse.ArgumentParser(allow_abbrev=False)      # as the navigator's parsers (server, payload) build theirs
controller_args.add_args(ap)
for argv in (["--local-controller", "learned"], ["--model", "m.onnx"], ["--model-rate", "50"], ["--lateral"], ["--floor"], ["--pivot"]):
    try:
        ap.parse_args(argv)
        refused = False
    except SystemExit as e:
        refused = e.code == 2
    check(f"must fail: {' '.join(argv)} is a usage error (exit 2): the profile chooses the controller and its options (RFC-0044 step 6b)", refused, argv)
check("learned and rules are LocalControllers, `lateral` declared (RFC-0038 step 4)",
      isinstance(learned(bare, 10), interfaces.LocalController) and "lateral" in interfaces.LocalController.__protocol_attrs__
      and Rules().lateral is False)

# ---- RFC-0044 step 6a: the profile's options, the models folder, and the numbers with no record --------------------------------------------
from runfile.profile import Profile, merge_variant  # noqa: E402

check("a record of today's numbers gives the controller today's: limits (0.35, 0.12, 0.75), slew (1, 1, 3), 0.25 s, lateral 0.35 of forward, "
      "floor depth 0.556 m, the pose of the training env",
      (lambda m: list(m.residual.limits) == [0.35, 0.12, 0.75] and list(m.residual.slew) == [1.0, 1.0, 3.0] and m.residual.max_age == 0.25
       and m.residual.max_lateral_ratio == 0.35 and m.floor_validity_m == 0.556 and m.max_age == 0.25
       and np.allclose(m.default, [0.0, -0.0873, -0.4579, -0.0049, 0.4530, 0.3491, 0.3491, 0.0, 0.0, 0.0, 0.0873, 0.4579, 0.0049, -0.4530]))(
          learned(RANDOM, 50)))
check("... and the 10 Hz model's lateral limit (0) is the residual's second limit", list(learned(RANDOM, 10).residual.limits) == [0.35, 0.0, 0.75])

PUSH_SHA = hashlib.sha256(PUSH.read_bytes()).hexdigest()


def profile_with(options):
    """The duck's sim profile naming PUSH, with `models.local_controller.options` as given (None: the key left out)."""
    raw = json.loads(json.dumps(RAWP))
    entry = {"sha256": PUSH_SHA, **({} if options is None else {"options": options})}
    raw["variants"]["sim"].update({"plugins": {**raw["plugins"], "local_controller": f"learned@{PUSH_SHA[:8]}"}, "models": {"local_controller": entry}})
    return Profile(merge_variant(validate_profile(raw), "sim"), "sim")


args_opt = (Twist(0.3, 0.0), [(frame(), 0.0)], body_state(), Twist(0.3, 0.0))
off = Learned(profile_with(None), with_record(PUSH))
lat = Learned(profile_with({"lateral": True}), with_record(PUSH))
check("options.lateral true in the profile turns the lateral command on: the flag's own result (vy inside 0.12 and 0.35 of vx), the ident and the record say so",
      lat.lateral is True and off.lateral is False and 0.0 < lat.command(*args_opt).vy <= 0.12 and off.command(*args_opt).vy == 0.0
      and lat.command(*args_opt).vy == learned(PUSH, 50, lateral=True).command(*args_opt).vy
      and lat.ident == f"learned@{PUSH_SHA[:8]}-lateral" and lat.describe()["lateral"] is True, (lat.ident, lat.lateral))
check("options.floor and options.pivot likewise; an option the profile leaves false or out stays off",
      Learned(profile_with({"floor": True}), with_record(PUSH)).floor is True and Learned(profile_with({"pivot": True}), with_record(PUSH)).pivot is True
      and (lambda m: (m.lateral, m.floor, m.pivot))(Learned(profile_with({"lateral": False, "floor": False, "pivot": False}), with_record(PUSH))) == (False, False, False)
      and Learned(profile_with({"lateral": True, "floor": True, "pivot": True}), with_record(PUSH)).ident == f"learned@{PUSH_SHA[:8]}-lateral-floor-pivot")

FOLDER = tmp / "models"
mod = controller_args.setting(ap.parse_args(["--models", str(FOLDER)]), ap)
check("--models DIR goes into the setting as {\"models\": DIR} (the profile's own controller, no override), and no --models leaves it None as before",
      mod == {"models": str(FOLDER)} and controller_args.setting(ap.parse_args([]), ap) is None, mod)
check("the setting that only holds a folder is no override: the profile's rules@1 runs, as with none",
      plugins.local_controller(SIM, mod).ident == "rules@1" and plugins.local_controller(SIM, None).ident == "rules@1")
check("must fail: a profile that names no model runs none, even handed one: the controller refuses it",
      refused_with("names rules@1", model=with_record(RANDOM), profile=SIM) is True)
check("must fail: a profile naming another model refuses this one", refused_with("sha256", model=with_record(RANDOM), profile=naming(PUSH)) is True)

# ---- a non-finite input gives the brake ----------------------------------------------------------------------------------------------
INF, NAN = float("inf"), float("nan")
push = learned(PUSH, 50)
fresh = [(frame(), 0.0)]
cases = {
    "a NaN gyro": (Twist(0.3, 0.0), fresh, body_state(gyro=(NAN, 0, 0)), Twist(0.2, 0.0)),
    "an infinite joint velocity": (Twist(0.3, 0.0), fresh, body_state(vel=INF), Twist(0.2, 0.0)),
    "an infinite range (NVIDIA's guard misses it)": (Twist(0.3, 0.0), [({**frame(), "distance_mm": [INF] * 64}, 0.0)], body_state(), Twist(0.2, 0.0)),
    "a NaN frame age": (Twist(0.3, 0.0), [(frame(), NAN)], body_state(), Twist(0.2, 0.0)),
}
for name, args in cases.items():
    out = push.command(*args)
    check(f"{name}: the brake (the model pushes forward; the output backs off the applied 0.2 by one slew step, to 0.1)",
          abs(out.vx - 0.1) < 1e-9 and math.isfinite(out.vyaw), out)
out = push.command(Twist(0.3, 0.0), fresh, body_state(gyro=(NAN, 0, 0)), Twist(0.05, 0.0))
check("... and a brake from a crawl reaches zero, never reverses", out.vx == 0.0, out)
check("a NaN request or applied command: a plain stop", push.command(Twist(NAN, 0.0), fresh, body_state(), Twist()) == Twist(0.0, 0.0)
      and push.command(Twist(0.3, 0.0), fresh, body_state(), Twist(NAN, 0.0)) == Twist(0.0, 0.0))
nan_model = write_onnx(tmp / "nan.onnx", [0.0] * (1343 * 3), [NAN, 0.0, 0.0])
out = learned(nan_model, 50).command(Twist(0.3, 0.0), fresh, body_state(), Twist(0.2, 0.0))
check("a model whose output is not finite: the brake too", abs(out.vx - 0.1) < 1e-9, out)

# ---- the navigator uses it: the order, the history, the identity -----------------------------------------------------------------------
lnav = navigator(learned(RANDOM, 50))
check("a navigator told to use it reports learned@<sha8>", lnav.controller.ident == f"learned@{sha[:8]}")
lnav.range._nearest_mm = 600
lnav.go_to((4.0, 2.5), 1.0)
tick = [r for r in rows(lnav) if r.get("applied") and r["requested"]["vx"] > 0]
check("a learned run's ticks carry requested, local and applied", tick and all({"requested", "local", "applied"} <= set(r) for r in tick), tick[:1])

# ---- selection and the refusal on a real robot ----------------------------------------------------------------------------------------
STUB = {"robot": "/nonexistent/robot.sock", "depth": "/nonexistent/tof.sock", "map": "/nonexistent/map.sock"}
real = {k: getattr(HOME, k) for k in ("Rpc", "StateStream")}
real_open = Tof8x8.open
Tof8x8.open = lambda self, path: None
for k in real:
    setattr(HOME, k, lambda *a, **kw: type("Stub", (), {"close": lambda self: None, "latest": None})())
MODELS = tmp / "installed"          # the installation's models folder, as `outpost-runner model import` fills it
MODELS.mkdir()
shutil.copyfile(RANDOM, MODELS / f"{sha}.onnx")
Path(str(MODELS / f"{sha}.onnx") + ".json").write_text(json.dumps(modelrecord.for_model(sha, "duck", "local_controller", *RATES[50])))
named_raw = json.loads(json.dumps(RAWP))
named_raw["variants"]["sim"].update({"plugins": {**RAWP["plugins"], "local_controller": f"learned@{sha[:8]}"}, "models": {"local_controller": {"sha256": sha}}})
NAMED = tmp / "named-profile.json"       # a stored version naming the model, as `outpost-runner profile candidate` writes one
NAMED.write_text(json.dumps(named_raw))
SETTING = {"models": str(MODELS)}
try:
    nav = Navigator(STUB, log=tmp / "ticks.jsonl", calibration="sim", profile_path=NAMED, local_controller=SETTING)
    check("a profile version naming the model, and the models folder: the navigator builds the learned controller", nav.controller.ident == f"learned@{sha[:8]}", nav.controller.ident)
    nav._log.flush()
    cal = [json.loads(x) for x in (tmp / "ticks.jsonl").read_text().splitlines() if '"calibration"' in x]
    check("... and the run's calibration event names it and the model's checksum and input",
          cal and cal[0]["local_controller"]["model"]["sha256"] == sha and cal[0]["local_controller"]["ident"] == f"learned@{sha[:8]}", cal)
    check("... and the calibration event carries the model's rate and lateral limit, from its record (50 Hz, 0.12)",
          cal and cal[0]["local_controller"]["model"]["policy_step_s"] == 0.02 and cal[0]["local_controller"]["model"]["lateral_limit"] == 0.12
          and cal[0]["local_controller"]["model"]["spec_source"] == "record", cal and cal[0].get("local_controller"))
    plain_nav = Navigator(STUB, log=tmp / "plain.jsonl", calibration="sim", local_controller=SETTING)
    plain_nav._log.flush()
    cal = [json.loads(x) for x in (tmp / "plain.jsonl").read_text().splitlines() if '"calibration"' in x]
    check("the duck's own profile (rules@1), even with the folder: no controller entry in the calibration event, the controller is rules@1",
          plain_nav.controller.ident == "rules@1" and cal and "local_controller" not in cal[0], cal and sorted(cal[0]))
    try:
        Navigator(STUB, calibration="sim", profile_path=NAMED)
        refused = False
    except LookupError as e:
        refused = "--models" in str(e)
    check("must fail: a profile naming a model with no models folder is refused, naming --models", refused)
    real_nav = Navigator(STUB, calibration=None, profile_path=NAMED, local_controller=SETTING)
    check("the real duck on that version runs rules@1: the model is the sim variant's only (a real variant naming one is refused by validation)",
          real_nav.controller.ident == "rules@1", real_nav.controller.ident)
    try:
        Learned(REAL, with_record(RANDOM))
        refused = False
    except ValueError as e:
        refused = "simulator" in str(e)
    check("must fail: the plugin itself refuses a real profile", refused)
    for gone in (["--model", str(RANDOM)], ["--local-controller", "learned"], ["--model-rate", "50"], ["--lateral"]):
        cli = subprocess.run([sys.executable, "-m", "duck.payload", "--robot", "r", "--depth", "d", "--map", "m", "--bind", str(tmp / "p.sock"),
                              "--out", str(tmp / "cli"), "--data", str(tmp / "cli-data"), "--scene", "apartment", "--name", "n", "--variant", "sim", *gone],
                             capture_output=True, text=True, timeout=120)
        check(f"must fail: duck-payload {gone[0]} is refused at the command line (not read as --models), nothing written",
              cli.returncode == 2 and f"unrecognized arguments: {gone[0]}" in cli.stderr and not (tmp / "cli").exists(), (cli.returncode, cli.stderr[-200:]))
    helped = subprocess.run([sys.executable, "-m", "duck.nav.server", "--help"], capture_output=True, text=True, timeout=120)
    check("must fail: the navigator API's server takes none of the controller flags, and keeps --models and --depth-impairment",
          helped.returncode == 0 and not any(f in helped.stdout.split() or f + " " in helped.stdout for f in ("--local-controller", "--model", "--model-rate", "--lateral", "--floor", "--pivot"))
          and "--models" in helped.stdout and "--depth-impairment" in helped.stdout, helped.stdout[-300:])
    only_folder = server.NavServer(STUB, tmp / "data4", tmp / "out4", variant=None, local_controller=SETTING)
    check("the models folder is handed to the real duck's navigator API server as to any (it chooses nothing)", only_folder.local_controller == SETTING)
    srv = server.NavServer(STUB, tmp / "data3", tmp / "out3", local_controller=SETTING)
    check("... and in the simulator keeps it for every goal's navigator", srv.local_controller == SETTING, srv.local_controller)
finally:
    for k, v in real.items():
        setattr(HOME, k, v)
    Tof8x8.open = real_open

# ---- R5b defect 1: the policy's depth is training's, not the navigator's (the diagnosis, docs/wip/HANDOVER-TRAINING-2026-11-26.md) ----------------
class Spy:
    """Stands in for the ONNX session: notes each input it is run on and answers zero residuals."""
    def __init__(self):
        self.inputs = []

    def run(self, names, feed):
        self.inputs.append(next(iter(feed.values()))[0].copy())
        return [np.zeros((1, 3), dtype=np.float32)]


def level_body(pitch=0.25, z=0.2):
    """A duck standing level, its sensor pitched down `pitch` rad, so some beams meet the floor near and some far."""
    b = body_state()
    b["odom"] = {"position": [0.0, 0.0, z]}
    b["frames"] = {"tof": {"pos": [0.08, 0.0, 0.11], "quat": [math.cos(pitch / 2), 0.0, math.sin(pitch / 2), 0.0]}}
    return b


def floor_scene(tof, body, obstacle_zones=()):
    """A radial frame: every beam that meets the floor within 4 m reads the floor, the others read a wall at 3 m; `obstacle_zones` read half
    the floor range (a thing standing on it). Returns the frame and, per zone, the optical-axis depth and whether the return is the floor."""
    height, q = tof.sensor_pose(body)
    mm, depth, floor = [], [], []
    for i, beam in enumerate(tof.beams):
        dz = rotate(q, beam)[2]
        r_floor = -height / dz if dz < -1e-3 else None
        if r_floor is not None and r_floor <= 4.0:
            r = r_floor * (0.5 if i in obstacle_zones else 1.0)
            floor.append(i not in obstacle_zones)
        else:
            r = 3.0 if height + 3.0 * dz > 0.3 else 0.0       # a wall well above the floor line, or no return (a wall's foot reads as floor at this range)
            floor.append(False)
        mm.append(r * 1000.0)
        depth.append(r * beam[0])
    return {"rows": 8, "cols": 8, "distance_mm": mm, "status": [5] * 64, "t_ns": 0, "seq": 0}, np.array(depth), np.array(floor)


FLOOR_GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "floor_dropout_parity.json").read_text())
wrong = [(k, z) for k, fr in enumerate(FLOOR_GOLDEN["frames"])
         for z, dropped in enumerate(far_floor(np.array(fr["depth_m"]), np.array(fr["floor"]), FLOOR_VALIDITY_M))
         if bool(dropped) != (fr["floor"][z] and fr["drop_probability"][z] >= 0.5)]
check(f"parity with microduck-nav's own floor-validity impairment: {len(FLOOR_GOLDEN['frames'])} random frames of 64 zones (golden values from its zone_dropout_probability, "
      "the zone dropped where its probability is at least one half), none differs", not wrong and FLOOR_GOLDEN["midpoint_m"] == FLOOR_VALIDITY_M, wrong[:3])
check("... and the golden frames include zones just either side of the midpoint, so the boundary is tested",
      any(abs(d - 0.556) < 0.002 for fr in FLOOR_GOLDEN["frames"] for d, f in zip(fr["depth_m"], fr["floor"]) if f))
check("a constructed frame: floor beyond 0.556 m is dropped, floor nearer, an obstacle at the same range and a wall are not",
      far_floor(np.array([0.3, 0.55, 0.557, 1.2, 1.2, 3.0]), np.array([True, True, True, True, False, False]), FLOOR_VALIDITY_M).tolist() == [False, False, True, True, False, False])

TOF_SIM = Tof8x8(SIM)
BODY = level_body()
FRAME, DEPTH, ISFLOOR = floor_scene(TOF_SIM, BODY, obstacle_zones=(27, 28, 36, 44))
FAR_FLOOR = ISFLOOR & (DEPTH >= 0.556 + 1e-3)
NEAR_FLOOR = ISFLOOR & (DEPTH <= 0.556 - 1e-3)
check("the constructed scene has floor returns near and far, obstacles (one of them past 0.556 m) and a wall", (DEPTH[[27, 28, 36, 44]] > 0.6).any() and FAR_FLOOR.sum() >= 8 and NEAR_FLOOR.sum() >= 8 and (~ISFLOOR & (DEPTH > 0)).sum() >= 8,
      (int(FAR_FLOOR.sum()), int(NEAR_FLOOR.sum()), int((~ISFLOOR).sum())))
ln = learned(RANDOM, 50)
ln.session = spy = Spy()
ln.command(Twist(0.3, 0.0), [(FRAME, 0.0)], BODY, Twist())
seen = spy.inputs[-1] if spy.inputs else np.zeros(1343)
now_depth, now_flag = seen[53 + 9 * 128:53 + 9 * 128 + 64], seen[53 + 9 * 128 + 64:53 + 10 * 128]
check("the policy's input: floor returns beyond 0.556 m are what training makes of them, depth 0 and flag 0 (impairments.py:108-112)",
      spy.inputs and (now_depth[FAR_FLOOR] == 0).all() and (now_flag[FAR_FLOOR] == 0).all(), (ln.last_error, now_depth[FAR_FLOOR][:4]))
check("... a floor return nearer than it, an obstacle at any range and a wall are untouched",
      spy.inputs and np.allclose(now_depth[~FAR_FLOOR], DEPTH[~FAR_FLOOR], atol=1e-5) and (now_flag[~FAR_FLOOR] == (DEPTH[~FAR_FLOOR] > 0)).all(),
      (ln.last_error, [(i, round(DEPTH[i], 3), bool(ISFLOOR[i]), round(float(now_depth[i]), 3)) for i in range(64) if not FAR_FLOOR[i] and abs(now_depth[i] - DEPTH[i]) > 1e-5]))

# ---- R5b defect 2: a pure pivot is not clipped under the walker's turn floor -------------------------------------------------------------
PIVOT_MIN = float(SIM.locomotion.get("stand_turn.min_rad_s"))
check("the profile's stand-turn floor is read (1.1 rad/s) and is above the residual's yaw limit", PIVOT_MIN == 1.1 > 0.75, PIVOT_MIN)
for yaw in (1.2, -1.2, PIVOT_MIN, -PIVOT_MIN, 2.0):
    ln = learned(PUSH, 50)
    ln.session = spy = Spy()
    out = ln.command(Twist(0.0, yaw), [(FRAME, 0.0)], BODY, Twist())
    check(f"a pivot request (vx 0, yaw {yaw}) reaches the walker unchanged and the model is not asked", out == Twist(0.0, yaw) and not spy.inputs, (out, len(spy.inputs)))
ln = learned(PUSH, 50)
ln.session = spy = Spy()
ln.command(Twist(0.0, 1.2), [(FRAME, 0.0)], BODY, Twist())
out = ln.command(Twist(0.0, 1.2), [(FRAME, 0.0)], BODY, Twist(0.0, 1.2))
check("... on the next tick too (no slew from standing holds it back)", out == Twist(0.0, 1.2), out)
for req in (Twist(0.0, 1.0), Twist(0.0, 0.8), Twist(0.1, 1.2), Twist(0.3, 0.0), Twist(0.3, 1.5)):
    ln = learned(PUSH, 50)
    ln.session = spy = Spy()
    out = ln.command(req, [(FRAME, 0.0)], BODY, Twist())
    check(f"not a pivot ({req.vx}, {req.vyaw}): the model is asked and its limits apply (yaw within 0.75)", len(spy.inputs) == 1 and abs(out.vyaw) <= 0.75 + 1e-9, (out, len(spy.inputs)))
ln = learned(PUSH, 50)
ln.session = Spy()
ln.command(Twist(0.0, 1.2), [(FRAME, 0.0)], BODY, Twist())
check("the decision is recorded: a pass-through pivot says so", getattr(ln, "decision", None) == "pivot", getattr(ln, "decision", None))
ln.command(Twist(0.3, 0.0), [(FRAME, 0.0)], BODY, Twist())
check("... and a model tick says that", getattr(ln, "decision", None) == "model", getattr(ln, "decision", None))
ln.command(Twist(0.0, 0.0), [(FRAME, 0.0)], BODY, Twist())
check("... and no request says it did nothing", getattr(ln, "decision", None) == "idle", getattr(ln, "decision", None))
ln.command(Twist(float("nan"), 0.0), [(FRAME, 0.0)], BODY, Twist())
check("... and a brake says so", getattr(ln, "decision", None) == "brake", getattr(ln, "decision", None))
pnav = navigator(learned(PUSH, 50))
pnav.controller.session = Spy()
lc = pnav.controller.command(Twist(0.0, 1.2), [(FRAME, 0.0)], BODY, Twist())
check("the tick's record carries the decision beside requested and local", pnav._local_record(Twist(0.0, 1.2), lc) ==
      {"requested": Twist(0.0, 1.2), "local": lc, "decision": "pivot"}, pnav._local_record(Twist(0.0, 1.2), lc))

# ---- the build identity ---------------------------------------------------------------------------------------------------------------
check("the build's ctrl part is the profile's: rules@1 for the duck's own, learned@<sha8> for a version naming a model, its options after",
      build.controller(SIM) == "rules@1" and build.controller(None) == "rules@1" and build.controller(naming(RANDOM)) == f"learned@{sha[:8]}"
      and build.controller(naming(RANDOM, {"lateral": True, "floor": False, "pivot": True})) == f"learned@{sha[:8]}-lateral-pivot",
      (build.controller(SIM), build.controller(naming(RANDOM))))
b = build.identity("0123456789ab", build.controller(naming(RANDOM)), "ce894d30", "0daab160", "off", 0)
check("... and the string carries it", f"+ctrl@learned@{sha[:8]}+walker@" in b["id"] and b["ctrl"] == f"learned@{sha[:8]}", b["id"])
check("... the same ident the controller gives itself", build.controller(naming(PUSH, {"lateral": True, "floor": True, "pivot": True}))
      == learned(PUSH, 50, lateral=True, floor=True, pivot=True).ident)

print()
print("LOCAL CONTROLLER", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
