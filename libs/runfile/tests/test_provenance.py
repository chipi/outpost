"""The provenance block of a run header (RFC-0043 section 3.4, integration step e): the sensor pages a robot's profile names (id, revision, the git blob id of the page file) and the units
found from the units file's `where {robot, port}` (label, serial, hardware_revision, firmware, the sha256 of the unit's record as stored). No page named: no block. A units file that
cannot be read: `units` holds an `error` sentence and the rest is written. The block is additive: the run record takes it (`new_run(provenance=)`) and `validate` checks its shape.
Files in a temporary folder, no installation, no host.
Run: cd libs/runfile && uv run python tests/test_provenance.py"""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import mcapio, provenance, validate
from runfile.store import build

check = Checks("PROVENANCE")
tmp = Path(tempfile.mkdtemp(prefix="prov-"))


def page(root: Path, sid: str, text: str | None = None, **extra) -> Path:
    folder = root / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sensor.json").write_text(text if text is not None else json.dumps({"sensor_version": 1, "revision": 3, "id": sid, **extra}))
    return folder / "sensor.json"


def unit(sensor: str, where, serial=None, **extra) -> dict:
    return {"sensor": sensor, "serial": serial, "hardware_revision": "B", "firmware": "1.2", "where": where, "since": "2026-12-01", "acquired": None,
            "status": "ok", "history": [], "calibration": {}, "notes": "", **extra}


