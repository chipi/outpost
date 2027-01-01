"""The worker behind the socket (mapping.py), with a mapper that lives in this process: the order the line is kept in (a view waits until the odometry has reached its instant), the time that is the messages' (a state judged by the
odometry's advance, never a clock), and what is never said: a pose with `lost`, an old pose after the mapper ended. No socket, no program.
Run: cd apps/mapping && uv run --frozen python tests/test_mapping.py"""

import json
import math
import socket
import tempfile
import threading
import time
from pathlib import Path

from outpost_mapping import feeds, mapping
from rig import Checks, wait_for
from slam.line import Answer, Map, Moved, Start, View
from slam.process import MapperGone

check = Checks("MAPPING WORKER")
S = 1_000_000_000


class Fake:
    """The mapper's side of the line in this process; `said` is every message it was given, in order."""

    def __init__(self, die_at=None, state="ok", lost_pose=False):
        self.said, self.die_at, self.state, self.closed, self.views = [], die_at, state, 0, 0

    def start(self, s):
        self.said.append(s)

    def moved(self, m):
        self.said.append(m)

    def view(self, v):
        self.views += 1
        if self.die_at is not None and self.views >= self.die_at:
            raise MapperGone("the mapper has ended: boom")
        self.said.append(v)
        last = [m for m in self.said if isinstance(m, Moved)][-1]
        return Answer(v.t_ns, (last.x, last.y, last.yaw), [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 0.001]], self.state, 4, [{"what": "recognised"}] if self.views == 2 else [])

    def map(self):
        return Map(7, 4, 0.05, (-0.1, 0.2), 2, 1, "#.")

    def close(self):
        self.closed += 1


def view(t, **kw):
    return View(t, "lidar", (0.0, 0.0, 0.2), 0.01, [(1.0, 0.0, 0.2)], **kw)


def make(**kw):
    f = Fake(**kw)
    return f, mapping.Mapping(f, Start(0.02, 0.03), answer_timeout_s=2.0, command="fake")


class Robot:
    """A robot's socket that answers the subscription, sends two states and hangs up."""

    def __init__(self, folder):
        self.path = folder / "robot.sock"
        self._sock = socket.socket(socket.AF_UNIX)
        self._sock.bind(str(self.path))
        self._sock.listen(1)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        c, _ = self._sock.accept()
        c.recv(4096)
        for t in (1, 2):
            c.sendall(json.dumps({"jsonrpc": "2.0", "method": "robot.state", "params": {"t_ns": t * S, "odom": {"position": [0.0, 0.0], "yaw": 0.0}}}).encode() + b"\n")
        c.close()


def _quiet(folder):
    """A robot's socket that takes the subscription and says nothing."""
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(folder / "quiet.sock"))
    s.listen(1)
    _held.append(s)
    return folder / "quiet.sock"


_held = []
with tempfile.TemporaryDirectory() as tmp:
    f, m = make()
    said = []
    odometry = feeds.Odometry(Robot(Path(tmp)).path, m, said.append, 10.0)
    check("a robot whose odometry ends leaves the place lost for good, and why is said: its last place is not where it is any more",
          wait_for(lambda: m.status()["state"]["state"] == "lost", 3.0) and "odometry" in m.status()["state"]["why"] and len(said) == 1, (m.status()["state"], said))
    odometry.close()

    f, m = make()
    said = []
    odometry = feeds.Odometry(_quiet(Path(tmp)), m, said.append, 10.0)
    odometry.close()
    time.sleep(0.3)
    check("one that is closed here is no fault", m.status()["state"]["state"] == "unsure" and not said, (m.status()["state"], said))

f, m = make()
check("before anything the state is unsure, with no pose, and says why", m.status()["state"]["state"] == "unsure" and m.status()["state"]["pose"] is None and "no view" in m.status()["state"]["why"], m.status()["state"])
m.view(view(5 * S))
time.sleep(0.3)
check("a view that is ahead of the odometry is held, not given to the mapper: no movement has come", [type(x) for x in f.said] == [Start], f.said)
m.moved(Moved(1 * S, 0.0, 0.0, 0.0))
m.moved(Moved(4 * S, 1.0, 0.0, 0.0))
time.sleep(0.3)
check("... and is still held while the odometry is short of its instant", f.views == 0, f.views)
m.moved(Moved(6 * S, 2.0, 0.0, 0.0))
wait_for(lambda: f.views == 1)
check("... and goes in as soon as the odometry has passed it, after the movement that brackets it", [type(x).__name__ for x in f.said] == ["Start", "Moved", "Moved", "Moved", "View"], [type(x).__name__ for x in f.said])
st = m.status()["state"]
check("the answer is the state: the mapper's pose as x, y, yaw, at the view's instant, with its spread", st["state"] == "ok" and st["t_ns"] == 5 * S and st["pose"] == {"x": 2.0, "y": 0.0, "yaw": 0.0} and st["spread"][0][0] == 0.01, st)
check("the map counter is the mapper's, and its events are counted", m.status()["map"] == 4, m.status())

m.view(view(5 * S))
m.view(view(4 * S))
m.moved(Moved(7 * S, 3.0, 0.0, 0.0))
m.view(view(7 * S))
wait_for(lambda: f.views == 2)
time.sleep(0.2)
check("a view not newer than the last the mapper had is left out", f.views == 2, f.views)
check("the answer's events are counted", m.status()["events"]["recognised"] == 1, m.status()["events"])

