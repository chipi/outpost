"""The robot's numbers the connector turns a navigator's command and a gate's tachos by (RFC-0038 section 3.4).

None is hard-coded: the speeds and the wheel geometry come from the robot's profile, merged for the variant the connector runs in (`sim` or `real`),
and nowhere else (rule 1 of AGENTS.md, RFC-0044), the same place Mission Control's LEGO adapter reads the speeds from (`mission_control/lego.py`).
Neither is a flag, a host's or a robot file's.
`joints` are the profile's `joints.names`: the joints the robot's state carries angles for, in the order of its `joints` list (state.py). `gyro` is
true when the profile declares a sensor of kind `gyro`: the heading is then the gate's gyro, not the tachos' difference (state.py).
`full_speed_mps` and `full_turn_rps` say what a full track command is: a forward speed of full_speed_mps is both tracks at 100, a
turn of full_turn_rps is the tracks 50 apart each way. The geometry is the effective one, the numbers that read the robot's own
tachos back as its motion (robots/nxt-shooterbot, ADR-0013): the profile's `localisation.odometry`; never guessed: a connector without them
cannot dead-reckon and refuses to start."""

import math
from dataclasses import dataclass
from pathlib import Path

from runfile.profile import FormatError, load_profile

FULL = 100          # a track at full power, in the gate's percent
PORTS = ("left", "right", "invert_left", "invert_right")      # what the command line may still name: the wiring, which is the connector's, not the robot's


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    full_speed_mps: float
    full_turn_rps: float
    sprocket_diameter_m: float
    track_width_m: float
    left: str = "C"
    right: str = "B"
    invert_left: bool = False
    invert_right: bool = False
    joints: tuple = ()
    gyro: bool = False
    turn_slip_m_per_rad: float = 0.0
    gyro_rest_deg_s: float | None = None
    gyro_cw_short: float = 0.0

    def __post_init__(self):
        for name in ("full_speed_mps", "full_turn_rps", "sprocket_diameter_m", "track_width_m"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
                raise SettingsError(f"{name} must be a number above 0, got {v!r}")
        v = self.turn_slip_m_per_rad
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise SettingsError(f"turn_slip_m_per_rad must be a number, got {v!r}")
        if v and not self.gyro:
            raise SettingsError("turn_slip_m_per_rad needs a gyro: without one the turn is the tachos' own, and the slip is what they do not see")
        v = self.gyro_rest_deg_s
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 or not self.gyro):
            raise SettingsError(f"gyro_rest_deg_s must be a number above 0, for a robot with a gyro, got {v!r}")
        v = self.gyro_cw_short
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.0 <= v < 0.5 or (v and not self.gyro):
            raise SettingsError(f"gyro_cw_short must be a share from 0 to 0.5, for a robot with a gyro, got {v!r}")


def _clamp(v: float) -> int:
    return int(round(max(-FULL, min(FULL, v))))


def to_tracks(s: Settings, vx: float, vyaw: float) -> tuple:
    """(left, right) track power in percent for a forward speed and a turn rate (counter-clockwise positive: the right track is
    the faster for a positive vyaw). Each share is clamped to a full command first, then each track to 100, as the adapter does."""
    fwd = max(-1.0, min(1.0, float(vx) / s.full_speed_mps)) * FULL
    turn = max(-1.0, min(1.0, float(vyaw) / s.full_turn_rps)) * FULL / 2
    return _clamp(fwd - turn), _clamp(fwd + turn)


def to_twist(s: Settings, left: float, right: float) -> tuple:
    """(vx, vyaw) the tracks' powers make: the inverse of to_tracks for what it does not saturate."""
    return (left + right) / 2 / FULL * s.full_speed_mps, (right - left) / FULL * s.full_turn_rps


def load(profile: Path | None, variant: str, **given) -> Settings:
    """Settings from the profile file as it is in `variant`: the locomotion block's cruise_mps and yaw_max_rad_s and localisation.odometry's
    sprocket_diameter_m and track_width_m. A speed or the wheel geometry is never named by a robot file, a flag or the caller: `given` (the command line)
    names the ports and their directions only (`PORTS`)."""
    named = sorted(set(given) - set(PORTS))
    if named:
        raise SettingsError(f"{', '.join(named)}: not the caller's to name; the speeds are the profile's locomotion.cruise_mps and yaw_max_rad_s, and the wheel "
                            f"geometry its localisation.odometry.sprocket_diameter_m and track_width_m (RFC-0044)")
    if profile is None:
        raise SettingsError("no profile: the speeds and the wheel geometry are the robot's profile's, merged for its variant")
    try:
        declared = load_profile(profile, variant).data
    except (FormatError, OSError, ValueError) as exc:
        raise SettingsError(f"{profile}: {exc}") from None
    locomotion = declared.get("locomotion", {})
    odometry = declared.get("localisation", {}).get("odometry", {})
    pick = lambda key: given.get(key)    # noqa: E731
    values = {
        "full_speed_mps": locomotion.get("cruise_mps"),
        "full_turn_rps": locomotion.get("yaw_max_rad_s"),
        "sprocket_diameter_m": odometry.get("sprocket_diameter_m"),
        "track_width_m": odometry.get("track_width_m"),
    }
    missing = [k for k, v in values.items() if v is None]
    if missing:
        where = {"full_speed_mps": "the profile's locomotion.cruise_mps", "full_turn_rps": "the profile's locomotion.yaw_max_rad_s",
                 "sprocket_diameter_m": "the profile's localisation.odometry.sprocket_diameter_m",
                 "track_width_m": "the profile's localisation.odometry.track_width_m"}
        raise SettingsError(f"no value for {', '.join(missing)}: name {', '.join(where[k] for k in missing)}")
    for key in ("left", "right", "invert_left", "invert_right"):
        value = pick(key)
        if value is not None:
            values[key] = value
    if odometry.get("turn_slip_m_per_rad") is not None:
        values["turn_slip_m_per_rad"] = odometry["turn_slip_m_per_rad"]
    if odometry.get("gyro_rest_deg_s") is not None:
        values["gyro_rest_deg_s"] = odometry["gyro_rest_deg_s"]
    if odometry.get("gyro_cw_short") is not None:
        values["gyro_cw_short"] = odometry["gyro_cw_short"]
    values["joints"] = tuple(declared.get("joints", {}).get("names", ()))
    values["gyro"] = any(isinstance(v, dict) and v.get("kind") == "gyro" for v in declared.get("sensors", {}).values())
    return Settings(**values)
