"""Starting the core's navigator on a map the robot draws itself (RFC-0069 step 4, part A): `--map SOCK` of `navcore.generic` and `navcore.generic_payload`, handed on as the navigator's `map` link; the profile's
`plugins.localisation_live` is the localisation then, and `plugins.localisation` is the one used without it, as before; a profile with no such key runs its own localisation. The payload takes the goal kind `explore` only when its
localisation draws a map. A profile of no real robot, written into a temp folder (the repository's EV3 base with the second localisation added): no robot's profile is changed.
Run: cd libs/navcore && uv run --frozen python tests/test_own_map_start.py"""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import threading
import types
from pathlib import Path

from navcore import generic, generic_payload, plugins
from navcore import payload as core_payload
from navcore.plugins.dead_reckoning import DeadReckoning
from navcore.plugins.own_map import OwnMap
from runfile import profile as profiles

from support import ROBOTS, check, finish

tmp = Path(tempfile.mkdtemp(prefix="ownmapstart-"))
raw = json.loads(ROBOTS["ev3"].read_text())
both = json.loads(json.dumps(raw))
both["plugins"]["localisation_live"] = "own_map@1"
only_live = json.loads(json.dumps(raw))
only_live["plugins"]["localisation"] = "own_map@1"
files = {}
for name, data in (("plain", raw), ("both", both), ("only_live", only_live)):
    files[name] = tmp / f"{name}.json"
    files[name].write_text(json.dumps(data))
sim = {n: profiles.load_profile(f, "sim") for n, f in files.items()}

# ---- the profile and the loader ---------------------------------------------------------------------------------------------------
check("a profile may name both localisations: it validates", sim["both"].plugins.data["localisation_live"] == "own_map@1" and sim["both"].plugins.data["localisation"] == "dead_reckoning@1")
bad = json.loads(json.dumps(raw))
bad["plugins"] = {k: v for k, v in bad["plugins"].items() if k != "localisation"}
bad["plugins"]["localisation_live"] = "own_map@1"
bad.pop("localisation", None)
try:
    profiles.validate_profile(bad)
    named = None
except profiles.FormatError as exc:
    named = str(exc)
check("the second localisation without the first is refused, naming the key", named is not None and "localisation_live" in named, named)
for live in (False, True):
    got = plugins.load(sim["plain"], live=live)
    check(f"a profile with one localisation: load(live={live}) is the same set, its own localisation", type(got["localisation"]) is DeadReckoning and set(got) == set(plugins.load(sim["plain"])), sorted(got))
check("a profile with both, not live: the known-map localisation, and the set has no `localisation_live` among its interfaces",
      type(plugins.load(sim["both"])["localisation"]) is DeadReckoning and "localisation_live" not in plugins.load(sim["both"]))
check("... live: the second one, in place of the first", type(plugins.load(sim["both"], live=True)["localisation"]) is OwnMap and "localisation_live" not in plugins.load(sim["both"], live=True))
check("a profile whose own localisation is own_map@1 runs it, live or not", all(type(plugins.load(sim["only_live"], live=v)["localisation"]) is OwnMap for v in (False, True)))
standing = json.loads(json.dumps(both))
standing.setdefault("localisation", {})["rest"] = {"stand_every_s": 45.0, "stand_for_s": 3.0}
standing["localisation"].setdefault("provenance", {}).update({"rest.stand_every_s": "chosen", "rest.stand_for_s": "chosen"})
(tmp / "standing.json").write_text(json.dumps(standing))
check("the profile may say how often and how long it stands so that its gyro learns, and own_map@1 reads it", plugins.load(profiles.load_profile(tmp / "standing.json", "sim"), live=True)["localisation"].rest == (45.0, 3.0)
      and plugins.load(sim["both"], live=True)["localisation"].rest is None)
