"""A goal driven to its end by the real loop (Navigator.go_to) on a robot that draws its own map: standing so that the gyro learns, and looking round when lost, is not being stuck. A kinematic stand-in
for the robot and for the mapping process over real Unix sockets, in real time (about 80 s). Run: cd libs/navcore && uv run --frozen python tests/test_own_map_drive.py"""

import json
import math
import socketserver
import tempfile
import threading
import time
import types
from pathlib import Path

from navcore import plugins
from navcore.goals import NO_PROGRESS_S
from navcore.interfaces import RobotKit
from navcore.navigator import Navigator
from navcore.plugins.own_map import OwnMap
from runfile import jsonrpc
from support import check, finish, profile

prof = profile("ev3")
W, H = 160, 60          # 8 by 3 m, free, the robot starting at (0, 0) of a grid that begins at (-1, -1.5)


class Stub:
    def __init__(self):
        self.dir, self.lock, self.stop = Path(tempfile.mkdtemp(prefix="own-drive-")), threading.Lock(), threading.Event()
        self.x = self.y = self.yaw = self.turned = 0.0
        self.cmd, self.cmd_at, self.last, self.lost_from = (0.0, 0.0), 0.0, time.monotonic(), None
        stub = self

        def streams(answer, name, note, every):
            class Handler(socketserver.StreamRequestHandler):
                def handle(self):
                    for line in self.rfile:
                        method, rid, _ = jsonrpc.read_request(line)
                        try:
                            if method != name:
                                self.wfile.write((json.dumps(jsonrpc.answer(line, answer)) + "\n").encode())
                                continue
                            self.wfile.write((json.dumps(jsonrpc.result(rid, {})) + "\n").encode())
                            while not stub.stop.wait(every):
                                self.wfile.write((json.dumps({"jsonrpc": "2.0", "method": note[0], "params": note[1]()}) + "\n").encode())
                            return
                        except OSError:
                            return
            return Handler

        frame = lambda: {"t_ns": time.monotonic_ns(), "range_m": None, "seq": 1}
        socketserver.ThreadingUnixStreamServer.daemon_threads = True
        self.servers = [socketserver.ThreadingUnixStreamServer(str(self.dir / n), h) for n, h in (
            ("robot", streams(self.robot, "robot.subscribe", ("robot.state", self.state), 0.05)),
            ("depth", streams(lambda m, p: {"name": "stub", "protocol": 1}, "range.stream", ("range.frame", frame), 0.07)),
            ("map", streams(self.map, "", None, 1.0)))]
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()

    def state(self):
        with self.lock:
            now = time.monotonic()
            vx, vyaw = self.cmd if now - self.cmd_at < 0.6 else (0.0, 0.0)
            dt, self.last = now - self.last, now
            self.yaw += vyaw * dt
            self.x, self.y = self.x + vx * math.cos(self.yaw) * dt, self.y + vx * math.sin(self.yaw) * dt
            if self.lost_from is not None and self.x > self.lost_from:
                self.turned += abs(vyaw * dt)
            return {"t_ns": time.monotonic_ns(), "wall_ns": time.time_ns(), "epoch": 1, "odom": {"position": [self.x, self.y, 0.0], "yaw": self.yaw},
                    "move": {"applied": [0.0, 0.0, 0.0], "limited_by": []}, "safety": {"obstacle_stop": False, "deadman_stop": False}}

    def robot(self, method, p):
        if method == "robot.move":
            self.state()
            self.cmd, self.cmd_at = (float(p["vx"]), float(p["vyaw"])), time.monotonic()
        return self.state() if method == "robot.state" else {"name": "stub-connector", "version": "0", "protocol": 1} if method == "hello" else {}

    def map(self, method, p):
        s = self.state()
        if method == "map.grid":
            return {"res_m": 0.05, "origin": [-1.0, -1.5], "width": W, "height": H, "cells": "." * (W * H), "map": 0, "t_ns": s["t_ns"], "at": None}
        if self.lost_from is not None and self.x > self.lost_from and self.turned < math.tau - 0.6:
            return {"state": {"pose": None, "t_ns": None, "state": "lost", "why": "nothing fits", "spread": None}, "map": 0, "events": {}}
        return {"state": {"pose": {"x": self.x, "y": self.y, "yaw": self.yaw}, "t_ns": s["t_ns"], "state": "ok", "spread": None}, "map": 0, "events": {}}

    def close(self):
        self.stop.set()
        for s in self.servers:
            s.shutdown()
            s.server_close()


def drive(rest, lost_from=None, timeout_s=60.0, turn=None):
    class Own(OwnMap):
        def __init__(self, p=None):
            super().__init__(p)
            self.rest = rest

    def load(p):
        return {**plugins.load(p), "localisation": Own(p)}

    core = type("Core", (Navigator,), {"kit": RobotKit(load_plugins=load, local_controller=lambda p, s, t: plugins.local_controller(p, s, t), joints=(),
                                                       recovery=types.SimpleNamespace(CREEP_M=0.1, MAX_ATTEMPTS=0, pose_refusal=lambda out: False))})
    stub = Stub()
    stub.lost_from = lost_from
    log = stub.dir / "ticks.jsonl"
    nav = core({k: stub.dir / k for k in ("robot", "depth", "map")}, lambda: prof, log=log, client="own-drive")
    if turn is not None:
        nav.locomotion.stand_turn_rate = lambda t: turn
    try:
        end = time.monotonic() + 5
        while nav.state.latest is None and time.monotonic() < end:
            time.sleep(0.05)
        began = time.monotonic()
        out = nav.go_to((2.5, 0.0), timeout_s)
        nav.log_written()
        return out, time.monotonic() - began, stub, [r.get("event") for r in map(json.loads, log.read_text().splitlines())]
    finally:
        nav.close()
        stub.close()


out, took, stub, events = drive((2.0, NO_PROGRESS_S + 1.0), timeout_s=90.0)
check("a stand longer than the no-progress limit, due on the way, does not end the goal as stalled", out["status"] == "reached" and events.count("own_map_stand") >= 2, (out, round(took, 1), events.count("own_map_stand")))
out, took, stub, events = drive(None, lost_from=0.02, turn=0.6)      # just set off, and a robot that turns slowly: the look round is longer than the no-progress limit
check("lost on the way and found on the last turn of the look round, the goal goes on to its end", out["status"] == "reached" and stub.turned > math.tau - 0.7 and "own_map_lost" in events and "own_map_found" in events
      and "lost_place" not in events, (out, round(took, 1), round(stub.turned, 2), events[-6:]))
finish("A GOAL ON ITS OWN MAP")
