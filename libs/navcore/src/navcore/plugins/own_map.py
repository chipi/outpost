"""The localisation of a robot that does not know its home and draws its own map (`own_map@1`, RFC-0069 step 4 part 2): dead reckoning between fixes, a fix from the mapping process, and the map it draws.

The mapping process (apps/mapping, a program of its own) answers on a socket the navigator binds as it binds mapd's (`source`, then `bind`):

    map.status   {state: {pose: {x, y, yaw} | null, t_ns, state: ok | unsure | lost, spread, why?}, map, events, ...}
    map.grid     {res_m, origin, width, height, cells, map}

`stands` come with the same answer as the pose, so what hangs on them and the robot are never in two frames. `begun_again`: the process started a new map.

This module imports neither the mapper's line nor the process: only that socket joins them (scripts/check_boundaries.py).

`fix` takes the process's pose for the instant of its view through the belief (`Localizer.on_fix` pairs it with the odometry of that instant, so a pose found late is put where the robot was then, and the odometry since is carried on top). Every fix is
taken, none is held: the mapper holds a wrong jump itself and says `lost` when nothing fits. `grid` is the process's, in the belief's frame (frames.move_grid): the pose and the walls are then one frame whatever the belief took from the process.

`lost` is a plain attribute, True from the moment the process says lost, or cannot be asked, until a fix is taken; each change is recorded with its reason (`own_map_lost`, `own_map_found`, with a decision). What the navigator does about it is its own: this plugin
only says. A pose the process does not give (it has none yet, or it is lost) is no fix: the belief goes on by dead reckoning from the last one, and has no pose before the first. Nothing here raises: a socket that is gone is `lost` with that reason, and the
last grid is the grid.

The map's cell is the process's. The planner reads cells of its own size: a mapper whose cell differs is the navigator's to resample, not this plugin's (not built).
"""

import math

from navcore.decision import decision
from navcore.frames import compose, inverse, move_grid

from .dead_reckoning import FIX, DeadReckoning

UNSEEN_CELL_M = 0.05        # the cell of the grid given before the process has drawn anything: one unseen cell where the robot is


