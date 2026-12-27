"""Scenes played several times, the sensor's noise per scene, and unsound runs redone (RFC-0059 sections 4.2 and 7): a dataset item's `runs_per_seed` and `depth_impairment`;
an item that names neither is played by the same command and gives the same record as before; a run whose simulator ran too slowly (`rtf_low`) is played again and kept in the
record, one that passed, failed or lagged never is; a comparison pairs repeat with repeat and names each side's model. The courses are stood in for: no simulator.
Run: cd libs/runner && uv run python tests/test_evaluation_repeats.py"""

import atexit
import json
import shutil
import sys
import tempfile
import types
from datetime import datetime
from pathlib import Path

from outpost_runner import dataset, evaluation_compare, evaluation_run, privatehost
from runfile import evaluation_pairs, installation

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="evaluation-repeats-"))
atexit.register(shutil.rmtree, tmp, True)
URL = "http://127.0.0.1:43112"


def load(name="t", **over):
    item = {"id": "duck-ch24", "robot": "duck", "env": "pollen", "challenge": 24, "seeds": [1, 2, 5], "band": 1, **over}
    p = tmp / f"{name}.json"
    p.write_text(json.dumps({"dataset": name, "rev": 1, "items": [item]}))
    return dataset.load(p)


def refused(*words, **over):
    try:
        load("bad", **over)
    except dataset.Refusal as e:
        return all(w in str(e) for w in words)
    return False


# ---- the file -----------------------------------------------------------------------------------------------------------------------------------
it = load(runs_per_seed=3, depth_impairment=True).items[0]
check("an item says how often each seed is played and that the sensor's noise is on", (it.runs_per_seed, it.depth_impairment) == (3, True), it)
it = load().items[0]
check("an item that names neither has neither", (it.runs_per_seed, it.depth_impairment) == (None, False), it)
for bad in (0, -1, True, 1.5, "3", 21):
    check(f"runs_per_seed {bad!r} is refused, naming the item", refused("duck-ch24", "runs_per_seed", runs_per_seed=bad))
check("depth_impairment is true or false", refused("duck-ch24", "depth_impairment", depth_impairment=7))
check("a robot with a one-beam sensor has no such noise: refused", refused("nxt", "depth_impairment", id="nxt", robot="nxt-shooterbot", env="mujoco", challenge=4, depth_impairment=True))
p = tmp / "goal.json"
p.write_text(json.dumps({"dataset": "g", "rev": 1, "items": [{"id": "gap", "robot": "nxt-shooterbot", "env": "mujoco", "start": [0, 0, 0], "goal": {"x": 1, "y": 2, "within_s": 9},
                                                              "map": "prior", "repeats": 2, "band": 1, "runs_per_seed": 2}]}))
try:
    dataset.load(p)
    check("a goal item has `repeats`, not runs_per_seed: refused", False)
except dataset.Refusal as e:
    check("a goal item has `repeats`, not runs_per_seed: refused", "runs_per_seed" in str(e), e)

# ---- a course stood in for --------------------------------------------------------------------------------------------------------------------------
host = types.SimpleNamespace(url=URL, env=lambda: {})
calls, script = [], {}


def course(argv, env, log, timeout):
    """Writes each seed's row: the next outcome `script` holds for (seed), else a pass. An outcome None writes no row (the course died)."""
    f = dict(zip(argv[5::2], argv[6::2]))
    calls.append(argv)
    for seed in range(int(f["--seed"]), int(f["--seed"]) + int(f["--runs"])):
        o = script[seed].pop(0) if script.get(seed) else "pass"
        if o is None:
            continue
        why = {"slow": "rtf_low: 0.8 under 0.95", "lag": "lag: the state was 9 s old at a decision, past 3 s"}.get(o)
        d = Path(f["--out"]) / f"ch24-s{seed}" / f"run-{len(calls)}"
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps({"challenge": argv[4], "seed": seed, "run": f"duck/ch24-s{seed}/run-{len(calls)}", "pass": None if why else o == "pass", "failed": [],
                                                   "no_verdict": why, "error_m": 0.1, "rtf": 0.8 if o == "slow" else 1.0}))
    return 0


def play(name, outcomes=None, **over):
    calls.clear()
    script.clear()
    script.update({k: list(v) for k, v in (outcomes or {}).items()})
    item = load(name, **over).items[0]
    return evaluation_run.play_item(item, "E", host, tmp / "data", tmp / "out" / name, item.seeds, course, lambda: 1.0)


# ---- an item with neither field: the command and the record of before -------------------------------------------------------------------------------
old = play("old", {2: ["slow"]})
want = [[sys.executable, "-m", "outpost_runner.main", "challenge", "24", "--runs", n, "--seed", s, "--robot", "duck", "--environment", "pollen", "--host-service", URL, "--data",
         str(tmp / "data"), "--out", str(tmp / "out" / "old"), "--tag", "evaluation:E/duck-ch24"] for n, s in (("2", "1"), ("1", "5"))]
