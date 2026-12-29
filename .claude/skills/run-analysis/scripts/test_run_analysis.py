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
