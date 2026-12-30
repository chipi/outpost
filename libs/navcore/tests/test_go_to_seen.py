"""`go_to_object` with `via: "perception"` (RFC-0058 section 4, step a5; navcore.seen) through the navigator's own server (navcore.generic) on a known wall map: a kinematic stand-in for the robot and a
scripted stand-in for the model, which answers with what stands in the camera's field at the capture, seconds-old in small. No process, no simulator, no model. The profile is ev3-base-oak's own,
in the simulator's variant.
Run: cd libs/navcore && uv run python tests/test_go_to_seen.py"""

import json
import math
import socketserver
import tempfile
import threading
import time
from pathlib import Path

from navcore.generic import NavServer
from navcore.grid import CostGrid
from navcore.viewpoints import Viewpoints, outline
from runfile import gridfile, jsonrpc
from runfile.navcontract import ENDS

from mapfiles import write_map
from support import REPO, check, failures, finish

tmp = Path(tempfile.mkdtemp(prefix="seen-"))
PERIOD_S, AGE_S, HALF_FIELD = 0.2, 0.25, math.radians(34.5)
STAND_M = 0.25


def kit_profile(limits: bool = True) -> Path:
    p = json.loads((REPO / "robots" / "ev3-base-oak" / "profile.json").read_text())
    if not limits:
        for block in ("footprint", "locomotion", "looking", "error_budget"):
            del p["variants"]["sim"][block]
    path = tmp / f"profile-{limits}.json"
    path.write_text(json.dumps(p))
    return path


class Lines(socketserver.StreamRequestHandler):
    def send(self, row: dict) -> bool:
        try:
            self.wfile.write((json.dumps(row) + "\n").encode())
            self.wfile.flush()
            return True
        except OSError:
            return False


class World:
    """The robot (a kinematic point behind a connector's two sockets), the cubes, and the model on the perception socket. `script(world, n, seen)` may change what answer n of a goal says."""

    def __init__(self):
        self.lock, self.stop = threading.RLock(), threading.Event()
        self.calls, self.cubes, self.script, self.links = [], [], None, 0
        self.walls = None       # (rows from the lowest y, origin): what the model cannot see through
        self.echo = None        # (true pose) -> what the range sensor reads, m or None
        self.lag_s = 0.0        # how slowly the turn follows the command: the simulated EV3 coasted 33 degrees after a stop from 4.2 rad/s
        self.reset((0.0, 0.0, 0.0))
        w = self

        class Robot(Lines):
            def handle(self):
                for line in self.rfile:
                    method, rid, _ = jsonrpc.read_request(line)
                    w.calls.append(method)
                    if method != "robot.subscribe":
                        self.send(jsonrpc.answer(line, w.robot))
                        continue
                    ok = self.send(jsonrpc.result(rid, {}))
                    while ok and not w.stop.is_set():
                        ok = self.send({"jsonrpc": "2.0", "method": "robot.state", "params": w.state()})
                        time.sleep(0.05)
                    return

        class Depth(Lines):
            def handle(self):
                for line in self.rfile:
                    method, rid, _ = jsonrpc.read_request(line)
                    ok = self.send(jsonrpc.result(rid, {"name": "stub", "protocol": 1}))
                    n = 0
                    while method == "range.stream" and ok and not w.stop.is_set():
                        n += 1
                        ok = self.send({"jsonrpc": "2.0", "method": "range.frame", "params": {"t_ns": time.time_ns(), "range_m": w.echo and w.echo(w.truth()), "seq": n}})
                        time.sleep(0.07)

        class Model(Lines):
            def handle(self):
                w.links += 1
                for line in self.rfile:
                    self.send(jsonrpc.answer(line, w.model))

        socketserver.ThreadingUnixStreamServer.daemon_threads = True
        self.paths = {k: tmp / f"{k}.sock" for k in ("robot", "depth", "perception")}
        for k, h in (("robot", Robot), ("depth", Depth), ("perception", Model)):
            threading.Thread(target=socketserver.ThreadingUnixStreamServer(str(self.paths[k]), h).serve_forever, daemon=True).start()
        threading.Thread(target=self.see, daemon=True).start()

    def reset(self, start: tuple) -> None:
        """A goal's robot stands at `start` of the map; its odometry begins at zero there."""
        with self.lock:
            self.start, self.x, self.y, self.yaw = start, 0.0, 0.0, 0.0
            self.cmd, self.cmd_at, self.last, self.spin = (0.0, 0.0), 0.0, time.monotonic(), 0.0
            self.n, self.moved, self.paces, self.been = 0, 0, [], set()
            self.now = {"seq": 0, "status": "unavailable", "reason": "starting", "final": False, "captured_at_ns": None, "answered_at_ns": None, "detections": [], "dropped": []}

    def advance(self) -> None:
        now = time.monotonic()
        vx, vyaw = self.cmd if now - self.cmd_at < 0.6 else (0.0, 0.0)
        dt, self.last = now - self.last, now
        left = math.exp(-dt / self.lag_s) if self.lag_s else 0.0
        self.yaw += vyaw * dt + (self.spin - vyaw) * self.lag_s * (1 - left)
        self.spin = vyaw + (self.spin - vyaw) * left
        self.x, self.y = self.x + vx * math.cos(self.yaw) * dt, self.y + vx * math.sin(self.yaw) * dt

    def state(self) -> dict:
        with self.lock:
            self.advance()
            t = time.time_ns()
            return {"t_ns": t, "wall_ns": t, "epoch": 1, "odom": {"position": [self.x, self.y, 0.0], "yaw": self.yaw}, "safety": {"obstacle_stop": False, "deadman_stop": False}}

    def truth(self) -> tuple:
        with self.lock:
            self.advance()
            sx, sy, syaw = self.start
            return (sx + math.cos(syaw) * self.x - math.sin(syaw) * self.y, sy + math.sin(syaw) * self.x + math.cos(syaw) * self.y, syaw + self.yaw)

    def robot(self, method: str, params: dict):
        if method == "hello":
            return {"name": "stub-connector", "version": "0", "protocol": 1}
        if method == "robot.move":
            with self.lock:
                self.advance()
                self.cmd, self.cmd_at = (float(params["vx"]), float(params["vyaw"])), time.monotonic()
                self.moved += self.cmd != (0.0, 0.0)
            return {}
        if method == "robot.state":
            return self.state()
        return {}

    def model(self, method: str, params: dict):
        if method == "hello":
            return {"name": "outpost-perception", "version": "0", "contract": 2, "labels": ["red_cube", "green_cube"]}
        if method == "perception.info":
            return {"period_s": PERIOD_S, "range_m": 4.0, "max_answer_age_s": 2.0, "segment": "vision.point", "budget": None}
        if method == "perception.detect":
            return {**self.now, "wall_ns": time.time_ns()}
        if method == "perception.pace":
            self.paces.append((params["moving"], self.cmd != (0.0, 0.0)))
            return {"moving": params["moving"]}
        raise jsonrpc.UnknownMethod(method)

    def visited(self) -> list:
        """The kinds the robot has stood in front of."""
        self.been |= {k for k, x, y in self.cubes if math.dist(self.truth()[:2], (x, y)) < STAND_M + 0.2}
        return sorted(self.been)

    def hidden(self, a: tuple, b: tuple) -> bool:
        if self.walls is None:
            return False
        rows, (ox, oy) = self.walls
        n = int(math.dist(a, b) / 0.02) + 1
        return any(rows[int((a[1] + (b[1] - a[1]) * k / n - oy) / 0.05)][int((a[0] + (b[0] - a[0]) * k / n - ox) / 0.05)] == "#" for k in range(n))

    def see(self) -> None:
        while not self.stop.wait(PERIOD_S):
            captured, (x, y, yaw) = time.time_ns(), self.truth()
            seen = []
            for kind, cx, cy in list(self.cubes):
                ahead, left = math.cos(yaw) * (cx - x) + math.sin(yaw) * (cy - y), -math.sin(yaw) * (cx - x) + math.cos(yaw) * (cy - y)
                r = math.hypot(ahead, left)
                if abs(math.atan2(left, ahead)) < HALF_FIELD and not self.hidden((x, y), (cx, cy)):
                    seen.append({"kind": kind, "x": ahead, "y": left, "radius": 0.05, "z0": 0.0, "z1": 0.1, "range_m": r, "confidence": 0.5, "source": "perception:stand-in",
                                 "evidence": {"ranged_by": "ground_plane" if r > 4.0 or r < 0.8 else "depth"}})
            time.sleep(AGE_S - PERIOD_S)
            with self.lock:
                self.n += 1
                row = {"seq": self.n, "status": "answer", "final": False, "captured_at_ns": captured, "answered_at_ns": time.time_ns(), "detections": seen, "dropped": []}
                self.now = {**row, **(self.script(self, self.n, seen) or {})} if self.script else row


