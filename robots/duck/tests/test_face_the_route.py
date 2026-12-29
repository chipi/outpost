"""After a reflex stop the duck faces its route before it walks again (2026-12-29: three stalls of 78 runs, ch25-s2 and ch26-s3). An
obstacle 0.22 m ahead and 0.09 to 0.12 m to the left, the route bending 14 degrees to the right past it with 0.138 m to spare: the
turn the stop asks for ended at once, 14 being within pivot_done_deg, so the duck walked straight on and was stopped again until the
15 s rule ended the leg. The follower, the walk and the reflex as they are, a flat world of points, no simulator.

    uv run python tests/test_face_the_route.py"""

import math
import sys
from pathlib import Path

from duck.plugins.duck_walk import DuckWalk
from navcore import follow, guards
from runfile.profile import load_profile

PROFILE = load_profile(Path(__file__).resolve().parents[1] / "profile.json", "sim")
LOCO, SENSOR = PROFILE.locomotion, PROFILE.sensors.tof8x8
HALF = PROFILE.footprint.radius_m + SENSOR.reflex_margin_m
# as recorded (ch25-s2, 2026-12-29, the turning fix's comparison, repeat 11, the side with the fix), from the duck: ahead, left
OBSTACLE = [(0.19, 0.12), (0.21, 0.17), (0.22, 0.12), (0.22, 0.14), (0.22, 0.16), (0.25, 0.09)]
ROUTE = [(0.0, 0.0), (0.16, -0.04), (0.31, -0.08), (0.45, -0.09), (0.73, -0.07), (0.9, 0.05), (1.18, 0.07)]
FAILED = []


def check(what, ok, got=None):
    print(("PASS " if ok else "FAIL ") + what + ("" if ok else f": {got}"))
    if not ok:
        FAILED.append(what)


def block(pose, points):
    """The nearest obstacle in the corridor straight ahead, as the sensor reports it."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    rel = [((x - pose[0]) * c + (y - pose[1]) * s, -(x - pose[0]) * s + (y - pose[1]) * c) for x, y in points]
    return min((a for a, left in rel if a > 0 and abs(left) <= HALF), default=None)


def drive(route, points, seconds=15.0, dt=0.1):
    """(stops, the pose at the end): the navigator's order each tick: follow, the stop's turn, the reflex."""
    walker, st, pose, stops, now = DuckWalk(PROFILE), follow.FollowState(), (0.0, 0.0, 0.0), 0, 0.0
    while now < seconds and pose[0] < 0.4:
        ahead = block(pose, points)
        follow.faced(st, ahead, SENSOR.reflex_ahead_m)
        tw, _ = follow.step(route, pose, now, st, LOCO, walker, near=True, pivot_ok=True, close=True)
        if guards.reflex_stop(tw.vx, ahead, None, SENSOR.reflex_ahead_m, SENSOR.emergency_mm, HALF):
            stops += 1
            now += 3.4          # the stand after a stop, as recorded
            follow.face_route(st, now)
            continue
        yaw = pose[2] + 0.6 * tw.vyaw * dt
        pose = (pose[0] + tw.vx * dt * math.cos(yaw), pose[1] + tw.vx * dt * math.sin(yaw), yaw)
        now += dt
    return stops, pose


stops, end = drive(ROUTE, OBSTACLE)
check("the route bends past what stopped the duck: one stop, then it faces the route and walks on", stops == 1 and end[0] >= 0.4, (stops, end))
near = min(math.dist(end[:2], p) for p in OBSTACLE)
check("and it is not nearer the obstacle than its own radius", near > PROFILE.footprint.radius_m, near)
stops, end = drive([(0.0, 0.0), (0.2, 0.0), (0.5, 0.0), (1.0, 0.0)], [(0.22, -0.05), (0.22, 0.0), (0.22, 0.05)])
check("a route through an obstacle is still stopped every time, and never walked into", stops >= 3 and end[0] < 0.05, (stops, end))

walker, st = DuckWalk(PROFILE), follow.FollowState()
follow.face_route(st, 0.0)
follow.faced(st, None, SENSOR.reflex_ahead_m)
tw = walker.drive(math.radians(-14), 0.0, 0.1, st, True, True, True)
check("the way ahead clear again: the turn ends within pivot_done_deg, as before", not st.turning and tw.vx > 0, (st, tw))
st = follow.FollowState(turning=True, turn_started=0.0)
walker.drive(math.radians(-14), 0.0, 0.1, st, True, True, True)
check("a turn no stop asked for ends within pivot_done_deg, as before", not st.turning, st)
st = follow.FollowState()
follow.face_route(st, 0.0)
tw = walker.drive(math.radians(-14), 0.0, 0.1, st, True, False, True)
check("no room to turn on the spot: the turn ends within pivot_done_deg, so it asks for no turn that would be refused", not st.turning, (st, tw))
print("EXIT", "FAIL" if FAILED else "PASS")
sys.exit(bool(FAILED))