check("the core's kit loads the live localisation only when asked", type(generic.kit(sim["both"]).load_plugins(sim["both"])["localisation"]) is DeadReckoning
      and type(generic.kit(sim["both"], True).load_plugins(sim["both"])["localisation"]) is OwnMap)
check("the kit's joints are the profile's whether live or not", generic.kit(sim["both"], True).joints == generic.kit(sim["both"]).joints)

# ---- the server -----------------------------------------------------------------------------------------------------------------
links = {"robot": tmp / "r.sock", "depth": tmp / "d.sock"}
plain = generic.NavServer(links, tmp / "data", tmp / "out", profile=files["both"], variant="sim")
live = generic.NavServer({**links, "map": tmp / "m.sock"}, tmp / "data", tmp / "out", profile=files["both"], variant="sim")
check("a server given a map socket draws its own map, and one without does not", live.live is True and plain.live is False)
check("the navigator it starts gets the live kit with the map socket and the other the known-map one",
      generic.kit(live.profile(), live.live).load_plugins(live.profile())["localisation"].ident == "own_map@1"
      and generic.kit(plain.profile(), plain.live).load_plugins(plain.profile())["localisation"].ident == "dead_reckoning@1")
check("its range sensing is the same plugin either way", type(live.range_sensing()) is type(plain.range_sensing()))

# ---- the command lines -----------------------------------------------------------------------------------------------------------
BASE = ["--robot", "/x/r.sock", "--depth", "/x/d.sock", "--bind", "/x/p.sock", "--out", "/x/out", "--data", "/x/data"]


class Built(Exception):
    pass


def handed(module, *extra) -> dict:
    """The sockets the command would give its navigator: the class it builds is replaced by one that records them."""
    names = {"navcore.generic_payload": ["--scene", "s", "--name", "n"], "navcore.generic": []}[module.__name__]
    sys.argv = [module.__name__, *BASE, *names, "--profile", str(files["both"]), *extra]
    cls, built = ("Payload" if module is generic_payload else "NavServer"), {}
    real = getattr(module, cls)

    def build(sockets, *a, **kw):
        built.update(sockets)
        raise Built

    setattr(module, cls, build)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            module.main()
    except Built:
        pass
    finally:
        setattr(module, cls, real)
    return built


for module in (generic, generic_payload):
    check(f"{module.__name__}: no --map, the links are the robot's and the depth's, as before", set(handed(module)) == {"robot", "depth"})
    check(f"{module.__name__}: --map SOCK is handed on as the navigator's `map` link", handed(module, "--map", "/x/m.sock").get("map") == Path("/x/m.sock"))

# ---- the payload's goal kinds ----------------------------------------------------------------------------------------------------
real_init = core_payload.Payload.__init__


def kinds_of(draws_map: bool, sockets):
    """The goal kinds of a payload whose navigator's localisation does or does not draw a map (the navigator itself is not built here)."""
    def stand_in(self, sockets, out, data, scene, name, *a, **kw):
        self.nav = types.SimpleNamespace(localisation=types.SimpleNamespace(live_map=draws_map))
        self._lock, self.state = threading.Lock(), "idle"

    core_payload.Payload.__init__ = stand_in
    try:
        return generic_payload.Payload(sockets, tmp / "o", tmp / "d", "s", "n", "sim", files["both"])
    finally:
        core_payload.Payload.__init__ = real_init


for draws in (False, True):
    p = kinds_of(draws, links)
    check(f"a payload whose localisation draws {'a' if draws else 'no'} map takes {'explore and point' if draws else 'point only'}", p.kinds == (("point", "explore") if draws else ("point",)), p.kinds)
refused = kinds_of(False, links)._start({"kind": "explore", "params": {}})
check("explore on a localisation that draws no map is refused as before: unknown_kind", refused.get("error", {}).get("code") == "unknown_kind", refused)
check("the class's own kinds are unchanged", generic_payload.Payload.kinds == ("point",))

shutil.rmtree(tmp, True)
finish("OWN MAP START")
