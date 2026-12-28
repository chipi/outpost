"""Before and after (RFC-0051 step C-1): the claim comparison of two evaluations (observatory.compare) and its routes (GET /api/v1/evaluations, .../{id}, /compare/{a}/{b}), on two
evaluations over synthetic NXT runs written by the recorder (compare_fixtures): each row of the RFC's section 3.3 (weaker, stronger, same, not comparable with its reason, a fact's two
numbers), a pair left out for load, a run not in the Observatory, a run not ready, the exact sign test, an evaluation against itself (no change), two datasets compared on the items they
share. Run: cd apps/observatory && uv run python tests/test_compare.py"""

import json
import os
import shutil
import tempfile
import threading
import time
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
before_after = F.scenario(data)
before, after = before_after["before"], before_after["after"]
PASS = lambda s: "pass" if s in (1, 2, 4, 5, 6, 7, 8, 10, 11) else "fail"            # noqa: E731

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
rtf = json.loads((data / "evaluations" / "after" / "evaluation.json").read_text())
rtf["id"] = "after-rtf"
rtf["items"][0]["runs"][1].update(verdict="no_verdict", no_verdict="rtf_low")
F.put(data, rtf)
server._readings.clear()
vr = server.evaluation_comparison(cat, "before", "after-rtf")["verdicts"]
check("a pair that lost its verdict is named, with both runs and why, not only counted: seed 2's B is no_verdict (rtf_low)",
      [(p["seed"], p["why"], p["a"]["verdict"], p["b"]["run"]) for p in vr["not_comparable_pairs"]] == [(2, "B no_verdict (rtf_low)", "pass", after[2])]
      and vr["why_not_comparable"] == {"B no_verdict (rtf_low)": 1} and vr["not_comparable"] == 1, (vr["not_comparable_pairs"], vr["why_not_comparable"]))
shutil.rmtree(data / "evaluations" / "after-rtf")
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
check("two evaluations that did not play the same tests get no verdict and no p, and the reason in the sentence", out["decision"]["verdict"] is None and out["decision"]["p"] is None
      and out["decision"]["words"] == f"No verdict: {out['decision']['why']}." and out["decision"]["why"] and "same tests" in out["decision"]["why"], out["decision"])
check("... and its headline says nothing changed", "0 no longer passed" in me["headline"]["words"] or "none no longer passed" in me["headline"]["words"], me["headline"])

# ---- scenes played several times (RFC-0059 section 4.2): repeat against repeat, and no p-value, for runs of one scene are not independent ----
def repeated(pid, verdicts, model=None):
    rows = [{**F.run_row("i1", pid, s, before[s], v, sensor_noise={"applied": False, "seed": None, "source": None}), "repeat": k} for k, vs in enumerate(verdicts, 1) for s, v in zip((1, 2), vs)]
    doc = F.evaluation(pid, [{**F.item("i1", pid, rows), "seeds": [1, 2], "runs_per_seed": len(verdicts)}])
    doc["arm"]["profiles"] = {F.ROBOT: {"checksum": "p", **({"models": {"local_controller": model}} if model else {})}}
    return doc


F.put(data, repeated("rep-a", [("pass", "pass")] * 3))
F.put(data, repeated("rep-b", [("fail", "pass"), ("fail", "pass"), ("pass", "pass")], "9" * 64))
rp = server.evaluation_comparison(cat, "rep-a", "rep-b")
check("repeats are paired by their number: six pairs, the two that changed named by seed and run, not the last repeat alone", rp["verdicts"]["pairs"] == 6 and rp["verdicts"]["weaker"] == 2
      and [p["seed"] for p in rp["verdicts"]["changed_pairs"]] == ["1, run 1", "1, run 2"] and rp["verdicts"]["items"][0]["compared"] == 6, rp["verdicts"])
check("... and no p-value anywhere, with the reason", rp["how"]["repeated"] is True and all(r["p"] is None for r in rp["rules"] + [rp["verdicts"]]) and "not independent" in rp["how"]["test"], rp["how"])
check("the learned model is one of the arm's differences", {"what": f"{F.ROBOT} learned model, local_controller", "a": None, "b": "9" * 64} in rp["arm_diff"], rp["arm_diff"])
dec = rp["decision"]
check("the decision rule reads the same repeats by scene: 6 of 6 against 4 of 6, one scene worse and one the same, not shown, with its p", dec["verdict"] == "not_shown" and dec["passes"] == {"baseline": 6, "candidate": 4, "of": 6}
      and (dec["up"], dec["down"], dec["level_scenes"]) == (0, 1, 1) and dec["p"] == 1.0 and dec["runs_per_scene"] == 3 and "not the same as equal" in dec["words"] and dec["kept_for_deciding"] is None, dec)