SILENT = {"status": "unavailable", "captured_at_ns": None, "detections": []}
w = World()
wall = write_map(tmp / "map", ["#" * 120] + ["#" + "." * 118 + "#"] * 118 + ["#" * 120], 0.05, (-3.0, -3.0))
MAP = {"path": str(wall), "sha256": gridfile.read(wall).sha256, "source": "scene", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}
srv = NavServer(w.paths, tmp / "data", tmp / "out", "unmapped", "seen-test", "sim", kit_profile())
ids = iter(range(1, 100))


def spec(start=(0.0, 0.0, 0.0), minutes=1.0, map=MAP, seed=None, **params) -> dict:
    return {**({"seed": seed} if seed else {}), "kind": "go_to_object", "params": {k: v for k, v in {"kind": "red cube", "via": "perception", **params}.items() if v is not None}, "budget": {"minutes": minutes}, "map": map,
            "start_pose": dict(zip(("x", "y", "yaw"), start)), "goal_run": {"id": next(ids), "name": "seen"}}


def run(cubes, script=None, seconds=75.0, **kw) -> tuple:
    """(the goal's last status, the run's rows, where the robot really stands)."""
    s = spec(**kw)
    w.reset(tuple(s["start_pose"].values()))        # first: a script that counts must not see the last goal's pose
    w.cubes, w.script = list(cubes), script
    answer = srv.call("goal.start", s)
    if "run_key" not in answer:
        return {"state": "not started", "reason": str(answer), "result": None}, [], w.truth()
    end = time.monotonic() + seconds
    while srv.run.state not in ENDS and time.monotonic() < end:
        time.sleep(0.05)
    rows = [json.loads(line) for line in (srv.run.out / "ticks.jsonl").read_text().splitlines()]
    told = [{k: v for k, v in q.items() if k not in ("decision", "object")} for q in rows if q.get("event") in ("look_round", "target", "target_failed", "found", "no_survey_turn", "stop", "camera_failed", "anomaly")]
    if srv.run.state not in ENDS:
        print("FAIL a goal did not end in its time:", srv.run.state, told[-8:], flush=True)
        failures.append("a goal did not end in its time")
        srv.call("goal.cancel", {})
        while srv.run.state not in ENDS and time.monotonic() < end + 10:
            time.sleep(0.05)
    return srv.call("goal.status", {}), rows, w.truth()


