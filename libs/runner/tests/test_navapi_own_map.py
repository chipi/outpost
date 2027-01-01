"""outpost-runner referee on a map the robot draws itself (RFC-0069 step 4, sections 4, 5 and 7; contract 1.18; outpost_runner/navapi.py, mapperproc.py, scenemode.py, robots.py), through the runner's own call path with a stand-in robot, host and
navigator process, and a stand-in of `outpost-mapping serve` that is a real program on a real Unix socket (nothing of the real mapper or a simulator starts). A profile of no real robot is written into a temp folder: the repository's EV3 camera robot
with a second localisation named, `plugins.localisation_live`.

What it proves, each its own check:
  B  the mapping process: started just before the navigator and stopped just after it; a placement restarts both; it lives on between goals that have no start pose (B); its own connections to the truth are counted and recorded, expected 0 (B1);
     it starts with only the environment names `navigator_env` allows and is given the view socket and the robot's socket, never the truth's address, the scene, or the image socket, and the navigator is given no image socket (B2); on a real robot
     a placement by hand never begins a new map by itself: a goal or a placement that would is refused `new_map_not_asked`, and `runner.place {new_map: true}` is the one way (B3); a process that cannot start refuses the goal with its own last line,
     and the robot is left with a navigator as for a known map (B4)
  C  `map_mode: live` is a robot with an own-map localisation's, and `scene` and none are as before; a robot with none keeps today's answer to `live`; the run records the localisation and the mapper (program, version, command, checksum); a
     change of localisation is a restart, never under a goal; a goal with no map_mode on a robot that names both is exactly what it is on a robot that names one
  takes_views is true for the localisation this run uses, map_fix@ or own_map@
Run: cd libs/runner && uv run --frozen python tests/test_navapi_own_map.py"""

import atexit
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import types
from pathlib import Path

from outpost_runner import mapperproc, navapi, robots, scenemode
from runfile import installation, registry
from runfile.navcontract import CONTRACT

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="navapi-ownmap-"))
atexit.register(shutil.rmtree, tmp, True)
base = json.loads((REPO / "robots" / "ev3-base-oak" / "profile.json").read_text())


def write(name, localisation, live=None, extra=None):
    data = json.loads(json.dumps(base))
    for where in (data, *data.get("variants", {}).values()):          # the camera robot's simulator variant names its localisation itself: both are set
        if "plugins" in where or where is data:
            where.setdefault("plugins", {})["localisation"] = localisation
            where["plugins"].pop("localisation_live", None)      # the camera robot names one too: each robot here names what its test says
            if live:
                where["plugins"]["localisation_live"] = live
    data.update(extra or {})
    path = tmp / f"{name}.json"
    path.write_text(json.dumps(data))
    return path


files = {"both": write("both", "dead_reckoning@1", "own_map@1"), "one": write("one", "dead_reckoning@1"), "fix": write("fix", "map_fix@1"),
         "own": write("own", "own_map@1"), "fix_live": write("fix-live", "map_fix@1", "own_map@1")}
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=files["both"])

