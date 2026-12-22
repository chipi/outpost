"""A robot with no drive (the bench rig, RFC-0042's amendment of 2026-12-22): a profile with no `locomotion` block and no locomotion plugin is valid, and a sensors block still needs its
range_sensing plugin. A locomotion block still needs its plugin. Run: cd libs/runfile && uv run python tests/test_profile_no_drive.py"""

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
rig["plugins"] = {"range_sensing": "range1d@1"}
rig["sensors"] = {"range": {"kind": "range", "range_m": 2.5, "fov_deg": 30, "mount": {"x_m": 0.02, "y_m": 0.0}}}
rig["variants"] = {"sim": {}, "real": {}}
rig["subsystems"] = []
check("a profile with no locomotion block and no locomotion plugin is valid", refused(rig) is None, refused(rig))
path = Path(tempfile.mkdtemp(prefix="nodrive-")) / "profile.json"
path.write_text(json.dumps(rig))
p = profile.load_profile(path, "sim")
check("it loads, and has no locomotion", p.get("locomotion") is None and p.get("sensors.range.mount.x_m") == 0.02)
bad = copy.deepcopy(rig)
del bad["plugins"]["range_sensing"]
why = refused(bad)
check("a sensors block still needs its plugin", why is not None and "range_sensing" in why, why)
bad = copy.deepcopy(rig)
bad["locomotion"] = {"cruise_mps": 0.3}
why = refused(bad)
check("a locomotion block still needs its plugin", why is not None and "locomotion" in why, why)
check("a profile with locomotion is as it was", refused(small_profile()) is None)
check.done()
