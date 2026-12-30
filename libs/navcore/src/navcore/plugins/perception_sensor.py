"""The perception sensor of a robot's profile, as the navigator uses it (RFC-0053 c4, RFC-0058): the block's own numbers and the camera its pictures come from. The core asks this; the profile's keys
are read here and nowhere else in the navigator (RFC-0038 step 6d)."""


class PerceptionSensor:
    def __init__(self, own: dict, camera: dict, any_name: bool = False):
        self.lost_after_s = own["lost_after_s"]
        self.kinds = {k: {"aliases": v.get("aliases", [])} for k, v in own.get("vocabulary", {}).items()}      # names only: a perceived kind is no landmark and hints at no room (RFC-0053 Q32)
        self.any_name = any_name        # the robot also looks for a thing by a name the profile does not list: its recogniser says so (`any_name`), the one switch Mission Control reads too
        self.hfov_deg = float(camera["hfov_deg"])
        self.near_m = float(camera.get("range_min_m", 0.0))     # the nearest its depth can read: a thing seen closer than this has a direction and no place; not said, no direction is taken
        self.latency_ms = float(camera.get("latency_ms", 0.0))

    def kinds_for(self, names) -> dict:
        """`kinds`, and with `any_name` each name of a goal that is none of them, as a kind of its own (`Red ball` is `red_ball`, as the process says it)."""
        own = self.named(names) - set(self.kinds) if self.any_name else ()
        return {**self.kinds, **{n: {"aliases": []} for n in sorted(own)}}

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
