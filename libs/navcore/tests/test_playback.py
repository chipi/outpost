"""A recorded drive's position found again (navcore/playback.py, RFC-0067 4.2), with the camera robot's own plugin (`map_fix@1`) in a room of four walls: the drive is made here and written by the real
recorder. The same code gives the drive's positions; a changed one does not; a map service is answered from the recording.
Run: cd libs/navcore && uv run python tests/test_playback.py"""

import math
import tempfile
from pathlib import Path

from navcore import playback
from navcore.plugins.map_fix import MapFix
from runfile import told
from support import check, finish

tmp = Path(tempfile.mkdtemp(prefix="playback-"))
N, RES = 60, 0.05
GRID = {"res_m": RES, "origin": [0.0, 0.0], "width": N, "height": N, "cells": "".join("#" if x in (0, N - 1) or y in (0, N - 1) else "." for y in range(N) for x in range(N))}
LO, HI = RES, (N - 1) * RES


def seen(x, y, yaw):
    """The walls from there, 30 rays over 120 degrees, in the robot's frame."""
    out = []
    for k in range(30):
        a = math.radians(-60 + 4 * k)
        c, s = math.cos(yaw + a), math.sin(yaw + a)
        r = min(((HI if c > 0 else LO) - x) / c if abs(c) > 1e-9 else 99, ((HI if s > 0 else LO) - y) / s if abs(s) > 1e-9 else 99)
        out.append((r * math.cos(a), r * math.sin(a)))
    return out


def drive(path, wheels=1.04):
    """0.1 m/s ahead from (1.0, 1.4) for 10 s with wheels that read too long, a view every 0.5 s; recorded as the navigator records it."""
    clock = [0.0]
    k = told.keep(path, {"robot": "r", "view": "v"}, {"program": "test"}, now=lambda: clock[0])
    plugin = MapFix()
    told.note("know", grid=GRID)
    plugin.know(GRID)
    placed = False
    for n in range(201):
        clock[0] = t = n * 0.05
        t_ns = 10 ** 9 + round(t * 1e9)
        k.heard("r", "stream", '{"method": "robot.state", "params": {"t_ns": %d, "odom": {"position": [%r, 0.0, 0.0], "yaw": 0.0}}}' % (t_ns, 0.1 * t * wheels))
        plugin.on_odom(t_ns, (0.1 * t * wheels, 0.0, 0.0))
        if not placed:
            told.note("place", pose=(1.0, 1.4, 0.0))
            plugin.place((1.0, 1.4, 0.0))
            placed = True
        if n % 10 == 5:
            pts = seen(1.0 + 0.1 * (t - 0.02), 1.4, 0.0)
            k.heard("v", "call", '{"result": {"status": "answer", "captured_at_ns": %d, "points": %s}}' % (t_ns - 20_000_000, [list(p) for p in pts]), method="range.view", params=None)
            plugin.sight(t_ns - 20_000_000, pts)
        if n % 2 == 0:
            told.note("commanded", vx=0.1, vyaw=0.0, vy=0.0)
            plugin.commanded(0.1)
            told.note("fix")
            taken = plugin.fix(lambda **e: None)
            told.note("fixed", taken=taken, pose=plugin.pose())
    told.stop()
    return plugin


ended = drive(tmp / "inputs.jsonl")
rows = playback.read(tmp / "inputs.jsonl")
fixes = playback.play(rows, MapFix())
same = playback.apart(fixes)
check("the drive had corrections to play", same["asked"] == 101 and sum(f.was_taken for f in fixes) >= 15, (same, ended.counts))
check("the same code gives the drive's own positions, and answers every correction the same", same["answered_otherwise"] == 0 and same["m"]["max"] < 1e-9 and same["deg"]["max"] < 1e-9, same)


class NoViews(MapFix):
    def sight(self, t_ns, points):
        pass


other = playback.play(rows, NoViews())
diff = playback.apart(other)
check("must differ: a code that takes no view", diff["answered_otherwise"] >= 15 and 0.01 < diff["m"]["max"] < 0.1, diff)
check("... and it is the wheels' error that it keeps", abs(other[-1].pose[0] - 2.04) < 1e-6 and abs(fixes[-1].pose[0] - 2.0) < abs(other[-1].pose[0] - 2.0), (other[-1], fixes[-1]))
with open(tmp / "cut.jsonl", "w") as f:
    f.write((tmp / "inputs.jsonl").read_text()[:-20])
check("a last line cut short is left out", len(playback.read(tmp / "cut.jsonl")) == len(rows) - 1)

call = {"kind": "call", "link": "map", "method": "map.status", "msg": {"result": {"n": 1}}}
note = {"kind": "note", "what": "fix"}
a = playback.Answers([note, call, {"kind": "note", "what": "fixed"}, note, {**call, "msg": {"result": {"n": 2}}}, {**call, "failed": "TimeoutError", "msg": None}])
first = a.call("map.status")
try:
    a.call("map.status")
    beyond = False
except playback.NotInTheRecording:
    beyond = True
a.at = 3
second = a.call("map.status")
try:
    a.call("map.status")
    failed = False
except ConnectionError:
    failed = True
check("the map service answers what it said then, at that correction; a question the drive did not ask is said, and one that failed fails again", first == {"n": 1} and beyond and second == {"n": 2} and failed,
      (first, beyond, second, failed))


class Asks:
    """A plugin that asks its map service, as the duck's does, and pairs the answer with the newest odometry it has then."""
    source = "mapd"

    def __init__(self):
        self.odom, self.at = [], None

    def bind(self, rpc):
        self.rpc = rpc

    def on_odom(self, t_ns, pose):
        self.odom.append(t_ns)

    def fix(self, record):
        self.rpc.call("map.status")
        self.at = self.odom[-1]
        return True

    def pose(self):
        return (float(self.at), 0.0, 0.0)


def state(t_ns):
    return {"kind": "stream", "link": "robot", "t": 0.0, "msg": {"method": "robot.state", "params": {"t_ns": t_ns, "odom": {"position": [0.0, 0.0, 0.0], "yaw": 0.0}}}}


late = [{"kind": "about", "i": 0, "t": 0.0}, state(1), {"kind": "note", "what": "fix", "t": 0.0}, state(2), {**call, "t": 0.0}, state(3),
        {"kind": "note", "what": "fixed", "i": 6, "t": 0.0, "taken": True, "pose": [2.0, 0.0, 0.0]}, state(4)]
asks = Asks()
got = playback.play(late, asks)
check("what arrived while the plugin waited for its map service is there when the answer is, and what came after the answer is not", got[0].pose[0] == 2.0, got)
check("... and every state is given once, in order", asks.odom == [1, 2, 3, 4], asks.odom)
finish("PLAYBACK")
