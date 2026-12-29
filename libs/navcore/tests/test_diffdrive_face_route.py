"""After a safety stop a differential drive turns all the way to its route before it drives again (2026-12-29: nine camera-robot goals of 28
December stopped 40 to 83 times in place, about five times a second, and all nine failed). The turn the stop asks for ended pivot_done_deg
(30 degrees) short of the route, where the wide cone still heard the wall's end beside it; in all nine the cone was clear before the robot
faced the route. The follower, the drive and the reflex as they are, a wall's end as points, a cone of 15 degrees each side, no simulator.

    uv run python tests/test_diffdrive_face_route.py"""

import math

from navcore import follow, guards
from navcore.follow import FollowState
from navcore.plugins.diffdrive import DiffDrive

from support import check, finish, profile

AHEAD, MOUNT, HALF_CONE, EMERGENCY = 0.33, 0.086, math.radians(15.0), 150.0


def echo(pose, points):
    """The nearest point in the cone, from the sensor (m)."""
    sx, sy = pose[0] + MOUNT * math.cos(pose[2]), pose[1] + MOUNT * math.sin(pose[2])
    near = [math.dist((sx, sy), p) for p in points if abs(follow.wrap(math.atan2(p[1] - sy, p[0] - sx) - pose[2])) <= HALF_CONE]
    return min(near, default=None)


def drive(prof, bearing_deg, points, seconds=12.0, dt=0.1, pivot_ok=True):
    """(stops, the pose at the end) along a straight route at `bearing_deg` of the heading: the navigator's order each tick."""
    d, st, pose, stops, now = DiffDrive(prof), FollowState(), (0.0, 0.0, 0.0), 0, 0.0
    b = math.radians(bearing_deg)
    route = [(k * 0.1 * math.cos(b), k * 0.1 * math.sin(b)) for k in range(16)]
    while now < seconds and math.hypot(*pose[:2]) < 0.5:
        m = echo(pose, points)
        block = None if m is None else m + MOUNT
        follow.faced(st, block, AHEAD)
        tw, _ = follow.step(route, pose, now, st, prof.locomotion, d, near=True, pivot_ok=pivot_ok, close=True)
        now += dt
        if guards.reflex_stop(tw.vx, block, None if m is None else m * 1000, AHEAD, EMERGENCY, 0.11):
            stops += 1
            follow.face_route(st, now)
            continue
        yaw = pose[2] + tw.vyaw * dt
        pose = (pose[0] + tw.vx * dt * math.cos(yaw), pose[1] + tw.vx * dt * math.sin(yaw), yaw)
    return stops, pose


for tag in ("ev3", "nxt"):
    prof = profile(tag)
    left = 24.0 if tag == "ev3" else 14.0         # inside the robot's own pivot_done_deg (30 and 15): the turn was over before it began
    edge = [(MOUNT + 0.23 * math.cos(a), 0.23 * math.sin(a)) for a in (math.radians(-k) for k in range(4, 16))]     # a wall's end, 4 to 15 degrees to the right
    stops, end = drive(prof, left, edge)
    check(f"{tag}: a wall's end beside a route {left:g} degrees off: one stop, then it faces the route and drives on", stops == 1 and math.hypot(*end[:2]) >= 0.5, (stops, end))
    wall = [(0.3, y / 50) for y in range(-20, 21)]
    stops, end = drive(prof, 0.0, wall)
    check(f"{tag}: a route through a wall is stopped every time, and never driven into", stops >= 3 and end[0] < 0.05, (stops, end))
    d, st = DiffDrive(prof), FollowState()
    follow.face_route(st, 0.0)
    ends = [0.1 * k for k, err in enumerate([math.radians(left) * 0.8 ** k for k in range(40)]) if not d.drive(err, 0.0, 0.1 * k, st, True, True, True).vx == 0.0]
    check(f"{tag}: the turn to the route ends although it slows down towards it", ends and ends[0] < 2.0, ends[:3])
    st = FollowState(turning=True, turn_started=0.0)
    d.drive(math.radians(left), 0.0, 0.1, st, True, True, True)
    check(f"{tag}: a turn no stop asked for ends within pivot_done_deg, as before", not st.turning, st)
    st = FollowState()
    follow.face_route(st, 0.0)
    d.drive(math.radians(left), 0.0, 0.1, st, True, False, True)
    check(f"{tag}: no room to turn on the spot: as before", not st.turning, st)

finish("DIFFDRIVE FACE ROUTE")
