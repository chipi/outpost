"""`outpost-runner evaluation run` (outpost_runner.evaluation_run, RFC-0045 Amendment 1): the load guard (refused 75 above the limit, nothing started), the lock, the arm's record (commit, a tree that is
clean or not with an untracked file counted, the profiles' checksums), the tags of each run, the verdicts with the missing ones apart, every URL and installation a child is given
the private service's and never 8050, an evaluation interrupted keeps what it had. The courses are stood in for by a function that writes result.json files: no simulator, no private service
(that is test_private_host.py). Run: cd libs/runner && uv run python tests/test_evaluation_run.py"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from datetime import datetime
from pathlib import Path

from outpost_runner import dataset, evaluation_run, privatehost

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="evaluation-run-"))
ds = dataset.load(REPO / "datasets" / "profile-check.json")
URL = "http://127.0.0.1:43111"
PAIRS = sorted({(i.robot, i.env) for i in ds.items})
installed = tmp / "installation.json"
installed.write_text(json.dumps(privatehost.installation_for(REPO, PAIRS, URL, tmp / "w", tmp / "data")))
host = types.SimpleNamespace(url=URL, installation=installed, env=lambda: {"OUTPOST_INSTALLATION": str(installed)}, tmp=tmp, leaked=[])

# ---- the small parts ----------------------------------------------------------------------------------------------------------------------------
check("seeds are played as runs of consecutive ones, one bring-up each", evaluation_run.seed_groups([1, 2, 3, 6, 7, 9]) == [(1, 3), (6, 2), (9, 1)] and evaluation_run.seed_groups([4]) == [(4, 1)])
check("an evaluation's id is the time and the label's words", evaluation_run.evaluation_id("Before the profile change!", datetime(2026, 12, 16, 11, 30, 5)) == "20261216-113005-before-the-profile-change"
      and evaluation_run.evaluation_id(None, datetime(2026, 12, 16, 11, 30, 5)) == "20261216-113005")
item = next(i for i in ds.items if i.id == "nxt-ch4")
argv = evaluation_run.challenge_argv(item, 1, 6, URL, tmp / "data", tmp / "out", "evaluation:p/nxt-ch4")
flag = dict(zip(argv[5::2], argv[6::2]))
check("an item is the course's own command with the private service, the robot, its environment and the tag", argv[3:5] == ["challenge", "4"] and flag["--host-service"] == URL
      and flag["--robot"] == "nxt-shooterbot" and flag["--environment"] == "mujoco" and flag["--tag"] == "evaluation:p/nxt-ch4" and flag["--runs"] == "6" and flag["--seed"] == "1", argv)
check("a row with no verdict (`pass` null) is `no_verdict`", [evaluation_run.verdict_of({"pass": v}) for v in (True, False, None)] == ["pass", "fail", "no_verdict"])

# ---- the checkout's identity ---------------------------------------------------------------------------------------------------------------------
arm = tmp / "arm"
arm.mkdir()
for args in (("init", "-q"), ("commit", "-q", "--allow-empty", "-m", "x")):
    subprocess.run(["git", "-C", str(arm), "-c", "user.name=t", "-c", "user.email=t@e.com", *args], check=True, capture_output=True)
head = subprocess.run(["git", "-C", str(arm), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
clean = evaluation_run.checkout_state(arm)
check("a clean checkout: its commit, not dirty", clean["commit"] == head and clean["dirty"] is False and clean["changed"] == [], clean)
(arm / "scratch.txt").write_text("not tracked")
dirty = evaluation_run.checkout_state(arm)
check("an untracked file makes the tree not clean, and is named", dirty["dirty"] is True and dirty["changed"] == ["scratch.txt"] and dirty["changed_count"] == 1, dirty)
(arm / ".gitignore").write_text("*.log\n")
subprocess.run(["git", "-C", str(arm), "add", ".gitignore"], check=True)
(arm / "x.log").write_text("ignored")
check("an ignored file is not a change", evaluation_run.checkout_state(arm)["changed"] == [".gitignore", "scratch.txt"] and "x.log" not in str(evaluation_run.checkout_state(arm)))

# ---- an evaluation, the courses stood in for ------------------------------------------------------------------------------------------------------------
calls = []


def course(argv, env, log, timeout):
    """The course's rows for the seeds asked: seed 1 passes (error 0.1), seed 2 fails (0.5), seed 3 has no verdict, seed 4 has no row at all."""
    f = dict(zip(argv[5::2], argv[6::2]))
    calls.append((argv, env))
    out = Path(f["--out"])
    for seed in range(int(f["--seed"]), int(f["--seed"]) + int(f["--runs"])):
        if seed == 4:
            continue
        row = {"challenge": argv[4], "seed": seed, "scene": f"ch{argv[4]}-s{seed}", "run": f"{f['--robot']}/ch{argv[4]}-s{seed}/run-x", "pass": {1: True, 2: False, 3: None}.get(seed, True),
               "failed": ["too far"] if seed == 2 else [], "no_verdict": "rtf_low" if seed == 3 else None, "error_m": {1: 0.1, 2: 0.5}.get(seed), "status": "reached", "rtf": 1.0,
               "build": {"id": "brain@x+sim@y"}}
        d = out / row["scene"] / "run-x"
        d.mkdir(parents=True, exist_ok=True)
        (d / "result.json").write_text(json.dumps(row))
    return 0