for pid in ("rep-a", "rep-b"):
    shutil.rmtree(data / "evaluations" / pid)
check("one run a scene keeps its test", out["how"]["repeated"] is False and out["verdicts"]["p"] is not None, out["how"])

# ---- two datasets compare on the items they share ----
ca = server.evaluation_comparison(cat, "before", "elsewhere")
check("different datasets compare on the items they share (i1, by seed), and say so", ca["same_dataset"] is False and ca["verdicts"]["pairs"] == 3 and [i["item"] for i in ca["verdicts"]["items"]] == ["i1"], ca["verdicts"]["items"])
check("... naming the items each side has alone: A has i2, C has i3", ca["only_a"] == ["i2"] and ca["only_b"] == ["i3"], (ca["only_a"], ca["only_b"]))
check("... an item whose seeds differ has no band, and its shared seeds are still paired", ca["verdicts"]["items"][0]["same_seeds"] is False and ca["verdicts"]["items"][0]["within"] is False
      and all(r["weaker"] == r["stronger"] == 0 for r in ca["rules"]), ca["verdicts"]["items"])

# ---- seeds only one side has, the tally of runs, the builds, the id grammar ----
only = [e for e in ca["excluded"] if "only A has seed" in e["why"]]
check("a seed only one side has is named, one entry per seed: A's seeds 4 to 11 are not in C", [e["seed"] for e in only] == list(range(4, 12)) and all(e["item"] == "i1" for e in only), only[:2])
check("how.ready counts distinct runs, not the pair-sides: an evaluation against itself reads its 11 runs once each", sum(me["how"]["ready"].values()) == 11, me["how"]["ready"])
b1 = {"arm": {}, "items": [{"runs": [{"build": f"brain@a+tof@off-s{n}"} for n in range(5)] + [{"build": "brain@a+tof@on-s7"}]}], "load": {}}
b2 = {"arm": {}, "items": [{"runs": [{"build": f"brain@b+tof@off-s{n}"} for n in range(50)]}], "load": {}}
row = [r for r in compare.arm_diff(b1, b2) if r["what"] == "builds the runs report"][0]
check("the builds a side reports are distinct without the tof seed each ends with: two and one, not 6 and 50", row["a"] == ["brain@a+tof@off", "brain@a+tof@on"] and row["b"] == ["brain@b+tof@off"], row)
check("the id grammar is the contract's: [A-Za-z0-9_.-]+, never . or a dot-dot", all(compare.valid_id(i) for i in ("a", "_x.y", ".hidden", "20261216-113005-x")) and not any(compare.valid_id(i) for i in (".", "..", "a..b", "a/b", "", "a b", None)))

# ---- one comparison of a pair at a time, each run read once ----
reads = []
real_now = server._debrief_now


def slow_now(d, r):
    reads.append(str(r))
    time.sleep(0.05)
    return real_now(d, r)


