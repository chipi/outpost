"""A bench file and its session as a run (RFC-0042 section 3.5, W1b; its amendment of 2026-12-22, "Bench sessions"): the file is read and checked (a gap rule tighter than the truth's error is refused),
the geometry that places the robot and gives the truth is pure, the score is one number, and the session is written as a run of kind `bench` through runfile's Recorder, which the reader
validates, the index lists for the robot and the Observatory's catalog shows. Nothing here starts a simulator: the readings are numbers the test makes up. The robot is a field of the file, not a
constant: the file names the bench rig (`bench-rig`, which has no registration yet), and the same file with another `robot` writes under that robot's name and takes its mount from that robot's profile.
Run: cd libs/runner && uv run python tests/test_bench.py"""

import atexit
import copy
import hashlib
import json
import math
import shutil
import tempfile
from pathlib import Path

from outpost_runner import bench
from runfile import keys, mcapio, profile, provenance, validate
from runfile.catalog import Catalog
from runfile.store import build

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except bench.BenchError as e:
        return str(e)
    return None


tmp = Path(tempfile.mkdtemp(prefix="bench-"))
atexit.register(shutil.rmtree, tmp, True)
REPO = Path(__file__).resolve().parents[3]
FILE = REPO / "sensors" / "benches" / "range" / "ev3-us-distance.json"
EV3_PROFILE = REPO / "robots" / "ev3-base" / "profile.json"
SENSORS = REPO / "sensors"
T0 = 1_700_000_000 * 10**9
RIG = {"footprint": {"radius_m": 0.05, "height_m": 0.12}, "sensors": {"range": {"kind": "range", "port": "4", "mount": {"x_m": 0.02, "y_m": 0.0}}}}     # a stand-in for the bench rig's profile, which does not exist yet

# ---- the file in the repository -------------------------------------------------------------------------------------------------------
raw = bench.load(FILE)
check("the EV3 ultrasonic's distance bench loads: kind range, sensor ev3-us, robot bench-rig, a sim truth of error 0, one range rule",
      (raw["kind"], raw["sensor"], raw["robot"]) == ("range", "ev3-us", "bench-rig") and raw["truth"] == {"source": "sim", "error_mm": 0}
      and set(raw["rules"]) == {"range_error_mm"}, raw)
check("it needs no motion and no render, and names a minimum rate", raw["needs_motion"] is False and raw["needs_render"] is False and raw["rate_hz_min"] > 0)
check("its steps are distances with a number of readings each, nearest first", all(s["distance_m"] > 0 and s["n_readings"] >= 1 for s in raw["steps"])
      and [s["distance_m"] for s in raw["steps"]] == sorted(s["distance_m"] for s in raw["steps"]) and len(raw["steps"]) >= 3)
check("the scene is inline static boxes, with the wall the steps measure to; the file's id is its filename", raw["scene"]["boxes"][0]["name"] == raw["target"] and FILE.stem == raw["id"])
check("sha256_of is the sha256 of the file's bytes", bench.sha256_of(FILE) == hashlib.sha256(FILE.read_bytes()).hexdigest())


# ---- what is refused, in a sentence naming it ---------------------------------------------------------------------------------------
def mutate(**over):
    r = copy.deepcopy(raw)
    r.update(over)
    return r


why = refused(bench.check, mutate(truth={"source": "tape", "error_mm": 2}, rules={"range_error_mm": 1}))
check("a gap rule tighter than the truth's error is refused when the file is read (RFC-0042 section 3.5), naming both", why is not None and "range_error_mm" in why and "2" in why and "tape" in why, why)
check("a rule equal to the truth's error is accepted", refused(bench.check, mutate(truth={"source": "tape", "error_mm": 2}, rules={"range_error_mm": 2})) is None)
check("a sim truth of error 0 accepts any rule above 0", refused(bench.check, mutate(rules={"range_error_mm": 0.5})) is None)
for what, bad in (("an unknown kind", {"kind": "lidar"}), ("an unknown truth source", {"truth": {"source": "guess", "error_mm": 0}}), ("a negative truth error", {"truth": {"source": "sim", "error_mm": -1}}),
                  ("no steps", {"steps": []}), ("a step with no readings", {"steps": [{"distance_m": 0.5, "n_readings": 0}]}), ("a step at distance 0", {"steps": [{"distance_m": 0, "n_readings": 3}]}),
                  ("a rule the kind does not have", {"rules": {"range_error_mm": 10, "lost_returns": 0}}), ("no rule", {"rules": {}}), ("a robot that is not a key part", {"robot": "EV3 Base"}),
                  ("a target that is not a box of the scene", {"target": "door"}), ("an unknown key", {"colour": "red"}), ("a needs_motion that is not true or false", {"needs_motion": "no"}),
                  ("a score with no penalty", {"score": {}})):
    why = refused(bench.check, mutate(**bad))
    check(f"{what} is refused", why is not None, why)