loads = iter([1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0])
seen_check = []
doc = evaluation_run.run_evaluation(ds, arm, tmp / "evaluations", host, tmp / "data", "a test", only={"nxt-ch1", "duck-ch2"}, seed_limit=4, child=course, load=lambda: next(loads),
                        guard_load=lambda: 1.0,
                        check=lambda a, i: seen_check.append((a, i)) or {"rc": 0, "text": "HOST-CHECK PASS"}, now=lambda: datetime(2026, 12, 16, 11, 30, 5))
saved = json.loads((tmp / "evaluations" / doc["id"] / "evaluation.json").read_text())
check("evaluation.json is written, as returned, under <out>/<evaluation id>/", saved == doc and doc["id"] == "20261216-113005-a-test" and doc["state"] == "complete", doc["id"])
check("it records the dataset by name, rev and the file's sha256, and the selection", doc["dataset"]["sha256"] == ds.sha256 and doc["dataset"]["rev"] == ds.rev
      and doc["selection"] == {"only": ["duck-ch2", "nxt-ch1"], "seeds": 4})
check("it records the arm's commit and whether its tree is clean, and this runner's checkout", doc["arm"]["commit"] == head and doc["arm"]["dirty"] is True
      and doc["arm"]["runner"]["path"] == str(REPO), doc["arm"])
profile = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
check("it records each robot's profile by its checksum and file, from the arm's registration", set(doc["arm"]["profiles"]) == {"duck", "nxt-shooterbot"}
      and len(doc["arm"]["profiles"]["nxt-shooterbot"]["checksum"]) >= 16 and doc["arm"]["profiles"]["nxt-shooterbot"]["path"].endswith("robots/nxt-shooterbot/profile.json"), doc["arm"]["profiles"])
check("the simulator check runs once, for the duck's item, over the evaluation's installation", seen_check == [(arm, installed)] and doc["arm"]["check"]["rc"] == 0, seen_check)
check("the load is recorded at the start and at each item", doc["load"] == {"start": 1.0} and [(i["load_start"], i["load_end"]) for i in doc["items"]] == [(1.5, 2.0), (2.5, 3.0)],
      (doc["load"], [(i["load_start"], i["load_end"]) for i in doc["items"]]))
duck = next(i for i in doc["items"] if i["id"] == "duck-ch2")
check("an item's runs are tagged evaluation:<evaluation id>/<item>/<seed>", [r["tag"] for r in duck["runs"]] == [f"evaluation:{doc['id']}/duck-ch2/{s}" for s in (1, 2, 3, 4)], [r["tag"] for r in duck["runs"]])
check("each run has its verdict, final error and the run's key; a seed with no row is `missing`", [(r["verdict"], r.get("final_error_m")) for r in duck["runs"]]
      == [("pass", 0.1), ("fail", 0.5), ("no_verdict", None), ("missing", None)] and duck["runs"][0]["run"] == "duck/ch2-s1/run-x" and duck["runs"][0]["build"] == "brain@x+sim@y", duck["runs"])
