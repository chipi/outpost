"""A token's scope (RFC-0053 part 5, step 0): a token with the scope `no-real` cannot run a goal, drive, calibrate or choose an environment that moves
a real robot, and a simulator goal is not refused it; STOP is open to every token; a token with no scope is what it was; a scoped token cannot make a
token with fewer limits. Through Mission Control's API on stand-ins behind the fake adapter, as test_sim_first.py: `duck-sim` (variant sim), `duck-real`
(variant real, the key given) and the fake robot. No gate, no simulator.
Run: cd apps/mission-control && uv run python tests/test_token_scopes.py"""

import atexit
import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from common import FAKE_FILE, Clock, check, finish, installation_file, run_for

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="mc-token-scopes-"))
atexit.register(shutil.rmtree, tmp, True)
os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", state=str(tmp / "inst-state")))
clock = Clock()
mc = MissionControl([RobotConfig({"id": "duck-sim", "robot": "duck", "adapter": {"type": "fake"}}),
                     RobotConfig({"id": "duck-real", "robot": "duck", "adapter": {"type": "fake", "allow_real_runs": True}}),
                     RobotConfig(FAKE_FILE)],
                    state_dir=tmp / "state", clock=clock, wall=clock)
mc.robot("duck-sim").cfg.variant = "sim"
check("the stand-ins: the duck in the simulator does not run real, the other duck does, the fake does not",
      [mc.robot(r).cfg.runs_real for r in ("duck-sim", "duck-real", "fake-1")] == [False, True, False])
