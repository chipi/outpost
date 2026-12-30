"""Where a robot may turn: on the spot, tight, or on an arc while walking (RFC-0038 step 5c). The decisions are plain functions of the
room, the remembered hazards and the robot's own numbers (its locomotion plugin passes them in); which numbers are the robot's.
Moved unchanged from the duck's locomotion plugin: the comparisons and their direction are the same."""

import math

from navcore.follow import wrap
from navcore.grid import LETHAL_COST


def clear_of_drops(xy: tuple, drops: list, edges: list, drop_m: float, edge_m: float) -> bool:
    """Room to turn on the spot, as far as drops go: drop_m from a cliff stop's points, edge_m from a measured edge (each its ring
    less the following's and belief's error, so the robot can turn wherever the planner may put it)."""
    return all(math.dist(xy, d) >= drop_m for d in drops) and all(math.dist(xy, d) >= edge_m for d in edges)


def can_pivot(room_m: float, xy: tuple, drops: list, edges: list, obstacle_m: float, drop_m: float, edge_m: float) -> bool:
    """Turn on the spot here: room_m (the clearance to the nearest obstacle) at least obstacle_m and clear of the drops."""
    return room_m >= obstacle_m and clear_of_drops(xy, drops, edges, drop_m, edge_m)


def turn_away_sign(yaw: float, err: float, obstacle_bearing: float | None) -> float:
    """The way to turn on the spot, +1 counter-clockwise and -1 clockwise, for a heading error `err` (the short way's sign) when an
    obstacle lies at `obstacle_bearing` (absolute): the short way unless its arc sweeps the nose across the obstacle, then the other
    way (a pivot creeps the way the robot faces, so a turn through the nearest wall ends facing it: the duck's trapped inventory,
    2026-12-15). Exactly one of the two arcs holds the obstacle."""
    short = 1.0 if err >= 0 else -1.0
    if obstacle_bearing is None:
        return short
    full = 2 * math.pi
    o, d = (obstacle_bearing - yaw) % full, err % full
    sweeps = 0.0 < o < d if short > 0 else o > d      # an obstacle dead ahead is left either way, and a tie keeps the short way
    return -short if sweeps else short


def spot_allowed(spots: list, xy: tuple, now: float, spot_m: float, gap_s: float) -> bool:
    """One tight pivot per spot (the operator, 2026-11-18): a turn on the spot creeps 3-4 cm the odometry does not see, so the
    belief's room is no longer the room after one (b7 r2: four tight pivots beside lm_office took it from 0.206 to 0.034 m while it
    believed 0.16). A pivot going on (a tick within gap_s of the last) continues; a new one within spot_m of an earlier one is
    refused, and the leg then is "no room to turn". `spots` is the robot's ledger, [(x, y), last tick] each: this adds to it."""
    for spot in spots:
        if math.dist(spot[0], xy) <= spot_m:
            if now - spot[1] <= gap_s:
                spot[1] = now
                return True
            return False
    spots.append([tuple(xy), now])
    return True


def carry_pause(spots: list, since: float, paused_s: float, gap_s: float) -> None:
    """The navigator paused `paused_s` from `since` (a plan, with the robot held): a pivot that was going on at `since` (its last tick within gap_s)
    is still going on after it, not a new one at the same spot. The pause is the navigator's own, not a gap in the robot's turning."""
    for spot in spots:
        if since - spot[1] <= gap_s:
            spot[1] += paused_s


def carry_on(spots: list, now: float, gap_s: float) -> None:
    """The robot turns on the spot with the usual room this tick: a tight pivot whose last tick is within gap_s is still going on. The room moves across the usual limit
    by a centimetre or two within one turn, and that made one turn two: the second was refused at its own spot (ch26-s3, ch26-s2 and ch30-s502 of the duck, 2026-12-30)."""
    for spot in spots:
        if now - spot[1] <= gap_s:
            spot[1] = now


def tight_pivot_ok(room_m: float, xy: tuple, drops: list, edges: list, now: float, tight_m: float, drop_m: float, edge_m: float,
                   spots: list, spot_m: float, gap_s: float) -> bool:
    """No room for the usual turn: pivot anyway while room_m stays at least tight_m, clear of the drops, once per spot."""
    return room_m >= tight_m and clear_of_drops(xy, drops, edges, drop_m, edge_m) and spot_allowed(spots, xy, now, spot_m, gap_s)


def arc_room_ok(room_m: float, reach_m: float) -> bool:
    """--nav-fix arc-room: an arc needs the grid's room beside the trunk (navcore.grid.clearance, the room the pivot checks read) at least
    the footprint radius (profile footprint.radius_m, 0.083 m: the body's measured reach). arc_clear reads only
    the nearest return ahead, one cell ahead and the hazards; odo14 rep3 arced at a room of 0.07 m."""
    return room_m >= reach_m


def arc_clear(costs, pose: tuple, turn: float, nearest_mm, hazards: list, clear_mm: float, ahead_m: float, reach_m: float,
              outer_deg: float, inner_deg: float, drop_lethal_m: float) -> bool:
    """Clear floor for a slow turn while walking, turn > 0 to the left: the range sensor (nearest_mm at least clear_mm), the grid
    ahead (for walls: a cell lethal only for a drop's ring is left to the drop check) and the hazards (drops, edges, suspected
    points) where the arc sweeps: within reach_m, from outer_deg on the outer side to inner_deg on the inner side. A drop anywhere
    ahead vetoed every turn before (challenge 11 seed 1: a turn away from a pit at the side was refused)."""
    if nearest_mm is None or nearest_mm < clear_mm:
        return False
    ahead = (pose[0] + ahead_m * math.cos(pose[2]), pose[1] + ahead_m * math.sin(pose[2]))
    c = costs.cell(*ahead)
    if costs.inside(*c) and costs.at(*c) >= LETHAL_COST and all(math.dist(ahead, d) > drop_lethal_m for d in hazards):
        return False
    side = 1.0 if turn >= 0 else -1.0
    for d in hazards:
        if math.dist(pose[:2], d) >= reach_m:
            continue
        b = math.degrees(wrap(math.atan2(d[1] - pose[1], d[0] - pose[0]) - pose[2])) * side
        if -outer_deg <= b <= inner_deg:
            return False
    return True
