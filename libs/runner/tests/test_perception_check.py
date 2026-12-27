"""The referee's after-the-run check of a perception recording (RFC-0053 3.8.6, step c7): a part file whose answers have KNOWN truth errors, a truth log, a scene's objects and the camera's field;
the check returns those errors, counts the false, the missed and the unplaced, sets no threshold and reads nothing the navigator is given. The part is written with the `mcap` writer and
runfile's encoders (what apps/perception's recording does), never by the process itself: this proves the judge, apps/perception/tests/test_serve.py the process.
Run: cd libs/runner && uv run python tests/test_perception_check.py"""

import json
import math
import shutil
import tempfile
from pathlib import Path

from mcap.writer import Writer
from outpost_runner import perceptioncheck
from runfile import modelcallmsg, perceptionmsg, sensors, wire
from runfile.scratch import scratch_root
from runfile.truthcopy import TruthLog

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="pcheck-", dir=scratch_root()))
T0 = 1_798_200_000 * 10**9
CALL = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": "a" * 64, "image_sha256": "c" * 64, "latency_ms": 3000, "tokens_in": 1500, "tokens_out": 30,
        "started_at_ns": T0, "segment": "vision.point", "model": "lite", "provider_model_id": "x", "settings": {}, "prompt_template_version": "v1", "parser_version": "p1",
        "request": {"query": {"labels": ["red cube"]}}, "response_raw": "{}", "cost_usd": 0.0036, "served_model": None, "answer": None, "response_truncated": False}


def det(kind, x, y):
    return {"kind": kind, "x": x, "y": y, "radius": 0.03, "z0": 0.0, "z1": 0.06, "range_m": math.hypot(x, y), "confidence": 0.9, "source": "vision.point", "evidence": None}


def answer(seq, captured_ns, detections, status="answer", reason=None):
    return {"seq": seq, "status": status, "reason": reason, "final": False, "captured_at_ns": captured_ns, "answered_at_ns": captured_ns + 3_000_000_000, "frame_id": f"oak-{seq:06d}",
            "request_sha256": "a" * 64, "detections": detections, "dropped": []}


def write_part(path, answers, calls=(CALL,), header=None):
    with open(path, "wb") as fh:
        w = Writer(fh, use_chunking=False)
        w.start()
        w.add_metadata("outpost.recording", {"kind": "record", "sensor": "perception", "created_utc": "2026-12-25T12:00:00.000+00:00", "streams": '["answers", "calls"]', "decimate_hz": "full",
                                             "reader.contract": "1", "reader.version": "0", "reader.program": "outpost-perception", "host.os": "Linux", **(header or {})})
        ch = {}
        for stream, schema in (("calls", "outpost.ModelCall"), ("answers", "outpost.PerceptionAnswer")):
            topic = sensors.topic("perception", stream)
            name, enc, data, meta = wire.sensor_schema({"topic": topic, "schema": schema, "data": b""})
            ch[stream] = w.register_channel(topic, "protobuf", w.register_schema(name, enc, data), meta)
        for c in calls:
            ns = modelcallmsg.completed_ns(c)
            w.add_message(ch["calls"], ns, modelcallmsg.encode(c), ns)
        for a in answers:
            w.add_message(ch["answers"], a["answered_at_ns"], perceptionmsg.encode(a), a["answered_at_ns"])
        w.finish()


# the robot faces +x at the origin for the first capture and has turned to face +y, at (1, 0), for the second; the camera is 0.10 m ahead of the base, a 69 degree field, 0.2 to 3 m
PROFILE = {"sensors": {"oak": {"kind": "depth_image", "source": "image", "hfov_deg": 69, "range_m": 3.0, "range_min_m": 0.2, "mount": {"x_m": 0.10, "y_m": 0.0, "yaw_deg": 0.0}}}}
def obj(i, kind, x, y, size=(0.06, 0.06, 0.06)):
    return {"id": i, "kind": kind, "label": kind.replace("_", " "), "colour": [0.8, 0.1, 0.1, 1.0], "pose": {"x": x, "y": y, "yaw": 0.0}, "size_m": list(size)}


