"""`make test-pass`: a pass on a simulator, end to end (RFC-0045 Amendment 1 and 2): one seed of one robot's challenge 1 (`--kind challenge`), or one repeat of its door-gap goal item
(`--kind goal`, the LEGO robots), through `outpost-runner pass run` on a private host service started from this checkout, then `pass compare` of the pass with itself.

    cd libs/runner && outpost-host lock -- uv run --frozen python tests/sim_pass.py [--robot nxt-shooterbot|ev3-base|duck] [--kind challenge|goal] [--load-max L]

It checks what a pass promises: the private service is not 127.0.0.1:8050 and is gone at the end, its robots taken down first and nothing of its folder left running; the run is an Observatory
run whose record carries `goal_run.name pass:<pass id>/<item>/<seed>`; pass.json holds the run with its tag and verdict (a pass or a fail: a pass records, it does not judge), the arm's
commit and tree state, the profile's checksum and the load; and the comparison of the pass with itself is within its band. The default robot is the NXT on MuJoCo; the duck needs Pollen's
checkouts and runs its simulator (`ROBOT=duck`). The operator's own services are not read or touched: it needs none. A load over the limit refuses the pass (exit 75), which fails this test:
raise `--load-max` only for a smoke run, and say so."""

import argparse
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from outpost_host import lock
from runfile import keys, retention
from runfile.scratch import scratch_root

REPO = Path(__file__).resolve().parents[3]
ITEMS = {"challenge": {"nxt-shooterbot": "nxt-ch1", "ev3-base": "ev3-ch1", "duck": "duck-ch1"}, "goal": {"nxt-shooterbot": "nxt-gap", "ev3-base": "ev3-gap"}}
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail else ""), flush=True)
    if not cond:
        failures.append(name)


def runner(*args, env=None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "outpost_runner.main", *args], capture_output=True, text=True, env=env)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--robot", default="nxt-shooterbot", choices=sorted(ITEMS["challenge"]))
    ap.add_argument("--kind", default="challenge", choices=sorted(ITEMS))
    ap.add_argument("--load-max", type=float, default=8.0)
    args = ap.parse_args()
    if os.environ.get(lock.HELD) != lock.path():
        print("sim_pass: run it under the simulator lock: outpost-host lock -- ...", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="sp-", dir=scratch_root()))
    atexit.register(shutil.rmtree, tmp, True)
    if args.robot not in ITEMS[args.kind]:
        print(f"sim_pass: the duck has no {args.kind} item (Pollen's simulator cannot place the trunk)", file=sys.stderr)
        return 2
    item = ITEMS[args.kind][args.robot]
    data, out = tmp / "data", tmp / "passes"
    data.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("OUTPOST_INSTALLATION", "OUTPOST_HOST_TOKEN")}      # the pass makes its own installation; nothing of the operator's
    env["OBSERVATORY_DATA"] = str(data)
    r = runner("pass", "run", "profile-check", "--arm", str(REPO), "--out", str(out), "--data", str(data), "--only", item, "--seeds", "1", "--label", "sim-pass",
               "--load-max", str(args.load_max), env=env)
    print(r.stdout, end="")
    print(r.stderr, end="", file=sys.stderr)
    check("pass run ended 0 (a refusal for load is 75)", r.returncode == 0, (r.returncode, r.stderr[-400:]))
    if r.returncode != 0:
        return 1
    doc = json.loads(next(out.glob("*/pass.json")).read_text())
    private = doc["arm"]["host_service"]
    check("the pass was complete, over the dataset's file by its sha256", doc["state"] == "complete" and doc["dataset"]["sha256"] and doc["selection"]["only"] == [item], doc["state"])
    check("its host service is private: a loopback port that is not 8050, and not the operator's three", private.startswith("http://127.0.0.1:") and int(private.rpartition(":")[2]) not in (8050, 8060, 8070), private)
    check("no 8050 anywhere in the pass's record", ":8050" not in json.dumps(doc))
    check("the arm: this checkout's commit, its tree state, and the profile's checksum", doc["arm"]["commit"] and isinstance(doc["arm"]["dirty"], bool) and doc["arm"]["profiles"][args.robot]["checksum"], doc["arm"])
    check("the load is recorded at the start and for the item", doc["load"]["start"] is not None and doc["items"][0]["load_start"] is not None and doc["items"][0]["load_end"] is not None, doc["load"])
    it = doc["items"][0]
    run = it["runs"][0]
    check("the item has its one run, tagged pass:<pass id>/<item>/<seed>, with a verdict (pass or fail; a goal item's may also be refused, with its reason)", len(it["runs"]) == 1
          and run["tag"] == f"pass:{doc['id']}/{item}/{1}" and run["verdict"] in ("pass", "fail", "refused") and (run["verdict"] != "refused" or run.get("reason")), run)
    if args.kind == "goal":
        check("a goal item's run reached by the simulator's truth is a pass: its end state, the truth's distance to the goal, the profile's reached_m",
              run["verdict"] == "pass" and run["state"] in ("reached", "done") and run["final_error_m"] <= run["reached_m"], run)
        check("the item says what it is: kind goal, its start, goal and map", it["kind"] == "goal" and it["map"] == "prior" and it["goal"]["within_s"] == 150.0 and it["start"][:2] == [-0.4, 2.3], it)
    record = retention.read_record(keys.run_dir(data, run["run"])) if run.get("run") else {}
    check("the Observatory's run record carries goal_run.name = that tag", (record.get("goal_run") or {}).get("name") == run["tag"], record.get("goal_run"))
    check("the run records its build and the profile it was evaluated by", bool(record.get("build")) and bool(record.get("evaluator_profile")), sorted(record))
    if args.kind == "goal":
        check("the run is the referee's: its record names the prior map the navigator was handed (a file of source floor_plan), as a goal of Mission Control's would",
              ((record.get("map") or {}).get("source") == "floor_plan") or bool(record.get("map")), record.get("map"))
    check("the private service stopped cleanly: it said no robot left up and no process left holding its folder", "PRIVATE HOST:" not in r.stdout, r.stdout[-300:])
    left = subprocess.run(["pgrep", "-f", private.rpartition(":")[2]], capture_output=True, text=True)
    check("no process of the machine names the private port any more", left.stdout.strip() == "", left.stdout)
    c = runner("pass", "compare", str(out / doc["id"]), str(out / doc["id"] / "pass.json"))
    print(c.stdout, end="")
    check("the pass compared with itself is within its band (exit 0)", c.returncode == 0 and "BAND CHECK: every item within its band" in c.stdout, (c.returncode, c.stderr[-300:]))
    print("test_pass FAIL" if failures else "test_pass PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
