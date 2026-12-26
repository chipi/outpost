"""The EV3 simulator's truth port answers only with the token (ADR-0022): a request without `Authorization: Bearer <token>` is 401, the referee's, with it 200.
The token is $OUTPOST_TRUTH_TOKEN, set by the host service (never an argument). No MuJoCo: a stand-in hardware.
Run: make test-gate ROBOT=ev3-base"""

import json
import os
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ev3_sim  # noqa: E402

from ev3test import check, finish  # noqa: E402


class NoCamera(Exception):
    pass


class RenderFailed(Exception):
    pass


class Hardware:
    NoCamera, RenderFailed = NoCamera, RenderFailed

    def sim_render(self):
        raise RenderFailed("the render did not answer in 10 s")

    def sim_posture(self):
        return {"sim_time": 1.0}

    def sim_truth(self):
        return {"wall_ns": 1, "pose": [0.0, 0.0, 0.0]}

    def sim_geometry(self):
        return {"sprocket_diameter_m": 0.05, "track_width_m": 0.1}


def get(port, path, token=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def serve(token):
    if token:
        os.environ[ev3_sim.TRUTH_TOKEN_ENV] = token
    else:
        os.environ.pop(ev3_sim.TRUTH_TOKEN_ENV, None)
    server = ev3_sim.truth_server(Hardware(), "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


server = serve("s3cret")
port = server.server_address[1]
check("with a token set, a truth request with none is 401", get(port, "/api/sim/truth")[0] == 401)
check("... with a wrong one is 401, geometry too", get(port, "/api/sim/truth", "wrong")[0] == 401 and get(port, "/api/sim/geometry", "wrong")[0] == 401)
check("... with the right one the referee reads the truth and the geometry",
      get(port, "/api/sim/truth", "s3cret") == (200, {"wall_ns": 1, "pose": [0.0, 0.0, 0.0]}) and get(port, "/api/sim/geometry", "s3cret")[0] == 200)
check("... an unknown path with the right token is still 404", get(port, "/api/status", "s3cret")[0] == 404)
check("a render and a posture need the token like the truth: none is 401", get(port, "/api/sim/render")[0] == 401 and get(port, "/api/sim/posture")[0] == 401)
check("... with it a posture is answered, and a render that did not come is 500 render_failed with the reason (a stalled GL driver)",
      get(port, "/api/sim/posture", "s3cret") == (200, {"sim_time": 1.0}) and get(port, "/api/sim/render", "s3cret") == (500, {"error": "render_failed", "detail": "the render did not answer in 10 s"}))
server.shutdown()
server = serve(None)
check("with no token set (a hand-started simulator) the truth answers as before", get(server.server_address[1], "/api/sim/truth")[0] == 200)
check("... but a render and a posture are not served without a token: 403 token_required", get(server.server_address[1], "/api/sim/render") == (403, {"error": "token_required"})
      and get(server.server_address[1], "/api/sim/posture")[0] == 403)
server.shutdown()
os.environ.pop(ev3_sim.TRUTH_TOKEN_ENV, None)
finish("test_truth_token")
