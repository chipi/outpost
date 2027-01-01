"""own_map@1: a robot that draws its own map (RFC-0069 step 4 part 2), against a stand-in of the mapping process on a real Unix socket (map.status and map.grid, no mapper behind it). The pose and the grid are one frame, also after the mapper puts
everything right and after a nudge; a wall seen at a spot stays at that spot while the robot drives on; `lost` is said once, with its reason, and never raises into the navigator, a socket that is gone included; navcore imports neither slam nor the process.
Run: cd libs/navcore && uv run --frozen python tests/test_own_map.py"""

import ast
import json
import math
import socketserver
import sys
import tempfile
import threading
from pathlib import Path

from navcore.client import Rpc
from navcore.interfaces import Localisation
from navcore.mapsource import LiveMap
from navcore.plugins import PLUGINS, resolve
from navcore.plugins.own_map import OwnMap
from support import check, finish

RES = 0.05
S = 1_000_000_000
tmp = Path(tempfile.mkdtemp(prefix="own-map-"))


class Service:
    """What the mapping process answers on its socket, for a test to set: `state` is map.status's, `grid` map.grid's."""

    def __init__(self, path):
        self.state = {"pose": None, "t_ns": None, "state": "unsure", "why": "no view has been answered yet", "spread": None}
        self.grid = {"res_m": RES, "origin": [0.0, 0.0], "width": 0, "height": 0, "cells": "", "map": 0, "t_ns": 0}
        self.map, self.events, self.conns, self.calls = 0, {"recognised": 0, "found": 0, "put_right": 0}, [], []
        self.stands = []
        svc = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                svc.conns.append(self.request)
                for line in self.rfile:
                    req = json.loads(line)
                    svc.calls.append(req["method"])
                    out = {"state": svc.state, "map": svc.map, "events": svc.events, "stands": svc.stands} if req["method"] == "map.status" else svc.grid
                    self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": out}) + "\n").encode())
                    self.wfile.flush()

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self.server = Server(str(path), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def at(self, x, y, yaw, t_ns, state="ok"):
        self.state = {"pose": {"x": x, "y": y, "yaw": yaw}, "t_ns": t_ns, "state": state, "spread": [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 0.001]]}

    def kill(self):
        self.server.shutdown()
        self.server.server_close()
        for c in self.conns:
            try:
                c.shutdown(2)
                c.close()
            except OSError:
                pass


def wall_grid(wx, wy, ox=0.0, oy=0.0, n=60):
    """A grid of n by n cells from (ox, oy): free, with one wall cell at (wx, wy) of the mapper's frame."""
    col, row = round((wx - ox) / RES), round((wy - oy) / RES)
    cells = "".join("#" if (i, j) == (col, row) else "." for j in range(n) for i in range(n))
    return {"res_m": RES, "origin": [ox, oy], "width": n, "height": n, "cells": cells, "map": 0, "t_ns": 0}


