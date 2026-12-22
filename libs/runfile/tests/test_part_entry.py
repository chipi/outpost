"""`runfile.sensors.part_entry`: the run record's `parts` entry for one recording, from its `outpost.recording` metadata. It lives in sensors
(not truthcopy) because the reader may not import truthcopy (scripts/check_boundaries.py); truthcopy's merge calls it, behaviour unchanged.
Run: cd libs/runfile && uv run python tests/test_part_entry.py"""

import json
from pathlib import Path

from helpers import Checks
from runfile import sensors

check = Checks("PART ENTRY")
P = Path("/data/oak-1-run.mcap")
META = {"kind": "record", "sensor": "oak-1", "reader.version": "0.3", "host.os": "linux", "unit.maker": "Luxonis", "unit.serial": "X1",
        "link.usb_speed": "SUPER", "calibration.sha256": "c" * 64, "decimate_hz": "5", "streams": json.dumps(["color", "depth"])}


def refused(meta, names=None, fragment=""):
    try:
        sensors.part_entry(P, {"outpost.recording": meta} if meta is not None else {}, names if names is not None else set())
    except ValueError as e:
        return fragment in str(e)
    return False


check("part_entry is public", callable(getattr(sensors, "part_entry", None)))
e = sensors.part_entry(P, {"outpost.recording": META}, set())
check("the entry's shape", e == {"program": "outpost-sensor", "version": "0.3", "host": "linux", "sensor": "oak-1", "recording": "oak-1-run.mcap",
                                 "device": {"maker": "Luxonis", "serial": "X1"}, "link": "SUPER", "calibration_sha256": "c" * 64, "rate_hz": 5.0,
                                 "streams": ["color", "depth"]}, e)
check("full rate is no rate_hz", "rate_hz" not in sensors.part_entry(P, {"outpost.recording": {**META, "decimate_hz": "full"}}, set()))
check("no metadata is refused", refused(None, fragment="no outpost.recording metadata"))
check("not a recording is refused", refused({**META, "kind": "run"}, fragment="not a recording"))
check("a sensor merged twice is refused", refused(META, {"oak-1"}, "merged twice"))
check("no reader version is refused", refused({k: v for k, v in META.items() if k != "reader.version"}, fragment="no usable sensor name"))
check.done()
