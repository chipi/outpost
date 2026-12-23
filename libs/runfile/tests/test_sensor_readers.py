"""Which sensors of a robot get a reader, from the merged profile, the catalogs and the units file (RFC-0043's amendment of 2026-12-22, integration step d3).
A profile's `sensors.<id>.sensor` names a page; a page with a `driver` names the reader's device; the unit on the sensor's port (the units file's `where {robot, port}`)
gives the serial. A sensor that names a page with a driver gives {sensor, page, driver, serial, port} or {sensor, page, reason}; one that names none, or a page with no
driver, gives nothing. Files in a temporary folder, no installation, no host.
Run: cd libs/runfile && uv run python tests/test_sensor_readers.py"""

import json
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import installation, sensorreaders

check = Checks("SENSOR READERS")
tmp = Path(tempfile.mkdtemp(prefix="sr-", dir=None))


def page(root: Path, sid: str, **extra) -> None:
    folder = root / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": sid, **extra}))


def unit(sensor: str, where, serial=None) -> dict:
    return {"sensor": sensor, "serial": serial, "hardware_revision": None, "firmware": None, "where": where, "since": "2026-12-01", "acquired": None,
            "status": "ok", "history": [], "calibration": {}, "notes": ""}


shared, private, other = tmp / "shared", tmp / "private" / "sensors", tmp / "other" / "sensors"
for r in (shared, private, other):
    r.mkdir(parents=True)
page(shared, "d435", driver="realsense", name="Intel RealSense D435")
page(shared, "ev3-us")                                   # no driver: a LEGO sensor, the gate's
page(shared, "lego-us", driver="lego")                   # a LEGO sensor read through the robot's gate (GATE_DRIVERS): its device is the gate, not a unit with a serial
page(shared, "oak", driver="oak")
page(private, "oak", driver="oak")                       # the same id in two catalogs: refused, never guessed
page(other, "tof", driver="vl53")
(private / "d435x").mkdir()                              # a folder with no page: not an error here, the Workshop reports it
units = tmp / "units.json"
units.write_text(json.dumps({
    "CAM-1": unit("d435", {"robot": "rover", "port": "usb1"}, "123456"),
    "CAM-2": unit("d435", {"shelf": "A"}, "999"),
    "US-2": unit("ev3-us", {"robot": "rover", "port": "4"}),
    "T-1": unit("tof", {"robot": "rover", "port": "i2c"}, None),
    "T-2": unit("tof", {"robot": "rover", "port": "i2c2"}, "1"),
    "T-3": unit("tof", {"robot": "rover", "port": "i2c2"}, "2"),
    "O-1": unit("oak", {"robot": "rover", "port": "usb2"}, "77"),
    "X-1": unit("d435", {"robot": "rover", "port": "usb9"}, "5"),
}))
roots = [shared, private, other]

SENSORS = {
    "front": {"kind": "depth_image", "sensor": "d435", "port": "usb1"},
    "range": {"kind": "range", "sensor": "ev3-us", "port": "4"},
    "inline": {"kind": "range", "port": "4"},
    "tof": {"kind": "range", "sensor": "tof", "port": "i2c"},
    "noport": {"kind": "depth_image", "sensor": "d435"},
    "nounit": {"kind": "depth_image", "sensor": "d435", "port": "usb3"},
    "twounits": {"kind": "range", "sensor": "tof", "port": "i2c2"},
    "nopage": {"kind": "image", "sensor": "nothing", "port": "usb4"},
    "twopages": {"kind": "depth_image", "sensor": "oak", "port": "usb2"},
    "otherpage": {"kind": "depth_image", "sensor": "d435", "port": "usb9"},
}
got = sensorreaders.readers("rover", SENSORS, roots, units)

check("a sensor that names a page with a driver: the page, the driver, the serial of the unit on its port", got["front"] == {"sensor": "front", "page": "d435", "driver": "realsense", "serial": "123456", "port": "usb1",
                                                                                                                                                             "unit": {"label": "CAM-1", "serial": "123456", "model": "Intel RealSense D435", "page": "d435"}}, got.get("front"))
check("a unit that is on a shelf is not on the port: CAM-2's serial is not used", got["front"]["serial"] == "123456")
check("a unit with no serial gives serial None (the reader takes the first device)", got["tof"] == {"sensor": "tof", "page": "tof", "driver": "vl53", "serial": None, "port": "i2c",
                                                                                          "unit": {"label": "T-1", "serial": None, "model": None, "page": "tof"}}, got.get("tof"))