turned = copy.deepcopy(raw)
turned["scene"]["boxes"][0]["yaw"] = 0.3
check("a wall that is turned is refused (the distance is along the heading, to a wall square to it)", refused(bench.check, turned) is not None)
bad_file = tmp / "x.json"
bad_file.write_text("{not json")
check("a file that is not JSON is refused, naming it", "x.json" in (refused(bench.load, bad_file) or ""))
check("a file that is not there is refused, naming it", "nope.json" in (refused(bench.load, tmp / "nope.json") or ""))

# ---- geometry: where the robot stands and what the truth is ----------------------------------------------------------------------------
MOUNT = (0.08609, 0.0004)       # the EV3's ultrasonic in its profile (sensors.range.mount): a mount to test the geometry with, read from that profile below
ev3 = profile.load_profile(EV3_PROFILE, "sim")
check("the mount is read from the profile's sensor of the bench's kind, never a constant here", bench.mount_of(ev3.data, "range") == MOUNT and bench.mount_of(RIG, "range") == (0.02, 0.0),
      (bench.mount_of(ev3.data, "range"), bench.mount_of(RIG, "range")))
check("a profile with no sensor of that kind is refused", refused(bench.mount_of, {"sensors": {}}, "range") is not None)
check("a profile whose sensor has no mount is refused", refused(bench.mount_of, {"sensors": {"range": {"kind": "range"}}}, "range") is not None)
wall = bench.wall_x(raw)
box = raw["scene"]["boxes"][0]
check("the wall's face is its centre less its half thickness", abs(wall - (box["cx"] - box["hx"])) < 1e-12, wall)
for d in (0.2, 0.5, 1.0, 2.0):
    pose = bench.place_pose(raw, d, MOUNT)
    t = bench.truth_range_m(raw, pose, MOUNT)
    check(f"placed for {d} m the truth is {d} m from the sensor, whatever the mount", pose[2] == 0.0 and abs(t - d) < 1e-9, (pose, t))
    t0 = bench.truth_range_m(raw, bench.place_pose(raw, d, (0.0, 0.0)), (0.0, 0.0))
    check(f"and with a sensor at the body's centre ({d} m)", abs(t0 - d) < 1e-9, t0)
x, y, _ = bench.place_pose(raw, 1.0, MOUNT)
check("the sensor is on the wall's centre line", abs(y + MOUNT[1] - box["cy"]) < 1e-12)
a = math.radians(20)
sx = x + MOUNT[0] * math.cos(a) - MOUNT[1] * math.sin(a)
check("a robot turned 20 degrees: the truth is the beam's length to the wall's plane, not the distance across", abs(bench.truth_range_m(raw, (x, y, a), MOUNT) - (wall - sx) / math.cos(a)) < 1e-9)
check("a robot facing away from the wall has no truth", bench.truth_range_m(raw, (x, y, math.pi), MOUNT) is None)
start = bench.place_pose(raw, 0.5, MOUNT)
content = bench.scene_content(raw, start)
check("the scene sent to the host is the file's scene by content, with the robot's start; no `scenes/` entry exists for it", content["id"] == raw["scene"]["id"] and content["boxes"] == raw["scene"]["boxes"]
      and content["starts"]["default"] == list(start) and not (REPO / "scenes" / raw["scene"]["id"]).exists(), content)
check("the scene's checksum is the content's: the same content, the same checksum", bench.scene_checksum(content) == bench.scene_checksum(json.loads(json.dumps(content))) and bench.scene_checksum(content).startswith("sha256:"))
for st in raw["steps"]:
    p = bench.place_pose(raw, st["distance_m"], MOUNT)
    b = raw["scene"]["bounds"]
    check(f"the {st['distance_m']} m step stands the robot inside the scene's bounds", b[0] < p[0] < b[1] and b[2] < p[1] < b[3], (p, b))

