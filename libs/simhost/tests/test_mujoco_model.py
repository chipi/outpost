"""The `mujoco` driver gives an EV3-gate robot its own MuJoCo model (robots/<robot>/robot.xml), not the EV3 base's that the host's parse takes by default: the Track3r's
gate program runs on the Track3r's model. Nothing is started: the driver builds the host description from a Job and a registration, and the test reads it (and the
command that would start the gate). A registration folder with no robot.xml gets the host's default, as before.
Run: cd libs/simhost && uv run python tests/test_mujoco_model.py"""

import atexit
import json
import shutil
import tempfile
from pathlib import Path

from outpost_host import drivers, mujoco, service
from runfile import installation
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="mjmodel-", dir=scratch_root()))
atexit.register(shutil.rmtree, tmp, True)
SCENE = REPO / "scenes" / "apartment" / "scene.json"

# a registration folder of its own with an EV3-gate robot.json and no model: a copy of the Track3r's registration and profile, and the base's robot.json
bare = tmp / "robots" / "bare-ev3"
bare.mkdir(parents=True)
reg = json.loads((REPO / "robots" / "ev3-track3r" / "registration.json").read_text())
reg["name"] = "bare-ev3"
reg["environments"] = {"mujoco": {"status": "draft"}}          # the Track3r's own is verified, with a record this copy does not have
(bare / "registration.json").write_text(json.dumps(reg))
shutil.copy(REPO / "robots" / "ev3-track3r" / "profile.json", bare / "profile.json")
shutil.copy(REPO / "robots" / "ev3-base" / "robot.json", bare / "robot.json")


def job_for(robot, registration):
    inst = installation.parse({"installation": 1, "state": str(tmp / "state"), "robots": {robot: {"registration": str(registration)}},
                               "environments": [{"robot": robot, "environment": "mujoco", "host": "http://127.0.0.1:8050"}]},
                              tmp / "installation.json")
    return service.Job(robot, "mujoco", inst.environment(robot, "mujoco"), inst, tmp / "state" / robot)


driver = drivers.Mujoco()
for robot in ("ev3-base", "ev3-track3r"):
    job = job_for(robot, REPO / "robots" / robot / "registration.json")
    host = driver._host(job, SCENE, (0.0, 2.0, 1.57))
    check(f"{robot}: the host's model is robots/{robot}/robot.xml", host.model == REPO / "robots" / robot / "robot.xml", host.model)
    cmd = mujoco._command(host, SCENE)
    check(f"{robot}: the gate is started with that model and the robot's own profile",
          cmd[cmd.index("--model") + 1] == str(host.model) and cmd[cmd.index("--profile") + 1] == str(REPO / "robots" / robot / "profile.json"), cmd)
job = job_for("bare-ev3", bare / "registration.json")
host = driver._host(job, SCENE, (0.0, 2.0, 1.57))
check("a registration folder with no robot.xml: the host's default (the EV3 base's) as before", host.model == REPO / "robots" / "ev3-base" / "robot.xml", host.model)

# a robot whose profile has no `locomotion` (the bench rig, RFC-0042's amendment of 2026-12-22) has no drive: no outpost-connect, so no robot or depth socket and no wait for the connector's `odom`
nod = tmp / "robots" / "no-drive"
nod.mkdir(parents=True)
rig = json.loads((REPO / "robots" / "ev3-base" / "profile.json").read_text())
for k in ("locomotion", "localisation", "joints", "subsystems", "capabilities", "rates", "battery", "evaluator"):
    rig.pop(k, None)
rig["plugins"] = {"range_sensing": rig["plugins"]["range_sensing"]}
rig["variants"] = {"sim": {}, "real": {}}
rig["id"] = "no-drive"
rig["body"] = {"drive": "none"}
(nod / "profile.json").write_text(json.dumps(rig))
(nod / "robot.json").write_text(json.dumps({"backend": "ev3-gate"}))
reg = json.loads((REPO / "robots" / "ev3-base" / "registration.json").read_text())
reg.update(name="no-drive", environments={"mujoco": {"status": "draft"}})
for k in ("payload", "navigator_api"):
    reg.pop(k, None)
(nod / "registration.json").write_text(json.dumps(reg))
job = job_for("no-drive", nod / "registration.json")
host = driver._host(job, SCENE, (0.0, 2.0, 1.57))
check("a profile with no locomotion: the host has no connector, so no robot or depth socket", host.connector is None and host.connector_sockets == {}, host.connector)
check("so the host starts no connector (the wait for its `odom` never applies)", mujoco._connector_program(host) is False)
check("the gate program is the EV3's, and is not given the connector's profile (it reads the one beside its model)", host.gate_program == "ev3-gate" and "--profile" not in mujoco._command(host, SCENE))
check("a profile with locomotion has its connector, as before", driver._host(job_for("ev3-base", REPO / "robots" / "ev3-base" / "registration.json"), SCENE, (0.0, 2.0, 1.57)).connector is not None)

print("MUJOCO MODEL", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
