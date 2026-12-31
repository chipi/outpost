"""What the process reads of a profile (config.py): the wheels' and the gyro's faults the mapper is told with, from the odometry sensor's noise, and a view's sigma and origin from the view sensor's. A key that is missing is
refused by its dotted name, all of them at once; nothing has a default. The profiles are written in a temp folder: no real robot's profile is read.
Run: cd apps/mapping && uv run --frozen python tests/test_config.py"""

import shutil

from outpost_mapping import config
from rig import Checks, scratch, write_profile

check = Checks("MAPPING CONFIG")
tmp = scratch("mc-")


def refused(**kw):
    try:
        config.load(write_profile(tmp / "p.json", **kw), "sim", "odometry", "lidar")
    except config.ConfigError as exc:
        return str(exc)
    return None


c = config.load(write_profile(tmp / "ok.json"), "sim", "odometry", "lidar")
check("the odometry sensor's noise is what the mapper is told: along and turn, the others 0", (c.start.along_per_m, c.start.turn_per_rad, c.start.turn_per_m, c.start.turn_per_s) == (0.02, 0.03, 0.0, 0.0), c.start)
c = config.load(write_profile(tmp / "all.json", odometry={"along_per_m": 0.02, "turn_per_rad": 0.03, "turn_per_m": 0.004, "turn_per_s": 0.001}), "sim", "odometry", "lidar")
check("turn_per_m and turn_per_s are read when the profile has them", (c.start.turn_per_m, c.start.turn_per_s) == (0.004, 0.001), c.start)
check("the view sensor's sigma and mount stand in for a view's own", (c.sigma_m, c.origin) == (0.011, (0.05, 0.0, 0.2)), (c.sigma_m, c.origin))

got = refused(odometry={"turn_per_s": 0.001})
check("a profile with neither key is refused naming both, in the profile's own dotted names",
      got is not None and "sensors.odometry.noise.along_per_m" in got and "sensors.odometry.noise.turn_per_rad" in got, got)
got = refused(odometry={"along_per_m": 0.02})
check("one missing is the only one named", got is not None and "turn_per_rad" in got and "along_per_m" not in got, got)
got = refused(odometry={"along_per_m": 0.0, "turn_per_rad": 0.03})
check("a zero along_per_m is refused: a mapper told nothing trusts the wheels fully", got is not None and "along_per_m" in got, got)
got = refused(odometry={"along_per_m": 0.02, "turn_per_rad": 0.03, "turn_per_s": -1.0})
check("a negative turn_per_s is refused", got is not None and "turn_per_s" in got, got)
try:
    config.load(tmp / "ok.json", "sim", "wheels", "lidar")
    named = None
except config.ConfigError as exc:
    named = str(exc)
check("an odometry sensor the profile does not have is named by its id", named is not None and "sensors.wheels.noise.along_per_m" in named, named)

bare = config.load(write_profile(tmp / "bare.json", sensor=False), "sim", "odometry", "lidar")
check("a profile without the view sensor loads: the views must then carry their own sigma and origin", (bare.sigma_m, bare.origin) == (None, None), bare)
nosig = config.load(write_profile(tmp / "nosig.json", view_noise={"rate_hz": 10.0}), "sim", "odometry", "lidar")
check("... and a sensor without range_sd_m has an origin and no sigma", (nosig.sigma_m, nosig.origin) == (None, (0.05, 0.0, 0.2)), nosig)
try:
    config.load(tmp / "missing.json", "sim", "odometry", None)
    gone = None
except config.ConfigError as exc:
    gone = str(exc)
check("a profile file that is not there is a ConfigError that says the path", gone is not None and "missing.json" in gone, gone)

check("the odometry is asked at the profile's finest rate: its default 10 a second", config.load(tmp / "ok.json", "sim", "odometry", "lidar").state_hz == 10.0)
check("... or the rate the profile gives", config.load(write_profile(tmp / "r.json", rates={"state_hz": 4.0, "max_state_hz": 8.0}), "sim", "odometry", "lidar").state_hz == 8.0)

shutil.rmtree(tmp, ignore_errors=True)
check.done()
