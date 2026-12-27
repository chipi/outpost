"""A dataset: a fixed list of items for one or more robots, in a file in the repo (RFC-0045 section 4.1 and Amendments 1 and 2), read and validated before anything is run.

    ds = dataset.load("datasets/profile-check.json")
    for item in ds.items: item.id, item.kind, item.robot, item.env, item.seeds, item.band, item.thin, item.challenge, item.start, item.goal, item.map, item.runs_per_seed, item.depth_impairment

A challenge item is one robot in one environment on one of the challenge course's challenges over a list of seeds. It may say `runs_per_seed` (each seed played that many times, and a
run whose simulator was too slow played again; RFC-0059 section 4.2) and `depth_impairment` (the simulated depth sensor's noise on, its seed the scene's own). A goal item is one robot in MuJoCo given one goal from a start
pose, on a map (`prior`: a floor plan made from the scene for this robot, or `scene`: the runner's own scene mode), `repeats` times; its seeds are 1 to `repeats`. `band` is the
difference in the passed count between two evaluations of the item that still counts as the same outcome (Amendment 1, decision 4), stated in the file beforehand; `thin` names seeds that
pass by a small margin. The duck's goal item is refused `cannot_place` as the host service refuses it. Every problem of a file is said in one Refusal, each naming its item."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

from outpost_runner.challenges import CHALLENGES

REPO = Path(__file__).resolve().parents[4]

# the simulators a robot is brought up in on the core path (ADR-0039, ADR-0040): the host service's `environments` entries are written from this and the registration
ENVIRONMENTS = {"pollen": ("duck",), "mujoco": ("nxt-shooterbot", "ev3-base")}

# the LEGO robots on the challenge course (OPEN-ITEMS W6 and W7, CORE-PATH-PLAN "W7 as built"): what the course refuses and what fails for a stated reason, so an evaluation
# does not list rows that say nothing about a change
LEGO_CANNOT = {"22": "it explores and needs a live map, which the LEGO navigator does not have (the course refuses it)",
               "23": "it explores and needs a live map, which the LEGO navigator does not have (the course refuses it)",
               "29": "the profile names no error_budget.terms.min_passage_width_m (the course refuses it)",
               "30": "the profile names no error_budget.terms.min_passage_width_m (the course refuses it)",
               "31": "the profile names no error_budget.terms.min_passage_width_m (the course refuses it)"}
LEGO_FAILS = {"21": "it fails for a stated reason: the dead-reckoned belief said reached 0.31 to 0.47 m from a goal, over the 0.30 m radius",
              "24": "it fails for a stated reason: refused, no path on the map (the gap is under the lethal ring of both robots)",
              "25": "it fails for a stated reason: stalled or no path on the map in a lattice of 0.40 to 0.48 m gaps",
              "28": "it fails for a stated reason: seed 1 is refused, no path on the map"}

TOP = {"dataset", "rev", "about", "items"}
COMMON = {"id", "robot", "env", "band", "thin"}
CHALLENGE_KEYS = {"challenge", "seeds", "runs_per_seed", "depth_impairment"}
RUNS_PER_SEED_MAX = 20
NOISY = ("duck",)                      # the robots whose depth sensor has an impairment stage (the LEGO robots' one-beam range sensor has none)
GOAL_KEYS = {"start", "goal", "map", "repeats"}
MAPS = ("prior", "scene")             # a floor plan made from the scene for the robot (as an operator's stored map is handed), or the runner's scene mode (goalspec.start_spec)
GOAL_FIELDS = {"x", "y", "within_s"}


class Refusal(ValueError):
    """The file is not a dataset this runner can play: each problem on a line of its own, naming the item."""


@dataclass(frozen=True)
class Item:
    id: str
    robot: str
    env: str
    challenge: str | None
    seeds: tuple
    band: int
    thin: tuple = ()
    kind: str = "challenge"
    start: tuple | None = None
    goal: dict | None = None
    map: str | None = None
    runs_per_seed: int | None = None      # None: not said, each seed once and nothing played again
    depth_impairment: bool = False


@dataclass(frozen=True)
class Dataset:
    name: str
    rev: int
    about: str
    items: tuple
    path: Path
    sha256: str


def _whole(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _goal_item(raw: dict, name: str, robot, bad: list) -> tuple:
    """(start, goal, map, seeds) of a goal item, problems into `bad`."""
    start, goal, mp, repeats = raw.get("start"), raw.get("goal"), raw.get("map"), raw.get("repeats")
    if robot == "duck":
        bad.append(f"{name}: cannot_place: the duck cannot be placed away from its dock (Pollen's simulator cannot place the trunk), so a goal item for it is refused")
    if not (isinstance(start, list) and len(start) == 3 and all(_number(v) for v in start)):
        bad.append(f"{name}: start must be [x, y, yaw] in the scene's metres and radians, not {start!r}")
        start = None
    if not (isinstance(goal, dict) and set(goal) == GOAL_FIELDS and all(_number(goal[k]) for k in GOAL_FIELDS) and goal["within_s"] > 0):
        bad.append(f"{name}: goal must be {{x, y, within_s}} (metres, and the time the goal may take in seconds above 0), not {goal!r}")
        goal = None
    if mp not in MAPS:
        bad.append(f"{name}: map must be one of {list(MAPS)} (a goal that names none plans on the free box, which the runner refuses on the apartment), not {mp!r}")
    if not (_whole(repeats) and repeats >= 1):
        bad.append(f"{name}: repeats must be a whole number from 1, not {repeats!r}")
        repeats = None
    return (tuple(float(v) for v in start) if start else None, {k: float(goal[k]) for k in sorted(goal)} if goal else None, mp, tuple(range(1, repeats + 1)) if repeats else None)


def _item(raw, n: int, repo: Path, seen: set, bad: list) -> Item | None:
    where = f"items[{n}]"
    if not isinstance(raw, dict):
        bad.append(f"{where} is not an object")
        return None
    name = raw.get("id") if isinstance(raw.get("id"), str) and raw.get("id") else where
    n0 = len(bad)
    if name == where:
        bad.append(f"{where}: id is required, a non-empty string")
    elif name in seen:
        bad.append(f"{name}: duplicate id")
    seen.add(name)
    is_goal = bool(GOAL_KEYS & set(raw))
    named = GOAL_KEYS if is_goal else CHALLENGE_KEYS
    extra = set(raw) - COMMON - named
    mixed = set(raw) & (CHALLENGE_KEYS if is_goal else set())
    if mixed:
        bad.append(f"{name}: a goal item ({', '.join(sorted(GOAL_KEYS & set(raw)))}) cannot also name {', '.join(sorted(mixed))}: those are a challenge item's")
        extra -= mixed
    if extra:
        bad.append(f"{name}: unknown keys {sorted(extra)} (known: {sorted(COMMON | named)})")
    robot, env = raw.get("robot"), raw.get("env")
    if not (repo / "robots" / str(robot) / "registration.json").is_file():
        bad.append(f"{name}: unknown robot {robot!r}: it has no robots/<robot>/registration.json (registered here: "
                   f"{sorted(p.parent.name for p in (repo / 'robots').glob('*/registration.json'))})")
    if env == "real":
        bad.append(f"{name}: environment 'real' is refused: an evaluation never moves a real robot (the operator's go, AGENTS.md rule 6)")
    elif env not in ENVIRONMENTS:
        bad.append(f"{name}: unknown environment {env!r} (known: {sorted(ENVIRONMENTS)})")
    elif robot in {r for rs in ENVIRONMENTS.values() for r in rs} and robot not in ENVIRONMENTS[env]:
        bad.append(f"{name}: robot {robot!r} is not brought up in {env}; it is in "
                   f"{sorted(e for e, rs in ENVIRONMENTS.items() if robot in rs)} (not {env})")
    challenge = start = goal = mp = runs = None
    noise = False
    seeds = raw.get("seeds")
    if is_goal:
        start, goal, mp, seeds = _goal_item(raw, name, robot, bad)
    else:
        challenge = str(raw.get("challenge"))
        if challenge not in CHALLENGES:
            bad.append(f"{name}: unknown challenge {raw.get('challenge')!r} (known: 1 to {max(map(int, CHALLENGES))})")
        elif env == "mujoco":
            why = LEGO_CANNOT.get(challenge) or LEGO_FAILS.get(challenge)
            if why:
                bad.append(f"{name}: challenge {challenge} is not played on {robot}: {why}")
        if not (isinstance(seeds, list) and seeds and all(_whole(s) and s > 0 for s in seeds) and len(set(seeds)) == len(seeds)):
            bad.append(f"{name}: seeds must be a non-empty list of different positive whole numbers, not {seeds!r}")
            seeds = None
        runs = raw.get("runs_per_seed")
        if "runs_per_seed" in raw and not (_whole(runs) and 1 <= runs <= RUNS_PER_SEED_MAX):
            bad.append(f"{name}: runs_per_seed must be a whole number from 1 to {RUNS_PER_SEED_MAX}, not {runs!r}")
            runs = None
        if not isinstance(noise := raw.get("depth_impairment", False), bool):
            bad.append(f"{name}: depth_impairment must be true or false (each scene's noise has the scene's own seed), not {noise!r}")
        elif noise and robot not in NOISY:
            bad.append(f"{name}: depth_impairment: {robot} has a one-beam range sensor, which has no impairment stage")
    band = raw.get("band")
    if not (_whole(band) and band >= 0 and (seeds is None or band <= len(seeds) * (runs or 1))):
        bad.append(f"{name}: band is required, a whole number from 0 to the count of runs (the passed-count difference that is still the same outcome), not {band!r}")
    thin = raw.get("thin", [])
    if not (isinstance(thin, list) and all(_whole(s) for s in thin) and (seeds is None or set(thin) <= set(seeds))):
        bad.append(f"{name}: thin must list seeds of the item, not {thin!r}")
        thin = []
    if len(bad) > n0:
        return None
    return Item(name, robot, env, challenge, tuple(seeds), band, tuple(thin), "goal" if is_goal else "challenge", start, goal, mp, runs, noise)


def load(path, repo: Path | None = None) -> Dataset:
    """The dataset in `path`, or a Refusal saying what is wrong with it, all of it. `repo`: the checkout whose `robots/` names the robots (default: this one)."""
    path = Path(path)
    repo = Path(repo) if repo else REPO
    try:
        text = path.read_bytes()
        raw = json.loads(text)
    except (OSError, ValueError) as e:
        raise Refusal(f"{path}: not a readable JSON file: {e}") from None
    if not isinstance(raw, dict):
        raise Refusal(f"{path}: a dataset is a JSON object")
    bad = []
    extra = set(raw) - TOP
    if extra:
        bad.append(f"unknown keys {sorted(extra)} (known: {sorted(TOP)})")
    if not (isinstance(raw.get("dataset"), str) and raw["dataset"]):
        bad.append("dataset (the name) is required, a non-empty string")
    if not (_whole(raw.get("rev")) and raw["rev"] >= 1):
        bad.append(f"rev must be a whole number from 1, not {raw.get('rev')!r}")
    if not isinstance(raw.get("about", ""), str):
        bad.append("about must be text")
    items = raw.get("items")
    if not (isinstance(items, list) and items):
        bad.append("items must be a non-empty list")
        items = []
    seen: set = set()
    made = [_item(r, i, repo, seen, bad) for i, r in enumerate(items)]
    if bad:
        raise Refusal(f"{path}:\n  " + "\n  ".join(bad))
    return Dataset(raw["dataset"], raw["rev"], raw.get("about", ""), tuple(made), path, hashlib.sha256(text).hexdigest())