# ---- the step's result and the score -----------------------------------------------------------------------------------------------------
RULE = raw["rules"]["range_error_mm"]
PEN = raw["score"]["penalty_mm"]
step = {"distance_m": 0.5, "n_readings": 4}
pose = bench.place_pose(raw, 0.5, MOUNT)
res = bench.measure_step(raw, 2, step, pose, MOUNT, [0.50, 0.51, 0.49, 0.50], 7.5)
check("a step's result: truth, the readings, mean absolute error in mm, the signed bias, the rule", res["step"] == 2 and abs(res["truth_m"] - 0.5) < 1e-6 and res["lost"] == 0 and res["t_s"] == 7.5
      and abs(res["error_mm"] - 5.0) < 1e-6 and abs(res["bias_mm"]) < 1e-6 and res["within_rule"] is (5.0 <= RULE) and res["distance_m"] == 0.5 and res["readings_m"] == [0.50, 0.51, 0.49, 0.50], res)
res = bench.measure_step(raw, 0, step, pose, MOUNT, [0.5, None, 0.5, None], 1.0)
check("readings with no return are counted lost and do not enter the error", res["lost"] == 2 and abs(res["error_mm"]) < 1e-6 and res["within_rule"] is True, res)
res = bench.measure_step(raw, 0, step, pose, MOUNT, [None, None, None, None], 1.0)
check("a step with no return at all has no error, and is outside the rule", res["error_mm"] is None and res["lost"] == 4 and res["within_rule"] is False, res)
res = bench.measure_step(raw, 0, step, pose, MOUNT, [0.5 + (RULE + 1) / 1000.0] * 4, 1.0)
check("a mean error over the rule is outside it", res["within_rule"] is False and abs(res["error_mm"] - (RULE + 1)) < 1e-6, res)
check("fewer readings than the file asks for is refused", refused(bench.measure_step, raw, 0, step, pose, MOUNT, [0.5], 1.0) is not None)


def made(errors):
    return [{"error_mm": e, "within_rule": e is not None and e <= RULE, "lost": 0 if e is not None else 4} for e in errors]


s = bench.summarise(raw, made([2.0, 4.0, 6.0]))
check("the score is the mean absolute error in mm over the steps, plus the stated penalty per step outside the rule; lower is better",
      abs(s["value"] - 4.0) < 1e-9 and s["steps_out"] == 0 and s["mean_error_mm"] == 4.0 and s["unit"] == "mm" and s["lower_is_better"] is True and s["within_rules"] is True, s)
s = bench.summarise(raw, made([2.0, RULE + 10.0]))
check("one step outside the rule adds the penalty once", abs(s["value"] - ((2.0 + RULE + 10.0) / 2 + PEN)) < 1e-9 and s["steps_out"] == 1 and s["within_rules"] is False, s)
s = bench.summarise(raw, made([2.0, None]))
check("a step with no reading is outside the rule, leaves the mean to the others, and costs the penalty", abs(s["value"] - (2.0 + PEN)) < 1e-9 and s["steps_out"] == 1 and s["steps_lost"] == 1, s)
s = bench.summarise(raw, made([None, None]))
check("every step lost: the score is the penalties alone", abs(s["value"] - 2 * PEN) < 1e-9 and s["mean_error_mm"] is None, s)
check("a worse run scores higher", bench.summarise(raw, made([3.0, 3.0]))["value"] < bench.summarise(raw, made([3.0, 30.0]))["value"])
check("no results is refused", refused(bench.summarise, raw, []) is not None)


# ---- the session as a run ------------------------------------------------------------------------------------------------------------------
def fake_results(raw_, mount, err_mm=3.0):
    out = []
    for i, st in enumerate(raw_["steps"]):
        pose_ = bench.place_pose(raw_, st["distance_m"], mount)
        truth = bench.truth_range_m(raw_, pose_, mount)
        out.append(bench.measure_step(raw_, i, st, pose_, mount, [round(truth + err_mm / 1000.0, 3)] * st["n_readings"], 1.0 + 2.0 * i))
    return out


