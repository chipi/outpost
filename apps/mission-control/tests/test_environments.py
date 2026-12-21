"""Mission Control's environments (ADR-0040 decisions 4 and 11, C5): a robot that has installation entries is listed with its environments, each entry's
state read from its host service (a fake one here, over real HTTP), asked for `up` by POST /robots/{id}/environment, and its gate's and navigator's
addresses are the host service's, only while it is up. No simulator, no robot, no gate.
Run: cd apps/mission-control && uv run python tests/test_environments.py"""

import json
import os
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import Clock, check, finish, make_mc, robot_file

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import ConfigError, RobotConfig
from runfile import installation

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="envs-"))

# --- a fake host service: the shapes of outpost_host.service, over HTTP ---------------------------------------------------------------------------------
HOST = {"status": {}, "rows": {}, "up_calls": [], "up_refusal": None, "token": None}
APARTMENT = {"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "frame": "world", "bounds": [-4.0, 4.0, -3.0, 3.0],
             "rooms": [{"name": "kitchen", "x0": -4.0, "x1": -1.0, "y0": 0.5, "y1": 3.0}, {"name": "corridor", "x0": -1.0, "x1": 0.5, "y0": -3.0, "y1": 3.0}],
             "boxes": [], "hazards": [], "starts": {"duck": [0.0, 0.0, 0.0], "default": [0.0, 2.3, 1.5708]}}
