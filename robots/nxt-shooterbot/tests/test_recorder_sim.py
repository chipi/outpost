"""A recording made in the simulator (--sim --world) is a run of that scene with the simulator's truth beside the belief (D6,
ADR-0013): the run's scene is the world's, it records which scene file it was in (id, checksum, sha256), every pose tick holds the
truth read with it, the map <- world epoch puts the odometry on the start pose, and the sim's turn slip shows as the difference
between the two. It never opens a real brick: nxt-web runs with --sim on a free port, data in a scratch folder.
Run: make test-gate (or python robots/nxt-shooterbot/tests/test_recorder_sim.py)."""

import atexit
import hashlib
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from runfile import keys, mcapio, scenefile
from runfile.adapters import nxt as nxt_run
from runfile.profile import load_profile
from runfile.se2 import compose
from outpost_brick import config as cfgmod
from outpost_brick.config import Config

REPO = Path(__file__).resolve().parents[3]
NXT_DIR = Path(__file__).resolve().parents[1]
GATE = os.environ.get("OUTPOST_GATE", str(NXT_DIR / ".venv" / "bin" / "outpost-gate"))
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail else ""))
    if not cond:
        failures.append(name)


def call(base, path, body=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rows_written(base):
    rec = call(base, "/api/status")[1].get("recording")
    return rec["rows"] if rec else 0


def drive_for(base, session, seconds, left, right):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        call(base, "/api/drive", {"left": left, "right": right, "session": session})
        time.sleep(0.2)


tmp = Path(tempfile.mkdtemp(prefix="nxt-sim-rec-"))
atexit.register(shutil.rmtree, tmp, True)
mv, port = tmp / "mv", free_port()
cfgmod.save(Config(sample_hz=10.0), tmp / "config.json")        # no wheel geometry in the config: it is the profile's
env = dict(os.environ, OUTPOST_GATE_DATA=str(tmp), OBSERVATORY_DATA=str(mv))
proc = subprocess.Popen([GATE, "--robot", "nxt-shooterbot", "--env", "mujoco", "--world", str(APARTMENT), "--start", "0", "2", "90", "--page", f"127.0.0.1:{port}", "--bind", "127.0.0.1:0", "--config", str(tmp / "config.json"),
                         "--profile", str(NXT_DIR / "profile.json")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
try:
    proc.stdout.readline()
    base = f"http://127.0.0.1:{port}"
    code, r = call(base, "/api/record/start", {})
    name = r["recording"][:-4]
    key = f"nxt/apartment/{name}"
    check("record start says it started the recording, and the status names a run of the apartment",
          code == 200 and r["already"] is False and call(base, "/api/status")[1]["recording"]["miniview"] == {"key": key, "error": None}, r)
    again = call(base, "/api/record/start", {})[1]
    check("a second start says it was already recording (Mission Control then does not own it)", again["already"] is True and again["recording"] == r["recording"], again)
    session = call(base, "/api/lock", {"action": "acquire", "client": "sim-rec"})[1]["session"]
    drive_for(base, session, 1.2, 60, 60)
    drive_for(base, session, 1.6, -50, 50)                       # a spin to the left
    # the sampler's rate is the host's to give (a stalled disk stops it for seconds): wait for the 16 rows the tick check needs, driving on
    # (the 0.6 s deadman) rather than assume 2.8 s of drive made them
    end = time.monotonic() + 30
    while rows_written(base) < 16 and time.monotonic() < end:
        drive_for(base, session, 0.2, -50, 50)
    call(base, "/api/record/stop", {})
    run_dir = keys.run_dir(mv, key)
    records = mcapio.read(run_dir, keep_raw=True)
    run = records[0][2]
    check("the run is of the apartment, in the scene's folder, and finished", run["scene"] == "apartment" and run_dir.parts[-3:-1] == ("nxt", "apartment")
          and sorted(p.name for p in run_dir.iterdir()) == ["run.mcap"], run["scene"])
    raw = APARTMENT.read_bytes()
    js = run.get("evaluator_scene") or {}
    check("it records which scene file it was in: the id, the file's sha256 (D2's), and runfile's checksum and path",
          js.get("id") == "apartment" and js.get("sha256") == hashlib.sha256(raw).hexdigest() and js.get("checksum") == scenefile.describe(APARTMENT)["checksum"]
          and js.get("path") == str(APARTMENT.resolve()), js)
    check("the run says which engine made it (MuJoCo, nxt-web's default)", run.get("simulator") == {"engine": "mujoco"}, run.get("simulator"))
    odo = load_profile(NXT_DIR / "profile.json", "sim").localisation.odometry
    check("the run has a belief from the profile's wheel geometry (the sim variant's), and says so",
          run["odometry"]["source"] == "profile sim" and not run.get("no_pose")
          and (run["odometry"]["sprocket_diameter_m"], run["odometry"]["track_width_m"]) == (odo.sprocket_diameter_m, odo.track_width_m), run.get("odometry"))
    ticks = [(t, p) for t, k, p in records if k == "tick"]
    epochs = [(t, p) for t, k, p in records if k == "epoch"]
    check("ticks, one epoch, and it comes before the first tick", len(ticks) > 15 and len(epochs) == 1 and epochs[0][0] <= ticks[0][0], (len(ticks), len(epochs)))
    paired = [p for _, p in ticks if p.get("truth") is not None]
    check("every tick holds the truth read with it, and its wall time in the raw", len(paired) == len(ticks) and all(isinstance((p.get("raw") or {}).get("wall_ns"), int) for _, p in ticks))
    m2w = tuple(epochs[0][1]["map_to_world"])
    first, last = ticks[0][1], ticks[-1][1]
    check("the epoch puts the first belief (the origin) on the first truth, which is by then a little past the start pose (0, 2, 90 deg): driving began before the first sample",
          all(abs(a - b) < 1e-3 for a, b in zip(compose(m2w, tuple(first["belief"])), first["truth"])) and abs(first["truth"][0]) < 0.02
          and 1.99 < first["truth"][1] < 2.1 and abs(first["truth"][2] - math.pi / 2) < 0.02, (m2w, first["belief"], first["truth"]))
    check("the robot drove north along the corridor: the truth went up in y while the belief went along its own x",
          last["truth"][1] > first["truth"][1] + 0.15 and last["belief"][0] > 0.15, (first["truth"], last["truth"], last["belief"]))
    seen = compose(m2w, tuple(last["belief"]))
    spin = abs(math.remainder(seen[2] - last["truth"][2], math.tau))
    check("the belief rides on the model's own measured geometry: put in the world, its heading is the truth's to 0.1 rad",
          spin < 0.1, (seen, last["truth"]))
    check("the CSV is still there", (tmp / "runs" / f"{name}.csv").exists())
    listed = call(base, "/api/runs")[1]["runs"][0]
    check("the run list links the finished run's mcap, in its scene", listed["mcap"] == f"{name}.mcap", listed)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(tmp, ignore_errors=True)

# A record start that lands between a sample's truth read and its write: that sample was written without its truth, so its tick
# came before the epoch (seen under load, 2026-11-24). In process, with the start made at exactly that moment.
from outpost_brick.robot import SimRobot
from outpost_brick.web import Controller
from outpost_mujoco.mj_world import MjWorld

tmp2 = Path(tempfile.mkdtemp(prefix="nxt-rec-race-", dir=os.environ.get("TMPDIR")))
try:
    cfg = Config.from_dict({})
    world = MjWorld.from_scene(APARTMENT, None, (0.0, 2.0, math.pi / 2))
    ctl = Controller(cfg, fake=True, config_path=tmp2 / "config.json", miniview_data=tmp2 / "mv", world=world,
                     odometry=nxt_run.profile_odometry(NXT_DIR / "profile.json", "sim"), odometry_source="profile sim")
    ctl.recorder.runs_dir = tmp2 / "runs"
    ctl.robot = SimRobot(cfg, world=world)
    class StartFirst:
        """The recorder's lock, but the first sample to wait for it finds a record start has taken it just before."""
        def __init__(self):
            self.real, self.armed = threading.Lock(), True

        def __enter__(self):
            if self.armed:
                self.armed = False
                ctl.recorder.start()
            self.real.acquire()

        def __exit__(self, *exc):
            self.real.release()
    ctl.recorder._lock = StartFirst()
    for _ in range(4):
        ctl.recorder.sample_once()
    key = ctl.recorder.recording["run"]
    ctl.recorder.stop()
    records = mcapio.read(keys.run_dir(tmp2 / "mv", key), keep_raw=True)
    ticks = [(t, p) for t, k, p in records if k == "tick"]
    epochs = [t for t, k, p in records if k == "epoch"]
    check("a recording started between a sample's truth read and its write: every tick has a truth and the epoch is first",
          bool(ticks and epochs) and epochs[0] <= ticks[0][0] and all(p.get("truth") is not None for _, p in ticks),
          (len(ticks), epochs[:1], ticks[:1]))
finally:
    shutil.rmtree(tmp2, ignore_errors=True)

print("test_recorder_sim", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