rig_mount = bench.mount_of(RIG, "range")
results = fake_results(raw, rig_mount)
INPUTS = {"profile_checksum": profile.checksum(json.loads(EV3_PROFILE.read_text())), "scene_sha256": bench.scene_checksum(content), "bench_sha256": bench.sha256_of(FILE),
          "versions": {"outpost_runner": "0.1.0", "commit": "0123456789ab", "dirty": False}}
roots = provenance.catalog_roots(None, SENSORS)
block = bench.provenance_of(raw, RIG, roots, None)
check("the provenance names the bench's sensor page (revision and blob) and, with no units file, says so in an entry; the rig's profile names no page itself",
      block is not None and block["sensors"][0]["id"] == "ev3-us" and block["sensors"][0].get("blob") and block["units"][0].get("error") and "sensor" not in RIG["sensors"]["range"], block)
entry = bench.robot_entry(raw, RIG)
check("the run's robot is the bench's, with the profile's radius and height", entry == {"name": "bench-rig", "radius": 0.05, "height": 0.12}, entry)
data = tmp / "data"
RUN = "ev3-us-distance-20261222t101500z"
NOTES = [{"kind": "quantisation", "text": "the simulated sensor reads whole centimetres"}]
path = bench.write_run(data, raw, run=RUN, results=results, inputs=INPUTS, robot=entry, started_at_ns=T0, provenance=block, notes=NOTES)
key = "bench-rig/" + raw["scene"]["id"] + "/" + RUN
check("the run is at robot/scene/run, the key's first part the robot's name, and finished (run.mcap, no live file, no lock)", path == keys.run_dir(data, key) / "run.mcap" and path.is_file()
      and not (path.parent / "run.live.mcap").exists() and not (path.parent / "writer.lock").exists(), path)
runs = list(mcapio.read(path.parent, keep_raw=True))
head = runs[0][2] if runs and runs[0][1] == "run" else None
check("the header is valid for the run format, kind bench, robot as given, scene the bench scene's id", head is not None and validate.check(0.0, "run", head, 0.0) is None
      and head["kind"] == "bench" and head["robot"] == entry and head["scene"] == raw["scene"]["id"] and head["key"] == key and head["started_at_ns"] == T0, head and validate.check(0.0, "run", head, 0.0))
session = head["session"]
check("session: role, bench, units, mode sim, the input identities, the truth, the rules, the per-step results and the score",
      session["role"] == "baseline" and session["bench"] == "ev3-us-distance" and session["mode"] == "sim" and session["units"] == [{"label": "ev3-us-sim", "sensor": "ev3-us"}]
      and session["inputs"] == INPUTS and session["truth"] == raw["truth"] and session["rules"] == raw["rules"] and session["steps"] == results
      and session["score"] == bench.summarise(raw, results), {k: session[k] for k in session if k != "steps"})
check("the session carries the notes it was given, and the report does", session["notes"] == NOTES and json.loads((path.parent / "report.json").read_text())["notes"] == NOTES)
check("the header carries the provenance block", head["provenance"] == block and validate.provenance_error(head["provenance"]) is None)
check("the writer names itself", head["writer"]["program"] == "outpost-runner" and head["writer"]["version"], head["writer"])
events = [(t, p) for t, kind, p in runs if kind == "event"]
check("one event per step, in order, at the step's time, naming its distance and carrying its result", [t for t, _ in events] == [r["t_s"] for r in results] and len(events) == len(raw["steps"])
      and all(p["kind"] == "bench-step" and f"{r['distance_m']:g} m" in p["text"] and p["raw"]["step"] == i for i, ((_, p), r) in enumerate(zip(events, results))), [p["text"] for _, p in events])
end = runs[-1]
check("the last record is `end`, verdict ended, carrying the score and the bench", end[1] == "end" and end[2]["verdict"] == "ended" and end[2]["score"] == session["score"]["value"] and end[2]["bench"] == "ev3-us-distance", end)
bad = [(k, validate.check(t, k, p, 0.0)) for t, k, p in runs if validate.check(t, k, p, 0.0)]
check("every record passes the reader's checks", not bad, bad)
built = build(mcapio.read(path.parent))
check("the store reads it with no rejects, and keeps the session and the provenance", built.run["rejects"] == 0 and built.run["session"] == session and built.run["provenance"] == block and built.run["status"] == "ended",
      (built.run["rejects"], built.run["first_error"]))