class OwnMap(DeadReckoning):
    name = "own_map"
    version = 1
    ident = "own_map@1"

    def __init__(self, profile=None, fix=FIX):
        super().__init__(profile, fix)
        self.source = "mapping"          # a map service: the navigator binds the map socket for it
        self.live_map = True             # it draws a map as it goes: the core's LiveMap plans on `grid`
        self.grid = self._grid           # the instance's, not DeadReckoning's None: the navigator reads `live_map` first
        self.place = None                # a robot that does not know the home is not placed on one; the mapper's frame begins where it stood
        self.draws_own = True            # the navigator minds what goes with it (navcore.minder)
        rest = profile.get("localisation.rest") if profile is not None else None
        self.rest = (float(rest["stand_every_s"]), float(rest["stand_for_s"])) if rest else None      # a gyro learns its drift only while the robot stands: how often, and how long
        self.ended = False               # the process will give no pose again: waiting or looking round cannot help
        self.lost = False                # True from the process's `lost` (or no answer from it) until a fix is taken
        self.lost_why: str | None = None
        self.stands: list = []           # the places its map is drawn from, as they lie with the last fix taken
        self.begun_again = False         # the fix just taken is on a map the process began again: in another frame than the last
        self._begins = 0                 # how many it had begun again at the last fix
        self.map_counter = None          # the process's count of times the whole map was put right
        self._map = None                 # the last grid the process gave, as it gave it
        self._said = None                # what `lost` was last recorded as: None, or the reason

    # ---- the pose ------------------------------------------------------------------------------------------------------
    def fix(self, record, frames_on: bool = True, fault=None, t0: float = 0.0) -> bool:
        """Ask the process where the robot is and apply it. False when it gave no pose (none yet, lost, or no answer)."""
        self.begun_again = False
        try:
            st = self.rpc.call("map.status")
            state = st.get("state") or {}
            kind, pose, t_ns = state.get("state"), state.get("pose"), state.get("t_ns")
            events = st.get("events") or {}
        except Exception as exc:                                    # noqa: BLE001 - the navigator must not stop for a mapping process that is gone
            self.ended = True
            self._lose(record, f"the mapping socket gave no status: {type(exc).__name__}: {exc}")
            return False
        self.seen = {"lost": state.get("why") if kind == "lost" else None, "loops": events.get("recognised"), "relocalizations": events.get("found"),
                     "put_right": events.get("put_right"), "map": st.get("map")}
        self.ended = bool((st.get("mapper") or {}).get("ended"))
        if kind == "lost":
            self._lose(record, state.get("why") or "the mapping process says it is lost")
            return False
        try:
            at = (float(pose["x"]), float(pose["y"]), float(pose["yaw"])) if pose else None
        except (KeyError, TypeError, ValueError):
            at = None
        near = self._sample(t_ns) if at is not None and isinstance(t_ns, int) else None
        if near is None or not self.belief.on_fix(near[0], compose(at, compose(inverse(self._odom_at(t_ns)), near[1]))):      # the place at that view, carried to the odometry's own sample beside it
            return False
        self.map_counter = st.get("map")
        self.stands = st.get("stands") or []
        begins = events.get("restarted") or 0
        self.begun_again, self._begins = begins > self._begins, begins
        self._found(record, at)
        return True

    def _sample(self, t_ns: int) -> tuple | None:
        """The odometry's sample nearest an instant, (t_ns, pose), or None when none is within 0.1 s, as Localizer.on_fix pairs them."""
        near = min(list(self.belief._odom), key=lambda e: abs(e[0] - t_ns), default=None)
        return near if near is not None and abs(near[0] - t_ns) <= 100_000_000 else None

    def _odom_at(self, t_ns: int) -> tuple:
        """Where the odometry was at that instant, between its samples: a robot that turns on the spot turns by several degrees from one to the next."""
        held = list(self.belief._odom)
        for (ta, a), (tb, b) in zip(held, held[1:]):
            if ta <= t_ns <= tb and tb > ta:
                u = (t_ns - ta) / (tb - ta)
                return a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]), a[2] + u * math.remainder(b[2] - a[2], math.tau)
        return self._sample(t_ns)[1]

    def _lose(self, record, why: str) -> None:
        self.lost, self.lost_why = True, why
        if self._said != why:
            self._said = why
            record(event="own_map_lost", why=why, pose=self.pose(),
                   decision=decision("own_map_lost", f"the map and the pose cannot be trusted: {why}", why=why))

    def _found(self, record, at: tuple) -> None:
        if self.lost:
            record(event="own_map_found", was=self.lost_why, pose=self.pose(),
                   decision=decision("own_map_found", "the mapping process has a pose again", was=self.lost_why, at=[round(v, 3) for v in at]))
        self.lost, self.lost_why, self._said = False, None, None

    # ---- the map -------------------------------------------------------------------------------------------------------
    def _grid(self, frames_on: bool = True, fault=None, fault_grid: bool = False, t0: float = 0.0) -> dict:
        """The process's grid, in the belief's frame. The last one it gave when it cannot be asked now, and one unseen cell where the robot is before it has given any."""
        try:
            got = dict(self.rpc.call("map.grid"))
            if not got.get("width") or not got.get("height") or len(got["cells"]) != got["width"] * got["height"]:
                got = None
        except Exception:                                           # noqa: BLE001 - the last grid stands; `fix` says why the process cannot be asked
            got = None
        if got is not None:
            self._map = got
        g = self._map
        if g is None:
            at = (self.pose() or (0.0, 0.0, 0.0))[:2]
            return {"res_m": UNSEEN_CELL_M, "origin": [at[0], at[1]], "width": 1, "height": 1, "cells": "?"}
        return move_grid(g, self._between(g)) if frames_on else g

    def _between(self, g: dict) -> tuple | None:
        """The belief's frame against the grid's. A map put right since the last fix was taken stands in a frame the belief is not in yet: the place that
        came with it says how the two lie, so no wall jumps before `fix` moves the belief and the memory together."""
        at = g.get("at")
        if at is None or g.get("map") == self.map_counter or self.belief.map_from_odom is None:
            return self.belief.delta()
        if self._sample(at["t_ns"]) is None:
            return self.belief.delta()
        p, odom = at["pose"], self._odom_at(at["t_ns"])
        return compose(self.belief.map_from_odom, inverse(compose((p["x"], p["y"], p["yaw"]), inverse(odom))))
