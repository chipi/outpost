"""nxt-web's truth port answers only with the token (ADR-0022): a request without `Authorization: Bearer <token>` is 401, the referee's, with it 200.
The token is $OUTPOST_TRUTH_TOKEN, set by the host service (never an argument). No MuJoCo: a stand-in robot.
Run: make test-nxt"""

import json
import os
import sys
import threading
import urllib.error
import urllib.request

from outpost_brick import web

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Robot:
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
        os.environ[web.TRUTH_TOKEN_ENV] = token
    else:
        os.environ.pop(web.TRUTH_TOKEN_ENV, None)
    server = web.truth_server("127.0.0.1", 0, lambda: Robot())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


server = serve("s3cret")
port = server.server_address[1]
check("with a token set, a truth request with none is 401", get(port, "/api/sim/truth")[0] == 401)
check("... with a wrong one is 401, geometry too", get(port, "/api/sim/truth", "wrong")[0] == 401 and get(port, "/api/sim/geometry", "wrong")[0] == 401)
check("... with the right one the referee reads the truth and the geometry",
      get(port, "/api/sim/truth", "s3cret") == (200, {"wall_ns": 1, "pose": [0.0, 0.0, 0.0]}) and get(port, "/api/sim/geometry", "s3cret")[0] == 200)
check("... an unknown path with the right token is still 404", get(port, "/api/status", "s3cret")[0] == 404)
server.shutdown()
server = serve(None)
check("with no token set (a hand-started simulator) the truth answers as before", get(server.server_address[1], "/api/sim/truth")[0] == 200)
server.shutdown()
os.environ.pop(web.TRUTH_TOKEN_ENV, None)
print("TRUTH TOKEN", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
