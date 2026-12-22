"""The referee writes the provenance block into a goal run's official record (RFC-0043 section 3.4, integration step e): the sensor pages the robot's profile names and the units on its
ports, from the repository's pages and the installation's units file. No sensor names a page: the record has no `provenance`. A units file that cannot be read: the record has it, with
an error entry, and the goal still starts. The navigator is never given it (its argv, its goal.start). A stand-in robot, host and navigator process: nothing starts.
Run: cd libs/runner && uv run python tests/test_goal_provenance.py"""

import atexit
import json
import os
import shutil
import tempfile
import types
from pathlib import Path

from outpost_runner import navapi, robots
from runfile import installation, provenance, registry
from runfile.navcontract import CONTRACT
from runfile.profile import checksum

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="goal-prov-"))
atexit.register(shutil.rmtree, tmp, True)
REPO = Path(__file__).resolve().parents[3]
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"}, "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {"deadman_s": 0.5, "lease_s": 20.0}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1", "range_sensing": "range@1"},
           "sensors": {"range": {"kind": "range", "sensor": "ev3-us", "port": "4", "source": "ev3-gate"}}, "variants": {"sim": {}, "real": {}}}
inline = {**profile, "sensors": {"range": {"kind": "range", "port": "4", "source": "ev3-gate"}}}
files = {}
for name, body in (("named", profile), ("inline", inline)):
    files[name] = tmp / f"{name}.json"
    files[name].write_text(json.dumps(body))
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=files["named"])
made = {"popen": [], "copy": [], "api": []}


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        self.cmd = cmd
        made["popen"].append(self)

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, t=None):
        pass


def copy(src, dst, key, truth, run=None):
    c = types.SimpleNamespace(truth=truth, run=run, finish=lambda: None, pump=lambda: None, stats=lambda: {}, ended=[])
    c.truth_ended = c.ended.append
    made["copy"].append(c)
    return c


def api(self, method, params=None):
    made["api"].append((method, params))
    if method == "hello":
        return {"name": "rover", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        return {"run_key": f"rover/apartment/g{self.goals}", "profile": None}
    return {}


real_module, real_get, real_popen, real_api, real_connect, real_start, real_copy = (registry.module, robots.get, navapi.subprocess.Popen, navapi.NavRunner.api,
                                                                                     navapi.NavRunner._connect, navapi.GoalWatch.start, navapi.TruthCopy)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)
navapi.TruthCopy = copy
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self
robots._resolved.clear()
units = tmp / "units.json"
UNIT = {"sensor": "ev3-us", "serial": None, "hardware_revision": "rev A", "firmware": None, "where": {"robot": "rover", "port": "4"}, "since": "2026-12-01", "acquired": None,
        "status": "ok", "history": [], "calibration": {}, "notes": ""}
units.write_text(json.dumps({"US-2": UNIT}))


def installed(**keys):
    f = tmp / "installation.json"
    f.write_text(json.dumps({"installation": 1, "robots": {"rover": {"variant": "sim"}}, **keys}))
    os.environ[installation.ENV] = str(f)
    robots._resolved.clear()


def goal(name):
    fake.PROFILE = files[name]
    made["popen"].clear(), made["copy"].clear(), made["api"].clear()
    r = navapi.NavRunner(types.SimpleNamespace(source=tmp / "h", kind="pollen-duck-sim", truth_port=None, microduck_rl=None, sockets={"depth": tmp / "d.sock", "gate": tmp / "g.sock"}),
                         tmp / "data", tmp / f"out-{name}")
    r.goal = None
    r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    r.close()
    return made["copy"][-1].run


