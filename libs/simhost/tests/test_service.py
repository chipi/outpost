"""The host service (outpost_host.service) against fake drivers and a fake referee: the routes, that up and place answer at once and are polled, the
state transitions, the token rule, the 409 refusals while a goal runs, the machine lock held during an operation, the entries for this machine.
Real HTTP on a free loopback port; no simulator. Run: cd libs/simhost && uv run python tests/test_service.py"""

import atexit
import json
import os
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from outpost_host import lock, service
from outpost_host.service import Running
from runfile import installation

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="svc-"))
atexit.register(shutil.rmtree, tmp, True)
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)


class FakeDriver:
    def __init__(self, delay=0.0, fail=None, cannot_place=None):
        self.delay, self.fail, self.cannot_place, self.calls = delay, fail, cannot_place, []
        self.lock_seen = None

    def up(self, job):
        self.calls.append(("up", job.robot, job.environment, job.spawn, job.scene, job.profile_version, job.state))
        self.lock_seen = lock.status()
        time.sleep(self.delay)
        if self.fail:
            raise RuntimeError(self.fail)
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, {"kind": "fake"}, None, "handle")

    def place(self, job, running, start, scene):
        self.calls.append(("place", start, scene))
        time.sleep(self.delay)
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, running.host_json, None, "handle2")

    def down(self, job, running):
        self.calls.append(("down", running.host if running else None))

    def refuses_place(self, job, start):
        return self.cannot_place if start is not None else None


class FakeReferee:
    def __init__(self):
        self.calls = []

    def start(self, job, running):
        self.calls.append(("start", job.robot))
        return "127.0.0.1:3333"

    def stop(self, job):
        self.calls.append(("stop", job.robot))


def inst(entries, state=True):
    d = {"installation": 1, "robots": {"r1": {}, "r2": {}}, "environments": entries}
    if state:
        d["state"] = str(tmp / "state")
    return installation.parse(d, tmp / "installation.json")


E1 = {"robot": "r1", "environment": "mujoco", "host": "http://127.0.0.1:8050"}
WORLD = {"id": "w", "starts": {"default": [0, 2.3, 1.57]}}       # the world a test brings a robot up in, by content (RFC-0048: an entry names none)
E2 = {"robot": "r2", "environment": "mujoco", "host": "http://127.0.0.1:8050"}


def start(driver=None, referee=None, token=None, bind="127.0.0.1:0", entries=(E1, E2), ask=lambda a: False):
    svc = service.Service(inst(list(entries)), {"mujoco": driver or FakeDriver()}, referee, bind, token, ask, say=lambda m: None)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    return svc, f"http://127.0.0.1:{svc.port}"


def call(url, body=None, token=None, method=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait(cond, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def state(url, robot="r1"):
    return call(url + "/status")[1]["robots"].get(robot, {})


# ---- a stepped run (RFC-0062) is asked for at `up`, and refused where there is none ---------------------------------------------------------
sdrv = FakeDriver()
ssvc = service.Service(inst([E1, {**E2, "environment": "pollen"}]), {"mujoco": sdrv, "pollen": sdrv}, None, "127.0.0.1:0", None, lambda a: False, say=lambda m: None)
threading.Thread(target=ssvc.serve, daemon=True).start()
while ssvc.server is None:
    time.sleep(0.01)
surl = f"http://127.0.0.1:{ssvc.port}"
UP = {"scene": WORLD, "robot": "r1", "environment": "mujoco"}
st, body = call(surl + "/up", {**UP, "stepped": "yes"})
check("an up whose `stepped` is not true or false is 400, nothing started", st == 400 and body["error"]["code"] == "bad_request" and sdrv.calls == [], (st, body))
st, body = call(surl + "/up", {**UP, "robot": "r2", "environment": "pollen", "stepped": True})
check("a stepped up in another simulator than MuJoCo is 422 not_supported, nothing started", st == 422 and body["error"]["code"] == "not_supported" and sdrv.calls == [], (st, body))
for first, other in ((True, {}), (False, {"stepped": True})):
    call(surl + "/up", {**UP, "stepped": first})
    was_up = wait(lambda: state(surl).get("state") == "up")
    st, body = call(surl + "/up", {**UP, **other})
    check(f"a robot up {'stepped' if first else 'on real time'} is not handed to a caller who asked for the other clock: 409 other_clock, still up",
          was_up and st == 409 and body["error"]["code"] == "other_clock" and state(surl)["state"] == "up", (st, body))
    st, body = call(surl + "/up", {**UP, "stepped": first})
    check("... and the same clock again is the robot that is up", st == 200 and body["state"] == "up", (st, body))
    call(surl + "/down", {"robot": "r1"})
    wait(lambda: state(surl).get("state") == "down")

drv, ref = FakeDriver(delay=0.6), FakeReferee()
svc, url = start(drv, ref)
st, body = call(url + "/environments")
check("GET /environments lists this machine's entries, none up, with no world or start of their own (RFC-0048)",
      st == 200 and [(e["robot"], e["up"]) for e in body["environments"]] == [("r1", False), ("r2", False)]
      and not {"scene", "spawn", "world", "start"} & set(body["environments"][0]), body)
st, body = call(url + "/up", {"robot": "r1", "environment": "mujoco"})
check("POST /up of a simulator with no scene is refused 409 no_scene, nothing started (RFC-0048: every simulated up names its world)",
      st == 409 and body["error"]["code"] == "no_scene" and state(url) == {"state": "down"}, (st, body))
check("GET /status: every robot of the entries is down, and the lock is free", call(url + "/status")[1] == {"robots": {"r1": {"state": "down"}, "r2": {"state": "down"}},
                                                                                                       "lock": {"held": False, "holder": ""}})
check("an unknown route is 404 with a code", call(url + "/nope")[0] == 404 and call(url + "/nope", {})[0] == 404)

t0 = time.monotonic()
st, body = call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "profile_version": 2})
answered = time.monotonic() - t0
check("POST /up answers at once (the driver takes 0.6 s) with 202 and state starting", st == 202 and body["state"] == "starting" and answered < 0.4, (st, body, answered))
check("/status says starting, with the environment", state(url) == {"state": "starting", "environment": "mujoco", "op": "up"}, state(url))
check("while it works the machine lock is held, by the service, with what it does",
      "outpost-host up r1 mujoco" in call(url + "/status")[1]["lock"]["holder"] and call(url + "/status")[1]["lock"]["held"], call(url + "/status")[1]["lock"])
check("a second up of the same robot and environment meanwhile is the same answer, not a second bring-up", call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})[1]["state"] == "starting"
      and [c[0] for c in drv.calls] == ["up"], drv.calls)
check("an up of another environment of a robot that is busy is refused 409", call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "pollen"})[0] == 404)
check("it reaches `up`", wait(lambda: state(url).get("state") == "up"), state(url))
check("the driver was given the world's start, the profile version and an entry folder under the installation's state",
      drv.calls[0][3] == (0.0, 2.3, 1.57) and drv.calls[0][5] == 2 and drv.calls[0][6] == tmp / "state" / "host" / "r1-mujoco", drv.calls[0])
