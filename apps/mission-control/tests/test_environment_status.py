"""CAT-5 in Mission Control (RFC-0046, "CAT-5, decided by the operator"): each environment of a robot reads draft, verified or stale ("verified, profile
changed since") from its registration, and the robot list and the environments' API say so. A draft or a stale one is a warning, never a lock: asking for it
still goes to its host service. A robot with no entries (the fake) shows no status. Registrations here are scratch ones (common.scratch_registration).
Run: cd apps/mission-control && uv run python tests/test_environment_status.py"""

import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import Clock, check, finish, robot_file, scratch_registration

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="envstatus-"))
UP_CALLS = []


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
        if self.path == "/environments":
            self._send(200, {"environments": [{"robot": r, "environment": e, "up": False, "host": URL} for r, e in ROWS]})
        else:
            self._send(200, {"robots": {r: {"state": "down"} for r, _ in ROWS}, "lock": {"held": False}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        UP_CALLS.append((self.path, body))
        self._send(202, {"ok": True, "state": "starting"})


NXT, EV3 = "nxt-shooterbot", "ev3-base"
ROWS = [(NXT, "mujoco"), (NXT, "real"), (EV3, "mujoco"), (EV3, "real")]
fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"

nxt_reg = scratch_registration(tmp / "reg" / NXT, NXT, {"mujoco": "verified", "real": "draft"})
ev3_reg = scratch_registration(tmp / "reg" / EV3, EV3, {"mujoco": "stale", "real": "draft"})
path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1, "state": str(tmp / "state"),
    "environments": [{"robot": r, "environment": e, "host": URL} for r, e in ROWS],
    "robots": {NXT: {"registration": str(nxt_reg)}, EV3: {"registration": str(ev3_reg)}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
envs = Environments(inst, token=None, ttl=0.0)
clock = Clock()
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], clock=clock, wall=clock, environments=envs)
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(method, p, body=None):
    req = urllib.request.Request(BASE + p, data=json.dumps(body).encode() if body is not None else None, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


st, b = call("GET", f"/robots/{NXT}/environments")
rows = {e["environment"]: e for e in b.get("environments", [])}
check("GET /robots/{robot}/environments gives each environment its status reading: verified for the one whose profile is the verified one, draft for the other",
      st == 200 and rows["mujoco"]["status"]["state"] == "verified" and rows["real"]["status"]["state"] == "draft", b)
check("... a verified one says what it was verified at (the date and the commit, nothing of this machine) and is not a warning",
      rows["mujoco"]["status"]["verified"] == {"at": "2026-12-18", "commit": "0123456789abcdef0123456789abcdef01234567"} and rows["mujoco"]["status"]["warning"] is False
      and rows["mujoco"]["status"]["text"] == "verified", rows["mujoco"]["status"])
check("... a draft is shown as a warning, in words", rows["real"]["status"]["warning"] is True and rows["real"]["status"]["text"] == "draft", rows["real"]["status"])
st, b = call("GET", f"/robots/{EV3}/environments")
rows = {e["environment"]: e for e in b["environments"]}
check("an environment verified at another profile checksum reads stale: `verified, profile changed since`, a warning",
      rows["mujoco"]["status"]["state"] == "stale" and rows["mujoco"]["status"]["text"] == "verified, profile changed since" and rows["mujoco"]["status"]["warning"] is True, rows["mujoco"]["status"])

mc.tick()
brief = {r["id"]: r for r in call("GET", "/robots")[1]["robots"]}
check("the robot list says each environment's status, and the chosen one's, beside the environments' names (which stay names)",
      brief[NXT]["environments"] == ["mujoco", "real"] and brief[NXT]["environment_statuses"]["mujoco"]["state"] == "verified"
      and brief[NXT]["environment_statuses"]["real"]["state"] == "draft" and brief[EV3]["environment_statuses"]["mujoco"]["state"] == "stale", brief[NXT])
check("... and the robot's own status", brief[NXT]["robot_status"] == "active", brief[NXT])
check("a robot with no entries shows none: its robot file binds the environment", "environment_statuses" not in brief["fake-1"] and "robot_status" not in brief["fake-1"], brief["fake-1"])

st, b = call("POST", f"/robots/{EV3}/environment", {"environment": "mujoco"})
check("a stale environment is still driven: asking for it goes to its host service (a warning, not a lock)", st == 202 and UP_CALLS[-1] == ("/up", {"robot": EV3, "environment": "mujoco"}), (st, b, UP_CALLS))
st, b = call("POST", f"/robots/{NXT}/environment", {"environment": "real"})
check("a draft one too (`real` of the NXT): 202, and its host service was asked", st == 202 and UP_CALLS[-1] == ("/up", {"robot": NXT, "environment": "real"}), (st, b, UP_CALLS))

mc.close()
server.shutdown()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("test_environment_status")
