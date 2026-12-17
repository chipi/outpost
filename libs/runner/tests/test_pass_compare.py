"""`outpost-runner pass compare` (outpost_runner.pass_compare, RFC-0045 Amendment 1): two passes of one dataset as a Markdown table per robot, on fixture pass.json files: the counts
and final errors of each, the band of each item and whether the difference in the passed counts is within it (exit 0, or 1), the seeds whose verdict differs with their tags, the thin
seeds, the loads; refused (2) for a file that is not a pass and for two datasets. No simulator. Run: cd libs/runner && uv run python tests/test_pass_compare.py"""

import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

from outpost_runner import pass_compare

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="pass-compare-"))


def run(pid, seeds_verdicts: dict, band=1, thin=(), robot="nxt-shooterbot", item="nxt-ch4", load=2.0, errors=None, sha="a" * 64) -> dict:
    """A pass over one item whose seeds' verdicts are given: {seed: verdict}."""
    errors = errors or {}
    runs = [{"seed": s, "tag": f"pass:{pid}/{item}/{s}", "verdict": v, **({"final_error_m": errors[s]} if s in errors else {})} for s, v in seeds_verdicts.items()]
    counts = {v: sum(r["verdict"] == v for r in runs) for v in ("pass", "fail", "no_verdict", "missing")}
    return {"pass": 1, "id": pid, "label": None, "state": "complete", "dataset": {"name": "profile-check", "rev": 1, "sha256": sha, "path": "datasets/profile-check.json"},
            "load": {"limit": 8.0, "start": load}, "arm": {"commit": pid.ljust(40, "0"), "dirty": False, "changed_count": 0},
            "items": [{"id": item, "robot": robot, "env": "mujoco", "challenge": "4", "seeds": list(seeds_verdicts), "band": band, "thin": list(thin), "runs": runs, "counts": counts,
                       "load_start": load, "load_end": load}]}


def write(doc, name):
    p = tmp / name
    p.write_text(json.dumps(doc))
    return p


def cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["outpost-runner pass compare", *map(str, argv)]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pass_compare.main()
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue()


six = {1: "pass", 2: "pass", 3: "pass", 4: "pass", 5: "pass", 6: "pass"}
a = run("aaaa", six, thin=(4, 5), errors={1: 0.1, 2: 0.3, 3: 0.2, 4: 0.29, 5: 0.28, 6: 0.15})
same = run("bbbb", six, thin=(4, 5), errors={1: 0.1, 2: 0.3, 3: 0.2, 4: 0.29, 5: 0.28, 6: 0.15}, load=3.5)
one_less = run("cccc", {**six, 5: "fail"}, thin=(4, 5), errors={1: 0.1, 2: 0.3, 3: 0.2, 4: 0.29, 5: 0.6, 6: 0.15})
two_less = run("dddd", {**six, 5: "fail", 2: "fail"}, thin=(4, 5), errors={1: 0.1, 2: 0.9, 3: 0.2, 4: 0.29, 5: 0.6, 6: 0.15})
pa, pb, pc, pd = (write(x, f"{x['id']}.json") for x in (a, same, one_less, two_less))

code, text, _ = cli(pa, pb)
check("two passes with the same outcomes: exit 0, a table for the robot, 6 of 6 each, within band", code == 0 and "## nxt-shooterbot" in text and "| nxt-ch4 | 1 | 6 of 6 | 6 of 6 | 0 |" in text
      and "BAND CHECK: every item within its band" in text, text)
check("the median and the largest final error of each pass are in the row", "0.240 / 0.240" in text and "0.300 / 0.300" in text, text)
check("the arms, the dataset and the loads are at the top; a load that differs by 2 or more is said", "dataset profile-check rev 1" in text and "load 2 at the start" in text and "load 3.5 at the start" in text
      and "differ by 1.5" not in text and "`aaaa`" in text and "`bbbb`" in text, text)
check("the thin seeds are listed with their verdict and error in both passes", "## Thin seeds" in text and "| nxt-ch4 | 4 | pass, error 0.290 m | pass, error 0.290 m |" in text and "| nxt-ch4 | 5 |" in text, text)
check("no seed differs: said", "## Seeds whose verdict differs\n\nNone." in text, text)