def wall_at(g) -> tuple:
    """The centre of the first wall cell of a grid dict."""
    i = g["cells"].index("#")
    return g["origin"][0] + (i % g["width"] + 0.5) * g["res_m"], g["origin"][1] + (i // g["width"] + 0.5) * g["res_m"]


def ahead(pose, point) -> tuple:
    """A point in the robot's own frame (x ahead, y left)."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    dx, dy = point[0] - pose[0], point[1] - pose[1]
    return c * dx + s * dy, -s * dx + c * dy


def near(a, b, tol=1e-6) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


events = []
record = lambda **e: events.append(e)
svc = Service(tmp / "m.sock")
p = OwnMap()
p.bind(Rpc(tmp / "m.sock"))

# ---- what it is --------------------------------------------------------------------------------------------------------------------------
check("it is a Localisation, registered as own_map@1, that draws a live map from a map service and cannot be placed",
      isinstance(p, Localisation) and PLUGINS["own_map@1"] is OwnMap and resolve("localisation", "own_map@1") is OwnMap and p.live_map is True and p.source and p.place is None and callable(p.grid))
check("the core's LiveMap takes it as its map", LiveMap(p).describe()["id"] == "live_map@1")
src = Path(sys.modules["navcore.plugins.own_map"].__file__).read_text()
names = {n.module.split(".")[0] if isinstance(n, ast.ImportFrom) and n.module else a.name.split(".")[0] for n in ast.walk(ast.parse(src)) for a in getattr(n, "names", [])
         if isinstance(n, (ast.Import, ast.ImportFrom))}
check("navcore imports neither slam nor the mapping process, and neither is loaded by it", "slam" not in names and "outpost_mapping" not in names and "slam" not in sys.modules and "outpost_mapping" not in sys.modules, sorted(names))

# ---- before a pose ------------------------------------------------------------------------------------------------------------------------
p.on_odom(1 * S, (5.0, 5.0, 0.0))
check("with no pose from the process it has none, and says nothing is wrong", p.fix(record) is False and p.pose() is None and p.lost is False and events == [], (p.pose(), events))
check("its grid is one unseen cell where it is, not an error, before the process has drawn anything", p.grid() == {"res_m": 0.05, "origin": [0.0, 0.0], "width": 1, "height": 1, "cells": "?"}, p.grid())
svc.grid = {"res_m": RES, "origin": [0.0, 0.0], "width": 0, "height": 0, "cells": "", "map": 0, "t_ns": 0}
check("an empty map from the process is that one cell too", p.grid()["cells"] == "?")

# ---- a pose, a wall, a drive --------------------------------------------------------------------------------------------------------------
svc.grid = wall_grid(2.0, 0.0, -0.5, -1.5)
svc.at(0.0, 0.0, 0.0, 1 * S)
check("a pose for an instant the odometry has is taken: the belief is the process's pose there", p.fix(record) is True and near(p.pose(), (0.0, 0.0, 0.0)), p.pose())
w0 = wall_at(p.grid())
check("the grid has the wall where the process drew it, 2.0 m ahead (a cell is 5 cm, the cell's centre 2.5 cm on)", near(ahead(p.pose(), w0), (2.025, 0.025), 1e-9), ahead(p.pose(), w0))
for i in range(1, 11):
    p.on_odom(1 * S + i * S // 10, (5.0 + 0.1 * i, 5.0, 0.0))
check("between fixes the odometry carries the pose on from the last fix: a metre ahead", near(p.pose(), (1.0, 0.0, 0.0), 1e-9), p.pose())
check("the wall stays at its spot while the robot drives toward it: the same place, one metre nearer", wall_at(p.grid()) == w0 and near(ahead(p.pose(), w0), (1.025, 0.025), 1e-9), (wall_at(p.grid()), ahead(p.pose(), w0)))

# the mapper puts everything right: the pose and the whole map move together; the robot has not
before = ahead(p.pose(), wall_at(p.grid()))
svc.grid = wall_grid(2.4, -0.2, -0.1, -1.7)
svc.map += 1
svc.at(1.4, -0.2, 0.0, 2 * S)
check("a fix at the end of the drive is taken", p.fix(record) is True and near(p.pose(), (1.4, -0.2, 0.0)), p.pose())
after = ahead(p.pose(), wall_at(p.grid()))
check("after the correction the pose and the grid agree: the wall is where it was for the robot (the map moved with the pose)", near(after, before, 1e-9) and p.map_counter == 1, (before, after))

# the map is asked for after the process has put it right and before the navigator has taken the place that goes with it (another thread asks)
before = ahead(p.pose(), wall_at(p.grid()))
svc.grid = {**wall_grid(2.4 + 0.3, -0.2 + 0.25, -0.1 + 0.3, -1.7 + 0.25), "map": 2, "at": {"pose": {"x": 1.7, "y": 0.05, "yaw": 0.0}, "t_ns": 2 * S}}
between = ahead(p.pose(), wall_at(p.grid()))
check("a map put right before its place is taken: the wall does not jump for the robot", near(between, before, 1e-9), (before, between))
svc.map = 2
svc.at(1.7, 0.05, 0.0, 2 * S)
check("... nor when the place is taken", p.fix(record) is True and near(ahead(p.pose(), wall_at(p.grid())), before, 1e-9), (before, ahead(p.pose(), wall_at(p.grid()))))

# a nudge moves the belief; the grid goes with it
before, pose0, w1 = ahead(p.pose(), wall_at(p.grid())), p.pose(), wall_at(p.grid())
p.nudge(0.2, 0.1)
check("a nudge moves the pose, and the grid with it: the wall keeps its place in front of the robot",
      near(p.pose(), (pose0[0] + 0.2, pose0[1] + 0.1, 0.0), 1e-9) and near(ahead(p.pose(), wall_at(p.grid())), before, 1e-9) and near(wall_at(p.grid()), (w1[0] + 0.2, w1[1] + 0.1), 1e-9), (p.pose(), wall_at(p.grid())))
check("... and asked with frames off the grid is the process's own", wall_at(p.grid(frames_on=False)) == w1)

# a turned robot: the pose's yaw and the grid agree in the belief's frame
svc.at(1.4, -0.2, math.pi / 2, 3 * S)
p.on_odom(3 * S, (6.0, 5.0, 0.5))
taken = p.fix(record)
off = p.belief.offset         # the nudge's correction is kept across fixes and fades with time (frames.Localizer): the pose carries it
check("a pose with a heading: taken", taken is True and near(p.pose(), (1.4 + off[0], -0.2 + off[1], math.pi / 2), 1e-9), (p.pose(), off))

# ---- lost -----------------------------------------------------------------------------------------------------------------------------------
events.clear()
svc.state = {"pose": None, "t_ns": 3 * S, "state": "lost", "why": "no view was answered in the last 3.5 s of odometry", "spread": None}
check("a process that says lost: no fix, `lost` is True, with its reason", p.fix(record) is False and p.lost is True and "3.5 s" in p.lost_why, (p.lost, p.lost_why))
p.fix(record)
check("it is recorded once, with its decision", [e["event"] for e in events] == ["own_map_lost"] and events[0]["decision"]["rule"] == "own_map_lost" and "3.5 s" in events[0]["why"], events)
p.on_odom(4 * S, (7.0, 5.0, 0.5))
check("it goes on by dead reckoning from the last fix, and does not stop being a pose", p.pose() is not None and near(p.pose()[:2], (1.4, -0.2), 2.0), p.pose())
check("what it has seen of the process says why", p.seen["lost"] and "3.5 s" in p.seen["lost"], p.seen)
events.clear()
svc.at(2.0, 0.0, 0.0, 4 * S)
check("a pose again: taken, `lost` is False, and the recovery is recorded with what it was", p.fix(record) is True and p.lost is False and p.lost_why is None and [e["event"] for e in events] == ["own_map_found"] and "3.5 s" in events[0]["was"], events)
svc.state = {"pose": {"x": "no", "y": 0, "yaw": 0}, "t_ns": 4 * S, "state": "ok", "spread": None}
check("a pose that is not numbers is no fix and no error", p.fix(record) is False)
svc.at(2.0, 0.0, 0.0, 50 * S)
check("a pose for an instant the odometry does not have is no fix and no error", p.fix(record) is False)

# a robot that turns on the spot at 200 degrees a second: 10 degrees between two samples of its odometry, 20 a second. A view half way between them (the first drive in the simulator: the belief swung 5 degrees)
q = OwnMap()
q.bind(Rpc(tmp / "m.sock"))
RATE = math.radians(200)
for i in range(11):
    q.on_odom(10 * S + i * S // 20, (0.0, 0.0, RATE * i / 20))
at = 10 * S + 9 * S // 20 + S // 40
svc.state = {"pose": {"x": 0.0, "y": 0.0, "yaw": RATE * (at - 10 * S) / S}, "t_ns": at, "state": "ok", "spread": None}
check("a view between two samples of the odometry is paired with where the robot was between them: turning fast does not turn the map's frame",
      q.fix(record) is True and abs(q.belief.map_from_odom[2]) < 1e-9, math.degrees(q.belief.map_from_odom[2]))

# ---- the places its map is drawn from, and a map begun again ----------------------------------------------------------------------------
svc.stands = [[1, 0.0, 0.0, 0.0]]
last_ns = p.belief._odom[-1][0]
svc.at(0.0, 0.0, 0.0, last_ns)
p.fix(record)
check("the places the map is drawn from come with the pose", p.stands == [[1, 0.0, 0.0, 0.0]] and p.begun_again is False, (p.stands, p.lost_why, svc.state))
svc.events = {**svc.events, "restarted": 1}
p.fix(record)
first = p.begun_again
p.fix(record)
check("a map begun again is said with the first pose on it, and once", first is True and p.begun_again is False, (first, p.begun_again))

# ---- the socket is gone ------------------------------------------------------------------------------------------------------------------------
events.clear()
last = p.grid()
svc.kill()
raised = None
try:
    got = p.fix(record)
    grid = p.grid()
except Exception as exc:                                            # noqa: BLE001
    raised = exc
check("a socket that is gone raises nothing into the navigator: fix is False, `lost` is True and says why, once", raised is None and got is False and p.lost is True and "mapping socket" in p.lost_why
      and [e["event"] for e in events] == ["own_map_lost"], (raised, p.lost_why, events))
check("... and the grid is the last one it had, in the belief's frame", raised is None and grid == last, raised)
p.fix(record)
check("a second failure says nothing new", len(events) == 1, events)

q = OwnMap()
check("a plugin that was never bound raises nothing either: no fix, lost, and the one unseen cell", q.fix(record) is False and q.lost is True and q.grid()["cells"] == "?")

try:
    p.rpc._f.close()          # its socket is gone: the file made of it cannot flush
except OSError:
    pass
finish("OWN MAP")
