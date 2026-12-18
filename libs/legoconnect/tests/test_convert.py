"""The connector's conversion, on numbers (RFC-0038 section 3.4): a navigator's {vx, vyaw} to the gate's {left, right} percent, the
settings it takes its numbers from. No socket, no gate.
Run: make test-libs, or `uv run python tests/test_convert.py` in libs/legoconnect."""

import json
import sys
import tempfile
from pathlib import Path

from outpost_connect import settings
from outpost_connect.settings import Settings, SettingsError, to_tracks, to_twist

failures = []
REPO = Path(__file__).resolve().parents[3]


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


S = Settings(full_speed_mps=0.3, full_turn_rps=1.5, sprocket_diameter_m=0.038, track_width_m=0.4)

check("forward at full speed is both tracks at 100", to_tracks(S, 0.3, 0.0) == (100, 100), to_tracks(S, 0.3, 0.0))
check("half speed is both at 50, reverse at -50", to_tracks(S, 0.15, 0.0) == (50, 50) and to_tracks(S, -0.15, 0.0) == (-50, -50))
check("nothing asked is nothing", to_tracks(S, 0.0, 0.0) == (0, 0))
# counter-clockwise positive (the odometry's and the navigator's yaw): a left turn runs the right track the faster
check("a positive vyaw turns left: the right track faster", to_tracks(S, 0.0, 0.75) == (-25, 25), to_tracks(S, 0.0, 0.75))
check("a negative vyaw turns right: the left track faster", to_tracks(S, 0.0, -0.75) == (25, -25), to_tracks(S, 0.0, -0.75))
check("a turn at full_turn_rps is the tracks 50 apart each way", to_tracks(S, 0.0, 1.5) == (-50, 50), to_tracks(S, 0.0, 1.5))
check("a turn on the spot is symmetric whatever its rate", all(l == -r for l, r in (to_tracks(S, 0.0, w) for w in (0.1, 0.4, 1.2, 1.5, 9.0))))

# saturation: a share is clamped to a full command, then each track to 100 (the adapter's rule)
check("a speed past full is full", to_tracks(S, 5.0, 0.0) == (100, 100))
check("a turn past full is the full turn", to_tracks(S, 0.0, 9.0) == (-50, 50) and to_tracks(S, 0.0, -9.0) == (50, -50))
check("full speed and full turn: the outer track stays at 100, the inner at 50", to_tracks(S, 0.3, 1.5) == (50, 100), to_tracks(S, 0.3, 1.5))
check("full speed and a full turn the other way", to_tracks(S, 0.3, -1.5) == (100, 50))
check("every output is a whole number in -100..100", all(isinstance(v, int) and -100 <= v <= 100
      for vx in (-9, -0.3, -0.07, 0, 0.11, 0.3, 9) for w in (-9, -1.5, -0.33, 0, 0.9, 1.5, 9) for v in to_tracks(S, vx, w)))

# the turn scale is a setting: the registered robot file's 1.85 rad/s (MuJoCo's) is a full turn there
mj = Settings(0.3, 1.85, 0.038, 0.16)
check("a turn of 1.85 rad/s is the full turn on the MuJoCo robot", to_tracks(mj, 0.0, 1.85) == (-50, 50))
check("1 rad/s asked is 27 percent each way with 1.85, 33 with 1.5", to_tracks(mj, 0.0, 1.0) == (-27, 27) and to_tracks(S, 0.0, 1.0) == (-33, 33),
      (to_tracks(mj, 0.0, 1.0), to_tracks(S, 0.0, 1.0)))
check("to_twist reads the tracks back as a twist", to_twist(S, 50, 50) == (0.15, 0.0) and to_twist(S, -25, 25) == (0.0, 0.75), to_twist(S, -25, 25))

# the settings: the speeds and the wheel geometry from the profile and nowhere else; the ports from the command line
profile = REPO / "robots" / "nxt-shooterbot" / "profile.json"
real = settings.load(profile, "real")
check("the speeds are the profile's cruise_mps 0.3 and yaw_max_rad_s 1.85, the geometry its localisation.odometry",
      real.full_turn_rps == 1.85 and real.full_speed_mps == 0.3
      and (real.sprocket_diameter_m, real.track_width_m) == (0.03819718634205488, 0.15986157215339955), real)
s = real
loaded = json.loads(profile.read_text())["locomotion"]
check("they are the profile's numbers, whatever they are", (s.full_speed_mps, s.full_turn_rps) == (loaded["cruise_mps"], loaded["yaw_max_rad_s"]))
check("the ports default to nxt-web's (C left, B right) and a given one wins", (s.left, s.right, s.invert_left) == ("C", "B", False)
      and settings.load(profile, "sim", left="A", invert_left=True).left == "A")
check("the joints are the profile's joints.names", s.joints == ("left", "right", "shooter"), s.joints)
for given in ({"full_turn_rps": 2.0}, {"full_speed_mps": 0.9}, {"sprocket_diameter_m": 0.05}, {"track_width_m": 0.2}):
    try:
        settings.load(profile, "sim", **given)
        check(f"{sorted(given)[0]} named by the caller is refused: the profile's stays", False)
    except SettingsError as exc:
        check(f"{sorted(given)[0]} named by the caller is refused: the profile's stays", sorted(given)[0] in str(exc), exc)
track3r = REPO / "robots" / "ev3-track3r" / "profile.json"         # declares no speed and no wheel geometry (ADR-0040 amendment 3)
for name, args in (("no profile", (None, "sim")), ("a profile that declares no speed and no geometry", (track3r, "real"))):
    try:
        settings.load(*args)
        check(f"{name}: refused, never guessed", False)
    except SettingsError as exc:
        check(f"{name}: refused, never guessed", name == "no profile" and "no profile" in str(exc) or "full_turn_rps" in str(exc)
              and "sprocket_diameter_m" in str(exc) and "track_width_m" in str(exc), exc)
ev3_profile = REPO / "robots" / "ev3-base" / "profile.json"
check("a profile that declares a gyro sensor turns the gyro path on; the NXT's, with none, leaves it off",
      settings.load(ev3_profile, "sim").gyro is True and settings.load(profile, "sim").gyro is False)
for bad in ({"full_speed_mps": 0.0}, {"full_turn_rps": -1.0}, {"track_width_m": float("nan")}, {"sprocket_diameter_m": True}):
    try:
        Settings(**{**S.__dict__, **bad})
        check(f"{bad} is refused", False)
    except SettingsError:
        check(f"{bad} is refused", True)

print("CONVERT", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
