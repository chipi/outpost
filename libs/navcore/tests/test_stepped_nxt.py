"""One trace (RFC-0062 step 2): the NXT's gate program with MuJoCo, outpost-connect and the navigator server, each its own process, on the gate's stepped clock. The same goal
is run again and again, once with each program stopped by the machine (SIGSTOP) for STOPPED_S, and every tick row and every true pose must be the same to the last digit.
It needs the NXT's meshes, its venv and the connector's (make sync-gate sync-libs); no lock: free ports of its own, no time that anything else could disturb.
Run: cd libs/navcore && uv run --frozen python tests/test_stepped_nxt.py"""

import json
import math
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from runfile import gridfile, jsonrpc, scenefile, scenemap, steppedclock

from support import REPO, ROBOTS, check, finish, profile, ticks_rows

GATE = REPO / "robots" / "nxt-shooterbot" / ".venv" / "bin" / "outpost-gate"
CONNECT = REPO / "libs" / "legoconnect" / ".venv" / "bin" / "outpost-connect"
START, GOAL, STOPPED_S = (0.0, 2.3, math.pi / 2), (1.0, 2.3), 3.0
OVER = ("cancelled", "reached", "failed", "stalled", "stopped_by_guardrail", "timeout")
prof = profile("nxt")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(cond, what: str, seconds: float = 60.0):
    end, last = time.monotonic() + seconds, None
    while time.monotonic() < end:
        try:
            if v := cond():
                return v
        except (OSError, RuntimeError) as exc:
            last = exc
        time.sleep(0.05)
    raise RuntimeError(f"{what}: not in {seconds:g} s: {type(last).__name__}: {last}")


def run(stopped: str | None = None) -> dict:
    """The goal once, from programs just started: its end, tick rows and true poses, the simulated and the real seconds it took."""
    tmp = Path(tempfile.mkdtemp(prefix="st-"))
    (tmp / "config.json").write_text(json.dumps({"sample_hz": 20.0}))
    gate, truth, sock = free_port(), free_port(), {k: tmp / f"{k}.sock" for k in ("clock", "robot", "depth", "nav")}
    env, procs = dict(os.environ, OUTPOST_GATE_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs")), {}

    def start(name: str, cmd: list) -> None:
        procs[name] = subprocess.Popen([str(c) for c in cmd], stdout=open(tmp / f"{name}.log", "w"), stderr=subprocess.STDOUT, env=env)

    try:
        start("gate", [GATE, "--robot", "nxt-shooterbot", "--env", "mujoco", "--world", REPO / "scenes" / "apartment" / "scene.json", "--start", START[0], START[1], 90, "--bind", f"127.0.0.1:{gate}",
                       "--truth-port", truth, "--config", tmp / "config.json", "--profile", ROBOTS["nxt"], "--clock", sock["clock"]])
        until(lambda: socket.create_connection(("127.0.0.1", gate), 1).close() is None, "the gate")
        start("connector", [CONNECT, "--robot", "nxt-shooterbot", "--gate", f"127.0.0.1:{gate}", "--bind", sock["robot"], "--depth-socket", sock["depth"], "--profile", ROBOTS["nxt"], "--clock", sock["clock"]])
        until(lambda: jsonrpc.Client(sock["robot"]).call("robot.state"), "the connector's first state")
        start("navigator", [sys.executable, "-m", "navcore.generic", "--robot", sock["robot"], "--depth", sock["depth"], "--bind", sock["nav"], "--data", tmp / "data", "--out", tmp / "out", "--profile", ROBOTS["nxt"],
                            "--clock", sock["clock"]])
        nav = until(lambda: jsonrpc.Client(sock["nav"], timeout=300), "the navigator")
        yaml = scenemap.write(scenefile.load("apartment"), tmp / "map", float(prof.get("localisation.grid_res_m")), float(prof.get("footprint.height_m")))

        def pose() -> list:
            with urllib.request.urlopen(f"http://127.0.0.1:{truth}/api/sim/truth", timeout=30) as r:
                d = json.loads(r.read())
            return [*d["pose"], d["sim_time"]]

        clock, poses = steppedclock.Remote(sock["clock"]), []
        clock.expect("test-driver")
        clock.join("test-driver", drives=True)
        t0, began = clock.monotonic(), time.monotonic()
        with steppedclock.lent(clock, steppedclock.NAV_REQUEST):
            nav.call("goal.start", {"kind": "point", "params": {"x": GOAL[0], "y": GOAL[1]}, "goal_run": {"id": 1, "name": "one trace"}, "start_pose": dict(zip(("x", "y", "yaw"), START)),
                                    "map": {"path": str(yaml), "sha256": gridfile.read(yaml).sha256, "source": "grid_file", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}})
        while (st := nav.call("goal.status", {}))["state"] not in OVER and clock.monotonic() - t0 < 60:
            poses.append(pose())
            if stopped and len(poses) == 60:
                os.kill(procs[stopped].pid, signal.SIGSTOP)
                threading.Timer(STOPPED_S, os.kill, (procs[stopped].pid, signal.SIGCONT)).start()
            clock.sleep(0.05)
        sim_s = clock.monotonic() - t0
        clock.leave()
        rows = [{k: v for k, v in r.items() if k != "real_ms" and (k != "path" or r.get("event") != "map")} for r in ticks_rows(next((tmp / "out").glob("*/ticks.jsonl"))) if r.get("event") != "real_time"]       # a map's file is in this run's own folder
        return {"state": st["state"], "reason": st["reason"], "rows": rows, "poses": poses, "sim_s": sim_s, "real_s": time.monotonic() - began}
    except BaseException:
        for f in sorted(tmp.glob("*.log")):
            print(f"--- {f.name}\n{f.read_text()[-2500:]}")
        raise
    finally:
        for p in procs.values():
            p.kill()
            p.wait(10)
        shutil.rmtree(tmp, True)


def differs(a: dict, b: dict) -> str:
    """The first thing that is not the same in two runs, or nothing."""
    for what in ("state", "poses", "rows"):
        if a[what] != b[what]:
            if what == "state":
                return f"{a[what]} / {b[what]}"
            n = next((i for i, (x, y) in enumerate(zip(a[what], b[what])) if x != y), min(len(a[what]), len(b[what])))
            return f"{what} {n} of {len(a[what])}, {len(b[what])}: {str(a[what][n:n + 1])[:300]} / {str(b[what][n:n + 1])[:300]}"
    return ""


if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
else:
    first = run()
    check(f"the goal is reached on the stepped clock ({first['sim_s']:.1f} s of it in {first['real_s']:.1f} s)", first["state"] == "reached" and len(first["poses"]) > 100, (first["state"], first["reason"], len(first["poses"])))
    check("the same goal again gives the same trace, every row and every true pose", not (d := differs(first, run())), d)
    for who in ("gate", "connector", "navigator"):
        got = run(who)
        check(f"... and with the {who} stopped by the machine for {STOPPED_S:g} s on the way ({got['real_s']:.1f} s)", not (d := differs(first, got)) and got["real_s"] > STOPPED_S, d or got["real_s"])

finish("ONE TRACE ON THE STEPPED CLOCK")
