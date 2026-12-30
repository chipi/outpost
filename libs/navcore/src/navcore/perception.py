"""The navigator's reading of a model's answers (RFC-0053 3.2 and 3.8.3, RFC-0058 sections 5 and 6, step a3): what the perception process serves on the seam `--perception` names.

An answer is seconds old when it arrives, so it is placed with the navigator's own odometry at the picture's capture (`PoseTrail`), mapped with the belief of now, and never with the pose of
now. `Intake.take` decides what one served result is worth, with no socket and no thread: nothing (the same answer again, or no information), or its detections and the pose to place them by.
`watch` is the thread that asks, places and records. It never reads an empty or missing answer as absence: nothing here calls `SemanticMap.forget`, and no perceived kind is a landmark.
"""

from __future__ import annotations

import collections
import dataclasses
import math
from pathlib import Path

from navcore import capture
from navcore.client import Rpc
from navcore.clock import time, wait
from runfile.perceptioncontract import PERCEPTION_CONTRACT, check_result
from worldmodel.semantic_map import Detection

POLL_S = 0.25           # chosen: how often the socket is asked; an answer comes every few seconds and waits at most this long
PLACED_KEEP = 64        # the placed answers a goal may still ask about: many more than one heading or one arrival waits for
SURE_TRIES = 3          # corrections come a few a second and the two reads take microseconds: a second try is rare
TRAIL_HZ = 100.0        # the fastest state stream the trail is sized for (20 Hz today): a bound on its memory, not a rate


class PerceptionClient:
    def __init__(self, path: Path, timeout: float = 5.0):
        self._rpc = Rpc(Path(path), timeout=timeout)
        try:
            hello = self._rpc.call("hello")
            if hello.get("contract") != PERCEPTION_CONTRACT:
                raise ValueError(f"perception socket {path}: contract {hello.get('contract')!r}, this navigator reads {PERCEPTION_CONTRACT}")
            self.labels = list(hello["labels"])
            self._ask = {"too_near": True} if "too_near" in hello.get("also", ()) else {}        # one that cannot say it is asked for what it can
            self.info = self._rpc.call("perception.info")        # period_s, range_m, max_answer_age_s, segment, budget
        except BaseException:
            self._rpc.close()
            raise

    def detect(self) -> dict:
        result = self._rpc.call("perception.detect", self._ask)
        problems = check_result(result)
        if problems:
            raise ValueError(f"perception.detect breaks its contract: {'; '.join(problems)}")
        return result

    def pace(self, moving: bool) -> None:
        """Tells the process whether the robot is driving or stands to look (contract 2): it takes fewer pictures on the way, and no other word of the run goes to it."""
        self._rpc.call("perception.pace", {"moving": moving})

    def close(self) -> None:
        self._rpc.close()


class PoseTrail:
    """The odometry of the last `span_s` seconds, longer than the navigator's STATE_KEEP: where the robot was when a picture was taken. Appended by the state stream's thread, read by another."""

    def __init__(self, span_s: float):
        self.span_ns = round(span_s * 1e9)
        self._held = collections.deque(maxlen=max(int(span_s * TRAIL_HZ), 2))

    def add(self, t_ns: int, odom: tuple, epoch=None) -> None:
        self._held.append((t_ns, tuple(odom), epoch))
        while self._held[0][0] < t_ns - self.span_ns:
            self._held.popleft()

    def at(self, t_ns: int) -> tuple:
        """(the odometry pose at t_ns, why) or (None, why it cannot be told): the rules a depth frame is placed by (`capture`, `Navigator._resolve`)."""
        held = sorted(self._held.copy(), key=lambda s: s[0])
        if not held:
            return None, "no state held"
        if t_ns < held[0][0]:
            return None, "earlier than the oldest state held"
        if t_ns > held[-1][0]:
            return None, "later than the newest state"
        before = [s for s in held if s[0] <= t_ns][-1]
        after = next(s for s in held if s[0] >= t_ns)
        if before[2] != after[2]:
            return None, "the odometry restarted between the two states"
        cap = capture.bracket_cap_ns([(t, None) for t, _, _ in held])
        odom = capture.pose_at([before[:2], after[:2]], t_ns, max_bracket_ns=cap)
        if odom is None:
            return None, f"the bracket, {(after[0] - before[0]) / 1e6:.0f} ms, is wider than the cap, {cap / 1e6:.0f} ms"
        return odom, "at a state's stamp" if before[0] == after[0] else "interpolated"


def is_bearing(d: Detection, range_m: float) -> bool:
    """Whether a detection says a direction and no place: too far (RFC-0058 D4), or cut by the picture's side, so that what is seen may be a part of anything."""
    return is_far(d, range_m) or bool((d.evidence or {}).get("cut"))


def is_far(d: Detection, range_m: float) -> bool:
    """Ranged by the ground plane beyond the camera's range, where one row of pixels is metres of floor."""
    return (d.evidence or {}).get("ranged_by") == "ground_plane" and d.range_m > range_m


