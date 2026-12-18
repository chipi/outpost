"""No robot value is read from a robot file or a constant of the code in the LEGO path (rule 1 of AGENTS.md, RFC-0044): the speeds and the
battery's span reach the connector and Mission Control's LEGO adapter through the profile only. A text and syntax check of
`outpost_connect` and `mission_control/lego.py`: no robot-file option or parameter, no speed read from an adapter block or named on the
command line, no module constant or literal for the battery's limits. Mission Control's own refusal of an adapter block that names one is
the one place those names may stand, and is tested in apps/mission-control/tests/test_nxt_registered.py.
Run: make test-libs, or `uv run python tests/test_profile_only.py` in libs/legoconnect."""

import ast
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CONNECT = sorted((REPO / "libs" / "legoconnect" / "src" / "outpost_connect").glob("*.py"))
LEGO = REPO / "apps" / "mission-control" / "src" / "mission_control" / "lego.py"
SPEEDS = ("full_speed_mps", "full_turn_rps")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def strings(tree):
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


for path in CONNECT:
    tree = ast.parse(path.read_text())
    names = {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)} | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    flags = [s for s in strings(tree) if s.startswith("--")]
    bad = sorted({s for s in flags if "robot-file" in s or "full-" in s} | {n for n in names if "robot_file" in n})
    check(f"{path.name}: no robot-file option or parameter, no speed flag", not bad, bad)
    reads = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
             and isinstance(n.func.value, ast.Name) and n.func.value.id in ("adapter", "given") and n.args
             and isinstance(n.args[0], ast.Constant) and n.args[0].value in SPEEDS]
    check(f"{path.name}: no speed read from an adapter block or the command line", not reads, reads)

tree = ast.parse(LEGO.read_text())
constants = [t.id for n in tree.body if isinstance(n, ast.Assign) for t in ast.walk(n.targets[0]) if isinstance(t, ast.Name) and "BATTERY" in t.id.upper()]
check("lego.py: no module constant for the battery's limits", not constants, constants)
literals = sorted({n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)
                   and n.value in (6000, 8400, 6000.0, 8400.0)})
check("lego.py: no literal of the old battery limits (6000, 8400)", not literals, literals)
reads = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
         and isinstance(n.func.value, ast.Name) and n.func.value.id == "options" and n.args and isinstance(n.args[0], ast.Constant)
         and n.args[0].value in (*SPEEDS, "battery_empty_mv", "battery_full_mv")]
check("lego.py: no speed or battery limit read from the adapter block (the block is only refused when it names one)", not reads, reads)
profile_reads = [n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
                 and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value in ("battery", "locomotion")]
check("lego.py: the battery and the speeds are read from the profile's blocks", sorted(set(profile_reads)) == ["battery", "locomotion"], profile_reads)

# RFC-0044 step 1, equal today (equality only; it catches a wrong value, not a bypass that agrees): with no speed given anywhere, `settings.load` has the
# speeds of the merged sim profile. It reads the profile's base raw, so a `variants.sim` locomotion number would not reach it (RFC-0044 section 2, P2);
# no profile has one, which is why the two are equal.
from outpost_connect import settings  # noqa: E402
from runfile.profile import load_profile  # noqa: E402

for robot in ("nxt-shooterbot", "ev3-base"):
    profile_path = REPO / "robots" / robot / "profile.json"
    merged = load_profile(profile_path, "sim")
    loaded = settings.load(profile_path, "sim")
    check(f"{robot}: settings.load with no speed flag has the merged sim profile's cruise_mps and yaw_max_rad_s",
          (loaded.full_speed_mps, loaded.full_turn_rps) == (merged.locomotion.cruise_mps, merged.locomotion.yaw_max_rad_s), (loaded.full_speed_mps, loaded.full_turn_rps))
    # RFC-0044 step 4a: the wheel geometry is the profile's `localisation.odometry`, named by nothing else
    check(f"{robot}: settings.load with no geometry given has the profile's localisation.odometry",
          (loaded.sprocket_diameter_m, loaded.track_width_m) == (merged.localisation.odometry.sprocket_diameter_m, merged.localisation.odometry.track_width_m),
          (loaded.sprocket_diameter_m, loaded.track_width_m))
    # perturbation: a copy of the profile with another width, another folder: the connector's settings follow the copy
    with tempfile.TemporaryDirectory() as tmp:
        raw = json.loads(profile_path.read_text())
        raw["localisation"].setdefault("odometry", {}).update(track_width_m=0.25, sprocket_diameter_m=0.045)
        copy = Path(tmp) / "profile.json"
        copy.write_text(json.dumps(raw))
        followed = settings.load(copy, "sim")
        check(f"{robot}: a copy of the profile with another track width and sprocket gives the connector those",
              (followed.sprocket_diameter_m, followed.track_width_m) == (0.045, 0.25), (followed.sprocket_diameter_m, followed.track_width_m))

print("PROFILE-ONLY", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
