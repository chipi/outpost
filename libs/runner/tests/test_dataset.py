"""The dataset file (outpost_runner.dataset, RFC-0045 section 4.1 and Amendment 1): a valid file loads; each refusal names the item and the reason: an unknown key, robot,
environment or challenge, `real`, an environment the robot does not support, the duck placed off its dock (cannot_place), the LEGO robots on the challenges that
refuse or fail for a stated reason (OPEN-ITEMS W6, W7), a band or a thin seed that does not fit. The repository's datasets/profile-check.json loads. No simulator.
Run: cd libs/runner && uv run python tests/test_dataset.py"""

import atexit
import copy
import json
import shutil
import tempfile
from pathlib import Path

from outpost_runner import dataset

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="dataset-"))
atexit.register(shutil.rmtree, tmp, True)
REPO = Path(__file__).resolve().parents[3]

GOOD = {"dataset": "t", "rev": 1, "about": "a test", "items": [
    {"id": "duck-ch1", "robot": "duck", "env": "pollen", "challenge": 1, "seeds": [1, 2, 3], "band": 1},
    {"id": "nxt-ch4", "robot": "nxt-shooterbot", "env": "mujoco", "challenge": 4, "seeds": [1, 2, 3, 4, 5, 6], "band": 1, "thin": [4, 5]},
    {"id": "ev3-ch1", "robot": "ev3-base", "env": "mujoco", "challenge": 1, "seeds": [1, 2], "band": 0}]}


def write(d, name="t.json"):
    p = tmp / name
    p.write_text(json.dumps(d))
    return p


def refused(d, *words):
    """The Refusal's text when `d` is refused and names all of `words`, else None."""
    try:
        dataset.load(write(d))
    except dataset.Refusal as e:
        text = str(e)
        return text if all(w in text for w in words) else None
    return None


def mutate(**top):
    d = copy.deepcopy(GOOD)
    d.update(top)
    return d


def with_item(i=0, **over):
    d = copy.deepcopy(GOOD)
    d["items"][i].update(over)
    return d


ds = dataset.load(write(GOOD))
check("a valid file loads: name, rev, items", (ds.name, ds.rev, [i.id for i in ds.items]) == ("t", 1, ["duck-ch1", "nxt-ch4", "ev3-ch1"]), ds)
check("an item's challenge is the course's own name (text), its seeds and thin seeds a tuple", (ds.items[1].challenge, ds.items[1].seeds, ds.items[1].thin) == ("4", (1, 2, 3, 4, 5, 6), (4, 5)))
check("the file's sha256 is kept, for the evaluation record", len(ds.sha256) == 64 and ds.sha256 == dataset.load(write(GOOD, "again.json")).sha256)

check("an unknown top-level key is refused", refused(mutate(extra=1), "extra"))
check("an unknown item key is refused, naming the item", refused(with_item(foo=1), "duck-ch1", "foo"))
check("an unknown robot is refused", refused(with_item(robot="rover", env="mujoco"), "rover"))
check("an unknown environment is refused", refused(with_item(env="gazebo"), "gazebo"))
check("`real` is refused: an evaluation never moves a real robot", refused(with_item(env="real"), "real", "never"))
check("an environment the robot does not support is refused", refused(with_item(robot="ev3-base"), "ev3-base", "pollen"))
check("an unknown challenge is refused", refused(with_item(challenge=99), "99"))
check("a duplicate id is refused", refused({**GOOD, "items": [GOOD["items"][0], GOOD["items"][0]]}, "duplicate"))
check("no seeds, a repeated seed, a zero seed are refused", all(refused(with_item(seeds=s), "seeds") for s in ([], [1, 1], [0, 1], ["a"])))
check("a band outside 0 to the seeds' count is refused; a band is required", refused(with_item(band=4), "band") and refused(with_item(band=-1), "band")
      and refused({**GOOD, "items": [{k: v for k, v in GOOD["items"][0].items() if k != "band"}]}, "band"))
check("a thin seed that is not one of the item's seeds is refused", refused(with_item(1, thin=[9]), "thin"))
check("a dataset with no items is refused; a rev that is not a whole number too", refused(mutate(items=[]), "items") and refused(mutate(rev="1"), "rev"))

check("the duck placed off its dock is refused cannot_place", refused(with_item(start=[1.0, 2.0, 0.0]), "cannot_place", "duck-ch1"))

LEGO = {"22": "live map", "23": "live map", "29": "min_passage_width_m", "30": "min_passage_width_m", "31": "min_passage_width_m"}
FAILS = {"21": "reached", "24": "no path", "25": "no path", "28": "no path"}
for robot in ("nxt-shooterbot", "ev3-base"):
    for ch, why in {**LEGO, **FAILS}.items():
        check(f"{robot} on challenge {ch} is refused, with its reason ({why})", refused(with_item(1, robot=robot, env="mujoco", challenge=int(ch), thin=[]), f"challenge {ch}", why))
    for ch in (1, 2, 3, 4, 5):
        d = with_item(1, robot=robot, env="mujoco", challenge=ch, thin=[])
        try:
            dataset.load(write(d))
            ok = True
        except dataset.Refusal as e:
            ok = str(e)
        check(f"{robot} on challenge {ch} loads", ok is True, ok)
check("the duck on the challenges the LEGO robots refuse loads (they are the duck's)", all(not refused(with_item(challenge=c)) for c in (21, 22, 23, 24, 29)))


