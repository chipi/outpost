"""How far a robot really turns when its gyro says it turned, measured against a wall it sees (docs/wip/TURN-CALIBRATION.md): `calibration.*` for a robot with a gyro and a camera
that measures distance.

    turn_scale: facing a flat wall, stand and fit the wall; turn on the spot by the odometry; stand and fit it again. Right by 1, 3 and 10 turns, then left the same.
    `measured.right` and `measured.left`: {turns, odom_deg, wall_deg, ratio, seconds}, the last leg's; ratio is turned by the wall over turned by the odometry. `measured.cw_short` is
    what the robot corrected its gyro by meanwhile: the ratio comes on top of it.

A wall shows only where the robot stands within a turn, and in a room the next wall looks the same 90 degrees on. So each leg expects what the legs before it found, and one that
ends too far from that to be sure of its wall is refused. The simulator's truth is never read here: the referee puts its own reading beside the result."""

import math
import threading
import time
from pathlib import Path

from . import contract
from .client import LeaseLost, Rpc, StateStream

PROCEDURE = "turn_scale"
LEGS = (1, 3, 10)           # full turns, each way: what one leg leaves in doubt is small beside a wall's 90 degrees over the next
TICK = 0.05                 # seconds between two moves: inside every gate's deadman
STAND = 4.0                 # seconds still before a fit: the connector learns the gyro's drift from two on
VIEWS = 10                  # views fitted at one stand
TOL = 0.06                  # metres a point may lie off the wall and be of it: a depth camera's noise
SHARE = 0.6                 # of a view's points that must be the wall's
WIDE = 0.8                  # metres of wall a view must show
SQUARE = math.radians(35)   # how far from facing the wall the robot may start or stop
SPREAD = math.radians(3)    # how far the views of one stand may disagree
SURE = math.radians(30)     # how far a leg may end from what is expected: from 45 on it is nearer the next wall
SHIFT = 0.25                # metres the wall may come nearer or go farther: more is another wall, or a robot that was pushed
NOT_TURNING = 1.5           # seconds with no turn in the odometry: the robot is stuck
SLOWEST = 0.15              # of the turning rate, at a turn's end


class NoWall(RuntimeError):
    pass


def wrap(a: float) -> float:
    return math.remainder(a, math.tau)


