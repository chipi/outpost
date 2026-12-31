"""The capability plugins any robot may name (RFC-0038 D8, step 7a): `diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `own_map@1` (a map it draws itself), `looking@none` and
the local controller `rules@1`. Step 9 built the first four for the NXT and the EV3 (as `lego_lab`); they are named for what they do, not for
a robot. Each answers a navcore.interfaces Protocol; a robot's numbers are its profile's. This package imports no robot, no runner and no
host library (scripts/check_boundaries.py).

    load(profile, own)       -> {"locomotion": DiffDrive(profile), "range_sensing": Range1d(profile), ...}

The profile's `plugins` block maps each interface to `name@version` (step 7). A name is looked for in `own`, the robot's package's registry
of the plugins that exist for that robot alone (the duck's gait, head, mapd binding), and then in `PLUGINS`, the core's. A name or a version
neither has is an error naming it. Plugins are Python classes only (RFC-0020 section 7, question 3).
"""

from runfile.profile import LIVE_LOCALISATION

from navcore.interfaces import RULES, LocalController, Localisation, Locomotion, Looking, RangeSensing

from .dead_reckoning import DeadReckoning
from .diffdrive import DiffDrive
from .looking import NoLooking
from .map_fix import MapFix
from .own_map import OwnMap
from .range1d import Range1d
from .rules import Rules

PLUGINS = {cls.ident: cls for cls in (DiffDrive, Range1d, DeadReckoning, MapFix, OwnMap, NoLooking, Rules)}
INTERFACES = {"locomotion": Locomotion, "range_sensing": RangeSensing, "localisation": Localisation, "looking": Looking,
              "local_controller": LocalController}


def resolve(interface: str, spec: str, own: dict | None = None):
    """The class a profile's `plugins.<interface>: spec` names: the robot's own first, then the core's."""
    cls = (own or {}).get(spec) or PLUGINS.get(spec)
    if cls is None:
        raise LookupError(f"plugins.{interface}: no plugin {spec!r} (the core has {sorted(PLUGINS)}; this robot's package has {sorted(own or {})})")
    return cls


def load(profile, own: dict | None = None, live: bool = False) -> dict:
    """One instance of each interface's plugin the profile names, built from the profile (no I/O: sockets are opened by the navigator when it
    binds them). A learned local controller is left to the robot's own `local_controller`: it needs the run's model file.
    `live`: the run draws its own map (RFC-0069), so the localisation is the profile's `plugins.localisation_live` in place of `plugins.localisation`; a profile with none runs its
    `plugins.localisation` (a robot that never knows its home names own_map@1 there). Without `live` the profile's `localisation_live` is not loaded: a run on a known map is as it was."""
    out = {}
    names = dict(profile.plugins.data)
    named = names.pop(LIVE_LOCALISATION, None)
    if live and named is not None:
        names["localisation"] = named
    for interface, spec in names.items():
        if interface == "local_controller" and spec.startswith("learned@"):
            continue
        plugin = resolve(interface, spec, own)(profile)
        if not isinstance(plugin, INTERFACES[interface]):
            raise TypeError(f"plugins.{interface}: {spec} is not a {INTERFACES[interface].__name__}")
        out[interface] = plugin
    return out


def local_controller(profile, setting: dict | None = None, tick_s: float = 0.1):
    """The run's local controller for a robot with only the core's: the profile's (`rules@1` when it names none). `setting` ({"models": DIR},
    where a learned model is found) is a robot's own kit's to read (the duck's); a learned controller is refused here."""
    spec = profile.plugins.data.get("local_controller", RULES)
    if spec.startswith("learned@"):
        raise LookupError(f"plugins.local_controller: the profile names {spec}, a model file this robot's kit must be given")
    plugin = resolve("local_controller", spec)(profile)
    if not isinstance(plugin, LocalController):
        raise TypeError(f"plugins.local_controller: {spec} is not a LocalController")
    return plugin
