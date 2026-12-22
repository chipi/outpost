"""A robot with no drive in the MuJoCo world (RFC-0042's amendment of 2026-12-22, the bench rig): the profile says it, in having no `locomotion` block, and then WorldParams.from_profile needs no
cruise_mps, MjWorld needs no wheel joints, no tracks' wheel radius and no chassis mesh, and the ultrasonic reads from its site. A profile with locomotion is as it was: it still names cruise_mps, and a
model without wheels is refused for it. Needs MuJoCo (the library's `mujoco` extra); no meshes. Run: cd libs/mujoco && uv run --extra mujoco python tests/test_mj_no_drive.py"""

import json
import sys
import tempfile
from pathlib import Path

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.world import Box, WorldParams
from runfile import profile

tmp = Path(tempfile.mkdtemp(prefix="nodrive-"))
XML = """<mujoco model="rig">
  <compiler angle="radian"/>
  <option timestep="0.002" integrator="implicitfast"/>
  <custom><numeric name="stand_z_m" data="0.01"/></custom>
  <worldbody>
    <body name="chassis" pos="0 0 0.0105">
      <freejoint name="chassis_free"/>
      <inertial pos="0 0 0" mass="0.3" diaginertia="0.001 0.001 0.001"/>
      <geom type="cylinder" size="0.05 0.01" pos="0 0 -0.0005" contype="2" conaffinity="1" group="3" density="0"/>
      <site name="ultrasonic" pos="0.02 0 0.1" zaxis="1 0 0" size="0.002" group="4"/>
    </body>
  </worldbody>
</mujoco>
"""
(tmp / "robot.xml").write_text(XML)
rig = {"profile_version": 4, "id": "rig", "label": "rig", "kind": "rig", "factsheet": {"typeSpecification": {"seriesName": "rig", "mobileRobotKinematics": "DIFFERENTIAL"}},
       "control": {"deadman_s": 0.5, "lease_s": 20.0, "takeover": []}, "body": {"drive": "none"}, "footprint": {"radius_m": 0.05, "height_m": 0.12}, "plugins": {"range_sensing": "range1d@1"},
       "sensors": {"range": {"kind": "range", "range_m": 2.55, "fov_deg": 30, "mount": {"x_m": 0.02, "y_m": 0.0}}}, "variants": {"sim": {}, "real": {}}}
(tmp / "profile.json").write_text(json.dumps(rig))
merged = profile.load_profile(tmp / "profile.json", "sim")
params = WorldParams.from_profile(merged)
check("from_profile asks for no cruise_mps of a profile that declares body.drive none, says the robot has no drive, and gives it no speed", params.drive is False and params.speed_m_s is None and params.us_max_cm == 255 and params.us_cone_deg == 30.0)
withloco = dict({k: v for k, v in rig.items() if k != "body"}, locomotion={"cruise_mps": 0.3}, plugins={"range_sensing": "range1d@1", "locomotion": "diffdrive@1"})
(tmp / "with.json").write_text(json.dumps(withloco))
check("a profile with locomotion has a drive, as it was", WorldParams.from_profile(profile.load_profile(tmp / "with.json", "sim")).drive is True)
nospeed = dict(withloco, locomotion={"yaw_max_rad_s": 1.0})
(tmp / "nospeed.json").write_text(json.dumps(nospeed))
try:
    WorldParams.from_profile(profile.load_profile(tmp / "nospeed.json", "sim"))
    why = None
except ValueError as e:
    why = str(e)
check("a locomotion block with no cruise_mps is still refused, naming it", why is not None and "speed_m_s" in why, why)

wall = Box("wall", 1.05, 0.0, 0.0, 0.5, 0.05, 1.0)
w = MjWorld([wall], None, params, (0.0, 0.0, 0.0), robot=tmp / "robot.xml")
check("the world builds with no wheel joints, no wheel radius and no chassis mesh", w is not None and w.model.nu == 0)
check("it rests where its model stands", abs(w.height() - 0.0105) < 0.002, w.height())
check("the ultrasonic reads from the model's site: the wall's face 1.0 m from the body, 0.98 m from the sensor", w.range_cm() == 98, w.range_cm())
w.reset((0.2, 0.0, 0.0))
check("it is placed where it is told, and the range follows", abs(w.pose()[0] - 0.2) < 1e-9 and w.range_cm() == 78, (w.pose(), w.range_cm()))
w.step(0, 0, 0.1)
check("a step moves nothing: there are no motors", abs(w.pose()[0] - 0.2) < 0.001)
try:
    w.tacho_deg("left")
    why = None
except Exception as e:
    why = str(e)
check("a tacho is refused in a sentence, not a KeyError", why is not None and "no drive" in why, why)
try:
    MjWorld([], None, WorldParams(), (0.0, 0.0, 0.0), robot=tmp / "robot.xml")
    why = None
except Exception as e:
    why = str(e)
check("a world whose params say there is a drive refuses a model with none", why is not None, why)
print("test_mj_no_drive FAIL: " + ", ".join(failures) if failures else "test_mj_no_drive PASS")
sys.exit(1 if failures else 0)