STANDIN = tmp / "standin-mapping"
STANDIN.write_text(f'''#!{sys.executable}
import json, os, signal, socket, sys, threading
from pathlib import Path
args = sys.argv[1:]
sock = Path(args[args.index("--socket") + 1])
mode = (sock.parent / "standin-mode").read_text().strip() if (sock.parent / "standin-mode").exists() else ""
(sock.parent / (sock.name + ".seen")).write_text(json.dumps({{"argv": sys.argv, "env": dict(os.environ)}}))
if mode == "fail":
    print("outpost-mapping: the profile lacks sensors.odometry.noise.along_per_m", file=sys.stderr, flush=True)
    sys.exit(2)
held = socket.create_connection(("127.0.0.1", int(mode[6:]))) if mode.startswith("truth:") else None
srv = socket.socket(socket.AF_UNIX)
srv.bind(str(sock))
srv.listen(4)
signal.signal(signal.SIGTERM, lambda *_: os._exit(0))


def serve(c):
    for line in c.makefile():
        req = json.loads(line)
        c.sendall((json.dumps({{"jsonrpc": "2.0", "id": req["id"], "result": {{"name": "outpost-mapping", "version": "9.9.9", "contract": 1, "methods": ["map.status", "map.grid"]}}}}) + "\\n").encode())


while True:
    c, _ = srv.accept()
    threading.Thread(target=serve, args=(c,), daemon=True).start()
''')
STANDIN.chmod(STANDIN.stat().st_mode | stat.S_IXUSR)
FAKE_MAPPER = tmp / "standin-maploc"
FAKE_MAPPER.write_bytes(b"a mapper")
check("the mapping program and the mapper are looked for in the checkout's own apps/mapping and libs/slam (the first drive in the simulator was refused: they were looked for inside this package)",
      mapperproc.PROGRAM == REPO / "apps" / "mapping" / ".venv" / "bin" / "outpost-mapping" and mapperproc.MAPPER == REPO / "libs" / "slam" / "maploc" / "target" / "release" / "maploc", (mapperproc.PROGRAM, mapperproc.MAPPER))
mapperproc.PROGRAM, mapperproc.MAPPER, mapperproc.READY_S = STANDIN, FAKE_MAPPER, 15.0

order = []
made = {"popen": [], "api": [], "copy": [], "finish": []}
STATE = ["idle"]
SENSES = [{"drops": True}]            # a robot that senses drops: a goal on no map is not the free box's refusal, which is not what this test is about


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        self.cmd = cmd
        made["popen"].append(self)

    def poll(self):
        return None

    def terminate(self):
        order.append("navigator-stop")

    def wait(self, t=None):
        pass


class Sampler:
    def __init__(self, host, on_sample):
        self.samples, self.error = 1, None

    def start(self):
        pass

    def timing(self):
        return {}

    def stop(self):
        pass

    clock = lambda self: None                # noqa: E731
    rtf_low = lambda self, below=0.95: None  # noqa: E731


class Guard:
    checked = ["contact"]

    def __init__(self, guardrails, profile=None, scene=None):
        pass

    def check(self, pose, z):
        return None


class Camera:
    def __init__(self, host, sock):
        self.path = Path(sock)

    def start(self):
        return self

    def stop(self):
        pass


def copy(src, dst, key, truth, run=None):
    c = types.SimpleNamespace(truth=truth, run=run, pump=lambda: None, stats=lambda: {})
    c.finish = lambda *a, **kw: made["finish"].append(kw)
    c.truth_ended = lambda *a: None
    made["copy"].append(c)
    return c


def api(self, method, params=None):
    made["api"].append((method, params))
    if method == "hello":
        return {"name": "rover", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False, "senses": SENSES[0]}
    if method == "goal.status":
        return {"state": STATE[0]}
    if method == "goal.start":
        return {"run_key": f"rover/apartment/g{self.goals}", "profile": None}
    return {}


reals = {n: getattr(navapi, n) for n in ("CameraServer", "Sampler", "TruthGuard", "TruthCopy")}
real_module, real_stop = registry.module, mapperproc.Mapper.stop
real_get, real_popen, real_api, real_connect, real_start = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect, navapi.GoalWatch.start)


def popen(cmd, *a, **kw):
    if cmd[0] == "git":
        return real_popen(cmd, *a, **kw)
    if cmd[0] == str(STANDIN):
        proc = real_popen(cmd, *a, **kw)
        order.append("mapper-start")
        made.setdefault("mappers", []).append(proc)
        return proc
    order.append("navigator-start")
    return Proc(cmd, **kw)


def mapper_stop(self):
    if self.alive():
        order.append("mapper-stop")
    real_stop(self)


robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = popen
mapperproc.Mapper.stop = mapper_stop
navapi.CameraServer, navapi.Sampler, navapi.TruthGuard, navapi.TruthCopy = Camera, Sampler, Guard, copy
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.NavRunner._stood = lambda self, clock=None: (0, (0.0, 2.3, 1.5708), 0.0, None, 0.0)      # the referee's one read of the truth (its port here accepts and never answers)
navapi.GoalWatch.start = lambda self: self
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()

truth_listener = socket.socket()
truth_listener.bind(("127.0.0.1", 0))
truth_listener.listen(8)
TRUTH_PORT = truth_listener.getsockname()[1]
IMAGE = tmp / "image.sock"


def host(truth=True):
    socks = {"depth": tmp / "d.sock", "map": tmp / "m.sock", "gate": tmp / "g.sock", "view": tmp / "view.sock", "image": IMAGE}
    return types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=TRUTH_PORT if truth else None, microduck_rl=None, sockets=socks)


def runner(profile, name, truth=True):
    fake.PROFILE = files[profile]
    robots._resolved.clear()
    for k in made:
        made[k].clear()
    order.clear()
    STATE[0] = "idle"
    return navapi.NavRunner(host(truth), tmp / "data", tmp / name)


def started():
    return [p for m, p in made["api"] if m == "goal.start"]


def navigators():
    return [p for p in made["popen"]]


def option(cmd, flag):
    return cmd[cmd.index(flag) + 1] if flag in cmd else None


def shape(cmd):
    """A navigator's command with the values that are paths of one runner's own (its socket, its folder, its profile) left out."""
    return [("-" if cmd[i - 1] in ("--bind", "--out", "--data", "--profile") else v) for i, v in enumerate(cmd)]


def seen(r):
    return json.loads(Path(str(r.map_sock) + ".seen").read_text())


POINT = {"kind": "point", "params": {"x": 1.0, "y": 2.3}, "start_pose": {"x": 0.0, "y": 2.3, "yaw": 1.5708}, "conditions": {"guardrails": []}}
EXPLORE = {"kind": "explore", "params": {}, "conditions": {"guardrails": []}}
LIVE = {**EXPLORE, "map_mode": "live"}