def off(pose, at) -> float:
    return math.dist(pose[:2], at)


# the cube is behind the robot, another colour in front
got, rows, pose = run([("green_cube", 1.2, 0.0), ("red_cube", -1.2, 0.3)])
r = got["result"] or {}
check("the robot looks round, finds the red cube behind it and reaches it, not the green one in front", got["state"] == "reached" and r["object"]["kind"] == "red_cube" and off((r["object"]["x"], r["object"]["y"]), (-1.2, 0.3)) < 0.08, got)
check("... and really stands there, a stand's distance from its side and facing it", STAND_M - 0.1 < off(pose, (-1.2, 0.3)) < STAND_M + 0.25
      and abs(math.remainder(math.atan2(0.3 - pose[1], -1.2 - pose[0]) - pose[2], 2 * math.pi)) < math.radians(25), pose)
looks = [q for q in rows if q.get("event") == "look_round"]
told = [m for m, _ in w.paces]
check("the vision process hears when it drives and when it stands to look, in turns, and at the end that it stands", told[:1] == [True] and told[-1:] == [False] and all(a != b for a, b in zip(told, told[1:]))
      and len(told) >= 4, w.paces)
check("... and never that it stands while it is told to move", all(not driving for moving, driving in w.paces if not moving), w.paces)
check("each heading it looked along is in the run, and it stopped looking once the cube was confirmed", 2 <= len(looks) < 6 and all("heading_deg" in q for q in looks), looks)
check("the result says the cube was seen again after the robot arrived, and no other of its kind was known", r.get("seen_on_arrival") is True and r.get("candidates") == [], r)

# the first run in the simulator (2026-12-27): the turn that ends the approach coasted past the cube, out of the camera's field, and a cube 0.4 m away was reported gone
w.lag_s = 0.14
got, rows, pose = run([("red_cube", 0.8, -0.3)])
bearing = math.remainder(math.atan2(-0.3 - pose[1], 0.8 - pose[0]) - pose[2], 2 * math.pi)
check("a robot that coasts after a turn still ends facing the cube, well inside the camera's field, and sees it there", got["state"] == "reached" and abs(bearing) < math.radians(15), (got["state"], got["reason"], round(math.degrees(bearing), 1)))
got, rows, pose = run([("green_cube", 1.2, 0.0)])
looks = [q["heading_deg"] for q in rows if q.get("event") == "look_round"]
check("... and its look round leaves no gap: each heading within 10 degrees of a camera's field from the last", len(looks) == 6 and all(abs((b - a + 180) % 360 - 180 - 60) <= 10 for a, b in zip(looks, looks[1:])), looks)
w.lag_s = 0.0

# two red cubes: the nearest when the target is chosen, kept to the end, the other named
got, rows, pose = run([("red_cube", 1.0, 0.25), ("red_cube", 2.0, -0.5)])
r = got["result"] or {}
check("of two it takes the nearer and keeps it", got["state"] == "reached" and off(pose, (1.0, 0.25)) < off(pose, (2.0, -0.5)) and len([q for q in rows if q.get("event") == "target"]) == 1, (got["state"], got["reason"], pose))
check("... and names the other", len(r.get("candidates", [])) == 1 and off((r["candidates"][0]["x"], r["candidates"][0]["y"]), (2.0, -0.5)) < 0.1, r)

# not there
got, rows, pose = run([("green_cube", 1.2, 0.0)])
check("no red cube: not_found after the whole round, though a green one was seen", got["state"] == "not_found" and len([q for q in rows if q.get("event") == "look_round"]) == 6 and "red cube" in got["reason"], got)
got, rows, pose = run([("red_cube", 5.0, 0.0)])
check("one seen only beyond the camera's range is a direction, not a place: not_found, and the reason says it was seen that way", got["state"] == "not_found" and "too far" in got["reason"], got)

# a model that misses one time in five
got, rows, pose = run([("red_cube", 1.2, 0.0)], lambda world, n, seen: {"detections": []} if n % 5 == 0 else None)
check("a model that says nothing one time in five does not cost the goal", got["state"] == "reached", (got["state"], got["reason"]))



# the paid runs of 2026-12-27: the model said nothing of a cube in plain view, and the robot turned away for good
def first_pass(says):
    """Until the robot has looked at the cube and turned its back on it, answer k that would hold it is what `says(k)` allows; after that the model sees as well as any."""
    span = {"n": 0, "over": False}

    def script(world, n, seen):
        if n < 2:           # taken before the robot was put at its start
            return {"detections": []}
        x, y, yaw = world.truth()
        _, cx, cy = world.cubes[0]
        span["over"] = span["over"] or span["n"] > 0 and abs(math.remainder(math.atan2(cy - y, cx - x) - yaw, 2 * math.pi)) > math.radians(90)
        if span["over"] or not seen:
            return None
        span["n"] += 1
        return None if says(span["n"]) else {"detections": []}
    return script


