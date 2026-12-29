"""Following a path (RFC-0002 §3.8, step 3), as one function: state in, twist out.

What the simulator taught (docs/wip/PHASE0-SPIKE.md): everything is steered from the measured pose, never from the commanded
speed. This is the shared half of following: find the point on the path to head for (the lookahead) and how far off it the
robot's heading is. What a robot does about that error is its locomotion plugin's (`drive`: for the duck, plugins/duck_walk.py:
the kick, the slowest walk, the creep).

The numbers are the profile's `locomotion` block (robots/duck/profile.json), passed as `loco`:
  lookahead_m       the lookahead; lookahead_near_m within an obstacle's margin, so a bend is followed instead of cut
                    (regulated pure pursuit's other half: phase 1 runs 9 and 10 cut the office doorway's bend inside)
  goal_tol_m        reached within this
"""

import math
from dataclasses import dataclass, field, replace


@dataclass
class Twist:
    vx: float = 0.0
    vyaw: float = 0.0
    vy: float = 0.0     # sideways: only a local controller with `lateral` on sends it (plugins/learned.py); the follower and the rules never do


@dataclass
class FollowState:
    turning: bool = False
    turn_started: float | None = None
    target_index: int = 0
    check_t: float | None = None     # pivot progress check: when, and the yaw then
    check_yaw: float = 0.0
    steering: bool = False           # a heading correction is going on (the walk's deadband: it starts past the band, ends inside half of it)
    avoid_bearing: float | None = None   # the nearest obstacle's absolute bearing while a tight pivot is allowed: a plugin turns away from it
    turn_dir: float = 0.0            # the way this turn goes (+1 counter-clockwise, -1 clockwise), chosen when it starts, 0 when it is not chosen
    facing: bool = False             # this turn was asked for by a reflex stop: it is not done while the way straight ahead is still blocked
    face_side: float = 0.0           # the side the route was on when that turn began (+1 left, -1 right), 0 until the first tick of it
    log: list = field(default_factory=list)


def face_route(st: FollowState, now: float) -> None:
    """A reflex stop: turn on the spot to the route before walking again. The reflex watches straight ahead and the route may bend past
    what stopped the robot by less than a turn's own tolerance (pivot_done_deg): such a turn ended before it began, and the robot
    walked on and was stopped at the same place until the leg stalled (2026-12-29, 3 of 78 runs)."""
    st.turning, st.turn_started, st.check_t = True, now, None
    st.facing, st.face_side = True, 0.0


def faced(st: FollowState, block_m: float | None, ahead_m: float) -> None:
    """The way straight ahead is clear again (the reflex would not stop there): the turn ends as any other."""
    if st.facing and (block_m is None or block_m >= ahead_m):
        st.facing = False


def still_facing(st: FollowState, err: float) -> bool:
    """Is a stop's turn to go on although the heading is within the turn's tolerance: until the robot has turned all the way to the route
    (the error changed side). Past that the route itself is blocked, and the reflex and the planner have it."""
    if not st.facing:
        return False
    side = math.copysign(1.0, err)
    if not st.face_side:
        st.face_side = side
    if side != st.face_side or err == 0.0:
        st.facing = False
    return st.facing


def wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


def lookahead(path: list, pose: tuple, start_index: int, dist_m: float) -> tuple:
    """The first path point at least dist_m from the pose, searching forward from the closest
    point at or after start_index; the last point when none is that far."""
    x, y = pose[0], pose[1]
    closest = min(range(start_index, len(path)), key=lambda i: math.dist(path[i], (x, y)))
    for i in range(closest, len(path)):
        if math.dist(path[i], (x, y)) >= dist_m:
            return i, path[i]
    return len(path) - 1, path[-1]


def step(path: list, pose: tuple, now: float, st: FollowState, loco, walker, near: bool = False, pivot_ok: bool = True,
         close: bool = False) -> tuple:
    """One control step. pose = (x, y, yaw) in the path's frame; loco = the profile's locomotion block; walker = the robot's
    locomotion plugin, which turns the heading error into a motion (Locomotion.drive); near = the robot is within an obstacle's
    margin (shorter lookahead); close = an obstacle is within slow_clearance_m (a hard turn slows); pivot_ok = there is room to
    turn on the spot (else a turn is an arc, which the caller must check has clear floor ahead). Returns (Twist, done)."""
    x, y, yaw = pose
    if math.dist(path[-1], (x, y)) <= loco.goal_tol_m:
        st.turning, st.turn_started = False, None
        return Twist(), True
    st.target_index, target = lookahead(path, pose, st.target_index, loco.lookahead_near_m if near else loco.lookahead_m)
    err = wrap(math.atan2(target[1] - y, target[0] - x) - yaw)
    return slowed(walker.drive(err, yaw, now, st, near, pivot_ok, close), math.dist(path[-1], (x, y)) - loco.goal_tol_m, loco), False


def slowed(tw: Twist, left_m: float, loco) -> Twist:
    """The motion with its forward speed low enough to stop in the `left_m` still to go at `brake_mps2`, never under the slowest walk; as it is for a profile without the number."""
    brake = loco.get("brake_mps2")
    if brake is None or tw.vx <= loco.slowest_mps:
        return tw
    return replace(tw, vx=min(tw.vx, max(loco.slowest_mps, math.sqrt(2.0 * brake * max(0.0, left_m)))))
