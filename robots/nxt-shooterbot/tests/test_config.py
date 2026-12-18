"""The setup file and its odometry settings (ADR-0013). Run: make test-gate (or python robots/nxt-shooterbot/tests/test_config.py)."""

import json
import sys
import tempfile
from pathlib import Path

from outpost_brick import config as cfgmod
from outpost_brick.config import Config

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def raises(fn, *a):
    try:
        fn(*a)
    except ValueError as e:
        return str(e)
    return None


ODOM = ("odom_sprocket_diameter_m", "odom_track_width_m")
c = Config()
check("the config holds no wheel geometry: it is the profile's localisation.odometry (RFC-0044 step 4a)",
      not any(hasattr(c, k) or k in c.to_dict() for k in ODOM))
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "config.json"
    cfgmod.save(Config(), path)
    check("a config round-trips with no geometry key written", cfgmod.load(path) == Config() and not any(k in json.loads(path.read_text()) for k in ODOM))
    for k in ODOM:
        path.write_text(json.dumps({**Config().to_dict(), k: 0.05}))
        err = raises(cfgmod.load, path)
        check(f"a config.json that sets {k} is refused, naming the profile's key", err is not None and k in err and "localisation.odometry" in err, err)
        check(f"{k} sent to the config by the page is refused the same way", raises(Config.from_dict, {k: 0.05}) is not None)
    path.write_text(json.dumps({**Config().to_dict(), **{k: None for k in ODOM}}))
    check("a config.json written before, with the two keys null (the old default), still loads: nothing is set", cfgmod.load(path) == Config())
    check("and the page's emptied field (an empty string) is the same", Config.from_dict({k: "" for k in ODOM}) == Config())
    old = {k: v for k, v in Config().to_dict().items() if not k.startswith("odom_")}
    path.write_text(json.dumps(old))
    check("a config.json from before the settings existed loads", cfgmod.load(path) == Config())

print("test_config", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
