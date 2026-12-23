"""Before and after (RFC-0051 step C-1): the claim comparison of two evaluations (observatory.compare) and its routes (GET /api/v1/evaluations, .../{id}, /compare/{a}/{b}), on two
evaluations over synthetic NXT runs written by the recorder (compare_fixtures): each row of the RFC's section 3.3 (weaker, stronger, same, not comparable with its reason, a fact's two
numbers), a pair left out for load, a run not in the Observatory, a run not ready, the exact sign test, an evaluation against itself (no change), two datasets compared on the items they
share. Run: cd apps/observatory && uv run python tests/test_compare.py"""

import json
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

import compare_fixtures as F
from helpers import Checks, catalog, serve
from observatory import compare, server

check = Checks("COMPARE")

# ---- the exact two-sided sign test ----
check("no pair changed: no p-value", compare.sign_test(0, 0) == {"changed": 0, "p": None})
check("3 weaker of 3 changed: p = 2 * (1/8) = 0.25", compare.sign_test(3, 0) == {"changed": 3, "p": 0.25})
check("1 and 1: p = 1, never above 1", compare.sign_test(1, 1) == {"changed": 2, "p": 1.0})
check("5 against 0: p = 2 / 32 = 0.0625", compare.sign_test(0, 5) == {"changed": 5, "p": 0.0625})
check("8 against 2: p = 2 * (1 + 10 + 45) / 1024", abs(compare.sign_test(8, 2)["p"] - 2 * 56 / 1024) < 1e-12, compare.sign_test(8, 2))

tmp = Path(tempfile.mkdtemp(prefix="compare-", dir=None))
data = tmp / "data"
data.mkdir()
SEEDS = list(range(1, 12))


def runs(side: str, spec: dict) -> dict:
    """seed -> the run's key, written to the data folder: spec[seed] is the keyword arguments of write_run, or None for a key no run has."""
    out = {}
    for s, kw in spec.items():
        out[s] = F.write_run(data, f"{side}{s}", f"s{s}", n=s, **kw) if kw is not None else f"{F.ROBOT}/s{s}/{side}{s}"
    return out


good = {"outcome": "reached"}
bad = {"outcome": "refused"}
before = runs("a", {1: good, 2: good, 3: bad, 4: good, 5: good, 6: good, 7: good, 8: good, 9: bad, 10: good, 11: good})
after = runs("b", {1: bad, 2: {**good, "drift": 0.3}, 3: good, 4: {**good, "goals": False}, 5: good, 6: None, 7: {**good, "truth": False}, 8: good, 9: bad, 10: bad, 11: bad})
PASS = lambda s: "pass" if s in (1, 2, 4, 5, 6, 7, 8, 10, 11) else "fail"            # noqa: E731  A's verdict; seed 3 and 9 failed
PASS_B = lambda s: "pass" if s in (2, 3, 4, 5, 6, 7, 8) else "fail"                    # noqa: E731
rows_a = [F.run_row("i1", "before", s, before[s], PASS(s)) for s in SEEDS]
rows_b = [F.run_row("i1", "after", s, after[s], PASS_B(s)) for s in SEEDS]
rows_b[4].update(verdict="no_verdict", no_verdict="load", load_peak=15.0)               # seed 5: set aside for load in B
rows_b[5]["verdict"] = "pass"
doc_a = F.evaluation("before", [F.item("i1", "before", rows_a, band=2), F.item("i2", "before", [F.run_row("i2", "before", 1, before[1], "pass")])], started="2026-12-19T09:00:00")
doc_b = F.evaluation("after", [F.item("i1", "after", rows_b, band=2)], started="2026-12-20T09:00:00", commit="after")
doc_b["arm"]["dirty"], doc_b["arm"]["changed_count"] = True, 2
other = {"name": "profile-check", "rev": 3, "sha256": "b" * 64, "path": "datasets/profile-check.json"}
doc_c = F.evaluation("elsewhere", [F.item("i1", "elsewhere", [F.run_row("i1", "elsewhere", s, before[s], PASS(s)) for s in (1, 2, 3)], band=2),
                                   F.item("i3", "elsewhere", [F.run_row("i3", "elsewhere", 1, before[1], "pass")])], dataset=other, started="2026-12-21T09:00:00")
for d in (doc_a, doc_b, doc_c):
    F.put(data, d)
(data / "evaluations" / "junk").mkdir()
(data / "evaluations" / "junk" / "evaluation.json").write_text('{"x": 1}')

cat = catalog(data)
cat.scan()
server._readings.clear()
out = server.evaluation_comparison(cat, "before", "after")
rules = {r["rule"]: r for r in out["rules"]}
facts = {(f["rule"], f["number"]): f for f in out["facts"]}
goals = rules["goals_reached"]