def canon(u: dict) -> str:
    return hashlib.sha256(json.dumps(u, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


shared, private = tmp / "shared", tmp / "private" / "sensors"
shared.mkdir(parents=True)
private.mkdir(parents=True)
us_file = page(shared, "ev3-us")
d435_file = page(shared, "d435", driver="realsense")
UNITS = {"US-2": unit("ev3-us", {"robot": "rover", "port": "4"}), "CAM-1": unit("d435", {"robot": "rover", "port": "usb1"}, "123456", firmware="5.16"),
         "CAM-2": unit("d435", {"shelf": "A"}, "999"), "OTHER": unit("ev3-us", {"robot": "elsewhere", "port": "4"})}
units = tmp / "units.json"
units.write_text(json.dumps(UNITS, indent=2))
roots = [shared, private]
SENSORS = {"range": {"kind": "range", "sensor": "ev3-us", "port": "4"}, "front": {"kind": "depth_image", "sensor": "d435", "port": "usb1"},
           "inline": {"kind": "range", "port": "5"}}

# the blob id is git's own: sha1 of "blob <size>\0" and the bytes (the example of the Git book, and git itself on a fixture)
sample = tmp / "sample.txt"
sample.write_bytes(b"what is up, doc?")
check("the blob id of git's book example", provenance.blob_id(sample) == "bd9dbf5aae1a3862dd1526723246b20206e5fc37", provenance.blob_id(sample))
try:
    theirs = subprocess.run(["git", "hash-object", str(us_file)], capture_output=True, text=True, check=True).stdout.strip()
    check("the blob id of a page file is what `git hash-object` says", provenance.blob_id(us_file) == theirs, f"{provenance.blob_id(us_file)} vs {theirs}")
except (OSError, subprocess.CalledProcessError):
    print("SKIP no git: the blob id is checked against the book's example only")

b = provenance.block("rover", SENSORS, roots, units)
check("the block has `sensors` and `units`, and nothing else", sorted(b) == ["sensors", "units"], b)
check("each page used: id, revision and the blob id of its file, in id order",
      b["sensors"] == [{"id": "d435", "revision": 3, "blob": provenance.blob_id(d435_file)}, {"id": "ev3-us", "revision": 3, "blob": provenance.blob_id(us_file)}], b["sensors"])
cam = next(u for u in b["units"] if u.get("label") == "CAM-1")
check("a unit used: label, sensor, serial, hardware_revision, firmware and the sha256 of its record as stored",
      cam == {"label": "CAM-1", "sensor": "d435", "serial": "123456", "hardware_revision": "B", "firmware": "5.16", "sha256": canon(UNITS["CAM-1"])}, cam)
check("the units are the ones on the robot's ports: not a shelf's, not another robot's", sorted(u["label"] for u in b["units"]) == ["CAM-1", "US-2"], b["units"])
check("a unit with no serial records serial null", next(u for u in b["units"] if u["label"] == "US-2")["serial"] is None)
check("a sensor that names no page is not in the block", all(s["id"] != "inline" for s in b["sensors"]))
check("the block is JSON", json.loads(json.dumps(b)) == b)

edited = dict(UNITS, **{"CAM-1": unit("d435", {"robot": "rover", "port": "usb1"}, "123456", firmware="5.17")})
units.write_text(json.dumps(edited))
check("an edited unit record changes its sha256 (which look-alike hardware stood behind the run)", next(u for u in provenance.block("rover", SENSORS, roots, units)["units"] if u["label"] == "CAM-1")["sha256"] == canon(edited["CAM-1"]))
units.write_text(json.dumps(UNITS))
us_file.write_text(json.dumps({"sensor_version": 1, "revision": 4, "id": "ev3-us"}))
b2 = provenance.block("rover", SENSORS, roots, units)
check("an edited page changes its revision and blob id", [(s["revision"], s["blob"]) for s in b2["sensors"] if s["id"] == "ev3-us"] == [(4, provenance.blob_id(us_file))])

check("two sensors on one page: the page once", [s["id"] for s in provenance.block("rover", {**SENSORS, "rear": {"kind": "range", "sensor": "ev3-us", "port": "6"}}, roots, units)["sensors"]].count("ev3-us") == 1)
check("no sensor names a page: no block (not an empty one)", provenance.block("rover", {"inline": {"kind": "range"}}, roots, units) is None)
check("no sensors at all: no block", provenance.block("rover", None, roots, units) is None and provenance.block("rover", {}, roots, units) is None)
check("a sensor block that is not an object is not a page", provenance.block("rover", {"x": None, "y": "ev3-us"}, roots, units) is None)

# a page that cannot be found or read: the page is an entry with an error, the rest is written
bad = provenance.block("rover", {**SENSORS, "ghost": {"kind": "range", "sensor": "ghost", "port": "9"}}, roots, units)
ghost = next(s for s in bad["sensors"] if s["id"] == "ghost")
check("a page no catalog has: an entry with an error sentence, and the others are written", set(ghost) == {"id", "error"} and "ghost" in ghost["error"] and len(bad["sensors"]) == 3, bad["sensors"])
page(shared, "twice")
page(private, "twice")
two = provenance.block("rover", {"x": {"kind": "range", "sensor": "twice", "port": "1"}}, roots, units)
check("a page in two catalogs is an error, not a guess", set(two["sensors"][0]) == {"id", "error"} and "more than one" in two["sensors"][0]["error"], two)
page(shared, "broken", text="{not json")
br = provenance.block("rover", {"x": {"kind": "range", "sensor": "broken", "port": "1"}}, roots, units)
check("a page that is not JSON is an error entry", set(br["sensors"][0]) == {"id", "error"}, br)
check("a sensor id that is not a page id is an error entry, never a path", set(provenance.block("rover", {"x": {"kind": "range", "sensor": "../x", "port": "1"}}, roots, units)["sensors"][0]) == {"id", "error"})

# units: the file that cannot be read
for label, setup in (("missing", lambda: units.unlink()), ("not JSON", lambda: units.write_text("{nope")), ("not an object", lambda: units.write_text("[]"))):
    setup()
    e = provenance.block("rover", SENSORS, roots, units)
    check(f"a units file that is {label}: `units` is one error entry, the pages are still recorded",
          e["units"] == [{"error": e["units"][0]["error"]}] and units.name in e["units"][0]["error"] and [s["id"] for s in e["sensors"]] == ["d435", "ev3-us"], e)
none = provenance.block("rover", SENSORS, roots, None)
check("no units file named: the same, an error entry that says so", len(none["units"]) == 1 and "no units file is named" in none["units"][0]["error"], none)
check("no sensor has a port: no unit can be looked for, so a units file that is not there is no error",
      provenance.block("rover", {"x": {"kind": "range", "sensor": "ev3-us"}}, roots, tmp / "nowhere.json")["units"] == [])

units.write_text(json.dumps({**UNITS, "US-3": unit("ev3-us", {"robot": "rover", "port": "4"})}))
amb = provenance.block("rover", SENSORS, roots, units)
check("two units on one port: an error entry naming both, never a guess", any("US-2" in u.get("error", "") and "US-3" in u.get("error", "") for u in amb["units"]) and not any(u.get("label") in ("US-2", "US-3") for u in amb["units"]), amb["units"])
units.write_text(json.dumps({"US-2": "not an object", "CAM-1": UNITS["CAM-1"]}))
odd = provenance.block("rover", SENSORS, roots, units)
check("a unit record that is not an object is skipped; the others are read", [u["label"] for u in odd["units"] if "label" in u] == ["CAM-1"], odd["units"])
units.write_text(json.dumps(UNITS))
check("no unit on a port: nothing recorded for it (an unlisted sensor has no identity to record)", provenance.block("rover", {"x": {"kind": "range", "sensor": "ev3-us", "port": "8"}}, roots, units)["units"] == [])

# for_robot: the installation's catalogs and units, the repository's pages
inst = type("Inst", (), {"catalog": None, "catalogs": [tmp / "private" / ".."], "units": units})()
(tmp / "private" / "x").mkdir(exist_ok=True)
check("for_robot reads the shared folder it is given, the installation's units, and takes a Profile's `data`",
      provenance.for_robot(inst, "rover", type("P", (), {"data": {"sensors": SENSORS}})(), shared) == provenance.block("rover", SENSORS, provenance.sensorreaders.catalog_roots(inst, shared), units))
check("for_robot with no installation and no data folder: an error entry, not an exception",
      provenance.for_robot(None, "rover", {"sensors": SENSORS}, shared)["units"][0]["error"].startswith("no units file is named"))

# error sentences name a file by its basename, not the machine's path
for setup in (lambda: units.write_text("{nope"), lambda: units.unlink()):
    setup()
    sentence = provenance.block("rover", SENSORS, roots, units)["units"][0]["error"]
    check("a units error names the file, not the folder it is in", "units.json" in sentence and str(units.parent) not in sentence, sentence)
page(shared, "broken2", text="{x")
sentence = provenance.block("rover", {"x": {"kind": "range", "sensor": "broken2", "port": "1"}}, roots, None)["sensors"][0]["error"]
check("a page error names the file, not the folder it is in", "sensor.json" in sentence and str(shared) not in sentence, sentence)
gone = provenance.block("rover", {"x": {"kind": "range", "sensor": "ghost2", "port": "1"}}, roots, None)["sensors"][0]["error"]
check("a page in no catalog says which catalogs by name, not by path", str(tmp) not in gone and "ghost2" in gone, gone)
units.write_text(json.dumps(UNITS))

# one unit and its page (a Workshop recording: the stand has no robot and no port)
one = provenance.for_unit("CAM-1", UNITS["CAM-1"], roots)
check("for_unit: the unit's page and the unit, as the robot's lookup gives them",
      one == {"sensors": [{"id": "d435", "revision": 3, "blob": provenance.blob_id(d435_file)}],
              "units": [{"label": "CAM-1", "sensor": "d435", "serial": "123456", "hardware_revision": "B", "firmware": "5.16", "sha256": canon(UNITS["CAM-1"])}]}, one)
check("for_unit: a unit on a shelf is a unit all the same (it is the one recorded)", provenance.for_unit("CAM-2", UNITS["CAM-2"], roots)["units"][0]["label"] == "CAM-2")
ghosted = provenance.for_unit("G", unit("ghost", {"desk": "x"}), roots)
check("for_unit: a page no catalog has is an error entry and the unit is still recorded", set(ghosted["sensors"][0]) == {"id", "error"} and ghosted["units"][0]["label"] == "G", ghosted)
check("for_unit: a record that is not an object is an error entry", provenance.for_unit("X", "text", roots)["units"] == [{"error": "unit 'X' is not an object in the units file"}] and provenance.for_unit("X", "text", roots)["sensors"] == [])

# the run record
blk = provenance.block("rover", SENSORS, roots, units)
rec = mcapio.new_run("rover/lab/run1", {"name": "rover"}, "lab", "goal-run", 1_700_000_000_000_000_000, provenance=blk)
check("new_run keeps the block", rec["provenance"] == blk)
check("a run with no block has no `provenance` key: its record is what it was", "provenance" not in mcapio.new_run("rover/lab/run1", {"name": "rover"}, "lab", "goal-run", 1_700_000_000_000_000_000))
check("the Observatory's validation accepts a run record with the block", validate.check(0.0, "run", rec, 0.0) is None, validate.check(0.0, "run", rec, 0.0))
check("and one with an error entry", validate.check(0.0, "run", {**rec, "provenance": {"sensors": [{"id": "x", "error": "no page"}], "units": [{"error": "no file"}]}}, 0.0) is None)
for bad_block, label in (("text", "not an object"), ({"sensors": "x"}, "sensors not a list"), ({"sensors": [1]}, "a sensors entry that is not an object"), ({"units": {}}, "units not a list"),
                         ({"sensors": [{"id": "x"}]}, "a sensors entry with neither revision nor error"), ({"units": [{"label": "A"}]}, "a unit with no sha256 and no error"),
                         ({"units": [{"error": 3}]}, "an error that is not text"), ({"extra": 1}, "an unknown key")):
    why = validate.check(0.0, "run", {**rec, "provenance": bad_block}, 0.0)
    check(f"the validation refuses a block with {label}", isinstance(why, str) and "provenance" in why, why)

# the file and the store: the block is in the run record on disk, the Observatory's store keeps it, and a run without one is as it was
d = mcapio.write(tmp / "data" / "rover" / "lab" / "run1", rec, [(0.5, "end", {"verdict": "ended"})]).parent
check("the block is in the run record as written to the file", next(p for _t, k, p in mcapio.read(d) if k == "run")["provenance"] == blk)
check("Store.apply keeps it in the run (what GET /api/v1/runs/<key> returns)", build(mcapio.read(d)).run.get("provenance") == blk)
plain = mcapio.write(tmp / "data" / "rover" / "lab" / "run2", mcapio.new_run("rover/lab/run2", {"name": "rover"}, "lab", "goal-run", 1_700_000_000_000_000_000), [(0.5, "end", {"verdict": "ended"})]).parent
check("a run with none has none in its summary", "provenance" not in build(mcapio.read(plain)).run)

check.done()