def fit(points: list) -> tuple:
    """(bearing, distance) of the wall in one view: the direction of the nearest place on its line, in the robot's frame. NoWall says what is wrong with the view."""
    if len(points) < 12:
        raise NoWall("it sees too little: no wall within the camera's range")
    best = []
    step = max(1, len(points) // 15)
    for i in range(0, len(points), step):
        for j in range(i + step, len(points), step):
            (ax, ay), (bx, by) = points[i], points[j]
            long = math.hypot(bx - ax, by - ay)
            if long < WIDE / 2:
                continue
            nx, ny = (by - ay) / long, (ax - bx) / long
            on = [p for p in points if abs((p[0] - ax) * nx + (p[1] - ay) * ny) <= TOL]
            if len(on) > len(best):
                best = on
    if len(best) < SHARE * len(points):
        raise NoWall("it does not see one flat wall: something stands before it, or a corner is in view")
    mx, my = (sum(p[k] for p in best) / len(best) for k in (0, 1))
    xx, yy, xy = sum((p[0] - mx) ** 2 for p in best), sum((p[1] - my) ** 2 for p in best), sum((p[0] - mx) * (p[1] - my) for p in best)
    along = 0.5 * math.atan2(2 * xy, xx - yy)
    ux, uy = math.cos(along), math.sin(along)
    reach = [(p[0] - mx) * ux + (p[1] - my) * uy for p in best]
    if max(reach) - min(reach) < WIDE:
        raise NoWall(f"it sees {max(reach) - min(reach):.1f} m of wall, {WIDE:g} m is the least")
    d = -mx * uy + my * ux
    return (math.atan2(ux, -uy) if d >= 0 else math.atan2(-ux, uy)), abs(d)


def together(fits: list, placed: bool = True) -> tuple:
    """(bearing, distance) of one stand from its views' fits: the middle ones. `placed`: the stand the operator put it at, before any turn."""
    if not fits:
        raise NoWall("no view came from the camera")
    ref = fits[0][0]
    off = sorted(wrap(b - ref) for b, _ in fits)
    if off[-1] - off[0] > 4 * SPREAD:
        raise NoWall(f"its views of the wall disagree by {math.degrees(off[-1] - off[0]):.0f} degrees")
    bearing = wrap(ref + off[len(off) // 2])
    if abs(bearing) > SQUARE:
        away = f"{abs(math.degrees(bearing)):.0f} degrees away from the wall"
        raise NoWall(f"it faces {away}: place it facing the wall" if placed else f"it ended {away}: too far to be sure it is the same wall")
    return bearing, sorted(d for _, d in fits)[len(fits) // 2]


def turned(odom: float, before: float, after: float, ratio: float) -> float:
    """What the robot really turned, radians: the whole turns from the odometry corrected by `ratio`, the rest from the wall. NoWall when the wall cannot be told from the next one."""
    expected = odom * ratio
    off = wrap((before - after) - expected)
    if abs(off) > SURE:
        raise NoWall(f"it ended {abs(math.degrees(off)):.0f} degrees from where it was expected: too far to be sure it is the same wall")
    return expected + off


def offered(profile, links: dict) -> bool:
    """A robot whose profile has a gyro and whose camera gives views of distances. No robot is named."""
    return "view" in links and any(isinstance(s, dict) and s.get("kind") == "gyro" for s in (profile.get("sensors") or {}).values())


def params(profile, given: dict) -> dict:
    most = float(profile.get("locomotion.yaw_max_rad_s"))
    unknown = set(given) - {"yaw_rad_s"}
    if unknown:
        raise ValueError(f"no parameter {sorted(unknown)[0]!r} (the parameter is yaw_rad_s)")
    rate = given.get("yaw_rad_s", most)
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 < rate <= most:
        raise ValueError(f"yaw_rad_s must be above 0 and at most {most:g} (the rate the robot turns at)")
    return {"yaw_rad_s": float(rate)}


class TurnCalibration:
    """One run: holds the robot's lease from its start to its end, on a thread of its own."""

    procedure = PROCEDURE
    cw_short = None             # the share of a right turn the robot puts back already, asked of it at the start

    def __init__(self, links: dict, client: str, given: dict, legs: tuple = LEGS, stand: float = STAND):
        self.links, self.client, self.params, self.legs, self.stand = links, client, given, legs, stand
        self.state, self.step, self.reason, self.measured, self.marks = "running", None, None, None, []
        self.cancelled = threading.Event()
        self._robot = self._stream = self._view = None

    def start(self) -> None:
        self._robot = Rpc(self.links["robot"], client=self.client)
        try:
            self.cw_short = self._robot.call("hello", {"client": self.client}).get("gyro_cw_short")
            if self.cw_short is None:
                raise RuntimeError("the robot does not say how it corrects its gyro: what is measured could not be told from it")
            self._robot.call("gate.acquire")
            self._stream = StateStream(self.links["robot"], hz=20, client=self.client)
            self._view = Rpc(Path(self.links["view"]))
        except BaseException:
            self._close()
            raise
        threading.Thread(target=self._work, name="calibration-turn", daemon=True).start()

    def cancel(self) -> None:
        self.cancelled.set()

    def snapshot(self) -> dict:
        return {"state": self.state, "procedure": self.procedure, "step": self.step, "reason": self.reason, "params": self.params, "measured": self.measured, "marks": list(self.marks)}

    def _move(self, rate: float) -> None:
        self._robot.call("robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": rate})

    def _yaw(self) -> float:
        end = time.monotonic() + 2.0
        while self._stream.latest is None and time.monotonic() < end:
            time.sleep(0.02)
        if self._stream.latest is None:
            raise RuntimeError("the robot sent no state: no odometry to measure")
        return float(self._stream.latest["odom"]["yaw"])

    def _stop_asked(self) -> bool:
        return self.cancelled.is_set()

    def _look(self, placed: bool = False) -> tuple:
        """Stands, then fits the wall in several views."""
        end = time.monotonic() + self.stand
        while time.monotonic() < end and not self._stop_asked():
            self._move(0.0)
            time.sleep(TICK)
        fits, seen, why = [], None, None
        last = time.monotonic() + 3 * self.stand + 5.0
        while len(fits) < VIEWS and time.monotonic() < last and not self._stop_asked():
            self._move(0.0)
            got = self._view.call("range.view")
            if got.get("status") == "answer" and got["captured_at_ns"] != seen:
                seen = got["captured_at_ns"]
                try:
                    fits.append(fit([tuple(p[:2]) for p in got["points"]]))
                except NoWall as exc:
                    why = exc
            time.sleep(TICK)
        if self._stop_asked():
            return 0.0, 0.0
        if len(fits) < VIEWS / 2:
            raise why or NoWall("no view came from the camera")
        return together(fits, placed)

    def _turn(self, by: float) -> tuple:
        """Turns on the spot until the odometry says `by` (left positive), and stands: (turned by the odometry, seconds)."""
        rate, way, began = self.params["yaw_rad_s"], math.copysign(1.0, by), time.monotonic()
        last, total, moved_at = self._yaw(), 0.0, began
        while not self._stop_asked():
            now = self._yaw()
            d, last = wrap(now - last), now
            total += d
            if abs(d) > 1e-4:
                moved_at = time.monotonic()
            elif time.monotonic() - moved_at > NOT_TURNING:
                raise RuntimeError(f"the robot stopped turning after {abs(math.degrees(total)):.0f} degrees")
            left = by * way - total * way
            if left <= rate * TICK * SLOWEST:
                break
            self._move(way * max(SLOWEST * rate, min(rate, 1.5 * left)))
            time.sleep(TICK)
        spent, still = time.monotonic() - began, time.monotonic() + 1.0
        while time.monotonic() < still:
            self._move(0.0)
            time.sleep(TICK)
            now = self._yaw()
            total, last = total + wrap(now - last), now
        return total, spent

    def _way(self, name: str, sign: float) -> dict:
        ratio, out = 1.0, {}
        self.step = f"{name}: looking"
        before, far = self._look(placed=sign < 0)
        for n in self.legs:
            if self._stop_asked():
                return out
            self.marks.append({"name": f"{name}-{n}-start", "wall_ns": time.time_ns()})
            self.step = f"{name}: turning {n}"
            odom, spent = self._turn(sign * math.tau * n / ratio)
            self.step = f"{name}: looking"
            after, off = self._look()
            self.marks.append({"name": f"{name}-{n}-end", "wall_ns": time.time_ns()})
            if self._stop_asked():
                return out
            if abs(off - far) > SHIFT:
                raise NoWall(f"the wall is {off:.2f} m away and was {far:.2f} m: the robot moved, or it is another wall")
            real = turned(odom, before, after, ratio)
            ratio = real / odom
            out = {"turns": n, "odom_deg": round(math.degrees(abs(odom)), 2), "wall_deg": round(math.degrees(abs(real)), 2), "ratio": round(ratio, 5), "seconds": round(spent, 1)}
            before, far = after, off
        return out

    def _work(self) -> None:
        state, reason = "done", None
        try:
            right = self._way("right", -1.0)
            left = self._way("left", 1.0) if not self._stop_asked() else {}
            if self._stop_asked():
                state, reason = "cancelled", "cancelled by Mission Control"
            else:
                self.measured = {"right": right, "left": left, "yaw_rad_s": self.params["yaw_rad_s"], "cw_short": self.cw_short}
        except LeaseLost as exc:
            state, reason = contract.of_lease(exc)
        except NoWall as exc:
            state, reason = "failed", str(exc)
        except Exception as exc:                                  # noqa: BLE001 - a procedure's failure is its outcome
            state, reason = "failed", f"{type(exc).__name__}: {exc}"
        try:
            self._move(0.0)
        except (LeaseLost, RuntimeError, OSError):
            pass
        self._close()
        self.reason, self.step = reason, None
        self.state = state                                         # last: a poll that sees an end sees the rest

    def _close(self) -> None:
        for end in (lambda: self._robot.call("gate.release"), lambda: self._stream.close(), lambda: self._robot.close(), lambda: self._view.close()):
            try:
                end()
            except (AttributeError, LeaseLost, RuntimeError, OSError):
                pass