OBJECTS = [obj("cube-a", "red_cube", 1.0, 0.0), obj("ball-b", "blue_ball", 1.0, 0.8, (0.08, 0.08, 0.08)), obj("cube-c", "red_cube", 1.0, 2.0), obj("cube-d", "red_cube", -2.0, 0.0)]
truth = TruthLog()
for i in range(0, 20):
    ns = T0 + i * 1_000_000_000
    truth.add(ns, [0.0, 0.0, 0.0] if i < 10 else [1.0, 0.0, math.pi / 2])

a1 = answer(1, T0 + 2_000_000_000, [det("red_cube", 1.03, 0.04)])                                    # robot at the origin facing +x: world (1.03, 0.04), 0.0500 m from the cube at (1, 0)
a2 = answer(2, T0 + 12_000_000_000, [det("blue_ball", 0.8, -0.0), det("red_cube", 2.0, 0.0)])         # robot at (1, 0) facing +y: base (0.8, 0) is world (1.0, 0.8): exact; red_cube at base (2, 0) is world (1, 2): exact
a3 = answer(3, T0 + 15_000_000_000, [det("green_cone", 0.5, 0.0)])                                   # no such object: a false detection
a4 = answer(4, T0 + 400_000_000_000, [det("red_cube", 1.0, 0.0)])                                    # no truth sample within 0.1 s: unplaced
a5 = answer(5, T0 + 17_000_000_000, [], status="unavailable", reason="timeout")                       # a result with no detection
part = tmp / "p.mcap"
write_part(part, [a1, a2, a3, a4, a5])
out = perceptioncheck.check(part, truth, OBJECTS, PROFILE, {"enabled": True, "seed": 3})

check("a part of five answers is read: the check is made (state `checked`), judged by truth", out["state"] == "checked" and out["by"] == "truth" and out["answers"] == 5, out)
check("the answer with no truth sample within 0.1 s is counted unplaced, and its detection is judged by nothing", out["answers_unplaced"] == 1 and out["answers_placed"] == 3
      and next(r for r in out["per_answer"] if r["seq"] == 4)["placed"] is False, out["per_answer"])
check("three detections matched an object of their kind, with their known errors: 0.05, 0 and 0 m (median 0, largest 0.05)", out["matched"] == 3
      and out["match_error_m"]["max"] == 0.05 and out["match_error_m"]["median"] == 0.0, out["match_error_m"])
check("an entry's size is its `size_m`: the match carries the larger half of its footprint, 0.03 for a 6 cm cube and 0.04 for the 8 cm ball",
      next(m for r in out["per_answer"] if r["seq"] == 1 for m in r["matches"])["object_radius_m"] == 0.03
      and next(m for r in out["per_answer"] if r["seq"] == 2 for m in r["matches"] if m["kind"] == "blue_ball")["object_radius_m"] == 0.04)
check("an entry with no id, a `size_m` that is not three positive numbers, and an old flat `{kind, x, y}` are left out",
      len(perceptioncheck._objects([{"kind": "red_cube", "x": 1.0, "y": 0.0}, {**obj("a", "red_cube", 0, 0), "size_m": [0.1, 0.1]}, {**obj("b", "red_cube", 0, 0), "id": None}, obj("ok", "red_cube", 0, 0)])) == 1)
errs = {(r["seq"], m["kind"]): m.get("error_m") for r in out["per_answer"] for m in r.get("matches", ())}
check("... a1's red cube is 0.05 m off (1.03, 0.04) against (1, 0); a2's two are exact, in the world frame of the turned robot", errs[(1, "red_cube")] == 0.05 and errs[(2, "blue_ball")] == 0.0 and errs[(2, "red_cube")] == 0.0, errs)
check("a detection of a kind the scene has no object of is false", out["false_detections"] == 1 and errs[(3, "green_cone")] is None, out["per_answer"][2])
check("the objects in the field at a capture that no detection matched are missed: a1's blue ball at (1, 0.8) is 0.8 m left of the axis at 1.0 m (39 degrees: outside 34.5), the rest are matched or out of the field",
      next(r for r in out["per_answer"] if r["seq"] == 1)["missed"] == [], next(r for r in out["per_answer"] if r["seq"] == 1))