server._debrief_now = slow_now
try:
    server._readings.clear()
    server._debriefs.clear()
    cat.index.db.execute("delete from readings")
    one = server.evaluation_comparison(cat, "before", "after")
    sequential = len(reads)
    reads.clear()
    server._readings.clear()
    server._debriefs.clear()
    cat.index.db.execute("delete from readings")
    got, errs = [], []
    go = threading.Barrier(3)

    def ask():
        try:
            go.wait()
            got.append(server.evaluation_comparison(cat, "before", "after"))
        except Exception as e:
            errs.append(e)

    ts = [threading.Thread(target=ask) for _ in range(3)]
    [t.start() for t in ts]
    [t.join(120) for t in ts]
    check("three concurrent asks for one pair compute once: each run is read as many times as one ask reads it, and all get the same answer",
          not errs and len(got) == 3 and len(reads) == sequential > 0 and all(json.dumps(g, sort_keys=True) == json.dumps(one, sort_keys=True) for g in got), (len(reads), sequential, errs))
    check("... and the table of comparisons in flight is empty afterwards", server._comparing == {})
    errs.clear()
    go2 = threading.Barrier(2)

    def ask_bad():
        try:
            go2.wait()
            server.evaluation_comparison(cat, "before", "nope")
        except server.HttpError as e:
            errs.append(e.code)

    ts = [threading.Thread(target=ask_bad) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    check("concurrent asks for a pair with no evaluation each get the 404", errs == [404, 404], errs)
finally:
    server._debrief_now = real_now
import runfile.mcapio as _mcapio
calls = []
real_read = _mcapio.read
_mcapio.read = lambda *a, **k: calls.append(1) or real_read(*a, **k)
try:
    server._found.clear()
    run_dir = next((data / "runs" / "nxt-shooterbot" / "s1").iterdir())
    d1 = real_now(data, run_dir)
finally:
    _mcapio.read = real_read
check("one debrief reads its run once, the found anomalies working on the run already read", d1["available"] and len(calls) == 1, len(calls))

# ---- the readings are kept in the index (RFC-0051 section 7.1) ----
from observatory import debrief

made_reads = []


def counting_now(d, r):
    made_reads.append(str(r))
    return real_now(d, r)


def asked():
    made_reads.clear()
    server._readings.clear()
    server._debriefs.clear()
    return server.evaluation_comparison(cat, "before", "after")


server._debrief_now = counting_now
try:
    server._readings.clear()
    server._debriefs.clear()
    cat.index.db.execute("delete from readings")
    first = server.evaluation_comparison(cat, "before", "after")
    check("a first ask keeps each run's reading in the index", made_reads and cat.index.db.execute("select count(*) from readings").fetchone()[0] >= len(made_reads), len(made_reads))
    again = asked()
    check("after a restart (nothing in memory) the same ask reads no run again and gives the same answer",
          not made_reads and json.dumps(again, sort_keys=True) == json.dumps(first, sort_keys=True), len(made_reads))
    cat2 = catalog(data, index=cat.index.path)
    cat2.scan()
    server._readings.clear()
    again2 = server.evaluation_comparison(cat2, "before", "after")
    check("... on a new catalog over the same index it loads no run into memory (the memory the first ask took), the debrief's files only looked at",
          not made_reads and not cat2.loaded and json.dumps(again2, sort_keys=True) == json.dumps(first, sort_keys=True), (len(made_reads), len(cat2.loaded)))
    check("what a reading was made from names the robot's profile file judged_profile falls back to, stamped whether or not it was taken",
          "nxt-shooterbot/profile.json" in cat.index.reading("nxt-shooterbot/s1/a1")[0], cat.index.reading("nxt-shooterbot/s1/a1"))
    run_files = sorted(next((data / "runs" / "nxt-shooterbot" / "s1").iterdir()).iterdir())
    st0 = run_files[0].stat()
    os.utime(run_files[0], ns=(st0.st_atime_ns, st0.st_mtime_ns + 10 ** 9))
    asked()
    check("a run whose file changed is read again, and only that run", len(made_reads) == 1, made_reads)
    os.utime(run_files[0], ns=(st0.st_atime_ns, st0.st_mtime_ns))
    asked()
    debrief.TRY_VERSION += 1
    try:
        asked()
        check("a new rule version reads every run again: a reading made at an older version is not reused (RFC-0051 section 3.2)", len(made_reads) > 1, len(made_reads))
    finally:
        debrief.TRY_VERSION -= 1
    asked()
    real_hash = server._source_hash
    server._source_hash = lambda: "edited-without-a-version-bump"
    try:
        asked()
        check("a changed source of the debrief, the detectors or the comparison reads every run again, with no version bump", len(made_reads) > 1, len(made_reads))
    finally:
        server._source_hash = real_hash
    asked()
    compare.COMPARE_VERSION += 1
    try:
        asked()
        check("... and so does a new version of the reading's own shape", len(made_reads) > 1, len(made_reads))
    finally:
        compare.COMPARE_VERSION -= 1
    cat.index.put_reading("x/y/z", "m", {"claims": {}})
    check("a reading is kept with the text of what it was made from, and dropped with its run",
          cat.index.reading("x/y/z") == ("m", {"claims": {}}) and cat.index.reading("x/y/z/other") is None
          and not cat.index.drop("x/y/z") and cat.index.reading("x/y/z") is None)
finally:
    server._debrief_now = real_now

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
    F.put(data, {**F.evaluation("broken", [F.item("i1", "broken", [F.run_row("i1", "broken", 1, before[1], "pass")])]), "items": [{"id": "i1", "robot": F.ROBOT, "seeds": [1], "runs": []}]})
    st, body = get("/api/v1/compare/before/broken")
    check("a record with an item short of its band and its runs is 409 naming the id, not a 500", st == 409 and "broken" in body["error"], (st, body))
    check("... listed apart as the junk is, and its own route says the same", get("/api/v1/evaluations/broken")[0] == 409 and "broken" in [u["id"] for u in get("/api/v1/evaluations")[1]["unreadable"]])
    check("an id that is . or holds a dot-dot is 404", get("/api/v1/evaluations/.")[0] == 404 and get("/api/v1/evaluations/a..b")[0] == 404)
    check("a path in an id reaches nothing", get("/api/v1/compare/before/..%2F..")[0] == 404 and get("/api/v1/compare/before/.%2e")[0] == 404)
finally:
    httpd.shutdown()
    shutil.rmtree(tmp, True)
check.done()
