"""The perception seam's contract and the result of one finished ask (RFC-0053 section 3.2, Revision 1).

The perception process (`apps/perception`) answers each ask of a model with one result: `{wall_ns, seq, status, reason?, final, captured_at_ns, answered_at_ns,
detections, dropped}`. In stage (c) the process records it, one message per finished ask, as the `answers` stream of its recording (`outpost.PerceptionAnswer`,
`runfile.perceptionmsg`, the topic `/perception/answers`); in stage (a) it also serves the latest one on the seam's socket. Stage (c) therefore proves the object that
stage (a) serves, and `check_result` holds both.

`check_perception(call)` takes a seam's `call(method, params) -> result` and returns the problems it found, empty when it conforms, as `cameracontract.check_face` does for
seam 7. The socket is `outpost_perception.seam`'s (RFC-0058 step a2): contract 1 only served; 2 adds `perception.pace {moving}`
-> `{moving}` (Q31): whether the robot is driving or stands to look, so that fewer pictures are taken on the way.

A served result may also have `toward` (2026-12-30): `[{kind, x, y, bearing_deg}]`, a thing the goal named that is in the picture and has no depth, so no place: the camera's place on the robot and the
direction from it, in the robot's frame. Close by it is all a camera with a nearest depth can say. It is no detection; the recording leaves it out, since the call's record holds the pixel.

Standard library only and importing nothing of the repository's but the camera contract's nine detection keys, which a perception detection carries with an optional
`evidence` object beside them (`cameracontract._check_detection` requires exactly the nine, so the seam has its own check).
"""

from runfile.cameracontract import DETECTION_KEYS

PERCEPTION_CONTRACT = 2       # 2 (2026-12-28, the operator): `perception.pace`, the one thing a navigator tells the process
STATUSES = ("answer", "unavailable")
# the gateway's reasons for an ask (RFC-0052 section 1.1); `goal_ended` is in the call record only, never in a result: the goal is over when it occurs (Q27)
GATEWAY_REASONS = ("timeout", "over_budget", "parse_failure", "cache_miss", "refused", "unavailable")
# the process's own: no frame from the image socket, no camera at all, the per-goal cap (3.9.3), and the state before the first ask has finished
OWN_REASONS = ("no_frame", "no_camera", "goal_cap", "mission_budget", "starting")
REASONS = GATEWAY_REASONS + OWN_REASONS
# `final`: the process will make no further ask in this goal (3.2's table); `refused` is final only after REFUSED_FINAL_N in a row (a configuration error that retrying only repeats)
ALWAYS_FINAL = ("over_budget", "cache_miss", "no_camera", "goal_cap", "mission_budget")
REFUSED_FINAL_N = 3
RESULT_KEYS = ("wall_ns", "seq", "status", "final", "captured_at_ns", "answered_at_ns", "detections", "dropped")
TOWARD_KEYS = ("kind", "x", "y", "bearing_deg")
RECORDED_KEYS = ("frame_id", "request_sha256")      # what the recording adds to the result: the ask's frame and its line in /perception/calls
METHODS = ("hello", "perception.info", "perception.detect", "perception.pace")
INFO_KEYS = ("period_s", "range_m", "max_answer_age_s", "segment", "budget")


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _text(v) -> bool:
    return isinstance(v, str) and bool(v)


def is_final(reason: str | None, refused_in_a_row: int = 0) -> bool:
    """Whether a result with this reason is the process's last in the goal."""
    return reason in ALWAYS_FINAL or (reason == "refused" and refused_in_a_row >= REFUSED_FINAL_N)


def _check_detection(where: str, d) -> list:
    if not isinstance(d, dict):
        return [f"{where} is {d!r}, not an object"]
    out = []
    keys = set(d) - {"evidence"}
    if keys != set(DETECTION_KEYS):
        out.append(f"{where}: keys are {sorted(d)}, must be exactly {sorted(DETECTION_KEYS)} and optionally evidence")
    for k in ("kind", "source"):
        if k in d and not _text(d[k]):
            out.append(f"{where}: {k} is {d[k]!r}, not a non-empty string")
    bad = [k for k in DETECTION_KEYS if k not in ("kind", "source") and k in d and not _number(d[k])]
    out += [f"{where}: {k} is {d[k]!r}, not a number" for k in bad]
    if "evidence" in d and not isinstance(d["evidence"], dict):
        out.append(f"{where}: evidence is {d['evidence']!r}, not an object")
    if bad:
        return out
    if "confidence" in d and not 0 <= d["confidence"] <= 1:
        out.append(f"{where}: confidence {d['confidence']!r} is outside 0 to 1")
    for k in ("radius", "range_m"):
        if k in d and d[k] < 0:
            out.append(f"{where}: {k} {d[k]!r} is below 0")
    if "z0" in d and "z1" in d and d["z0"] > d["z1"]:
        out.append(f"{where}: z0 {d['z0']!r} is above z1 {d['z1']!r}")
    return out


