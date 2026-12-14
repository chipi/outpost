"""Mission Control's `down` for an environment, and the environment the operator chose kept across a restart (ADR-0040 decisions 4 and 11, OPEN-ITEMS W5):

- `POST /robots/{id}/environment/down {force?}` asks the chosen environment's host service for `POST /down`; Mission Control's own robot_busy while a goal run holds the robot,
  the service's refusals (`goal_running`) relayed, an environment that is already down answered without a call, another environment's robot never taken down;
- the chosen environment is kept in Mission Control's store, so a restart is on the environment the operator chose, in its variant, and a saved choice the installation no longer has is not followed;

- a robot whose simulator the host service restarts (`placing`) keeps its gate and referee for a reader, from the service's own row when it gives them, so a reader that
  never saw the robot up (Mission Control restarted during the placement) is not left without.

A fake host service over real HTTP; no simulator, no robot. Run: cd apps/mission-control && uv run python tests/test_environments_down.py"""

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
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="envdown-"))
HOST = {"status": {}, "rows": {}, "calls": [], "refusal": None}


class FakeHost(BaseHTTPRequestHandler):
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
        self._send(200, {"environments": list(HOST["rows"].values())} if self.path == "/environments" else {"robots": HOST["status"], "lock": {"held": False}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        HOST["calls"].append((self.path, body))
        if HOST["refusal"]:
            self._send(409, {"ok": False, "error": HOST["refusal"]})
        elif self.path == "/down":
            HOST["status"][body["robot"]] = {"state": "up", "environment": "mujoco", "op": "down"}
            self._send(202, {"ok": True, "state": "up", "op": "down"})
        else:
            HOST["status"][body["robot"]] = {"state": "starting", "environment": body["environment"]}
            self._send(202, {"ok": True, "state": "starting"})


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"
NXT, EV3 = "nxt-shooterbot", "ev3-base"


def say(robot, env, state, **row):
    HOST["status"][robot] = {"state": state, "environment": env} if state != "down" else {"state": "down"}
    HOST["rows"][(robot, env)] = {"robot": robot, "environment": env, "up": state == "up", "host": URL, **row}


path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1, "state": str(tmp / "state"),
    "environments": [{"robot": NXT, "environment": "mujoco", "host": URL, "scene": "scenes/apartment/scene.json", "spawn": [0, 2.3, 1.5708]},
                     {"robot": NXT, "environment": "real", "host": URL}, {"robot": EV3, "environment": "mujoco", "host": URL, "spawn": [0, 0, 0]}],
    "robots": {NXT: {"registration": str(REPO / "robots" / NXT / "registration.json")}, EV3: {"registration": str(REPO / "robots" / EV3 / "registration.json")}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
for r in (NXT, EV3):
    say(r, "mujoco", "down")
say(NXT, "real", "down")


def start():
    """A Mission Control over the state folder: its environments, its configurations, its server."""
    envs = Environments(inst, token=None, ttl=0.0)
    clock = Clock()
    mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], state_dir=tmp / "state", clock=clock, wall=clock, environments=envs)
    server = serve(mc, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return mc, envs, server, f"http://127.0.0.1:{server.server_address[1]}/api/v1"


def call(base, method, p, body=None):
    req = urllib.request.Request(base + p, data=json.dumps(body).encode() if body is not None else None, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


(tmp / "state").mkdir()
mc, envs, server, BASE = start()
rt = mc.robots[NXT]

# --- down ------------------------------------------------------------------------------------------------------------------------------------------------------
say(NXT, "mujoco", "up", gate="127.0.0.1:8001", referee="127.0.0.1:8061", truth="127.0.0.1:9", sockets={})
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {})
check("down asks the chosen environment's host service for /down, and answers 202 at once (the service takes it down in a thread)", st == 202 and b["ok"] is True
      and HOST["calls"][-1] == ("/down", {"robot": NXT}) and b["environment"]["environment"] == "mujoco", (st, b, HOST["calls"]))
say(NXT, "mujoco", "down")
st, b = call(BASE, "GET", f"/robots/{NXT}/environments")
check("... and the listing says down when the service does", b["environments"][0]["state"] == "down" and b["environments"][0]["bring_up"] is True, b)
calls = len(HOST["calls"])
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {})
check("an environment that is down is answered 200 with no call to the service", st == 200 and len(HOST["calls"]) == calls and b["environment"]["state"] == "down", (st, b))

say(NXT, "mujoco", "up", gate="127.0.0.1:8001", referee="127.0.0.1:8061", truth="127.0.0.1:9", sockets={})
HOST["refusal"] = {"code": "goal_running", "message": "the referee at 127.0.0.1:8061 reports a goal running: stop it, or pass force to take it down anyway"}
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {})
check("the service's refusal is relayed with its code and status (a goal runs: 409 host_goal_running)", st == 409 and b["error"]["code"] == "host_goal_running" and "force" in b["error"]["message"], (st, b))
HOST["refusal"] = None
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {"force": True})
check("force is passed to the service", st == 202 and HOST["calls"][-1] == ("/down", {"robot": NXT, "force": True}), (st, HOST["calls"][-1]))
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {"force": "yes"})
check("a force that is not true or false is a 422, and nothing is asked", st == 422 and HOST["calls"][-1] == ("/down", {"robot": NXT, "force": True}), (st, b))