nan = Moved(8 * S, math.nan, 0.0, 0.0)
m.moved(nan)
m.moved(Moved(8 * S, 3.5, 0.0, 0.0))
m.view(View(8 * S, "lidar", (0.0, 0.0, 0.2), 0.01, [(math.inf, 0.0, 0.2)]))
time.sleep(0.4)
c = m.status()["counts"]
check("a movement or a view that is not finite is refused and counted, and the mapper goes on", c["refused"] == 2 and f.closed == 0 and m.status()["mapper"]["ended"] is None, c)

g = m.grid()
check("map.grid is the mapper's map in the socket's words", g == {"res_m": 0.05, "origin": [-0.1, 0.2], "width": 2, "height": 1, "cells": "#.", "map": 4, "t_ns": 7, "at": {"pose": {"x": 3.0, "y": 0.0, "yaw": 0.0}, "t_ns": 7 * S}}, g)

# time is the messages': nothing but the odometry makes a good state old
m.moved(Moved(8 * S + 2 * S, 4.0, 0.0, 0.0))
check("two seconds of odometry with no view is still good", m.status()["state"]["state"] == "ok")
m.moved(Moved(7 * S + int(3.5 * S), 4.5, 0.0, 0.0))
time.sleep(0.2)
st = m.status()["state"]
check("past the limit of odometry with no view answered it is lost, with how far, and has no pose", st["state"] == "lost" and st["pose"] is None and "3." in st["why"] and "odometry" in st["why"], st)
m.view(view(int(10.9 * S)))
m.moved(Moved(11 * S, 5.0, 0.0, 0.0))
wait_for(lambda: m.status()["state"]["state"] == "ok")
check("a view answered after it makes it good again", m.status()["state"]["state"] == "ok" and m.status()["state"]["t_ns"] == int(10.9 * S), m.status()["state"])
m.stop()
check("stopping closes the mapper once", f.closed == 1, f.closed)

# the mapper's own lost carries no pose
f, m = make(state="lost")
m.moved(Moved(1 * S, 0.0, 0.0, 0.0))
m.view(view(1 * S))
wait_for(lambda: m.status()["counts"]["views"] == 1)
st = m.status()["state"]
check("a mapper that says lost is lost, and its pose is not passed on", st["state"] == "lost" and st["pose"] is None and st["why"], st)
m.stop()

# the mapper ends
f, m = make(die_at=2)
m.moved(Moved(1 * S, 0.0, 0.0, 0.0))
m.view(view(1 * S))
wait_for(lambda: m.status()["counts"]["views"] == 1)
m.moved(Moved(2 * S, 1.0, 0.0, 0.0))
m.view(view(2 * S))
m.moved(Moved(3 * S, 1.0, 0.0, 0.0))
st = wait_for(lambda: m.status()["state"] if m.status()["state"]["state"] == "lost" else None)
check("a mapper that ended makes the state lost, with its reason, and no pose though it had given one", st and st["pose"] is None and "boom" in st["why"], st)
before = f.closed
m.moved(Moved(4 * S, 2.0, 0.0, 0.0))
m.view(view(4 * S))
time.sleep(0.3)
check("it is not started again and nothing more is sent to it", f.closed == 1 and f.views == 2 and before == 1, (f.closed, f.views))
try:
    m.grid()
    refused = None
except mapping.Refused as exc:
    refused = str(exc)
check("a map asked of it is refused with the reason", refused is not None and "boom" in refused, refused)
check("the status says the mapper ended", "boom" in m.status()["mapper"]["ended"], m.status()["mapper"])
t = time.monotonic()
for i in range(2000):
    m.moved(Moved(5 * S + i, 2.0, 0.0, 0.0))
check("a robot that goes on sending to a mapper that is gone is never held up", time.monotonic() - t < 5.0, time.monotonic() - t)
m.stop()

# a mapper that hangs: what the robot has sent since tells how old the answer is, not what the worker got to
f, m = make()
m.moved(Moved(1 * S, 0.0, 0.0, 0.0))
m.view(view(1 * S))
wait_for(lambda: m.status()["state"]["state"] == "ok")
go = threading.Event()
answer = f.view
f.view = lambda v: (go.wait(20), answer(v))[1]
m.view(view(2 * S))
for i in range(1, 9):
    m.moved(Moved(2 * S + i * S // 2, 0.1 * i, 0.0, 0.0))
time.sleep(0.2)
st = m.status()["state"]
check("a mapper that hangs is lost once the robot has moved on for the limit, while it is still being waited for", st["state"] == "lost" and st["pose"] is None and "5.0 s" in st["why"], st)
got = []
asker = threading.Thread(target=lambda: got.append(m.grid()))
asker.start()
time.sleep(0.2)
for i in range(600):
    m.moved(Moved(6 * S + i, 1.0, 0.0, 0.0))
go.set()
asker.join(6)
check("a map asked for while the odometry piles up is still given", got and got[0]["cells"] == "#.", got)
check("the map comes with the place it was drawn round, so that who reads it can put both right at once", got and got[0]["at"] == {"pose": {"x": 0.1, "y": 0.0, "yaw": 0.0}, "t_ns": 2 * S}, got)
m.stop()
check.done()