try:
    page = REPO / "sensors" / "ev3-us" / "sensor.json"
    installed(units=str(units))
    run = goal("named")
    p = run.get("provenance") or {}
    check("a goal of a robot whose sensor names a page: the official record has the block, the page by id, revision and blob id of the repository's file",
          p.get("sensors") == [{"id": "ev3-us", "revision": json.loads(page.read_text())["revision"], "blob": provenance.blob_id(page)}], run.get("provenance"))
    check("and the unit on the sensor's port, by its record's hash", p.get("units") == [{"label": "US-2", "sensor": "ev3-us", "serial": None, "hardware_revision": "rev A", "firmware": None,
                                                                                         "sha256": provenance.record_sha256(UNIT)}], p.get("units"))
    sent = json.dumps([x for x in made["api"] if x[0] == "goal.start"]) + json.dumps([q.cmd for q in made["popen"]])
    check("the navigator is told nothing of it: not in its argv, not in goal.start", "provenance" not in sent and "US-2" not in sent and str(units) not in sent, sent)
    check("the other run fields are as they were (the evaluator's profile is still recorded)", "evaluator_profile" in run and "build" in run)
    cp = run.get("evaluator_profile_copy") or {}
    check("the official run keeps the profile it was judged by (RFC-0050 4.1): as saved, its checksum the recorded evaluator_profile's, and its variant",
          cp.get("checksum") == run["evaluator_profile"]["checksum"] and checksum(cp.get("profile") or {}) == cp.get("checksum") and cp.get("variant") in ("sim", "real"),
          {k: cp.get(k) for k in ("checksum", "variant")})
    check("the navigator is told nothing of the copy either", "evaluator_profile_copy" not in sent)

    run = goal("inline")
    check("no sensor names a page: the record has no `provenance` at all", "provenance" not in run, run.get("provenance"))

    units.write_text("{broken")
    run = goal("named")
    p = run.get("provenance") or {}
    check("a units file that is not JSON: the goal still started, and the record has the page and an error entry for the units",
          bool(made["copy"]) and [s["id"] for s in p.get("sensors", [])] == ["ev3-us"] and len(p.get("units", [])) == 1 and "error" in p["units"][0], run.get("provenance"))
    units.unlink()
    run = goal("named")
    check("a units file that is not there: the same", len((run.get("provenance") or {}).get("units", [])) == 1 and "error" in run["provenance"]["units"][0], run.get("provenance"))

    installed()
    run = goal("named")
    check("an installation that names no units and no data folder: an error entry, the goal runs", "error" in ((run.get("provenance") or {}).get("units") or [{}])[0], run.get("provenance"))

    saved = fake.NAME
    class Bare(types.SimpleNamespace):
        pass
    bare = types.SimpleNamespace(out=tmp / "bo", data=tmp / "bd", payload_data=tmp / "bp", has_truth=False, host=types.SimpleNamespace(source=tmp / "h", kind="pollen-duck-sim", truth_port=None),
                                 variant="real", evaluator_scene=None, scene=types.SimpleNamespace(path=None))     # no robot_name
    evaluator = types.SimpleNamespace(meta={"path": "p.json", "checksum": "sha256:0", "version": None, "profile_version": 3}, plugins=types.SimpleNamespace(data={}))
    watch = navapi.GoalWatch(bare, "rover/apartment/gb", [], evaluator)
    err = (watch.copy.run or {}).get("provenance", {})
    check("a runner with no robot name still starts the goal: the record says so in `provenance.error`", "error" in err, watch.copy.run)

    # whatever the block holds, the record the referee writes passes the run format's own check
    from runfile import mcapio, validate
    odd = {"": dict(UNIT, where={"robot": "rover", "port": "9"}), "US-2": UNIT}
    units.write_text(json.dumps(odd))
    odd_sensors = {"a": {"kind": "range", "sensor": "ev3-us", "port": "9"}, "b": {"kind": "range", "sensor": "ev3-us", "port": "4"}}
    blk = provenance.block("rover", odd_sensors, [REPO / "sensors"], units)
    rec = mcapio.new_run("rover/lab/r1", {"name": "rover"}, "lab", "goal-run", 1_700_000_000_000_000_000, provenance=blk)
    check("an empty unit label becomes an error entry and the record passes validate", validate.check(0.0, "run", rec, 0.0) is None
          and any("error" in u for u in blk["units"]), (validate.check(0.0, "run", rec, 0.0), blk))
    for bad in ({"sensor": "ev3-us", "serial": 5, "where": {"robot": "rover", "port": "4"}}, {"sensor": "ev3-us", "firmware": ["x"], "where": {"robot": "rover", "port": "4"}}):
        units.write_text(json.dumps({"U": bad}))
        blk = provenance.block("rover", odd_sensors, [REPO / "sensors"], units)
        rec = mcapio.new_run("rover/lab/r1", {"name": "rover"}, "lab", "goal-run", 1_700_000_000_000_000_000, provenance=blk)
        check(f"a unit record with a field of the wrong type gives a block that passes validate: {sorted(bad)}", validate.check(0.0, "run", rec, 0.0) is None, (validate.check(0.0, "run", rec, 0.0), blk))

    real_build = provenance.for_robot
    provenance.for_robot = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    run = goal("named")
    check("a failure of the block's own code never stops the goal: the record says so in `provenance.error`", "boom" in (run.get("provenance") or {}).get("error", ""), run.get("provenance"))
    provenance.for_robot = real_build
finally:
    registry.module, robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_module, real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, navapi.TruthCopy = real_start, real_copy
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

print()
print("GOAL PROVENANCE", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