a3_missed = next(r for r in out["per_answer"] if r["seq"] == 3)["missed"]
check("a3 (robot at (1, 0) facing +y, no real detection): the red cube at (1, 2) and the blue ball at (1, 0.8) are in the field and missed", a3_missed == ["ball-b", "cube-c"], a3_missed)
check("the counters of the results are kept: 4 answers, 1 unavailable:timeout", out["results"] == {"answer": 4, "unavailable:timeout": 1}, out["results"])
check("the part's calls say `live`, so the check says it was a live model", out["remote"] == "live", out["remote"])
check("it sets no threshold and says so, and carries the depth impairment in force", "no threshold" in out["note"] and out["depth_impairment"] == {"enabled": True, "seed": 3}, out["note"])
json.dumps(out)

# a detection far from every object of its kind is no match (the operator, 2026-12-27: 0.25 m; a run that called the green cube red had counted ten matches, up to 1.55 m off)
far = tmp / "far.mcap"
write_part(far, [answer(1, T0 + 2_000_000_000, [det("red_cube", 1.0, 0.24)]), answer(2, T0 + 3_000_000_000, [det("red_cube", 1.0, 0.26)])])
got = perceptioncheck.check(far, truth, OBJECTS, PROFILE)
check("0.24 m from its object is a match; 0.26 m is a false detection, with how far the nearest was, and the object is missed", got["matched"] == 1 and got["false_detections"] == 1
      and got["match_error_m"]["max"] == 0.24 and got["match_limit_m"] == 0.25 and got["per_answer"][1]["matches"] == [{"kind": "red_cube", "false": True, "nearest": "cube-a", "nearest_m": 0.26, "why": "poor_position"}]
      and got["per_answer"][1]["missed"] == ["cube-a"], got)

# why a detection is false (the operator, 2026-12-27): the right object at a poor position is not a wrong object. The total stays `false_detections`
def why(*dets, seq=1, objects=OBJECTS):
    f = tmp / f"why-{seq}.mcap"
    write_part(f, [answer(1, T0 + 2_000_000_000, list(dets))])          # the robot at the origin facing +x
    got = perceptioncheck.check(f, truth, objects, PROFILE)
    return got, [m.get("why") for m in got["per_answer"][0]["matches"]]


got, said = why(det("red_cube", 1.6, 0.0), seq=1)
check("the named object is in the direction seen, 0.6 m nearer than placed: poor position, and still in the total", said == ["poor_position"] and got["false_detections"] == 1
      and got["false_why"] == {"poor_position": 1, "wrong_object": 0, "unexplained": 0}, got)
got, said = why(det("red_cube", 1.0, 0.8), seq=2)
check("a red cube where the blue ball is: a wrong object, and the check says which it is", said == ["wrong_object"] and got["per_answer"][0]["matches"][0]["is"] == "ball-b", got)
two = [obj("near-blue", "blue_cube", 1.0, 0.0), obj("far-red", "red_cube", 2.0, 0.0)]
got, said = why(det("red_cube", 1.0, 0.0), seq=3, objects=two)
check("a detection on another object is a wrong object also when the named one stands behind it on the same line", said == ["wrong_object"] and got["per_answer"][0]["matches"][0]["is"] == "near-blue", got)
got, said = why(det("red_cube", 1.0, -1.0), seq=4)
check("nothing in that direction: unexplained", said == ["unexplained"], got)
got, said = why(det("red_cube", 1.0, 0.0), det("red_cube", 1.05, 0.0), seq=5)
check("a second detection of a cube already matched is unexplained, not a poor position of it", said == [None, "unexplained"] and got["matched"] == 1, got)
got, said = why(det("red_cube", 1.6, 0.0), seq=6, objects=[obj("behind", "red_cube", -1.0, 0.0)])
check("an object behind the robot is not in the direction seen", said == ["unexplained"], got)
check("a match says no `why`, and the split adds up to the total", all("why" not in m for r in out["per_answer"] for m in r.get("matches", ()) if "object" in m)
      and sum(out["false_why"].values()) == out["false_detections"], out)

