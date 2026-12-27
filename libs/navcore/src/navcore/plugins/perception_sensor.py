"""The perception sensor of a robot's profile, as the navigator uses it (RFC-0053 c4, RFC-0058): the block's own numbers and the camera its pictures come from. The core asks this; the profile's keys
are read here and nowhere else in the navigator (RFC-0038 step 6d)."""


class PerceptionSensor:
    def __init__(self, own: dict, camera: dict):
        self.lost_after_s = own["lost_after_s"]
        self.kinds = {k: {"aliases": v.get("aliases", [])} for k, v in own.get("vocabulary", {}).items()}      # names only: a perceived kind is no landmark and hints at no room (RFC-0053 Q32)
        self.hfov_deg = float(camera["hfov_deg"])
        self.latency_ms = float(camera.get("latency_ms", 0.0))


def declared(profile) -> bool:
    """Whether the profile has a sensor of the kind `perception`."""
    return _first(profile, lambda i, e: (e.get("kind", i) if isinstance(e, dict) else i) == "perception") is not None


def of(profile) -> PerceptionSensor | None:
    """The profile's perception sensor, None when it has none or no camera to picture with."""
    own = _first(profile, lambda i, e: isinstance(e, dict) and e.get("kind", i) == "perception")
    camera = _first(profile, lambda i, e: isinstance(e, dict) and e.get("kind", i) == "depth_image" and e.get("source") == "image")
    return PerceptionSensor(own, camera) if own is not None and camera is not None else None


def _first(profile, wanted):
    return next((e for i, e in (profile.get("sensors") or {}).items() if wanted(i, e)), None)
