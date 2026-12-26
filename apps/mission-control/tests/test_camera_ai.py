"""The camera AI on Mission Control (the slow loop, RFC-0053): an up robot whose profile has a perception sensor shows its host service row's `perception` as `camera_ai`:
`on` with the model the profile names, `off` with the reason, `failed` with the reason and `refuses_goals`; a robot with no perception sensor shows nothing; nothing of the
row's `control` address, the key's path or the gateway's address leaves Mission Control. A robot's runs carry the Observatory's one-line camera AI score, read through its API
(`GET /api/v1/runs/<key>/perception`), only for a robot with a perception sensor. A host service and an Observatory stand in over real HTTP. No simulator, no robot, no gate.
Run: cd apps/mission-control && uv run python tests/test_camera_ai.py"""

import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import Clock, check, finish, robot_file

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, camera_ai, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="camai-"))
OAK, BASE_ROBOT = "ev3-base-oak", "ev3-base"
HOST = {"status": {}, "rows": {}}
ASKED: list = []
CONTROL = "127.0.0.1:43517"
SECRETS = (CONTROL, "/home/me/vision.env", "https://gateway.example", "key_file", "base_url")
SCORE = {"available": True, "state": "scored", "reason": None, "score": {"asks": 6}, "answered_by": {"label": "stand-in", "words": "stand-in, no AI model used"},
         "line": "6 asks, 6 answered; found 7, matched 7, wrong 0, missed 1; median error 0.06 m, largest 2.05 m. Answered by: stand-in, no AI model used.",
         "note": "the check sets no threshold", "runner": "/secret/runner.json"}
SCORES = {"ev3-base-oak/apartment-objects/scored": SCORE,
          "ev3-base-oak/apartment-objects/old": {"available": False, "state": "none", "reason": "this run has no camera AI score", "line": None, "score": None},
          "ev3-base-oak/apartment-objects/new": {"available": False, "state": "pending", "reason": "the score is still being written", "line": None, "score": None}}
RUNS = [{"key": k, "title": "Goal run", "kind": "goal-run", "scene": "apartment-objects", "status": "ended", "started_at_ns": i * 10**9, "length_s": 9.0, "verdict": "reached",
         "outcome": None, "robot": OAK} for i, k in enumerate(SCORES)]


