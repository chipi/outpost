"""A robot's newest runs (redesign step 4): `GET /robots/{id}/runs?limit=` over a real socket, read through the Observatory's API
(`GET /api/v1/runs?robot=&limit=`, AGENTS.md rule 3), here a stand-in server in the shape the Observatory documents. The runs come newest
first with their titles; no Observatory named, or none answering, is an empty list with the reason, never an error the page must catch.
Run: cd apps/mission-control && uv run python tests/test_robot_runs.py"""

import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common import Clock, check, finish, installation_file, robot_file

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

tmp = Path(tempfile.mkdtemp(prefix="robot-runs-"))
ASKED: list = []
RUNS = [{"key": f"duck/apartment/r{i}", "title": "Goal run in the apartment", "kind": "goal-run", "scene": "apartment", "status": "ended",
         "started_at_ns": i * 10**9, "length_s": 10.0 + i, "verdict": "reached", "outcome": None, "robot": "duck", "events": 1} for i in range(8)]


class Obs(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        ASKED.append((u.path, q))
        rows = [r for r in RUNS if r["robot"] == q.get("robot")] if u.path == "/api/v1/runs" else []
        rows = sorted(rows, key=lambda r: r["started_at_ns"], reverse=True)[:int(q.get("limit", len(rows)))]
        data = json.dumps(rows).encode()
        self.send_response(200 if u.path == "/api/v1/runs" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


obs = ThreadingHTTPServer(("127.0.0.1", 0), Obs)
threading.Thread(target=obs.serve_forever, daemon=True).start()
OBS_URL = f"http://127.0.0.1:{obs.server_address[1]}"
inst = tmp / "installation.json"
os.environ["OUTPOST_INSTALLATION"] = str(installation_file(inst, {"duck": {"variant": "sim"}}, observatory=OBS_URL))

clock = Clock()
mc = MissionControl([RobotConfig(robot_file()), RobotConfig({"id": "duck-1", "robot": "duck", "adapter": {"type": "fake"}})],
                    state_dir=tmp / "state", clock=clock, wall=clock)
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


st, b = get("/robots/duck-1/runs")
check("GET /robots/{id}/runs: the robot's 5 newest runs, newest first, each with its title and key", st == 200 and b["ok"]
      and [r["key"] for r in b["runs"]] == [f"duck/apartment/r{i}" for i in (7, 6, 5, 4, 3)] and all(r["title"] for r in b["runs"]), (st, b))
check("... asked of the Observatory by the robot's name (duck), not its id, with the limit", ASKED[-1] == ("/api/v1/runs", {"robot": "duck", "limit": "5"}), ASKED[-1:])
check("... and it names the Observatory, so the page links each run and the whole list there", b.get("observatory") == OBS_URL and b.get("robot") == "duck" and "why" not in b, b)
st, b = get("/robots/duck-1/runs?limit=2")
check("?limit=2 gives two", st == 200 and len(b["runs"]) == 2, (st, b))
st, b = get("/robots/duck-1/runs?limit=lots")
check("a limit that is not a number is refused (422 invalid, Mission Control's word for a bad parameter)", st == 422 and b["error"]["code"] == "invalid", (st, b))
st, b = get("/robots/fake-1/runs")
check("a robot with no runs in the Observatory: an empty list and no reason", st == 200 and b["runs"] == [] and "why" not in b, (st, b))
st, b = get("/robots/nope/runs")
check("an unknown robot is a 404", st == 404, (st, b))

obs.shutdown()
obs.server_close()
st, b = get("/robots/duck-1/runs")
check("the Observatory not answering: 200, no runs, and the reason the pane shows", st == 200 and b["runs"] == [] and "did not answer" in b.get("why", ""), (st, b))

installation_file(inst, {"duck": {"variant": "sim"}})
st, b = get("/robots/duck-1/runs")
check("no Observatory named: no runs, the reason says where to name one", st == 200 and b["runs"] == [] and b["observatory"] is None
      and "installation file's `observatory`" in b.get("why", "") and "map" not in b.get("why", ""), (st, b))

server.shutdown()
finish("test_robot_runs")
