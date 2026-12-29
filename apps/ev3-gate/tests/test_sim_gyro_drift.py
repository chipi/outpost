"""The simulated gyro errs as its profile says (`sensors.<gyro>.noise`): `drift_deg_s`, a rate it reads at rest, and `cw_under`, the share by which a clockwise turn reads too small. With no `noise`
it is exact. Needs the built meshes and MuJoCo, and prints SKIP without them.
Run: make test-gate ROBOT=ev3-base, or robots/nxt-shooterbot/.venv/bin/python apps/ev3-gate/tests/test_sim_gyro_drift.py"""

import dataclasses
import sys
from pathlib import Path

from ev3test import check, finish

REPO = Path(__file__).resolve().parents[3]
XML = REPO / "robots" / "ev3-base" / "robot.xml"
if not (XML.parent / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the simulated gyro's drift: no meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
    sys.exit(0)
try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the simulated gyro's drift: this interpreter has no mujoco")
    sys.exit(0)

from ev3_sim_mujoco import MujocoHardware  # noqa: E402
from outpost_mujoco.world import WorldParams  # noqa: E402
from runfile.profile import load_profile  # noqa: E402

PROFILE = load_profile(XML.parent / "profile.json", "sim")


def turned(noise, duty, seconds=10.0):
    """The gyro's angle after `seconds` at a duty, from rest, on a clock of the test's own."""
    now = [0.0]
    hw = MujocoHardware(XML, clock=lambda: now[0], params=dataclasses.replace(WorldParams.from_profile(PROFILE), gyro_noise=noise), us_port="4")
    hw.set_duty(*duty)
    for _ in range(int(seconds * 20)):
        now[0] += 0.05
        read = hw.read()["gyro"]
    return read["angle"], read["rate"], hw


still, _, _ = turned(None, (0, 0))
check("with no noise a gyro at rest stays at zero", abs(still) < 0.05, still)
drifted, rate, hw = turned({"drift_deg_s": 0.5}, (0, 0))
check("at 0.5 deg/s a gyro at rest reads 5 degrees after 10 s", abs(drifted - 5.0) < 0.1, drifted)
check("... and its rate says the same", abs(rate - 0.5) < 0.05, rate)
hw.reset()
check("a reset puts it back at zero", abs(hw.read()["gyro"]["angle"]) < 1e-6)
cw, cw_short = turned(None, (30, -30))[0], turned({"cw_under": 0.025}, (30, -30))[0]
ccw, ccw_same = turned(None, (-30, 30))[0], turned({"cw_under": 0.025}, (-30, 30))[0]
check("a clockwise turn reads 2.5 % too small", cw > 90 and abs(cw_short / cw - 0.975) < 0.001, (cw, cw_short))
check("... and a counter-clockwise one right", ccw < -90 and abs(ccw_same - ccw) < 0.01, (ccw, ccw_same))
check("the profile's gyro carries it into the world", WorldParams.from_profile(PROFILE).gyro_noise == next(s for s in PROFILE.get("sensors").values() if s.get("kind") == "gyro").get("noise"))
try:
    dataclasses.replace(WorldParams.from_profile(PROFILE), gyro_noise={"drift": 1.0}).validate()
    said = ""
except ValueError as e:
    said = str(e)
check("a word it does not know is refused by name", "drift" in said, said)

finish("the simulated gyro's drift")