got, rows, pose = run([("red_cube", -1.2, 0.3)], first_pass(lambda k: False))
check("a cube the model missed on the first round is looked for once more and reached (blue-cube-2)", got["state"] == "reached" and off(pose, (-1.2, 0.3)) < STAND_M + 0.25, (got["state"], got["reason"]))
got, rows, pose = run([("red_cube", -1.2, 0.3)], first_pass(lambda k: k in (1, 3)))
again = [q for q in rows if q.get("event") == "look_again"]
check("one seen twice and not confirmed is looked at again first of all, and reached (yellow-cube-2)", got["state"] == "reached" and len(again) == 1, (got["state"], got["reason"], again))

# a model that stops
got, rows, pose = run([("red_cube", 1.2, 0.0)], lambda world, n, seen: {**SILENT, "reason": "goal_cap", "final": True})
check("the calls are spent and nothing is confirmed: failed, perception_over_budget", got["state"] == "failed" and got["reason"].startswith("perception_over_budget"), got)
for why, code in (("mission_budget", "perception_mission_budget"), ("over_budget", "perception_key_budget")):
    got, rows, pose = run([("red_cube", 1.2, 0.0)], lambda world, n, seen, why=why: {**SILENT, "reason": why, "final": True})
    check(f"whose limit it was is said: {why} is {code}", got["state"] == "failed" and got["reason"].startswith(code + ": "), got)
got, rows, pose = run([("red_cube", 1.2, 0.0)], lambda world, n, seen: {**SILENT, "reason": "timeout"}, minutes=0.1)
check("a model that never answers is not an empty room: failed, never not_found", got["state"] == "failed" and got["reason"].startswith("perception_timeout"), got)


# moved while the robot drives
def taken(to):
    def script(world, n, seen):
        if world.cubes and world.cubes[0][1] == 1.5 and off(world.truth(), (0.0, 0.0)) > 0.3:
            world.cubes[:] = to
        return None
    return script


got, rows, pose = run([("red_cube", 1.5, 0.0)], taken([]))
check("the cube is taken away on the way: failed, target_not_where_it_was", got["state"] == "failed" and got["reason"].startswith("target_not_where_it_was"), got)
got, rows, pose = run([("red_cube", 1.5, 0.0)], taken([("red_cube", 2.2, 0.4)]))
check("... moved to where the robot sees it on its way: the second target, once, is reached", got["state"] == "reached" and off(pose, (2.2, 0.4)) < STAND_M + 0.25
      and len([q for q in rows if q.get("event") == "target"]) == 2, (got["state"], got["reason"], pose))
got, rows, pose = run([("red_cube", 1.5, 0.0)], taken([("red_cube", 1.5, 1.2)]))
check("... moved out of its sight: failed, and it does not look round again (D2: one round, from the start)", got["state"] == "failed" and got["reason"].startswith("target_not_where_it_was"), got)

# two rooms with a doorway between them (RFC-0061): the cube is in the other one
def two_rooms() -> list:
    """6 m by 3 m, a wall across at x = 1 with a doorway 1 m wide at its upper end; the rows from the lowest y."""
    rows = [["#" if x in (0, 119) or y in (0, 59) or (x in (79, 80) and y < 38) else "." for x in range(120)] for y in range(60)]
    return ["".join(r) for r in rows]


rooms = two_rooms()
other = write_map(tmp / "rooms", rooms[::-1], 0.05, (-3.0, -1.5))
ROOMS = {"path": str(other), "sha256": gridfile.read(other).sha256, "source": "scene", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}
w.walls = (rooms, (-3.0, -1.5))
got, rows, pose = run([("red_cube", 2.2, -0.9)], map=ROOMS, minutes=2.0, seconds=130.0)
check("without `search` a cube in the other room is not_found, as before, and the robot has not driven off", got["state"] == "not_found" and off(pose, (0.0, 0.0)) < 0.1, (got["state"], got["reason"], pose))
got, rows, pose = run([("red_cube", 2.2, -0.9)], map=ROOMS, minutes=2.0, seconds=130.0, search=True)
legs = [q for q in rows if q.get("event") == "search"]
check("with it the robot goes on into the other room, finds the cube and reaches it", got["state"] == "reached" and off(pose, (2.2, -0.9)) < STAND_M + 0.25 and 1 <= len(legs) <= 4, (got["state"], got["reason"], pose, len(legs)))
told = got["progress"]
check("the goal's progress says what floor each answered picture covered, inside the walls, and the objects it confirmed (contract 1.14)",
      len(told["looks"]) >= 2 and all(len(p) == 14 and all(-3.0 <= x <= 3.0 and -1.5 <= y <= 1.5 for x, y in p) for p in told["looks"])
      and any(o["kind"] == "red_cube" and off((o["x"], o["y"]), (2.2, -0.9)) < 0.3 for o in told["seen_objects"]), (len(told.get("looks", [])), told.get("seen_objects")))
raw = {"res_m": 0.05, "origin": (-3.0, -1.5), "width": 120, "height": 60, "cells": "".join(rooms)}
check("a look at a wall ends at the wall, and one through the doorway goes on", max(x for x, _ in outline(raw, (0.0, -0.5, 0.0), 0.3, 2.5)) < 1.0 < max(x for x, _ in outline(raw, (0.0, 0.9, 0.0), 0.3, 2.5)))
got, rows, pose = run([("green_cube", 2.2, -0.9)], map=ROOMS, minutes=2.0, seconds=130.0, search=True)
legs = [q for q in rows if q.get("event") == "search"]
share = int(got["reason"].split("saw ")[1].split("%")[0]) if "saw " in (got["reason"] or "") else 0
check("one that is nowhere is not_found after both rooms, and the reason says how much of the floor was seen", got["state"] == "not_found" and share >= 90 and len(legs) >= 1, (got["state"], got["reason"], len(legs)))