SCENES = [{"id": "apartment", "name": "The simulated apartment", "kind": "apartment"}, {"id": "ch1-s1", "name": "Straight corridor", "kind": "challenge"},
          {"id": "apartment-1117", "name": None, "kind": "go-to evaluation"}, {"id": "scene-0123456789abcdef", "name": "sent by content", "kind": "apartment"},
          {"id": "basement", "name": "A basement", "kind": "basement"}, {"id": "unmapped", "name": "unmapped", "kind": "no layout"}]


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
        if self.path == "/api/v1/scenes":             # the Observatory's scene list, on the same stand-in (RFC-0048 W3)
            self._send(200, {"format": 1, "scenes": SCENES})
        elif self.path == "/api/v1/scenes/apartment":
            self._send(200, APARTMENT)
        elif self.path == "/environments":
            self._send(200, {"environments": list(HOST["rows"].values())})
        elif self.path == "/status":
            self._send(200, {"robots": HOST["status"], "lock": {"held": False}})
        else:
            self._send(404, {"ok": False, "error": {"code": "not_found", "message": self.path}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        HOST["up_calls"].append((self.path, body, self.headers.get("Authorization")))
        if HOST["token"] and self.headers.get("Authorization") != f"Bearer {HOST['token']}":
            self._send(401, {"ok": False, "error": {"code": "unauthorized", "message": "needs a token"}})
        elif HOST["up_refusal"]:
            self._send(409, {"ok": False, "error": HOST["up_refusal"]})
        else:
            HOST["status"][body["robot"]] = {"state": "starting", "environment": body["environment"]}
            self._send(202, {"ok": True, "state": "starting"})


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"


def row(robot, env, up=False, **more):
    return {"robot": robot, "environment": env, "up": up, "host": URL, **more}


def say_up(robot, env, state="up"):
    HOST["status"][robot] = {"state": state, "environment": env}
    HOST["rows"][(robot, env)] = row(robot, env, up=state == "up", gate="127.0.0.1:8001", referee="127.0.0.1:8061", truth="127.0.0.1:9", sockets={})


def say_down(robot, env):
    HOST["status"][robot] = {"state": "down"}
    HOST["rows"][(robot, env)] = row(robot, env)


# --- the installation: the NXT with a simulated and a real environment, the EV3 with one --------------------------------------------------------------------
NXT, EV3 = "nxt-shooterbot", "ev3-base"
path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1, "state": str(tmp / "state"),
    "environments": [{"robot": NXT, "environment": "mujoco", "host": URL,
                      "takeover": ["operator-laptop"]},
                     {"robot": NXT, "environment": "real", "host": URL},
                     {"robot": EV3, "environment": "mujoco", "host": URL}],
    "robots": {NXT: {"registration": str(REPO / "robots" / NXT / "registration.json")}, EV3: {"registration": str(REPO / "robots" / EV3 / "registration.json")}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
for r in (NXT, EV3):
    say_down(r, "mujoco")
say_down(NXT, "real")
HOST["rows"][(NXT, "real")] = row(NXT, "real")

envs = Environments(inst, token=None, ttl=0.0)
configs = robot_configs(inst, envs, set())
check("a robot that has entries gets a configuration of its own: its registered name is its id, the adapter follows robot.json's backend (lego for both)",
      [c.id for c in configs] == [NXT, EV3] and all(c.adapter["type"] == "lego" and c.robot == c.id for c in configs), [(c.id, c.adapter) for c in configs])
check("... its takeover list is its entries' names beside the profile's, so the token guard knows who may take the lock (and the EV3's, with none, has none)",
      configs[0].takeover == ["operator-laptop"] and configs[1].takeover == [], [c.takeover for c in configs])
check("... and its profile is the registered one, in the simulator's variant by default", all(c.variant == "sim" and c.profile is not None for c in configs))

try:
    robot_configs(inst, envs, {NXT})
    said = ""
except ConfigError as exc:
    said = str(exc)
check("a robot file that points at a robot that has entries is refused, saying to remove it", "remove the robot file" in said and NXT in said, said)

clock = Clock()
fake_file = robot_file()
mc = MissionControl([RobotConfig(fake_file), *robot_configs(inst, envs, set())], clock=clock, wall=clock, environments=envs)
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


# --- the list ----------------------------------------------------------------------------------------------------------------------------------------------
st, b = call("GET", f"/robots/{NXT}/environments")
names = [e["environment"] for e in b.get("environments", [])]
check("GET /robots/{robot}/environments lists the entries of the installation, each with its state from its host service", st == 200 and b["ok"] is True
      and names == ["mujoco", "real"] and all(e["state"] == "down" and e["up"] is False and e["bring_up"] is True for e in b["environments"]), b)
mujoco = b["environments"][0]
check("... with no world or start of the entry's own (RFC-0048), the first one chosen, `real` flagged as the real robot's",
      not {"scene", "spawn", "world", "start"} & set(mujoco) and mujoco["chosen"] is True and b["environments"][1]["real"] is True, b)
st, b = call("GET", f"/robots/{EV3}/environments")
check("each robot's own entries only", st == 200 and [e["environment"] for e in b["environments"]] == ["mujoco"], b)
st, b = call("GET", "/robots/fake-1/environments")
check("a robot with no entries has no environments: 409 no_environments (its robot file binds the environment)", st == 409 and b["error"]["code"] == "no_environments", b)
st, b = call("GET", "/robots/nope/environments")
check("an unknown robot is a 404", st == 404, b)
mc.tick()
brief = next(r for r in call("GET", "/robots")[1]["robots"] if r["id"] == NXT)
check("the robot list says the environment chosen, its state and the choices", brief["environment"] == "mujoco" and brief["environment_state"] == "down"
      and brief["environments"] == ["mujoco", "real"] and brief["online"] is False, brief)
check("a robot whose chosen environment is not up is offline, and says why: not up, bring it up", "not up in mujoco" in (brief.get("offline_reason") or "")
      and "bring it up" in brief["offline_reason"], brief.get("offline_reason"))

# --- the adapter's addresses: the host service's, only while up ----------------------------------------------------------------------------------------
rt = mc.robot(NXT)
check("offline robot: its poll fails with the reason (not up in mujoco)", not rt.online() and "not up in mujoco" in (rt.link.last_error or ""), rt.link.last_error)
check("... the adapter has no gate address while it is down", envs.addresses(NXT) is None)

# --- bring up --------------------------------------------------------------------------------------------------------------------------------------------------
st, b = call("POST", f"/robots/{NXT}/environment", {"environment": "mujoco"})
check("POST /robots/{robot}/environment asks the host service for /up and answers 202 at once", st == 202 and b["ok"] is True and b["environment"]["state"] == "starting"
      and HOST["up_calls"][-1][:2] == ("/up", {"robot": NXT, "environment": "mujoco"}), (st, b, HOST["up_calls"]))
check("... no Authorization when no token is set", HOST["up_calls"][-1][2] is None)
st, b = call("GET", f"/robots/{NXT}/environments")
check("Mission Control reports starting while the host service does", b["environments"][0]["state"] == "starting" and b["environments"][0]["up"] is False, b)

say_up(NXT, "mujoco")
st, b = call("GET", f"/robots/{NXT}/environments")
check("... and up when the host service does", b["environments"][0]["state"] == "up" and b["environments"][0]["up"] is True, b)
a = envs.addresses(NXT)
adapter = rt.adapter
check("the gate and the referee are the host service's addresses (not a robot file's)", a["gate"] == "127.0.0.1:8001" and adapter.gate_address == ("127.0.0.1", 8001)
      and adapter.nav_address == "127.0.0.1:8061" and adapter.address_text == "127.0.0.1:8001", (a, adapter.nav_address))
check("... and the navigator client follows it", rt.navigator.address == ("127.0.0.1", 8061), rt.navigator.address)
say_up(NXT, "mujoco")
HOST["rows"][(NXT, "mujoco")].update(gate="127.0.0.1:8002", referee="127.0.0.1:8062")
check("an address the host service changes (a new port after a restart) is followed", adapter.gate_address == ("127.0.0.1", 8002) and rt.navigator.address == ("127.0.0.1", 8062))

say_up(NXT, "mujoco", "placing")
HOST["rows"][(NXT, "mujoco")]["up"] = False        # the service says up: false while it restarts the simulator
HOST["rows"][(NXT, "mujoco")].pop("gate"), HOST["rows"][(NXT, "mujoco")].pop("referee")
st, b = call("GET", f"/robots/{NXT}/environments")
check("a placing robot is up still, and keeps the addresses it had (its referee is polled for the placement)", b["environments"][0]["state"] == "placing"
      and b["environments"][0]["up"] is True and adapter.gate_address == ("127.0.0.1", 8002) and rt.navigator.address == ("127.0.0.1", 8062), b)

check("`placing` says the host service is restarting the robot's simulator now", envs.placing(NXT) is True)
HOST["status"][NXT]["progress"] = {"phase": "restarting the simulator", "try": 2, "of": 6, "step": 4}
st, b = call("GET", f"/robots/{NXT}/environments")
check("a placing robot's listing carries the step the host service is at (phase, try n of m): Mission Control shows it",
      b["environments"][0]["progress"] == {"phase": "restarting the simulator", "try": 2, "of": 6, "step": 4}, b["environments"][0])
st, b = call("GET", "/robots")
brief = next(r for r in b["robots"] if r["id"] == NXT)
check("... and the robot's brief has it beside the environment's state", brief["environment_state"] == "placing" and brief["environment_progress"]["try"] == 2, brief)
say_up(NXT, "mujoco")
st, b = call("GET", f"/robots/{NXT}/environments")
check("a robot that is up shows no progress (the host service's last step is not news)", "progress" not in b["environments"][0], b["environments"][0])
check("`placing` is read from the service each time, not from the cache: up again, it is not placing at once", envs.placing(NXT) is False)
say_up(NXT, "mujoco", "placing")
HOST["rows"][(NXT, "mujoco")]["up"] = False
HOST["rows"][(NXT, "mujoco")].pop("gate"), HOST["rows"][(NXT, "mujoco")].pop("referee")

say_down(NXT, "mujoco")
check("down again: no address, an offline reason", envs.addresses(NXT) is None and "not up in mujoco" in envs.why_not(NXT))

# --- choices, refusals ---------------------------------------------------------------------------------------------------------------------------------
st, b = call("POST", f"/robots/{NXT}/environment", {"environment": "gazebo"})
check("an environment the robot has no entry for is a 404", st == 404 and b["error"]["code"] == "no_such_environment", b)
st, b = call("POST", f"/robots/{NXT}/environment", {})
check("... and so is none given", st == 404, b)
st, b = call("POST", "/robots/fake-1/environment", {"environment": "mujoco"})
check("a robot with no entries cannot be given one", st == 409 and b["error"]["code"] == "no_environments", b)

say_up(NXT, "mujoco")
st2, b2 = call("POST", f"/robots/{NXT}/environment", {"environment": "real"})
check("the real environment can be chosen, and asked for (a real robot's host service brings up its gate: nothing is run here)",
      st2 in (200, 202) and b2["environment"]["environment"] == "real" and b2["environment"]["real"] is True and HOST["up_calls"][-1][1] == {"robot": NXT, "environment": "real"}, (st2, b2))
call("POST", f"/robots/{NXT}/environment", {"environment": "mujoco"})

HOST["up_refusal"] = {"code": "up_elsewhere", "message": "nxt-shooterbot is up in 'mujoco': take it down first"}
say_up(NXT, "mujoco")
st, b = call("POST", f"/robots/{EV3}/environment", {"environment": "mujoco"})
check("a host service that refuses is relayed with its code and status", st == 409 and b["error"]["code"] == "host_up_elsewhere" and "take it down" in b["error"]["message"], (st, b))
HOST["up_refusal"] = None

# --- the token ---------------------------------------------------------------------------------------------------------------------------------------------
HOST["token"] = "s3cret"
st, b = call("POST", f"/robots/{EV3}/environment", {"environment": "mujoco"})
check("a host service that wants a token and Mission Control has none: 502 with the host's code", st == 502 and b["error"]["code"] == "host_unauthorized", (st, b))
withtoken = Environments(inst, token="s3cret", ttl=0.0)
withtoken.bring_up(EV3, "mujoco")
check("Mission Control with $OUTPOST_HOST_TOKEN sends it as a bearer token on /up", HOST["up_calls"][-1][2] == "Bearer s3cret", HOST["up_calls"][-1])
HOST["token"] = None

# --- a host service that does not answer --------------------------------------------------------------------------------------------------------------
dead = Environments(installation.parse({"installation": 1, "environments": [{"robot": NXT, "environment": "mujoco", "host": "http://127.0.0.1:1"}],
                                        "robots": {NXT: {"registration": str(REPO / "robots" / NXT / "registration.json")}}}, path), ttl=0.0, timeout=1.0)
rows = dead.listing(NXT)
check("a host service that does not answer is `unreachable`, with why, and no bring up", rows[0]["state"] == "unreachable" and rows[0]["bring_up"] is False and "did not answer" in rows[0]["reason"], rows)
try:
    dead.bring_up(NXT, "mujoco")
    code = ""
except Exception as exc:
    code = getattr(exc, "code", "")
check("... asking it to bring one up fails `unreachable`", code == "unreachable", code)

# --- the real environment's shape --------------------------------------------------------------------------------------------------------------------------
say_down(NXT, "mujoco")
envs.choose(NXT, "real")
rt.cfg.reload()
check("choosing `real` makes the robot a real one: the profile's real variant, and a real run is refused until the robot's safety rule allows it",
      rt.cfg.variant == "real" and rt.cfg.runs_real and rt.cfg.real_run_refusal() is not None, (rt.cfg.variant, rt.cfg.runs_real))

# `allow_real_runs` as the installation entry's key: a robot with entries has no robot file to carry it (ADR-0040 decision 4)
def real_installation(**over):
    raw = json.loads(path.read_text())
    raw["environments"] = [{**e, **over} if e["environment"] == "real" else e for e in raw["environments"]]
    return installation.parse(raw, path)

for label, over, allowed in (("an entry that says nothing", {}, False), ("allow_real_runs false", {"allow_real_runs": False}, False),
                             ("allow_real_runs true on the real entry", {"allow_real_runs": True}, True)):
    e2 = Environments(real_installation(**over), token=None, ttl=0.0)
    e2.choose(NXT, "real")
    cfg2 = robot_configs(e2.inst, e2, set())[0]
    refusal = cfg2.real_run_refusal()
    check(f"the real environment with {label}: a real run is {'allowed' if allowed else 'refused, naming the key'}",
          (refusal is None) if allowed else (refusal is not None and "allow_real_runs" in refusal), refusal)
e3 = Environments(real_installation(allow_real_runs=True), token=None, ttl=0.0)
e3.choose(NXT, "mujoco")
check("the key on the real entry does not make the simulator's runs real, and a simulated robot has nothing to refuse",
      robot_configs(e3.inst, e3, set())[0].real_run_refusal() is None and not robot_configs(e3.inst, e3, set())[0].runs_real)
envs.choose(NXT, "mujoco")
rt.cfg.reload()
check("... and back to a simulator, the sim variant", rt.cfg.variant == "sim" and not rt.cfg.runs_real)

# --- RFC-0048 W3: the world chosen at bring-up --------------------------------------------------------------------------------------------------------------
st, b = call("GET", f"/robots/{NXT}/worlds")
check("with no Observatory named there are no worlds, and the answer says why, not an error", st == 200 and b["worlds"] == [] and "Observatory" in b.get("why", ""), (st, b))
raw = json.loads(path.read_text())
path.write_text(json.dumps({**raw, "observatory": URL}))       # read again by each call (mapsave._observatory)
st, b = call("GET", f"/robots/{NXT}/worlds")
check("the worlds are the Observatory's scenes that are not a challenge's seed, an evaluation's copy, a scene sent by content or an imported run's "
      "'unmapped', by name; a robot that is not up has no default (an entry names no world, RFC-0048)",
      st == 200 and [w["id"] for w in b["worlds"]] == ["basement", "apartment"] and b["default"] is None, (st, b))
say_down(NXT, "mujoco")
HOST["up_calls"].clear()
st, b = call("POST", f"/robots/{NXT}/environment", {"environment": "mujoco", "world": "apartment"})
check("Bring up in a world asks the host service for /up with that scene by id", st == 202 and HOST["up_calls"] and HOST["up_calls"][-1][0] == "/up"
      and HOST["up_calls"][-1][1] == {"robot": NXT, "environment": "mujoco", "scene": "apartment"}, (st, b, HOST["up_calls"]))
ws = b["environment"].get("world_site") or {}
site = next((x for x in mc.sites.list() if x["kind"] == "world apartment"), None)
check("... and the robot is put at the world's site, made the first time: named after the world, its rooms as areas, its dock where the world starts this robot",
      ws.get("made") is True and site is not None and site["name"] == "The simulated apartment" and mc.sites.robot_site(NXT) == site["id"]
      and [a["name"] for a in mc.sites.areas(site["id"])] == ["kitchen", "corridor"]
      and site["dock_pose"] == {"x": 0.0, "y": 2.3, "yaw": 1.5708, "frame": "site", "set_from": "world_start", "robot": NXT}, (ws, site))
say_down(NXT, "mujoco")
st, b = call("POST", f"/robots/{NXT}/environment", {"environment": "mujoco", "world": "apartment"})
check("a second bring-up in the same world uses its site again, and makes no other", (b["environment"].get("world_site") or {}).get("made") is False
      and sum(1 for x in mc.sites.list() if x["kind"] == "world apartment") == 1, b)
for body, code in (({"environment": "real", "world": "apartment", "up": False}, "world_for_real"), ({"environment": "mujoco", "world": "../etc"}, "bad_world"),
                   ({"environment": "mujoco", "world": 3}, "bad_world")):
    st, b = call("POST", f"/robots/{NXT}/environment", body)
    check(f"refused: {body} is {code}", st in (400, 422) and b["error"]["code"] == code, (st, b))
HOST["status"][NXT] = {"state": "up", "environment": "mujoco"}
HOST["rows"][(NXT, "mujoco")] = row(NXT, "mujoco", up=True, gate="127.0.0.1:8001", referee="127.0.0.1:8061", world="apartment", start=[0.0, 2.3, 1.5708])
st, b = call("GET", f"/robots/{NXT}/environments")
up_row = next(r for r in b["environments"] if r["environment"] == "mujoco")
check("an environment that is up says the world the host service brought it up in, and where it started", up_row.get("world") == "apartment" and up_row.get("start") == [0.0, 2.3, 1.5708], up_row)
st, b = call("GET", "/robots")
nxt = next(r for r in b["robots"] if r["id"] == NXT)
check("the robot's brief carries the running world, for its card, and no default of an entry's", nxt.get("environment_world") == "apartment"
      and "environment_default_world" not in nxt, {k: v for k, v in nxt.items() if k.startswith("environment")})
st, b = call("GET", f"/robots/{NXT}/worlds")
check("the worlds offer the world it is up in first (`default`), and no scene of kind 'no layout' (an imported run's 'unmapped')",
      st == 200 and b["default"] == "apartment" and "unmapped" not in [w["id"] for w in b["worlds"]], b)
st, b = call("GET", f"/robots/{NXT}/scene")
check("the scene route reads the world it runs in, and the start the host service gives", st == 200 and b["running"] is True and b["scene_id"] == "apartment"
      and b["spawn"] == [0.0, 2.3, 1.5708] and b["scene"]["starts"]["duck"] == [0.0, 0.0, 0.0], {k: b.get(k) for k in ("running", "scene_id", "spawn", "why")})
say_down(NXT, "mujoco")
path.write_text(json.dumps(raw))

server.shutdown()
mc.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("environments")