class Fake(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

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
            self._send(200, {"environments": list(HOST["rows"].values())})
        elif self.path == "/status":
            self._send(200, {"robots": HOST["status"], "lock": {"held": False}})
        elif self.path.startswith("/api/v1/runs?"):
            self._send(200, RUNS)
        elif self.path.startswith("/api/v1/runs/") and self.path.endswith("/perception"):
            doc = SCORES.get(self.path[len("/api/v1/runs/"):-len("/perception")])
            self._send(200 if doc else 404, doc or {"error": "no run"})
        else:
            self._send(404, {"ok": False, "error": {"code": "not_found", "message": self.path}})


fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"


def say_up(robot, **more):
    HOST["status"][robot] = {"state": "up", "environment": "mujoco"}
    HOST["rows"][(robot, "mujoco")] = {"robot": robot, "environment": "mujoco", "up": True, "host": URL, "gate": "127.0.0.1:8001", "referee": "127.0.0.1:8061", "truth": "127.0.0.1:9", **more}


RUNNING = {"name": OAK, "socket": "/x/image.sock", "control": CONTROL, "recordings_dir": "/x/rec", "pid": 4242, "contract": 1}
path = tmp / "installation.json"
path.write_text(json.dumps({"installation": 1, "state": str(tmp / "state"), "observatory": URL,
                            "environments": [{"robot": OAK, "environment": "mujoco", "host": URL}, {"robot": BASE_ROBOT, "environment": "mujoco", "host": URL}],
                            "robots": {r: {"registration": str(REPO / "robots" / r / "registration.json")} for r in (OAK, BASE_ROBOT)}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
envs = Environments(inst, token=None, ttl=0.0)
clock = Clock()
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], clock=clock, wall=clock, environments=envs, state_dir=tmp / "state")
server = serve(mc, "127.0.0.1", 0)
API = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def get(p):
    try:
        with urllib.request.urlopen(API + p, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def brief(robot):
    return next(r for r in get("/robots")[1]["robots"] if r["id"] == robot)


# --- the row's three states, on the robot's brief (its card) and on its environments list ------------------------------------------------------------------
say_up(OAK, perception=RUNNING)
say_up(BASE_ROBOT)
b = brief(OAK)
check("running: the card says on, with the model the profile names (robot-er2)", b.get("camera_ai") == {"state": "on", "refuses_goals": False, "model": "robot-er2"}, b.get("camera_ai"))
st, lst = get(f"/robots/{OAK}/environments")
check("... and the environments list has the row too, without the model", lst["environments"][0].get("camera_ai") == {"state": "on", "refuses_goals": False}, lst)
check("... nothing of the control address, the key's path or the gateway's address is in the brief or the list", not any(s in json.dumps([b, lst]) for s in SECRETS) and "pid" not in json.dumps(b), None)

say_up(OAK, perception={"name": OAK, "state": "off", "reason": "the installation has no `gateway` block (base_url, key_file, aliases)"})
b = brief(OAK)
check("off: the card says off with the reason, and goals are not said to be refused", b["camera_ai"]["state"] == "off" and b["camera_ai"]["reason"].startswith("the installation has no `gateway` block")
      and b["camera_ai"]["refuses_goals"] is False, b["camera_ai"])
say_up(OAK, perception={"name": OAK, "state": "failed", "reason": "outpost-perception exited 1: outpost-perception: key file is not mode 0600"})
b = brief(OAK)
check("failed: the card says failed with the reason, and every goal will be refused (the referee's rule for a failed process), said before it is sent",
      b["camera_ai"]["state"] == "failed" and "mode 0600" in b["camera_ai"]["reason"] and b["camera_ai"]["refuses_goals"] is True, b["camera_ai"])
say_up(OAK, perception={"name": OAK, "socket": "/x/image.sock"})
check("a row with no state and no control address is failed (the referee refuses it too)", brief(OAK)["camera_ai"]["state"] == "failed" and brief(OAK)["camera_ai"]["refuses_goals"] is True, brief(OAK))
check("camera_ai() keeps only words: a row's extra keys never leave", set(camera_ai({"perception": {**RUNNING, "key_file": "/home/me/vision.env"}})) == {"state", "refuses_goals"}, None)

# --- a robot with no perception sensor, a robot down, a robot whose service says nothing about it ----------------------------------------------------------
check("a robot with no perception sensor shows nothing: no camera_ai in its brief or its list", "camera_ai" not in brief(BASE_ROBOT)
      and "camera_ai" not in get(f"/robots/{BASE_ROBOT}/environments")[1]["environments"][0], brief(BASE_ROBOT))
say_up(OAK)
check("a robot whose service row has no perception key shows nothing", "camera_ai" not in brief(OAK), brief(OAK))
HOST["status"][OAK] = {"state": "down"}
HOST["rows"][(OAK, "mujoco")] = {"robot": OAK, "environment": "mujoco", "up": False, "host": URL, "perception": RUNNING}
check("a robot that is down shows no camera AI, whatever a stale row holds", "camera_ai" not in brief(OAK), brief(OAK))

# --- a robot's runs carry the Observatory's one line --------------------------------------------------------------------------------------------------------
st, b = get(f"/robots/{OAK}/runs")
byk = {r["key"]: r for r in b["runs"]}
check("a robot with a camera AI: each run carries the Observatory's own line and state, nothing else of its answer", st == 200
      and byk["ev3-base-oak/apartment-objects/scored"]["camera_ai"] == {"state": "scored", "line": SCORE["line"], "reason": None} and "runner" not in json.dumps(b), b)
check("... a run with no score says so with the Observatory's reason", byk["ev3-base-oak/apartment-objects/old"]["camera_ai"]["line"] == "No score: this run has no camera AI score"
      and byk["ev3-base-oak/apartment-objects/old"]["camera_ai"]["state"] == "none", b)
check("... a run whose score is still being written says so, not 'no score'", byk["ev3-base-oak/apartment-objects/new"]["camera_ai"] == {"state": "pending", "line": "Score not ready: the score is still being written", "reason": "the score is still being written"}, b)
check("... asked through the Observatory's API only", all(p.startswith("/api/v1/runs") for p in ASKED if "/api/" in p), ASKED[-4:])
before = len(ASKED)
get(f"/robots/{BASE_ROBOT}/runs")
check("a robot with no perception sensor: its runs are listed with no score asked for", not any(p.endswith("/perception") for p in ASKED[before:]) , ASKED[before:])
SCORES.clear()
st, b = get(f"/robots/{OAK}/runs")
check("an Observatory that does not know a run's score: the run says no score, with the reason, never an error", st == 200 and all(r["camera_ai"]["state"] == "unreadable" and r["camera_ai"]["line"].startswith("No score") for r in b["runs"]), b)

server.shutdown()
mc.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("camera_ai")