class Intake:
    """What the results served so far were worth. `take(result)` is None for a result with nothing new, else what the run records of it:
        {seq, status, reason, final, age_ms, dropped, why, odom, found, bearings}
    `dropped`: None, `perception_late` (older than max_answer_age_s when served) or `perception_unplaced` (the trail cannot say where the robot was); `odom`: the odometry pose at the capture."""

    def __init__(self, info: dict, trail: PoseTrail, latency_ms: float = 0.0):
        self.range_m, self.max_age_ns, self.latency_ms = float(info["range_m"]), round(info["max_answer_age_s"] * 1e9), latency_ms
        self.trail = trail
        self._last = None
        self.why = None                     # the latest reason a result gave for having no answer
        self.placed = collections.deque(maxlen=PLACED_KEEP)     # the placed answers, {captured_ns, at: [(kind, x, y) in the map frame], toward: the same for what was cut by the picture's side}, oldest first (`look` adds them);
        # with something nearer than the camera measures also `too_near`: [(kind, x, y)], the floor it hides and so the farthest it can be, and `stood`: the robot's (x, y) then
        self.looks = collections.deque(maxlen=PLACED_KEEP)      # where each placed answer looked, the camera's pose (x, y, yaw) in the map frame, oldest first (`look` adds them)
        self.moving = False                 # what a goal that looks for something says of the robot (`Seeker`): driving, or standing to look; `watch` passes it on
        self.far = set()                    # the kinds seen too far away to be placed
        self.final = None                   # the reason of the result that said no further ask will come in this goal
        self.counts = {"answers": 0, "placed": 0, "perception_late": 0, "perception_unplaced": 0, "bearings": 0, "unavailable": {}}

    def take(self, result: dict) -> dict | None:
        key = (result["seq"], result["answered_at_ns"])      # a new goal's asks count from 1 again: the time tells them from the last goal's
        if result["seq"] == 0 or key == self._last:
            return None
        self._last = key
        out = {"seq": result["seq"], "status": result["status"], "reason": result.get("reason"), "final": result["final"], "age_ms": None, "dropped": None, "why": None,
               "odom": None, "captured_ns": None, "found": [], "bearings": [], "too_near": []}
        if result["final"]:
            self.final = result.get("reason") or "answer"
        if result["captured_at_ns"] is not None:
            out["age_ms"] = round((result["wall_ns"] - result["captured_at_ns"]) / 1e6)
        if result["status"] != "answer":
            self.why = out["reason"]
            self.counts["unavailable"][out["reason"]] = self.counts["unavailable"].get(out["reason"], 0) + 1
            return out
        self.counts["answers"] += 1
        captured = result["captured_at_ns"]
        if captured is None:
            out["dropped"], out["why"] = "perception_unplaced", "the answer names no capture time"
        elif result["wall_ns"] - captured > self.max_age_ns:
            out["dropped"], out["why"] = "perception_late", f"captured {out['age_ms'] / 1000:.1f} s before it was served, over {self.max_age_ns / 1e9:g} s"
        else:
            out["captured_ns"] = capture.capture_ns(captured, self.latency_ms)
            out["odom"], out["why"] = self.trail.at(out["captured_ns"])
            if out["odom"] is None:
                out["dropped"] = "perception_unplaced"
        if out["dropped"]:
            self.counts[out["dropped"]] += 1
            return out
        self.counts["placed"] += 1
        for d in (Detection(**d) for d in result["detections"]):
            out["bearings" if is_bearing(d, self.range_m) else "found"].append(d)
        self.counts["bearings"] += len(out["bearings"])
        out["too_near"] = list(result.get("too_near", ()))      # no detection, no bearing: it is no reason to drive closer, and no part of a known thing
        if out["too_near"]:
            self.counts["too_near"] = self.counts.get("too_near", 0) + len(out["too_near"])
        self.far |= {d.kind for d in out["bearings"] if is_far(d, self.range_m)}
        return out


def seen(d: Detection) -> dict:
    """A detection as a `sighting` event holds it."""
    return {"kind": d.kind, "x": round(d.x, 3), "y": round(d.y, 3), "radius": d.radius, "z0": round(d.z0, 3), "z1": round(d.z1, 3), "range_m": round(d.range_m, 3),
            "confidence": d.confidence, "source": d.source, **({"evidence": d.evidence} if d.evidence else {})}


def stood(loc, odom: tuple, t_ns: int) -> tuple:
    """(the pose of the picture on the map, how sure it was or None for not known), both of one belief: a correction is taken on another thread, so when one lands between the two they are
    asked again. Only some localisations can say how sure they are (`map_fix@1`); one that says nothing is not known, never sure."""
    ask = getattr(loc, "sure_at", None)
    pose = loc.to_map(odom)
    if ask is None or pose is None:
        return pose, None
    for _ in range(SURE_TRIES):
        sure, again = ask(t_ns), loc.to_map(odom)
        if again == pose:
            return pose, sure
        pose = again
    return pose, None