say(NXT, "mujoco", "up", gate="127.0.0.1:8001", referee="127.0.0.1:8061", truth="127.0.0.1:9", sockets={})
rt.active = type("Run", (), {"id": 77})()
calls = len(HOST["calls"])
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {})
check("a goal run that holds the robot is Mission Control's own 409 robot_busy, and the service is not asked", st == 409 and b["error"]["code"] == "robot_busy" and len(HOST["calls"]) == calls, (st, b))
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {"force": True})
check("... unless force: then the service is asked (with force)", st == 202 and HOST["calls"][-1] == ("/down", {"robot": NXT, "force": True}), (st, b))
rt.active = None

say(NXT, "mujoco", "down")
HOST["status"][NXT] = {"state": "up", "environment": "real"}
st, b = call(BASE, "POST", f"/robots/{NXT}/environment/down", {})
check("a robot the service has up in another environment is not taken down from this one: 409 up_elsewhere, nothing asked", st == 409 and b["error"]["code"] == "up_elsewhere"
      and "real" in b["error"]["message"], (st, b))
st, b = call(BASE, "POST", "/robots/fake-1/environment/down", {})
check("a robot with no entries has no environment to take down: 409 no_environments", st == 409 and b["error"]["code"] == "no_environments", b)
st, b = call(BASE, "POST", "/robots/nope/environment/down", {})
check("an unknown robot is a 404", st == 404, b)

# --- the choice is kept ----------------------------------------------------------------------------------------------------------------------------------
say(NXT, "real", "down")
say(NXT, "mujoco", "down")
st, b = call(BASE, "POST", f"/robots/{NXT}/environment", {"environment": "real", "up": False})
check("the operator chooses `real`", st == 200 and envs.chosen(NXT) == "real" and rt.cfg.variant == "real", (st, b))
server.shutdown()
mc.close()
mc2, envs2, server2, BASE2 = start()
check("a restarted Mission Control is on the environment the operator chose, in its variant (the choice is in its store)", envs2.chosen(NXT) == "real"
      and mc2.robots[NXT].cfg.variant == "real" and envs2.chosen(EV3) == "mujoco", (envs2.chosen(NXT), mc2.robots[NXT].cfg.variant))
st, b = call(BASE2, "GET", "/robots")
brief = next(r for r in b["robots"] if r["id"] == NXT)
check("... and says so in the robot list", brief["environment"] == "real", brief)
call(BASE2, "POST", f"/robots/{NXT}/environment", {"environment": "mujoco", "up": False})
server2.shutdown()
mc2.close()
mc3, envs3, server3, BASE3 = start()
check("the last choice is the one kept", envs3.chosen(NXT) == "mujoco" and mc3.robots[NXT].cfg.variant == "sim", envs3.chosen(NXT))
mc3.store.execute("INSERT OR REPLACE INTO robot_environments (robot_id, environment) VALUES (?, ?)", (NXT, "gazebo"))
mc3.store.execute("INSERT OR REPLACE INTO robot_environments (robot_id, environment) VALUES (?, ?)", ("a-robot-that-left", "mujoco"))
server3.shutdown()
mc3.close()
mc4, envs4, server4, BASE4 = start()
check("a saved choice the installation no longer has is not followed (the first entry), and a robot that left is ignored", envs4.chosen(NXT) == "mujoco" and envs4.chosen(EV3) == "mujoco", envs4.chosen(NXT))

# --- a reader during a placement -------------------------------------------------------------------------------------------------------------------------
fresh = Environments(inst, token=None, ttl=0.0)
say(NXT, "mujoco", "placing", gate="127.0.0.1:8001", referee="127.0.0.1:8061", truth="127.0.0.1:9", sockets={}, restarting=True)
a = fresh.addresses(NXT)
check("a reader that never saw the robot up (Mission Control restarted while the service placed it) still gets the gate and the referee the service gives for a placing robot",
      a is not None and a["gate"] == "127.0.0.1:8001" and a["referee"] == "127.0.0.1:8061", a)
say(NXT, "mujoco", "placing")
check("a placing row that gives none falls back to the addresses last seen (the reader above saw them)", (fresh.addresses(NXT) or {}).get("gate") == "127.0.0.1:8001", fresh.addresses(NXT))
check("... and a reader that saw none has none to give", Environments(inst, token=None, ttl=0.0).addresses(NXT) is None)

server4.shutdown()
mc4.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("test_environments_down")
