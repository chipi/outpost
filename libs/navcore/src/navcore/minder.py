"""What a robot that draws its own map minds while it drives (`own_map@1`, RFC-0069 step 4): what its camera saw near it, when to stand, and that it never drives on without knowing where it is.

    sight(view)     the newest view of distances; any thread
    take()          the view joined to the obstacle memory (navcore.near), each point where the robot was when it was taken
    mind()          a stand when one is due, the wait for a first place, and the look round when it is lost; None, or how the goal ends

A gyro learns its drift only while the robot stands. A robot that set off before that drew the whole map turned by 4 to 5 degrees (2026-12-31), and one that never stood turned by 68 over an eight-room
drive. So it stands before its first move and now and then after it; how often and how long is the robot's (`localisation.rest`)."""

import math
import threading

from navcore.clock import time
from navcore.decision import decision
from navcore.follow import Twist
from navcore.near import Near

NEAR_M = 1.5                # how far from the robot what the camera saw is remembered beside the map: past it the map has a second or two to draw it
PLACE_S = 10.0              # how long a first place on its own map is waited for
SETTLE_S = 1.0              # after a stop or a turn: long enough for a new view to be answered
TURNS = 8
TURN_S = 4.0
TICK_S = 0.1


class Minder:
    def __init__(self, nav):
        self.nav, self.near = nav, Near(NEAR_M)
        self.field: dict | None = None      # what the sensor sees at once, as its views say: {fov_rad, near_m, far_m}
        self._view: dict | None = None
        self._lock = threading.Lock()
        self._stood: float | None = None
        self._busy = False
        self.gave_up: str | None = None     # why the last `mind` ended the goal

    # ---- the camera's view -----------------------------------------------------------------------------------------
    def sight(self, got: dict) -> None:
        with self._lock:
            self._view = got
        self.field = got.get("field") or self.field

    def take(self) -> None:
        with self._lock:
            got, self._view = self._view, None
        if got is None:
            return
        pose = self._pose_at(got["captured_at_ns"])
        if pose is None:
            return              # no place for its instant: a wrong point is worse than a missing one the next view gives
        new, gone = self.near.take(pose, *([tuple(p[:2]) for p in got.get(k) or []] for k in ("points", "free", "low", "low_clear")), tuple((got.get("origin") or (0.0, 0.0))[:2]))
        self.nav.blocked.extend(new)        # before the clearing below, which leaves the camera's memory with what is in `blocked`
        if gone:
            lost = set(gone)
            self.nav._keep_blocked([b for b in self.nav.blocked if b not in lost])

    def _pose_at(self, t_ns: int) -> tuple | None:
        held = list(self.nav.loc._odom)
        for (t0, a), (t1, b) in zip(reversed(held[:-1]), reversed(held[1:])):
            if t0 <= t_ns <= t1 and t1 > t0:
                k = (t_ns - t0) / (t1 - t0)
                return self.nav.localisation.to_map((a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]), a[2] + k * math.remainder(b[2] - a[2], math.tau)))
        return None

    # ---- while it drives --------------------------------------------------------------------------------------------
    def mind(self) -> dict | None:
        if self._busy:
            return None
        self._busy, self.gave_up = True, None
        try:
            self._stand_if_due()
            return self._no_place() or self._find_again()
        finally:
            self._busy = False

    def _stand_if_due(self) -> None:
        rest, now = self.nav.localisation.rest, time.monotonic()
        if rest is None or (self._stood is not None and now - self._stood < rest[0]):
            return
        first = self._stood is None
        self._hold(rest[1])
        self._stood = time.monotonic()
        self.nav.record(event="own_map_stand", pose=self.nav.localisation.pose(),
                        decision=decision("own_map_stand", "stood so that the gyro learns its drift" + (" before the first move" if first else ""), every_s=rest[0], hold_s=rest[1]))

    def _no_place(self) -> dict | None:
        loc = self.nav.localisation
        end = time.monotonic() + PLACE_S
        while loc.pose() is None and not loc.ended and time.monotonic() < end and not self.nav.abort:
            self._hold(TICK_S)
        return None if loc.pose() is not None or self.nav.abort else self._end(f"it has no place on its own map: {loc.lost_why or f'none came in {PLACE_S:g} s'}")

    def _find_again(self) -> dict | None:
        """Lost: it stops, looks round once, and goes on only when it knows its place again. The room to turn is read from what it saw near it, not from a map that is not trusted now."""
        loc = self.nav.localisation
        if not loc.lost:
            return None
        self._hold(SETTLE_S)
        if not loc.lost:
            return None
        why = loc.lost_why
        if loc.ended:
            return self._end(why)
        pose = loc.pose()
        room = min((math.dist(pose[:2], b[:2]) for b in self.nav.blocked), default=math.inf)
        if room < self.nav.pivot_obstacle_m:
            return self._end(f"{why}, and there is no room to look round ({room:.2f} m)")
        for _ in range(TURNS):
            self._turn(math.tau / TURNS)
            self._hold(SETTLE_S)
            if not loc.lost or self.nav.abort:
                return None
        return self._end(f"{why}, and a look all round did not help")

    def _end(self, why: str) -> dict:
        self.gave_up = f"it does not know where it is: {why}"
        self.nav.move(Twist())
        self.nav.record(event="lost_place", why=why, decision=decision("lost_place", f"it does not know where it is and does not drive on: {why}", why=why))
        return {"status": "failed", "why": self.gave_up}

    # ---- standing and turning --------------------------------------------------------------------------------------
    def _hold(self, for_s: float) -> None:
        end = time.monotonic() + for_s
        while True:
            self.nav.move(Twist())
            self.nav._put_right()
            if time.monotonic() >= end or self.nav.abort:
                return
            time.sleep(min(TICK_S, max(0.0, end - time.monotonic())))

    def _turn(self, by: float) -> None:
        """By the wheels and the gyro, which are still good for a turn when the place on the map is not."""
        began, last, turned = time.monotonic(), self._yaw(), 0.0
        while turned < by and time.monotonic() - began < TURN_S and not self.nav.abort:
            self.nav.move(Twist(0.0, self.nav.locomotion.stand_turn_rate(time.monotonic() - began)))
            time.sleep(TICK_S)
            now = self._yaw()
            turned, last = turned + math.remainder(now - last, math.tau), now
        self.nav.move(Twist())

    def _yaw(self) -> float:
        s = self.nav.state.latest
        return s["odom"]["yaw"] if s else 0.0