_, T_PLANNER = mc.tokens.create("planner", "no-real")
_, T_FULL = mc.tokens.create("operator")
srv = serve(mc, "127.0.0.1", 0, require_tokens=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
run_for(mc, clock, 0.5)


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def code(b):
    return b.get("error", {}).get("code")


def scope_refused(st, b):
    return st == 403 and code(b) == "scope_forbids_real"


POINT = {"kind": "point", "params": {"x": 1.0, "y": 0.0}, "name": "to the door", "sim_first": False}
st, b = call("POST", "/goals", POINT, T_FULL)
GID = b["goal"]["id"]
runs_before = len(call("GET", "/goal-runs", token=T_FULL)[1]["runs"])

# --- a real goal is refused, a simulator goal is not ---------------------------------------------------------------------------
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-real"], "target": "real"}, T_PLANNER)
check("POST /goal-runs with target real, on a scoped token: 403 scope_forbids_real", scope_refused(st, b), (st, b))
st, b = call("POST", f"/goals/{GID}/runs", {"robots": ["duck-real"], "target": "real"}, T_PLANNER)
check("POST /goals/{id}/runs with target real: 403 scope_forbids_real", scope_refused(st, b), (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-real"], "target": "sim"}, T_PLANNER)
check("a goal on a robot that runs real is refused whatever its target says", scope_refused(st, b), (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-sim", "duck-real"], "target": "sim"}, T_PLANNER)
check("a group with one real robot in it is refused whole", scope_refused(st, b), (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-sim", "fake-1"], "target": "real"}, T_PLANNER)
check("a group with target real is refused", scope_refused(st, b), (st, b))
check("... and none of these made a run", len(call("GET", "/goal-runs", token=T_FULL)[1]["runs"]) == runs_before)
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-sim"], "target": "sim"}, T_PLANNER)
check("the same token's simulator goal is not refused: 201, a run, in the token's client", st == 201 and b["run"]["client"] == "planner", (st, b))
st, b = call("POST", f"/goals/{GID}/runs", {"robots": ["fake-1"], "target": "sim"}, T_PLANNER)
check("... nor a saved goal's run on the fake", st == 201, (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-sim", "fake-1"], "target": "sim"}, T_PLANNER)
check("... nor a group of simulated robots", st == 201 and b["run"].get("children"), (st, b))

# --- the other calls that move a real robot ---------------------------------------------------------------------------------------
st, b = call("POST", "/robots/duck-real/drive", {"vx": 0.1}, T_PLANNER)
check("a hand drive of a robot that runs real is 403 scope_forbids_real", scope_refused(st, b), (st, b))
st, b = call("POST", "/robots/duck-sim/drive", {"vx": 0.1}, T_PLANNER)
check("... a drive of a simulated one is not refused by the scope", code(b) != "scope_forbids_real", (st, b))
st, b = call("POST", "/robots/duck-real/calibration", {"procedure": "odometry_scale", "params": {"seconds": 2}}, T_PLANNER)
check("a calibration walk on a robot that runs real is 403 scope_forbids_real", scope_refused(st, b), (st, b))
st, b = call("POST", "/robots/duck-sim/calibration", {"procedure": "odometry_scale", "params": {"seconds": 2}}, T_PLANNER)
check("... on a simulated one it is not refused by the scope", code(b) != "scope_forbids_real", (st, b))
st, b = call("POST", "/robots/duck-sim/environment", {"environment": "real", "up": False}, T_PLANNER)
check("choosing the real environment is 403 scope_forbids_real", scope_refused(st, b), (st, b))
st, b = call("POST", "/robots/duck-sim/environment", {"environment": "mujoco", "up": False}, T_PLANNER)
check("... choosing a simulator is not refused by the scope", code(b) != "scope_forbids_real", (st, b))

st, b = call("POST", "/robots/duck-real/lock", {}, T_PLANNER)
check("taking the lock of a robot that runs real is 403 scope_forbids_real", scope_refused(st, b), (st, b))
st, b = call("POST", "/robots/duck-real/lock/takeover", {}, T_PLANNER)
check("a takeover of it is 403 scope_forbids_real", scope_refused(st, b), (st, b))
check("... and nobody holds it", mc.get_robot("duck-real")["lock"] is None or mc.get_robot("duck-real")["lock"].get("holder") != "planner", mc.get_robot("duck-real")["lock"])
st, b = call("POST", "/robots/duck-sim/lock", {}, T_PLANNER)
check("the lock of a simulated robot is not refused by the scope (it is held by its own goal run: 409 held)", code(b) != "scope_forbids_real" and st in (200, 409), (st, b))
st, b = call("POST", "/robots/duck-real/lock", {}, T_FULL)
check("an unscoped token takes the real robot's lock as before", st == 200 and mc.get_robot("duck-real")["lock"]["holder"] == "operator", (st, b))

# --- STOP is open to every token -----------------------------------------------------------------------------------------------------
for name, path in (("STOP of one robot", "/robots/duck-real/stop"), ("STOP all", "/stop")):
    st, b = call("POST", path, {}, T_PLANNER)
    check(f"{name} with the scoped token is accepted", st == 200 and b["stop"], (st, b))
    st, b = call("POST", path, {})
    check(f"{name} with no token is accepted still", st == 200, (st, b))

# --- a token with no scope is what it was ------------------------------------------------------------------------------------------------
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-real"], "target": "real"}, T_FULL)
check("an unscoped token's real goal is not refused by a scope: it is decided by the key and the rehearsal as before", code(b) != "scope_forbids_real" and st != 403, (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["fake-1"], "target": "real"}, T_FULL)
check("... the fake robot is still 'not a real robot' to it (422), not a scope's 403", st == 422 and "not a real robot" in b["error"]["message"], (st, b))
st, b = call("POST", "/robots/duck-real/drive", {"vx": 0.1}, T_FULL)
check("... a drive of the real duck gets past the scope", code(b) != "scope_forbids_real", (st, b))
st, b = call("POST", "/robots/duck-real/calibration", {"procedure": "odometry_scale", "params": {"seconds": 2}}, T_FULL)
check("... and a calibration", code(b) != "scope_forbids_real", (st, b))
st, b = call("POST", "/robots/duck-sim/environment", {"environment": "real", "up": False}, T_FULL)
check("... and choosing the real environment", code(b) != "scope_forbids_real", (st, b))

# --- tokens: the field, the list, and a scope that cannot be widened ----------------------------------------------------------------------
st, b = call("POST", "/tokens", {"client": "operator", "scope": "no-real"}, T_FULL)
new = b["token"]["token"] if st == 201 else None
check("POST /tokens takes a scope and answers it", st == 201 and b["token"]["scope"] == "no-real" and mc.tokens.lookup(new) == ("operator", "no-real"), (st, b))
st, b = call("POST", "/tokens", {"client": "operator"}, T_FULL)
check("... none is no limit, as before", st == 201 and b["token"]["scope"] is None and mc.tokens.lookup(b["token"]["token"]) == ("operator", None), (st, b))
st, b = call("POST", "/tokens", {"client": "operator", "scope": "everything"}, T_FULL)
check("a scope that does not exist is 422 bad_scope, and no token is made", st == 422 and code(b) == "bad_scope" and mc.tokens.active() == 4, (st, b, mc.tokens.active()))
st, b = call("POST", "/tokens", {"client": "planner"}, T_PLANNER)
check("a scoped token cannot make an unscoped token, not even for its own client: 403 scope_widening", st == 403 and code(b) == "scope_widening", (st, b))
st, b = call("POST", "/tokens", {"client": "planner", "scope": "no-real"}, T_PLANNER)
check("... it can make one of its own scope", st == 201 and b["token"]["scope"] == "no-real", (st, b))
check("GET /tokens lists each token's scope and never a token", [t["scope"] for t in call("GET", "/tokens", token=T_FULL)[1]["tokens"]][:2] == ["no-real", None]
      and "mc_" not in json.dumps(call("GET", "/tokens", token=T_FULL)[1]["tokens"]))

# --- which scope a token has (RFC-0059 section 6.5): the page asks before it stores one ------------------------------------------------------
_, T_APPROVER = mc.tokens.create_approver("operator")
st, b = call("GET", "/tokens/self", token=T_APPROVER)
check("GET /tokens/self answers the client and the scope of the token it is given", st == 200 and b == {"ok": True, "client": "operator", "scope": "approver"}, (st, b))
st, b = call("GET", "/tokens/self", token=T_PLANNER)
check("... a no-real token's", st == 200 and b["scope"] == "no-real" and b["client"] == "planner", (st, b))
st, b = call("GET", "/tokens/self", token=T_FULL)
check("... a token with no limit has scope null", st == 200 and b["scope"] is None, (st, b))
check("... and never the token or its hash", all(t not in json.dumps(call("GET", "/tokens/self", token=t)[1]) for t in (T_APPROVER, T_PLANNER, T_FULL))
      and "hash" not in call("GET", "/tokens/self", token=T_FULL)[1])
st, b = call("GET", "/tokens/self")
check("with no token it is 401, with a token that is not known 401", st == 401 and code(b) == "unauthorized" and call("GET", "/tokens/self", token="mc_nope")[0] == 401, (st, b))
srv_open = serve(mc, "127.0.0.1", 0)
threading.Thread(target=srv_open.serve_forever, daemon=True).start()
req = urllib.request.Request(f"http://127.0.0.1:{srv_open.server_address[1]}/api/v1/tokens/self")
try:
    urllib.request.urlopen(req, timeout=15)
    open_st = 200
except urllib.error.HTTPError as exc:
    open_st = exc.code
check("... also on a server that asks for no tokens (an answer about a token needs one)", open_st == 401, open_st)
srv_open.shutdown()
srv_open.server_close()
from mission_control import mcp_server as _mcp      # noqa: E402
check("no MCP tool reaches it", not any("tokens" in rx.pattern for m, rx in _mcp.ALLOWED))

finish("test_token_scopes")