check("the answer has the shape of RFC-0051 section 3.5", {"headline", "arm_diff", "verdicts", "rules", "facts", "excluded", "only_a", "only_b", "how", "a", "b"} <= set(out), sorted(out))
check("held to weak is weaker (seeds 1, 10, 11), weak to held stronger (seed 3), held and held or weak and weak the same (2, 7, 8, 9)",
      (goals["weaker"], goals["stronger"], goals["same"]) == (3, 1, 4) and [p["seed"] for p in goals["changed_pairs"] if p["change"] == "weaker"] == [1, 10, 11]
      and [p["seed"] for p in goals["changed_pairs"] if p["change"] == "stronger"] == [3], (goals["weaker"], goals["stronger"], goals["same"]))
check("a rule row gives counts, the pairs it rests on, the pairs that changed and an exact sign test over them: 3 weaker and 1 stronger, p = 2 * (1 + 4) / 16",
      goals["pairs"] == 8 and goals["changed"] == 4 and goals["p"] == 0.625, {k: goals[k] for k in ("pairs", "changed", "p")})
check("a changed pair carries both runs' sentences, filled, and their keys, to open each in the Debrief",
      goals["changed_pairs"][0]["a"] == {"run": before[1], "verdict": "held", "text": "Reached the one place it set out for."}
      and goals["changed_pairs"][0]["b"] == {"run": after[1], "verdict": "weak", "text": "Did not reach the one place it set out for."}, goals["changed_pairs"][0])
check("every rule that judged is a row, and none of them a fact: refused_legs and analysis_clean, with the same counts of pairs",
      {"goals_reached", "refused_legs", "analysis_clean"} <= set(rules) and not ({"belief_drift", "stood_still"} & set(rules)), sorted(rules))
check("applied on one side and not on the other is not comparable, with the rule's own reason for the side that lacked it: hazard_margin of seed 7 (B has no truth)",
      any("B: no truth" in k and "A: no scene file" in k for k in out["how"]["rules_not_compared"]["hazard_margin"]), out["how"]["rules_not_compared"]["hazard_margin"])
check("a rule that ran on one side only for a pair says why, with counts: analysis_clean could not run on the run with no truth",
      sum(rules["analysis_clean"]["why_not_comparable"].values()) == rules["analysis_clean"]["not_comparable"] == 1 and "none of the analysis's detectors could run" in str(rules["analysis_clean"]["why_not_comparable"]),
      rules["analysis_clean"])
fd = facts[("belief_drift", "b")]
check("a fact gives its two numbers, medians and ranges, and no change word: the belief's drift, 10 cm on A's side, 10 and 30 cm on B's",
      fd["a"]["median"] == 10.0 and fd["a"]["min"] == 10.0 and fd["b"]["max"] == 30.0 and fd["b"]["min"] == 10.0 and "weaker" not in fd and "p" not in fd and fd["pairs"] == fd["a"]["n"] == fd["b"]["n"], fd)
check("... with no threshold: no `moved` or `changed` key on a fact", not ({"moved", "changed", "threshold"} & set(fd)), fd)
why = {e["seed"]: e["why"] for e in out["excluded"]}
check("a pair left out for load is named, with the side: seed 5", "set aside for load in B" in why.get(5, ""), why)
check("a run the Observatory does not have is named, not guessed: seed 6", "B cannot be read: the run is not in the Observatory" in why.get(6, ""), why)
check("a run that is not ready for a comparison is named with what it lacks: seed 4's B has no goal", why.get(4, "").startswith("not ready for a comparison: B lacks goals")
      and [e for e in out["excluded"] if e["seed"] == 4][0]["missing"]["B"], why)
check("a rule's pairs are the 11 less the 3 left out (not ready, load, not in the Observatory); the evaluator's own verdict is paired for all but the one set aside for load; one run was not ready",
      goals["pairs"] == 8 and out["verdicts"]["pairs"] == 10 and out["how"]["ready"]["no"] == 1, (goals["pairs"], out["verdicts"]["pairs"], out["how"]["ready"]))
v = out["verdicts"]
check("the evaluator's verdict is a row of its own: pass to fail weaker (1, 10 and 11 stopped passing, 9 stayed failing), fail to pass stronger (3), counts and a sign test",
      (v["weaker"], v["stronger"]) == (3, 1) and v["changed"] == 4 and v["p"] == 0.625 and [p["seed"] for p in v["changed_pairs"]] == [1, 3, 10, 11], {k: v[k] for k in ("weaker", "stronger", "same", "not_comparable")})