check("the counts, and the band and thin seeds of the dataset", duck["counts"] == {"pass": 1, "fail": 1, "no_verdict": 1, "missing": 1} and duck["band"] == 2 and duck["seeds"] == [1, 2, 3, 4])
check("the selection: only the named items, the first four seeds of each", [i["id"] for i in doc["items"]] == ["duck-ch2", "nxt-ch1"] and all(i["seeds"] == [1, 2, 3, 4] for i in doc["items"]))
check("every course was given the private service's URL and installation, and nothing names 8050",
      all(dict(zip(a[5::2], a[6::2]))["--host-service"] == URL and e["OUTPOST_INSTALLATION"] == str(installed) for a, e in calls) and "8050" not in json.dumps([[a, e] for a, e in calls]), calls[0])
check("the data folder of the runs is the one given", all(dict(zip(a[5::2], a[6::2]))["--data"] == str(tmp / "data") for a, e in calls))
check("the summary line says what was played", "duck-ch2: 1 passed, 1 failed, 1 no verdict, 1 missing of 4" in evaluation_run.summary(doc), evaluation_run.summary(doc))
# a run the lag guard gave no verdict (challenge.lagged: the navigator decided on a state older than the profile's limit) reads as `rtf_low` does: no verdict, its reason and the lag kept
lagrow = {"challenge": "1", "seed": 7, "scene": "ch1-s7", "run": "duck/ch1-s7/run-x", "pass": None, "failed": ["stopped_by_guardrail: the state stream has been silent for 3.2 s, past 3 s"],
          "no_verdict": "lag: the state was 14.05 s old at a decision, past 3 s", "status": "stopped_by_guardrail", "rtf": 1.0, "error_m": 2.1,
          "lag": {"state_age_max_s": 14.05, "at_t": 17.4, "ticks": 184, "limit_s": 3.0}, "build": {"id": "b"}}
lagged = evaluation_run.run_record(7, "evaluation:x/duck-ch1", lagrow)
check("a run with no verdict `lag` is a no_verdict run in the evaluation, with its reason, its rtf and how old the state got",
      lagged["verdict"] == "no_verdict" and lagged["no_verdict"].startswith("lag: ") and lagged["rtf"] == 1.0 and lagged["lag_s"] == 14.05, lagged)
check("... a run with no lag recorded has none", evaluation_run.run_record(1, "t", {**lagrow, "pass": True, "no_verdict": None, "lag": None})["lag_s"] is None)


# ---- a goal item is played by evaluation_goal, with the evaluation's private service, its data folder and a tag; a challenge item still by the course -------------------------------------------
gfile = tmp / "goal-ds.json"
gfile.write_text(json.dumps({"dataset": "g", "rev": 1, "items": [
    {"id": "nxt-gap", "robot": "nxt-shooterbot", "env": "mujoco", "start": [-0.4, 2.3, 1.5708], "goal": {"x": 1.0, "y": 2.0, "within_s": 150}, "map": "prior", "repeats": 3, "band": 1},
    {"id": "nxt-ch1", "robot": "nxt-shooterbot", "env": "mujoco", "challenge": 1, "seeds": [1, 2], "band": 1}]}))
gds = dataset.load(gfile)
played = []


def goal_player(it, pid, host_, data, folder, seeds, load=None, **kw):
    played.append((it.id, pid, host_.url, data, folder, list(seeds)))
    runs = [{"seed": n, "tag": f"evaluation:{pid}/{it.id}/{n}", "run": f"k{n}", "verdict": v, "final_error_m": 0.1 * n, "state": "reached"} for n, v in zip(seeds, ("pass", "refused", "fail"))]
    return {"id": it.id, "kind": "goal", "robot": it.robot, "env": it.env, "challenge": None, "seeds": list(seeds), "band": it.band, "thin": [], "tag": f"evaluation:{pid}/{it.id}",
            "load_start": load(), "load_end": load(), "runs": runs, "counts": {"pass": 1, "fail": 1, "no_verdict": 0, "missing": 0, "refused": 1}}


gdoc = evaluation_run.run_evaluation(gds, arm, tmp / "passes4", host, tmp / "data", "goals", child=course, load=lambda: 1.0, check=lambda a, i: None, goal=goal_player,
                         now=lambda: datetime(2026, 12, 16, 13, 0, 0))