def seen_from(d: Detection, pose: tuple, sure: dict | None) -> Detection:
    """The detection with where it was seen from in its evidence: the robot's pose, the thing from there (x ahead, y left) and how sure the pose was. It is kept so that a thing can be placed
    again when the pose turns out wrong; nothing decides by it."""
    return dataclasses.replace(d, evidence={**(d.evidence or {}), "seen_from": {"pose": [round(v, 4) for v in pose], "at": [round(d.x, 3), round(d.y, 3)], "sure": sure}})


def on_map(n: dict, pose: tuple) -> tuple:
    """A point of the robot's frame, from where the robot stood."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return pose[0] + c * n["x"] - s * n["y"], pose[1] + s * n["x"] + c * n["y"]


def look(nav, client, intake: Intake, hfov_deg: float) -> dict | None:
    """One question to the seam, and what follows from a new answer: the run's `perception` event, and for a placed one its `sighting` and the semantic map. Returns what `take` gave."""
    if nav.localisation.pose() is None or (nav.frames_on and nav.loc.memory_pending()):
        return None             # asked again shortly: the answer is still there, and its objects would land in the frame the belief is leaving
    got = intake.take(client.detect())
    if got is None:
        return None
    pose, sure = stood(nav.localisation, got["odom"], got["captured_ns"]) if got["odom"] is not None else (None, None)
    near = [(n["kind"], *on_map(n, pose)) for n in got["too_near"]] if pose is not None else []
    nav.record(event="perception", **{k: got[k] for k in ("seq", "status", "reason", "final", "age_ms", "dropped", "why")},
               found=len(got["found"]), bearings=[{"kind": d.kind, "bearing_deg": round(math.degrees(math.atan2(d.y, d.x)), 1)} for d in got["bearings"]],
               **({"too_near": [{"kind": k, "x": round(x, 3), "y": round(y, 3)} for k, x, y in near], "stood": [round(v, 3) for v in pose[:2]]} if near else {}))
    if pose is None:
        return got
    intake.looks.append(tuple(pose))
    nav.record(event="sighting", pose=[round(v, 4) for v in pose], hfov_deg=hfov_deg, range_m=intake.range_m, seen=[seen(d) for d in got["found"]], seq=got["seq"], age_ms=got["age_ms"])
    cut = [d for d in got["bearings"] if not is_far(d, intake.range_m)]
    with nav._sem_lock:
        changes = nav.semantic.integrate([seen_from(d, pose, sure) for d in got["found"]], pose, time.monotonic() - nav._t0)
        nav.semantic.in_part(cut, pose)
        if getattr(nav, "sighted_costs", False):        # what is in the way since it was seen is out of it again when its place is shown without it
            changes += nav.semantic.forget(pose, hfov_deg, intake.range_m, nav._map_raw, time.monotonic() - nav._t0, sighted=True)
        objects = [o.summary() for o in nav.semantic.objects] if got["found"] or changes else None
    parts = [(d.kind, d.part().moved(pose)) for d in got["found"]]
    toward = [(d.kind, d.part().moved(pose)) for d in cut]
    intake.placed.append({"captured_ns": got["captured_ns"], "at": [(k, q.x, q.y) for k, q in parts], "toward": [(k, q.x, q.y) for k, q in toward],
                          **({"too_near": near, "stood": tuple(pose[:2])} if near else {})})      # after the map has it: a reader of this finds the object there
    if objects is not None:
        nav.record(event="semantic", changes=[[c, o.oid] for c, o in changes], objects=objects)
    return got


def watch(nav, client, intake: Intake, hfov_deg: float, lost_after_s: float, poll_s: float = POLL_S, clock=lambda: time.monotonic()) -> None:
    """Asks until the navigator closes. A failure is said once each and never stops the run or the asking; a model silent for `lost_after_s` is `perception_lost`, once per silence."""
    said, heard, lost, told = set(), clock(), False, False
    while not wait(nav._closing, poll_s):
        try:
            if intake.moving != told:
                moving = intake.moving
                client.pace(moving)
                told = moving
            got = look(nav, client, intake, hfov_deg)
        except Exception as e:  # noqa: BLE001 - as the camera's look: it must not stop the run, nor stop looking
            if nav._closing.is_set():
                break           # the goal ended and closed the link while this call waited: no failure of the camera
            got, why = None, f"the perception socket: {type(e).__name__}: {e}"
            if why not in said:
                said.add(why)
                nav.record(event="camera_failed", why=why)
                nav.anomaly("camera_failed", why, values={"why": why, "period_s": poll_s})
        if got is not None and got["status"] == "answer":
            heard, lost = clock(), False
        elif not lost and clock() - heard > lost_after_s:
            lost = True
            nav.anomaly("perception_lost", f"no answer from the model for {lost_after_s:g} s", values={"lost_after_s": lost_after_s, "final": intake.final, "counts": intake.counts})
