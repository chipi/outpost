"""The ground a robot has just driven, and driving back over it (docs/wip/NAVIGATION-PLAN.md step 5). No robot here has a sensor behind it, so what it drove a moment ago is the only ground behind
it that is known to be free. Kept where the wheels have it, not on the map: a correction of the robot's place would leave the driven ground beside or ahead of it. Off for a profile without `locomotion.back` ({retrace_m, retrace_mps}); the duck does not walk backwards and has none."""

import math

SPACING_M = 0.03            # one point of the trail each this far: finer than any robot's footprint
OFF_RAD = math.radians(50)  # the way back is this far from straight behind: the robot turned here, and backing would swing it over ground it has not driven


def wrap(a: float) -> float:
    return math.remainder(a, math.tau)


class Trail:
    def __init__(self, keep_m: float):
        self.keep_m, self.points = keep_m, []

    def add(self, xy: tuple) -> None:
        """Where the robot is now, while it drives forwards."""
        if self.points:
            far = math.dist(xy, self.points[-1])
            if far > self.keep_m:        # not one drive: a placement, or a belief put somewhere else
                self.points = []
            elif far < SPACING_M:
                return
        self.points.append((xy[0], xy[1]))
        del self.points[:-int(self.keep_m / SPACING_M) - 2]

    def behind(self, pose: tuple, ahead_m: float) -> tuple | None:
        """The point to back towards: the newest one at least `ahead_m` away, or the oldest left. Points passed are forgotten. None when the trail is used up."""
        while self.points and math.dist(self.points[-1], pose[:2]) < ahead_m and len(self.points) > 1:
            self.points.pop()
        if not self.points or math.dist(self.points[-1], pose[:2]) < SPACING_M:
            return None
        return self.points[-1]


def back(pose: tuple, to: tuple, mps: float, yaw_gain: float, yaw_max: float) -> tuple | None:
    """(vx, vyaw) that backs from `pose` towards `to`, or None when it does not lie behind."""
    err = wrap(math.atan2(to[1] - pose[1], to[0] - pose[0]) - pose[2] - math.pi)
    if abs(err) > OFF_RAD:
        return None
    return -mps, max(-yaw_max, min(yaw_max, yaw_gain * err))
