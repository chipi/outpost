#!/usr/bin/env python3
"""run-analysis's pure parts on made-up runs, no simulator and no Observatory: python3 test_run_analysis.py. chain.py's verdicts need the
duck's venv and are read here from its source, so that this runs with any Python."""

from __future__ import annotations

import ast
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_runs as A  # noqa: E402

FAILED = []


def check(what: str, ok: bool, got=None) -> None:
    print(("PASS " if ok else "FAIL ") + what + ("" if ok else f": {got}"))
    if not ok:
        FAILED.append(what)


tree = ast.parse((Path(__file__).resolve().parent / "chain.py").read_text())
space: dict = {}
exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("verdict", "in_look")]
                        + [], []), "chain", "exec"), {"LOOKS": ("step_look", "glance")}, space)
V = space["verdict"]
got = [V(0, 0, 0, 0, None), V(0, 9, 0, 0, None), V(9, 0, 0, 0, None), V(9, 0, 4, 4, None), V(9, 0, 4, 1, None), V(9, 0, 4, 4, 3.0)]
check("the verdict names where the chain broke", got == ["never seen", "seen only as low, not kept", "seen only beyond the memory's reach",
      "seen near only during a look", "seen near, not kept", "known, touched anyway"], got)

with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
    top = Path(tmp)
    check("groups are named by the shortest endings that differ", A.group_names([top / "a/runs", top / "b/runs"]) == ["a/runs", "b/runs"]
          and A.group_names([top / "x/before", top / "x/after"]) == ["before", "after"] and A.group_names([top / "x"]) == ["x"])
    run = top / "after" / "rep1" / "ch1-s1" / "run-1"
    run.mkdir(parents=True)
    (run / "ticks.jsonl").write_text(json.dumps({"event": "calibration", "resolved": {"layer_m": 0.6}, "nav_fixes": []}) + "\n")
    (top / "after" / "data-1" / "runs" / "duck" / "ch1-s1" / "run-1").mkdir(parents=True)
    key = "duck/ch1-s1/run-1"
    check("a run whose recording is not there has no data folder", A.data_folder(run, key, []) is None)
    (top / "after" / "data-1" / "runs" / key / "run.mcap").write_bytes(b"")
    check("the data folder beside the runs is found", A.data_folder(run, key, []) == top / "after" / "data-1", A.data_folder(run, key, []))
    check("the settings come from the run's own calibration", A.calibration(run)["layer_m"] == 0.6)

    goal = top / "bench" / "s" / "nav" / "mc1-x"
    rec = top / "bench" / "d" / "runs" / "ev3-base-oak" / "room" / "mc1-x"
    goal.mkdir(parents=True), rec.mkdir(parents=True)
    (goal / "ticks.jsonl").write_text(json.dumps({"t": 9.0, "event": "refused", "decision": {"reason": "no path on the map"}}) + "\n")
    (rec / "run.mcap").write_bytes(b"")
    (rec / "runner.json").write_text(json.dumps({"key": "ev3-base-oak/room/mc1-x", "state": "failed", "evaluator_scene": {"id": "room"},
                                                 "goal_check": {"asked": "red_cube", "of_kind": 1, "target": {"id": "red-cube"}, "object_is": None}}))
    (goal / "runner.json").write_text((rec / "runner.json").read_text())
    got = A.find_runs(top / "bench")
    check("a goal without a result.json is found once, in the navigator's folder, with why it ended", len(got) == 1 and got[0][0] == goal.resolve()
          and got[0][1]["pass"] is False and "no path on the map" in got[0][1]["why"] and got[0][1]["scene"] == "room", got)
    check("its recording is found beside the navigator's folder", A.near_data(top / "bench") == [top / "bench" / "d"], A.near_data(top / "bench"))
    check("a challenge's run is not counted twice", len(A.find_runs(top / "after")) == 0)
    (run / "result.json").write_text(json.dumps({"run": key, "pass": True}))
    (top / "after" / "data-1" / "runs" / key / "runner.json").write_text(json.dumps({"key": key, "state": "reached"}))
    check("... with its runner.json there too", [r["run"] for _, r in A.find_runs(top / "after")] == [key])

there = {"asked": "red_cube", "of_kind": 1, "target": {"id": "red-cube"}}
got = [A.goal_result({"key": "k", "state": s, "goal_check": g})["pass"] for s, g in (
    ("reached", {**there, "object_is": "red-cube"}), ("reached", {**there, "object_is": "blue-cube"}), ("not_found", there),
    ("not_found", {"asked": "red_cube", "of_kind": 0}), ("failed", {"asked": "red_cube", "of_kind": 0}), ("reached", {"asked": "red_cube", "of_kind": 0}),
    ("reached", None), ("stalled", None))]
check("a search is right when the asked thing was found, or not found where there is none; not found where there is one is left open", got == [True, False, None, True, False, False, True, False], got)
room = lambda n: {**there, "area": {"id": "a1", "name": "Office", "of_kind": n}}  # noqa: E731
got = [A.goal_result({"key": "k", "state": "not_found", "goal_check": room(n)})["pass"] for n in (0, 1, None)]
check("with the room recorded, not found is right where the room has none and wrong where it has one", got == [True, False, None], got)
kind = lambda name, state, n=1, at=None: {"asked": name, "goal_state": state, "of_kind": n, **({"target": {"id": name}} if n else {}),  # noqa: E731
                                          **({"object_is": name, "claimed_nearest": {"id": at or name}} if state == "reached" else {})}
tour = lambda state, *each: A.goal_result({"key": "k", "state": state, "goal_check": {"asked": [e["asked"] for e in each], "each": list(each)}})  # noqa: E731
got = [tour(s, *each)["pass"] for s, each in (
    ("reached", (kind("red", "reached"), kind("green", "reached"))), ("reached", (kind("red", "reached"), kind("green", "reached", at="blue"))),
    ("not_found", (kind("red", "reached"), kind("yellow", "not_found", 0))), ("failed", (kind("red", "reached"), kind("green", "failed"))),
    ("not_found", (kind("red", "reached"), kind("green", "not_found"))))]
check("a search for several kinds is right when each kind's own answer is, whatever the goal's state: the wrong object at one place makes it wrong", got == [True, False, True, False, None], got)
wrong = tour("failed", kind("red", "reached"), kind("green", "failed"))["failed"]
check("... and it names the kind that was not", len(wrong) == 1 and "green" in wrong[0] and "red" not in wrong[0], wrong)
check("no verdict stays no verdict", A.goal_result({"key": "k", "state": "reached", "no_verdict": "rtf_low"})["pass"] is None)

runs = [{"group": g, "build": f"brain@{b}+tof@x-s{i}", "settings": {"layer_m": r, "lethal_m": 0.12}}
        for g, b, r in (("old", "aa", 1.0), ("new", "bb", 0.6)) for i in (1, 2)]
diff = dict(A.differing(runs))
check("a setting that differs is named with its groups, one that does not is not", diff.get("layer_m") == {"1.0": {"old": 2}, "0.6": {"new": 2}}
      and "lethal_m" not in diff, diff)
check("the noise seed is not a difference between builds", len(diff["build"]) == 2, diff.get("build"))
same = [{**r, "build": "brain@aa+tof@x-s1", "settings": {}} for r in runs]
check("the same settings give no row", A.differing(same) == [], A.differing(same))
print("EXIT", "FAIL" if FAILED else "PASS")
sys.exit(bool(FAILED))
