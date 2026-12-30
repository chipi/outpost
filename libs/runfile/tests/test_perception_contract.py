"""The perception seam's contract (RFC-0053 3.2, Revision 1; runfile.perceptioncontract): `check_perception` accepts a stand-in driven through every row of the reason table, and
names each violation; `check_result` holds the result as the recording keeps it too. The reason table's `final` column is `is_final`.
Run: cd libs/runfile && uv run python tests/test_perception_contract.py"""

import copy

from helpers import Checks
from runfile import perceptioncontract as pc

check = Checks("PERCEPTION CONTRACT")
T = 1_798_200_000 * 10**9
DET = {"kind": "red_cube", "x": 0.4, "y": 0.05, "radius": 0.025, "z0": 0.0, "z1": 0.05, "range_m": 0.4031, "confidence": 0.5, "source": "perception:robot-er2",
       "evidence": {"frame_id": "oak-000001", "answer_seq": 1, "captured_at_ns": T, "request_sha256": "a" * 64, "px": [320.0, 300.0], "scored": False, "ranged_by": "depth"}}


def result(seq, status="unavailable", reason=None, final=False, detections=(), dropped=()):
    """What the process serves for one finished ask (seq 0: before any has finished)."""
    out = {"wall_ns": T + seq, "seq": seq, "status": status, "final": final, "captured_at_ns": None if seq == 0 or reason in ("no_frame", "no_camera", "goal_cap", "mission_budget") else T,
           "answered_at_ns": None if seq == 0 else T + 5, "detections": list(detections), "dropped": list(dropped)}
    if reason is not None:
        out["reason"] = reason
    return out


# the stand-in's rows: one result for each row of 3.2's table, `final` as the table says (refused: false once, true after three in a row)
ROWS = {
    "answer": result(1, "answer", detections=[DET], dropped=[{"label": "lamp", "n": 2}]),
    "answer, empty": result(1, "answer"),
    "timeout": result(2, reason="timeout"), "parse_failure": result(2, reason="parse_failure"), "unavailable": result(2, reason="unavailable"),
    "refused (first)": result(2, reason="refused"), "refused (third in a row)": result(4, reason="refused", final=True),
    "over_budget": result(2, reason="over_budget", final=True), "cache_miss": result(2, reason="cache_miss", final=True),
    "no_frame": result(2, reason="no_frame"), "no_camera": result(2, reason="no_camera", final=True), "goal_cap": result(9, reason="goal_cap", final=True), "mission_budget": result(9, reason="mission_budget", final=True),
    "starting": result(0, reason="starting"),
}


def seam(detect, **answers):
    table = {"hello": {"name": "outpost-perception", "version": "0.1.0", "contract": 2, "labels": ["red_cube"]},
             "perception.info": {"period_s": 3.0, "range_m": 3.0, "max_answer_age_s": 8.0, "segment": "vision.point", "budget": None}, "perception.detect": detect, "perception.pace": {"moving": False}}
    table.update(copy.deepcopy(answers))
    return lambda method, params: table[method]


check("the contract is 2: a navigator may say whether the robot is driving", pc.PERCEPTION_CONTRACT == 2 and "perception.pace" in pc.METHODS)
check("a seam that does not give the pace back is a problem", any("perception.pace" in p for p in pc.check_perception(seam(ROWS["answer"], **{"perception.pace": {}}))))
check("every reason of 3.2's table is known, goal_ended is not one (a call record only, Q27)", set(pc.REASONS) == {"timeout", "over_budget", "parse_failure", "cache_miss", "refused", "unavailable",
                                                                                                                "no_frame", "no_camera", "goal_cap", "mission_budget", "starting"} and "goal_ended" not in pc.REASONS)
for name, row in ROWS.items():
    check(f"the stand-in's {name} conforms, on the socket", pc.check_perception(seam(row)) == [], pc.check_perception(seam(row)))
    rec = {k: v for k, v in row.items() if k != "wall_ns"}
    rec |= {"frame_id": "oak-000001" if row["captured_at_ns"] else None, "request_sha256": "b" * 64 if row["captured_at_ns"] else None}
    check(f"... and as the recording holds it (no wall_ns, the frame and the request's hash)", pc.check_result(rec, recorded=True) == [], pc.check_result(rec, recorded=True))
for reason, want in (("timeout", False), ("parse_failure", False), ("unavailable", False), ("no_frame", False), ("over_budget", True), ("cache_miss", True), ("no_camera", True), ("goal_cap", True), ("mission_budget", True),
                     ("starting", False), ("answer", False)):
    check(f"is_final({reason}) is {want}", pc.is_final(reason) is want)
check("a refusal is final only after three in a row", [pc.is_final("refused", n) for n in (0, 1, 2, 3, 4)] == [False, False, False, True, True])

