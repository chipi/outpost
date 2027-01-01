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
from navcore.ground import CELL_M, NEXT_M, Ground
from navcore.hung import Hung
from navcore.near import Near

NEAR_M = 1.5                # how far from the robot what the camera saw is remembered beside the map: past it the map has a second or two to draw it
PLACE_S = 10.0              # how long a first place on its own map is waited for
HELD_S = 2.0         # so long held although the plan was made again: the leg is over
REACT_S = 0.4               # between two views of the camera: how long it drives on what the last one said
SETTLE_S = 1.0              # after a stop or a turn: long enough for a new view to be answered
TURNS = 8
TURN_S = 4.0
TICK_S = 0.1


class Minder:
    def __init__(self, nav):
        self.nav, self.near = nav, Near(NEAR_M)
        self.ground, self.hung = Ground(nav.fp.radius_m), Hung()
        self._again = self._sees_floor = self._new_map = False
        self._held_at: tuple | None = None      # the unseen place or the hole that holds its forward commands now
        self._held_s = self._held_t = 0.0       # for how long, in commands that wanted forward
        self._levelled: tuple | None = None     # where the last view's tilt came from: told when it changes, and when a fit is refused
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
        if pose is None and (not (held := self.nav.loc._odom) or got["captured_at_ns"] > held[-1][0]):
            with self._lock:                # seen a moment before the odometry of its instant came: it waits for it, unless a newer one is there
                self._view = self._view or got
            return
        if pose is None:
            return              # no place for its instant: a wrong point is worse than a missing one the next view gives
        new, gone = self.near.take(pose, *([tuple(p[:2]) for p in got.get(k) or []] for k in ("points", "free", "low", "low_clear")), tuple((got.get("origin") or (0.0, 0.0))[:2]))
        self._sees_floor = self._sees_floor or "floor" in got
        if (level := got.get("level")) is not None and (now := (level.get("from"), level.get("why", "").startswith("a lean"))) != self._levelled:
            self._levelled = now
            self.nav.record(event="view_level", pose=pose, level=level)
        if self.ground.take(pose, *([tuple(p[:2]) for p in got.get(k) or []] for k in ("floor", "floor_missing")), (self.field or {}).get("near_m", 0.0), [tuple(p[:2]) for p in got.get("floor_doubt") or []]):
            self._again = True
            self.nav.record(event="floor_missing", pose=pose, places=self.ground.missing(), level=got.get("level"),
                            decision=decision("floor_missing", "the camera saw through the floor: planned round it", places=self.ground.missing()))
        self.nav.blocked.extend(new)        # before the clearing below, which leaves the camera's memory with what is in `blocked`
        if gone:
            lost = set(gone)
            self.nav._keep_blocked([b for b in self.nav.blocked if b not in lost])

    def placed(self) -> None:
        """A fix was taken: what is known of the floor, and every obstacle remembered, lies as the map lies now."""
        loc = self.nav.localisation
        if loc.begun_again:
            self.ground.begin_again(loc.pose())
            self.hung.begin_again()
            self._new_map = self._again = True
            self.nav.record(event="own_map_begun_again", pose=loc.pose(), places=self.ground.missing(),
                            decision=decision("own_map_begun_again", "the map was begun again: of what it knew of the floor the holes stay, where they lie from the robot", places=self.ground.missing()))
        if self.ground.lie(loc.stands):
            self._again = True
        if goes := self.hung.lie(self.nav.blocked, loc.stands):
            self.near.move(lambda p: goes.get(p, p))
            self.nav._keep_blocked([goes.get(p, p) for p in self.nav.blocked])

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
            ended = self._no_place() or self._find_again() or self._other_map() or self._held_too_long()
            if ended is None:
                self._floor_ahead()
            return ended
        finally:
            self._busy = False

    def no_floor(self) -> list:
        return self.ground.points()

    def not_seen(self) -> list:
        return self.ground.closed(self.nav.localisation.pose(), self.nav.fp.radius_m + CELL_M / 2.0)

    def plan_again(self) -> bool:
        """Whether what is known of the floor changed since the last time this was asked."""
        again, self._again = self._again, False
        return again

    def forward(self, vx: float, vyaw: float) -> float:
        """The forward speed a command may have: none while the floor under the way it would drive was not seen. Every command passes here, whatever plan, creep or recovery it comes from: a stop
        that only asked for a new plan let the robot creep over the stairwell's edge, the plan being the same each time (2027-01-01). A place counts as seen when floor was seen within NEXT_M of it, so it looks that much farther than it needs to stop."""
        pose = self.nav.localisation.pose()
        if vx <= 0.0 or not self._sees_floor or pose is None:
            return vx
        way, step, now = [tuple(pose[:2])], 0.02, time.monotonic()
        rolls = max(vx, getattr(self.nav._applied, "vx", 0.0))       # told to slow down, it still rolls as fast as it was last sent
        yaw = pose[2]
        for _ in range(math.ceil((self._stop_m(rolls) + NEXT_M) / step)):
            yaw += step * vyaw / vx
            way.append((way[-1][0] + step * math.cos(yaw), way[-1][1] + step * math.sin(yaw)))
        at = self.ground.over(way) or self.ground.unseen(way, self.nav.ring_m)
        if at is None:
            self._held_at, self._held_s = None, 0.0
            return vx
        if self._held_at is not None:
            self._held_s += min(now - self._held_t, 0.5)
        self._held_t = now
        if self._held_at is None:
            self._again = True                                      # the plan is made again with this place closed
            if not self.ground.is_missing(at):
                self.ground.shut(at, self.nav.fp.radius_m)
            self.nav.record(event="floor_held", pose=pose, at=[round(v, 3) for v in at],
                            decision=decision("floor_held", "its camera has not seen the floor this command would drive over: it turns or stands, and does not go forward", at=[round(v, 2) for v in at]))
        self._held_at = at
        return 0.0

    def _held_too_long(self) -> dict | None:
        """The plan was made again and the same floor still holds it: the leg ends with that, and the tour backs up, looks or goes elsewhere."""
        if self.nav._following is None:             # a new leg starts with a new plan
            self._held_at, self._held_s = None, 0.0
        if self._held_s < HELD_S:
            return None
        at, self._held_at, self._held_s = self._held_at, None, 0.0
        self.nav.move(Twist())
        why = "a hole in the floor is in the way" if self.ground.is_missing(at) else "its camera has not seen the floor ahead"
        self.nav.record(event="refused", pose=self.nav.localisation.pose(), why=why, decision=decision("refused", why, at=[round(v, 2) for v in at], held_s=HELD_S))
        return {"status": "refused", "why": why, "floor": True}

    def _stop_m(self, v: float | None = None) -> float:
        """How far ahead of its middle the floor must have been seen for it to stop with its body still on floor it knows: its radius, what it drives before it knows, and its braking."""
        loco = self.nav.loco
        v, brake = loco.cruise_mps if v is None else v, getattr(loco, "brake_mps2", None)
        return self.nav.fp.radius_m + v * REACT_S + (v * v / (2.0 * brake) if brake else 0.0)

    def _floor_ahead(self) -> None:
        """It does not drive onto floor nobody saw: it stops, stays away from the place until its camera has seen it, and plans again."""
        pose, following = self.nav.localisation.pose(), self.nav._following
        if not self._sees_floor or pose is None or following is None:
            return
        path, st = following
        way, left = [tuple(pose[:2])], self._stop_m()
        for p in path[st.target_index:]:
            d = math.dist(way[-1], p[:2])
            if d >= left:
                k = left / d
                way.append((way[-1][0] + k * (p[0] - way[-1][0]), way[-1][1] + k * (p[1] - way[-1][1])))
                break
            way.append(tuple(p[:2]))
            left -= d
        at = self.ground.unseen(way, self.nav.ring_m)
        if at is None:
            return
        self.nav.move(Twist())
        self._again = True
        if self.ground.shut(at, self.nav.ring_m):
            self.nav.record(event="floor_unseen", pose=pose, at=[round(v, 3) for v in at],
                            decision=decision("floor_unseen", "its camera has not seen the floor ahead: it stopped and plans another way", at=[round(v, 2) for v in at]))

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

    def _other_map(self) -> dict | None:
        """The place it drives to was one of the map before: the same numbers on this one are somewhere else."""
        if not self._new_map:
            return None
        self._new_map = False
        self.nav.move(Twist())
        return {"status": "failed", "why": "it lost its place and began a new map: where it was going is not on it"}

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
