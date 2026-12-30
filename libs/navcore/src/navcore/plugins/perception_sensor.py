"""The perception sensor of a robot's profile, as the navigator uses it (RFC-0053 c4, RFC-0058): the block's own numbers and the camera its pictures come from. The core asks this; the profile's keys
are read here and nowhere else in the navigator (RFC-0038 step 6d)."""

import dataclasses
import math


@dataclasses.dataclass(frozen=True)
class Decide:
    """How far from a named thing's centre the robot's centre stands to decide what it is: `at_m` is tried first, any distance from `near_m` to `far_m` will do. In that band the camera has a depth of
    the thing's near face and the whole thing is in the picture."""

    at_m: float
    near_m: float
    far_m: float
    radius_m: float


def deciding(own: dict, camera: dict) -> Decide | None:
    """The profile's `decide_m` and the band round it, from the camera's numbers and the `unlisted` size; None without either. ValueError when `decide_m` is outside the band."""
    if "decide_m" not in own or "unlisted" not in own:
        return None
    size, mount = own["unlisted"], camera.get("mount") or {}
    pitch, z = mount.get("pitch_deg", 0.0) + own.get("standing_pitch_deg", 0.0), mount.get("z_m", 0.0) + own.get("standing_z_m", 0.0)
    half = math.degrees(math.atan(math.tan(math.radians(camera["hfov_deg"] / 2)) * camera["height_px"] / camera["width_px"]))
    near = camera["range_min_m"]        # from the camera to the near face
    for rise, room in ((size["z1"] - z, half - pitch), (z - size["z0"], half + pitch)):
        if rise > 0:
            near = max(near, rise / math.tan(math.radians(room))) if room > 0 else math.inf
    ahead = mount.get("x_m", 0.0) + size["radius_m"]
    band = Decide(float(own["decide_m"]), near + ahead, camera["range_m"] + ahead, size["radius_m"])
    if not band.near_m < band.at_m < band.far_m:
        raise ValueError(f"sensors.perception.decide_m {band.at_m} is not between {band.near_m:.2f} and {band.far_m:.2f} m: nearer the camera has no depth of the thing or does not have it whole, farther it has no depth")
    return band


class PerceptionSensor:
    def __init__(self, own: dict, camera: dict, any_name: bool = False):
        self.lost_after_s = own["lost_after_s"]
        self.kinds = {k: {"aliases": v.get("aliases", [])} for k, v in own.get("vocabulary", {}).items()}      # names only: a perceived kind is no landmark and hints at no room (RFC-0053 Q32)
        self.any_name = any_name        # the robot also looks for a thing by a name the profile does not list: its recogniser says so (`any_name`), the one switch Mission Control reads too
        self.hfov_deg = float(camera["hfov_deg"])
        self.latency_ms = float(camera.get("latency_ms", 0.0))
        self.decide = deciding(own, camera)

    def kinds_for(self, names) -> dict:
        """`kinds`, and with `any_name` each name of a goal that is none of them, as a kind of its own (`Red ball` is `red_ball`, as the process says it)."""
        own = self.named(names) - set(self.kinds) if self.any_name else ()
        return {**self.kinds, **{n: {"aliases": [], "named": True} for n in sorted(own)}}

    def named(self, names) -> set:
        """The kinds a goal's names mean: an alias is its kind, any other name is itself."""
        kind_of = {"_".join(a.lower().split()): k for k, v in self.kinds.items() for a in (k, *v["aliases"])}
        return {kind_of.get(n, n) for n in ("_".join(str(n).lower().split()) for n in names)}


def declared(profile) -> bool:
    """Whether the profile has a sensor of the kind `perception`."""
    return _first(profile, lambda i, e: (e.get("kind", i) if isinstance(e, dict) else i) == "perception") is not None


def of(profile) -> PerceptionSensor | None:
    """The profile's perception sensor, None when it has none or no camera to picture with."""
    own = _first(profile, lambda i, e: isinstance(e, dict) and e.get("kind", i) == "perception")
    camera = _first(profile, lambda i, e: isinstance(e, dict) and e.get("kind", i) == "depth_image" and e.get("source") == "image")
    named = any(r.get("interface") == "perception" and r.get("any_name") is True for r in (profile.get("capabilities") or {}).get("recognisers") or [])
    return PerceptionSensor(own, camera, named) if own is not None and camera is not None else None


def _first(profile, wanted):
    return next((e for i, e in (profile.get("sensors") or {}).items() if wanted(i, e)), None)