check("the referee was started after the driver, and the lock is free again", ref.calls == [("start", "r1")] and call(url + "/status")[1]["lock"]["held"] is False, ref.calls)
row = call(url + "/environments")[1]["environments"][0]
check("/environments names the stored profile version the robot was brought up on (None for the library profile), so a course can refuse another", row["profile_version"] == 2, row)
check("/environments says up, with the gate, truth and referee addresses", row["up"] is True and row["gate"] == "127.0.0.1:1111" and row["truth"] == "127.0.0.1:2222"
      and row["referee"] == "127.0.0.1:3333", row)
check("up again is 200 up and starts nothing", call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"}) == (200, {"ok": True, "state": "up"}) and len(drv.calls) == 1)

st, body = call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "other"})
check("an environment with no entry is 404 no_such_environment", st == 404 and body["error"]["code"] == "no_such_environment", body)
check("a body with no robot is 400", call(url + "/up", {"scene": WORLD, "environment": "mujoco"})[0] == 400 and call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": "no"})[0] == 400)

svc.ask = lambda address: True
st, body = call(url + "/down", {"robot": "r1"})
check("down is 409 goal_running while the referee reports a goal running, and nothing was stopped", st == 409 and body["error"]["code"] == "goal_running"
      and ("stop", "r1") not in ref.calls and state(url)["state"] == "up", (st, body))
st, body = call(url + "/place", {"robot": "r1", "start": [-0.4, 2.3, 1.57]})
check("place is 409 goal_running too", st == 409 and body["error"]["code"] == "goal_running", body)
svc.ask = lambda address: False

# the referee is asked outside the service's lock: a slow referee (its ask may take 3 s) holds no other request (/status, /environments) behind it
for verb, body_, busy_verb in (("place", {"robot": "r1", "start": [-0.4, 2.3, 1.57]}, "down"), ("down", {"robot": "r1"}, "place")):
    asking, release = threading.Event(), threading.Event()

    def slow_ask(address, asking=asking, release=release):
        asking.set()
        release.wait(10)
        return True
    svc.ask = slow_ask
    answer = []
    caller = threading.Thread(target=lambda v=verb, b=body_: answer.append(call(url + "/" + v, b)), daemon=True)
    caller.start()
    check(f"{verb}: the referee is being asked", asking.wait(5))
    t0 = time.monotonic()
    row_ = state(url)
    check(f"/status answers at once while the referee is slow to answer a {verb} (the lock is not held across the ask)", time.monotonic() - t0 < 1.0 and row_.get("state") == "up", (row_, time.monotonic() - t0))
    check(f"{verb}: another verb meanwhile is 409 busy, the robot is reserved", call(url + "/" + busy_verb, {"robot": "r1", "start": [0, 0, 0]})[1].get("error", {}).get("code") == "busy")
    release.set()
    caller.join(10)
    check(f"{verb}: the referee's goal_running is still 409, and the robot is as it was (up, nothing in flight)", answer and answer[0][0] == 409
          and answer[0][1]["error"]["code"] == "goal_running" and state(url) == {"state": "up", "environment": "mujoco", **({"referee": "127.0.0.1:3333"} if "referee" in state(url) else {})}
          and "op" not in state(url), (answer, state(url)))
svc.ask = lambda address: False

drv.cannot_place = "this simulator cannot place"
st, body = call(url + "/place", {"robot": "r1", "start": [0, 0, 0]})
check("place on a simulator that cannot is 422 cannot_place, the state unchanged", st == 422 and body["error"]["code"] == "cannot_place" and state(url)["state"] == "up", (st, body))
drv.cannot_place = None
check("place with neither start nor scene is 400", call(url + "/place", {"robot": "r1"})[0] == 400 and call(url + "/place", {"robot": "r1", "start": [1, 2]})[0] == 400)
check("place of a robot that is not up is 409 not_up", call(url + "/place", {"robot": "r2", "start": [0, 0, 0]})[1]["error"]["code"] == "not_up")
t0 = time.monotonic()
st, body = call(url + "/place", {"robot": "r1", "start": [-0.4, 2.3, 1.57], "scene": {"id": "x"}})
check("place answers at once, state placing", st == 202 and body["state"] == "placing" and time.monotonic() - t0 < 0.4 and state(url)["state"] == "placing", (st, body))
check("a down meanwhile is 409 busy", call(url + "/down", {"robot": "r1"})[1]["error"]["code"] == "busy")
check("it returns to up, the driver got the start and the scene; the referee was not restarted", wait(lambda: state(url).get("state") == "up")
      and drv.calls[1] == ("place", (-0.4, 2.3, 1.57), {"id": "x"}) and ref.calls == [("start", "r1")], (drv.calls, ref.calls))

svc.ask = lambda address: True
st, body = call(url + "/down", {"robot": "r1", "force": True})
check("down with force goes ahead even with a goal running: 202", st == 202, (st, body))
check("it ends down: the referee stopped, then the driver, the lock free", wait(lambda: state(url).get("state") == "down") and ref.calls[-1] == ("stop", "r1")
      and drv.calls[-1] == ("down", "handle2") and not call(url + "/status")[1]["lock"]["held"], (ref.calls, drv.calls))
check("down of a robot that is down is 200 down", call(url + "/down", {"robot": "r1"}) == (200, {"ok": True, "state": "down"}))
svc.shutdown()

drv = FakeDriver(fail="the gate program exited (3)")
ref = FakeReferee()
svc, url = start(drv, ref)
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
check("a driver that raises: state failed with the reason, the environment named", wait(lambda: state(url).get("state") == "failed")
      and "the gate program exited (3)" in state(url)["reason"] and state(url)["environment"] == "mujoco", state(url))
check("and what had started is cleaned up (referee and driver stopped)", ("stop", "r1") in ref.calls and drv.calls[-1][0] == "down", (ref.calls, drv.calls))
drv.fail = None
check("an up after a failure tries again", call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})[0] == 202 and wait(lambda: state(url).get("state") == "up"), state(url))
st, body = call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": False})
check("referee false: an up that is already up is 200 (nothing restarted)", st == 200)
call(url + "/down", {"robot": "r1"})
wait(lambda: state(url).get("state") == "down")
before = len(ref.calls)
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": False})
wait(lambda: state(url).get("state") == "up")
row = call(url + "/environments")[1]["environments"][0]
check("referee false brings up the driver with no referee, and /environments has no referee address", ("start", "r1") not in ref.calls[before:] and "referee" not in row, (ref.calls, row))
svc.shutdown()
check("shutdown takes down what the service brought up", drv.calls[-1][0] == "down" and ("stop", "r1") == ref.calls[-1], (drv.calls[-1], ref.calls[-1]))

svc, url = start(FakeDriver(), FakeReferee(), token="s3cret")
bodyr = {"robot": "r1", "environment": "mujoco", "scene": WORLD}
check("with a token: up, down and place without it are 401, with a wrong one 401",
      all(call(url + p, b)[0] == 401 for p, b in (("/up", bodyr), ("/down", {"robot": "r1"}), ("/place", {"robot": "r1", "start": [0, 0, 0]})))
      and call(url + "/up", bodyr, token="wrong")[0] == 401)
check("environments and status stay open", call(url + "/environments")[0] == 200 and call(url + "/status")[0] == 200)
check("the right token is accepted", call(url + "/up", bodyr, token="s3cret")[0] == 202)
wait(lambda: state(url).get("state") == "up")
svc.shutdown()

for bind in ("0.0.0.0:0", "192.0.2.1:8050"):
    try:
        service.Service(inst([E1]), {}, None, bind, None)
        said = ""
    except ValueError as e:
        said = str(e)
    check(f"bound to {bind}, beyond loopback, with no token: refuses to start, naming the variable", service.TOKEN_ENV in said, said)