# a capture between two samples of a turning robot: the truth is where it was then, not at the nearer sample
turning = TruthLog()
turning.add(T0, [0.0, 0.0, math.pi - 0.1])
turning.add(T0 + 50_000_000, [0.1, 0.0, -math.pi + 0.1])       # 0.2 rad in 50 ms (4 rad/s), through the wrap at pi
mid = answer(1, T0 + 25_000_000, [det("red_cube", 2.05, 0.0)])          # half way: at (0.05, 0) facing -x, the cube at (-2, 0) is 2.05 m ahead
turned = tmp / "turn.mcap"
write_part(turned, [mid])
got = perceptioncheck.check(turned, turning, OBJECTS, PROFILE)
check("a capture between two truth samples is judged at the pose between them, the turn taken the short way through pi", got["match_error_m"]["max"] < 0.001
      and got["per_answer"][0]["truth_pose_by"] == "interpolated", (got["match_error_m"], got["per_answer"]))
check("... and one with no sample on one side is judged at the nearest, and says so", next(r for r in out["per_answer"] if r["seq"] == 1)["truth_pose_by"] == "nearest", out["per_answer"][0])

# no objects in the scene: nothing to judge against, and no error is reported as zero
bare = perceptioncheck.check(part, truth, None, PROFILE)
check("a scene with no `objects` is said so, and reports no error (never a zero)", bare["state"] == "no_objects" and bare["match_error_m"] is None and "objects" in bare["why"], bare)
# no truth at all (a run with none): every answer is unplaced
blind = perceptioncheck.check(part, None, OBJECTS, PROFILE)
check("a run with no truth places no answer", blind["answers_placed"] == 0 and blind["answers_unplaced"] == 4 and blind["matched"] == 0, blind)
# no camera in the profile: the misses are not known, not zero
nocam = perceptioncheck.check(part, truth, OBJECTS, {"sensors": {}})
check("a profile with no image camera cannot say what was in the field: `missed` is None with a reason", nocam["missed"] is None and "missed_why" in nocam, nocam.get("missed"))
check("no part: the state says so", perceptioncheck.check(None, truth, OBJECTS, PROFILE)["state"] == "none")
(tmp / "bad.mcap").write_bytes(b"not an mcap")
check("a file that is not an MCAP, and one that is not there, are `unreadable` with the reason, never a crash and never a check of nothing",
      perceptioncheck.check(tmp / "bad.mcap", truth, OBJECTS, PROFILE)["state"] == "unreadable" and perceptioncheck.check(tmp / "none.mcap", truth, OBJECTS, PROFILE)["state"] == "unreadable")
replay = tmp / "replay.mcap"
write_part(replay, [a1], calls=({**CALL, "mode": "replay"},))
check("a part whose calls are all replays is not `live`", perceptioncheck.check(replay, truth, OBJECTS, PROFILE)["remote"] == "replay")

fake = tmp / "fake.mcap"
write_part(fake, [a1], header={"perception.stand_in": "true"})
check("a part whose gateway was a stand-in says so, though its calls are `live`, and its run's build is not labelled live", perceptioncheck.check(fake, truth, OBJECTS, PROFILE)["remote"] == "stand-in"
      and perceptioncheck.remote_of(fake) is None and perceptioncheck.remote_of(part) == "live")

shutil.rmtree(tmp, True)
print()
print("PERCEPTION CHECK", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
