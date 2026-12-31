"""What the process reads of the robot's profile (AGENTS.md rule 1): the wheels' and the gyro's faults the mapper is told with (`slam.line.Start`), and, for a view that does not say them itself, the sensor's sigma and where it stands.

The keys, in the environment's merged profile (`runfile.profile.load_profile(path, variant)`); each a number the schema already allows (`sensors.<id>.noise` and `.mount` are open tables of numbers):

    sensors.<odometry>.noise.along_per_m     required   how far the position is off for each metre driven (a share)
    sensors.<odometry>.noise.turn_per_rad    required   how far the heading is off for each radian turned
    sensors.<odometry>.noise.turn_per_m      optional   ... for each metre driven (0 when absent)
    sensors.<odometry>.noise.turn_per_s      optional   the gyro's drift in rad/s while it does not turn (0: the heading holds)
    sensors.<view>.noise.range_sd_m          only when a view carries no sigma_m itself
    sensors.<view>.mount.{x_m,y_m,z_m}       only when a view carries no origin itself
    rates.max_state_hz                       the rate the odometry is asked at (the profile's default, 10, when absent)

A value missing is refused by its dotted name, all of them in one message. Nothing here has a default: a mapper told too little trusts the wheels too much and bends the map.
"""

from dataclasses import dataclass
from pathlib import Path

from runfile import profile
from slam.line import Start


class ConfigError(Exception):
    """The profile cannot give this process what it needs; said once at start, with the keys."""


@dataclass(frozen=True)
class Config:
    start: Start
    state_hz: float                 # how often the odometry is asked for: the profile's `rates.max_state_hz`, the finest the robot allows
    sensor: str | None              # the view's sensor id in the profile, the name a view is given when it names none
    sigma_m: float | None           # the profile's, for a view without its own
    origin: tuple | None            # (x, y, z) the profile's mount, for a view without its own
    sigma_key: str | None
    origin_keys: tuple


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def from_profile(data: dict, odometry: str, sensor: str | None) -> Config:
    sensors = data.get("sensors") or {}
    missing = []
    noise = ((sensors.get(odometry) or {}).get("noise") or {}) if isinstance(sensors.get(odometry), dict) else {}
    base = f"sensors.{odometry}.noise"
    for key in ("along_per_m", "turn_per_rad"):
        if not _number(noise.get(key)) or noise[key] <= 0:
            missing.append(f"{base}.{key}")
    for key in ("turn_per_m", "turn_per_s"):
        if key in noise and (not _number(noise[key]) or noise[key] < 0):
            missing.append(f"{base}.{key} (a number, 0 or more)")
    if missing:
        raise ConfigError("the profile lacks " + ", ".join(missing))
    block = sensors.get(sensor) if sensor else None
    block = block if isinstance(block, dict) else {}
    sigma = (block.get("noise") or {}).get("range_sd_m")
    mount = block.get("mount") or {}
    origin = tuple(mount.get(k) for k in ("x_m", "y_m", "z_m"))
    ok_origin = all(_number(v) for v in origin)
    return Config(Start(float(noise["along_per_m"]), float(noise["turn_per_rad"]), float(noise.get("turn_per_m", 0.0)), float(noise.get("turn_per_s", 0.0))),
                  float(profile.check_rates(data.get("rates"))["max_state_hz"]), sensor, float(sigma) if _number(sigma) and sigma > 0 else None, tuple(float(v) for v in origin) if ok_origin else None,
                  f"sensors.{sensor}.noise.range_sd_m" if sensor else None, tuple(f"sensors.{sensor}.mount.{k}" for k in ("x_m", "y_m", "z_m")) if sensor else ())


def load(path, variant: str, odometry: str, sensor: str | None) -> Config:
    try:
        return from_profile(profile.load_profile(Path(path), variant).data, odometry, sensor)
    except (OSError, ValueError, KeyError) as exc:
        raise ConfigError(f"{path}: {exc}") from None
