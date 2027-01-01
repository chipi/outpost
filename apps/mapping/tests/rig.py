"""What the mapping tests share: a stand-in robot socket that streams odometry, a stand-in view socket, a profile written into a temp folder (no real robot's), the program started as a host service would start it, and a check that prints PASS or FAIL.
No simulator, no render, no model."""

import json
import os
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "libs" / "runfile" / "tests"))        # helpers.Checks, helpers.small_profile
sys.path.insert(0, str(REPO / "libs" / "slam" / "tests"))           # homes.py

from helpers import Checks, small_profile  # noqa: E402,F401
from runfile import jsonrpc  # noqa: E402,F401

PROGRAM = Path(sys.executable).parent / "outpost-mapping"
STANDIN = HERE / "standin_mapper.py"
NOISE = {"along_per_m": 0.02, "turn_per_rad": 0.03}
T0 = 1_000_000_000          # the stand-ins' instants: whole seconds after this


def scratch(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix))


def write_profile(path: Path, odometry=None, sensor=True, drop=(), view_noise=None, rates=None) -> Path:
    """A valid profile of no real robot: an odometry sensor with its noise, and a scan sensor with its sigma and mount. `drop`: dotted keys under `sensors` to leave out."""
    p = small_profile()
    p["plugins"]["range_sensing"] = "range1d@1"
    p["sensors"] = {"odometry": {"kind": "odometry", "noise": dict(NOISE if odometry is None else odometry)}}
    if sensor:
        p["sensors"]["lidar"] = {"kind": "scan2d", "noise": dict(view_noise or {"range_sd_m": 0.011}), "mount": {"x_m": 0.05, "y_m": 0.0, "z_m": 0.2}}
    if rates is not None:
        p["rates"] = rates
    for key in drop:
        node = p["sensors"]
        *head, last = key.split(".")
        for k in head:
            node = node[k]
        del node[last]
    path.write_text(json.dumps(p))
    return path


def state(t_ns, x, y, yaw):
    return {"t_ns": t_ns, "odom": {"position": [x, y], "yaw": yaw}}


class RobotServer:
    """`robot.subscribe` on a Unix socket; `push` sends a `robot.state` to every subscriber."""

    def __init__(self, path):
        self.path, self.subscribers, self.lock, self.asked, self.refuses = Path(path), [], threading.Lock(), [], False
        robot = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    req = json.loads(line)
                    hz = (req.get("params") or {}).get("hz", 10)
                    refused = req["method"] == "robot.subscribe" and (robot.refuses or isinstance(hz, bool) or not isinstance(hz, int) or hz < 1)       # as the robots' own programs answer
                    with robot.lock:
                        self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], **({"error": {"code": -32000, "message": "hz must be a whole number, 1 or more"}} if refused else {"result": {}})}) + "\n").encode())
                        self.wfile.flush()
                        if req["method"] == "robot.subscribe" and not refused:
                            robot.asked.append(req.get("params"))
                            robot.subscribers.append(self.wfile)

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self.server = Server(str(self.path), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def push(self, s: dict) -> None:
        line = (json.dumps({"jsonrpc": "2.0", "method": "robot.state", "params": s}) + "\n").encode()
        with self.lock:
            for f in list(self.subscribers):
                try:
                    f.write(line)
                    f.flush()
                except OSError:
                    self.subscribers.remove(f)

    def wait_subscribed(self, timeout=10.0):
        end = time.monotonic() + timeout
        while not self.subscribers and time.monotonic() < end:
            time.sleep(0.02)
        return bool(self.subscribers)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ViewServer:
    """`range.view` on a Unix socket: `answer` is what it says now (a dict, or None for "unavailable")."""

    def __init__(self, path):
        self.path, self.answer, self.calls = Path(path), None, 0
        views = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    views.calls += 1
                    req = json.loads(line)
                    got = views.answer if views.answer is not None else {"status": "unavailable", "reason": "no_camera"}
                    self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": got}) + "\n").encode())
                    self.wfile.flush()

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self.server = Server(str(self.path), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def view_answer(t_ns, points=((1.0, 0.0),), **more):
    return {"status": "answer", "captured_at_ns": t_ns, "points": [list(p) for p in points], **more}


class Program:
    """`outpost-mapping serve`, as the host service starts it. `.err()` is what it said on stderr."""

    def __init__(self, tmp: Path, profile: Path, robot, views, mapper: list, extra=(), name="m"):
        self.tmp, self.sock = tmp, tmp / f"{name}.sock"
        self.errfile = tmp / f"{name}.err"
        cmd = [str(PROGRAM), "serve", "--profile", str(profile), "--robot-socket", str(robot.path if hasattr(robot, "path") else robot),
               "--view-socket", str(views.path if hasattr(views, "path") else views), "--socket", str(self.sock), "--view-hz", "50", *extra, "--mapper", *mapper]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=self.errfile.open("w"), env={**os.environ, "OUTPOST_INSTALLATION": "/nonexistent/installation.json"})

    def wait_ready(self, timeout=15.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                return False
            if self.sock.exists():
                return True
            time.sleep(0.05)
        return False

    def ask(self, method, params=None):
        c = jsonrpc.Client(self.sock, timeout=20.0)
        try:
            return c.call(method, params)
        finally:
            c.close()

    def err(self) -> str:
        return self.errfile.read_text()

    def exit_code(self, timeout=10.0):
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def stop(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


def wait_for(fn, timeout=15.0, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        got = fn()
        if got:
            return got
        time.sleep(step)
    return fn()


def mapper_log(path: Path) -> list:
    from slam.line import from_line
    return [from_line(t) for t in path.read_text().splitlines()] if path.exists() else []