# several kinds in one search (contract 1.15): one tour, an object of any of them kept and driven up to, the floor already seen not looked at again
def several(cubes, *kinds, **kw):
    return run(cubes, map=ROOMS, minutes=3.0, seconds=190.0, kind=None, kinds=list(kinds), search=True, **kw)


got, rows, pose = several([("green_cube", -1.5, 0.3), ("red_cube", 2.2, -0.9)], "red cube", "green cube")
r = got["result"] or {}
there = {f["object"]["kind"]: (f["object"]["x"], f["object"]["y"]) for f in r.get("found", [])}
check("two kinds in two rooms: one goal finds both, goes up to each and ends reached", got["state"] == "reached" and r.get("missing") == [] and set(there) == {"red_cube", "green_cube"}
      and off(there["green_cube"], (-1.5, 0.3)) < 0.3 and off(there["red_cube"], (2.2, -0.9)) < 0.3, (got["state"], got["reason"], r))
check("... the near one first, and it stands at the last", [f["object"]["kind"] for f in r.get("found", [])] == ["green_cube", "red_cube"] and off(pose, (2.2, -0.9)) < STAND_M + 0.25, (there, pose))
got, rows, pose = several([("green_cube", 0.2, 0.5), ("red_cube", 0.2, -0.6)], "red cube", "green cube", start=(-1.5, 0.0, 0.0))
looks = [q for q in rows if q.get("event") in ("look_round", "look_again")]
check("both in view from the start: the second is kept while it drives to the first, and nothing is searched again", got["state"] == "reached" and not [q for q in rows if q.get("event") == "search"] and len(looks) <= 6,
      (got["state"], got["reason"], len(looks)))
got, rows, pose = several([("green_cube", -1.5, 0.3)], "red cube", "green cube")
r = got["result"] or {}
check("one of two is nowhere: not_found after the whole tour, with the one it found, the one it did not and the share of the floor", got["state"] == "not_found" and [f["object"]["kind"] for f in r.get("found", [])] == ["green_cube"]
      and r.get("missing") == ["red_cube"] and r.get("seen_share", 0) >= 0.9 and "red cube" in got["reason"] and "green" not in got["reason"], (got["state"], got["reason"], r))
at_green = []


def spent(world, n, seen):
    """The calls end 3 s after the robot came to the green cube: it has been looked at again by then, and the tour has gone on."""
    if world.visited() == ["green_cube"]:
        at_green.append(n)
    return {"status": "unavailable", "reason": "goal_cap", "final": True, "captured_at_ns": None, "detections": []} if at_green and n > at_green[0] + 15 else None


got, rows, pose = several([("green_cube", -1.5, 0.3)], "red cube", "green cube", script=spent)
r = got["result"] or {}
check("the calls run out on the tour: failed, never not_found, and what it found is still told", got["state"] == "failed" and got["reason"].startswith("perception_over_budget") and [f["object"]["kind"] for f in r.get("found", [])] == ["green_cube"]
      and r.get("missing") == ["red_cube"], (got["state"], got["reason"], r))
GHOST = {"kind": "red_cube", "x": 1.0, "y": 0.0, "radius": 0.05, "z0": 0.0, "z1": 0.1, "range_m": 1.0, "confidence": 0.5, "source": "perception:stand-in", "evidence": {"ranged_by": "depth"}}
got, rows, pose = several([("green_cube", -1.5, 0.3), ("red_cube", 2.2, -0.9)], "red cube", "green cube", script=lambda w, n, seen: None if w.moved else {"detections": seen + [GHOST]})
r = got["result"] or {}
check("a cube the model made up costs the drive to it, not the tour: both real ones are still found", got["state"] == "reached" and len(r.get("found", [])) == 2 and [q for q in rows if q.get("event") == "target_failed"], (got["state"], got["reason"], r))
late = []


def misplaced(world, n, seen):
    """The first three answers in front of the green cube have it 0.25 m behind where it stands (its foot was out of the picture, 2026-12-29); those after are right."""
    if "green_cube" in world.visited():
        late.append(n)
    if late and n < late[0] + 12:
        return {"detections": [{**d, "x": d["x"] + 0.25} if d["kind"] == "green_cube" else d for d in seen]}
    return None


got, rows, pose = several([("green_cube", -1.5, 0.3), ("red_cube", 2.2, -0.9)], "red cube", "green cube", script=misplaced)
r = got["result"] or {}
looks = [q["answers"] for q in rows if q.get("event") in ("look_round", "look_again")]
check("an object misplaced on arrival and then seen again where it was is gone to once more, and both are found", got["state"] == "reached" and len(r.get("found", [])) == 2
      and [q for q in rows if q.get("event") == "target_failed"], (got["state"], got["reason"], r, looks))


def never_sure(world, n, seen):
    """A red cube in every picture ahead, each time somewhere else: never three at one place."""
    return {"detections": seen + [{**GHOST, "x": 0.8 + 0.35 * (n % 7), "y": 0.3 * (n % 5) - 0.6}]} if len(world.paces) < 12 else None


got, rows, pose = several([("green_cube", -1.5, 0.3)], "red cube", "green cube", script=never_sure)
looks = [q["answers"] for q in rows if q.get("event") in ("look_round", "look_again")]
check("sightings that never agree do not hold the robot at one heading", looks and max(looks) <= 8, (got["state"], got["reason"], looks))
got, rows, pose = several([], "red cube", "purple cube")
check("a kind the robot does not know is said before a step is taken", got["state"] == "not_found" and "purple cube" in got["reason"] and w.moved == 0, (got["state"], got["reason"], w.moved))
w.walls = None

