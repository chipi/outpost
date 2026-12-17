"""`outpost-runner pass run` (outpost_runner.pass_run, RFC-0045 Amendment 1): the load guard (refused 75 above the limit, nothing started), the lock, the arm's record (commit, a tree that is
clean or not with an untracked file counted, the profiles' checksums), the tags of each run, the verdicts with the missing ones apart, every URL and installation a child is given
the private service's and never 8050, a pass interrupted keeps what it had. The courses are stood in for by a function that writes result.json files: no simulator, no private service
(that is test_private_host.py). Run: cd libs/runner && uv run python tests/test_pass_run.py"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from datetime import datetime
from pathlib import Path

from outpost_runner import dataset, pass_run, privatehost

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="pass-run-"))
ds = dataset.load(REPO / "datasets" / "profile-check.json")
URL = "http://127.0.0.1:43111"
PAIRS = sorted({(i.robot, i.env) for i in ds.items})
installed = tmp / "installation.json"
installed.write_text(json.dumps(privatehost.installation_for(REPO, PAIRS, URL, tmp / "w", tmp / "data")))
host = types.SimpleNamespace(url=URL, installation=installed, env=lambda: {"OUTPOST_INSTALLATION": str(installed)}, tmp=tmp, leaked=[])

# ---- the small parts ----------------------------------------------------------------------------------------------------------------------------
check("seeds are played as runs of consecutive ones, one bring-up each", pass_run.seed_groups([1, 2, 3, 6, 7, 9]) == [(1, 3), (6, 2), (9, 1)] and pass_run.seed_groups([4]) == [(4, 1)])
check("a pass's id is the time and the label's words", pass_run.pass_id("Before the profile change!", datetime(2026, 12, 16, 11, 30, 5)) == "20261216-113005-before-the-profile-change"
      and pass_run.pass_id(None, datetime(2026, 12, 16, 11, 30, 5)) == "20261216-113005")
item = next(i for i in ds.items if i.id == "nxt-ch4")
argv = pass_run.challenge_argv(item, 1, 6, URL, tmp / "data", tmp / "out", "pass:p/nxt-ch4")
flag = dict(zip(argv[5::2], argv[6::2]))
check("an item is the course's own command with the private service, the robot, its environment and the tag", argv[3:5] == ["challenge", "4"] and flag["--host-service"] == URL
      and flag["--robot"] == "nxt-shooterbot" and flag["--environment"] == "mujoco" and flag["--tag"] == "pass:p/nxt-ch4" and flag["--runs"] == "6" and flag["--seed"] == "1", argv)
check("a row with no verdict (`pass` null) is `no_verdict`", [pass_run.verdict_of({"pass": v}) for v in (True, False, None)] == ["pass", "fail", "no_verdict"])

# ---- the checkout's identity ---------------------------------------------------------------------------------------------------------------------
arm = tmp / "arm"
arm.mkdir()
for args in (("init", "-q"), ("commit", "-q", "--allow-empty", "-m", "x")):
    subprocess.run(["git", "-C", str(arm), "-c", "user.name=t", "-c", "user.email=t@e.com", *args], check=True, capture_output=True)
head = subprocess.run(["git", "-C", str(arm), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
clean = pass_run.checkout_state(arm)
check("a clean checkout: its commit, not dirty", clean["commit"] == head and clean["dirty"] is False and clean["changed"] == [], clean)
(arm / "scratch.txt").write_text("not tracked")
dirty = pass_run.checkout_state(arm)
check("an untracked file makes the tree not clean, and is named", dirty["dirty"] is True and dirty["changed"] == ["scratch.txt"] and dirty["changed_count"] == 1, dirty)
(arm / ".gitignore").write_text("*.log\n")
subprocess.run(["git", "-C", str(arm), "add", ".gitignore"], check=True)
(arm / "x.log").write_text("ignored")
check("an ignored file is not a change", pass_run.checkout_state(arm)["changed"] == [".gitignore", "scratch.txt"] and "x.log" not in str(pass_run.checkout_state(arm)))

# ---- a pass, the courses stood in for ------------------------------------------------------------------------------------------------------------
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
doc = pass_run.run_pass(ds, arm, tmp / "passes", host, tmp / "data", 8.0, "a test", only={"nxt-ch1", "duck-ch2"}, seed_limit=4, child=course, load=lambda: next(loads),
                        guard_load=lambda: 1.0,
                        check=lambda a, i: seen_check.append((a, i)) or {"rc": 0, "text": "HOST-CHECK PASS"}, now=lambda: datetime(2026, 12, 16, 11, 30, 5))
saved = json.loads((tmp / "passes" / doc["id"] / "pass.json").read_text())
check("pass.json is written, as returned, under <out>/<pass id>/", saved == doc and doc["id"] == "20261216-113005-a-test" and doc["state"] == "complete", doc["id"])
check("it records the dataset by name, rev and the file's sha256, and the selection", doc["dataset"]["sha256"] == ds.sha256 and doc["dataset"]["rev"] == ds.rev
      and doc["selection"] == {"only": ["duck-ch2", "nxt-ch1"], "seeds": 4})
check("it records the arm's commit and whether its tree is clean, and this runner's checkout", doc["arm"]["commit"] == head and doc["arm"]["dirty"] is True
      and doc["arm"]["runner"]["path"] == str(REPO), doc["arm"])
profile = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
check("it records each robot's profile by its checksum and file, from the arm's registration", set(doc["arm"]["profiles"]) == {"duck", "nxt-shooterbot"}
      and len(doc["arm"]["profiles"]["nxt-shooterbot"]["checksum"]) >= 16 and doc["arm"]["profiles"]["nxt-shooterbot"]["path"].endswith("robots/nxt-shooterbot/profile.json"), doc["arm"]["profiles"])
check("the simulator check runs once, for the duck's item, over the pass's installation", seen_check == [(arm, installed)] and doc["arm"]["check"]["rc"] == 0, seen_check)
check("the load is recorded at the start and at each item", doc["load"] == {"limit": 8.0, "start": 1.0, "wait_s": 600.0} and [(i["load_start"], i["load_end"]) for i in doc["items"]] == [(1.5, 2.0), (2.5, 3.0)],
      (doc["load"], [(i["load_start"], i["load_end"]) for i in doc["items"]]))
duck = next(i for i in doc["items"] if i["id"] == "duck-ch2")
check("an item's runs are tagged pass:<pass id>/<item>/<seed>", [r["tag"] for r in duck["runs"]] == [f"pass:{doc['id']}/duck-ch2/{s}" for s in (1, 2, 3, 4)], [r["tag"] for r in duck["runs"]])
check("each run has its verdict, final error and the run's key; a seed with no row is `missing`", [(r["verdict"], r.get("final_error_m")) for r in duck["runs"]]
      == [("pass", 0.1), ("fail", 0.5), ("no_verdict", None), ("missing", None)] and duck["runs"][0]["run"] == "duck/ch2-s1/run-x" and duck["runs"][0]["build"] == "brain@x+sim@y", duck["runs"])
check("the counts, and the band and thin seeds of the dataset", duck["counts"] == {"pass": 1, "fail": 1, "no_verdict": 1, "missing": 1} and duck["band"] == 2 and duck["seeds"] == [1, 2, 3, 4])
check("the selection: only the named items, the first four seeds of each", [i["id"] for i in doc["items"]] == ["duck-ch2", "nxt-ch1"] and all(i["seeds"] == [1, 2, 3, 4] for i in doc["items"]))
check("every course was given the private service's URL and installation, and nothing names 8050",
      all(dict(zip(a[5::2], a[6::2]))["--host-service"] == URL and e["OUTPOST_INSTALLATION"] == str(installed) for a, e in calls) and "8050" not in json.dumps([[a, e] for a, e in calls]), calls[0])
check("the data folder of the runs is the one given", all(dict(zip(a[5::2], a[6::2]))["--data"] == str(tmp / "data") for a, e in calls))
check("the summary line says what was played", "duck-ch2: 1 passed, 1 failed, 1 no verdict, 1 missing of 4" in pass_run.summary(doc), pass_run.summary(doc))


# ---- a goal item is played by pass_goal, with the pass's private service, its data folder and a tag; a challenge item still by the course -------------------------------------------
gfile = tmp / "goal-ds.json"
gfile.write_text(json.dumps({"dataset": "g", "rev": 1, "items": [
    {"id": "nxt-gap", "robot": "nxt-shooterbot", "env": "mujoco", "start": [-0.4, 2.3, 1.5708], "goal": {"x": 1.0, "y": 2.0, "within_s": 150}, "map": "prior", "repeats": 3, "band": 1},
    {"id": "nxt-ch1", "robot": "nxt-shooterbot", "env": "mujoco", "challenge": 1, "seeds": [1, 2], "band": 1}]}))
gds = dataset.load(gfile)
played = []


def goal_player(it, pid, host_, data, folder, seeds, load=None, **kw):
    played.append((it.id, pid, host_.url, data, folder, list(seeds)))
    runs = [{"seed": n, "tag": f"pass:{pid}/{it.id}/{n}", "run": f"k{n}", "verdict": v, "final_error_m": 0.1 * n, "state": "reached"} for n, v in zip(seeds, ("pass", "refused", "fail"))]
    return {"id": it.id, "kind": "goal", "robot": it.robot, "env": it.env, "challenge": None, "seeds": list(seeds), "band": it.band, "thin": [], "tag": f"pass:{pid}/{it.id}",
            "load_start": load(), "load_end": load(), "runs": runs, "counts": {"pass": 1, "fail": 1, "no_verdict": 0, "missing": 0, "refused": 1}}


gdoc = pass_run.run_pass(gds, arm, tmp / "passes4", host, tmp / "data", 8.0, "goals", child=course, load=lambda: 1.0, check=lambda a, i: None, goal=goal_player,
                         now=lambda: datetime(2026, 12, 16, 13, 0, 0))
check("a goal item is played by the goal player with the pass id, the private service, the data folder, its own folder and its repeats as seeds",
      played == [("nxt-gap", "20261216-130000-goals", URL, tmp / "data", tmp / "passes4" / "20261216-130000-goals" / "nxt-gap", [1, 2, 3])], played)
check("a challenge item of the same pass still goes to the course", len(calls) > 0 and calls[-1][0][3:5] == ["challenge", "1"] and [i["id"] for i in gdoc["items"]] == ["nxt-gap", "nxt-ch1"])
check("pass.json keeps the goal item's record with its kind and the refused count", json.loads((tmp / "passes4" / gdoc["id"] / "pass.json").read_text())["items"][0]["counts"]["refused"] == 1)
check("the summary says reached, refused and failed of a goal item", "nxt-gap: 1 reached, 1 refused, 1 failed" in pass_run.summary(gdoc), pass_run.summary(gdoc))
sel = pass_run.run_pass(gds, arm, tmp / "passes5", host, tmp / "data", 8.0, "cut", only={"nxt-gap"}, seed_limit=1, child=course, load=lambda: 1.0, check=lambda a, i: None, goal=goal_player,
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


def guarded(reader, label, child=course, wait_s=20.0, hour=14):
    clock = FakeClock()
    d = pass_run.run_pass(ds, arm, tmp / "passesL", host, tmp / "data", 8.0, label, only={"nxt-ch1"}, seed_limit=2, child=child, load=lambda: 1.0, check=lambda a, i: None,
                          now=lambda: datetime(2026, 12, 17, hour, 0, 0), load_wait_s=wait_s, guard_load=reader, wait_sleep=clock.sleep, wait_clock=clock, sample_s=0.001)
    return d, d["items"][0], clock


# 1. the load is over the limit before the seed: it waits, then runs
script = iter([9.0, 9.0, 3.0])
n_before = len(calls)
d, it, clk = guarded(lambda: next(script, 1.0), "waits")
check("before a seed at a load over the limit, the pass waits for it to drop, then runs the seed", len(calls) == n_before + 1 and clk.slept == 2 and it["runs"][0]["load_wait_s"] == 10.0
      and [r["verdict"] for r in it["runs"]] == ["pass", "fail"], (len(calls) - n_before, clk.slept, it["runs"]))
check("the pass records the wait it will make", d["load"]["wait_s"] == 20.0, d["load"])

# 2. it never drops: the seeds are set aside as no_verdict `load`, the course is not run, the pass goes on
n_before = len(calls)
d, it, clk = guarded(lambda: 12.0, "never", hour=15)
check("a load that does not drop within the wait: the seeds are no_verdict `load`, neither pass nor fail, the course was not started",
      len(calls) == n_before and [(r["verdict"], r["no_verdict"]) for r in it["runs"]] == [("no_verdict", "load")] * 2 and it["counts"] == {"pass": 0, "fail": 0, "no_verdict": 2, "missing": 0}
      and d["state"] == "complete" and "12" in it["runs"][0]["reason"], (it["counts"], it["runs"][0]))

# 3. the load rises during the seed: its peak is recorded and the seed is set aside, its verdict kept beside it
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
check("a seed whose peak reached the limit is no_verdict `load`, its verdict kept as `verdict_under_load`, its `load_peak` recorded",
      [(r["verdict"], r["no_verdict"], r["verdict_under_load"], r["load_peak"]) for r in it["runs"]] == [("no_verdict", "load", "pass", 15.0), ("no_verdict", "load", "fail", 15.0)], it["runs"])
check("the item's load_peak is the highest of its seeds', and the set-aside seeds are not counted as passes or fails", it["load_peak"] == 15.0 and it["counts"]["pass"] == 0 and it["counts"]["fail"] == 0
      and it["counts"]["no_verdict"] == 2, (it["load_peak"], it["counts"]))
state["v"] = 1.0
d, it, clk = guarded(lambda: 2.5, "calm", hour=17)
check("a quiet seed keeps its verdict and records the peak", [(r["verdict"], r["load_peak"]) for r in it["runs"]] == [("pass", 2.5), ("fail", 2.5)] and it["load_peak"] == 2.5
      and "verdict_under_load" not in it["runs"][0], it["runs"])

# ---- interrupted: what had run stays -----------------------------------------------------------------------------------------------------------
n = [0]


def breaks(argv, env, log, timeout):
    n[0] += 1
    if n[0] == 2:
        raise KeyboardInterrupt()
    return course(argv, env, log, timeout)


try:
    pass_run.run_pass(ds, arm, tmp / "passes2", host, tmp / "data", 8.0, "cut", only={"nxt-ch1", "duck-ch2"}, seed_limit=2, child=breaks, load=lambda: 1.0, check=lambda a, i: None,
                      now=lambda: datetime(2026, 12, 16, 12, 0, 0))
except KeyboardInterrupt:
    pass
cut = json.loads((tmp / "passes2" / "20261216-120000-cut" / "pass.json").read_text())
check("a pass interrupted is saved as `interrupted` with the items it had finished", cut["state"] == "interrupted" and [i["id"] for i in cut["items"]] == ["duck-ch2"] and "ended" in cut, cut["state"])
try:
    pass_run.run_pass(ds, arm, tmp / "passes3", host, tmp / "data", 8.0, only={"nope"}, child=course, load=lambda: 1.0, check=lambda a, i: None)
    named = None
except pass_run.Refused as e:
    named = str(e)
check("--only that names no item is refused", named is not None and "nope" in named, named)

# ---- the load guard and the lock: refused before anything is started ------------------------------------------------------------------------
try:
    pass_run.refuse_if_loaded(8.0, load=lambda: 9.5)
    refused = None
except pass_run.Refused as e:
    refused = e
check("above the limit it is refused 75 (EX_TEMPFAIL), saying the load and the limit", refused is not None and refused.code == 75 and "9.5" in str(refused) and "limit 8" in str(refused), refused)
check("under the limit it answers the load", pass_run.refuse_if_loaded(8.0, load=lambda: 3.0) == 3.0)
try:
    pass_run.refuse_if_loaded(8.0, load=lambda: 8.0)
    at = None
except pass_run.Refused as e:
    at = e
check("at the limit it is refused too (the nightly's `below`)", at is not None and at.code == 75)


def main_with(argv, env, started):
    real = (pass_run.PrivateHost, os.environ.copy())

    def never(*a, **k):
        started.append(a)
        raise AssertionError("a private host service was started")
    pass_run.PrivateHost = never
    os.environ.update(env)
    try:
        old = sys.argv
        sys.argv = ["outpost-runner pass run", *argv]
        try:
            return pass_run.main()
        finally:
            sys.argv = old
    finally:
        pass_run.PrivateHost = real[0]
        os.environ.clear()
        os.environ.update(real[1])


from outpost_host import lock      # noqa: E402

loadfile = tmp / "loadavg"
loadfile.write_text("12.50 10.00 9.00 1/100 1\n")
common = ["profile-check", "--arm", str(REPO), "--out", str(tmp / "o"), "--data", str(tmp / "data"), "--only", "nxt-ch1"]
started: list = []
code = main_with(common, {lock.HELD: lock.path(), "LOADAVG_FILE": str(loadfile)}, started)
check("main under the lock at load 12.5: exit 75, no private service started, no pass folder", code == 75 and not started and not (tmp / "o").exists(), (code, started))
code = main_with(common, {"LOADAVG_FILE": str(loadfile), lock.HELD: ""}, started)
check("main without the simulator lock held: exit 2, nothing started", code == 2 and not started, code)
code = main_with(["profile-check", "--arm", str(tmp / "nowhere"), "--out", str(tmp / "o"), "--data", str(tmp / "data")], {lock.HELD: lock.path(), "LOADAVG_FILE": str(loadfile)}, started)
check("main with an arm that is not a checkout of this dataset: exit 2", code == 2 and not started, code)
code = main_with(["nope", "--arm", str(REPO), "--out", str(tmp / "o"), "--data", str(tmp / "data")], {lock.HELD: lock.path()}, started)
check("main with a dataset that does not exist: exit 2", code == 2 and not started, code)

shutil.rmtree(tmp, True)
print("test_pass_run FAIL" if failures else "test_pass_run PASS")
raise SystemExit(1 if failures else 0)