check("a goal item is played by the goal player with the evaluation id, the private service, the data folder, its own folder and its repeats as seeds",
      played == [("nxt-gap", "20261216-130000-goals", URL, tmp / "data", tmp / "passes4" / "20261216-130000-goals" / "nxt-gap", [1, 2, 3])], played)
check("a challenge item of the same evaluation still goes to the course", len(calls) > 0 and calls[-1][0][3:5] == ["challenge", "1"] and [i["id"] for i in gdoc["items"]] == ["nxt-gap", "nxt-ch1"])
check("evaluation.json keeps the goal item's record with its kind and the refused count", json.loads((tmp / "passes4" / gdoc["id"] / "evaluation.json").read_text())["items"][0]["counts"]["refused"] == 1)
check("the summary says reached, refused and failed of a goal item", "nxt-gap: 1 reached, 1 refused, 1 failed" in evaluation_run.summary(gdoc), evaluation_run.summary(gdoc))
sel = evaluation_run.run_evaluation(gds, arm, tmp / "passes5", host, tmp / "data", "cut", only={"nxt-gap"}, seed_limit=1, child=course, load=lambda: 1.0, check=lambda a, i: None, goal=goal_player,
                        now=lambda: datetime(2026, 12, 16, 13, 5, 0))
check("--seeds cuts a goal item's repeats too", played[-1][-1] == [1] and sel["items"][0]["seeds"] == [1], played[-1])
# ---- the load guard: a seed is judged only if the machine was quiet before it and during it (RFC-0045 Amendment 1 item 4) -------------------------------------------------
import threading    # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.slept = 0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s
        self.slept += 1


def guarded(reader, label, child=course, hour=14):
    clock = FakeClock()
    d = evaluation_run.run_evaluation(ds, arm, tmp / "passesL", host, tmp / "data", label, only={"nxt-ch1"}, seed_limit=2, child=child, load=lambda: 1.0, check=lambda a, i: None,
                          now=lambda: datetime(2026, 12, 17, hour, 0, 0), guard_load=reader, sample_s=0.001)
    return d, d["items"][0], clock


# 3. the load rises during the seed: its peak is recorded and the verdicts stand
state = {"v": 1.0}
rose = threading.Event()


def reader():
    v = state["v"]
    if v >= 8.0:
        rose.set()
    return v


def spikes(argv, env, log, timeout):
    state["v"] = 15.0
    rose.wait(5)
    r = course(argv, env, log, timeout)
    state["v"] = 1.0
    return r


d, it, clk = guarded(reader, "peak", child=spikes, hour=16)
check("a seed whose load rose to 15 keeps its verdict, with `load_peak` 15 recorded and nothing set aside",
      [(r["verdict"], r["no_verdict"], r["load_peak"]) for r in it["runs"]] == [("pass", None, 15.0), ("fail", None, 15.0)] and not any("verdict_under_load" in r for r in it["runs"]), it["runs"])
check("the item's load_peak is the highest of its seeds'", it["load_peak"] == 15.0 and it["counts"]["pass"] == 1 and it["counts"]["fail"] == 1, (it["load_peak"], it["counts"]))
state["v"] = 1.0
d, it, clk = guarded(lambda: 2.5, "calm", hour=17)
check("a quiet seed keeps its verdict and records the peak", [(r["verdict"], r["load_peak"]) for r in it["runs"]] == [("pass", 2.5), ("fail", 2.5)] and it["load_peak"] == 2.5
      and "verdict_under_load" not in it["runs"][0], it["runs"])

# 4. the operator's decision (2026-12-20): no load limit. At a load of 12 every seed runs and keeps its verdict; the load is only recorded
n_before = len(calls)
d, it, clk = guarded(lambda: 12.0, "high", hour=18)
check("at a load of 12 the evaluation starts, runs every seed and keeps each verdict, none set aside for load",
      len(calls) == n_before + 1 and [r["verdict"] for r in it["runs"]] == ["pass", "fail"] and not any(r.get("no_verdict") == "load" for r in it["runs"])
      and it["counts"] == {"pass": 1, "fail": 1, "no_verdict": 0, "missing": 0}, (it["counts"], it["runs"]))
check("... and the load is in the record: the start, each run's peak, the item's", d["load"]["start"] == 1.0 and [r["load_peak"] for r in it["runs"]] == [12.0, 12.0] and it["load_peak"] == 12.0
      and "load_start" in it and "load_end" in it, (d["load"], it["runs"]))