check("an older dataset's item: the same commands, word for word, and an unsound run is not played again", calls == want, calls)
check("... the same record: no new key on the item or its runs, one run a seed", not {"runs_per_seed", "depth_impairment"} & set(old) and [r["seed"] for r in old["runs"]] == [1, 2, 5]
      and not any({"repeat", "redone"} & set(r) for r in old["runs"]) and [r["tag"] for r in old["runs"]] == [f"evaluation:E/duck-ch24/{s}" for s in (1, 2, 5)], old)

# ---- the noise -----------------------------------------------------------------------------------------------------------------------------------
play("noise", depth_impairment=True)
check("the noise's seed is the scene's own: the course adds i to the first of a run of seeds", [dict(zip(a[5::2], a[6::2])).get("--depth-impairment") for a in calls] == ["1", "5"], calls)

# ---- repeats -----------------------------------------------------------------------------------------------------------------------------------
three = play("three", {2: ["pass", "fail", "pass"]}, runs_per_seed=3, depth_impairment=True)
check("each seed is played three times, a repeat told apart by `repeat`", [(r["seed"], r["repeat"]) for r in three["runs"]] == [(s, k) for k in (1, 2, 3) for s in (1, 2, 5)], three["runs"])
check("... each with a tag and a run of its own", len({r["tag"] for r in three["runs"]}) == len({r["run"] for r in three["runs"]}) == 9 and three["runs"][4]["tag"] == "evaluation:E/duck-ch24/r2/2", three["runs"][4])
check("... the outcome of each repeat is its own, the counts are over all nine", [r["verdict"] for r in three["runs"] if r["seed"] == 2] == ["pass", "fail", "pass"]
      and three["counts"] == {"pass": 8, "fail": 1, "no_verdict": 0, "missing": 0} and three["runs_per_seed"] == 3 and three["depth_impairment"] is True, three["counts"])
check("... every repeat has the same noise: a repeat varies nothing but the simulator", {dict(zip(a[5::2], a[6::2]))["--depth-impairment"] for a in calls if "--seed" in a and a[a.index("--seed") + 1] == "1"} == {"1"})

# ---- unsound runs -----------------------------------------------------------------------------------------------------------------------------------
redo = play("redo", {1: ["pass", "slow", "fail"], 2: ["fail", "lag"], 5: ["pass", None]}, runs_per_seed=2)
r = {(x["seed"], x["repeat"]): x for x in redo["runs"]}
check("a run whose simulator was too slow is played again, and only that one", r[1, 2]["verdict"] == "fail" and len(calls) == 5 and calls[-1][calls[-1].index("--seed") + 1] == "1"
      and calls[-1][calls[-1].index("--runs") + 1] == "1", [a[6:10] for a in calls])
check("... the run it replaces stays in the record, with why and its own tag", len(r[1, 2]["redone"]) == 1 and r[1, 2]["redone"][0]["no_verdict"].startswith("rtf_low")
      and r[1, 2]["redone"][0]["run"] != r[1, 2]["run"] and r[1, 2]["redone"][0]["tag"] != r[1, 2]["tag"], r[1, 2])
check("a run that failed, lagged or left no result is never played again", r[2, 1]["verdict"] == "fail" and r[2, 2]["verdict"] == "no_verdict" and r[5, 2]["verdict"] == "missing"
      and not any(x.get("redone") for k, x in r.items() if k != (1, 2)), r)
slow = play("slow", {1: ["slow"] * 9}, runs_per_seed=1)
check("it is played again twice at most, then has no verdict", slow["runs"][0]["verdict"] == "no_verdict" and len(slow["runs"][0]["redone"]) == evaluation_run.REDO_MAX == 2, slow["runs"][0])
gone = play("gone", {1: ["slow", None]}, runs_per_seed=1)
check("a second try that leaves no result is `missing`, not the first try's", gone["runs"][0]["verdict"] == "missing" and len(gone["runs"][0]["redone"]) == 1, gone["runs"][0])


# ---- the comparison -----------------------------------------------------------------------------------------------------------------------------------
def doc(pid, item, model=None):
    return {"evaluation": 1, "id": pid, "state": "complete", "dataset": {"name": "t", "rev": 1, "sha256": "a" * 64}, "load": {"start": 1.0},
            "arm": {"commit": "c" * 40, "profiles": {"duck": {"checksum": "p", **({"models": {"local_controller": model}} if model else {})}}}, "items": [item]}


