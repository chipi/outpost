"""The tour of a home the robot does not know, for a robot that draws its own map (`own_map@1`, RFC-0069 step 4): where to stand next comes from navcore.next_view, and the tour ends by itself, with
what is left and why. Every other robot keeps `navcore.explorer.Explorer`, whose recovery and records this one uses."""

import math

from navcore.clock import time
from navcore.decision import decision
from navcore.explorer import GO_TIMEOUT_S, MAX_REFUSALS, Explorer, wrap
from navcore.frames import move_xy
from navcore.next_view import STRIKE_M, next_view

LOOK_S = 1.0            # stood at a stand, so that the view from it is on the map before the next one is chosen
ROUND = 8
NO_WAY = "no path on the map"
NO_TURN = "no room to turn for the look"
FACING = math.radians(8)     # `turn` ends this much early


class HomeExplorer(Explorer):
    def __init__(self, nav, out):
        super().__init__(nav, out)
        self.views: list = []       # (x, y, yaw) of each look taken
        self.struck: list = []      # (x, y, why) of each stand that failed, (x, y, why, yaw) of each look that could not be made from one

    def move_frame(self, d: tuple) -> None:
        super().move_frame(d)
        self.views = [(*move_xy(d, v[:2]), v[2] + d[2]) for v in self.views]
        self.struck = [(*move_xy(d, f[:2]), f[2], *(y + d[2] for y in f[3:])) for f in self.struck]

    def _run(self, minutes: float) -> dict:
        began, legs, refusals, own = time.monotonic(), 0, 0, self.nav._own
        tight: list = []        # the places in a row, each another one, where it could not turn for the look
        while time.monotonic() - began < minutes * 60:
            if self.nav.abort:
                self.note(event=self.nav.stop_end or "stopped_by_guardrail", why=self.nav.abort)
                break
            ended = own.mind()
            if ended is not None:
                self.note(event="lost_place", why=ended["why"])
                break
            if self.nav.abort:
                continue        # stopped while it stood or waited for a first place: told above
            if own.field is None:
                self.note(event="lost_place", why="its sensor's views do not say how wide and how far they see: no stand can be chosen")
                break
            g, pose = self.nav.mapd_grid(), self.nav.loc.pose()
            to = next_view(g["cells"], g["width"], g["height"], g["res_m"], g["origin"], pose, body_m=self.nav.ring_m, room_m=self.nav.pivot_obstacle_m, fov=own.field["fov_rad"],
                           near_m=own.field["near_m"], far_m=own.field["far_m"], views=tuple(self.views), failed=tuple(self.struck),
                           closed=(*((*p[:2], self.nav.ring_m) for p in own.no_floor()), *((*p[:2], self.nav.fp.radius_m) for p in own.not_seen())))
            self.note(event="next_view", kind=to.kind, pose=[round(v, 3) for v in pose], to=[round(v, 3) for v in to.pose] if to.pose else None, expects_m2=round(to.expects_m2, 2),
                      path_m=round(to.path_m, 2), left=len(to.left), decision=decision("next_view", to.why, expects_m2=round(to.expects_m2, 2), path_m=round(to.path_m, 2)))
            if to.kind == "done":
                self.note(event="no_frontier_left", legs=legs, reason=to.reason, left=[{"at": [round(v, 2) for v in p.at], "size_m": round(p.size_m, 2), "why": p.why} for p in to.left],
                          decision=decision("no_frontier_left", f"the tour is over: {to.reason}", legs=legs, left=len(to.left)))
                break
            if to.kind == "look":
                self._look_round()
                continue
            legs += 1
            moves = len(self.nav._moves)
            out = self.nav.go_to(to.pose[:2], min(GO_TIMEOUT_S, began + minutes * 60 - time.monotonic()))
            at, yaw = to.pose[:2], to.pose[2]
            for d in self.nav._moves[moves:]:
                at, yaw = move_xy(d, at)[:2], yaw + d[2]
            pose = self.nav.loc.pose() or pose
            self.note(event="leg", n=legs, target=[round(v, 2) for v in at], status=out["status"], why=out.get("why"))
            self.watch_burst(out, pose, legs)
            if own.gave_up is not None:     # it has looked round already, and the stand is not to blame
                self.note(event="lost_place", why=own.gave_up)
                break
            if out["status"] == "reached":
                refusals = 0
                if self._look(wrap(yaw - pose[2])):
                    self.attempts, tight = 0, []
                    seen_from = self.nav.loc.pose()
                    self.views += [seen_from, (*at, seen_from[2])]      # it stops a few centimetres off, and a gap shows another strip from there: the look is the stand's all the same, or it is chosen again for ever
                elif not self.recovered({"status": "refused", "why": NO_TURN}):
                    self.struck.append((*at, NO_TURN, yaw))     # `attempts` stays: a way out that did not help is not tried again at every place until a look is made
                    if all(math.dist(at, p) >= STRIKE_M for p in tight):
                        tight.append(at)
                    if len(tight) >= MAX_REFUSALS:
                        self.note(event="trapped", legs=legs, refusals=len(tight), decision=decision("trapped", f"no room to turn for the look at {len(tight)} places in a row", legs=legs,
                                  refusals=len(tight), max_refusals=MAX_REFUSALS))
                        break
                continue
            if self.recovered(out):
                continue
            self.struck.append((*at, out.get("why") or out["status"]))
            refusals = refusals + 1 if out["status"] == "refused" and out.get("why") != NO_WAY else 0
            if refusals >= MAX_REFUSALS:
                self.note(event="trapped", legs=legs, refusals=refusals, decision=decision("trapped", f"{refusals} refusals in a row", legs=legs, refusals=refusals, max_refusals=MAX_REFUSALS))
                break
        return {"legs": legs, "minutes": round((time.monotonic() - began) / 60, 1), **self.write_grid()}

    def _look(self, angle: float) -> bool:
        """Turn by `angle` and stand for the view. False: it could not turn, so that look was not made (a look it already faces needs no turn)."""
        if abs(angle) > FACING and not self.turn(angle):
            return False
        self.nav._own._hold(LOOK_S)
        return True

    def _look_round(self) -> None:
        """Before anything is on the map under it: once round where there is room, and the look counts even when there is not."""
        for _ in range(ROUND):
            if self.nav.abort or not self.turn(math.tau / ROUND + FACING):
                break
            self.nav._own._hold(LOOK_S)
        self.views.append(self.nav.loc.pose())