# what the site remembers (RFC-0065 M1): the search is told of the goal's own kinds, and a remembered thing is a place to look, never a find
def known(oid, kind, x, y) -> dict:
    return {"id": oid, "kind": kind, "x": x, "y": y, "n": 5, "confirmed": True, "confidence": 0.9, "label": None, "parts": [[x, y, 0.05, 0.05, 0.0, 0.0, 0.1]]}


SITE = {"areas": [], "objects": [known("obj-7", "red_cube", 1.2, 0.0), known("obj-8", "green_cube", 0.0, 1.2), known("obj-9", "sofa", 2.0, 2.0)]}
got, rows, pose = run([], seed=SITE)
told = [q for q in rows if q.get("event") == "remembered"]
check("a camera search is told where the site last had its kind, a coloured cube included, and of no other kind", [[(o["id"], o["kind"], o["x"], o["y"]) for o in q["objects"]] for q in told] == [[("obj-7", "red_cube", 1.2, 0.0)]], told)
check("... and a remembered cube that is not there is never found: not_found, and it is not among the goal's objects", got["state"] == "not_found" and not srv.run.nav.semantic.confirmed(), (got["state"], got["reason"]))
got, rows, pose = run([("red_cube", 1.2, 0.0)], seed=SITE)
check("... one that is there is found by this run's own pictures", got["state"] == "reached" and got["result"]["object"]["seed"] is None, (got["state"], got["reason"], got["result"]))
got, rows, pose = run([("red_cube", 1.2, 0.0)])
check("... and a site that remembers nothing says nothing", got["state"] == "reached" and not [q for q in rows if q.get("event") == "remembered"], got["state"])

# ... and it looks there first (RFC-0065 M2), when the goal may search
def recall(cubes, *places, seconds=130.0, **kw) -> tuple:
    return run(cubes, map=ROOMS, minutes=2.0, seconds=seconds, search=True, seed={"areas": [], "objects": [{**known(f"obj-{n}", kind, x, y), "last_seen": seen} for n, (kind, x, y, seen) in enumerate(places)]}, **kw)


def events(rows, *names) -> list:
    return [q["event"] for q in rows if q.get("event") in names]


w.walls = (rooms, (-3.0, -1.5))
got, rows, pose = recall([("red_cube", 2.2, -0.9)], ("red_cube", 2.2, -0.9, 100.0))
check("a cube remembered in the other room is driven to at once: found with no look round and no search", got["state"] == "reached" and off(pose, (2.2, -0.9)) < STAND_M + 0.25
      and events(rows, "look_round", "look_again", "search") == [], (got["state"], got["reason"], pose, events(rows, "look_first", "looked_first", "look_round", "search")))
got, rows, pose = recall([("red_cube", -1.5, 0.3)], ("red_cube", 2.2, -0.9, 100.0))
stood = [q["to"] for q in rows if q.get("event") == "look_first" and q["to"]]
check("one that was moved: two looks from two places at most, then the search finds it where it is now", got["state"] == "reached" and off(pose, (-1.5, 0.3)) < STAND_M + 0.25 and 1 <= len(stood) <= 2
      and (len(stood) < 2 or off(stood[0], stood[1]) >= 0.45) and "look_round" in events(rows, "look_round"), (got["state"], got["reason"], pose, stood))
got, rows, pose = recall([], ("red_cube", 2.2, -0.9, 100.0))
share = int(got["reason"].split("saw ")[1].split("%")[0]) if "saw " in (got["reason"] or "") else 0
check("one that is nowhere is still not_found, after all the floor was looked at", got["state"] == "not_found" and share >= 90, (got["state"], got["reason"]))
got, rows, pose = recall([("red_cube", -1.5, 0.3)], ("red_cube", 5.0, 5.0, 100.0))
check("a place that cannot be looked at costs no drive and ends nothing", got["state"] == "reached" and [q["to"] for q in rows if q.get("event") == "look_first"] == [None], (got["state"], got["reason"]))
got, rows, pose = recall([("red_cube", 2.2, -0.9)], ("red_cube", 2.2, 0.9, 50.0), ("red_cube", 2.2, -0.9, 100.0))
check("of two places out of sight the latest seen is looked at first", got["state"] == "reached" and [q["object"] for q in rows if q.get("event") == "look_first"][:1] == ["obj-1"], (got["state"], got["reason"]))
got, rows, pose = recall([("green_cube", -1.5, 0.3), ("red_cube", 2.2, -0.9)], ("red_cube", 2.2, -0.9, 100.0), ("green_cube", -1.5, 0.3, 50.0), kind=None, kinds=["red cube", "green cube"], seconds=190.0)
check("two kinds, both remembered: the one in view first, then the other, and nothing is searched", got["state"] == "reached" and [f["object"]["kind"] for f in got["result"]["found"]] == ["green_cube", "red_cube"]
      and events(rows, "look_round", "search") == [], (got["state"], got["reason"], events(rows, "look_first", "look_round", "search")))
w.walls = None

# only an area is to be searched, and the cube stands in plain view outside it (bench sentence 15, 2026-12-28: the robot stood still, looking at it, until the calls were spent)
def in_area(outline, **kw):
    return run(**kw, seed={"areas": [{"id": "a", "name": "the far end", "outline": outline}], "objects": []}, area="a")


