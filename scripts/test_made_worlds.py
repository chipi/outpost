"""A world a person made, from the Workshop to a robot's bring-up (RFC-0063 section 14): the real Workshop and the real Mission Control over HTTP, with a stand-in for the host service and for the
Observatory's forwarding to the Workshop. No simulator, no model. It is here and not in an app because no app may import the other.
Run: PYTHONPATH=<the libs' and both apps' src> python scripts/test_made_worlds.py"""

import atexit
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp(prefix="made-worlds-"))
atexit.register(shutil.rmtree, tmp, True)
failures = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        failures.append(name)


def ask(method, url, body=None, headers=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


from mission_control import worlds as made_worlds  # noqa: E402
from outpost_workshop import api, madeworlds  # noqa: E402
from outpost_workshop.server import WorkshopServer  # noqa: E402

(tmp / "units.json").write_text("{}")
(tmp / "sensors").mkdir()
workshop = WorkshopServer(0, api.Workshop(tmp / "sensors", tmp / "units.json", state=tmp / "workshop"))
threading.Thread(target=workshop.serve_forever, args=(0.01,), daemon=True).start()
W = f"http://127.0.0.1:{workshop.port}/api/v1"

UPS, STATUS, AWAY, ROW = [], {}, [], {"up": False}


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.startswith("/workshop/api/v1/"):
            self._send(*((502, {"error": "away"}) if AWAY else ask("GET", W + self.path[len("/workshop/api/v1"):])))
        elif self.path == "/api/v1/scenes":
            self._send(200, {"scenes": [{"id": "apartment", "name": "The simulated apartment", "kind": "apartment"}, {"id": "world-0123456789abcdef", "name": "a run's copy", "kind": "made"}]})
        elif self.path == "/environments":
            self._send(200, {"environments": [{"robot": ROBOT, "environment": "mujoco", "host": URL, **ROW}]})
        elif self.path == "/status":
            self._send(200, {"robots": STATUS, "lock": {"held": False}})
        else:
            self._send(404, {"ok": False, "error": {"code": "not_found", "message": self.path}})

    def do_POST(self):
        UPS.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self._send(202, {"ok": True, "state": "starting"})


ROBOT = "ev3-base"
host = ThreadingHTTPServer(("127.0.0.1", 0), Host)
threading.Thread(target=host.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{host.server_address[1]}"
path = tmp / "installation.json"
path.write_text(json.dumps({"installation": 1, "state": str(tmp / "state"), "observatory": URL, "environments": [{"robot": ROBOT, "environment": "mujoco", "host": URL}],
                            "robots": {ROBOT: {"registration": str(REPO / "robots" / ROBOT / "registration.json")}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)

from mission_control.api import serve  # noqa: E402
from mission_control.core import MissionControl  # noqa: E402
from mission_control.environments import Environments, robot_configs  # noqa: E402
from runfile import installation, scenefile  # noqa: E402

inst = installation.load(path)
envs = Environments(inst, token=None, ttl=0.0)
mc = MissionControl(robot_configs(inst, envs, set()), environments=envs)
server = serve(mc, "127.0.0.1", 0)
threading.Thread(target=server.serve_forever, daemon=True).start()
M = f"http://127.0.0.1:{server.server_address[1]}/api/v1/robots/{ROBOT}"

# --- the Workshop's routes ------------------------------------------------------------------------------------------------------
st, b = ask("GET", W + "/worlds")
ok("no worlds yet is an empty list", st == 200 and b == {"worlds": [], "problems": []}, (st, b))
st, b = ask("GET", W + "/worlds/examples")
ok("the examples can be started from", st == 200 and "family-flat" in [e["id"] for e in b["examples"]], (st, b))
st, flat = ask("POST", W + "/worlds", {"example": "family-flat", "said": "a flat for a family"}, {"X-Client": "operator"})
ok("a new world from an example", st == 201 and flat["version"] == 1 and flat["versions"][0]["client"] == "operator", (st, flat))
WID = flat["id"]
rug = {"do": "paint", "colour": "red", "rect": [1, 2, 1, 2]}
for name, want, p, body in (("a body with something else in it", (400, "bad_request"), "/worlds", {"example": "maze", "x": 1}), ("two ways to start at once", (400, "bad_request"), "/worlds", {"example": "maze", "copy": {"world": WID}}),
                            ("an example that is not there", (404, "not_found"), "/worlds", {"example": "../maze"}), ("a world that is not there", (404, "world_not_found"), "/worlds/nowhere/steps", {"base": 1, "steps": [rug]}),
                            ("a step that cannot be", (422, "bad_step"), f"/worlds/{WID}/steps", {"base": 1, "steps": [{"do": "put", "thing": "piano", "at": [1, 1]}]}),
                            ("a change with no version", (400, "bad_request"), f"/worlds/{WID}/steps", {"steps": [rug]}), ("steps that are no list", (400, "bad_request"), f"/worlds/{WID}/steps", {"base": 1, "steps": 5}),
                            ("a description that is no world", (400, "bad_request"), "/worlds", {"description": 5}), ("a copy of a list", (404, "world_not_found"), "/worlds", {"copy": {"world": []}}),
                            ("a verb that is not there", (404, "not_found"), f"/worlds/{WID}/burn", {})):
    st, b = ask("POST", W + p, body)
    code = b.get("error", {}).get("code") if isinstance(b.get("error"), dict) else b.get("code") or b.get("error")
    ok(f"refused: {name} is {want[0]} {want[1]}", (st, code) == want, (st, b))
ok("... and none of it changed the world", ask("GET", f"{W}/worlds/{WID}")[1]["version"] == 1)
for q in ("robot=1,2,3", "robot=a,b,c,d", "robot=nan,1,1,1", "robot=0.3,0.1,0.2,0.0001", "version=x"):
    ok(f"refused: ?{q}", ask("GET", f"{W}/worlds/{WID}?{q}")[0] == 400, ask("GET", f"{W}/worlds/{WID}?{q}"))

# --- chosen in Mission Control ----------------------------------------------------------------------------------------------------
st, b = ask("GET", M + "/worlds")
made = [w for w in b["worlds"] if w["kind"] == "made"]
ok("Mission Control offers it, once, with the Observatory's own worlds after it", st == 200 and [w["id"] for w in b["worlds"]] == [flat["versions"][0]["scene"], "apartment"], (st, b))
ok("... with what this robot can do in it", made and made[0]["missions"] is True and isinstance(made[0]["notes"], list), made)
# --- a check that takes long keeps nobody waiting: the Observatory gives the Workshop 5 s, and a robot's first look at seven worlds took longer (2026-12-29) ---
quick, wait_s, asked, cfg = madeworlds.check.check, madeworlds.ANSWER_S, "?robot=0.12,0.15,0.3,0.05", mc.robot(ROBOT).cfg
gate, own = threading.Event(), cfg.profile
madeworlds.check.check = lambda *a: quick(*a) if gate.wait(20) else None
madeworlds.ANSWER_S = 0.2
t0 = time.monotonic()
st, b = ask("GET", W + "/worlds" + asked)
ok("the list is there though a world is still being checked, and says which", st == 200 and time.monotonic() - t0 < 5 and b["worlds"][0].get("checking") is True and "facts" not in b["worlds"][0], (st, b))
cfg.profile = dict(zip(made_worlds.ROBOT_NUMBERS, (0.12, 0.15, 0.3, 0.05)))
slow = next(w for w in ask("GET", M + "/worlds")[1]["worlds"] if w["kind"] == "made")
ok("Mission Control says so, and does not offer it before it is known", slow.get("checking") is True and slow["missions"] is False and "checked" in slow["notes"][0], slow)
gate.set()
until = time.monotonic() + 20
while time.monotonic() < until and ask("GET", W + "/worlds" + asked)[1]["worlds"][0].get("checking"):
    time.sleep(0.05)
slow = next(w for w in ask("GET", M + "/worlds")[1]["worlds"] if w["kind"] == "made")
ok("... and once it is checked, what was found", "checking" not in slow and slow["missions"] is True, slow)


def broken(*a):
    raise ValueError("no such thing")


madeworlds.check.check = broken
st, b = ask("GET", W + "/worlds?robot=0.12,0.16,0.3,0.05")
ok("a check that fails is said, not waited for", st == 400 and "no such thing" in json.dumps(b), (st, b))
madeworlds.check.check, madeworlds.ANSWER_S, cfg.profile = quick, wait_s, own
ok("... and is tried again when asked again", ask("GET", W + "/worlds?robot=0.12,0.16,0.3,0.05")[1]["worlds"][0].get("facts") is not None)

st, b = ask("POST", M + "/environment", {"environment": "mujoco", "world": made[0]["id"]})
sent = UPS[-1]["scene"] if UPS else {}
ok("bringing the robot up in it sends the world itself", st == 202 and isinstance(sent, dict) and scenefile.content_id(sent) == made[0]["id"] == sent["id"], (st, b))
sites = [x for x in mc.sites.list() if x["kind"].startswith("world ")]
ok("its places are made, named after it, with its rooms", len(sites) == 1 and sites[0]["name"] == "Family flat" and {a["name"] for a in mc.sites.areas(sites[0]["id"])} == {r["name"] for r in sent["rooms"]}, sites)
site = sites[0]["id"]
mc.sites.create_area(site, "Reading corner", None, [[0.0, 0.0], [0.5, 0.0], [0.5, 0.5], [0.0, 0.5]])
STATUS[ROBOT] = {"state": "up", "environment": "mujoco"}
ROW.update(up=True, gate="127.0.0.1:9", referee="127.0.0.1:9", truth="127.0.0.1:9", sockets={}, world=made[0]["id"], start=[0.0, 0.0, 0.0])
st, b = ask("GET", M + "/scene")
ok("its map is there before any run has left a copy in the Observatory, with the loose things on it", st == 200 and b["scene_id"] == made[0]["id"] and (b["scene"] or {}).get("rooms") == sent["rooms"]
   and b["scene"].get("objects") == sent.get("objects") and b["scene"].get("markings") == sent.get("markings"), (st, {k: v for k, v in b.items() if k != "scene"}))
other = "spare"
mc.robots[other] = mc.robots[ROBOT]
mc.sites.assign_robot(other, site)
real_listing = mc.environments.listing
mc.environments.listing = lambda r, fresh=False: [{"environment": "mujoco", "up": True, "world": made[0]["id"]}] if r == other else real_listing(r, fresh)
got = made_worlds.made_world(mc, ROBOT, made[0]["id"])
ok("two robots may be in one version of a world", made_worlds.shared_by(mc, ROBOT, got, made[0]["id"]) is None)
ok("... and not in two: they share its rooms", made_worlds.shared_by(mc, ROBOT, got, "world-0123456789abcdef") == other)
mc.environments.listing = real_listing
del mc.robots[other]
mc.sites.assign_robot(other, None)
STATUS.clear()
ROW.clear()
ROW["up"] = False

# --- a version's rooms in the site: ours are moved, a person's are left ---------------------------------------------------------------
box = lambda name, x0, x1=None: {"name": name, "x0": x0, "x1": (x0 + 1) if x1 is None else x1, "y0": 0, "y1": 1}
sid = mc.sites.create("Follow test", "test")["id"]
follow = lambda *rooms: made_worlds._rooms_follow(mc.sites, sid, list(rooms))
names = lambda: {a["name"]: a["outline"][0][0] for a in mc.sites.areas(sid)}
follow(box("kitchen", 0), box("Hall", 1), box("Bath", 2), box("Study", 3), box("Attic", 4))
follow(box("Kitchen", 0), box("Hall", 1.5), box("Bath", 2), box("Study", 3), box("Attic", 4))
ok("a room renamed only in capitals keeps its area, and one that moved is moved", names() == {"Kitchen": 0, "Hall": 1.5, "Bath": 2, "Study": 3, "Attic": 4}, names())
mc.sites.update_area(sid, "Bath", {"name": "Spa"})
mc.sites.update_area(sid, "Hall", {"outline": [[1.2, 0], [2, 0], [2, 1], [1.2, 1]]})
mc.sites.merge_areas(sid, "Study", "Attic")
mc.sites.create_area(sid, "Den", "room", [[8, 0], [9, 0], [9, 1], [8, 1]])
was = {a["name"]: a["outline"] for a in mc.sites.areas(sid)}
follow(box("Kitchen", 0), box("Hall", 1.5), box("Bath", 2), box("Study", 3), box("Attic", 4), box("Den", 6))
ok("what a person renamed, reshaped, merged or drew is not set back and not made twice", {a["name"]: a["outline"] for a in mc.sites.areas(sid)} == was, names())
follow(box("Kitchen", 0))
ok("... and is not taken away with the room it was", set(names()) == {"Kitchen", "Spa", "Hall", "Study", "Den"}, names())
follow(box("Cellar", 0))
ok("a room that is gone from the world goes, and a new one comes", "Kitchen" not in names() and names()["Cellar"] == 0, names())

st, two = ask("POST", f"{W}/worlds/{WID}/steps", {"base": 1, "steps": [rug], "said": "a red rug"})
ok("a change is version 2", st == 201 and two["version"] == 2, (st, two))
ok("the same change again is told the world moved on", ask("POST", f"{W}/worlds/{WID}/steps", {"base": 1, "steps": [rug]})[0] == 409)
st, b = ask("GET", M + "/worlds")
new = [w for w in b["worlds"] if w["kind"] == "made"]
ok("Mission Control offers the newest version only", len(new) == 1 and new[0]["version"] == 2 and new[0]["id"] != made[0]["id"], new)
st, b = ask("POST", M + "/environment", {"environment": "mujoco", "world": new[0]["id"]})
ok("the next bring-up is in the new version", st == 202 and UPS[-1]["scene"]["id"] == new[0]["id"], (st, b))
ok("... in the same places, and what the person drew is still there", len([x for x in mc.sites.list() if x["kind"].startswith("world ")]) == 1 and "Reading corner" in {a["name"] for a in mc.sites.areas(site)})
st, b = ask("POST", M + "/environment", {"environment": "mujoco", "world": made[0]["id"]})
ok("an earlier version can still be driven in by its id", st == 202 and UPS[-1]["scene"]["id"] == made[0]["id"], (st, b))
n = len(UPS)
st, b = ask("POST", M + "/environment", {"environment": "mujoco", "world": "world-ffffffffffffffff"})
ok("a world nobody made is refused, and nothing is brought up", st == 404 and b["error"]["code"] == "no_such_world" and len(UPS) == n, (st, b))
ask("POST", f"{W}/worlds/{WID}/away", {"away": True})
ok("a world put away is not offered", [w["id"] for w in ask("GET", M + "/worlds")[1]["worlds"]] == ["apartment"])
ask("POST", f"{W}/worlds/{WID}/away", {"away": False})
AWAY.append(1)
st, b = ask("GET", M + "/worlds")
ok("with the Workshop away the other worlds are still offered, and it says why", st == 200 and [w["id"] for w in b["worlds"]] == ["apartment"] and "502" in b.get("made_why", ""), (st, b))
st, b = ask("POST", M + "/environment", {"environment": "mujoco", "world": new[0]["id"]})
ok("... and a made world is refused with the reason, not brought up as something else", st == 502 and b["error"]["code"] == "world_unreadable" and len(UPS) == n, (st, b))

print(f"{'FAIL' if failures else 'PASS'}: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.stdout.flush()
shutil.rmtree(tmp, True)
os._exit(1 if failures else 0)      # the servers' threads do not end by themselves