base = play("base", runs_per_seed=3)
cand = play("cand", {1: ["fail", "fail", "pass"]}, runs_per_seed=3)
b = evaluation_pairs.band(base, cand)
check("the pairing is repeat with repeat: two of nine differ, not the last one alone", b["diff"] == 2 and not b["within"] and [(s, x["repeat"]) for s, x, _ in b["differs"]] == [(1, 1), (1, 2)], b)
check("... and says how many pairs it read", len(b["pairs"]) == 9 and b["seeds"] == [1, 2, 5], b)
quiet = {k: v for k, v in base.items() if k != "depth_impairment"}
noisy = {**base, "depth_impairment": True}
b = evaluation_pairs.band(quiet, noisy)
check("the noise on against the noise off is no comparison: no band applies", not b["same_seeds"] and not b["within"] and b["pairs"] == [] and evaluation_pairs.band(noisy, noisy)["within"], b)
text, ok = evaluation_compare.compare(doc("A", quiet), doc("B", noisy))
check("... and the command says why and does not pass", not ok and "no band applies" in text and "noise" in text, text)
text, ok = evaluation_compare.compare(doc("A", redo), doc("B", {**redo, "runs": [{k: v for k, v in x.items() if k != "redone"} for x in redo["runs"]]}))
check("the runs played again are counted for each side", "played again for a slow simulator: 1 in A, 0 in B" in text, text)
check("a record with a repeat missing is refused as not whole", "repeat" in (evaluation_pairs.shape(doc("x", {**base, "runs": base["runs"][:-1]})) or ""))
check("a record with a repeat twice is refused", "twice" in (evaluation_pairs.shape(doc("x", {**base, "runs": [*base["runs"], base["runs"][0]]})) or ""))
text, ok = evaluation_compare.compare(doc("A", base), doc("B", cand, "9" * 64))
check("the comparison names each side's model, or that it is the rules", "duck: no learned model" in text and f"duck: local_controller `{'9' * 12}`" in text, text[:900])
check("... counts all nine and lists each repeat that differs", "9 of 9" in text and "7 of 9" in text and "| duck-ch24 | 1, run 1 | pass | fail |" in text and "| duck-ch24 | 1, run 2 | pass | fail |" in text and not ok, text)

# ---- the model: in the record, and found ----------------------------------------------------------------------------------------------------------------
own = json.loads((REPO / "robots" / "duck" / "profile.json").read_text())
own.setdefault("variants", {}).setdefault("sim", {})["models"] = {"local_controller": {"sha256": "8" * 64}}
(tmp / "with-model.json").write_text(json.dumps(own))
check("an evaluation records which model a profile names, and none when it names none", evaluation_run.models_of(tmp / "with-model.json") == {"local_controller": "8" * 64}
      and evaluation_run.models_of(REPO / "robots" / "nxt-shooterbot" / "profile.json") == {})
(tmp / "models").mkdir()
inst = privatehost.installation_for(REPO, [("nxt-shooterbot", "mujoco")], URL, tmp / "w", tmp / "data", models=tmp / "models")
(tmp / "i.json").write_text(json.dumps(inst))
check("an evaluation's installation names the machine's models folder when that is kept apart", installation.load(tmp / "i.json").models == tmp / "models", inst)
check("... and no key when it is the default", "models" not in privatehost.installation_for(REPO, [("nxt-shooterbot", "mujoco")], URL, tmp / "w", tmp / "data"))

# ---- the duck's sets -----------------------------------------------------------------------------------------------------------------------------------
sets = {n: dataset.load(REPO / "datasets" / f"{n}.json", REPO) for n in ("duck-avoidance-select", "duck-avoidance-choose", "duck-avoidance-hold")}
scenes = {n: {(i.challenge, s) for i in d.items for s in i.seeds} for n, d in sets.items()}
check("the three sets have 33, 40 and 30 scenes", [len(v) for v in scenes.values()] == [33, 40, 30], {n: len(v) for n, v in scenes.items()})
sealed = {(i.challenge, s) for n in ("milestone-a-sealed", "milestone-a-sealed-2") for i in dataset.load(REPO / "datasets" / f"{n}.json", REPO).items for s in i.seeds}
names = list(scenes)
check("no two share a scene, and none has a sealed one", all(not scenes[a] & scenes[b] for i, a in enumerate(names) for b in names[i + 1:]) and all(not v & sealed for v in scenes.values()))
check("every item is the duck's with the noise on; hold plays each scene three times", all(i.robot == "duck" and i.depth_impairment for d in sets.values() for i in d.items)
      and all(i.runs_per_seed == 3 for i in sets["duck-avoidance-hold"].items))

print("test_evaluation_repeats FAIL" if failures else "test_evaluation_repeats PASS")
raise SystemExit(1 if failures else 0)
