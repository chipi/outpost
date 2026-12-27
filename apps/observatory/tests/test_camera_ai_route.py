"""`GET .../perception`: the camera AI's score of a run (observatory.camera_ai), read from the run's `runner.json` beside `run.mcap`: a scored run (a real record, trimmed:
fixtures/camera_ai), a run the check judged nothing of (its own reason), a run the camera AI was off for (its reason), an older run with no block, a damaged record, and the words for
who answered. The check sets no threshold, so the answer has no pass or fail.
Run: cd apps/observatory && uv run python tests/test_camera_ai_route.py"""

import copy
import json
import os
import time
import tempfile
from pathlib import Path

from helpers import Checks, catalog, get, run_record, serve
from observatory import camera_ai
from runfile import keys, mcapio

check = Checks("CAMERA_AI_ROUTE")
FIX = json.loads((Path(__file__).resolve().parent / "fixtures" / "camera_ai" / "runner-rehearsal.json").read_text())
CHECK = FIX["perception_check"]

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"

    def made(name, runner=None, raw=None, robot="ev3-base-oak", **extra):
        key = f"{robot}/apartment-objects/{name}"
        rec = mcapio.Recorder(keys.run_dir(data, key), {**run_record(key), **extra})        # the run record's own `perception` block is added as the referee adds it
        rec.add(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})
        rec.close()
        folder = keys.run_dir(data, key)
        if runner is not None:
            (folder / "runner.json").write_text(json.dumps(runner))
        if raw is not None:
            (folder / "runner.json").write_text(raw)
        return key

    def newer(c):
        c = copy.deepcopy(c)
        for a in c["per_answer"]:
            if a.get("placed"):
                a["truth_pose_by"] = "truth_log"
        return c

    k_scored = made("scored", FIX)
    k_standin = made("standin", {**FIX, "perception_check": {**newer(CHECK), "remote": "stand-in"}})
    k_newer = made("newer-live", {**FIX, "perception_check": newer(CHECK)})
    k_nolabel = made("nolabel", {**FIX, "perception_check": {k: v for k, v in CHECK.items() if k != "remote"}})
    k_noscore = made("noscore", {**FIX, "perception_check": {"state": "no_objects", "by": "truth", "answers": 2, "why": "the scene names no `objects`: nothing to judge the detections against", "remote": "stand-in",
                                                              "note": CHECK["note"]}})
    SPLIT = {**newer(CHECK), "false_detections": 3, "false_why": {"poor_position": 2, "wrong_object": 1, "unexplained": 0}}
    k_split = made("split", {**FIX, "perception_check": SPLIT})
    k_badsplit = made("badsplit", {**FIX, "perception_check": {**SPLIT, "false_why": {"poor_position": "two"}}})
    k_none = made("nocheck", {"key": "x", "state": "reached"})
    k_off = made("off", {"key": "x", "state": "reached", "perception": {"state": "off", "reason": "the installation has no `gateway` block"}})
    k_off_record = made("off-record", None, perception={"state": "off", "reason": "the profile names no model"})
    k_old = made("old")                                     # ev3-base-oak: its profile has a perception sensor
    k_old_duck = made("old", robot="duck")
    k_fresh = made("fresh")                                 # a moment old: the referee writes runner.json just after run.mcap closes
    k_fresh_duck = made("fresh", robot="duck")
    long_ago = time.time() - 3600
    for name, robot in (("old", "ev3-base-oak"), ("old", "duck"), ("scored", "ev3-base-oak")):
        os.utime(keys.run_dir(data, f"{robot}/apartment-objects/{name}") / "run.mcap", (long_ago, long_ago))
    k_bad = made("bad", raw="{not json")
    k_list = made("list", raw="[1, 2]")
    k_nocount = made("nocount", {**FIX, "perception_check": {"state": "checked", "answers": 3}})
    k_nostate = made("nostate", {**FIX, "perception_check": {"answers": 3}})

    cat = catalog(data)
    httpd, base = serve(cat, follow=True)
    api = lambda k: get(base, f"/api/v1/runs/{k}/perception")[:2]       # noqa: E731

    st, b = api(k_scored)
    s = b.get("score") or {}
    check("a scored run: 200, state scored, the check's numbers named: 6 asks, 6 answered, found 7, matched 7, wrong 0, missed 1, median 0.0625 m, largest 2.0483 m",
          st == 200 and b["state"] == "scored" and (s["asks"], s["answers"], s["found"], s["matched"], s["wrong"], s["missed"], s["median_error_m"], s["largest_error_m"])
          == (6, 6, 7, 7, 0, 1, 0.0625, 2.0483), (st, b))
    check("... the check's own note says it sets no threshold, and the answer has no pass, fail or verdict key", "no threshold" in b["note"] and not {"pass", "passed", "verdict", "ok", "fail"} & set(b), b)
    check("... a `live` record whose answers carry no `truth_pose_by` is a model call, never called a real AI model",
          b["answered_by"] == {"label": "live", "words": camera_ai.LIVE_OLDER} and b["answered_by"]["words"].startswith("a model call was made"), b["answered_by"])
    check("... the one line carries the numbers and who answered", all(x in b["line"] for x in ("6 asks", "found 7", "matched 7", "wrong 0", "missed 1", "0.06 m", "2.05 m", "Answered by")), b["line"])

    check("... a record from before the split has none: null, and the line is as it was", s.get("wrong_why", 0) is None and "wrong 0, missed" in b["line"], (s, b["line"]))
    st, b = api(k_split)
    check("the wrong ones are split: the right object at a poor position is told apart from a wrong object, and the total stays", b["score"]["wrong"] == 3
          and b["score"]["wrong_why"] == {"poor_position": 2, "wrong_object": 1, "unexplained": 0} and "wrong 3 (2 right object, poor position; 1 wrong object)" in b["line"], b)
    st, b = api(k_badsplit)
    check("a split that is not three numbers is a damaged record, never a guess", b["state"] == "damaged", b)

    st, b = api(k_newer)
    check("a `live` record with `truth_pose_by` on every placed answer is a real AI model", b["answered_by"]["words"] == "real AI model", b["answered_by"])
    st, b = api(k_standin)
    check("a stand-in record says stand-in, no AI model used", b["answered_by"] == {"label": "stand-in", "words": "stand-in, no AI model used"} and "stand-in, no AI model used" in b["line"], b)
    st, b = api(k_nolabel)
    check("a record with no label says not stated", b["answered_by"] == {"label": None, "words": "not stated"} and b["state"] == "scored", b)
    check("replay and an unknown label are named as they are", camera_ai.answered_by({"remote": "replay"})["words"] == "replayed answers, no AI model called"
          and camera_ai.answered_by({"remote": "odd"})["words"] == "labelled 'odd'" and camera_ai.answered_by({"remote": "live", "per_answer": []})["words"].startswith("a model call"), None)

    st, b = api(k_noscore)
    check("a check that judged nothing is `no_score` with the check's own reason and no numbers", st == 200 and b["state"] == "no_score" and b["score"] is None
          and b["reason"].startswith("the scene names no `objects`") and b["line"].startswith("No score: "), b)
    st, b = api(k_off)
    check("a run the camera AI was off for says so with the reason (runner.json's perception block)", b["state"] == "off" and b["reason"] == "the installation has no `gateway` block" and b["score"] is None, b)
    st, b = api(k_off_record)
    check("... and the run record's own perception block, with no runner.json", b["state"] == "off" and b["reason"] == "the profile names no model", b)
    st, b = api(k_old)
    check("an older run of a robot with a perception sensor and no block: 200, state none, no score and no pass or fail made up, `expected` true and the reason says what may be missing",
          st == 200 and b["state"] == "none" and b["available"] is False and b["score"] is None and b["line"] is None and b["expected"] is True and "wrote no runner.json beside the run" in b["reason"], b)
    st, b = api(k_fresh)
    check("a run that ended a moment ago with no runner.json yet says the score is still being written: `pending`, not available, no `none`, so no page keeps it as the answer",
          st == 200 and b["state"] == "pending" and b["available"] is False and b["reason"] == "the score is still being written" and b["score"] is None, b)
    st, b = api(k_fresh_duck)
    check("... a robot with no camera AI waits for nothing", b["state"] == "none" and b["expected"] is False, b)
    check("... the same run an hour later is none (nothing is coming), and runner.json arriving turns it to scored with no restart",
          camera_ai.reading({}, keys.run_dir(data, k_fresh), __import__("observatory").robots.ROOT, now=time.time() + 3600)["state"] == "none", None)
    (keys.run_dir(data, k_fresh) / "runner.json").write_text(json.dumps(FIX))
    check("... the answer is read again each time, never kept: the arrival is seen at once", api(k_fresh)[1]["state"] == "scored", api(k_fresh)[1])
    st, b = api(k_old_duck)
    check("... a robot with no perception sensor: none, expected false, nothing to say", b["state"] == "none" and b["expected"] is False and b["reason"] == "this run has no camera AI record", b)
    st, b = api(k_none)
    check("a runner.json with no perception_check and no off block is none too", b["state"] == "none", b)
    for k, what in ((k_bad, "damaged runner.json"), (k_list, "runner.json that is not an object"), (k_nocount, "checked record with no numbers"), (k_nostate, "perception_check with no state")):
        st, b = api(k)
        check(f"a {what} is `damaged` with a reason, and 200: the page says it", st == 200 and b["state"] == "damaged" and b["reason"] and b["score"] is None, (st, b))
    st, b = get(base, "/api/v1/runs/ev3-base-oak/apartment-objects/nope/perception")[:2]
    check("an unknown run is a 404", st == 404, (st, b))
    httpd.shutdown()

check.done()
