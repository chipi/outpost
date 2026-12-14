"""A robot with installation entries whose host service does not answer is offline, and every route its page reads answers that, never a 500: the page
shows the robot offline and loads with no failed request beyond the handled one. A found-in-production defect (GET /robots/duck/map answered 500 internal).
No simulator, no robot. Run: cd apps/mission-control && uv run python tests/test_offline_routes.py"""

import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from common import Clock, check, finish, installation_file

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="offline-routes-"))
path = installation_file(tmp / "installation.json", environments=[{"robot": "duck", "environment": "pollen", "host": "http://127.0.0.1:1"}])
os.environ["OUTPOST_INSTALLATION"] = str(path)          # the registry reads it: never this machine's installation
inst = installation.load(path)
envs = Environments(inst, ttl=0.0, timeout=1.0)
clock = Clock()
mc = MissionControl(robot_configs(inst, envs, set()), clock=clock, wall=clock, environments=envs, state_dir=tmp / "state")
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()
mc.tick()


def call(p):
    try:
        with urllib.request.urlopen(BASE + p, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


# every GET the robot page makes for a robot (app.js: selectRobot, the robot page's tabs, the goal panel's map choice)
ROUTES = ["/robots", "/robots/duck", "/robots/duck/environments", "/robots/duck/map", "/robots/duck/map-choices", "/robots/duck/given-map", "/robots/duck/facts",
          "/robots/duck/facts?refresh=1", "/robots/duck/actions", "/robots/duck/description", "/robots/duck/calibration", "/robots/duck/profile"]
answers = {p: call(p) for p in ROUTES}
check("no route the robot page reads answers a 500 when the host service does not answer", all(s != 500 for s, _ in answers.values()), {p: s for p, (s, _) in answers.items()})
st, b = answers["/robots/duck/map"]
check("the map of an offline robot is the offline answer (503 robot_offline, the one a drive gets), naming why", st == 503 and b["error"]["code"] == "robot_offline"
      and "does not answer" in b["error"]["message"], (st, b))

server.shutdown()
mc.close()
shutil.rmtree(tmp, True)
finish("offline routes")
