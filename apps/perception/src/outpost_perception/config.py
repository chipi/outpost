"""What the process reads of the robot's profile (RFC-0053 3.9.1, AGENTS.md rule 1): the simulator variant's `perception` sensor (the rate, the budget, the vocabulary) and the depth camera the
frames come from (the `depth_image` sensor whose `source` is `image`, RFC-0053 4.4: its mount, which the conversion places a pixel by, its field and range). Nothing else of the robot, and
nothing of the scene."""

from dataclasses import dataclass, field
from pathlib import Path

from runfile import profile

SEGMENTS = ("vision.point", "vision.detect")
MOUNT_KEYS = ("x_m", "y_m", "z_m", "roll_deg", "pitch_deg", "yaw_deg")

COLOUR_KEYS = ("window_px", "saturation_min", "value_min", "share_min")


class ConfigError(Exception):
    """The profile cannot give this process what it needs; said once at start, with the key."""


@dataclass(frozen=True)
class Config:
    segment: str
    period_s: float
    max_answer_age_s: float
    lost_after_s: float
    unscored_confidence: float
    assoc_m: float
    vocabulary: dict            # kind -> {radius_m, z0, z1, aliases?, radius_min_m?, radius_max_m?, hue_deg?}
    camera: str                 # the depth camera's sensor id
    mount: dict                 # x_m, y_m, z_m, roll_deg, pitch_deg, yaw_deg (a key the profile omits is 0), the pitch and height with the perception block's standing values added
    width_px: int
    height_px: int
    hfov_deg: float
    range_m: float
    range_min_m: float
    moving_period_s: float      # start to start while the navigator says the robot is driving; the profile's period_s when it names none
    answer_delay_s: float | None = None      # how long an answer takes in a stepped run (RFC-0062), where the clock stands while the model works; None: such a run is refused
    colour: dict | None = None               # window_px, saturation_min, value_min, share_min of the colour check (colour.py); None when no kind of the vocabulary names a hue

    unlisted: dict | None = None             # radius_m, z0, z1 of a thing a goal names and the vocabulary does not; None: no goal may name one
    lookalikes: list = field(default_factory=list)      # other names put in the question when a goal names a thing of its own: a model offered one name gives it to whatever is nearest

    @property
    def labels(self) -> list:
        """What the model is asked for: the vocabulary's kinds as words (`red_cube` is `red cube`), in the profile's order."""
        return [k.replace("_", " ") for k in self.vocabulary]


def from_profile(data: dict) -> Config:
    """The configuration of a merged simulator profile (`profile.load_profile(path, "sim").data`)."""
    sensors = data.get("sensors") or {}
    perceiving = [i for i, e in sensors.items() if isinstance(e, dict) and e.get("kind", i) == "perception"]
    if len(perceiving) != 1:
        raise ConfigError(f"the profile's sim variant names {len(perceiving)} perception sensors, and the process reads exactly one")
    per = sensors[perceiving[0]]
    cameras = [i for i, e in sensors.items() if isinstance(e, dict) and e.get("kind", i) == "depth_image" and e.get("source") == "image"]
    if len(cameras) != 1:
        raise ConfigError(f"the profile's sim variant names {len(cameras)} depth_image sensors with source `image` (RFC-0053 4.4), and the process reads exactly one")
    cam = sensors[cameras[0]]
    for key in ("width_px", "height_px", "hfov_deg", "range_m", "range_min_m"):
        if key not in cam:
            raise ConfigError(f"sensors.{cameras[0]}.{key}: the camera's {key} is not in the profile")
    if per["segment"] not in SEGMENTS:
        raise ConfigError(f"sensors.{perceiving[0]}.segment is {per['segment']!r}, not one of {list(SEGMENTS)}")
    if not 0 < per["unscored_confidence"] <= 1:
        raise ConfigError(f"sensors.{perceiving[0]}.unscored_confidence {per['unscored_confidence']!r} is outside 0 to 1")
    if per.get("moving_period_s", per["period_s"]) < per["period_s"]:
        raise ConfigError(f"sensors.{perceiving[0]}.moving_period_s {per['moving_period_s']!r} is under period_s {per['period_s']!r}: driving asks less often, never more")
    colour = {k: per[f"colour_{k}"] for k in COLOUR_KEYS if f"colour_{k}" in per}
    hued = any("hue_deg" in row for row in per["vocabulary"].values())
    if bool(colour) != hued or (hued and len(colour) != len(COLOUR_KEYS)):
        raise ConfigError(f"sensors.{perceiving[0]}: the colour check needs a `hue_deg` in the vocabulary and all of {[f'colour_{k}' for k in COLOUR_KEYS]}, or none of them")
    if hued and max(colour["saturation_min"], colour["value_min"], colour["share_min"]) > 1:
        raise ConfigError(f"sensors.{perceiving[0]}: colour_saturation_min, colour_value_min and colour_share_min are parts of 1, not {colour}")
    mount = {k: float((cam.get("mount") or {}).get(k, 0.0)) for k in MOUNT_KEYS}
    mount["pitch_deg"] += float(per.get("standing_pitch_deg", 0.0))      # where the camera is when the body stands: the kit's weight tips it, and the mount says where it was built
    mount["z_m"] += float(per.get("standing_z_m", 0.0))
    return Config(per["segment"], float(per["period_s"]), float(per["max_answer_age_s"]), float(per["lost_after_s"]), float(per["unscored_confidence"]),
                  float(per["assoc_m"]), {k: dict(v) for k, v in per["vocabulary"].items()}, cameras[0], mount,
                  int(cam["width_px"]), int(cam["height_px"]), float(cam["hfov_deg"]), float(cam["range_m"]), float(cam["range_min_m"]),
                  float(per.get("moving_period_s", per["period_s"])), float(per["answer_delay_s"]) if "answer_delay_s" in per else None, colour or None, dict(per["unlisted"]) if "unlisted" in per else None, list(per.get("lookalikes", ())))


def load(path) -> Config:
    """The profile file's simulator variant: a remote model is the simulator's (ADR-0028 decision 6), so the real variant is never read here."""
    try:
        return from_profile(profile.load_profile(Path(path), "sim").data)
    except (OSError, ValueError, KeyError) as exc:
        raise ConfigError(f"{path}: {exc}") from None