check("the unit's `model` is the page's name, and None (not a guess) when the page has none", got["front"]["unit"]["model"] == "Intel RealSense D435" and got["tof"]["unit"]["model"] is None)
check("a row that has a reason has no unit (the unit was not found)", all("unit" not in got[k] for k in ("noport", "nounit", "twounits", "nopage", "twopages")), got["nounit"])
check("a sensor whose page has no driver gives nothing (the gate's LEGO sensors)", "range" not in got)
check("a sensor that names no page gives nothing (inline values stay valid)", "inline" not in got)
check("a sensor with no port has a reason", set(got["noport"]) == {"sensor", "page", "reason"} and "port" in got["noport"]["reason"], got["noport"])
check("no unit on the port: a reason that names the robot and port, and no guess", "usb3" in got["nounit"]["reason"] and "reason" in got["nounit"] and "serial" not in got["nounit"], got["nounit"])
check("two units on one port: a reason that names both", "T-2" in got["twounits"]["reason"] and "T-3" in got["twounits"]["reason"], got["twounits"])
check("a page that no catalog has: a reason that names it", "nothing" in got["nopage"]["reason"], got["nopage"])
check("a page in two catalogs: a reason that names both folders, never one picked", str(shared) in got["twopages"]["reason"] and str(private) in got["twopages"]["reason"], got["twopages"])
check("a unit of a page on the port is the one used: usb9's unit is of d435", got["otherpage"]["serial"] == "5", got["otherpage"])
check("the private and other people's catalogs are read: tof is in `other`", got["tof"]["driver"] == "vl53")
check("another robot's units are not this robot's: no unit on `rover`'s port for robot `rover2`", "reason" in sensorreaders.readers("rover2", {"front": SENSORS["front"]}, roots, units)["front"])

# the units file and the page's own faults are reasons, not exceptions
missing = sensorreaders.readers("rover", {"front": SENSORS["front"]}, roots, tmp / "none.json")
check("no units file: a reason that names the file", "none.json" in missing["front"]["reason"], missing)
(tmp / "bad.json").write_text("{not json")
check("a units file that is not JSON: a reason", "bad.json" in sensorreaders.readers("rover", {"front": SENSORS["front"]}, roots, tmp / "bad.json")["front"]["reason"])
page(shared, "broken", driver=3)
check("a page whose `driver` is not a driver id: a reason", "driver" in sensorreaders.readers("rover", {"b": {"kind": "range", "sensor": "broken", "port": "1"}}, roots, units)["b"]["reason"])
(shared / "unreadable").mkdir()
(shared / "unreadable" / "sensor.json").write_text("{nope")
check("a page that is not JSON: a reason", "unreadable" in sensorreaders.readers("rover", {"u": {"kind": "range", "sensor": "unreadable", "port": "1"}}, roots, units)["u"]["reason"])
check("a sensor id that would climb out of the catalog is not a page: a reason", "reason" in sensorreaders.readers("rover", {"u": {"kind": "range", "sensor": "../x", "port": "1"}}, roots, units)["u"])
check("a profile with no sensors gives none", sensorreaders.readers("rover", {}, roots, units) == {} and sensorreaders.readers("rover", None, roots, units) == {})

# the page half alone, for a simulated robot: no units, so no unit reason
pg = sensorreaders.pages(SENSORS, roots)
check("pages: the sensors that name a page with a driver, with the driver and no serial or unit reason", pg["front"] == {"sensor": "front", "page": "d435", "driver": "realsense"}
      and "nounit" in pg and "reason" not in pg["nounit"] and "range" not in pg and "inline" not in pg, pg)
check("pages: a page that no catalog has, or two do, is a row with a reason (a page-id typo)", "nothing" in pg["nopage"]["reason"] and "more than one catalog" in pg["twopages"]["reason"], (pg["nopage"], pg["twopages"]))

# the catalogs of an installation, and the units path
inst = installation.parse({"installation": 1, "catalog": str(tmp / "private"), "catalogs": [str(tmp / "other")], "units": str(units)}, tmp / "installation.json")
check("an installation's catalogs are the shared sensors, its `catalog` and its `catalogs`, in that order, each its sensors/ folder",
      sensorreaders.catalog_roots(inst, shared) == [shared, private, other], sensorreaders.catalog_roots(inst, shared))
check("with no installation the shared folder alone", sensorreaders.catalog_roots(None, shared) == [shared])
check("the units path is the installation's `units`", sensorreaders.units_path(inst) == units)
bare = installation.parse({"installation": 1, "data": str(tmp / "data")}, tmp / "i2.json")
check("else runfile.layout's: <data>/state/workshop/units.json", sensorreaders.units_path(bare) == tmp / "data" / "state" / "workshop" / "units.json", sensorreaders.units_path(bare))
check("through the installation: the same answers", sensorreaders.for_robot(inst, "rover", {"sensors": SENSORS}, shared)["front"]["serial"] == "123456")

# a gate driver (ADR-0042's amendment of 2026-12-23): no unit, no serial and no port is needed, since the device is the robot's own gate
gate = sensorreaders.readers("rover", {"range": {"kind": "range", "sensor": "lego-us", "port": "4"}, "bare": {"kind": "range", "sensor": "lego-us"}}, roots, None)
check("a sensor whose page's driver is a gate driver gives its driver and no serial, with no units file named",
      gate["range"] == {"sensor": "range", "page": "lego-us", "driver": "lego", "serial": None, "port": "4", "unit": None}, gate["range"])
check("... and no unit and no port are needed for it", gate["bare"]["driver"] == "lego" and "reason" not in gate["bare"], gate["bare"])
check("the gate drivers are `lego` alone", sensorreaders.GATE_DRIVERS == {"lego"}, sensorreaders.GATE_DRIVERS)
check("a page with a camera's driver still wants its unit's serial, as before", "no unit of 'd435'" in sensorreaders.readers("rover", {"x": {"kind": "depth_image", "sensor": "d435", "port": "usb7"}}, roots, units)["x"]["reason"])

check.done()