check("beyond loopback with a token is allowed", service.Service(inst([E1]), {}, None, "0.0.0.0:0", "t").token == "t")
check("loopback with no token is allowed", service.Service(inst([E1]), {}, None, "127.0.0.1:0", None).token is None and service.is_loopback("localhost"))

other = {**E2, "host": "http://10.9.9.9:8050"}
svc = service.Service(inst([E1, other]), {}, None, "127.0.0.1:8050", None)
check("with entries for two hosts, this service lists only those whose host is its own URL", [e.robot for e in svc.entries()] == ["r1"], svc.entries())
check("with one host in all, it lists all", len(service.Service(inst([E1, E2]), {}, None, "127.0.0.1:9999", None).entries()) == 2)

svc, url = start(FakeDriver(), None, entries=[E1])
st, body = call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
svc.shutdown()
svc2 = service.Service(inst([E1], state=False), {"mujoco": FakeDriver()}, None, "127.0.0.1:0", None, say=lambda m: None)
try:
    svc2.up({"robot": "r1", "environment": "mujoco", "scene": WORLD})
    said = ""
except service.Refused as e:
    said = e.code
check("an installation with no `state` folder refuses an up, naming why", said == "no_state_folder", said)

# the duck's kind (Pollen's simulator), the real driver's rule (ADR-0040 decision 3): a placement with a start other than the dock's (its world's start, the job's)
# is refused cannot_place; the dock's own, within the pose tolerance, is a restart at the dock; a scene alone is not refused
from outpost_host import drivers
REPO_SCENE = Path(__file__).resolve().parents[3] / "scenes" / "apartment" / "scene.json"
E3 = {"robot": "r1", "environment": "pollen", "host": "http://127.0.0.1:8050"}
svc = service.Service(inst([E3]), {"pollen": drivers.Pollen()}, None, "127.0.0.1:0", None, say=lambda m: None)
threading.Thread(target=svc.serve, daemon=True).start()
while svc.server is None:
    time.sleep(0.01)
url = f"http://127.0.0.1:{svc.port}"
svc.slots["r1"] = service.Slot(state="up", environment="pollen", job=service.Job("r1", "pollen", svc.entries()[0], svc.inst, tmp / "duck", None, (0.0, 0.0, 0.0)),
                              running=Running({}, None, None, None))
for start_pose in ([0.5, 0.5, 0.0], [0.0, 0.0, 0.5], [0.01, 0.0, 0.0]):
    st, body = call(url + "/place", {"robot": "r1", "start": start_pose})
    check(f"the duck's driver: a place with start {start_pose} is 422 cannot_place and says why", st == 422 and body["error"]["code"] == "cannot_place"
          and "dock" in body["error"]["message"] and state(url)["state"] == "up" and not state(url).get("op"), (st, body))
check("the duck's driver refuses nothing when no start is given (a scene alone restarts it)", drivers.Pollen().refuses_place(None, None) is None)
dock_job = svc.slots["r1"].job
for pose in ([0.0, 0.0, 0.0], [0.002, -0.002, 0.0005], [0.0, 0.0, 2 * 3.141592653589793]):
    check(f"the duck's driver takes the dock's own pose {pose} (within the pose tolerance)", drivers.Pollen().refuses_place(dock_job, pose) is None)
from outpost_host import mujoco as lego_world
real_tol = dict(lego_world.POSE_TOL)
lego_world.POSE_TOL["ev3-gate"] = (1.0, 1.0, 1.0)       # the EV3's own tolerance moved: the duck's dock is not the EV3's to judge
try:
    check("the duck's dock tolerance is the duck's own (drivers.DOCK_TOL), not the EV3 gate's: widening the EV3's takes no other start",
          drivers.Pollen().refuses_place(dock_job, [0.5, 0.5, 0.0]) is not None and drivers.DOCK_TOL == (3e-3, 3e-3, 1e-3), drivers.Pollen().refuses_place(dock_job, [0.5, 0.5, 0.0]))
finally:
    lego_world.POSE_TOL.update(real_tol)
nodock = service.Job("r1", "pollen", installation.Environment("r1", "pollen", "http://127.0.0.1:8050"), svc.inst, tmp / "duck")
check("a world that names no start for the duck: a start is refused (the dock is not known to compare with)", "dock" in (drivers.Pollen().refuses_place(nodock, [0.0, 0.0, 0.0]) or ""))
svc.slots["r1"].state = "down"
svc.shutdown(bring_down=False)

# the duck's stand-up (ADR-0040 decision 3: with a placement the start pose is the truth at the start): Pollen's restart leaves the duck facing 0.02 to 0.29 rad off the
# dock's yaw, so the driver restarts until the truth reads the dock's pose within STAND_TOL, a bounded number of times, then fails the up with the pose it read
duck_job = service.Job("r1", "pollen", installation.Environment("r1", "pollen", "http://127.0.0.1:8050"), svc.inst, tmp / "duck", None, (0.0, 0.0, 0.0))
for poses, restarts_wanted in (([(0.05, 0.005, 0.02)], 1), ([(0.05, 0.005, 0.29), (0.05, 0.005, 0.22), (0.05, 0.005, 0.03)], 3)):
    resets, queue = [], list(poses)
    duck = drivers.Pollen()
    real_reset, real_pose = drivers.K.reset, drivers.Pollen._pose
    drivers.K.reset = lambda host, *a: resets.append(a)
    drivers.Pollen._pose = lambda self, host: queue.pop(0)
    try:
        duck._stand_up(duck_job, object(), None)
        said = ""
    except RuntimeError as exc:
        said = str(exc)
    finally:
        drivers.K.reset, drivers.Pollen._pose = real_reset, real_pose
    check(f"the duck's stand-up: truth reads {[round(p[2], 2) for p in poses]} rad: {restarts_wanted} restart(s) and it stands", len(resets) == restarts_wanted and said == "", (len(resets), said))
resets, queue = [], [(0.05, 0.005, 0.25)] * (drivers.STAND_TRIES + 4)
real_reset, real_pose = drivers.K.reset, drivers.Pollen._pose
drivers.K.reset = lambda host, *a: resets.append(a)
drivers.Pollen._pose = lambda self, host: queue.pop(0)
try:
    drivers.Pollen()._stand_up(duck_job, object(), None)
    said = ""
except RuntimeError as exc:
    said = str(exc)
finally:
    drivers.K.reset, drivers.Pollen._pose = real_reset, real_pose
check("a duck that never stands straight: the up fails after STAND_TRIES restarts, saying the pose it read and the tolerance",
      len(resets) == drivers.STAND_TRIES and "0.25" in said and "within" in said, (len(resets), said))
nospawn = service.Job("r1", "pollen", installation.Environment("r1", "pollen", "http://127.0.0.1:8050"), svc.inst, tmp / "duck")
resets = []
drivers.K.reset = lambda host, *a: resets.append(a)
try:
    drivers.Pollen()._stand_up(nospawn, object(), None)
finally:
    drivers.K.reset = real_reset
check("an entry with no spawn pose has no dock to compare with: one restart, no truth read", len(resets) == 1, len(resets))

# the referee the service starts is told the service's own URL (--host-service), where it asks for its placement; and the token, when one is set
import types


class Seen(Exception):
    pass


