"""The navigator's reading of a model's late answers (navcore.perception; RFC-0053 3.2, 3.8.3; RFC-0058 sections 5, 6 and 10.1, step a3), against a scripted stand-in on the perception socket: no
process, no model, no simulator. An answer is placed where the robot stood when the picture was taken; one that is too old or cannot be placed is dropped and counted, never placed with the pose
of now; the same answer counts once; no information is never absence; three answers confirm; a far ground-plane detection is a direction and confirms nothing.
Run: cd libs/navcore && uv run python tests/test_perception.py"""

import collections
import json
import math
import socketserver
import tempfile
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace

from navcore import anomaly
from navcore.generic import CoreNavigator
from navcore.perception import Intake, PerceptionClient, PoseTrail, look, watch
from navcore.seen import ARRIVAL_ANSWERS, Seeker
from runfile import jsonrpc, perceptioncontract as pc
from worldmodel.objects import Limits
from worldmodel.semantic_map import SemanticMap

from support import check, finish

S = 1_000_000_000
T0 = 1_798_200_000 * S
INFO = {"period_s": 3.0, "range_m": 4.0, "max_answer_age_s": 8.0, "segment": "vision.point", "budget": None}
KINDS = {"red_cube": {"aliases": ["red cube"]}, "green_cube": {}}
LIMITS = Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26)
tmp = Path(tempfile.mkdtemp(prefix="np-"))


def det(kind="red_cube", x=1.0, y=0.0, ranged="depth", rng=None):
    return {"kind": kind, "x": x, "y": y, "radius": 0.05, "z0": 0.0, "z1": 0.1, "range_m": math.hypot(x, y) if rng is None else rng, "confidence": 0.5, "source": "perception:stand-in",
            "evidence": {"ranged_by": ranged}}


def answer(seq, captured, *dets, age_s=3.0):
    return {"wall_ns": captured + round(age_s * S), "seq": seq, "status": "answer", "final": False, "captured_at_ns": captured, "answered_at_ns": captured + round((age_s - 0.1) * S),
            "detections": list(dets), "dropped": []}


def silent(seq, reason, final=False):
    return {"wall_ns": T0, "seq": seq, "status": "unavailable", "reason": reason, "final": final, "captured_at_ns": None, "answered_at_ns": T0 + seq, "detections": [], "dropped": []}


