"""`session` in the run record and the stand (RFC-0042's amendment of 2026-12-22, A1): `new_run(session=)` and `validate` (kind `bench` only; a bench run's
`robot.name` is its key's first part), `Store.apply` keeps it, a recorded run carries it through the file, and `stand` is no robot's name (the registry and the
installation refuse it, no folder of robots/ and no registered name is it).
Run: cd libs/runfile && uv run python tests/test_session_and_stand.py"""

import atexit
import json
import shutil
import tempfile
from pathlib import Path

from helpers import Checks, small_profile
from runfile import installation, keys, mcapio, registry, sensors, validate
from runfile.store import build

check = Checks("SESSION AND STAND")
tmp = Path(tempfile.mkdtemp(prefix="session-stand-"))
atexit.register(shutil.rmtree, tmp, True)
REPO = Path(__file__).resolve().parents[3]
T0 = 1_700_000_000 * 10**9
SESSION = {"role": "explore", "bench": None, "note": "", "units": [{"label": "OAK 1", "sensor": "oak"}], "preset": None}


def refused(exc, fn, *a):
    try:
        fn(*a)
    except exc as e:
        return str(e)
    return None


def run(key, robot, kind, **kw):
    return mcapio.new_run(key, robot, "unmapped", kind, T0, "given", None, "00000000-0000-4000-8000-0000000000cc", **kw)


def loose(key, robot, kind, **kw):
    """A record as another writer could have made it, past new_run's refusals: what a reader must still refuse."""
    rec = run(key, {"name": key.split("/")[0]}, "exploration")
    rec.update(robot=robot, kind=kind, **kw)
    return rec


# ---- the record ----------------------------------------------------------------------------------------------------------
KEY = "stand/unmapped/oak-1-20261222t101500z"
good = run(KEY, {"name": "stand"}, "bench", session=SESSION)
check("new_run keeps a session and leaves the key off a run without one", good["session"] == SESSION and "session" not in run(KEY, {"name": "stand"}, "bench"))
check("a bench run with a session is valid", validate.check(0.0, "run", good, 0.0) is None, validate.check(0.0, "run", good, 0.0))
why = validate.check(0.0, "run", loose("stand/unmapped/x", {"name": "stand"}, "exploration", session=SESSION), 0.0)
check("a session on another kind is refused", why is not None and "session" in why and "bench" in why, why)
why = validate.check(0.0, "run", dict(good, session="oak"), 0.0)
check("a session that is not an object is refused", why is not None and "session" in why, why)
why = validate.check(0.0, "run", dict(good, session=dict(SESSION, role=1)), 0.0)
check("a session whose role is not text is refused, naming it", why is not None and "role" in why, why)
for bad in ({"units": ["x"]}, {"units": "oak"}, {"device": []}):
    why = validate.check(0.0, "run", dict(good, session=dict(SESSION, **bad)), 0.0)
    check(f"a session with {bad} is refused, naming the field", why is not None and next(iter(bad)) in why, why)
check("a session with no role stays valid", validate.check(0.0, "run", dict(good, session={k: v for k, v in SESSION.items() if k != "role"}), 0.0) is None)
why = validate.check(0.0, "run", loose("stand/unmapped/x", {"name": "oak"}, "bench"), 0.0)
check("a bench run whose robot is not its key's first part is refused", why is not None and "first part" in why, why)
check("the same names on another kind are not checked (a run written before the rule is never rewritten)",
      validate.check(0.0, "run", run("stand/unmapped/x", {"name": "oak"}, "exploration"), 0.0) is None)
check("a bench run of a robot is valid when the key starts with its name", validate.check(0.0, "run", run("rig/bench/x", {"name": "rig"}, "bench"), 0.0) is None)

# ---- the writer refuses what the reader would ----------------------------------------------------------------------------
why = refused(ValueError, run, "stand/unmapped/x", {"name": "oak"}, "bench")
check("new_run refuses a bench run whose robot is not its key's first part, naming both", why is not None and "oak" in why and "stand" in why, why)
why = refused(ValueError, lambda: run("stand/unmapped/x", {"name": "stand"}, "exploration", session=SESSION))
check("new_run refuses a session on a kind that is not bench, naming it", why is not None and "session" in why and "exploration" in why, why)
check("new_run keeps accepting a bench run of the key's own robot and a run of another kind without a session",
      run("rig/bench/x", {"name": "rig"}, "bench")["kind"] == "bench" and run("stand/unmapped/x", {"name": "oak"}, "exploration")["kind"] == "exploration")

# ---- the store and the file ----------------------------------------------------------------------------------------------
path = mcapio.write(keys.run_dir(tmp / "data", KEY), good, [(0.5, "end", {"verdict": "ended"})])
data = build(mcapio.read(path.parent))
check("Store.apply copies the session into the run (a key not on its list is dropped)", data.run.get("session") == SESSION, data.run.get("session"))
check("a run with no session has none in its summary", "session" not in build(mcapio.read(mcapio.write(
    keys.run_dir(tmp / "data", "rig/bench/x"), run("rig/bench/x", {"name": "rig"}, "bench"), [(0.5, "end", {"verdict": "ended"})]).parent)).run)
bad = mcapio.write(keys.run_dir(tmp / "data", "stand/unmapped/bad"), loose("stand/unmapped/bad", {"name": "oak"}, "bench"), [])
why = refused(validate.BrokenRun, lambda: build(mcapio.read(bad.parent)))
check("a reader takes a bench run of another name for a broken run's record", why is not None and "first part" in why, why)

# ---- stand is reserved ---------------------------------------------------------------------------------------------------
check("STAND is 'stand' and a sensor may still be named so (a stream name is not a sensor's, RESERVED is not touched)", sensors.STAND == "stand"
      and sensors.STAND not in sensors.RESERVED)
reg = tmp / "registration.json"
reg.write_text(json.dumps({"registration": 1, "name": "stand", "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}},
                           "payload": ["x"], "navigator_api": ["y"]}))
(tmp / "profile.json").write_text(json.dumps(small_profile()))
why = refused(registry.RegistrationError, registry.load_registration, reg, "stand")
check("registry.load_registration refuses the name, saying why", why is not None and "not a robot's name" in why, why)
why = refused(LookupError, registry.module, "stand")
check("registry.module refuses it, entry point or not", why is not None and "not a robot's name" in why, why)
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"stand": {"registration": str(reg)}}}))
why = refused(installation.InstallationError, installation.load, inst)
check("the installation's robots refuse it", why is not None and "stand" in why and "not a robot's name" in why, why)
check("no robot of the library is named stand", "stand" not in {p.name for p in (REPO / "robots").iterdir()}, sorted(p.name for p in (REPO / "robots").iterdir()))
check("no registered robot is named stand", sensors.STAND not in registry.names(), registry.names())

check.done()