def spy(argv, state, name, env=None, program=None):
    seen.update(argv=argv, env=env)
    raise Seen


seen = {}
real_daemon, real_path = drivers.start_daemon, drivers._repo_path
drivers.start_daemon, drivers._repo_path = spy, lambda *parts: Path("/x").joinpath(*parts)
job = types.SimpleNamespace(robot="r1", state=tmp / "s", scene=Path(__file__).resolve().parents[3] / "scenes" / "apartment" / "scene.json",
                            installation=types.SimpleNamespace(data=tmp / "data", source=tmp / "i.json"), entry=types.SimpleNamespace(), report=lambda *a: None,
                            profile_version=None)
for referee, token in ((drivers.Referee(host_url="http://127.0.0.1:8050"), "tok"), (drivers.Referee(), None)):
    seen.clear()
    os.environ.pop(service.TOKEN_ENV, None)
    if token:
        os.environ[service.TOKEN_ENV] = token
    try:
        referee.start(job, Running({}, {"kind": "fake"}, None, None))
    except Seen:
        pass
    except RuntimeError as exc:
        seen["refused"] = str(exc)
    argv = seen.get("argv", [])
    if referee.host_url:
        check("the referee is started with --host-service <the service's URL> and the service's token in its environment",
              "--host-service" in argv and argv[argv.index("--host-service") + 1] == "http://127.0.0.1:8050" and seen["env"].get(service.TOKEN_ENV) == "tok", seen)
    else:
        check("a referee with no URL to give is not started: it reads its simulator host from the service's /environments", "--host-service" not in argv
              and "no URL" in seen.get("refused", ""), seen)
seen.clear()
try:
    drivers.Referee(host_url="http://127.0.0.1:8050").start(job, Running({}, {"kind": "fake"}, None, None))
except Seen:
    pass
check("an `up` with no profile version starts a referee with no --profile-version", "--profile-version" not in seen["argv"], seen["argv"])
seen.clear()
job.profile_version = 3
try:
    drivers.Referee(host_url="http://127.0.0.1:8050").start(job, Running({}, {"kind": "fake"}, None, None))
except Seen:
    pass
job.profile_version = None
check("an `up` with profile_version 3 starts the referee on it: --profile-version 3", seen["argv"][seen["argv"].index("--profile-version") + 1:][:1] == ["3"], seen["argv"])
seen.clear()
try:
    drivers.Referee(host_url="http://127.0.0.1:8050").start(job, Running({}, {"kind": "fake"}, None, None, truth_token="tok-truth"))
except Seen:
    pass
check("the referee's environment carries the truth port's token (and the navigator's does not get it: see test_navapi_place); a duck, with none, gets none",
      seen["env"].get("OUTPOST_TRUTH_TOKEN") == "tok-truth" and "tok-truth" not in " ".join(seen["argv"]), seen.get("env"))
seen.clear()
try:
    drivers.Referee(host_url="http://127.0.0.1:8050").start(job, Running({}, {"kind": "fake"}, None, None))
except Seen:
    pass
check("a driver with no truth token (the duck's: Pollen's body server takes none) gives the referee none", "OUTPOST_TRUTH_TOKEN" not in seen["env"], seen.get("env"))
os.environ.pop(service.TOKEN_ENV, None)
drivers.start_daemon, drivers._repo_path = real_daemon, real_path

# the entry's takeover list reaches the gate programs as the file they read; an entry with none gives no file
from runfile.installation import Environment
tj = types.SimpleNamespace(state=tmp / "tk-state", entry=Environment("r1", "mujoco", "http://127.0.0.1:8050", takeover=("operator-laptop", "phone")))
names = drivers._takeover_file(tj)
check("the entry's takeover names are written one per line where the gate reads them",
      names == tmp / "tk-state" / "takeover.txt" and names.read_text().split() == ["operator-laptop", "phone"], names)
check("an entry's referee settings are the referee's flags: rtf_low and, for truth false, --no-truth; none for an entry with none",
      drivers._referee_args(Environment("r1", "mujoco", "http://127.0.0.1:8050", referee={"rtf_low": 1.5, "truth": False})) == ["--rtf-low", "1.5", "--no-truth"]
      and drivers._referee_args(Environment("r1", "mujoco", "http://127.0.0.1:8050")) == [], "")
check("an entry with no takeover names gives no file: nobody may take the lock",
      drivers._takeover_file(types.SimpleNamespace(state=tmp / "tk2", entry=Environment("r1", "mujoco", "http://127.0.0.1:8050"))) is None)

# a service bound to every interface answers for its own addresses, not for any host that happens to name its port
wsvc, wurl = start(bind="0.0.0.0:0", token="t")
wport = wsvc.port
check("bound to 0.0.0.0: this machine's loopback, hostname and own address are me",
      all(wsvc._is_me(f"http://{h}:{wport}") for h in ("127.0.0.1", "localhost", socket.gethostname())), "")
check("bound to 0.0.0.0: another machine's name or address with the same port is not me",
      not wsvc._is_me(f"http://other-box.invalid:{wport}") and not wsvc._is_me(f"http://192.0.2.7:{wport}"), "")
check("bound to 0.0.0.0: my own host on another port is not me", not wsvc._is_me(f"http://127.0.0.1:{wport + 1}"), "")

# a daemon that ignores SIGTERM is killed after the grace period; the pid file stays until it is gone
import signal
import subprocess
import sys
from outpost_host import mujoco, simulator

stub_dir = tmp / "stub"
stub_dir.mkdir()
stub = stub_dir / "stubborn_daemon.py"
stub.write_text("import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('ready', flush=True)\nwhile True:\n    time.sleep(1)\n")


def stubborn(name):
    proc = subprocess.Popen([sys.executable, str(stub), name], stdout=subprocess.PIPE)
    proc.stdout.readline()
    (stub_dir / f"{name}.pid").write_text(str(proc.pid))
    return proc


p1 = stubborn("stubborn_daemon")
t0 = time.monotonic()
drivers.stop_daemon(stub_dir, "stubborn_daemon", wait_s=0.6)
p1.wait(timeout=5)
check("stop_daemon: a daemon that ignores SIGTERM is killed (SIGKILL) after the grace period, and its pid file removed",
      p1.returncode == -signal.SIGKILL and not (stub_dir / "stubborn_daemon.pid").exists(), (p1.returncode, time.monotonic() - t0))
p2 = stubborn("stubborn_daemon")
real_grace = getattr(simulator, "GRACE_S", None)
if real_grace is not None:
    simulator.GRACE_S = 0.6
mujoco._stop_pid(stub_dir / "stubborn_daemon.pid", "stubborn_daemon")
p2.wait(timeout=5)
check("mujoco._stop_pid: the same escalation to SIGKILL", p2.returncode == -signal.SIGKILL and not (stub_dir / "stubborn_daemon.pid").exists(), p2.returncode)
if real_grace is not None:
    simulator.GRACE_S = real_grace
p3 = stubborn("stubborn_daemon")
real_cmd = simulator.command_of
simulator.command_of = lambda pid: "stubborn_daemon"        # a process that never goes
drivers.stop_daemon(stub_dir, "stubborn_daemon", wait_s=0.3)
check("stop_daemon: while the process is still there after SIGKILL, the pid file is kept", (stub_dir / "stubborn_daemon.pid").exists())
simulator.command_of = real_cmd
p3.kill()
p3.wait()
(stub_dir / "stubborn_daemon.pid").unlink(missing_ok=True)