# ---- goal items (RFC-0045 Amendment 1, decision 1; Amendment 2: the door-gap goal) ---------------------------------------------------------------
GOAL_ITEM = {"id": "nxt-gap", "robot": "nxt-shooterbot", "env": "mujoco", "start": [-0.4, 2.3, 1.5708], "goal": {"x": 1.0, "y": 2.0, "within_s": 150}, "map": "prior", "repeats": 6, "band": 1}


def with_goal(**over):
    item = {**GOAL_ITEM, **over}
    return {**GOOD, "items": [*GOOD["items"], {k: v for k, v in item.items() if v is not None}]}


gds = dataset.load(write(with_goal()))
g = next(i for i in gds.items if i.id == "nxt-gap")
check("a goal item loads: its kind, robot, environment, start, goal, map and repeats (its seeds are 1 to repeats)",
      (g.kind, g.robot, g.env, g.start, g.goal, g.map, g.seeds, g.band, g.challenge) == ("goal", "nxt-shooterbot", "mujoco", (-0.4, 2.3, 1.5708), {"x": 1.0, "y": 2.0, "within_s": 150.0},
                                                                                     "prior", (1, 2, 3, 4, 5, 6), 1, None), g)
check("a challenge item's kind is `challenge`, with no start, goal or map", all(i.kind == "challenge" and i.start is None and i.goal is None and i.map is None for i in ds.items))
check("the EV3 and the scene map load too", not refused(with_goal(id="ev3-gap", robot="ev3-base", map="scene")))
check("the duck's goal item is refused cannot_place (Pollen's simulator cannot place the trunk)", refused(with_goal(robot="duck", env="pollen"), "nxt-gap", "cannot_place"))
check("a goal item in `real` is refused", refused(with_goal(env="real"), "nxt-gap", "never"))
check("an unknown map is refused, naming what is known", refused(with_goal(map="live"), "nxt-gap", "map", "prior", "scene"))
check("a goal item names a map: none is the free box, which the runner refuses on the apartment", refused(with_goal(map=None), "nxt-gap", "map"))
check("a start that is not [x, y, yaw] numbers is refused", all(refused(with_goal(start=s), "nxt-gap", "start") for s in ([1, 2], "a", [1, 2, "c"], None)))
check("a goal that is not {x, y, within_s} numbers is refused", all(refused(with_goal(goal=s), "nxt-gap", "goal") for s in ({"x": 1.0}, {"x": 1, "y": 2}, {"x": 1, "y": 2, "within_s": 0}, {"x": 1, "y": 2, "within_s": 5, "z": 1}, 3)))
check("repeats must be a whole number from 1; the band cannot exceed it", all(refused(with_goal(repeats=r), "nxt-gap", "repeats") for r in (0, -1, 1.5, "6", None)) and refused(with_goal(band=7), "nxt-gap", "band"))
check("a goal item that also names a challenge or seeds is refused: it is one kind or the other", refused(with_goal(challenge=1), "nxt-gap", "challenge") and refused(with_goal(seeds=[1]), "nxt-gap", "seeds"))
check("a challenge item that names a map or repeats is refused", refused(with_item(1, map="prior"), "nxt-ch4", "map") and refused(with_item(1, repeats=3), "nxt-ch4", "repeats"))
check("a challenge item with a start is refused: a start belongs to a goal item", refused(with_item(1, start=[0.0, 2.3, 0.0]), "nxt-ch4", "start"))
check("a goal item names no thin seeds beyond its repeats", refused(with_goal(thin=[9]), "nxt-gap", "thin") and not refused(with_goal(thin=[2])))
ref = dataset.load(REPO / "datasets" / "profile-check.json")
duck = [i for i in ref.items if i.robot == "duck"]
lego = [i for i in ref.items if i.robot != "duck"]
check("datasets/profile-check.json loads: the duck's challenges 1 to 5 over seeds 1 to 10", [(i.challenge, i.seeds) for i in duck] == [(str(c), tuple(range(1, 11))) for c in range(1, 6)], [(i.id, i.seeds) for i in duck])
lego_ch = [i for i in lego if i.kind == "challenge"]
check("profile-check: the NXT and the EV3 on challenges 1 to 5, six seeds each", sorted((i.robot, i.challenge, len(i.seeds)) for i in lego_ch) == sorted((r, str(c), 6) for r in ("nxt-shooterbot", "ev3-base") for c in range(1, 6)),
      [(i.id, i.seeds) for i in lego_ch])
check("profile-check: the NXT's challenge 4 names its thin seeds 4 and 5", next(i for i in lego_ch if (i.robot, i.challenge) == ("nxt-shooterbot", "4")).thin == (4, 5))
gaps = {i.robot: i for i in lego if i.kind == "goal"}
check("profile-check: the door-gap goal for the NXT and the EV3, 6 repeats each (RFC-0044-PLAN), the prior map, from (-0.4, 2.3) to (1.0, 2.0) in 150 s, as the runner's navigator tests have it",
      sorted(gaps) == ["ev3-base", "nxt-shooterbot"] and all((g.start, g.goal, g.map, g.seeds, g.env) == ((-0.4, 2.3, 1.5708), {"x": 1.0, "y": 2.0, "within_s": 150.0}, "prior", (1, 2, 3, 4, 5, 6), "mujoco")
                                                               for g in gaps.values()), gaps)
check("the duck has no goal item", all(i.kind == "challenge" for i in duck))

print("test_dataset FAIL" if failures else "test_dataset PASS")
raise SystemExit(1 if failures else 0)