# ---- interrupted: what had run stays -----------------------------------------------------------------------------------------------------------
n = [0]


def breaks(argv, env, log, timeout):
    n[0] += 1
    if n[0] == 2:
        raise KeyboardInterrupt()
    return course(argv, env, log, timeout)


try:
    evaluation_run.run_evaluation(ds, arm, tmp / "passes2", host, tmp / "data", "cut", only={"nxt-ch1", "duck-ch2"}, seed_limit=2, child=breaks, load=lambda: 1.0, check=lambda a, i: None,
                      now=lambda: datetime(2026, 12, 16, 12, 0, 0))
except KeyboardInterrupt:
    pass
cut = json.loads((tmp / "passes2" / "20261216-120000-cut" / "evaluation.json").read_text())
check("an evaluation interrupted is saved as `interrupted` with the items it had finished", cut["state"] == "interrupted" and [i["id"] for i in cut["items"]] == ["duck-ch2"] and "ended" in cut, cut["state"])
try:
    evaluation_run.run_evaluation(ds, arm, tmp / "passes3", host, tmp / "data", only={"nope"}, child=course, load=lambda: 1.0, check=lambda a, i: None)
    named = None
except evaluation_run.Refused as e:
    named = str(e)
check("--only that names no item is refused", named is not None and "nope" in named, named)

# ---- the lock: refused before anything is started ------------------------------------------------------------------------
def main_with(argv, env, started, host_cls=None):
    real = (evaluation_run.PrivateHost, os.environ.copy())

    def never(*a, **k):
        started.append(a)
        raise AssertionError("a private host service was started")
    evaluation_run.PrivateHost = host_cls or never
    os.environ.update(env)
    try:
        old = sys.argv
        sys.argv = ["outpost-runner evaluation run", *argv]
        try:
            return evaluation_run.main()
        finally:
            sys.argv = old
    finally:
        evaluation_run.PrivateHost = real[0]
        os.environ.clear()
        os.environ.update(real[1])


from outpost_host import lock      # noqa: E402

loadfile = tmp / "loadavg"
loadfile.write_text("12.50 10.00 9.00 1/100 1\n")
common = ["profile-check", "--arm", str(REPO), "--data", str(tmp / "data"), "--only", "nxt-ch1"]
started: list = []
code = main_with(common, {"LOADAVG_FILE": str(loadfile), lock.HELD: ""}, started)
check("main without the simulator lock held: exit 2, nothing started", code == 2 and not started, code)
code = main_with(["profile-check", "--arm", str(tmp / "nowhere"), "--data", str(tmp / "data")], {lock.HELD: lock.path(), "LOADAVG_FILE": str(loadfile)}, started)
check("main with an arm that is not a checkout of this dataset: exit 2", code == 2 and not started, code)
code = main_with(["nope", "--arm", str(REPO), "--data", str(tmp / "data")], {lock.HELD: lock.path()}, started)
check("main with a dataset that does not exist: exit 2", code == 2 and not started, code)

# ---- where the record goes: <data>/evaluations/<evaluation id>/, the data folder from --data, $OBSERVATORY_DATA or the installation's `data` ----------
def resolved(flag, inst, env=None):
    real = os.environ.copy()
    os.environ.pop("OBSERVATORY_DATA", None)
    f = tmp / "cli-installation.json"
    if inst is not None:
        f.write_text(json.dumps({"installation": 1, **inst}))
    os.environ["OUTPOST_INSTALLATION"] = str(f if inst is not None else tmp / "no-installation.json")
    os.environ.update(env or {})
    try:
        return evaluation_run.resolve_data(flag)
    except evaluation_run.Refused as e:
        return e
    finally:
        os.environ.clear()
        os.environ.update(real)