code, text, _ = cli(pa, pc)
check("one seed less passed, band 1: within the band, exit 0, the difference 1", code == 0 and "| nxt-ch4 | 1 | 6 of 6 | 5 of 6 | 1 |" in text and "| yes |" in text, text)
check("the seed that differs is listed with the tag of each run, to open in the Observatory", "| nxt-ch4 | 5 | pass | fail | `pass:aaaa/nxt-ch4/5` | `pass:cccc/nxt-ch4/5` |" in text, text)
check("the failed count and the median error show the change", "0 / 1" in text and "0.240 / 0.245" in text and "0.300 / 0.600" in text, text)

code, text, _ = cli(pa, pd)
check("two seeds less passed, band 1: outside the band, NO, exit 1", code == 1 and "| NO |" in text and "BAND CHECK: an item is outside its band" in text, (code, text))
band0 = copy.deepcopy(a)
band0["items"][0]["band"] = 0
code, text, _ = cli(write(band0, "band0.json"), pc)
check("the band is the first pass's own, stated beforehand: band 0 with one seed less is outside", code == 1 and "| NO |" in text, text)

heavy = run("hhhh", six, thin=(4, 5), load=6.0)
code, text, _ = cli(pa, write(heavy, "h.json"))
check("a second pass that ran at a load 4 higher is said, for the timing-bound items", "The loads at the start differ by 4" in text, text)

unjudged = run("eeee", {**six, 3: "no_verdict", 4: "missing"}, thin=(4, 5))
code, text, _ = cli(pa, write(unjudged, "e.json"))
check("a no-verdict or missing run is counted apart and said beside the verdict of the row", "| 4 of 6 |" in text and "no verdict or missing: 0 / 2" in text and "0 / 1" in text, text)

other_seeds = run("ffff", {1: "pass", 2: "pass"}, thin=())
code, text, _ = cli(pa, write(other_seeds, "f.json"))
check("passes over different seeds of an item cannot be banded: said, exit 1", code == 1 and "seeds differ: no band applies" in text, text)

twin = copy.deepcopy(same)
twin["items"].append({**copy.deepcopy(same["items"][0]), "id": "ev3-ch4", "robot": "ev3-base"})
code, text, _ = cli(pa, write(twin, "twin.json"))
check("an item only in one pass is said, and the robots are separate tables, exit 1", code == 1 and "| ev3-ch4 |" in text and "only in B" in text and "## ev3-base" in text, text)

code, text, err = cli(pa, write(run("gggg", six, sha="b" * 64), "g.json"))
check("two datasets (a different sha256) are refused 2, nothing printed", code == 2 and text == "" and "different datasets" in err and "sha256" in err, (code, err))
code, text, err = cli(pa, tmp / "nope.json")
check("a file that is not there is refused 2", code == 2 and "not a pass" in err, err)
(tmp / "junk.json").write_text('{"x": 1}')
code, text, err = cli(pa, tmp / "junk.json")
check("a file that is not a pass.json is refused 2", code == 2 and "not a pass.json" in err, err)
folder = tmp / "bbbb-folder"
folder.mkdir()
(folder / "pass.json").write_text(json.dumps(same))
code, text, _ = cli(pa, folder)
check("a pass's folder is read for its pass.json", code == 0 and "`bbbb`" in text)
out = tmp / "c.md"
code, text, _ = cli(pa, pb, "--out", out)
check("--out also writes the Markdown", out.read_text() == text)

# ---- goal items: reached, refused and the final error of each --------------------------------------------------------------------------------------
def goal_run_doc(pid, verdicts: dict, band=1, errors=None, load=2.0, sha="a" * 64) -> dict:
    doc = run(pid, verdicts, band=band, item="nxt-gap", errors=errors, load=load, sha=sha)
    it = doc["items"][0]
    it.update(kind="goal", challenge=None, start=[-0.4, 2.3, 1.5708], goal={"x": 1.0, "y": 2.0, "within_s": 150.0}, map="prior")
    for r in it["runs"]:
        if r["verdict"] == "refused":
            r["reason"] = "cannot_place: nope"
    it["counts"] = {v: sum(r["verdict"] == v for r in it["runs"]) for v in ("pass", "fail", "no_verdict", "missing", "refused")}
    return doc


