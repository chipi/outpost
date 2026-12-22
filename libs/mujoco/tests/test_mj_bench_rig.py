"""The bench rig's model against its profile (robots/bench-rig, RFC-0042's amendment of 2026-12-22): the `ultrasonic` site of the hand-written robot.xml is the profile's
sensors.range.mount, x, y and z; the profile has no locomotion, so the world is built with no drive; the rig stands on the floor and reads a wall at the distance the mount says.
Needs MuJoCo (the library's `mujoco` extra), no meshes. Run: cd libs/mujoco && uv run --extra mujoco python tests/test_mj_bench_rig.py"""

import sys
from pathlib import Path

import mujoco

from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.world import Box, WorldParams
from runfile import profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


RIG = Path(__file__).resolve().parents[3] / "robots" / "bench-rig"
merged = profile.load_profile(RIG / "profile.json", "sim")
mount = merged.get("sensors.range.mount")
spec = mujoco.MjSpec.from_file(str(RIG / "robot.xml"))
site = next(s for s in spec.sites if s.name == "ultrasonic")
check("the model's `ultrasonic` site is the profile's mount: x, y and z", [round(float(v), 9) for v in site.pos] == [mount["x_m"], mount["y_m"], mount["z_m"]], (list(site.pos), mount))
check("the profile has no locomotion, and the registration names no navigator", merged.get("locomotion") is None and "navigator_api" not in (RIG / "registration.json").read_text())
params = WorldParams.from_profile(merged)
check("the world is built with no drive, from the profile's cone and range", params.drive is False and params.us_cone_deg == 30 and params.us_max_cm == 255, params)
face = 1.05
w = MjWorld([Box("wall", face + 0.05, 0.0, 0.0, 0.5, 0.05, 1.0)], None, params, (0.0, 0.0, 0.0), robot=RIG / "robot.xml")
check("it stands on the floor, level, where it was put", 0.008 < w.height() < 0.013 and w.pose()[:2] == (0.0, 0.0), (w.height(), w.pose()))
check("the sensor reads the wall's face from the mount: 1.05 m from the body is 1.05 m from the sensor (x_m is 0)", w.range_cm() == 105, w.range_cm())
w.reset((0.3, 0.0, 0.0))
check("moved to 0.3 m, it reads 0.75 m", w.range_cm() == 75, w.range_cm())
print("test_mj_bench_rig FAIL: " + ", ".join(failures) if failures else "test_mj_bench_rig PASS")
sys.exit(1 if failures else 0)
