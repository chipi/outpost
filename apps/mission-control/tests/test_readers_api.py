"""The readers of the selected robot and environment (VIEWER-PLATFORM-PLAN step 6): `GET /robots/{id}/readers` gives, from the host service's status, each sensor
reader's name, ws, device and contract, and nothing else. A fake host service over HTTP, the shapes of outpost_host.service (`sensors: {<robot>: {<name>: {...}}}`
since step 3's shape); no reader, no gate, no simulator.
Run: cd apps/mission-control && uv run python tests/test_readers_api.py"""

import json
import math
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from common import Clock, check, finish, robot_file

from mission_control.api import serve
from mission_control.core import ActiveRun, MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="readers-"))
HOST = {"status": {}, "rows": {}}


class FakeHost(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = {"environments": list(HOST["rows"].values())} if self.path == "/environments" else {"robots": HOST["status"], "lock": {"held": False}}
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"
NXT, EV3 = "nxt-shooterbot", "ev3-base"

DEVICE = {"maker": "Luxonis", "model": "OAK-D Pro", "serial": "14442C10D1"}
READER = {"name": NXT, "ws": "ws://127.0.0.1:41001", "control": "127.0.0.1:41002", "recordings": "http://127.0.0.1:41003/",
          "recordings_dir": "/state/host/nxt-mujoco/reader/recordings", "device": DEVICE, "contract": 1}


def say(robot, env, state="up", sensors=None):
    HOST["status"][robot] = {"state": state, "environment": env, **({"sensors": sensors} if sensors else {})}
    HOST["rows"][(robot, env)] = {"robot": robot, "environment": env, "up": state == "up", "host": URL, "gate": "127.0.0.1:8001", "referee": "127.0.0.1:8061",
                                  **({"sensors": sensors} if sensors else {})}


path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1,
    "environments": [{"robot": NXT, "environment": "mujoco", "host": URL}, {"robot": NXT, "environment": "real", "host": URL},
                     {"robot": EV3, "environment": "mujoco", "host": URL}],
    "robots": {NXT: {"registration": str(REPO / "robots" / NXT / "registration.json")}, EV3: {"registration": str(REPO / "robots" / EV3 / "registration.json")}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
for robot, env in ((NXT, "mujoco"), (NXT, "real"), (EV3, "mujoco")):
    say(robot, env, "down")
envs = Environments(inst, token=None, ttl=0.0)
clock = Clock()
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], clock=clock, wall=clock, environments=envs)
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(p):
    try:
        with urllib.request.urlopen(BASE + p, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def walk(v):
    """Every key and string in a JSON value."""
    if isinstance(v, dict):
        for k, x in v.items():
            yield k
            yield from walk(x)
    elif isinstance(v, list):
        for x in v:
            yield from walk(x)
    elif isinstance(v, str):
        yield v


st, b = call(f"/robots/{NXT}/readers")
check("a robot whose environment is down has no readers: 200 with an empty list", st == 200 and b["ok"] is True and b["readers"] == [] and b["environment"] == "mujoco", (st, b))

say(NXT, "mujoco", "up", {NXT: {NXT: READER}})
st, b = call(f"/robots/{NXT}/readers")
check("an up environment with a reader: its name, ws, device and contract", st == 200 and b["readers"] == [{"name": NXT, "ws": READER["ws"], "device": DEVICE, "contract": 1}], b)
seen = set(walk(b))
check("... and not its control address or its recordings address, nor the folder of its recordings, anywhere in the answer",
      not {"control", "recordings", "recordings_dir"} & seen and not any(s in seen for s in (READER["control"], READER["recordings"], READER["recordings_dir"])), b)
st, b = call("/robots")
gone = {READER["ws"], READER["control"], READER["recordings"], READER["recordings_dir"]}      # a robot's own answer has a `control` key of its own: the addresses are what must not appear
check("... the robot list and the robot's own answer carry no reader address either", not gone & set(walk(b)) and not gone & set(walk(call(f"/robots/{NXT}")[1])), b)

UNIT = {"label": "OAK-1", "serial": "1844301021", "model": "Luxonis OAK-D Lite", "page": "oak-d-lite"}
say(NXT, "mujoco", "up", {NXT: {NXT: {**READER, "unit": UNIT}}})
st, b = call(f"/robots/{NXT}/readers")
check("a reader row's `unit` ({label, serial, model, page}) is passed through unchanged", b["readers"][0].get("unit") == UNIT, b)
say(NXT, "mujoco", "up", {NXT: {NXT: READER}})
check("a reader with no unit has no `unit` key", "unit" not in call(f"/robots/{NXT}/readers")[1]["readers"][0], call(f"/robots/{NXT}/readers")[1])
say(NXT, "mujoco", "up", {NXT: {NXT: {**READER, "unit": "nonsense"}}})
check("a `unit` that is not an object is dropped, not passed", "unit" not in call(f"/robots/{NXT}/readers")[1]["readers"][0], call(f"/robots/{NXT}/readers")[1])
say(NXT, "mujoco", "up", {NXT: {NXT: {"name": NXT, "state": "failed", "reason": "no serial", "unit": UNIT}}})
check("a failed row that carries a unit passes it too", call(f"/robots/{NXT}/readers")[1]["readers"] == [{"name": NXT, "state": "failed", "reason": "no serial", "unit": UNIT}], call(f"/robots/{NXT}/readers")[1])

say(NXT, "mujoco", "up", {NXT: {"depth": {**READER, "name": "depth", "ws": "ws://127.0.0.1:41011"}, "color": {**READER, "name": "color", "ws": "ws://127.0.0.1:41021", "contract": 2}}})
st, b = call(f"/robots/{NXT}/readers")
check("the shape holds several readers, in the service's order, each with its own contract (a contract other than 1 is given as it is: the page says why it draws nothing)",
      [(r["name"], r["ws"], r["contract"]) for r in b["readers"]] == [("depth", "ws://127.0.0.1:41011", 1), ("color", "ws://127.0.0.1:41021", 2)], b)

say(NXT, "mujoco", "placing", {NXT: {NXT: READER}})
st, b = call(f"/robots/{NXT}/readers")
check("a placing robot keeps its readers (the service keeps them while it restarts the simulator)", [r["name"] for r in b["readers"]] == [NXT], b)

say(NXT, "mujoco", "up", {NXT: {NXT: READER}})
envs.choose(NXT, "real")
st, b = call(f"/robots/{NXT}/readers")
check("it is the chosen environment's: `real` is chosen and has none", st == 200 and b["environment"] == "real" and b["readers"] == [], b)
envs.choose(NXT, "mujoco")

HOST["status"][NXT]["sensors"] = {NXT: {NXT: "not a reader"}, "other": {"x": READER}}
st, b = call(f"/robots/{NXT}/readers")
check("a reader entry that is not an object, and another robot's, are not given", st == 200 and b["readers"] == [], b)
HOST["status"][NXT]["sensors"] = "nonsense"
st, b = call(f"/robots/{NXT}/readers")
check("a `sensors` that is not a map is no reader", st == 200 and b["readers"] == [], b)

say(NXT, "mujoco", "up", {NXT: {NXT: {"name": NXT, "state": "failed", "reason": "outpost-sensor exited 1: no device"}}})
st, b = call(f"/robots/{NXT}/readers")
check("a reader the host service says failed is given as {name, state, reason} with no address, so the page can say why",
      st == 200 and b["readers"] == [{"name": NXT, "state": "failed", "reason": "outpost-sensor exited 1: no device"}], b)
HOST["status"][NXT]["sensors"] = {NXT: {NXT: {"name": NXT, "state": "failed"}}}
check("... a failed row with no reason is given with an empty one, not dropped", call(f"/robots/{NXT}/readers")[1]["readers"] == [{"name": NXT, "state": "failed", "reason": ""}], call(f"/robots/{NXT}/readers")[1])

say(EV3, "mujoco", "up")
st, b = call(f"/robots/{EV3}/readers")
check("a robot with no reader: 200, none", st == 200 and b["readers"] == [], b)
st, b = call("/robots/fake-1/readers")
check("a robot with no environments (its robot file binds it) has none either, and is not an error", st == 200 and b["readers"] == [] and b["environment"] is None, (st, b))
st, b = call("/robots/nope/readers")
check("an unknown robot is a 404", st == 404, b)
fake.shutdown()
fake.server_close()
HOST["rows"].clear()
st, b = call(f"/robots/{NXT}/readers")
check("a host service that does not answer gives none, not an error", st == 200 and b["readers"] == [], (st, b))

# ---- what a connected visual AI names in the picture: GET /robots/{id}/seen --------------------------------------------------------------------------------------------------------------------
rt = mc.robot(NXT)
nav, asked_for = rt.navigator, []


class Looks:
    def __init__(self, reply):
        self.reply = reply

    def look(self, names):
        asked_for.append(names)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


BOX = {"label": "mug", "confidence": None, "distance_m": 1.2, "x0": 1.0, "y0": 2.0, "x1": 3.0, "y1": 4.0}
try:
    rt.navigator = Looks({"status": "answer", "boxes": [BOX], "captured_at_ns": 7, "width": 640, "height": 480, "model": "m"})
    st, b = call(f"/robots/{NXT}/seen")
    check("the boxes of the connected visual AI, as the referee gives them", st == 200 and b["status"] == "answer" and b["boxes"] == [BOX] and asked_for == [[]], b)
    mc.sites.create("Seen", "seen")
    mc.sites.merge_run_objects("seen", [{"id": "b1", "kind": "red_cube", "x": 1.0, "y": 0.5, "n": 4, "confirmed": True, "confidence": 0.9, "evidence": [{"captured_at_ns": 1}]}], NXT, {}, {"assoc_m": 0.15, "unique_m": 0.15})
    mc.assign_site(NXT, "seen")
    before = mc.sites.objects("seen")
    call(f"/robots/{NXT}/seen")
    check("... asked for what this home remembers, by name", asked_for[-1] == ["red cube"], asked_for)
    check("... and nothing it says becomes a remembered thing", mc.sites.objects("seen") == before)
    rt.active = ActiveRun(1, {"kind": "go_to_object", "params": {"kind": "yellow_cube"}}, "seen")
    call(f"/robots/{NXT}/seen")
    rt.active = None
    check("... and, while a goal runs, for what it looks for", asked_for[-1] == ["yellow cube", "red cube"], asked_for[-1])

    # ---- a person remembers one of them: its place is the robot's when the picture was taken, and the box's from it --------------------------------------------------------------------------
    from mission_control.wire import POSES_KEPT, NavigatorClient
    real = NavigatorClient("127.0.0.1:1")
    answers = iter([(1.0, 2.0, 0.0), (1.0, 2.0, 0.1), (1.0, 2.0, 1.5)])

    def status(method, params=None, timeout=5.0):
        x, y, yaw = next(answers)
        return {"state": "running", "progress": {"pose": {"x": x, "y": y, "yaw": yaw, "frame": "site"}}}
    real._rpc = status
    for _ in range(3):
        real._poll()
    (t0, _), (t1, _), (t2, _) = real._poses
    check("where the robot was between two polls, when it turned little", abs(real.pose_at((t0 + t1) // 2)["yaw"] - 0.05) < 0.01 and real.pose_at(t0)["x"] == 1.0, real.pose_at((t0 + t1) // 2))
    check("... not while it turned fast, nor before or after the polls", real.pose_at((t1 + t2) // 2) is None and real.pose_at(t0 - 1) is None and real.pose_at(t2 + 1) is None)
    # the poll loop adds poses from its own thread while a page asks for one
    kept, stop, broke = list(real._poses), threading.Event(), []
    real._poses.extend((k, {"x": 0.0, "y": 0.0, "yaw": 0.0}) for k in range(POSES_KEPT))
    def adding():
        while not stop.is_set():
            real._poses.append((POSES_KEPT, {"x": 0.0, "y": 0.0, "yaw": 0.0}))
    adder = threading.Thread(target=adding)
    adder.start()
    for _ in range(3000):
        try:
            real.pose_at(5)
        except RuntimeError as exc:
            broke.append(str(exc))
    stop.set()
    adder.join()
    real._poses.clear()
    real._poses.extend(kept)
    check("a pose is read while the poll loop adds the next ones", not broke, (len(broke), broke[:1]))

    def post(body):
        req = urllib.request.Request(f"{BASE}/robots/{NXT}/seen/remember", json.dumps(body).encode(), {"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())
    rt.navigator.pose_at = lambda ns: {"x": 3.0, "y": 1.0, "yaw": math.pi / 2} if ns == 7 else None
    rt.navigator.reply = {"status": "answer", "boxes": [{**BOX, "at": [1.0, 0.5]}, BOX], "captured_at_ns": 7}
    check("a box with a distance has its place in the home, when the robot's own was known at the picture", [q.get("place") for q in call(f"/robots/{NXT}/seen")[1]["boxes"]] == [[2.5, 2.0], None])
    rt.navigator.reply = {"status": "unavailable", "boxes": [], "standing": {"captured_at_ns": 7, "width": 640, "height": 480, "boxes": [{"at": [-0.6, 2.05], "x0": 1}, {"at": [1.0, 0.5], "x0": 2}, {"at": [5.0, 0.5], "x0": 3}]}}
    there = call(f"/robots/{NXT}/seen")[1]["standing"]["boxes"]
    check("what stands at a remembered place has that thing's name, and what stands elsewhere has none", [q.get("known") for q in there] == ["red cube", None, None] and there[1]["place"] == [2.5, 2.0], there)
    held, rt.active = rt.active, SimpleNamespace(goal={}, site_id="home", map={"mode": "scene"}, grid=None, grid_at=None)
    rt.navigator.scene_map = lambda: {"resolution_m": 0.5, "origin": [0.0, 0.0], "width": 20, "height": 20, "data": [100 if i == 4 * 20 + 4 else 0 for i in range(400)]}      # one full cell round 2.25, 2.25
    rt.navigator.reply = {"status": "unavailable", "boxes": [], "standing": {"captured_at_ns": 7, "width": 640, "height": 480, "boxes": [{"at": [1.25, 0.75], "x0": 1}, {"at": [1.0, 0.5], "x0": 2}]}}
    left = call(f"/robots/{NXT}/seen")[1]["standing"]["boxes"]
    check("a mark on a wall or furniture of the map the goal was given is left out", [q["x0"] for q in left] == [2], left)
    late = [None, None, {"x": 3.0, "y": 1.0, "yaw": math.pi / 2}]
    was, rt.navigator.pose_at = rt.navigator.pose_at, lambda ns: late.pop(0) if len(late) > 1 else late[0]
    left = call(f"/robots/{NXT}/seen")[1]["standing"]["boxes"]
    check("... a picture newer than the robot's last report waits for the next one", all(q.get("place") for q in left) and len(late) == 1, (left, late))
    rt.navigator.pose_at = lambda ns: None
    check("... and one whose place stays unknown is left out, since it may be furniture", call(f"/robots/{NXT}/seen")[1]["standing"]["boxes"] == [])
    rt.navigator.pose_at = was
    # a map that cannot be had: said once in the run, the marks shown, and asked for again a little later
    asked_map, good, tick = [], rt.navigator.scene_map, [100.0]
    def bad_map():
        asked_map.append(1)
        raise ValueError("Expecting value: line 1 column 1 (char 0)")
    rt.navigator.scene_map, rt.active.grid, was_clock, mc.clock = bad_map, None, mc.clock, lambda: tick[0]
    said, mc._decision = [], lambda rt, text, data: said.append(text)
    got = [call(f"/robots/{NXT}/seen") for _ in range(3)]
    check("a scene map that cannot be read is no failure of the page's call: the marks are shown, it is said once, and not asked for at every call",
          all(st == 200 and len(b["standing"]["boxes"]) == 2 for st, b in got) and len(asked_map) == 1 and len(said) == 1 and "map" in said[0], (got[0], asked_map, said))
    tick[0] += 11
    rt.navigator.scene_map = good
    check("... and once it can be had, it is used", [q["x0"] for q in call(f"/robots/{NXT}/seen")[1]["standing"]["boxes"]] == [2] and len(said) == 1, said)
    del mc._decision
    mc.clock = was_clock
    rt.active = held
    rt.navigator.reply = {"status": "answer", "boxes": [{**BOX, "at": [1.0, 0.5]}, BOX], "captured_at_ns": 8}
    check("a box has no place when the robot's own was not known", all("place" not in q for q in call(f"/robots/{NXT}/seen")[1]["boxes"]))
    st, b = post({"label": "ball", "at": [1.0, 0.5], "captured_at_ns": 8})
    check("a picture taken when the robot's place was not known: refused in words, and nothing is remembered", st == 409 and b["error"]["code"] == "no_place" and mc.sites.objects("seen") == before, b)
    check("a robot whose profile says nothing of how exact its places are: refused, as its own sightings are", post({"label": "ball", "at": [1.0, 0.5], "captured_at_ns": 7})[1]["error"]["code"] == "no_error_budget")
    rt.cfg.error_budget = {"assoc_m": 0.15, "unique_m": 0.15}
    st, b = post({"label": "ball", "at": [1.0, 0.5], "captured_at_ns": 7, "name": "Globe"})
    o = b.get("object") or {}
    check("remembered: at the robot's place turned by its heading, under the person's name, with who said it", st == 200 and (o["x"], o["y"]) == (2.5, 2.0) and o["note"]["is"] == {"value": "Globe", "by": "person"}
          and o["confirmed"] and o["kind"] == "ball" and len(mc.sites.objects("seen")) == len(before) + 1, b)
    mc.sites.forget("seen", o["id"])
    st, b = post({"label": "ball", "at": [1.05, 0.5], "captured_at_ns": 7})
    check("... the same thing again is that thing, back from the forgotten, and no second one", st == 200 and b["object"]["id"] == o["id"] and not b["object"]["forgotten"] and len(mc.sites.objects("seen")) == len(before) + 1, b)
    for what, change in (("no distance", {"at": None}), ("a place no camera measures", {"at": [400, 0]}), ("a name that is not words", {"name": "<b>"}), ("no time", {"captured_at_ns": None})):
        check(f"{what}: refused", post({"label": "ball", "at": [1.0, 0.5], "captured_at_ns": 7, **change})[0] == 422, change)
    rt.navigator = Looks(ConnectionError("gone"))
    st, b = call(f"/robots/{NXT}/seen")
    check("a referee that does not answer: 200, unavailable with the reason", st == 200 and b["status"] == "unavailable" and "gone" in b["reason"] and b["boxes"] == [], b)
    rt.navigator = Looks({"error": {"code": "look_unreadable", "message": "no"}})
    check("... and so is one that could not ask", call(f"/robots/{NXT}/seen")[1]["status"] == "unavailable")
    rt.navigator = object()
    check("a robot with nothing to ask: off", call(f"/robots/{NXT}/seen")[1]["status"] == "off")
finally:
    rt.navigator = nav

server.shutdown()
mc.close()
shutil.rmtree(tmp, True)
finish("test_readers_api")
