"""`make test-evaluation`: an evaluation on a simulator, end to end (RFC-0045 Amendment 1 and 2): one seed of one robot's challenge 1 (`--kind challenge`), or one repeat of its door-gap goal item
(`--kind goal`, the LEGO robots), through `outpost-runner evaluation run` on a private host service started from this checkout, then `evaluation compare` of the evaluation with itself.

    cd libs/runner && outpost-host lock -- uv run --frozen python tests/sim_evaluation.py [--robot nxt-shooterbot|ev3-base|duck] [--kind challenge|goal]
        [--library-profile-version]

`--library-profile-version` runs the same evaluation on a stored version (RFC-0044 step 6b): a scratch installation whose store holds the robot's library profile, byte for byte, as
version 1, and `--profile-version R=1`. It checks that the record names version 1 and the library profile's checksum, so the run's result is the unflagged one's. Either way the test ends with one
`RESULT` line (verdict, final error, the profile's checksum and version, the build id) to compare two runs by.

It checks what an evaluation promises: the private service is not 127.0.0.1:8050 and is gone at the end, its robots taken down first and nothing of its folder left running; the run is an Observatory
run whose record carries `goal_run.name evaluation:<evaluation id>/<item>/<seed>`; evaluation.json holds the run with its tag and verdict (an evaluation or a fail: an evaluation records, it does not judge), the arm's
commit and tree state, the profile's checksum and the load; and the comparison of the evaluation with itself is within its band. The default robot is the NXT on MuJoCo; the duck needs Pollen's
checkouts and runs its simulator (`ROBOT=duck`). The operator's own services are not read or touched: it needs none. There is no load limit (the operator's decision, 2026-12-20): the load is
recorded, and the lag guard decides whether a run has a verdict."""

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
    ap.add_argument("--keep", action="store_true", help="keep the private host service's scratch folder (its logs), and say where it is")
    ap.add_argument("--library-profile-version", action="store_true", help="run on the library profile copied into a scratch store as version 1, named by --profile-version")
    args = ap.parse_args()
    if os.environ.get(lock.HELD) != lock.path():
        print("sim_evaluation: run it under the simulator lock: outpost-host lock -- ...", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="sp-", dir=scratch_root()))
    atexit.register(shutil.rmtree, tmp, True)
    if args.robot not in ITEMS[args.kind]:
        print(f"sim_evaluation: the duck has no {args.kind} item (Pollen's simulator cannot place the trunk)", file=sys.stderr)
        return 2
    item = ITEMS[args.kind][args.robot]
    data = tmp / "data"
    out = data / "evaluations"
    data.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("OUTPOST_INSTALLATION", "OUTPOST_HOST_TOKEN")}      # the evaluation makes its own installation; nothing of the operator's
    env["OBSERVATORY_DATA"] = str(data)
    version = []
    library = REPO / "robots" / args.robot / "profile.json"
    if args.library_profile_version:
        folder = tmp / "state" / "profiles" / args.robot
        folder.mkdir(parents=True)
        shutil.copyfile(library, folder / "1.json")
        (folder / "current").write_text("1\n")
        installed = tmp / "installation.json"
        installed.write_text(json.dumps({"installation": 1, "data": str(data), "index": str(tmp / "index.sqlite"), "state": str(tmp / "state")}))
        env["OUTPOST_INSTALLATION"] = str(installed)
        version = ["--profile-version", f"{args.robot}=1"]
    r = runner("evaluation", "run", "profile-check", "--arm", str(REPO), "--data", str(data), "--only", item, "--seeds", "1", "--label", "sim-evaluation", *version, *(["--keep"] if args.keep else []), env=env)
    print(r.stdout, end="")
    print(r.stderr, end="", file=sys.stderr)
    check("evaluation run ended 0", r.returncode == 0, (r.returncode, r.stderr[-400:]))
    if r.returncode != 0:
        for log in sorted(out.glob("*/*/challenge.log")):
            print(f"--- {log.relative_to(out)} (tail)\n{log.read_text()[-1500:]}", flush=True)
        return 1
    doc = json.loads(next(out.glob("*/evaluation.json")).read_text())
    private = doc["arm"]["host_service"]
    check("the evaluation was complete, over the dataset's file by its sha256", doc["state"] == "complete" and doc["dataset"]["sha256"] and doc["selection"]["only"] == [item], doc["state"])
    check("its host service is private: a loopback port that is not 8050, and not the operator's three", private.startswith("http://127.0.0.1:") and int(private.rpartition(":")[2]) not in (8050, 8060, 8070), private)
    check("no 8050 anywhere in the evaluation's record", ":8050" not in json.dumps(doc))
    check("the arm: this checkout's commit, its tree state, and the profile's checksum", doc["arm"]["commit"] and isinstance(doc["arm"]["dirty"], bool) and doc["arm"]["profiles"][args.robot]["checksum"], doc["arm"])
    check("the load is recorded at the start and for the item", doc["load"]["start"] is not None and doc["items"][0]["load_start"] is not None and doc["items"][0]["load_end"] is not None, doc["load"])
    it = doc["items"][0]
    run = it["runs"][0]
    check("the item has its one run, tagged evaluation:<evaluation id>/<item>/<seed>, with a verdict (pass or fail; a goal item's may also be refused, with its reason)", len(it["runs"]) == 1
          and run["tag"] == f"evaluation:{doc['id']}/{item}/{1}" and run["verdict"] in ("pass", "fail", "refused") and (run["verdict"] != "refused" or run.get("reason")), run)
    if args.kind == "goal":
        check("a goal item's run reached by the simulator's truth is an evaluation: its end state, the truth's distance to the goal, the profile's reached_m",
              run["verdict"] == "pass" and run["state"] in ("reached", "done") and run["final_error_m"] <= run["reached_m"], run)
        check("the item says what it is: kind goal, its start, goal and map", it["kind"] == "goal" and it["map"] == "prior" and it["goal"]["within_s"] == 150.0 and it["start"][:2] == [-0.4, 2.3], it)
    record = retention.read_record(keys.run_dir(data, run["run"])) if run.get("run") else {}
    check("the Observatory's run record carries goal_run.name = that tag", (record.get("goal_run") or {}).get("name") == run["tag"], record.get("goal_run"))
    check("the run records its build and the profile it was evaluated by", bool(record.get("build")) and bool(record.get("evaluator_profile")), sorted(record))
    if args.library_profile_version:
        from runfile.profile import checksum
        whole = checksum(json.loads(library.read_text()))
        check("on the stored version: evaluation.json and the run name version 1 and the library profile's checksum, and the store's `current` is still 1",
              doc["arm"]["profiles"][args.robot]["version"] == 1 and doc["arm"]["profiles"][args.robot]["checksum"] == whole
              and record["evaluator_profile"]["version"] == 1 and record["evaluator_profile"]["checksum"] == whole and (tmp / "state" / "profiles" / args.robot / "current").read_text() == "1\n",
              (doc["arm"]["profiles"][args.robot], record["evaluator_profile"]))
    build = record.get("build")
    print("RESULT " + json.dumps({"item": item, "verdict": run["verdict"], "final_error_m": run.get("final_error_m"), "checksum": record["evaluator_profile"]["checksum"],
                                 "version": record["evaluator_profile"]["version"], "build": build.get("id") if isinstance(build, dict) else build}), flush=True)
    check("the private service stopped cleanly: it said no robot left up and no process left holding its folder", "PRIVATE HOST:" not in r.stdout, r.stdout[-300:])
    left = subprocess.run(["pgrep", "-f", private.rpartition(":")[2]], capture_output=True, text=True)
    check("no process of the machine names the private port any more", left.stdout.strip() == "", left.stdout)
    c = runner("evaluation", "compare", str(out / doc["id"]), str(out / doc["id"] / "evaluation.json"))
    print(c.stdout, end="")
    check("the evaluation compared with itself is within its band (exit 0)", c.returncode == 0 and "BAND CHECK: every item within its band" in c.stdout, (c.returncode, c.stderr[-300:]))
    print("test_evaluation FAIL" if failures else "test_evaluation PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