item_row = [i for i in v["items"] if i["item"] == "i1"][0]
check("... and the band is runfile's own: the item's passed counts, the seed set aside left out, within A's band of 2 or not",
      item_row["set_aside"] == [5] and item_row["band"] == 2 and item_row["compared"] == 10 and item_row["diff"] == 3 - 1 + 0 and item_row["within"] is True, item_row)
check("the headline is from the counts: 'Over 10 paired runs, 3 no longer passed and 1 newly passed; ...'",
      out["headline"]["words"].startswith("Over 10 paired runs, 3 no longer passed and 1 newly passed;") and out["headline"]["numbers"]["stopped_passing"] == 3, out["headline"])
check("the arm's differences are listed: the commit and the tree not clean", {r["what"] for r in out["arm_diff"]} >= {"commit", "tree not clean", "changed files"}, out["arm_diff"])
check("the items only one side has are named, not compared: A has i2", out["only_a"] == ["i2"] and out["only_b"] == [], (out["only_a"], out["only_b"]))
check("the rules' versions it compared at are recorded", out["how"]["rules"]["goals_reached"] == 1, out["how"]["rules"])

# ---- an evaluation against itself shows no change ----
me = server.evaluation_comparison(cat, "before", "before")
check("an evaluation compared with itself: no pair weaker or stronger in any row, no p-value, every fact the same on both sides",
      all(r["weaker"] == r["stronger"] == 0 and r["p"] is None and not r["changed_pairs"] for r in me["rules"] + [me["verdicts"]]) and me["rules"]
      and all(f["a"] == f["b"] for f in me["facts"]) and me["facts"] and me["arm_diff"] == [], [(r["rule"], r["weaker"], r["stronger"]) for r in me["rules"]])
check("... and its headline says nothing changed", "0 no longer passed" in me["headline"]["words"] or "none no longer passed" in me["headline"]["words"], me["headline"])

# ---- two datasets compare on the items they share ----
ca = server.evaluation_comparison(cat, "before", "elsewhere")
check("different datasets compare on the items they share (i1, by seed), and say so", ca["same_dataset"] is False and ca["verdicts"]["pairs"] == 3 and [i["item"] for i in ca["verdicts"]["items"]] == ["i1"], ca["verdicts"]["items"])
check("... naming the items each side has alone: A has i2, C has i3", ca["only_a"] == ["i2"] and ca["only_b"] == ["i3"], (ca["only_a"], ca["only_b"]))
check("... an item whose seeds differ has no band, and its shared seeds are still paired", ca["verdicts"]["items"][0]["same_seeds"] is False and ca["verdicts"]["items"][0]["within"] is False
      and all(r["weaker"] == r["stronger"] == 0 for r in ca["rules"]), ca["verdicts"]["items"])

# ---- the routes ----
httpd, base = serve(cat, follow=False)
try:
    def get(path):
        try:
            with urllib.request.urlopen(base + path, timeout=120) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    st, lst = get("/api/v1/evaluations")
    check("GET /api/v1/evaluations: the evaluations newest first with dataset, label, arm commit and counts; a record that is not one is listed apart",
          st == 200 and [e["id"] for e in lst["evaluations"]] == ["elsewhere", "after", "before"] and lst["evaluations"][2]["counts"]["pass"] == 9 + 1
          and lst["evaluations"][2]["arm"]["commit"].startswith("before") and lst["evaluations"][0]["dataset"]["rev"] == 3 and [u["id"] for u in lst["unreadable"]] == ["junk"], (st, lst))
    st, one = get("/api/v1/evaluations/before")
    check("GET /api/v1/evaluations/{id}: the record as the runner wrote it", st == 200 and one["id"] == "before" and one["items"][0]["id"] == "i1", st)
    check("an id with no evaluation is 404, one that is not an evaluation 409, one that is a path 404", get("/api/v1/evaluations/nope")[0] == 404 and get("/api/v1/evaluations/junk")[0] == 409
          and get("/api/v1/evaluations/..")[0] == 404, [get("/api/v1/evaluations/nope")[0], get("/api/v1/evaluations/junk")[0], get("/api/v1/evaluations/..")[0]])
    st, body = get("/api/v1/compare/before/after")
    check("GET /api/v1/compare/{a}/{b}: the answer compare gives", st == 200 and json.dumps(body, sort_keys=True) == json.dumps(out, sort_keys=True), st)
    check("a comparison of an id with no evaluation is 404, of a record that is not one 409", get("/api/v1/compare/before/nope")[0] == 404 and get("/api/v1/compare/before/junk")[0] == 409)
    check("a path in an id reaches nothing", get("/api/v1/compare/before/..%2F..")[0] == 404 and get("/api/v1/compare/before/.%2e")[0] == 404)
finally:
    httpd.shutdown()
    shutil.rmtree(tmp, True)
check.done()