got, rows, pose = in_area([[-2.9, -2.9], [-0.5, -2.9], [-0.5, 2.9], [-2.9, 2.9]], cubes=[("red_cube", 1.2, 0.0)], minutes=0.5)
looks = [q["answers"] for q in rows if q.get("event") == "look_round"]
check("a cube seen outside the area to be searched does not hold the robot: no heading takes more than three answers, and it says not_found", got["state"] == "not_found" and len(looks) == 6 and max(looks) <= 3,
      (got["state"], got["reason"], looks))
got, rows, pose = in_area([[0.5, -2.9], [2.9, -2.9], [2.9, 2.9], [0.5, 2.9]], cubes=[("red_cube", 1.2, 0.0)])
check("... and one inside it is found and reached as ever", got["state"] == "reached", (got["state"], got["reason"]))

# the calls run out on the way: once the robot has left the place it started from (by a count of answers, a slow machine spent them before it had)
w.walls = (rooms, (-3.0, -1.5))
got, rows, pose = run([("green_cube", 2.2, -0.9)], lambda world, n, seen: {**SILENT, "reason": "goal_cap", "final": True} if math.hypot(world.x, world.y) > 0.5 else None, map=ROOMS, minutes=2.0, seconds=130.0, search=True)
check("a search whose calls are spent failed, and says from how many places it looked and how much floor it saw", got["state"] == "failed" and got["reason"].startswith("perception_over_budget")
      and "% of the floor" in got["reason"], (got["state"], got["reason"]))
w.walls = None

# a door found shut on the way (office-red, 2026-12-27: `95 % seen` of an apartment whose cube stood behind a door the robot could not pass)
v = Viewpoints({"res_m": 0.05, "origin": (-3.0, -1.5), "width": 120, "height": 60, "cells": "".join(rooms)}, 3.0, 0.2)
free = CostGrid.from_map_grid({"res_m": 0.05, "origin": (-3.0, -1.5), "width": 120, "height": 60, "cells": "".join(rooms)}, lethal_m=0.15, inflate_m=0.25)
v.next(free, (0.0, 0.0))
v.seen |= v.view((0.0, 0.0)) | v.view((-2.0, 0.0)) | v.view((0.5, 1.0))
before = v.share()
v.next(free.with_points([(1.0, y / 10) for y in range(4, 15)]), (0.0, 0.0))
check("a door that shuts during a search does not make the room behind it count as seen", before < 0.95 and v.share() <= before + 1e-9, (before, v.share()))

# a narrow doorway, and an echo in it (sentences 8 and 9, 2026-12-28: one stray echo of the wall's end closed the office's open door, and the search gave the room up)
narrow = [["#" if x in (0, 119) or y in (0, 59) or (x in (79, 80) and not 25 <= y < 36) else "." for x in range(120)] for y in range(60)]
narrow = ["".join(r) for r in narrow]
door = write_map(tmp / "narrow", narrow[::-1], 0.05, (-3.0, -1.5))
NARROW = {"path": str(door), "sha256": gridfile.read(door).sha256, "source": "scene", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}
echoes = []


def stray(pose: tuple) -> float | None:
    """One echo from the middle of the open doorway, the first time the robot faces it from near."""
    ahead = 1.0 - pose[0]
    if echoes or not 0.4 < ahead < 0.6 or abs(pose[1] + math.tan(pose[2]) * ahead - 0.02) > 0.08 or abs(math.remainder(pose[2], math.tau)) > 0.3:
        return None
    echoes.append(pose)
    return ahead


def shut(pose: tuple) -> float | None:
    """A door shut across the doorway, which the map does not have."""
    ahead, yaw = 1.0 - pose[0], math.remainder(pose[2], math.tau)
    return ahead / math.cos(yaw) if abs(yaw) < 1.2 and 0.0 < ahead and abs(pose[1] + math.tan(yaw) * ahead - 0.02) < 0.27 else None


w.walls, w.echo = (narrow, (-3.0, -1.5)), stray
got, rows, pose = run([("red_cube", 2.2, -0.9)], map=NARROW, minutes=2.0, seconds=130.0, search=True)
again = [q for q in rows if q.get("event") == "second_look"]
check("one stray echo in an open doorway does not cost the room behind it: the robot looks again, goes through and reaches the cube", got["state"] == "reached" and len(echoes) == 1 and len(again) == 1,
      (got["state"], got["reason"], pose, echoes, len(again)))
w.echo = shut
got, rows, pose = run([("green_cube", 2.2, -0.9)], map=NARROW, minutes=2.0, seconds=130.0, search=True)
again = [q for q in rows if q.get("event") == "second_look"]
check("a door that is shut stays shut: the robot stops before it, looks again at most once, and gives the room up", got["state"] == "not_found" and pose[0] < 0.95 and len(again) <= 1,
      (got["state"], got["reason"], pose, len(again)))
w.walls = w.echo = None

# the box it goes to is nearer than the camera put it (2026-12-30, the box searches): its own echo stood on the chosen place, and a box found and in plain view was given up, "no path on the map"
FACE_M, SENSOR_X = 0.05, 0.086


