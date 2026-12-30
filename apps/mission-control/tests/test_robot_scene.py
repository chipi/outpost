"""The world a robot is up in, and an ended goal run on its floor plan (redesign step 6, RFC-0048): `GET /robots/{id}/scene` over a real socket, the world the host service reports read
through the Observatory's API (`GET /api/v1/scenes/<id>`, AGENTS.md rule 3), here a stand-in server, as the host service is. The start the host
service gives comes with it; a robot that is not up, a robot with no entries, a world the Observatory has not, and no Observatory are each
`scene: null` with the reason.
Run: cd apps/mission-control && uv run python tests/test_robot_scene.py"""

import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import Clock, check, finish, robot_file

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="robot-scene-"))
SCENE = {"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "frame": "world", "bounds": [-4.0, 4.0, -3.0, 3.0],
         "rooms": [{"name": "kitchen", "x0": -4.0, "x1": -1.0, "y0": 0.5, "y1": 3.0}],
         "boxes": [{"name": "table", "cx": 1.0, "cy": 1.0, "z0": 0.0, "z1": 0.7, "hx": 0.4, "hy": 0.3, "yaw": 0.0}],
         "hazards": [{"name": "stairs", "kind": "drop", "x0": -0.4, "x1": 0.0, "y0": -1.4, "y1": -0.7, "depth": 0.4}], "format": 3}
KEY = "nxt-shooterbot/apartment/mc1-1"
CARD = {"goal": None, "route": {"basis": "truth", "points": [[0, 0], [1, 1]]}, "found": [{"id": "obj-1", "kind": "red_cube", "at": [1.0, 1.0], "t": 3}]}
ASKED: list = []
WORLD = {}          # the world the stand-in host service reports a robot up in


class Stand(BaseHTTPRequestHandler):
    """The host service's two reads and the Observatory's scene, on one port (each is asked only for its own paths)."""
    def log_message(self, *a):
        pass

    def _send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        ASKED.append(self.path)
        if self.path == "/environments":
            self._send(200, {"environments": [{"robot": r, "environment": "mujoco", "up": r in WORLD, "host": URL,
                                               **({"world": WORLD[r], "start": [0, 2.3, 1.5708]} if r in WORLD else {})} for r in (NXT, EV3)]})
        elif self.path == "/status":
            self._send(200, {"robots": {r: ({"state": "up", "environment": "mujoco"} if r in WORLD else {"state": "down"}) for r in (NXT, EV3)},
                             "lock": {"held": False}})
        elif self.path == f"/api/v1/runs/{KEY}/card":
            self._send(200, CARD)
        elif self.path == "/api/v1/scenes/apartment":
            self._send(200, SCENE)
        else:
            self._send(404, {"error": f"no {self.path}"})


stand = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
stand.daemon_threads = True
threading.Thread(target=stand.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{stand.server_address[1]}"

NXT, EV3 = "nxt-shooterbot", "ev3-base"
path = tmp / "installation.json"


def write(observatory=True):
    path.write_text(json.dumps({
        "installation": 1, "state": str(tmp / "state"), **({"observatory": URL} if observatory else {}),
        "environments": [{"robot": NXT, "environment": "mujoco", "host": URL},
                         {"robot": EV3, "environment": "mujoco", "host": URL}],
        "robots": {NXT: {"registration": str(REPO / "robots" / NXT / "registration.json")},
                   EV3: {"registration": str(REPO / "robots" / EV3 / "registration.json")}}}))


write()
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
envs = Environments(inst, token=None, ttl=0.0)
clock = Clock()
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], clock=clock, wall=clock, environments=envs)
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def get(p):
    try:
        with urllib.request.urlopen(BASE + p, timeout=20) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


WORLD[NXT] = "apartment"
st, b = get(f"/robots/{NXT}/scene")
check("GET /robots/{id}/scene: the world the robot is up in, from the Observatory, in the world frame, with the start the host service gives",
      st == 200 and b["scene_id"] == "apartment" and b["running"] is True and b["scene"]["frame"] == "world" and b["scene"]["rooms"][0]["name"] == "kitchen"
      and b["spawn"] == [0, 2.3, 1.5708] and b["environment"] == "mujoco" and "why" not in b, (st, b))
check("... asked of the Observatory by the world's id", "/api/v1/scenes/apartment" in ASKED, ASKED[-3:])
check("... and only the scene's keys are passed on (no format, no more)", set(b["scene"]) == {"id", "name", "kind", "frame", "bounds", "rooms", "boxes", "hazards", "starts", "objects", "markings", "ground", "terrain"}, sorted(b["scene"]))
st, b = get(f"/robots/{EV3}/scene")
check("a robot that is not up: no scene and no start, the reason (an entry names no world, RFC-0048)", st == 200 and b["scene"] is None
      and "not up in a world" in b["why"] and b["spawn"] is None and b["running"] is False, (st, b))
st, b = get("/robots/fake-1/scene")
check("a robot with no entries: no scene, and the reason", st == 200 and b["scene"] is None and "no environment entry" in b["why"], (st, b))
st, b = get("/robots/nope/scene")
check("an unknown robot is a 404", st == 404, (st, b))

from mission_control import runplan  # noqa: E402


def run(key):
    """A goal run that has ended, written into the store: its row's own columns, `key` the recording it left."""
    return mc.store.execute("INSERT INTO goal_runs (goal, robot, target, state, guardrails, conditions, run_key, created_at, ended_at) VALUES (?, ?, 'sim', 'succeeded', '{}', '{}', ?, 1, 2)",
                            (json.dumps({"kind": "explore", "params": {}, "expect": {}}), NXT, key))


st, b = get(f"/goal-runs/{run(KEY)}/plan")
check("an ended run on its floor plan: the world, the route and the finds as the Observatory gives them", st == 200 and b["scene"]["rooms"][0]["name"] == "kitchen"
      and b["route"] == CARD["route"] and b["found"] == CARD["found"] and b["watch"] == f"watch/{KEY}" and "why" not in b, (st, b))
st, b = get(f"/goal-runs/{run(None)}/plan")
check("a run with no recording: nothing to draw, and it says so", st == 200 and b["scene"] is None and b["route"] is None and "no recording" in b["why"], (st, b))
st, b = get(f"/goal-runs/{run('nxt-shooterbot/apartment/gone')}/plan")
check("a run the Observatory has not: nothing to draw, and its answer is named", st == 200 and b["scene"] is None and b["watch"] is None and "404" in b["why"], (st, b))
st, b = get("/goal-runs/99999/plan")
check("a run that never was is a 404", st == 404, (st, b))

WORLD[NXT] = "attic"
from mission_control import robotscene  # noqa: E402
b = robotscene.of_robot(mc, NXT)
check("a world the Observatory has not: no scene, the reason names it", b["scene"] is None and b["scene_id"] == "attic" and "no scene 'attic'" in b["why"], b)
WORLD[NXT] = "apartment"
write(observatory=False)
mc3 = MissionControl([*robot_configs(installation.load(path), Environments(installation.load(path), token=None, ttl=0.0), set())],
                     clock=clock, wall=clock, environments=Environments(installation.load(path), token=None, ttl=0.0))
b = runplan.of_run(mc, 1)
check("... nor for a run's floor plan", b["scene"] is None and "No Observatory is named" in b["why"], b)
b = robotscene.of_robot(mc3, NXT)
check("no Observatory named: no scene, the reason says where to name one", b["scene"] is None and "installation file's `observatory`" in b["why"], b)

server.shutdown()
finish("test_robot_scene")
