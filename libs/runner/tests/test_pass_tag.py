"""The tag hook on the challenge course (RFC-0045 section 4.5, Amendment 1): `outpost-runner challenge --tag T` makes each run's record carry `goal_run {id, name: T/<seed>}`,
the field Mission Control's goals carry and the Observatory shows as the run's goal. `one()` hands it to the runner's Remote as the run's own fields, and a run with no tag has
none. No simulator, no navigator: `one()` is run up to the point it starts the payload.
Run: cd libs/runner && uv run python tests/test_pass_tag.py"""

import argparse
import atexit
import shutil
import tempfile
import types
from pathlib import Path

from outpost_runner import challenge, robots
from runfile import validate
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="pass-tag-"))
atexit.register(shutil.rmtree, tmp, True)


PROFILE = load_profile(Path(__file__).resolve().parents[3] / "robots" / "nxt-shooterbot" / "profile.json", "sim")


class Started(Exception):
    pass


class Sampler:
    def __init__(self, host):
        self.samples = 0

    def probe(self):
        return self

    def stop(self):
        pass


def play(**kw):
    """`one()` on challenge 1, seed 3, up to Remote's construction: the keyword arguments Remote was given."""
    seen = {}
    world = tmp / "world.json"
    world.write_text("{}")
    def remote(*a, **k):
        seen.update(k)
        raise Started()

    session = types.SimpleNamespace(restart=lambda scene=None, start=None: types.SimpleNamespace(kind="mujoco"))
    fakes = {challenge: {"Remote": remote, "Sampler": Sampler, "outpost_host": types.SimpleNamespace(world=lambda host, scene, out: world, contacts=lambda *a, **k: None)},
             robots: {"get": lambda name=None: types.SimpleNamespace(NAME="rover", SIM=tmp), "variant": lambda host: "sim", "declares_map": lambda v: True, "profile": lambda variant: PROFILE}}
    real = {m: {k: getattr(m, k) for k in over} for m, over in fakes.items()}
    for m, over in fakes.items():
        for k, v in over.items():
            setattr(m, k, v)
    data, out = tmp / f"data{len(list(tmp.glob('data*')))}", tmp / f"out{len(list(tmp.glob('out*')))}"
    try:
        challenge.one(session, "1", 3, data, out, **kw)
    except Started:
        pass
    finally:
        for m, over in real.items():
            for k, v in over.items():
                setattr(m, k, v)
    return seen


a = challenge.run_fields("pass:p1/duck-ch1", 3)
b = challenge.run_fields("pass:p1/duck-ch1", 3)
g = a["goal_run"]
check("run_fields: the name is the tag, a slash and the seed", g["name"] == "pass:p1/duck-ch1/3", g)
check("run_fields: the id is a whole number, different at every call (the record needs one unique on the machine)", isinstance(g["id"], int) and g["id"] != b["goal_run"]["id"], (g, b))
check("run_fields: a run with no tag has no goal_run", challenge.run_fields(None, 3) == {})
RECORD = {"format": 2, "key": "rover/apartment/run-1", "uuid": "u", "scene": "apartment", "kind": "challenge", "started_at_source": "wall", "robot": {"name": "rover"},
          "started_at_ns": 1, "writer": {"name": "w"}}
check("the record accepts it: validate's run check says nothing against a record with this goal_run", validate._run({**RECORD, "goal_run": g}) is None, validate._run({**RECORD, "goal_run": g}))
check("... and refuses a goal_run with no integer id (so the check above is the one that matters)", "goal_run" in str(validate._run({**RECORD, "goal_run": {"id": "x", "name": "n"}})))

tagged = play(tag="pass:p1/duck-ch1")
check("one() with a tag hands Remote run= with the goal_run, named by the seed", (tagged.get("run") or {}).get("goal_run", {}).get("name") == "pass:p1/duck-ch1/3", tagged.get("run"))
untagged = play()
check("one() with no tag gives Remote no goal_run", "goal_run" not in (untagged.get("run") or {}), untagged.get("run"))

ap = argparse.ArgumentParser()
challenge.add_tag_arg(ap)
check("challenge --tag TEXT is an option of the course; default none", ap.parse_args(["--tag", "pass:x/y"]).tag == "pass:x/y" and ap.parse_args([]).tag is None)

print("test_pass_tag FAIL" if failures else "test_pass_tag PASS")
raise SystemExit(1 if failures else 0)