def echo_of(at: tuple):
    """What the range sensor reads of the box at `at`: the nearest point of its outline in the cone."""
    def reads(pose: tuple) -> float | None:
        x, y, yaw = pose[0] + SENSOR_X * math.cos(pose[2]), pose[1] + SENSOR_X * math.sin(pose[2]), pose[2]
        side = [k * FACE_M / 5 for k in range(-5, 6)]
        edge = [(at[0] + a, at[1] + b) for a in side for b in side if max(abs(a), abs(b)) > FACE_M - 0.001]
        return min((math.dist((x, y), q) for q in edge if abs(math.remainder(math.atan2(q[1] - y, q[0] - x) - yaw, math.tau)) <= math.radians(15)), default=None)
    return reads


def farther(by: float):
    """A camera that puts everything `by` metres beyond where it is."""
    def script(world, n, seen):
        return {"detections": [{**d, "x": d["x"] * (1 + by / math.hypot(d["x"], d["y"])), "y": d["y"] * (1 + by / math.hypot(d["x"], d["y"])), "range_m": d["range_m"] + by} for d in seen]}
    return script


for name, box, start in (("straight ahead", (2.0, 0.0), (0.0, 0.0, 0.0)), ("off to the side", (1.6, 1.0), (0.0, 0.0, 0.0))):
    w.echo = echo_of(box)
    got, rows, pose = run([("red_cube", *box)], farther(0.11), start=start)
    lost = [q.get("why") for q in rows if q.get("event") in ("target_failed", "no_survey_turn")]
    check(f"a box nearer than the camera put it, {name}, is reached all the same", got["state"] == "reached" and not lost, (got["state"], got["reason"], pose, lost))
    check(f"... and the robot keeps clear of it ({name})", off(pose, box) > FACE_M + 0.11, (off(pose, box), pose))
w.echo = None

# out of the goal's hands
w.cubes, w.script = [], None
w.reset((0.0, 0.0, 0.0))
srv.call("goal.start", spec())
time.sleep(1.0)
srv.call("goal.cancel", {})
t0 = time.monotonic()
while srv.run.state not in ENDS and time.monotonic() - t0 < 10:
    time.sleep(0.02)
check("a cancel ends the looking within 2 s", srv.run.state == "cancelled" and time.monotonic() - t0 < 2.0, (srv.run.state, srv.run.reason, time.monotonic() - t0))

# refused before anything is leased
def refused(server, s) -> tuple:
    w.calls.clear()
    e = server.call("goal.start", s).get("error") or {}
    return e.get("code"), "gate.acquire" in w.calls

blind = NavServer({k: v for k, v in w.paths.items() if k != "perception"}, tmp / "data", tmp / "out", "unmapped", "seen-test", "sim", kit_profile())
check("a navigator with no perception link refuses it: no_perception", refused(blind, spec()) == ("no_perception", False), refused(blind, spec()))
check("with no map there is nothing to keep it off the walls: refused", refused(srv, spec(map=None)) == ("bad_map", False), refused(srv, spec(map=None)))
s = spec()
del s["start_pose"]
check("a map with no start pose is refused as ever", refused(srv, s) == ("map_needs_start_pose", False), refused(srv, s))
s = spec()
del s["params"]["via"]
check("without `via` it is the camera's goal: no_camera, and with a camera the given map is still refused", refused(srv, s)[0] == "no_camera")
got, rows, pose = run([("red_cube", 1.2, 0.0)], kind="blue sofa")
check("a kind the profile's vocabulary has not is not_found, with no step taken", got["state"] == "not_found" and w.moved == 0, (got, w.moved))
none = NavServer(w.paths, tmp / "data", tmp / "out", "unmapped", "seen-test", "sim", kit_profile(limits=False))
e = none.call("goal.start", spec()).get("error") or {}
check("a profile with no object limits cannot start it, and says so", e.get("code") == "start_failed" and "no limits" in e.get("message", ""), e)

# a thing the goal names and the profile does not list (RFC-0061 S5), for a robot whose recogniser says `any_name`: ev3-base-oak's does not, and is refused above
p = json.loads(kit_profile().read_text())
next(r for r in p["variants"]["sim"]["capabilities"]["recognisers"] if r.get("interface") == "perception")["any_name"] = True
(tmp / "any-name.json").write_text(json.dumps(p))
listed, srv = srv, NavServer(w.paths, tmp / "data-any", tmp / "out-any", "unmapped", "seen-test", "sim", tmp / "any-name.json")
w.walls = None
got, rows, pose = run([("red_cube", 1.2, 0.0), ("red_ball", -1.2, 0.3)], kind="Red ball")
r = got["result"] or {}
check("a thing outside the profile's list is looked for by its name and reached, not the listed cube in front", got["state"] == "reached" and r["object"]["kind"] == "red_ball" and off(pose, (-1.2, 0.3)) < STAND_M + 0.25, (got["state"], got["reason"], r))
got, rows, pose = run([("red_cube", 1.2, 0.0)], kind="red ball")
check("... and when it is not there the cube is not taken for it", got["state"] == "not_found" and "red ball" in got["reason"], got)
srv = listed

# a point goal does not open the link
w.reset((0.0, 0.0, 0.0))
before = w.links
s = {**spec(), "kind": "point", "params": {"x": 0.5, "y": 0.0}}
srv.call("goal.start", s)
t0 = time.monotonic()
while srv.run.state not in ENDS and time.monotonic() - t0 < 30:
    time.sleep(0.05)
check("a point goal on the same navigator is as it was: reached, the perception socket never opened", srv.run.state == "reached" and w.links == before and srv.run.nav.semantic is None, (srv.run.state, srv.run.reason, w.links - before))

w.stop.set()
finish("GO TO SEEN")
