"""outpost-connect reads its robot's profile in the robot's variant, and nothing else names a robot value (RFC-0044 step 4b): the speeds from `locomotion`, the
wheel geometry from `localisation.odometry`, each as the merged profile of `sim` or `real` has it. A copy of the profile whose `variants.sim` changes the cruise
speed gives the connector the copy's in `sim` and the base's in `real`; the variant is the installation's for the robot, else `sim` (the connector fronts a
simulator's gate unless the installation says the robot is real); the wheel-geometry flags are gone.
Run: make test-libs, or `uv run python tests/test_settings_profile.py` in libs/legoconnect."""

import json
import os
import sys
import tempfile
from pathlib import Path

from outpost_connect import cli, settings
from outpost_connect.settings import SettingsError
from runfile import installation
from runfile.profile import load_profile

REPO = Path(__file__).resolve().parents[3]
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def sim_cruise(folder: Path, robot: str, cruise: float) -> Path:
    """A copy of the robot's profile whose `variants.sim` runs it at another cruise speed (the block carries what the format asks of a variant's number)."""
    raw = json.loads((REPO / "robots" / robot / "profile.json").read_text())
    raw["variants"].setdefault("sim", {})["locomotion"] = {
        "cruise_mps": cruise, "provenance": {"cruise_mps": "assumed"},
        "measured": "a test's: the simulator's cruise speed set apart from the real robot's", "why": "RFC-0044 step 4b's perturbation: the connector must read the variant"}
    path = Path(folder) / f"{robot}.json"
    path.write_text(json.dumps(raw))
    return path


with tempfile.TemporaryDirectory() as tmp:
    for robot in ("nxt-shooterbot", "ev3-base"):
        base = load_profile(REPO / "robots" / robot / "profile.json", "real")
        copy = sim_cruise(tmp, robot, 0.21)
        in_sim, in_real = settings.load(copy, "sim"), settings.load(copy, "real")
        check(f"{robot}: a copy whose variants.sim has cruise_mps 0.21 gives the connector 0.21 in sim", in_sim.full_speed_mps == 0.21, in_sim.full_speed_mps)
        check(f"{robot}: and the base's in real", in_real.full_speed_mps == base.locomotion.cruise_mps, in_real.full_speed_mps)
        check(f"{robot}: the turn rate and the wheel geometry are the merged profile's in either variant",
              (in_sim.full_turn_rps, in_sim.sprocket_diameter_m, in_sim.track_width_m)
              == (in_real.full_turn_rps, in_real.sprocket_diameter_m, in_real.track_width_m)
              == (base.locomotion.yaw_max_rad_s, base.localisation.odometry.sprocket_diameter_m, base.localisation.odometry.track_width_m))
        try:
            settings.load(copy, "nowhere")
            check(f"{robot}: a variant the profile does not have is refused", False)
        except SettingsError as exc:
            check(f"{robot}: a variant the profile does not have is refused", "nowhere" in str(exc), exc)

    # the slip of a turn is a profile number like the others: none unless the variant names it, and a robot with no gyro cannot have it
    raw = json.loads((REPO / "robots" / "ev3-base" / "profile.json").read_text())
    raw["variants"].setdefault("sim", {})["localisation"] = {"odometry": {"turn_slip_m_per_rad": 0.014, "provenance": {"turn_slip_m_per_rad": "assumed"}, "measured": "a test's", "why": "a test's"}}
    slips = Path(tmp) / "slips.json"
    slips.write_text(json.dumps(raw))
    check("turn_slip_m_per_rad: the variant that names it has it, the other has none",
          (settings.load(slips, "sim").turn_slip_m_per_rad, settings.load(slips, "real").turn_slip_m_per_rad) == (0.014, 0.0))
    raw["sensors"].pop("gyro")
    slips.write_text(json.dumps(raw))
    try:
        settings.load(slips, "sim")
        check("and it is refused without a gyro", False)
    except SettingsError as exc:
        check("and it is refused without a gyro", "gyro" in str(exc), exc)

    # the geometry is the profile's alone: a caller that names it is refused, not obeyed (the flags that named it are gone)
    nxt = REPO / "robots" / "nxt-shooterbot" / "profile.json"
    for key in ("sprocket_diameter_m", "track_width_m"):
        try:
            settings.load(nxt, "sim", **{key: 0.5})
            check(f"settings.load names {key}: refused, the geometry is the profile's", False)
        except SettingsError as exc:
            check(f"settings.load names {key}: refused, the geometry is the profile's", key in str(exc) and "localisation.odometry" in str(exc), exc)

    # the variant the command line uses: the installation's for the robot, else sim
    installed = Path(tmp) / "installation.json"
    robots = {"nxt-shooterbot": {"registration": str(REPO / "robots" / "nxt-shooterbot" / "registration.json"), "variant": "real"}}
    installed.write_text(json.dumps({"installation": 1, "robots": robots}))
    copy = sim_cruise(tmp, "nxt-shooterbot", 0.21)
    was = os.environ.get(installation.ENV)
    try:
        os.environ.pop(installation.ENV, None)
        os.environ["HOME"] = tmp                      # no installation of this machine's
        check("the command line's variant with no installation naming one is sim", cli.settings_of("nxt-shooterbot", copy, {}).full_speed_mps == 0.21)
        os.environ[installation.ENV] = str(installed)
        check("and the installation's, real, when it names one", cli.settings_of("nxt-shooterbot", copy, {}).full_speed_mps == 0.3)
    finally:
        os.environ.pop(installation.ENV, None)
        if was is not None:
            os.environ[installation.ENV] = was

# the weak check, beside the perturbation above: a removed flag is a usage error
for flag in ("--odom-sprocket-diameter-m", "--odom-track-width-m"):
    try:
        cli.main(["--robot", "nxt-shooterbot", "--gate", "127.0.0.1:1", "--bind", "/nowhere/robot.sock", flag, "0.04"])
        check(f"{flag} is a usage error", False)
    except SystemExit as exc:
        check(f"{flag} is a usage error", exc.code == 2, exc.code)

print("SETTINGS PROFILE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
