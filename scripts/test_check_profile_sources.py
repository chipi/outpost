"""Self-test of scripts/check_profile_sources.py (RFC-0044 step 1): what it reports and what it leaves alone, on fixture files in a temporary tree.
Run by `make lint`."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_profile_sources as c  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


KEYS = c.profile_keys({"locomotion": {"cruise_mps": 0.3, "measured": "assumed", "why": "x"},
                       "sensors": {"ultrasonic": {"fov_deg": 30, "kind": "range", "mount": {"x_m": 0.1}}},
                       "variants": {"sim": {"locomotion": {"yaw_max_rad_s": 1.85}}}})
check("a profile's keys are its numeric leaves, with where they are; texts are not values, a variant's path has no variants.sim",
      sorted(KEYS) == ["cruise_mps", "fov_deg", "x_m", "yaw_max_rad_s"] and KEYS["yaw_max_rad_s"] == ["locomotion.yaw_max_rad_s"], KEYS)

PARSER = '''import argparse
p = argparse.ArgumentParser()
p.add_argument("--cruise-mps", type=float)
p.add_argument("--odom-track-width-m", type=float)
p.add_argument("--port", type=int)
p.add_argument("positional")
'''
found = c.scan_parser(PARSER, KEYS)
check("a parser with an option named for a profile key is reported", [(n, o) for n, o, _ in found] == [(3, "--cruise-mps")] or (3, "--cruise-mps") in [(n, o) for n, o, _ in found], found)
check("a parser with --odom-track-width-m is reported: it is in the alias table, whatever the profile holds", (4, "--odom-track-width-m") in [(n, o) for n, o, _ in found], found)
check("an option that is no profile key is not", all(o not in ("--port", "positional") for _, o, _ in found), found)

check("a robot file with full_speed_mps is reported (denylist)", [k for _, k, _ in c.scan_json({"adapter": {"type": "lego", "full_speed_mps": 0.25}}, KEYS)] == ["full_speed_mps"])
check("a robot file with a profile's key is reported, with its path in the file", c.scan_json({"adapter": {"cruise_mps": 0.2}}, KEYS)[0][:2] == ("adapter.cruise_mps", "cruise_mps"))
check("a robot file with no profile key is not", c.scan_json({"id": "fake-1", "adapter": {"type": "fake", "call_timeout_s": 5.0}}, KEYS) == [])
check("a key in a list of objects is found, and a text that is only a key's name is not", [k for _, k, _ in c.scan_json({"envs": [{"fov_deg": 25}], "note": "cruise_mps"}, KEYS)] == ["fov_deg"])

check("a constant whose name holds a profile key's name is reported", [(n, k) for n, _, k in c.scan_constants("CRUISE_MPS = 0.3\nMIN_CRUISE_MPS = 0.1\n", KEYS)] == [(1, "cruise_mps"), (2, "cruise_mps")])
check("us_cone_deg = 30.0 is not (its name holds no key's name)", c.scan_constants("us_cone_deg = 30.0\n", KEYS) == [])
check("a clean module is not: no constants, a class field, a constant inside a function, a text", c.scan_constants(
    "import os\nclass W:\n    cruise_mps = 0.3\ndef f():\n    cruise_mps = 1\nNAME = 'cruise_mps'\nPORT = 8050\n", KEYS) == [])
check("a short key does not make every constant a hit (a name of fewer than 5 letters is no key here)", c.scan_constants("X_M_COUNT = 3\n", c.profile_keys({"a": {"x_m": 1}})) == [])

root = Path(tempfile.mkdtemp(prefix="check-profile-sources-"))
try:
    def put(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text if isinstance(text, str) else json.dumps(text))

    put("robots/bot/profile.json", {"locomotion": {"cruise_mps": 0.3}, "sensors": {"u": {"fov_deg": 30}}})
    put("apps/a/src/a/cli.py", PARSER)
    put("apps/a/tests/test_cli.py", PARSER)
    put("scripts/test_thing.py", PARSER)
    put("libs/l/src/l/clean.py", "import os\nPORT = 8050\n")
    put("libs/l/src/l/const.py", "FOV_DEG = 30\n")
    put("robots/bot/src/bot/cfg.py", "def x(:\n")
    put("apps/mission-control/robots.example/fake-1.json", {"id": "fake-1", "adapter": {"full_speed_mps": 0.25}})
    put("robots/bot/registration.json", {"registration": 1, "name": "bot"})
    put("robots/bot/calibration/sim.json", {"fov_deg": 30})
    out = c.report(root)
    check("the walk reports the source, the robot file and the calibration file, and leaves tests, test scripts and clean modules out",
          sorted(l.split()[1] for l in out if l[0] in "ABC" and l[1] == " ") == sorted([
              "apps/a/src/a/cli.py:3", "apps/a/src/a/cli.py:4", "apps/mission-control/robots.example/fake-1.json:adapter.full_speed_mps",
              "libs/l/src/l/const.py:1", "robots/bot/calibration/sim.json:fov_deg"]), out)
    check("the report is sorted and stable: a second run is the same lines", out == c.report(root))
    check("a path the walk names that is not there is said, not an error (nav2 here)", any(l.startswith("SKIP ") and "nav2" in l for l in out), out)
    check("a file that does not parse is said, not an error", any(l.startswith("UNREADABLE ") and "cfg.py" in l for l in out), out)
    check("it never writes and exits 0 on findings", c.main(["check_profile_sources.py", str(root)]) == 0)
finally:
    shutil.rmtree(root, True)

print("test_check_profile_sources " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