check("the record's folder is <data>/evaluations", evaluation_run.evaluations_folder(tmp / "d") == tmp / "d" / "evaluations")
check("--data unset: the installation's data", resolved(None, {"data": str(tmp / "d")}) == tmp / "d")
check("--data unset: $OBSERVATORY_DATA over the installation's data", resolved(None, {"data": str(tmp / "d")}, {"OBSERVATORY_DATA": str(tmp / "e")}) == tmp / "e")
check("--data given wins over both", resolved(tmp / "flag", {"data": str(tmp / "d")}, {"OBSERVATORY_DATA": str(tmp / "e")}) == tmp / "flag")
r = resolved(None, {})
check("no data anywhere: refused, naming the three places", isinstance(r, evaluation_run.Refused) and all(w in str(r) for w in ("--data", "OBSERVATORY_DATA", "installation")), r)
check("no installation file and no variable: refused", isinstance(resolved(None, None), evaluation_run.Refused))
check("the private installation's data is the one given to it, not a place for the record", json.loads(installed.read_text())["data"] == str(tmp / "data"))

seen = {}


class FakeHost:
    url, tmp, leaked, installation = URL, tmp, [], installed

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_run(ds_, arm_, out_, host_, data_, *a, **k):
    seen["out"], seen["data"] = out_, data_
    return {"id": "e1", "dataset": {"name": ds_.name, "rev": ds_.rev}, "arm": {"commit": "a" * 40, "dirty": False}, "load": {"start": 1.0}, "items": []}


real_run = evaluation_run.run_evaluation
evaluation_run.run_evaluation = fake_run
loadfile.write_text("0.50 0.50 0.50 1/100 1\n")
try:
    code = main_with(["profile-check", "--arm", str(REPO), "--data", str(tmp / "data2")], {lock.HELD: lock.path(), "LOADAVG_FILE": str(loadfile)}, started, FakeHost)
finally:
    evaluation_run.run_evaluation = real_run
check("main hands the evaluation <data>/evaluations as the place of the record, and the data as the runs'", seen.get("out") == tmp / "data2" / "evaluations" and seen.get("data") == tmp / "data2", (code, seen))

loadfile.write_text("12.50 10.00 9.00 1/100 1\n")
evaluation_run.run_evaluation = fake_run
seen.clear()
try:
    code = main_with(["profile-check", "--arm", str(REPO), "--data", str(tmp / "data3")], {lock.HELD: lock.path(), "LOADAVG_FILE": str(loadfile)}, started, FakeHost)
finally:
    evaluation_run.run_evaluation = real_run
check("main at a 1-minute load of 12.5 starts the evaluation (it was refused 75 above 8)", code == 0 and seen.get("data") == tmp / "data3", (code, seen))
for flag in (["--load-max", "16"], ["--load-wait-s", "60"]):
    seen.clear()
    code = main_with(["profile-check", "--arm", str(REPO), "--data", str(tmp / "data3"), *flag], {lock.HELD: lock.path()}, started, FakeHost)
    check(f"{flag[0]} is refused, exit 2, nothing started", code == 2 and not seen, (code, seen))

# the summary lists each failed run with its lag beside the load: a high lag under the limit is how the threshold is found too loose
sumdoc = {"id": "e9", "dataset": {"name": "d", "rev": 1}, "arm": {"commit": "a" * 40, "dirty": False}, "load": {"start": 2.0},
          "items": [{"id": "duck-ch1", "seeds": [1, 2, 3], "counts": {"pass": 1, "fail": 1, "no_verdict": 1, "missing": 0}, "load_start": 2.0, "load_end": 9.0, "load_peak": 14.5,
                     "runs": [{"seed": 1, "verdict": "pass", "load_peak": 3.0, "lag_s": 0.06, "lag_limit_s": 3.0},
                              {"seed": 2, "verdict": "fail", "failed": ["contact: jaw on box"], "load_peak": 14.5, "lag_s": 2.4, "lag_limit_s": 3.0},
                              {"seed": 3, "verdict": "no_verdict", "no_verdict": "lag: the state was 5.046 s old at a decision, past 3 s", "load_peak": 14.5, "lag_s": 5.046, "lag_limit_s": 3.0}]}]}
text = evaluation_run.summary(sumdoc)
check("the summary names a failed run with its lag against the limit and its load peak", "seed 2 fail: lag 2.4 s of 3, load peak 14.5: contact: jaw on box" in text, text)
check("... and a run the lag guard set aside, and no passing run", "seed 3 no verdict: lag 5.046 s of 3, load peak 14.5: lag:" in text and "seed 1" not in text and "for load" not in text, text)

shutil.rmtree(tmp, True)
print("test_evaluation_run FAIL" if failures else "test_evaluation_run PASS")
raise SystemExit(1 if failures else 0)
