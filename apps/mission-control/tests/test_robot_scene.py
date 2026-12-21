"""The scene a robot's chosen environment names (redesign step 6): `GET /robots/{id}/scene` over a real socket, the scene read through the
Observatory's API (`GET /api/v1/scenes/<id>`, AGENTS.md rule 3), here a stand-in server, as the host service is. The entry's spawn comes with it;
an entry with no scene, a robot with no entries, a scene the Observatory has not, and no Observatory are each `scene: null` with the reason.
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
ASKED: list = []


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
            self._send(200, {"environments": [{"robot": r, "environment": "mujoco", "up": False, "host": URL} for r in (NXT, EV3)]})
        elif self.path == "/status":
            self._send(200, {"robots": {NXT: {"state": "down"}, EV3: {"state": "down"}}, "lock": {"held": False}})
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


def write(observatory=True, nxt_scene="scenes/apartment/scene.json"):
    path.write_text(json.dumps({
        "installation": 1, "state": str(tmp / "state"), **({"observatory": URL} if observatory else {}),
        "environments": [{"robot": NXT, "environment": "mujoco", "host": URL, "scene": nxt_scene, "spawn": [0, 2.3, 1.5708]},
                         {"robot": EV3, "environment": "mujoco", "host": URL, "spawn": [0, 0, 0]}],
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


st, b = get(f"/robots/{NXT}/scene")
check("GET /robots/{id}/scene: the scene its chosen entry names, from the Observatory, in the world frame, with the entry's spawn",
      st == 200 and b["scene_id"] == "apartment" and b["scene"]["frame"] == "world" and b["scene"]["rooms"][0]["name"] == "kitchen"
      and b["spawn"] == [0, 2.3, 1.5708] and b["environment"] == "mujoco" and "why" not in b, (st, b))
check("... asked of the Observatory by the scene's id, the entry path's folder", "/api/v1/scenes/apartment" in ASKED, ASKED[-3:])
check("... and only the scene's keys are passed on (no format, no more)", set(b["scene"]) == {"id", "name", "kind", "frame", "bounds", "rooms", "boxes", "hazards", "starts"}, sorted(b["scene"]))
st, b = get(f"/robots/{EV3}/scene")
check("an entry that names no scene: no scene, the reason, and its spawn still", st == 200 and b["scene"] is None and "names no scene" in b["why"]
      and b["spawn"] == [0, 0, 0], (st, b))
st, b = get("/robots/fake-1/scene")
check("a robot with no entries: no scene, and the reason", st == 200 and b["scene"] is None and "no environment entry" in b["why"], (st, b))
st, b = get("/robots/nope/scene")
check("an unknown robot is a 404", st == 404, (st, b))

write(nxt_scene="scenes/attic/scene.json")
mc2 = MissionControl([*robot_configs(installation.load(path), Environments(installation.load(path), token=None, ttl=0.0), set())],
                     clock=clock, wall=clock, environments=Environments(installation.load(path), token=None, ttl=0.0))
from mission_control import robotscene  # noqa: E402
b = robotscene.of_robot(mc2, NXT)
check("a scene the Observatory has not: no scene, the reason names it", b["scene"] is None and b["scene_id"] == "attic" and "no scene 'attic'" in b["why"], b)
write(observatory=False)
mc3 = MissionControl([*robot_configs(installation.load(path), Environments(installation.load(path), token=None, ttl=0.0), set())],
                     clock=clock, wall=clock, environments=Environments(installation.load(path), token=None, ttl=0.0))
b = robotscene.of_robot(mc3, NXT)
check("no Observatory named: no scene, the reason says where to name one", b["scene"] is None and "installation file's `observatory`" in b["why"], b)

server.shutdown()
finish("test_robot_scene")