def trail(seconds=12.0, hz=20, skip=(), epoch=lambda k: 0, turn=0.5):
    """A robot that walks 0.5 m/s along x and turns: state k is at T0 + k/hz."""
    t = PoseTrail(11.0)
    for k in range(int(seconds * hz) + 1):
        if k not in skip:
            t.add(T0 + k * S // hz, (0.5 * k / hz, 0.0, turn * k / hz), epoch(k))
    return t


NOW = T0 + 12 * S

# the trail
odom, why = trail().at(T0 + 9 * S + S // 40)
check("a picture 3 s old: the pose between the two states round its capture, x and heading", odom is not None and math.isclose(odom[0], 0.5 * 9.025, abs_tol=1e-6) and math.isclose(odom[2], 0.5 * 9.025 - 2 * math.pi * (0.5 * 9.025 > math.pi), abs_tol=1e-6), (odom, why))
check("... and it is not the pose of now, which is 1.5 m on", odom is not None and 6.0 - odom[0] > 1.4, odom)
check("the trail reaches past the navigator's 2 s of states, and lets go of what is older than its span", trail().at(T0 + 2 * S)[0] is not None and trail().at(T0 + S // 2) == (None, "earlier than the oldest state held"))
check("a capture later than the newest state is not placed", trail().at(NOW + S) == (None, "later than the newest state"))
got = trail(skip=range(181, 185)).at(T0 + 9 * S + S // 10)
check("a bracket wider than two and a half spacings (states were lost) is not placed", got[0] is None and "wider than the cap" in got[1], got)
got = trail(epoch=lambda k: int(k > 180)).at(T0 + 9 * S + S // 40)
check("two states of two epochs are not joined: the odometry restarted", got == (None, "the odometry restarted between the two states"), got)
check("an empty trail places nothing", PoseTrail(11.0).at(T0)[0] is None)

# the intake
i = Intake(INFO, trail())
check("before any ask has finished there is nothing to take", i.take({**silent(0, "starting"), "answered_at_ns": None}) is None and i.counts["unavailable"] == {})
a = answer(1, T0 + 9 * S, det())
first = i.take(a)
check("an answer is placed by the odometry at its capture, with its age", first["dropped"] is None and math.isclose(first["odom"][0], 4.5) and first["age_ms"] == 3000 and len(first["found"]) == 1, first)
check("the same answer again is nothing: it is counted once", i.take({**a, "wall_ns": a["wall_ns"] + S}) is None and i.counts["answers"] == 1)
late = i.take(answer(2, T0 + 3 * S, det(), age_s=8.5))
check("an answer older than max_answer_age_s is dropped as perception_late, though the trail could place it", late["dropped"] == "perception_late" and late["found"] == [] and late["odom"] is None and trail().at(T0 + 3 * S)[0] is not None, late)
un = i.take(answer(3, T0 - 5 * S, det(), age_s=2.0))
check("an answer the trail cannot place is dropped as perception_unplaced: no pose is made up", un["dropped"] == "perception_unplaced" and un["found"] == [] and un["odom"] is None, un)
far = i.take(answer(4, T0 + 9 * S, det(x=4.2, ranged="ground_plane"), det("green_cube", x=4.2), det("green_cube", x=2.0, ranged="ground_plane")))
check("beyond the camera's range a ground-plane detection is a bearing; one ranged by depth, or near, is a place", [d.kind for d in far["bearings"]] == ["red_cube"] and len(far["found"]) == 2, far)
check("no information is counted by its reason and has no detection", i.take(silent(5, "timeout"))["found"] == [] and i.counts["unavailable"] == {"timeout": 1})
i.take(silent(6, "goal_cap", final=True))
check("a final result is remembered: no further answer will come in this goal", i.final == "goal_cap")
check("a new goal's first answer is new, though its seq was seen before", i.take({**answer(1, T0 + 10 * S, det()), "answered_at_ns": T0 + 11 * S}) is not None)
check("the counters", i.counts == {"answers": 5, "placed": 3, "perception_late": 1, "perception_unplaced": 1, "bearings": 1, "unavailable": {"timeout": 1, "goal_cap": 1}}, i.counts)


# the navigator's own thread, on a stand-in seam
class Seam:
    def __init__(self, name):
        self.path, self.now, self.asked, self.contract = tmp / name, {**silent(0, "starting"), "answered_at_ns": None}, 0, pc.PERCEPTION_CONTRACT
        self.paces = []
        seam = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    self.wfile.write((json.dumps(jsonrpc.answer(line, seam.call)) + "\n").encode())
                    self.wfile.flush()

        socketserver.ThreadingUnixStreamServer.daemon_threads = True
        self.server = socketserver.ThreadingUnixStreamServer(str(self.path), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def call(self, method, params):
        if method == "hello":
            return {"name": "outpost-perception", "version": "0", "contract": self.contract, "labels": list(KINDS)}
        if method == "perception.info":
            return INFO
        if method == "perception.detect":
            self.asked += 1
            return self.now
        if method == "perception.pace":
            self.paces.append(params["moving"])
            return {"moving": params["moving"]}
        raise jsonrpc.UnknownMethod(method)


class Place:
    """A localisation whose map frame is the odometry shifted by `off` m in x: a correction made after the picture was taken moves the object with it."""
    off = 0.0

    def pose(self):
        return (6.0 + self.off, 0.0, 0.0)

    def to_map(self, odom):
        return (odom[0] + self.off, odom[1], odom[2])


def navigator():
    nav = object.__new__(CoreNavigator)
    nav.rows, nav.said = [], []
    nav.record = lambda **row: nav.rows.append(row)
    nav.anomaly = lambda kind, summary, **f: nav.said.append((kind, summary))
    nav.localisation, nav.frames_on, nav.limits = Place(), False, LIMITS
    nav._sem_lock, nav._closing, nav._t0 = threading.Lock(), threading.Event(), time.monotonic()
    nav.semantic = SemanticMap(KINDS, limits=LIMITS)
    return nav


seam = Seam("a.sock")
client = PerceptionClient(seam.path)
check("the stand-in keeps the contract", pc.check_perception(seam.call) == [], pc.check_perception(seam.call))
nav, straight = navigator(), trail(turn=0.0)
intake = Intake(INFO, straight)
for n, (cap, ahead) in enumerate(((9, 1.5), (10, 1.0), (11, 0.5)), 1):      # the cube stands at x = 6.0: nearer in each picture
    seam.now = answer(n, T0 + cap * S, det(x=ahead), age_s=1.0)
    look(nav, client, intake, 69.0)
    look(nav, client, intake, 69.0)
    o = nav.semantic.objects
    check(f"answer {n}: one object, where the cube is, {'confirmed' if n == 3 else 'not confirmed yet'}", len(o) == 1 and math.isclose(o[0].x, 6.0, abs_tol=1e-6) and o[0].n == n and o[0].confirmed is (n == 3), [(q.x, q.n) for q in o])
sight = [r for r in nav.rows if r["event"] == "sighting"]
check("each answer is one sighting, at the pose of the capture, with its seq and age", [s["pose"][0] for s in sight] == [4.5, 5.0, 5.5] and [s["seq"] for s in sight] == [1, 2, 3] and all(s["age_ms"] == 1000 and s["hfov_deg"] == 69.0 for s in sight), sight)
seam.now = silent(4, "timeout")
before = [(q.x, q.n, q.misses) for q in nav.semantic.objects]
look(nav, client, intake, 69.0)
seam.now = answer(5, T0 + 11 * S, age_s=1.0)
look(nav, client, intake, 69.0)
check("no information, and an answer with nothing in it, leave the map as it was: neither is absence", [(q.x, q.n, q.misses) for q in nav.semantic.objects] == before)
for n in range(6, 10):
    seam.now = answer(n, T0 + 11 * S, det("green_cube", x=4.5, ranged="ground_plane"), age_s=1.0)
    look(nav, client, intake, 69.0)
check("four far ground-plane answers put no object on the map; the run says the direction", all(q.kind != "green_cube" for q in nav.semantic.objects) and nav.rows[-2]["bearings"] == [{"kind": "green_cube", "bearing_deg": 0.0}], nav.rows[-2])
cut = det("green_cube", x=1.0, y=0.5)
cut["evidence"]["cut"] = True
for n in range(20, 24):
    seam.now = answer(n, T0 + 11 * S, cut, age_s=1.0)
    look(nav, client, intake, 69.0)
check("a thing cut by the picture's side is a direction too, however near: nothing on the map, and never 'too far to say where'", all(q.kind != "green_cube" for q in nav.semantic.objects)
      and nav.rows[-2]["bearings"] == [{"kind": "green_cube", "bearing_deg": 26.6}], nav.rows[-2:])
fresh = Intake(INFO, trail())
fresh.take(answer(1, T0 + 9 * S, cut))
check("... and the end of a search does not say it was too far", fresh.far == set() and fresh.counts["bearings"] == 1, fresh.far)
check("... it is kept as where to look next, apart from what was placed", intake.placed[-1]["at"] == [] and [(k, round(x, 2), round(y, 2)) for k, x, y in intake.placed[-1]["toward"]] == [("green_cube", 6.5, 0.5)], intake.placed[-1])
# too near for the depth camera: a direction of a kind of its own, asked for only of a process that can say it
asked = []
seam.call, plain_call = (lambda method, params: asked.append((method, params)) or {**plain_call(method, params), **({"also": ["too_near"]} if method == "hello" else {})}), seam.call
knows = PerceptionClient(seam.path)
seam.now = {**answer(30, T0 + 11 * S, age_s=1.0), "too_near": [{"kind": "green_cube", "x": 0.5, "y": 0.1}]}
far_before = set(intake.far)
in_part, had = [], [(q.kind, q.x, q.n) for q in nav.semantic.objects]
whole, nav.semantic.in_part = nav.semantic.in_part, lambda cut, pose: in_part.extend(cut)
look(nav, knows, intake, 69.0)
nav.semantic.in_part = whole
knows.close()
seam.call = plain_call
check("a process that says it can is asked for what was too near to be placed", ("perception.detect", {"too_near": True}) in asked, asked)
check("such a thing is kept with where the robot stood, on the map", [(k, round(x, 2), round(y, 2)) for k, x, y in intake.placed[-1].get("too_near", ())] == [("green_cube", 6.0, 0.1)], intake.placed[-1])
check("... it is no object, nor a part of one", [(q.kind, q.x, q.n) for q in nav.semantic.objects] == had and in_part == [])
check("... nor one that is far or cut: neither sends the robot closer to it", intake.placed[-1]["toward"] == [] and intake.placed[-1]["at"] == [] and intake.far == far_before, (intake.placed[-1], intake.far))
check("... the run says where, and from where, and counts it", intake.counts.get("too_near") == 1 and nav.rows[-2].get("too_near") == [{"kind": "green_cube", "x": 6.0, "y": 0.1}] and nav.rows[-2].get("stood") == [5.5, 0.0], (intake.counts, nav.rows[-2]))
# arrived at a known thing, close by and to one side, the picture often cuts it: it is still there (11 such sightings in the three drives of 2026-12-30)
def arrived(place, key):
    seeker = object.__new__(Seeker)
    seeker.nav = SimpleNamespace(limits=LIMITS, intake=SimpleNamespace(moving=True, placed=[{"captured_ns": 2, "at": [], "toward": [], key: [("red_cube", *place)]}] * ARRIVAL_ANSWERS))
    seeker.now_ns, seeker.over, seeker.wait_s, seeker.wanted = (lambda: 1), (lambda: False), 1.0, {"red_cube": "red cube"}
    return seeker.still_there(SimpleNamespace(kind="red_cube", x=2.0, y=0.0))


check("on arrival a cut sighting at the thing's known place says it is there; one elsewhere does not", arrived((2.05, 0.05), "toward") is None and arrived((2.05, 0.05), "at") is None
      and "target_not_where_it_was" in arrived((2.6, 0.0), "toward"), (arrived((2.05, 0.05), "toward"), arrived((2.6, 0.0), "toward")))
nav.localisation.off = 0.05
seam.now = answer(10, T0 + 11 * S, det("green_cube", x=1.0), age_s=1.0)
look(nav, client, intake, 69.0)
check("a correction of the belief since the capture is applied", any(q.kind == "green_cube" and math.isclose(q.x, 6.55, abs_tol=1e-6) for q in nav.semantic.objects), [(q.kind, q.x) for q in nav.semantic.objects])
# where a thing was seen from, and how sure that was, is kept with the sighting; it decides nothing
class Sure(Place):
    """A localisation that says how sure it is. `lands`: corrections of 0.2 m that come while it is asked, one a time."""
    def __init__(self, says, lands=0):
        self.says, self.lands, self.asked = says, lands, []

    def sure_at(self, t_ns):
        self.asked.append(t_ns)
        if self.lands:
            self.lands, self.off = self.lands - 1, self.off + 0.2
        return self.says


def seen_with(loc):
    n = navigator()
    n.localisation, i = loc, Intake(INFO, straight)
    for k, (cap, ahead, side) in enumerate(((9, 1.5, 0.0), (10, 1.0, 0.04), (11, 0.5, 0.0), (11, 0.9, 0.6)), 1):
        seam.now = answer(k, T0 + cap * S, det(x=ahead, y=side), age_s=1.0)
        look(n, client, i, 69.0)
    return n, i


SAYS = {"m": 0.045, "rad": 0.01, "view_s": 0.3}
told, mute, unknown = Sure(SAYS), Place(), Sure(None)
(a_nav, a_in), (b_nav, b_in), (c_nav, _) = seen_with(told), seen_with(mute), seen_with(unknown)
first = a_nav.semantic.objects[0].evidence[0]
check("a sighting keeps the robot's pose at the picture, the thing from there, and how sure the pose was", first["seen_from"] == {"pose": [4.5, 0.0, 0.0], "at": [1.5, 0.0], "sure": SAYS} and first["ranged_by"] == "depth", first)
check("the sureness is asked for the picture's own time", told.asked[0] == T0 + 9 * S, told.asked)
check("a localisation that cannot say, and one that does not know, are kept as not known", all(n.semantic.objects[0].evidence[0]["seen_from"]["sure"] is None for n in (b_nav, c_nav)))
bare = lambda n: [{**o.summary(), "evidence": None} for o in n.semantic.objects]
strip = lambda n: [{k: v for k, v in r.items() if k != "objects"} for r in n.rows]
check("it only records: the same objects, places, events and placed answers with and without it", len(bare(a_nav)) == 2 and bare(a_nav) == bare(b_nav) == bare(c_nav) and strip(a_nav) == strip(b_nav) and list(a_in.placed) == list(b_in.placed)
      and list(a_in.looks) == list(b_in.looks), (bare(a_nav), bare(b_nav)))


def one(loc):
    n = navigator()
    n.localisation = loc
    seam.now = answer(1, T0 + 9 * S, det(x=1.5), age_s=1.0)
    look(n, client, Intake(INFO, straight), 69.0)
    o = n.semantic.objects[0]
    return o, o.evidence[0]["seen_from"]


o, kept = one(Sure(SAYS, lands=1))
check("a correction that lands while the sureness is asked: pose, thing and sureness are of one belief", kept["sure"] == SAYS and math.isclose(kept["pose"][0] + kept["at"][0], o.x, abs_tol=1e-3) and math.isclose(o.x, 6.2, abs_tol=1e-6), (kept, o.x))
o, kept = one(Sure(SAYS, lands=99))
check("one that never stands still is kept as not known, and the thing is still placed", kept["sure"] is None and math.isclose(kept["pose"][0] + kept["at"][0], o.x, abs_tol=1e-3), (kept, o.x))
nav.frames_on, nav.loc, asked = True, types.SimpleNamespace(memory_pending=lambda: True), seam.asked
seam.now = answer(11, T0 + 11 * S, det(), age_s=1.0)
check("while the map's frame is being moved the seam is not asked", look(nav, client, intake, 69.0) is None and seam.asked == asked)
nav.loc.memory_pending = lambda: False
check("... and the answer is taken once it has moved, not lost", look(nav, client, intake, 69.0)["seq"] == 11)

# the thread: a silent model, and a socket that goes
nav = navigator()
seam.now = silent(1, "timeout")
paced = Intake(INFO, straight)
seam.paces.clear()
t = threading.Thread(target=watch, args=(nav, client, paced, 69.0, 0.2, 0.02), daemon=True)
t.start()
time.sleep(0.8)
check("a model silent for lost_after_s is perception_lost, once", [k for k, _ in nav.said] == ["perception_lost"], nav.said)
seam.now = {"seq": 1}
time.sleep(0.3)
check("an answer that breaks the contract is a failure said once, and the asking goes on", [k for k, _ in nav.said].count("camera_failed") == 1 and t.is_alive(), nav.said)
seam.now = answer(2, T0 + 11 * S, det(), age_s=1.0)
time.sleep(0.3)
check("... so the next good answer is taken", len(nav.semantic.objects) == 1)
check("a goal that says nothing of driving tells the seam nothing", seam.paces == [], seam.paces)
for moving in (True, False):
    paced.moving = moving
    time.sleep(0.2)
check("the seam is told that the robot drives, then that it stands, once each", seam.paces == [True, False], seam.paces)
nav._closing.set()
t.join(2)
check("the thread ends with the navigator", not t.is_alive())
check("perception_lost is a known anomaly", "perception_lost" in anomaly.KINDS)
client.close()
seam.contract = 1
try:
    PerceptionClient(seam.path)
    said = "taken"
except ValueError as e:
    said = str(e)
check("a seam of another contract is refused", "contract 1" in said, said)

# the navigator's method: the profile's own numbers, and the trail its state stream feeds
seam.contract = pc.PERCEPTION_CONTRACT
seam.now = {**silent(0, "starting"), "answered_at_ns": None}
nav = navigator()
nav.semantic = None
nav._state_seen, nav._state_gap, nav._states, nav._pending, nav._beat = None, 0.0, collections.deque(maxlen=40), None, None
nav.localisation.on_odom = lambda t_ns, odom: None
state = lambda k: {"t_ns": T0 + k * S // 20, "epoch": 0, "odom": {"position": [0.025 * k, 0.0, 0.0], "yaw": 0.0}}
nav._on_state(state(0))
check("a navigator that reads no answers keeps no trail", nav._trail is None)
nav.profile = {"sensors": {"range": {}}}
try:
    nav.enable_perception(PerceptionClient(seam.path), KINDS)
    said = "enabled"
except ValueError as e:
    said = str(e)
check("a profile with no perception sensor is refused", "no perception sensor" in said, said)
nav.profile = {"sensors": {"perception": {"lost_after_s": 30.0}, "oak": {"kind": "depth_image", "source": "image", "hfov_deg": 69.0}}}
nav.enable_perception(PerceptionClient(seam.path), KINDS)
for k in range(1, 200):
    nav._on_state(state(k))
check("... and one that does keeps it from its state stream, past the 40 states", len(nav._states) == 40 and nav._trail.at(T0 + S)[0] == (0.5, 0.0, 0.0), nav._trail.at(T0 + S))
seam.now = answer(1, T0 + 5 * S, det(), age_s=4.0)
end = time.monotonic() + 5
while time.monotonic() < end and not nav.semantic.objects:
    time.sleep(0.02)
check("an answer 4 s old reaches the map through the navigator's own thread, where the robot stood", nav.semantic.objects and math.isclose(nav.semantic.objects[0].x, 3.5, abs_tol=1e-6), [o.x for o in nav.semantic.objects])
nav._closing.set()
nav.limits = None
try:
    nav.enable_perception(PerceptionClient(seam.path), KINDS)
    said = "enabled"
except ValueError as e:
    said = str(e)
check("a robot with no object limits is refused (the LEGO robots', until step a4)", "no limits" in said, said)

# a real model's answers, on the run that paid for them: the navigator's own recorded odometry places them on the cubes
run = json.loads((Path(__file__).parent / "fixtures" / "perception_paid_run.json").read_text())
fx, fy, fyaw = run["frame"]
held = PoseTrail(run["info"]["max_answer_age_s"] + run["info"]["period_s"])
intake, rows, now_errors, errors = Intake(run["info"], held), list(run["odometry"]), [], []


def off(odom, d):
    """How far from its cube a detection lands when it is placed from this odometry pose."""
    x, y, yaw = fx + math.cos(fyaw) * odom[0] - math.sin(fyaw) * odom[1], fy + math.sin(fyaw) * odom[0] + math.cos(fyaw) * odom[1], fyaw + odom[2]
    return math.dist((x + math.cos(yaw) * d.x - math.sin(yaw) * d.y, y + math.sin(yaw) * d.x + math.cos(yaw) * d.y), run["cubes"][d.kind])


for a in run["answers"]:
    while rows and rows[0][0] <= a["answered_at_ns"]:
        newest = rows.pop(0)
        held.add(*newest, 0)
    got = intake.take({**a, "wall_ns": a["answered_at_ns"]})
    errors += [off(got["odom"], d) for d in got["found"]]
    now_errors += [off(newest[1], d) for d in got["found"]]
check("the paid run's placed detections land within 0.10 m of their cubes, the oldest 5.4 s old", len(errors) == 3 and max(errors) < 0.10, errors)
check("... where the pose of now would have put each over a metre away", min(now_errors) > 1.0, now_errors)
check("... and the picture taken before the navigator held a state is not placed", intake.counts["perception_unplaced"] == 1 and intake.counts["placed"] == 3, intake.counts)

finish("NAVIGATOR PERCEPTION")