gsix = {n: "pass" for n in range(1, 7)}
ga = goal_run_doc("gaaa", gsix, errors={n: 0.05 * n for n in range(1, 7)})
gb = goal_run_doc("gbbb", {**gsix, 6: "refused", 5: "fail"}, errors={1: 0.05, 2: 0.1, 3: 0.15, 4: 0.2, 5: 0.5})
code, text, _ = cli(write(ga, "ga.json"), write(gb, "gb.json"))
check("a goal item: reached A and B, the difference, refused counts apart from failed ones, within the band of 1... and outside for two fewer reached",
      "| nxt-gap | 1 | 6 of 6 | 4 of 6 | 2 |" in text and "| 0 / 1 |" in text and "| NO |" in text and code == 1, text)
check("a goal item says what it is: the goal, the start, the map and the repeats", "nxt-gap" in text and "goal item" in text and "(1.0, 2.0)" in text and "prior map" in text and "6 repeats" in text, text)
check("a refused repeat is in the list of repeats whose verdict differs, with both tags", "| nxt-gap | 6 | pass | refused | `pass:gaaa/nxt-gap/6` | `pass:gbbb/nxt-gap/6` |" in text, text)
gc = goal_run_doc("gccc", {**gsix, 6: "refused"}, errors={n: 0.05 * n for n in range(1, 6)})
code, text, _ = cli(write(ga, "ga.json"), write(gc, "gc.json"))
check("one repeat refused, band 1: within, exit 0; reached 6 of 6 against 5 of 6", code == 0 and "| nxt-gap | 1 | 6 of 6 | 5 of 6 | 1 |" in text, text)
code, text, _ = cli(write(ga, "ga.json"), write(ga, "ga2.json"))
check("a goal pass compared with itself is within its band, exit 0", code == 0 and "BAND CHECK: every item within its band" in text, text)

# ---- the load: a peak column, the seeds set aside, and a band over the seeds both passes have verdicts for -----------------------------------------------------------------
def aside(doc, seeds, peak=15.0):
    """`doc` with `seeds` of its item set aside for load: no_verdict `load`, the verdict it had kept as `verdict_under_load`."""
    doc = copy.deepcopy(doc)
    it = doc["items"][0]
    for r in it["runs"]:
        if r["seed"] in seeds:
            r.update(verdict_under_load=r["verdict"], verdict="no_verdict", no_verdict="load", load_peak=peak)
    it["load_peak"] = peak
    it["counts"] = {v: sum(r["verdict"] == v for r in it["runs"]) for v in ("pass", "fail", "no_verdict", "missing")}
    return doc


quiet = copy.deepcopy(a)
quiet["items"][0]["load_peak"] = 3.0
code, text, _ = cli(write(quiet, "q.json"), write(aside(same, {3}), "s3.json"))
check("the table has a load-peak column for A and B", "load peak A / B" in text and "| 3 / 15 |" in text, text)
check("a line names every seed set aside for load, with its pass and its tag, and says it is not compared", "set aside for load" in text.lower() and "`pass:bbbb/nxt-ch4/3`" in text
      and "cannot be compared" in text, text)
check("the passed counts exclude the set-aside seed as today", "| nxt-ch4 | 1 | 6 of 6 | 5 of 6 |" in text and "| 0 / 1 |" in text, text)

b3 = aside(same, {1, 2, 3})
code, text, _ = cli(pa, write(b3, "s123.json"))
check("seeds set aside for load do not count against the band: the passed counts differ by 3 (band 1), but over the seeds both have verdicts for the difference is 0: within, exit 0, and said",
      code == 0 and "| yes" in text and "seeds 1, 2, 3" in text and "BAND CHECK" in text and "cannot be compared" in text, (code, text))
dropped = aside(run("iiii", {**six, 5: "fail", 6: "fail"}, thin=(4, 5)), {3})
code, text, _ = cli(pa, write(dropped, "d.json"))
check("a real difference outside the band on the seeds that can be compared is still outside it: exit 1", code == 1 and "| NO" in text, (code, text))
code, text, _ = cli(pa, write(aside(same, {1, 2, 3, 4, 5, 6}), "all.json"))
check("an item with no seed both passes have verdicts for cannot be compared at all: exit 1", code == 1 and "no seed" in text and "BAND CHECK: an item is outside its band, or cannot be compared" in text, (code, text))
code, text, _ = cli(pa, pb)
check("passes with no seed set aside say none", "Set aside for load: none" in text and "load peak A / B" in text, text)

shutil.rmtree(tmp, True)
print("test_pass_compare FAIL" if failures else "test_pass_compare PASS")
raise SystemExit(1 if failures else 0)
