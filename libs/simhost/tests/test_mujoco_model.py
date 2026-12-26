"""The `mujoco` driver gives an EV3-gate robot its own MuJoCo model (robots/<robot>/robot.xml), not the EV3 base's that the host's parse takes by default: the Track3r's
gate program runs on the Track3r's model. Nothing is started: the driver builds the host description from a Job and a registration, and the test reads it (and the
command that would start the gate). A registration folder with no robot.xml gets the host's default, as before.
Run: cd libs/simhost && uv run python tests/test_mujoco_model.py"""

import atexit
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import outpost_host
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

# a robot that is a body with a kit (RFC-0039's revision of 2026-12-25, R5 and R9): robots/ev3-base-oak has a robot.xml that is a symlink to the base's, which the host resolves before MuJoCo
# reads it (MuJoCo finds the meshes beside the file it is given, and the variant's folder has none); the model is the body the profile's `body.description` names, not the host's default by
# chance; the host has an `image` socket, the vanilla base's has none. A kit variant's model is loaded below, through the host's own description
vanilla = driver._host(job_for("ev3-base", REPO / "robots" / "ev3-base" / "registration.json"), SCENE, (0.0, 2.0, 1.57))
check("a vanilla robot's host has no image socket and its description no `image` key (as it was)",
      vanilla.image is False and outpost_host.socket(vanilla, "image") is None and "image" not in vanilla.as_json() and outpost_host.socket(vanilla, "camera") is None, vanilla.as_json())
for robot, body in (("ev3-base-oak", "ev3-base"),):
    job = job_for(robot, REPO / "robots" / robot / "registration.json")
    host = driver._host(job, SCENE, (0.0, 2.0, 1.57))
    prof = json.loads((REPO / "robots" / robot / "profile.json").read_text())
    check(f"{robot}: robot.xml in its folder is a symlink, and the host's model is the body's file, resolved", (REPO / "robots" / robot / "robot.xml").is_symlink()
          and host.model == (REPO / "robots" / body / "robot.xml").resolve() and not host.model.is_symlink(), host.model)
    check(f"{robot}: the model is the body its profile names (body.description), and not the host's default by chance", prof["body"]["description"] == body == host.model.parent.name)
    cmd = mujoco._command(host, SCENE)
    check(f"{robot}: the gate is started with the body's model and the variant's own profile (the kit's payload and camera), not the body's",
          cmd[cmd.index("--model") + 1] == str(host.model) and cmd[cmd.index("--profile") + 1] == str(REPO / "robots" / robot / "profile.json"), cmd)
    check(f"{robot}: the host has an image socket in its state folder, no camera socket (a navigator is handed none), and its description round-trips with `image`",
          host.image is True and outpost_host.socket(host, "image") == job.state / f"{robot}-image.sock" and outpost_host.socket(host, "camera") is None
          and host.as_json()["image"] is True and outpost_host.parse(host.as_json(), job.state / "host").image is True, host.as_json())
    check(f"{robot}: the camera and the connector's sockets are separate (robot and depth only in the row's sockets)", sorted(host.connector_sockets) == ["depth", "robot"])
    nxt = driver._host(job_for("nxt-shooterbot", REPO / "robots" / "nxt-shooterbot" / "registration.json"), SCENE, (0.0, 2.0, 1.57))
    check("the NXT's host has no image socket either", nxt.image is False and outpost_host.socket(nxt, "image") is None)
    python = host.project / ".venv" / "bin" / "python"
    if mujoco.has_mujoco(host.project) and (host.model.parent / "meshes" / "chassis_collision.stl").is_file():
        # the model, through the host: the world is built from the host's own model path and the variant's own profile, in the gate's interpreter (it has MuJoCo)
        code = ("import sys; from runfile.profile import load_profile; from outpost_mujoco.mj_world import MjWorld; from outpost_mujoco.world import WorldParams; "
                "p = WorldParams.from_profile(load_profile(sys.argv[2], 'sim')); w = MjWorld([], None, p, (0.0, 0.0, 0.0), robot=sys.argv[1]); "
                "print('LOADED', w.model.nbody, w.has_site('camera'), len(p.payload))")
        done = subprocess.run([str(python), "-c", code, str(host.model), str(REPO / "robots" / robot / "profile.json")], capture_output=True, text=True, timeout=120)
        check(f"{robot}: its model loads through the host (the meshes beside the body's file are found): the chassis, the wheels, the caster and seven payload bodies, and the camera's site",
              done.returncode == 0 and "LOADED 12 True 7" in done.stdout, (done.returncode, done.stdout[-200:], done.stderr[-300:]))
    else:
        print(f"SKIP {robot}: the model's load through the host (no MuJoCo in {python}, or no meshes: make sync-gate, make ldraw-fetch build-robot ROBOT=lego)")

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
# a kit variant with no drive (no connector to name its profile): its model is a symlink to a body's, so the file beside the resolved model is the body's profile, and the gate is told the variant's
kit = tmp / "robots" / "no-drive-kit"
kit.mkdir(parents=True)
for f in ("profile.json", "robot.json", "registration.json"):
    (kit / f).write_text((nod / f).read_text().replace("no-drive", "no-drive-kit"))
(kit / "robot.xml").symlink_to(REPO / "robots" / "ev3-base" / "robot.xml")
host = driver._host(job_for("no-drive-kit", kit / "registration.json"), SCENE, (0.0, 2.0, 1.57))
cmd = mujoco._command(host, SCENE)
check("a kit variant with no connector: the host names its profile (the model, resolved, has the body's beside it), and the gate gets `--profile` with the variant's file",
      host.connector is None and host.profile == kit / "profile.json" and cmd[cmd.index("--profile") + 1] == str(kit / "profile.json") and host.as_json()["profile"] == str(kit / "profile.json"), cmd)
check("a robot whose model is its own has no `profile` key (as it was)", "profile" not in driver._host(job_for("ev3-base", REPO / "robots" / "ev3-base" / "registration.json"), SCENE, (0.0, 2.0, 1.57)).as_json())
check("a profile with locomotion has its connector, as before", driver._host(job_for("ev3-base", REPO / "robots" / "ev3-base" / "registration.json"), SCENE, (0.0, 2.0, 1.57)).connector is not None)

print("MUJOCO MODEL", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