BAD = {
    "an unknown key": ({**ROWS["answer"], "extra": 1}, "keys are"),
    "a missing seq": ({k: v for k, v in ROWS["answer"].items() if k != "seq"}, "keys are"),
    "a missing key of a detection (x)": ({**ROWS["answer"], "detections": [{k: v for k, v in DET.items() if k != "x"}]}, "keys are"),
    "a detection with another key": ({**ROWS["answer"], "detections": [{**DET, "z": 1.0}]}, "keys are"),
    "a status of another value": ({**ROWS["answer"], "status": "no_answer"}, "status is"),
    "a final that is not a boolean": ({**ROWS["answer"], "final": 1}, "final is"),
    "a seq that is not an integer": ({**ROWS["answer"], "seq": 1.5}, "seq is"),
    "an unavailable with detections": ({**ROWS["timeout"], "detections": [DET]}, "no information"),
    "an unavailable with no reason": ({k: v for k, v in ROWS["timeout"].items() if k != "reason"}, "reason is"),
    "an unavailable with a reason of the gateway's that is not one": ({**ROWS["timeout"], "reason": "goal_ended"}, "reason is"),
    "an answer with a reason": ({**ROWS["answer"], "reason": "timeout"}, "an answer has a reason"),
    "seq 0 that is an answer": (result(0, "answer"), "seq 0"),
    "a finished ask with no answered_at_ns": ({**ROWS["answer"], "answered_at_ns": None}, "answered_at_ns"),
    "a confidence above 1": ({**ROWS["answer"], "detections": [{**DET, "confidence": 1.5}]}, "confidence"),
    "a z0 above z1": ({**ROWS["answer"], "detections": [{**DET, "z0": 0.5, "z1": 0.1}]}, "z0"),
    "an evidence that is not an object": ({**ROWS["answer"], "detections": [{**DET, "evidence": "x"}]}, "evidence"),
    "a dropped row of another shape": ({**ROWS["answer"], "dropped": [{"label": "lamp"}]}, "dropped"),
    "a detections that is not a list": ({**ROWS["answer"], "detections": None}, "detections is"),
}
for name, (bad, word) in BAD.items():
    got = pc.check_perception(seam(bad))
    check(f"{name} is named", any(word in g for g in got), got)
check("a recorded result with a wall_ns is refused", any("keys are" in g for g in pc.check_result({**ROWS["answer"], "frame_id": None, "request_sha256": None}, recorded=True)))
check("a recorded result with no frame_id is refused", any("keys are" in g for g in pc.check_result({k: v for k, v in ROWS["answer"].items() if k != "wall_ns"}, recorded=True)))
for name, change in {"hello: another contract": {"hello": {"name": "outpost-perception", "contract": 1, "labels": []}},
                     "hello: another name": {"hello": {"name": "x", "contract": 2, "labels": []}},
                     "hello: labels that are not names": {"hello": {"name": "outpost-perception", "contract": 2, "labels": [1]}},
                     "info: a key missing": {"perception.info": {"period_s": 3.0}},
                     "info: a period of 0": {"perception.info": {"period_s": 0, "range_m": 3.0, "max_answer_age_s": 8.0, "segment": "vision.point", "budget": None}},
                     "info: a budget of another shape": {"perception.info": {"period_s": 3.0, "range_m": 3.0, "max_answer_age_s": 8.0, "segment": "vision.point", "budget": {"spent_usd": 1}}}}.items():
    got = pc.check_perception(seam(ROWS["answer"], **change))
    check(f"{name} is named", bool(got) and name.split(":")[0] in got[0], got)
check("a call that raises is a problem, not a crash", any("raised" in g for g in pc.check_perception(lambda m, p: 1 / 0)))
check("a budget of two numbers conforms", pc.check_perception(seam(ROWS["answer"], **{"perception.info": {"period_s": 3.0, "range_m": 3.0, "max_answer_age_s": 8.0, "segment": "vision.point",
                                                                                                         "budget": {"spent_usd": 0.5, "max_usd": 5.0}}})) == [])
near = [{"kind": "ball", "x": 0.5, "y": 0.1}]
check("an answer may say what was too near to be placed, when it was asked", pc.check_result({**ROWS["answer"], "too_near": near}) == [])
check("must fail: such a thing with a range, as if it had a place", any("too_near" in g for g in pc.check_result({**ROWS["answer"], "too_near": [{**near[0], "range_m": 0.5}]})))
check("must fail: it is in no recording, whose message has no field for it", pc.check_result({**{k: v for k, v in ROWS["answer"].items() if k != "wall_ns"}, "frame_id": None, "request_sha256": None, "too_near": near}, recorded=True) != [])
check.done()