# the service's cleanups: under the lock, bounded, and for a slot that is still starting
class LockSeeingDriver(FakeDriver):
    def down(self, job, running):
        self.down_lock_depth = lock._depth
        super().down(job, running)


drv = LockSeeingDriver(fail="boom")
svc, url = start(drv, FakeReferee(), entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
wait(lambda: state(url).get("state") == "failed")
check("_do_up's failure cleanup runs under the simulator lock, as _do_down's does", getattr(drv, "down_lock_depth", 0) > 0, getattr(drv, "down_lock_depth", None))
svc.shutdown()

drv, ref = FakeDriver(delay=1.2), FakeReferee()
svc, url = start(drv, ref, entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
st, body = call(url + "/down", {"robot": "r1"})
check("down of a starting robot without force is still 409 busy", st == 409 and body["error"]["code"] == "busy", (st, body))
st, body = call(url + "/down", {"robot": "r1", "force": True})
check("down with force on a starting robot is accepted (202), not busy", st == 202, (st, body))
check("the start is cancelled: it ends down, not up, the referee not started and the driver taken down",
      wait(lambda: state(url).get("state") == "down", 8) and ("start", "r1") not in ref.calls and drv.calls[-1][0] == "down", (state(url), drv.calls, ref.calls))
check("and a new up after the cancel works", call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})[0] == 202)
wait(lambda: state(url).get("state") == "up", 8)
svc.shutdown()

