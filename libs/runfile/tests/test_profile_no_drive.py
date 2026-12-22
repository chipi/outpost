"""A robot with no drive (the bench rig, RFC-0042's amendment of 2026-12-22) is declared, not inferred: `body.drive` is "none". Then `locomotion` (block and plugin) is not required, and is
refused if given; a sensors block still needs its range_sensing plugin. Any other robot still needs its `locomotion` block and plugin, whether or not it names a drive: a profile that merely
lacks them is refused as it always was. Run: cd libs/runfile && uv run python tests/test_profile_no_drive.py"""

import copy
import json
import tempfile
from pathlib import Path

from helpers import Checks, small_profile
from runfile import profile

check = Checks("PROFILE NO DRIVE")


def refused(raw):
    try:
        profile.validate_profile(raw)
    except profile.FormatError as e:
        return str(e)
    return None


rig = small_profile()
del rig["locomotion"], rig["joints"]
rig["body"] = {"drive": "none"}
rig["plugins"] = {"range_sensing": "range1d@1"}
rig["sensors"] = {"range": {"kind": "range", "range_m": 2.5, "fov_deg": 30, "mount": {"x_m": 0.02, "y_m": 0.0}}}
rig["variants"] = {"sim": {}, "real": {}}
rig["subsystems"] = []
check("`none` is a drive a profile may name", "none" in profile.DRIVES and profile.NO_DRIVE == "none")
check("a profile that declares body.drive none, with no locomotion block and no locomotion plugin, is valid", refused(rig) is None, refused(rig))
path = Path(tempfile.mkdtemp(prefix="nodrive-")) / "profile.json"
path.write_text(json.dumps(rig))
p = profile.load_profile(path, "sim")
check("it loads, with no locomotion", p.get("locomotion") is None and p.get("body.drive") == "none" and p.get("sensors.range.mount.x_m") == 0.02)
bad = copy.deepcopy(rig)
del bad["body"]
why = refused(bad)
check("the same profile without the declaration is refused: locomotion is required, as it was", why is not None and "locomotion is required" in why, why)
for drive in ("wheels", "tracks"):
    bad = copy.deepcopy(rig)
    bad["body"] = {"drive": drive}
    why = refused(bad)
    check(f"a profile that says {drive} and has no locomotion is refused", why is not None and "locomotion is required" in why, why)
bad = copy.deepcopy(rig)
bad["locomotion"] = {"cruise_mps": 0.3}
bad["plugins"]["locomotion"] = "diffdrive@1"
why = refused(bad)
check("a robot that declares no drive and a locomotion block is refused, naming both", why is not None and "locomotion" in why and "none" in why, why)
bad = copy.deepcopy(rig)
bad["plugins"]["locomotion"] = "diffdrive@1"
why = refused(bad)
check("and a locomotion plugin with no drive is refused", why is not None and "locomotion" in why, why)
bad = copy.deepcopy(rig)
del bad["plugins"]["range_sensing"]
why = refused(bad)
check("a sensors block still needs its plugin", why is not None and "range_sensing" in why, why)
bad = small_profile()
bad["plugins"] = {}
why = refused(bad)
check("a driving profile whose locomotion has no plugin is refused", why is not None and "locomotion" in why, why)
check("a profile with locomotion is as it was", refused(small_profile()) is None)
check.done()
