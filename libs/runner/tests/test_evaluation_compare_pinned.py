"""`outpost-runner evaluation compare`'s Markdown and exit status, pinned byte for byte on synthetic evaluations (RFC-0051 step C-0: the pairing and the band move to runfile,
and what the command prints must not change). The expected text is in tests/fixtures/compare-pinned/<case>.txt and <case>.exit; PIN_WRITE=1 rewrites them from the code as it is
(only for a change of the output that was decided). No simulator. Run: cd libs/runner && uv run python tests/test_evaluation_compare_pinned.py"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from outpost_runner import evaluation_compare

HERE = Path(__file__).parent / "fixtures" / "compare-pinned"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail else ""))
    if not cond:
        failures.append(name)


def item(iid, robot, verdicts, pid, band=1, thin=(), errors=None, peak=None, aside=(), kind=None) -> dict:
    errors = errors or {}
    runs = []
    for s, v in verdicts.items():
        r = {"seed": s, "tag": f"evaluation:{pid}/{iid}/{s}", "run": f"{robot}/ch4-s{s}/run-{pid}", "scene": f"ch4-s{s}", "verdict": v}
        if s in errors:
            r["final_error_m"] = errors[s]
        if s in aside:
            r.update(verdict_under_load=v, verdict="no_verdict", no_verdict="load", load_peak=15.0)
        elif peak is not None:
            r["load_peak"] = peak
        runs.append(r)
    it = {"id": iid, "robot": robot, "env": "mujoco", "challenge": "4", "seeds": list(verdicts), "band": band, "thin": list(thin), "runs": runs,
          "counts": {v: sum(r["verdict"] == v for r in runs) for v in ("pass", "fail", "no_verdict", "missing", "refused")}, "load_start": 2.0, "load_end": 2.0}
    if peak is not None or aside:
        it["load_peak"] = 15.0 if aside else peak
    if kind == "goal":
        it.update(kind="goal", challenge=None, start=[-0.4, 2.3, 1.5708], goal={"x": 1.0, "y": 2.0, "within_s": 150.0}, map="prior")
    return it


def evaluation(pid, items, load=2.0, dirty=False, sha="a" * 64, key="evaluation") -> dict:
    return {key: 1, "id": pid, "label": None, "state": "complete", "dataset": {"name": "profile-check", "rev": 2, "sha256": sha, "path": "datasets/profile-check.json"},
            "load": {"limit": 8.0, "start": load}, "arm": {"commit": pid.ljust(40, "0"), "dirty": dirty, "changed_count": 3 if dirty else 0}, "items": items}


six = {1: "pass", 2: "pass", 3: "pass", 4: "pass", 5: "pass", 6: "pass"}
err = {1: 0.1, 2: 0.3, 3: 0.2, 4: 0.29, 5: 0.28, 6: 0.15}
goal6 = {n: "pass" for n in range(1, 7)}
before = evaluation("before", [
    item("nxt-ch4", "nxt-shooterbot", six, "before", thin=(4, 5), errors=err, peak=3.0),
    item("nxt-gap", "nxt-shooterbot", goal6, "before", kind="goal", errors={n: 0.05 * n for n in goal6}),
    item("ev3-ch4", "ev3-base", six, "before", band=0, errors=err, peak=2.5),
    item("ev3-wide", "ev3-base", {1: "pass", 2: "fail"}, "before"),
    item("duck-ch1", "duck", six, "before", band=2, errors=err),
    item("only-a", "duck", {1: "pass"}, "before"),
], load=2.0)
after = evaluation("after", [
    item("nxt-ch4", "nxt-shooterbot", {**six, 5: "fail", 2: "fail"}, "after", thin=(4, 5), errors={**err, 5: 0.6, 2: 0.9}, peak=4.0),
    item("nxt-gap", "nxt-shooterbot", {**goal6, 6: "refused", 5: "fail"}, "after", kind="goal", errors={1: 0.05, 2: 0.1, 3: 0.15, 4: 0.2, 5: 0.5}),
    item("ev3-ch4", "ev3-base", {**six, 4: "fail"}, "after", band=0, errors=err, peak=2.5, aside=(3,)),
    item("ev3-wide", "ev3-base", {1: "pass", 3: "pass"}, "after"),
    item("duck-ch1", "duck", {**six, 1: "no_verdict", 2: "missing"}, "after", band=2, errors=err),
    item("only-b", "duck", {1: "pass"}, "after"),
], load=6.5, dirty=True)
old_kind = json.loads(json.dumps(evaluation("old", [item("nxt-ch4", "nxt-shooterbot", six, "old", errors=err)], key="pass")).replace("evaluation:", "pass:"))
CASES = {
    "changed": (before, after),
    "itself": (before, before),
    "other_arm_same_result": (before, {**before, "id": "again", "arm": {**before["arm"], "commit": "again".ljust(40, "0")}}),
    "old_kind": (old_kind, evaluation("new", [item("nxt-ch4", "nxt-shooterbot", {**six, 3: "fail"}, "new", errors=err)])),
}

tmp = Path(tempfile.mkdtemp(prefix="compare-pinned-", dir=os.environ.get("TMPDIR")))
write = os.environ.get("PIN_WRITE") == "1"
if write:
    HERE.mkdir(parents=True, exist_ok=True)
for name, (a, b) in CASES.items():
    pa, pb = tmp / f"{name}-a.json", tmp / f"{name}-b.json"
    pa.write_text(json.dumps(a))
    pb.write_text(json.dumps(b))
    out, errs = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["outpost-runner evaluation compare", str(pa), str(pb)]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs):
            code = evaluation_compare.main()
    finally:
        sys.argv = old
    if write:
        (HERE / f"{name}.txt").write_text(out.getvalue())
        (HERE / f"{name}.exit").write_text(f"{code}\n")
    check(f"{name}: the Markdown is byte for byte the pinned text", out.getvalue() == (HERE / f"{name}.txt").read_text(), out.getvalue()[:300])
    check(f"{name}: the exit status is the pinned {(HERE / f'{name}.exit').read_text().strip()}", f"{code}\n" == (HERE / f"{name}.exit").read_text(), code)
    check(f"{name}: nothing on stderr", not errs.getvalue(), errs.getvalue())

shutil.rmtree(tmp, True)
print("test_evaluation_compare_pinned FAIL" if failures else "test_evaluation_compare_pinned PASS")
raise SystemExit(1 if failures else 0)