drv = FakeDriver(delay=1.0)
svc, url = start(drv, FakeReferee(), entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
t0 = time.monotonic()
svc.shutdown()
check("shutdown with a robot still starting takes it down too", svc.slots["r1"].state == "down" and drv.calls[-1][0] == "down", (svc.slots["r1"].state, drv.calls))

drv = FakeDriver()
svc, url = start(drv, FakeReferee(), entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
wait(lambda: state(url).get("state") == "up")
svc.lock_wait_s = 0.5
hold, release = threading.Event(), threading.Event()


def hold_lock():
    with lock.held(command="someone else"):
        hold.set()
        release.wait(20)


holder_thread = threading.Thread(target=hold_lock, daemon=True)
holder_thread.start()
hold.wait(5)
t0 = time.monotonic()
svc.shutdown()
took = time.monotonic() - t0
release.set()
holder_thread.join(5)
check("shutdown's lock wait is bounded, and on timeout it still stops its own processes", took < 5 and drv.calls[-1][0] == "down" and svc.slots["r1"].state == "down", (took, drv.calls))

# the `real` environment: the host service brings nothing up for a real brick; it gives the gate address the installation's connections name, and no navigator
real_inst = installation.parse({"installation": 1, "state": str(tmp / "rstate"),
                                "robots": {"nxt-shooterbot": {"registration": str(Path(__file__).resolve().parents[3] / "robots" / "nxt-shooterbot" / "registration.json"),
                                                              "connections": {"nxt-gate": "192.0.2.5:8001"}},
                                           "ev3-track3r": {"registration": str(Path(__file__).resolve().parents[3] / "robots" / "ev3-track3r" / "registration.json"),
                                                           "connections": {"ev3-gate": "ev3dev.local:8001"}}},
                                "environments": [{"robot": "nxt-shooterbot", "environment": "real", "host": "http://127.0.0.1:8050"},
                                                 {"robot": "ev3-track3r", "environment": "real", "host": "http://127.0.0.1:8050"}]}, tmp / "real-installation.json")
ref_real = FakeReferee()
rsvc = service.Service(real_inst, drivers.default_drivers(), ref_real, "127.0.0.1:0", None, lambda a: False, say=lambda m: None)
threading.Thread(target=rsvc.serve, daemon=True).start()
while rsvc.server is None:
    time.sleep(0.01)
rurl = f"http://127.0.0.1:{rsvc.port}"
check("a real entry: up is accepted and the robot is up with the gate address of the installation's connection, for the NXT and the EV3 (by robot.json's backend)",
      call(rurl + "/up", {"robot": "nxt-shooterbot", "environment": "real"})[0] == 202 and call(rurl + "/up", {"robot": "ev3-track3r", "environment": "real"})[0] == 202
      and wait(lambda: state(rurl, "nxt-shooterbot").get("state") == "up" and state(rurl, "ev3-track3r").get("state") == "up"),
      (state(rurl, "nxt-shooterbot"), state(rurl, "ev3-track3r")))
rows = {e["robot"]: e for e in call(rurl + "/environments")[1]["environments"]}
check("... /environments gives each its gate, and no referee, no truth: a real robot has no navigator of ours started and no simulator truth",
      rows["nxt-shooterbot"]["gate"] == "192.0.2.5:8001" and rows["ev3-track3r"]["gate"] == "ev3dev.local:8001"
      and "referee" not in rows["nxt-shooterbot"] and "truth" not in rows["nxt-shooterbot"] and ref_real.calls == [], rows)
st, body = call(rurl + "/place", {"robot": "nxt-shooterbot", "start": [0, 0, 0]})
check("a real robot is not placed: 422 cannot_place", st == 422 and body["error"]["code"] == "cannot_place", (st, body))
call(rurl + "/down", {"robot": "nxt-shooterbot"})
check("down of a real entry stops nothing and ends down", wait(lambda: state(rurl, "nxt-shooterbot").get("state") == "down"), state(rurl, "nxt-shooterbot"))
# a real entry starts no simulator, so it does not take the simulator lock (OPEN-ITEMS W5): while another job holds it, a real robot comes up and goes down
rhold, rrelease = threading.Event(), threading.Event()


def hold_for_real():
    with lock.held(command="a simulator job"):
        rhold.set()
        rrelease.wait(30)


rholder = threading.Thread(target=hold_for_real, daemon=True)
rholder.start()
rhold.wait(5)
call(rurl + "/up", {"robot": "nxt-shooterbot", "environment": "real"})
check("a real entry comes up while another job holds the simulator lock (it needs none)", wait(lambda: state(rurl, "nxt-shooterbot").get("state") == "up", 5)
      and lock.status()["held"], state(rurl, "nxt-shooterbot"))
call(rurl + "/down", {"robot": "nxt-shooterbot"})
check("... and goes down while it is held", wait(lambda: state(rurl, "nxt-shooterbot").get("state") == "down", 5), state(rurl, "nxt-shooterbot"))
hsvc, hurl = start(FakeDriver(), FakeReferee(), entries=[E1])
call(hurl + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
check("a simulator entry waits for the lock while it is held (and the lock is held by the other job, not by the real one)", not wait(lambda: state(hurl).get("state") == "up", 1.0)
      and state(hurl).get("state") == "starting", state(hurl))
rrelease.set()
rholder.join(5)
check("... and comes up once it is free", wait(lambda: state(hurl).get("state") == "up", 10), state(hurl))
hsvc.shutdown()
rsvc.shutdown()

# the truth port's token (ADR-0022): made per `up`, given to the referee at launch, and never shown by /environments to anyone (OPEN-ITEMS W5)
class TokenDriver(FakeDriver):
    def up(self, job):
        running = super().up(job)
        running.truth_token = "tok-" + job.robot
        return running

    def place(self, job, running, start, scene):
        placed = super().place(job, running, start, scene)
        placed.truth_token = running.truth_token        # the real driver's place keeps the host's token
        return placed


class SeeingReferee(FakeReferee):
    def start(self, job, running):
        self.token = running.truth_token
        return super().start(job, running)


ref = SeeingReferee()
svc, url = start(TokenDriver(), ref, entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
wait(lambda: state(url).get("state") == "up")
row = call(url + "/environments")[1]["environments"][0]
check("the referee is started with the truth token the driver made", ref.token == "tok-r1", getattr(ref, "token", None))
check("with no service token (loopback only), /environments does not give the token to a loopback caller: no caller of the service can read it", "truth_token" not in row
      and "tok-r1" not in json.dumps(call(url + "/environments")[1]) and "tok-r1" not in json.dumps(call(url + "/status")[1]), row)
svc.shutdown()
svc, url = start(TokenDriver(), SeeingReferee(), token="s3cret", entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"}, token="s3cret")
wait(lambda: state(url).get("state") == "up")
anon = call(url + "/environments")[1]["environments"][0]
authed = call(url + "/environments", token="s3cret")[1]["environments"][0]
check("with a service token, /environments does not give the truth token to an authenticated caller either", "truth_token" not in anon and "truth_token" not in authed
      and "tok-r1" not in json.dumps(authed), (anon, authed))
check("... and the authenticated caller's row is the anonymous one's", authed == anon)
svc.shutdown()

# the course's route to the token (ADR-0040 amendment 5): `POST /truth-token`, once per `up`, for an `up` with no referee only
svc, url = start(TokenDriver(), SeeingReferee(), entries=[E1])
check("a robot that is not up has no token to give: 409 not_up", call(url + "/truth-token", {"robot": "r1"})[:1] == (409,) and call(url + "/truth-token", {"robot": "r1"})[1]["error"]["code"] == "not_up")
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": False})
wait(lambda: state(url).get("state") == "up")
st, body = call(url + "/truth-token", {"robot": "r1"})
check("an `up` with referee false: the caller is given the truth token the driver made", st == 200 and body == {"ok": True, "truth_token": "tok-r1"}, (st, body))
st, body = call(url + "/truth-token", {"robot": "r1"})
check("... once: the second ask is 409 claimed, with no token in the answer", st == 409 and body["error"]["code"] == "claimed" and "tok-r1" not in json.dumps(body), (st, body))
check("... and /environments and /status never carry it", "tok-r1" not in json.dumps(call(url + "/environments")[1]) and "tok-r1" not in json.dumps(call(url + "/status")[1]))
call(url + "/place", {"robot": "r1", "start": [0, 2.3, 1.57]})
wait(lambda: state(url).get("state") == "up")
st, body = call(url + "/truth-token", {"robot": "r1"})
check("a `place` keeps the token and the claim: still claimed, nobody else is given it", st == 409 and body["error"]["code"] == "claimed", (st, body))
call(url + "/down", {"robot": "r1"})
wait(lambda: state(url).get("state") == "down")
check("after `down` there is none to give", call(url + "/truth-token", {"robot": "r1"})[1]["error"]["code"] == "not_up")
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": False})
wait(lambda: state(url).get("state") == "up")
check("a new `up` is a new claim", call(url + "/truth-token", {"robot": "r1"})[0] == 200)
check("a body with no robot is 400", call(url + "/truth-token", {})[0] == 400)
svc.shutdown()
svc, url = start(TokenDriver(), SeeingReferee(), entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
wait(lambda: state(url).get("state") == "up")
st, body = call(url + "/truth-token", {"robot": "r1"})
check("an `up` with a referee: the referee holds the token, the service gives it to no one (409 has_referee)", st == 409 and body["error"]["code"] == "has_referee"
      and "tok-r1" not in json.dumps(body), (st, body))
svc.shutdown()
svc, url = start(FakeDriver(), FakeReferee(), entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": False})
wait(lambda: state(url).get("state") == "up")
st, body = call(url + "/truth-token", {"robot": "r1"})
check("a robot whose truth takes no token (the duck's body server, a real robot's) has none: 404 no_token", st == 404 and body["error"]["code"] == "no_token", (st, body))
svc.shutdown()
svc, url = start(TokenDriver(), FakeReferee(), token="s3cret", entries=[E1])
call(url + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco", "referee": False}, token="s3cret")
wait(lambda: state(url).get("state") == "up")
check("with a service token, the ask needs it as `up` does: none, or a wrong one, is 401 and does not spend the claim",
      call(url + "/truth-token", {"robot": "r1"})[0] == 401 and call(url + "/truth-token", {"robot": "r1"}, token="wrong")[0] == 401)
st, body = call(url + "/truth-token", {"robot": "r1"}, token="s3cret")
check("... and with it the token is given", st == 200 and body["truth_token"] == "tok-r1", (st, body))
svc.shutdown()

# the reader of the LEGO truth sends the token: the host's own (the host service), else the environment's (the referee)
import http.server


class NeedsToken(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.headers.get("Authorization") == "Bearer tk"
        body = json.dumps({"wall_ns": 7, "pose": [1.0, 2.0, 0.5]} if ok else {"error": "unauthorized"}).encode()
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


tserver = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NeedsToken)
threading.Thread(target=tserver.serve_forever, daemon=True).start()
th = lambda tok: types.SimpleNamespace(gate="127.0.0.1:1", truth_port=tserver.server_address[1], truth_token=tok)       # noqa: E731
os.environ.pop(mujoco.TOKEN_ENV, None)
try:
    mujoco.read_truth(th(None))
    refused_without = False
except urllib.error.HTTPError as e:
    refused_without = e.code == 401
check("the truth read with no token is refused 401; with the host's token it reads", refused_without and mujoco.read_truth(th("tk")) == (7, (1.0, 2.0, 0.5)))
os.environ[mujoco.TOKEN_ENV] = "tk"
check("the referee has it in its environment: the read with a host that holds none uses it", mujoco.read_truth(th(None)) == (7, (1.0, 2.0, 0.5)))
os.environ.pop(mujoco.TOKEN_ENV, None)
check("a 401 still counts as the port answering (a reset does not mistake it for a free port)", mujoco._truth_answers(th(None)) is True)
tserver.shutdown()


# ---- the command-line clients: `outpost-host up|down|status|environments|place` call the service over HTTP --------------------------------------------------------------------

import contextlib
import io

import outpost_host
from outpost_host import cli
from outpost_host.host import HostError

DUCK_JSON = {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a", "pollen": {"microduck": "/p/microduck", "microduck_rl": "/p/rl"},
             "state": str(tmp / "cstate"), "truth_port": 7801, "cargo_bin": "~/.cargo/bin"}


class HostDriver(FakeDriver):
    def up(self, job):
        super().up(job)
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, DUCK_JSON, None, "handle", truth_token="secret-token")

    def place(self, job, running, start, scene):
        self.calls.append(("place", start, scene))
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, DUCK_JSON, None, "handle2", truth_token="secret-token")


def command(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


cdrv = HostDriver()
csvc, curl = start(cdrv, FakeReferee())
code, out, err = command("environments", "--service", curl)
check("`outpost-host environments` lists each robot and environment, down", code == 0 and "r1" in out and "mujoco" in out and "down" in out, (code, out, err))
code, out, err = command("up", "r1", "mujoco", "--service", curl, "--scene", "/s/scene.json", "--timeout", "20")
check("`outpost-host up` brings the robot up, waits for it, and says so (exit 0)", code == 0 and "r1: up" in out, (code, out, err))
check("... and sent the scene as an absolute path", cdrv.calls[0][4] == "/s/scene.json", cdrv.calls)
code, out, err = command("environments", "--service", curl, "--json")
check("`environments` shows the up robot's addresses and never the truth port's token (ADR-0022)", code == 0 and "127.0.0.1:1111" in out and "secret-token" not in out
      and "truth_token" not in out, (code, out[:300]))
code, out, err = command("status", "--service", curl)
check("`outpost-host status` says per robot its state, and the lock free", code == 0 and "r1" in out and "up" in out and "lock: free" in out, (code, out, err))
host = outpost_host.running("r1", url=curl)
check("outpost_host.running reads the up robot's description from the service: a Host, no host file", host.kind == "pollen-duck-sim" and host.truth_port == 7801, host)
try:
    outpost_host.running("r2", url=curl)
    msg = ""
except HostError as e:
    msg = str(e)
check("... and a robot that is not up is an error that names the command that brings it up", "not_up" in msg and "outpost-host up" in msg, msg)
code, out, err = command("place", "r1", "--service", curl, "--start", "0,2.3,1.57")
check("`outpost-host place` restarts at the start pose and waits (exit 0)", code == 0 and "r1: up" in out and cdrv.calls[-1][:2] == ("place", (0.0, 2.3, 1.57)),
      (code, out, err, cdrv.calls[-1]))
placed = len([c for c in cdrv.calls if c[0] == "place"])
code, out, err = command("place", "r1", "--service", curl, "--start", "1,2")
check("a start that is not x,y,yaw is a usage error (2), nothing sent", code == 2 and "x,y,yaw" in err and len([c for c in cdrv.calls if c[0] == "place"]) == placed, (code, err))
code, out, err = command("up", "r1", "nowhere", "--service", curl)
check("an environment the machine has no entry for: exit 2, the service's code on stderr", code == 2 and "no_such_environment" in err, (code, err))
code, out, err = command("down", "r1", "--service", curl)
check("`outpost-host down` takes it down and waits (exit 0)", code == 0 and "r1: down" in out and cdrv.calls[-1][0] == "down", (code, out, err))
code, out, err = command("up", "r1", "mujoco", "--service", "http://127.0.0.1:1")
check("no service answering: exit 2 and `unreachable`", code == 2 and "unreachable" in err, (code, err))
tcsvc, turl = start(HostDriver(), FakeReferee(), token="tk")
os.environ.pop(service.TOKEN_ENV, None)
code, out, err = command("up", "r1", "mujoco", "--service", turl, "--scene", "apartment", "--no-wait")
check("a service with a token refuses a client with none (the token is $OUTPOST_HOST_TOKEN)", code == 2 and "unauthorized" in err.lower(), (code, err))
os.environ[service.TOKEN_ENV] = "tk"
code, out, err = command("up", "r1", "mujoco", "--service", turl, "--scene", "apartment", "--no-wait")
os.environ.pop(service.TOKEN_ENV, None)
check("... and takes the one in the environment", code == 0 and "up asked" in out, (code, out, err))
wait(lambda: state(turl).get("state") == "up")
for s in (csvc, tcsvc):
    s.shutdown()

# the token the service was started with reaches the programs it starts (the gate, the connector, the referee), by environment and never as an argument,
# and the lock claim does not
from outpost_host import drivers
os.environ[service.TOKEN_ENV] = "the-service-token"
os.environ[lock.HELD] = "/some/lock"
(tmp / "child").mkdir()
dump = tmp / "child" / "env.txt"
proc = drivers.start_daemon(["/bin/sh", "-c", f"echo \"$OUTPOST_HOST_TOKEN|$OUTPOST_SIM_LOCK_HELD\" > {dump}"], tmp / "child", "echo-env")
proc.wait(10)
os.environ.pop(service.TOKEN_ENV, None)
os.environ.pop(lock.HELD, None)
check("a program the service starts is given $OUTPOST_HOST_TOKEN (and not the lock claim)", dump.read_text().strip() == "the-service-token|", dump.read_text())

# the referee's scene for a scene sent by content (OPEN-ITEMS W5): named by a checksum of the canonical JSON, the world file under the entry's folder, in a scenes root
from runfile import scenefile
(tmp / "refstate").mkdir()
sc = {"id": "sent-id", "scene_version": 1, "bounds": [0, 0, 4, 4], "boxes": [{"name": "b", "x0": 1, "y0": 1, "x1": 2, "y1": 2}], "floors": []}
job = service.Job("r1", "mujoco", None, None, tmp / "refstate", sc)
args = drivers.Referee()._scene_args(job)
sid = scenefile.content_id(sc)
check("a scene by content is the referee's `--scene <checksum id> --scene-root <the entry's scenes>`", args == ["--scene", sid, "--scene-root", str(tmp / "refstate" / "scenes")], args)
written = json.loads((tmp / "refstate" / "scenes" / sid / "scene.json").read_text())
check("... and its file is the scene as sent, with that id: the folder is the id's", written == scenefile.with_content_id(sc) and sid != "sent-id", written)
check("a scene file keeps its own id (its folder's)", drivers.Referee()._scene_args(service.Job("r1", "mujoco", None, None, tmp / "refstate", str(REPO_SCENE)))
      == ["--scene", "apartment"], drivers.Referee()._scene_args(service.Job("r1", "mujoco", None, None, tmp / "refstate", str(REPO_SCENE))))
check("a real robot is in no world: its referee runs in the no-layout scene, `unmapped`, which is a scene file of the repository (RFC-0048)",
      drivers.Referee()._scene_args(service.Job("r1", "real", None, None, tmp / "refstate")) == ["--scene", "unmapped"]
      and (REPO_SCENE.parents[1] / "unmapped" / "scene.json").is_file())
try:
    drivers.Referee()._scene_args(service.Job("r1", "mujoco", None, None, tmp / "refstate"))
    said = ""
except RuntimeError as exc:
    said = str(exc)
check("a simulated robot with no scene: the referee is not started, saying every simulated up names one", "names one" in said, said)

# placement progress (OPEN-ITEMS W5): while a driver works, /status says what it is doing, so a caller's wait follows progress, not one bound
class StepDriver(FakeDriver):
    """A driver that reports its steps through `job.report` and waits at each for the test's word."""

    def __init__(self):
        super().__init__()
        self.at = [threading.Event(), threading.Event()]       # set by the driver when it reaches a step
        self.go = [threading.Event(), threading.Event()]       # set by the test to let it on

    def place(self, job, running, start, scene):
        job.report("restarting the simulator", 1, 3)
        self.at[0].set()
        self.go[0].wait(10)
        job.report("restarting the simulator", 2, 3)
        self.at[1].set()
        self.go[1].wait(10)
        job.report("starting the gate")
        return running


sdrv = StepDriver()
ssvc, surl = start(sdrv, FakeReferee())
call(surl + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
wait(lambda: state(surl).get("state") == "up")
check("an entry that is up reports no progress", "progress" not in state(surl), state(surl))
up_row = call(surl + "/environments")[1]["environments"][0]
check("an up row is not `restarting`", up_row["up"] is True and "restarting" not in up_row and up_row["gate"] == "127.0.0.1:1111", up_row)
call(surl + "/place", {"robot": "r1", "start": [0, 2.3, 1.57]})
sdrv.at[0].wait(10)
mid = call(surl + "/environments")[1]["environments"][0]
check("while the simulator is restarted the row keeps the gate, the truth address and the referee, says `restarting`, and is not `up`: a reader (STOP, a truth read) "
      "waits instead of finding none", mid["up"] is False and mid["restarting"] is True and mid["gate"] == "127.0.0.1:1111" and mid["truth"] == "127.0.0.1:2222"
      and mid["referee"] == "127.0.0.1:3333", mid)
first = state(surl).get("progress")
check("placing says what it is doing: the phase, try n of m, and a step counter", first and first["phase"] == "restarting the simulator" and first["try"] == 1 and first["of"] == 3
      and isinstance(first["step"], int), state(surl))
sdrv.go[0].set()
sdrv.at[1].wait(10)
second = state(surl).get("progress")
check("... and the step counter moves with each report, so a waiting caller sees progress", second["try"] == 2 and second["step"] > first["step"], (first, second))
sdrv.go[1].set()
wait(lambda: state(surl).get("state") == "up")
last_seen = state(surl)
check("... and it is gone when the entry is up again", "progress" not in last_seen and last_seen.get("state") == "up", last_seen)
call(surl + "/up", {"scene": WORLD, "robot": "r2", "environment": "mujoco"})
check("`starting` reports progress too (a driver that reports none has none)", "progress" not in state(surl, "r2") or state(surl, "r2")["progress"]["step"] >= 1, state(surl, "r2"))
wait(lambda: state(surl, "r2").get("state") == "up")
ssvc.shutdown()

# a place that fails in the driver (the simulator would not restart): the entry is `failed` with the driver's reason, but what was up is kept (the running record, the
# referee), so a `down` still takes it down properly; another place is refused not_up, and an up is the way back
class PlaceFails(FakeDriver):
    def place(self, job, running, start, scene):
        self.calls.append(("place", start, scene))
        raise RuntimeError("the simulator did not restart")


pdrv, pref = PlaceFails(), FakeReferee()
psvc, purl = start(pdrv, pref, entries=[E1])
call(purl + "/up", {"scene": WORLD, "robot": "r1", "environment": "mujoco"})
wait(lambda: state(purl).get("state") == "up")
st, body = call(purl + "/place", {"robot": "r1", "start": [-0.4, 2.3, 1.57]})
check("a place that fails in the driver is answered 202 placing, as any", st == 202 and body["state"] == "placing", (st, body))
check("... and the entry is `failed`, with the driver's reason and nothing in flight", wait(lambda: state(purl).get("state") == "failed")
      and "RuntimeError: the simulator did not restart" in state(purl).get("reason", "") and "op" not in state(purl), state(purl))
check("... what was up is kept: the referee was not stopped and the running record is there (the addresses still show)",
      ("stop", "r1") not in pref.calls and psvc.slots["r1"].running is not None and psvc.slots["r1"].referee == "127.0.0.1:3333", (pref.calls, psvc.slots["r1"].referee))
check("another place is refused not_up (the entry failed)", call(purl + "/place", {"robot": "r1", "start": [0, 0, 0]})[1]["error"]["code"] == "not_up")
st, body = call(purl + "/down", {"robot": "r1"})
check("a down takes it down with the kept record: the driver is asked to take down what was up", st == 202 and wait(lambda: state(purl).get("state") == "down")
      and any(c[0] == "down" and c[1] is not None for c in pdrv.calls), (st, body, pdrv.calls))
check("... and the referee was stopped by it", ("stop", "r1") in pref.calls, pref.calls)
psvc.shutdown()

# RFC-0048 W2 and W5: the world chosen at bring-up, by id; the start from the scene's `starts`; an entry names neither
from outpost_host.service import scene_by_id, scene_start, start_of
check("a scene named by its id is the repository's scenes/<id>/scene.json", scene_by_id("apartment") == REPO_SCENE, scene_by_id("apartment"))
check("a path and a scene by content are left as they are", scene_by_id("/s/scene.json") == "/s/scene.json" and scene_by_id({"id": "x"}) == {"id": "x"})
try:
    scene_by_id("nowhere")
    said = None
except service.Refused as e:
    said = (e.status, e.code)
check("an id with no scene file is 404 no_such_scene", said == (404, "no_such_scene"), said)
check("the apartment starts the duck at its dock, any other robot in the corridor",
      scene_start(REPO_SCENE, "duck") == (0.0, 0.0, 0.0) and scene_start(REPO_SCENE, "nxt-shooterbot") == (0.0, 2.3, 1.5708))
check("a content scene's single start is every robot's (a challenge course's)", scene_start({"start": [0, 0, 0]}, "r1") == (0.0, 0.0, 0.0))
try:
    scene_start({"starts": {"r1": [0, 0]}}, "r1")
    said = None
except service.Refused as e:
    said = (e.status, e.code)
check("a scene whose start is not a pose is 400 bad_scene", said == (400, "bad_scene"), said)
check("an up starts where its scene says for the robot", start_of("nxt-shooterbot", REPO_SCENE) == (0.0, 2.3, 1.5708) and start_of("duck", REPO_SCENE) == (0.0, 0.0, 0.0))
check("no scene: no start", start_of("r1", None) is None)

wdrv = FakeDriver()
wsvc, wurl = start(wdrv, None, entries=(E2,))
st, body = call(wurl + "/up", {"robot": "r2", "environment": "mujoco", "scene": "apartment", "referee": False})
check("an up with a scene id is taken, and the driver gets the scene's file and the start the scene names", st == 202 and wait(lambda: state(wurl, "r2").get("state") == "up")
      and wdrv.calls[0][4] == REPO_SCENE and wdrv.calls[0][3] == (0.0, 2.3, 1.5708), (st, body, wdrv.calls))
row = next(r for r in call(wurl + "/environments")[1]["environments"] if r["robot"] == "r2")
check("while it is up, its row names the world by id and the start", row.get("world") == "apartment" and row.get("start") == [0.0, 2.3, 1.5708], row)
st, body = call(wurl + "/up", {"robot": "r2", "environment": "mujoco", "scene": "no-such-world"})
check("an up with an unknown world is 404 no_such_scene", st == 404 and body["error"]["code"] == "no_such_scene", (st, body))
wsvc.shutdown()

# the duck: Pollen stands it at its dock, the scene's origin; a scene that starts it elsewhere is refused before the simulator restarts
duck_job = service.Job("duck", "pollen", types.SimpleNamespace(), None, tmp / "duck-w2", {"id": "x", "starts": {"duck": [1.0, 0.0, 0.0]}})
try:
    drivers.Pollen().up(duck_job)
    said = None
except service.Refused as e:
    said = (e.status, e.code, e.message)
check("the duck's driver refuses a scene that starts the duck away from its dock, 400 bad_scene, before anything starts", said is not None and said[:2] == (400, "bad_scene")
      and "dock" in said[2] and not (tmp / "duck-w2").exists(), said)
check("the duck's dock is the job's start (its world's), none without one",
      drivers._dock(service.Job("duck", "pollen", types.SimpleNamespace(), None, tmp, None, (0.0, 0.0, 0.0))) == (0.0, 0.0, 0.0)
      and drivers._dock(service.Job("duck", "pollen", types.SimpleNamespace(), None, tmp)) is None)

print()
print("FAIL: " + ", ".join(failures) if failures else "all passed")
raise SystemExit(1 if failures else 0)