def check_result(result, recorded: bool = False) -> list:
    """The problems in one result: as the socket serves it (`recorded` False: it has `wall_ns`) or as the recording holds it (`recorded` True: no `wall_ns`, and the ask's
    `frame_id` and `request_sha256`, each text or null)."""
    if not isinstance(result, dict):
        return [f"the result is {result!r}, not an object"]
    want = {k for k in RESULT_KEYS if recorded is False or k != "wall_ns"} | ({*RECORDED_KEYS} if recorded else set())
    optional = {"reason"} if recorded else {"reason", "toward"}
    out = []
    if not want <= set(result) or set(result) - want - optional:
        out.append(f"keys are {sorted(result)}, must be {sorted(want)} and optionally {' and '.join(sorted(optional))}")
        return out
    if not recorded and not _int(result["wall_ns"]):
        out.append(f"wall_ns is {result['wall_ns']!r}, not an integer")
    if not _int(result["seq"]) or result["seq"] < 0:
        out.append(f"seq is {result['seq']!r}, not an integer of 0 or more")
    if result["status"] not in STATUSES:
        out.append(f"status is {result['status']!r}, not one of {list(STATUSES)}")
    if not isinstance(result["final"], bool):
        out.append(f"final is {result['final']!r}, not a boolean")
    for k in ("captured_at_ns", "answered_at_ns") + (RECORDED_KEYS if recorded else ()):
        v = result[k]
        if v is not None and not (_int(v) if k.endswith("_ns") else _text(v)):
            out.append(f"{k} is {v!r}, not {'an integer' if k.endswith('_ns') else 'a string'} or null")
    if result["status"] == "unavailable":
        if result.get("reason") not in REASONS:
            out.append(f"an unavailable result's reason is {result.get('reason')!r}, not one of {list(REASONS)}")
        if result["detections"] != []:
            out.append("an unavailable result has detections: it is no information, never something seen")
    elif result["status"] == "answer" and "reason" in result:
        out.append(f"an answer has a reason ({result['reason']!r})")
    if result["seq"] == 0 and (result["status"] != "unavailable" or result.get("reason") != "starting" or result["answered_at_ns"] is not None):
        out.append("seq 0 is unavailable, reason starting, with no answered_at_ns")
    if result["seq"] != 0 and result["answered_at_ns"] is None:
        out.append("a finished ask has answered_at_ns")
    found = result["detections"]
    if not isinstance(found, list):
        out.append(f"detections is {found!r}, not a list")
    else:
        for i, d in enumerate(found):
            out += _check_detection(f"detections[{i}]", d)
    toward = result.get("toward", [])
    if not isinstance(toward, list) or not all(isinstance(d, dict) and set(d) == set(TOWARD_KEYS) and _text(d["kind"]) and all(_number(d[k]) for k in TOWARD_KEYS[1:]) for d in toward):
        out.append(f"toward is {toward!r}, not a list of {{{', '.join(TOWARD_KEYS)}}}")
    elif toward and result["status"] != "answer":
        out.append("an unavailable result has directions: it is no information, never something seen")
    dropped = result["dropped"]
    if not isinstance(dropped, list) or not all(isinstance(d, dict) and set(d) == {"label", "n"} and _text(d["label"]) and _int(d["n"]) and d["n"] > 0 for d in dropped):
        out.append(f"dropped is {dropped!r}, not a list of {{label, n}}")
    return out


def _check_hello(result) -> list:
    if not isinstance(result, dict):
        return [f"hello: the result is {result!r}, not an object"]
    out = []
    if result.get("contract") != PERCEPTION_CONTRACT:
        out.append(f"hello: contract is {result.get('contract')!r}, the navigator reads {PERCEPTION_CONTRACT}")
    if result.get("name") != "outpost-perception":
        out.append(f"hello: name is {result.get('name')!r}, not 'outpost-perception'")
    labels = result.get("labels")
    if not (isinstance(labels, list) and all(_text(x) for x in labels)):
        out.append(f"hello: labels is {labels!r}, not a list of kind names")
    return out


def _check_info(result) -> list:
    if not isinstance(result, dict):
        return [f"perception.info: the result is {result!r}, not an object"]
    out = []
    if set(result) != set(INFO_KEYS):
        return [f"perception.info: keys are {sorted(result)}, must be exactly {sorted(INFO_KEYS)}"]
    for k in ("period_s", "range_m", "max_answer_age_s"):
        if not (_number(result[k]) and result[k] > 0):
            out.append(f"perception.info: {k} is {result[k]!r}, not a number above 0")
    if not _text(result["segment"]):
        out.append(f"perception.info: segment is {result['segment']!r}, not a string")
    b = result["budget"]
    if b is not None and not (isinstance(b, dict) and set(b) == {"spent_usd", "max_usd"} and all(_number(v) for v in b.values())):
        out.append(f"perception.info: budget is {b!r}, not null or {{spent_usd, max_usd}}")
    return out


def check_perception(call) -> list:
    """The problems found in a seam's answers to hello, perception.info, perception.detect and perception.pace; empty when it conforms. A call that raises is a problem, not a crash.
    It leaves the pace at standing, which is what a seam starts with."""
    out = []
    for method, params, check in (("hello", {}, _check_hello), ("perception.info", {}, _check_info),
                                  ("perception.detect", {}, lambda r: [f"perception.detect: {p}" for p in check_result(r)]),
                                  ("perception.pace", {"moving": False}, lambda r: [] if r == {"moving": False} else [f"perception.pace: {r!r}, not the pace it was given"])):
        try:
            result = call(method, params)
        except Exception as e:
            out.append(f"{method}: the call raised {type(e).__name__}: {e}")
            continue
        out += check(result)
    return out