try:
    # ---- takes_views: the localisation this run uses --------------------------------------------------------------------------------
    got = {}
    for key in files:
        fake.PROFILE = files[key]
        robots._resolved.clear()
        got[key] = (robots.takes_views("sim", "rover"), robots.takes_views("sim", "rover", live=True), robots.live_localisation("sim", "rover"))
    check("takes_views is true for map_fix@ and for own_map@, for the localisation the run uses (known map, or live)",
          got == {"both": (False, True, "own_map@1"), "one": (False, False, None), "fix": (True, True, None), "own": (True, True, "own_map@1"), "fix_live": (True, True, "own_map@1")}, got)

    # ---- C: a robot with no own-map localisation keeps today's answers ------------------------------------------------------------------
    r = runner("one", "plain")
    calls = len(made["api"])
    reply = r.call("goal.start", LIVE)
    today = scenemode.refusal({"map_mode": "live", "kind": "explore"}, True)
    check("a robot with no own-map localisation asked for `live` is refused as before 1.18: the same code and the same words, the navigator never asked",
          reply == {"error": today} and today["code"] == "bad_map_mode" and today["message"].startswith("map_mode is scene here, not 'live'") and len(made["api"]) == calls, reply)
    check("... and no mapping process was ever started for it", not made.get("mappers") and "mapper-start" not in order)
    plain_cmd = r._command()
    reply = r.call("goal.start", POINT)
    plain_calls, plain_sent = [m for m, _ in made["api"]], started()[-1]
    r.close()

    # ---- C: a goal with no map_mode is the same for a robot that names both localisations -------------------------------------------------
    r2 = runner("both", "both-known")
    check("a robot that names both localisations starts its navigator as the one that names one: the same command, but for the paths of its own files",
          shape(r2._command()) == shape(plain_cmd) and r2.live is False and r2.mapper is None, (r2._command(), plain_cmd))
    reply = r2.call("goal.start", POINT)
    check("a goal with no map_mode on it: sent to the navigator as it came, the same calls in the same order, no `map` in the answer, no mapping process",
          started()[-1] == plain_sent == POINT and [m for m, _ in made["api"]] == plain_calls and "map" not in reply and not made.get("mappers"), (made["api"], reply))
    check("... its run record has no `map` and its runner.json no mapping count", "map" not in made["copy"][-1].run and r2.goal.map_record is None and "mapping_connections" not in r2.goal.summary())
    check("... and the navigator was started once, with no --map of the mapping process, and the host's view socket only when the known-map localisation reads it",
          len(navigators()) == 1 and option(navigators()[0].cmd, "--map") is None and option(navigators()[0].cmd, "--view") is None, navigators()[0].cmd)
    r2.close()

    # ---- B: a live goal ------------------------------------------------------------------------------------------------------------------
    r = runner("both", "live")
    calls = len(made["api"])
    reply = r.call("goal.start", LIVE)
    nav_cmds = [p.cmd for p in navigators()]
    check("a `live` goal is taken: a run key, and the navigator was restarted for it (hello, then goal.start)", "run_key" in reply and len(nav_cmds) == 2, reply)
    check("the mapping process was started just before the navigator that reads it: the order of starts is the first navigator, then the mapper, then the navigator again",
          order == ["navigator-start", "navigator-stop", "mapper-start", "navigator-start"], order)
    live_cmd = nav_cmds[-1]
    check("the navigator is handed the mapping process's socket as --map and the view socket as --view, and no image socket, no camera",
          option(live_cmd, "--map") == str(r.map_sock) and option(live_cmd, "--view") == str(tmp / "view.sock") and str(IMAGE) not in live_cmd and "--camera" not in live_cmd, live_cmd)
    sent = started()[-1]
    check("the navigator is never told `map_mode`, and no `map` is given it: it draws its own", "map_mode" not in sent and "map" not in sent, sent)
    rec = r.goal.map_record
    check("where the simulated robot stood when its map began is in the record, for who lays the map on the home; the navigator is not told", rec.get("start") == [0.0, 2.3, 1.5708] and "start" not in json.dumps(sent), (rec, sent))
    check("the run records the localisation and the mapper: mode live, own_map@1, the program, its version from its hello, the mapper's command and checksum",
          rec["mode"] == "live" and rec["localisation"] == "own_map@1" and rec["mapper"]["program"] == str(STANDIN) and rec["mapper"]["version"] == "9.9.9"
          and rec["mapper"]["mapper"]["command"] == str(FAKE_MAPPER) and rec["mapper"]["mapper"]["sha256"].startswith("sha256:"), rec)
    check("... in the official run, in the answer and in runner.json", made["copy"][-1].run.get("map") == rec and reply.get("map") == rec and r.goal.summary().get("map") == rec)
    checked = seen(r)
    check("B2: the mapping process is given the robot's socket, the view socket and the profile",
          option(checked["argv"], "--robot-socket") == str(r.robot_socket) and option(checked["argv"], "--view-socket") == str(tmp / "view.sock") and option(checked["argv"], "--profile"), checked["argv"])
    allowed = set(navapi.navigator_env())
    blob = json.dumps(checked)
    check("B2: it starts with only the environment names navigator_env allows", set(checked["env"]) <= allowed | {"LC_CTYPE"}, sorted(set(checked["env"]) - allowed))
    check("B2: it is never given the truth's address or port, the scene file, or the image socket (not in its arguments, nor in a value of its environment)",
          str(TRUTH_PORT) not in blob and str(r.scene.path) not in blob and str(IMAGE) not in blob and "--camera" not in checked["argv"] and "--truth" not in blob, blob[:200])

    # B1: the count is the mapping process's own connections to the truth
    r.goal._count_route()
    check("B1: the referee counts the mapping process's connections to the truth, and the run records the count: 0 for a process that holds none",
          r.goal.mapping_route == {"checks": 1, "max": 0} and r.goal.summary()["mapping_connections"] == {"checks": 1, "max": 0}, r.goal.mapping_route)
    r.goal.finish()
    check("B1: the official run's `map` says it again at the run's end, with the count", made["finish"][-1].get("amend_run", {}).get("map", {}).get("mapping_connections") == {"checks": 1, "max": 0}, made["finish"])

    # a start pose is the simulator's: a robot that does not know the home is never told where in it it stands
    r.goal = None
    reply = r.call("goal.start", {**LIVE, "start_pose": POINT["start_pose"]})
    check("a `live` goal with a start pose is taken, and the navigator is given no start pose (it refused one: the first drive in the simulator)", "run_key" in reply and "start_pose" not in started()[-1], (reply, started()[-1]))

    # between goals: no start pose, the process lives on
    pid = r.mapper.pid
    r.goal = None
    reply = r.call("goal.start", LIVE)
    check("B: a second live goal with no start pose goes on with the same mapping process and the same navigator", "run_key" in reply and r.mapper.pid == pid and len(navigators()) == 2, (r.mapper.pid, pid))

    # a placement restarts both
    r.placement = None
    r.host_service = types.SimpleNamespace(place=lambda *a: None, follow=lambda *a: None, wait=lambda *a, **kw: {"state": "up"}, environments=lambda: [])
    r._read_truth = lambda: [0.0, 0.0, 0.0]
    del order[:]
    r._place({"x": 1.0, "y": 1.0, "yaw": 0.0}, None, None)
    check("B: a placement restarts both: the old mapping process and navigator are stopped, new ones started, the mapper before its navigator, and the map begins again",
          r.placement["state"] == "placed" and r.mapper.pid != pid and order == ["navigator-stop", "mapper-stop", "mapper-start", "navigator-start"], (r.placement, order))
    check("... the new navigator is handed the new process's socket", option(navigators()[-1].cmd, "--map") == str(r.map_sock) and r.live is True)

    # ending: the mapper is stopped just after the navigator
    del order[:]
    r.goal = None
    r.close()
    check("B: stopping the referee stops the navigator, then the mapping process, and the process's socket is gone", order == ["navigator-stop", "mapper-stop"] and not r.map_sock.exists(), order)

    # B1: a mapping process that holds a connection to the truth is counted
    r = runner("both", "truth-held")
    (r.map_sock.parent / "standin-mode").write_text(f"truth:{TRUTH_PORT}")
    r.call("goal.start", LIVE)
    r.goal._count_route()
    check("B1: a mapping process that holds a connection to the truth is counted, and the run's count says so (the count is the real one, read from /proc)",
          r.goal.mapping_route["max"] == 1 and r.goal.summary()["mapping_connections"]["max"] == 1, r.goal.mapping_route)
    r.goal.finish()
    check("... in the official run too", made["finish"][-1]["amend_run"]["map"]["mapping_connections"]["max"] == 1, made["finish"][-1])
    r.close()

    # ---- C: the localisation is chosen at the navigator's start: a change is a restart, never under a goal ------------------------------------
    r = runner("both", "switch")
    r.call("goal.start", LIVE)
    live_pid = r.mapper.pid
    STATE[0] = "running"
    calls, starts = len(made["api"]), len(navigators())
    reply = r.call("goal.start", {**POINT, "map_mode": "scene"})
    check("C: a goal on a known map while a goal runs on the robot's own: refused goal_running, nothing restarted, the mapping process still there",
          reply.get("error", {}).get("code") == "goal_running" and len(navigators()) == starts and r.mapper is not None and r.mapper.pid == live_pid and r.live, reply)
    STATE[0] = "reached"
    r.goal = None
    reply = r.call("goal.start", {**POINT, "map_mode": "scene"})
    check("C: once it has ended, a goal on the scene's map restarts the navigator on the known-map localisation and ends the mapping process just after the old navigator",
          "run_key" in reply and not r.live and r.mapper is None and "--map" not in navigators()[-1].cmd
          and order[-3:] == ["navigator-stop", "mapper-stop", "navigator-start"], order)
    check("... the goal on the known map was handed its map as for any scene goal", started()[-1]["map"]["source"] == "scene" and "map_mode" not in started()[-1], started()[-1])
    r.close()

    # ---- B4: a mapping process that cannot start -----------------------------------------------------------------------------------------
    r = runner("both", "refused")
    (r.map_sock.parent / "standin-mode").write_text("fail")
    goals_before = len(started())
    reply = r.call("goal.start", LIVE)
    check("B4: a mapping process that cannot start refuses the goal with its own last line as the reason, and the navigator is never given the goal",
          reply == {"error": {"code": "mapper_refused", "message": "outpost-mapping: the profile lacks sensors.odometry.noise.along_per_m"}} and len(started()) == goals_before, reply)
    check("B4: the robot is left with a navigator as for a known map, and no mapping process", not r.live and r.mapper is None and "--map" not in navigators()[-1].cmd, navigators()[-1].cmd)
    reply = r.call("goal.start", POINT)
    check("B4: a goal with no map_mode still runs there", "run_key" in reply, reply)
    (r.map_sock.parent / "standin-mode").unlink()
    reply = r.call("goal.start", LIVE)
    check("B4: and a later live goal starts the mapping process again, once it can", "run_key" in reply and r.live and r.mapper.alive(), reply)
    r.close()

    # ---- B3: a real robot is placed by hand, and a new map is never a side effect -------------------------------------------------------------
    r = runner("both", "real", truth=False)
    first = r.call("goal.start", {**LIVE, "start_pose": POINT["start_pose"]})
    check("B3: on a real robot the first live goal begins the map: that is the act", "run_key" in first and r.live and r.mapper.alive(), first)
    pid = r.mapper.pid
    starts, goals = len(navigators()), len(started())
    for what, spec in (("a second live goal that names a start pose", {**LIVE, "start_pose": POINT["start_pose"]}), ("a goal that names no map_mode, which would end the map", POINT)):
        r.goal = None
        reply = r.call("goal.start", spec)
        check(f"B3: {what}: refused new_map_not_asked, by name, and nothing is restarted or sent",
              reply.get("error", {}).get("code") == "new_map_not_asked" and len(navigators()) == starts and len(started()) == goals and r.mapper.pid == pid, reply)
    r.goal = None
    reply = r.call("runner.place", {"start_pose": {"x": 1.0, "y": 1.0, "yaw": 0.0}})
    check("B3: a placement by hand with a start pose while a map is being drawn is refused new_map_not_asked, and keeps the map", reply.get("error", {}).get("code") == "new_map_not_asked"
          and r.mapper.pid == pid and len(navigators()) == starts and r.placement is None, reply)
    reply = r.call("goal.start", LIVE)
    check("B3: a live goal with no start pose goes on with the same map, the same process", "run_key" in reply and r.mapper.pid == pid and len(navigators()) == starts, reply)
    r.goal = None
    reply = r.call("runner.place", {"start_pose": {"x": 1.0, "y": 1.0, "yaw": 0.0}, "new_map": True})
    check("B3: `runner.place {new_map: true}` is the one way: by_hand, and both the navigator and the mapping process were restarted",
          reply.get("state") == "by_hand" and reply.get("new_map") is True and r.mapper.pid != pid and len(navigators()) == starts + 1 and r.live, reply)
    r.close()
    r = runner("both", "real-nomap", truth=False)
    reply = r.call("runner.place", {"start_pose": {"x": 1.0, "y": 1.0, "yaw": 0.0}, "new_map": True})
    check("B3: new_map when no map is being drawn is refused bad_place: there is nothing to begin again", reply.get("error", {}).get("code") == "bad_place", reply)
    reply = r.call("runner.place", {"start_pose": {"x": 1.0, "y": 1.0, "yaw": 0.0}})
    check("B3: and a placement by hand with no map drawn is as it was: by_hand, nothing restarted", reply.get("state") == "by_hand" and len(navigators()) == 1, reply)
    r.close()
    r = runner("both", "sim-new-map")
    r.call("goal.start", LIVE)
    reply = r.call("runner.place", {"start_pose": {"x": 1.0, "y": 1.0, "yaw": 0.0}, "new_map": "yes"})
    check("B3: new_map is true or false: anything else is refused bad_place", reply.get("error", {}).get("code") == "bad_place", reply)
    r.close()

    # ---- a mapping process that has died: a placement starts a fresh one and the next live goal runs ------------------------------------------
    r = runner("both", "died")
    r.call("goal.start", LIVE)
    old_proc = r.mapper.proc
    old_proc.terminate()
    old_proc.wait(10)
    r.goal = None
    reply = r.call("goal.start", LIVE)
    check("a mapping process that died between goals refuses the next live goal, with its last line or the plain fact, and runs nothing",
          reply.get("error", {}).get("code") == "mapper_refused" and len(started()) == 1, reply)
    r.host_service = types.SimpleNamespace(place=lambda *a: None, follow=lambda *a: None, wait=lambda *a, **kw: {"state": "up"}, environments=lambda: [])
    r._read_truth = lambda: [0.0, 0.0, 0.0]
    r._place({"x": 1.0, "y": 1.0, "yaw": 0.0}, None, None)
    check("a simulated robot's placement then starts a fresh mapping process, beside a fresh navigator", r.placement["state"] == "placed" and r.mapper.alive() and r.mapper.proc is not old_proc, r.placement)
    reply = r.call("goal.start", LIVE)
    check("and the next live goal runs, on the fresh process", "run_key" in reply and len(started()) == 2 and r.mapper.alive(), reply)
    r.close()

    # ---- a navigator that does not start with the mapping process up: the process is not left behind --------------------------------------------
    r = runner("both", "nav-fails")
    real_connect_now = navapi.NavRunner._connect

    def failing(self):
        raise RuntimeError("the navigator API did not answer")

    r.goal = None
    navapi.NavRunner._connect = failing
    try:
        try:
            r.call("goal.start", LIVE)
            raised = None
        except RuntimeError as exc:
            raised = str(exc)
    finally:
        navapi.NavRunner._connect = real_connect_now
    gone = made["mappers"][-1]
    check("a navigator that does not start with live set stops the mapping process: it is gone, the runner keeps none, and the error comes through",
          raised == "the navigator API did not answer" and gone.poll() is not None and r.mapper is None and r.live is False, (raised, gone.poll(), r.mapper))
    r.close()

    # ---- a robot whose own localisation is own_map@1: its goals with a known map are for it too, and it is never asked to restart ----------------
    r = runner("own", "own-only")
    check("a robot whose plugins.localisation is own_map@1 asked `live` starts no restart: it draws its own map in both modes, and its navigator is handed the view socket",
          option(navigators()[0].cmd, "--view") == str(tmp / "view.sock") and r.live is False, navigators()[0].cmd)
    r.close()
finally:
    mapperproc.Mapper.stop = real_stop
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module = real_start, real_module
    for n, v in reals.items():
        setattr(navapi, n, v)
    for p in made.get("mappers", []):
        if p.poll() is None:
            p.terminate()
            p.wait(10)
    truth_listener.close()
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

print()
print("NAVAPI OWN MAP", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