check("its events are the run's events", [e["kind"] for e in built.run["events"]] == ["bench-step"] * len(results))
report = json.loads((path.parent / "report.json").read_text())
check("report.json beside the run holds the bench, the truth, the rules, the steps and the score (a place runs have: the reader's settings-dump folder)",
      report["bench"] == "ev3-us-distance" and report["steps"] == results and report["score"] == session["score"] and report["truth"] == raw["truth"] and report["rules"] == raw["rules"], sorted(report))
cat = Catalog(data, tmp / "index.sqlite")
cat.scan()                                   # the Observatory's own pass over the data folder
listed = cat.list_runs(robot="bench-rig")
check("the Observatory's list for the robot has it, with its role, unit and status", len(listed) == 1 and listed[0]["key"] == key and listed[0]["kind"] == "bench" and listed[0]["role"] == "baseline"
      and listed[0]["unit"] == "ev3-us-sim" and listed[0]["rejects"] == 0 and listed[0]["status"] == "ended", listed)
check("the filters take it: by role, by unit; and another robot's list does not", len(cat.list_runs(role="baseline")) == 1 and len(cat.list_runs(unit="ev3-us-sim")) == 1 and cat.list_runs(robot="ev3-base") == [])
mine = next(s for s in cat.scenes_with_runs()["scenes"] if s["id"] == raw["scene"]["id"])
check("the bench scene is a scene of kind `no layout` in the catalog, which Mission Control never offers as a world", mine["kind"] == "no layout" and len(mine["runs"]) == 1, mine)
try:
    bench.write_run(data, raw, run=RUN, results=results, inputs=INPUTS, robot=entry, started_at_ns=T0, provenance=block, notes=NOTES)
    twice = False
except mcapio.WriterBusy:
    twice = True
check("writing the same run again is refused, the first untouched", twice and json.loads((path.parent / "report.json").read_text()) == report)

v = bench.versions()
check("versions name the program, the checkout's commit and whether the tree is dirty", set(v) == {"outpost_runner", "commit", "dirty"} and v["outpost_runner"] and isinstance(v["dirty"], (bool, type(None))), v)

# ---- the robot is a field --------------------------------------------------------------------------------------------------------------------
other = mutate(robot="ev3-base")
ev3_mount = bench.mount_of(ev3.data, "range")
other_results = fake_results(other, ev3_mount, 1.0)
other_entry = bench.robot_entry(other, ev3.data)
p2 = bench.write_run(data, other, run="on-the-ev3", results=other_results, inputs=INPUTS, robot=other_entry, started_at_ns=T0 + 10**9, provenance=None)
head2 = next(p for t, kind, p in mcapio.read(p2.parent) if kind == "run")
cat.scan()
check("the same file with another robot is written under that robot's name, valid, listed for it, with the mount of its own profile",
      head2["key"].startswith("ev3-base/") and head2["robot"]["name"] == "ev3-base" and validate.check(0.0, "run", head2, 0.0) is None
      and [r["key"] for r in cat.list_runs(robot="ev3-base")] == [head2["key"]] and other_results[0]["pose"][0] != results[0]["pose"][0], head2["key"])
why = refused(bench.write_run, data, other, run="wrong-robot", results=other_results, inputs=INPUTS, robot={"name": "bench-rig", "radius": 0.1, "height": 0.1}, started_at_ns=T0)
check("a run whose robot is not the bench's is refused, writing nothing", why is not None and "ev3-base" in why and not (data / "runs" / "bench-rig" / other["scene"]["id"] / "wrong-robot").exists(), why)
why = refused(bench.write_run, data, raw, run="Bad Name", results=results, inputs=INPUTS, robot=entry, started_at_ns=T0)
check("a run name that is not a key part is refused", why is not None and "Bad Name" in why, why)
why = refused(bench.write_run, data, raw, run="short", results=results[:1], inputs=INPUTS, robot=entry, started_at_ns=T0)
check("results that are not the file's steps are refused, writing nothing", why is not None and "steps" in why and not keys.run_dir(data, "bench-rig/" + raw["scene"]["id"] + "/short").exists(), why)
why = refused(bench.write_run, data, raw, run="odd-role", results=results, inputs=INPUTS, robot=entry, started_at_ns=T0, role="sing")
check("a role the Workshop does not know is refused", why is not None and "role" in why, why)

print("test_bench FAIL: " + ", ".join(failures) if failures else "test_bench PASS")
raise SystemExit(1 if failures else 0)
