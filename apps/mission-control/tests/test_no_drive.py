"""A robot with no drive in Mission Control (RFC-0042's amendment of 2026-12-22, the bench rig): its merged profile has no `locomotion` block, which is the one place a robot says it
can be driven, so no registration field says it. The lego adapter does not go offline for a missing cruise_mps (a robot that declares locomotion without one still does); the robot
is listed with `driveable: false` and no goal is started on it (409 `no_drive`, before anything else is asked); and `/robots/<r>/environments` still lists it, so the host service can be
asked to bring it up. A robot with locomotion is listed as before. No host service, no gate, no simulator.
Run: cd apps/mission-control && uv run python tests/test_no_drive.py"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from common import Clock, check, finish

from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.errors import ApiError
from mission_control.lego import LegoAdapter
from mission_control.robots import ConfigError, RobotConfig, make_adapter
from runfile import installation

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="no-drive-"))
atexit.register(shutil.rmtree, tmp, True)
host = "http://127.0.0.1:1"        # no host service: both robots are offline, which is not what this test is about

# a registered robot with no drive: the EV3 base's profile without its locomotion, the rig's shape; its robot.json names the EV3 gate and nothing else
rig = tmp / "robots" / "no-drive"
rig.mkdir(parents=True)
prof = json.loads((REPO / "robots" / "ev3-base" / "profile.json").read_text())
for k in ("locomotion", "localisation", "joints", "subsystems", "capabilities", "rates", "battery", "evaluator"):
    prof.pop(k, None)
prof["body"] = {"drive": "none"}
prof.update(id="no-drive", label="No drive", plugins={"range_sensing": prof["plugins"]["range_sensing"]}, variants={"sim": {}, "real": {}})
(rig / "profile.json").write_text(json.dumps(prof))
(rig / "robot.json").write_text(json.dumps({"backend": "ev3-gate"}))
reg = json.loads((REPO / "robots" / "ev3-base" / "registration.json").read_text())
reg.update(name="no-drive", environments={"mujoco": {"status": "draft"}})
for k in ("payload", "navigator_api"):
    reg.pop(k, None)
(rig / "registration.json").write_text(json.dumps(reg))
EV3 = REPO / "robots" / "ev3-base" / "registration.json"
path = tmp / "installation.json"
path.write_text(json.dumps({"installation": 1, "state": str(tmp / "state"),
                            "environments": [{"robot": "no-drive", "environment": "mujoco", "host": host}, {"robot": "ev3-base", "environment": "mujoco", "host": host}],
                            "robots": {"no-drive": {"registration": str(rig / "registration.json")}, "ev3-base": {"registration": str(EV3)}}}))
os.environ[installation.ENV] = str(path)
inst = installation.load(path)
envs = Environments(inst)
configs = robot_configs(inst, envs, set())
by = {c.id: c for c in configs}
check("both robots are read: the one with no drive is not an unreadable robot", set(by) == {"no-drive", "ev3-base"} and by["no-drive"].adapter["type"] == "lego", {k: v.adapter for k, v in by.items()})
clock = Clock()
adapter = make_adapter(by["no-drive"], clock)
check("the lego adapter is built for it, with no speed to turn a command into", isinstance(adapter, LegoAdapter) and adapter.drive is False and adapter.max_vx is None, adapter)
try:
    adapter.tracks(0.1, 0.0)
    why = None
except ApiError as exc:
    why = (exc.status, exc.code)
check("it is asked for no tracks: a drive command is refused `no_drive`", why == (409, "no_drive"), why)
check("a robot with locomotion has a drive, as it was", make_adapter(by["ev3-base"], clock).drive is True)

# a locomotion block with no cruise_mps is still refused: the check is for a robot that says it drives
has = json.loads((rig / "profile.json").read_text())
has.pop("body")                  # a profile that does not declare body.drive none is a driving one, and needs its locomotion
has.update(locomotion={"yaw_max_rad_s": 1.0}, plugins={**has["plugins"], "locomotion": "diffdrive@1"})
(rig / "profile.json").write_text(json.dumps(has))
try:
    make_adapter(robot_configs(inst, Environments(inst), set())[0], clock)
    refused = None
except ConfigError as exc:
    refused = str(exc)
check("a profile that declares locomotion without cruise_mps still makes the lego adapter refuse, naming it", refused is not None and "cruise_mps" in refused, refused)
(rig / "profile.json").write_text(json.dumps(prof))

mc = MissionControl(robot_configs(inst, Environments(inst), set()), state_dir=tmp / "state", clock=clock, wall=clock, environments=Environments(inst))
briefs = {b["id"]: b for b in mc.list_robots()}
check("the list says the robot cannot be driven, and says nothing of the one that can", briefs["no-drive"].get("driveable") is False and "driveable" not in briefs["ev3-base"], briefs)
try:
    mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}, "name": "g"}, "robots": ["no-drive"], "target": "sim"})
    why = None
except ApiError as exc:
    why = (exc.status, exc.code)
check("a goal on it is refused `no_drive`, not `robot_offline`", why == (409, "no_drive"), why)
before = len(mc.list_runs()) if hasattr(mc, "list_runs") else None
for robots in (["no-drive", "ev3-base"], ["ev3-base", "no-drive"]):
    try:
        mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}, "name": "g"}, "robots": robots, "target": "sim"})
        why = None
    except ApiError as exc:
        why = (exc.status, exc.code, exc.data.get("robot") if hasattr(exc, "data") and isinstance(exc.data, dict) else None)
    check(f"a group {robots} that has the rig in it is refused `no_drive` too, naming it, and no run is made", why is not None and why[:2] == (409, "no_drive") and why[2] in (None, "no-drive")
          and (before is None or len(mc.list_runs()) == before), why)
rows = mc.robot_environments("no-drive")
check("its environments are still listed, so the host service can be asked to bring it up", [r["environment"] for r in rows] == ["mujoco"], rows)
finish("test_no_drive")
