"""The tour of a home the robot does not know, for a robot that draws its own map (`own_map@1`, RFC-0069 step 4): where to stand next comes from navcore.next_view, and the tour ends by itself, with
what is left and why. Every other robot keeps `navcore.explorer.Explorer`, whose recovery and records this one uses."""

import math

from navcore.clock import time
from navcore.decision import decision
from navcore.explorer import GO_TIMEOUT_S, MAX_REFUSALS, Explorer, wrap
from navcore.frames import move_xy
from navcore.ground import CELL_M
from navcore.next_view import LEAST_NEW_M2, STRIKE_M, next_view

LOOK_S = 1.0            # stood at a stand, so that the view from it is on the map before the next one is chosen
ROUND = 8
NO_WAY = "no path on the map"
NO_TURN = "no room to turn for the look"
SAME = 3                     # a stand chosen this often while the map did not grow is given up, whatever the reason it gives nothing
STALE_LOOKS = 8              # so many looks in a row that added nothing: the map is done. In nine recorded tours a map that still grew again had at most 5 looks without growth, where the robot did not repeat one stand
SAME_LOOK = math.radians(35) # two looks from one stand no farther apart than this are the same one
GIVES_NOTHING = "looked from, and nothing new came of it"
FACING = math.radians(8)     # `turn` ends this much early


class HomeExplorer(Explorer):
    def __init__(self, nav, out):
        super().__init__(nav, out)
        self.views: list = []       # (x, y, yaw) of each look taken
        self.tried: list = []       # (x, y, yaw) of each stand chosen since the map last grew
        self.struck: list = []      # (x, y, why) of each stand that failed, (x, y, why, yaw) of each look that could not be made from one

    def move_frame(self, d: tuple) -> None:
        super().move_frame(d)
        self.views = [(*move_xy(d, v[:2]), v[2] + d[2]) for v in self.views]
        self.tried = [(*move_xy(d, t[:2]), t[2] + d[2]) for t in self.tried]
        self.struck = [(*move_xy(d, f[:2]), f[2], *(y + d[2] for y in f[3:])) for f in self.struck]

    def _run(self, minutes: float) -> dict:
        began, legs, refusals, own = time.monotonic(), 0, 0, self.nav._own
        grown, stale = None, 0       # the map's known area when it last grew, and the looks made since
        self.tried = []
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
            known = (len(g["cells"]) - g["cells"].count("?")) * g["res_m"] ** 2
            if grown is None or known - grown >= LEAST_NEW_M2:
                grown, stale, self.tried = known, 0, []
            grown = min(grown, known)       # a map put right can lose ground
            for margin in (CELL_M, 0.0):        # a place beside a hole that the robot fits is left out only when there is another
                to = next_view(g["cells"], g["width"], g["height"], g["res_m"], g["origin"], pose, body_m=self.nav.ring_m, room_m=self.nav.pivot_obstacle_m, fov=own.field["fov_rad"],
                               near_m=own.field["near_m"], far_m=own.field["far_m"], views=tuple(self.views), failed=tuple(self.struck),
                               closed=(*((*p[:2], self.nav.ring_m + margin) for p in own.no_floor()), *((*p[:2], self.nav.fp.radius_m + margin) for p in own.not_seen())))
                if to.kind != "done":
                    break
            self.note(event="next_view", kind=to.kind, pose=[round(v, 3) for v in pose], to=[round(v, 3) for v in to.pose] if to.pose else None, expects_m2=round(to.expects_m2, 2),
                      path_m=round(to.path_m, 2), left=len(to.left), decision=decision("next_view", to.why, expects_m2=round(to.expects_m2, 2), path_m=round(to.path_m, 2)))
            if to.kind == "done":
                self.note(event="no_frontier_left", legs=legs, reason=to.reason, left=[{"at": [round(v, 2) for v in p.at], "size_m": round(p.size_m, 2), "why": p.why} for p in to.left],
                          decision=decision("no_frontier_left", f"the tour is over: {to.reason}", legs=legs, left=len(to.left)))
                break
            if stale >= STALE_LOOKS:
                reason = f"the last {stale} looks added nothing to the map"
                self.note(event="no_frontier_left", legs=legs, reason=reason, left=[{"at": [round(v, 2) for v in p.at], "size_m": round(p.size_m, 2), "why": p.why} for p in to.left],
                          decision=decision("no_frontier_left", f"the tour is over: {reason}", legs=legs, left=len(to.left), known_m2=round(known, 1)))
                break
            if to.kind == "look":
                stale += 1
                self._look_round()
                continue
            again = 1 + sum(math.dist(to.pose[:2], t[:2]) < STRIKE_M and abs(wrap(to.pose[2] - t[2])) < SAME_LOOK for t in self.tried)
            self.tried.append(tuple(to.pose))
            if again >= SAME:
                stale += 1
                self.note(event="stand_given_up", at=[round(v, 2) for v in to.pose], times=again,
                          decision=decision("stand_given_up", f"chosen {again} times and the map did not grow", times=again))
                self.struck.append((*to.pose[:2], GIVES_NOTHING, to.pose[2]))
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
                    self.attempts, tight, stale = 0, [], stale + 1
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
            if out.get("floor"):        # it backed off already, as far as it may, and the floor there still holds it: what it has not seen round it decides where it can go
                stale += 1
                self._look_round()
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
