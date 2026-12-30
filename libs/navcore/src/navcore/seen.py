"""Go to an object a remote model sees (RFC-0058 section 4, step a5): look round from where the robot stands, choose the nearest confirmed object of the kind asked, go and stand in front of it, and
look once more before saying so. The walls are the goal's prior map's; the object's place comes from the model's answers alone (`navcore.perception`, which fills the semantic map on its own thread).

Every wait counts answers by when their picture was taken, on the clock of the robot's states: an answer to an older picture says nothing about the heading, or the arrival, of now. An empty answer
never ends the search and no answer is never an empty room: a round with a heading nobody answered for is not `not_found`."""

import math

from navcore.clock import time
from navcore.decision import decision
from navcore.explorer import Explorer, wrap
from navcore.follow import FollowState, Twist
from navcore.grid import EmptyMap
from navcore.viewpoints import Viewpoints, sees_through
from worldmodel.semantic_map import CONFIRM_N, Detection, Tracked
from worldmodel.site import inside

ARRIVAL_ANSWERS = 2     # RFC-0058 D6: a model answers nothing one time in five, so one empty answer after the arrival is not enough to call the target gone
LOOK_ANSWERS = 6        # a heading is held for this many answers at most: three confirm an object, and sightings that have not by then do not agree
TARGETS = 2             # D6: the target, and once another of its kind when the first fails
POLL_S = 0.05
SURE = 0.75             # a search counts the floor out to this share of the range an object can be placed at: the paid runs of 2026-12-27 had cubes missed at the far end of it
DECIDE_ANSWERS, DECIDE_AGREE = 3, 2     # what a named thing is: so many new answers from the place to look from, and so many of them have to name it there
ECHO_S = 0.5            # the range sensor is asked for this long along one heading: several of its frames
DECIDE_STEP_M = 0.25    # with no room at the profile's distance, others this far apart are tried
VISITS = 2              # a place decided on is gone to once more when it is seen again, then not again in this goal
NEAR_LOOKS = 2          # a goal steps off at most this often to look at something it saw from too near
LEGS_LOST = 5           # a search ends after this many places the robot could not get to
TURN_S, TURN_TRIES = 8.0, 3     # one turn takes at most this long (explorer.turn's), and is corrected from rest this many times at most


class Seeker:
    def __init__(self, nav, explorer: Explorer, kind: str, name: str, seconds: float, within: list | None = None, on_target=lambda xy: None, search: bool = False, more: dict | None = None):
        """`within`: the outline of the area the goal is limited to, or None. `search`: when the look round finds nothing, go on to where the unseen floor of the map can be seen (RFC-0061).
        `more`: {kind: its name} to find in one search, `kind` and `name` among them; the search goes on until each has been driven up to (contract 1.15)."""
        self.wanted = dict(more or {kind: name})        # the kinds still to be found
        self.several = more is not None
        self.within, self.search_on = within, search
        self.views = None       # what floor a search has looked at (navcore.viewpoints)
        self.nav, self.explorer, self.on_target = nav, explorer, on_target
        self.end = time.monotonic() + seconds
        info = nav.perception_info
        self.wait_s = float(info["period_s"]) + float(info["max_answer_age_s"])     # a picture is taken within a period and its answer is of use for this long
        self.steps = math.ceil(360.0 / nav.perception_hfov_deg)
        self.face_tol = math.radians(nav.perception_hfov_deg - 360.0 / self.steps) / 2     # two neighbouring looks, each this far off, still leave no gap between their fields
        self.failed = set()
        self.gone = {}          # an object that was not where it was tracked on arrival: how often it had been seen by then
        self.tried = []         # the places of named things decided on: {kind, x, y, times, outcome, n: {object id: how often it had been seen by then}}
        self.near, self.began_ns = [], 0        # what was seen too near to be placed and looked at from further off: {kind, x, y, outcome}; when the goal began
        self.lost = 0           # places of the search the robot could not get to
        # `looked_from` keeps where the robot believed it was at each look: a later correction of the belief does not move them
        self.places, self.unanswered, self.looked_from = 1, 0, []      # of the search so far: places looked from, headings nobody answered for, the answered looks before it began (x, y, heading)

    @property
    def name(self) -> str:
        return " or ".join(self.wanted.values())

    # ---- what is known ---------------------------------------------------------------------------------------------------
    def over(self) -> bool:
        return self.nav.abort is not None or time.monotonic() >= self.end

    def now_ns(self) -> int:
        return self.nav.state.latest["t_ns"]

    def since(self, t_ns: int) -> list:
        """The answers placed so far whose picture was taken after t_ns."""
        return [a for a in list(self.nav.intake.placed) if a["captured_ns"] > t_ns]

    def sighted(self, answer: dict) -> list:
        """Where an answer has the kind, inside the area the goal is limited to: one outside it can never be the target, so it is no reason to stand and look longer."""
        return [(x, y) for k, x, y in answer["at"] if k in self.wanted and (self.within is None or inside((x, y), self.within))]

    def known(self) -> list:
        """The objects of the kinds still wanted seen often enough to go to, that have not failed, the nearest first. One seen from a single place is not sure yet: going to it is the second look."""
        pose = self.nav.loc.pose()
        with self.nav._sem_lock:
            for o in self.nav.semantic.answered():     # seen there again as often as a new object needs: the arrival's answers were wrong, and it is gone to once more
                if o.n >= self.gone.get(o.oid, math.inf) + CONFIRM_N:
                    self.gone[o.oid] = math.inf
                    self.failed.discard(o.oid)
            found = [o for o in self.nav.semantic.answered() if o.kind in self.wanted and o.oid not in self.failed and self.open(o) and (self.within is None or inside((o.x, o.y), self.within))]
        return sorted(found, key=lambda o: math.dist((o.x, o.y), pose[:2])) if pose else found

    # ---- a thing the goal names and the profile does not list ----------------------------------------------------------------
    def is_named(self, kind: str) -> bool:
        return bool(self.nav.semantic.kinds.get(kind, {}).get("named"))

    def place_of(self, o) -> dict | None:
        """The place already decided on that an object stands at: a second record beside a dropped one is that place, not a new one."""
        return next((p for p in self.tried if p["kind"] == o.kind and math.dist((p["x"], p["y"]), (o.x, o.y)) <= 2 * self.nav.limits.assoc_m), None)

    def open(self, o) -> bool:
        """Whether an object may still be gone to: a place decided on only once, and seen since as often as a new object needs."""
        p = self.place_of(o)
        return p is None or p["times"] < VISITS and o.n >= p["n"].get(o.oid, 0) + CONFIRM_N

    def close(self, o, outcome: str) -> None:
        p = self.place_of(o)
        if p is None:
            p = {"kind": o.kind, "x": o.x, "y": o.y, "times": 0, "n": {}}
            self.tried.append(p)
        p["times"], p["outcome"], p["n"][o.oid] = p["times"] + 1, outcome, o.n

    def unchecked(self) -> str:
        """What a search has to add when it could not look at something it saw: it has not looked everywhere."""
        left = [p for p in self.tried + self.near if p["outcome"] == "unchecked" and p["kind"] in self.wanted]
        return "".join(f"; what may be the {self.wanted[p['kind']]} at {p['x']:.1f}, {p['y']:.1f} could not be checked" for p in left)

    def decide(self, obj) -> tuple:
        """("it", the object where the near answers have it), ("not_it", why) or ("unchecked", why): what a named thing is, decided from where it is whole in the picture and has a depth, and from
        another place than it was seen from so far. The same view gives the same mistake again, and one answer beside a thing says little (find-things run 2, 2026-12-30: a teddy bear taken for a ball)."""
        band, nav, name = self.nav.decide, self.nav, self.wanted[obj.kind]
        if band is None:
            return "unchecked", "the profile has no distance to decide a named thing from"
        with nav._sem_lock:
            before = list(obj.seen_from)
        d, why = self.stand_off(obj, band.at_m, band.near_m, band.far_m, before)
        if d is None:
            return "unchecked", why
        nav.intake.moving = False
        t_ns, until, near = self.now_ns(), time.monotonic() + self.wait_s, 2 * nav.limits.assoc_m
        n, at = 0, []
        while not self.over() and time.monotonic() < until and not nav.intake.final:
            got = self.since(t_ns)[:DECIDE_ANSWERS]
            if len(got) > n:
                n, until = len(got), time.monotonic() + self.wait_s
                at = [min(own, key=lambda q: math.dist(q, (obj.x, obj.y))) for a in got if (own := [(x, y) for k, x, y in a["at"] if k == obj.kind and math.dist((x, y), (obj.x, obj.y)) <= near])]
                if len(at) >= DECIDE_AGREE:
                    with nav._sem_lock:
                        same = [o for o in nav.semantic.objects if o.kind == obj.kind and not o.gone]
                    return "it", min(same, key=lambda o: math.dist((o.x, o.y), at[-1]), default=obj)
                if n - len(at) > DECIDE_ANSWERS - DECIDE_AGREE:
                    return "not_it", f"{n - len(at)} of {n} answers from {d:.2f} m do not have the {name} there"
            nav.keep_lease()
            time.sleep(POLL_S)
        return "unchecked", f"{n} answers came at the place to look from, too few to decide"

    def stand_off(self, obj, first_m: float, near_m: float, far_m: float, apart=()) -> tuple:
        """Drive to a place `first_m` from an object with a clear line to it, or as near that as there is room for between the two others: (the distance, None), or (None, why not)."""
        nav, why = self.nav, "no place to look at it from"
        others = [first_m + s * k * DECIDE_STEP_M for k in range(1, int((far_m - near_m) / DECIDE_STEP_M) + 2) for s in (-1, 1)]
        for d in [first_m, *(d for d in others if near_m <= d <= far_m)]:
            if self.over():
                return None, "the time was spent"
            try:
                costs = self.costs()
            except EmptyMap:
                return None, "the map is empty"
            out = self.explorer.go_to_object(obj, nav.loc.pose(), costs, timeout_s=max(self.end - time.monotonic(), 0.0), face=self.face, back_m=d - nav.decide.radius_m - nav.limits.stand_m,
                                             apart=apart, sees=lambda p: self.clear(p, obj))
            if out["status"] == "reached":
                return d, None
            why = out.get("why") or out["status"]
        return None, why

    def too_near(self) -> tuple | None:
        """The latest named thing seen from nearer than the camera measures and not looked at since: (it, half the stretch it may stand in), or None. It is between the robot and the floor it hides."""
        r = 2 * self.nav.limits.assoc_m
        for a in reversed(self.since(self.began_ns)):
            for kind, fx, fy in a.get("too_near", ()):
                (sx, sy), x, y = a["stood"], (a["stood"][0] + fx) / 2, (a["stood"][1] + fy) / 2
                known = any(p["kind"] == kind and math.dist((p["x"], p["y"]), (x, y)) <= r for p in self.near + self.tried)
                if kind in self.wanted and self.is_named(kind) and not known and (self.within is None or inside((x, y), self.within)):
                    part = Detection(kind=kind, x=x, y=y, radius=self.nav.decide.radius_m, z0=0.0, z1=0.1, range_m=0.0, confidence=0.0, source="too_near").part()
                    return Tracked(f"{kind}_near", kind, x, y, [part]), math.dist((sx, sy), (fx, fy)) / 2
        return None

    def from_further(self) -> bool:
        """Whether a named thing is known after a look from further off at one seen from too near: that has a direction and no place, so the robot drives to where it would have one, by the ordinary
        route, and looks. What it sees there is decided like any other sighting; the near answer itself confirms nothing (the ball of 2026-12-30: named four times from 0.33 m, and driven past)."""
        if not any(a.get("too_near") for a in self.since(self.began_ns)):
            return bool(self.known())
        nav, band = self.nav, self.nav.decide
        while band is not None and len(self.near) < NEAR_LOOKS and not self.known() and not self.over() and not nav.intake.final:
            got = self.too_near()
            if got is None:
                return False
            obj, half = got
            nav.intake.moving = True
            d, why = self.stand_off(obj, band.at_m + half, band.near_m + half, band.far_m - half)
            answers = 0
            if d is not None:
                for _ in range(ARRIVAL_ANSWERS):        # one empty answer is not nothing there
                    answers += self.look_here()
                    if self.known():
                        break
                if answers and self.views is not None:
                    x, y, yaw = nav.loc.pose()
                    self.views.seen |= self.views.sector((x, y), yaw, math.radians(nav.perception_hfov_deg) / 2)
            outcome = "seen" if self.known() else "not_it" if answers else "unchecked"
            self.near.append({"kind": obj.kind, "x": obj.x, "y": obj.y, "outcome": outcome})
            self.explorer.note(event="from_further", kind=obj.kind, at=[round(obj.x, 2), round(obj.y, 2)], from_m=None if d is None else round(d, 2), answers=answers, outcome=outcome, why=why,
                               decision=decision("from_further", f"the {self.wanted[obj.kind]} was seen from too near to say where: look again from further off", outcome=outcome))
        return bool(self.known())

    def clear(self, p: tuple, obj) -> bool:
        """No wall of the map between a place to look from and the near side of the thing: behind one the camera has nothing there, and nothing would read as another thing."""
        raw = getattr(self.nav, "_map_raw", None)
        if raw is None:
            return True
        d = math.dist(p, (obj.x, obj.y))
        t = max(d - self.nav.decide.radius_m, 0.0) / d if d else 0.0
        return sees_through(raw, p, (p[0] + (obj.x - p[0]) * t, p[1] + (obj.y - p[1]) * t))

    def stands_there(self, obj) -> bool:
        """Whether the range sensor has something where the thing is: straight ahead, then a cone's width to each side, since this near a few centimetres of placing error put it outside the cone."""
        x, y, _ = self.nav.loc.pose()
        ahead, cone = math.atan2(obj.y - y, obj.x - x), 2 * getattr(self.nav.range, "half_cone_rad", 0.0)
        for turn in (0.0, cone, -cone) if cone else (0.0,):
            if self.over() or turn and not self.face(wrap(ahead + turn)):
                break
            until = time.monotonic() + ECHO_S
            while time.monotonic() < until:
                if self.nav.something_at(obj):
                    self.explorer.note(event="stands_there", object=obj.oid, there=True, turned_deg=round(math.degrees(turn), 1))
                    return True
                self.nav.keep_lease()
                time.sleep(POLL_S)
        self.explorer.note(event="stands_there", object=obj.oid, there=False, turned_deg=None)
        return False

    def visit_named(self, obj) -> tuple:
        """`visit` for a named thing: decided first, then driven up to, where only that something still stands there is asked."""
        name = self.wanted[obj.kind]
        outcome, got = self.decide(obj)
        self.explorer.note(event="decided", object=obj.oid, kind=obj.kind, outcome=outcome, why=got if outcome != "it" else None,
                           decision=decision("decided", f"it is the {name}" if outcome == "it" else got, object=obj.oid, outcome=outcome))
        if outcome != "it":
            self.close(obj, outcome)
            if outcome == "not_it":
                with self.nav._sem_lock:
                    self.nav.semantic.drop(obj.oid, obj.last_t)
            return None, f"{outcome}: {got}"
        place = self.place_of(got)
        if place is not None:
            place["outcome"] = outcome
        self.nav.intake.moving = True
        out = self.go(got)
        self.nav.intake.moving = False
        if out["status"] == "reached" and self.stands_there(got):
            with self.nav._sem_lock:
                self.nav.semantic.stood_at(got.oid)
            return {"object": {"id": got.oid, "seed": None, "kind": got.kind, "x": round(got.x, 3), "y": round(got.y, 3), "label": None, "frame": "site"},
                    "stand": dict(zip(("x", "y", "yaw"), out["stand"]), frame="site"), "seen_on_arrival": True}, None
        last = f"the {name} was seen from near by, and nothing stands there on arrival" if out["status"] == "reached" else f"the {name} was found but the robot could not get to it: {out.get('why') or out['status']}"
        self.explorer.note(event="target_failed", object=got.oid, why=last, decision=decision("target_failed", last, object=got.oid))
        self.failed |= {obj.oid, got.oid}
        return None, last

    def find_named(self) -> tuple:
        """`find` for a named thing: a wrong guess costs the drive to look at it and no more, and the search goes on. `not_found` only when all that was seen was decided on."""
        ok, why = self.look_round()
        last = None
        while ok and not self.over():
            known = self.known()
            if known:
                stood, said = self.visit(known)
                if stood:
                    return "reached", None, stood
                last = last if said.startswith(("not_it", "unchecked")) else said
            elif self.search_on:
                ok, why = self.search(0)
            else:
                ok, why = False, self.nothing(0)
        if ok:
            why = "failed", "the time was spent"
        state, reason = why
        left = self.unchecked()
        return "failed" if last or left else state, (last or reason) + left, None

    # ---- turning ---------------------------------------------------------------------------------------------------------
    def face(self, heading: float) -> bool:
        """Turn on the spot to a heading of the map, slowing down before it (the locomotion plugin's own steering), come to rest and correct what the robot coasted: a look counts for the field the
        camera really has. `explorer.turn` stops the command near the angle and coasts on, which a survey can take and a look cannot. False with no room to turn."""
        if not self.explorer.room_to_turn():
            return False
        nav = self.nav
        for _ in range(TURN_TRIES):
            follow, began = FollowState(), time.monotonic()
            while not self.over() and time.monotonic() - began < TURN_S:
                yaw = nav.loc.pose()[2]
                err = wrap(heading - yaw)
                if abs(err) <= self.face_tol:
                    break
                nav.move(Twist(0.0, nav.locomotion.drive(err, yaw, time.monotonic(), follow, False, True, False).vyaw))
                time.sleep(2 * POLL_S)
            nav.come_to_rest()
            if self.over() or abs(wrap(heading - nav.loc.pose()[2])) <= self.face_tol:
                break
        return True

    # ---- looking ---------------------------------------------------------------------------------------------------------
    def look_here(self) -> int:
        """Hold still until the kind is confirmed, or an answer to a picture taken here does not have it; a sighting holds the robot until it is confirmed, one miss allowed.
        Returns how many answers this heading had."""
        self.nav.intake.moving = False
        try:
            return self.answered_here()
        finally:
            self.nav.intake.moving = True

    def answered_here(self) -> int:
        t_ns, until = self.now_ns(), time.monotonic() + self.wait_s
        n = 0
        while not self.over() and time.monotonic() < until and not self.known():
            if self.nav.intake.final:
                break
            got = self.since(t_ns)
            if len(got) > n:
                n, until = len(got), time.monotonic() + self.wait_s
                sightings = sum(bool(self.sighted(a)) for a in got)
                if sightings == 0 or n - sightings > 1 or n >= LOOK_ANSWERS:
                    break
            self.nav.keep_lease()
            time.sleep(POLL_S)
        return n

    def glimpses(self, t_ns: int) -> list:
        """The bearings on the map, from where the robot stands, of every sighting of the kind in the pictures taken after t_ns, one cut by the picture's side too: there it is worth a look."""
        x, y, _ = self.nav.loc.pose()
        return [math.atan2(oy - y, ox - x) for a in self.since(t_ns) for ox, oy in self.sighted(a) + self.sighted({"at": a.get("toward", ())})]

    def look_round(self) -> tuple:
        """(whether the kind is confirmed, why not): `steps` headings, a camera's field apart, each held until it is answered for. A round that confirms nothing is made once more, the headings
        towards a sighting first (one made while turning counts as well): a model misses an object in plain view (2 of 8 paid goals, 2026-12-27), so one empty answer is not an empty heading."""
        first, began_ns = self.nav.loc.pose()[2], self.now_ns()
        looks = [{"step": k + 1, "heading": wrap(first + 2 * math.pi * k / self.steps), "answers": 0} for k in range(self.steps)]
        for event in ("look_round", "look_again"):
            if event == "look_again" and self.search_on and not self.glimpses(began_ns):
                break       # nothing was glimpsed here: a search has better places to look from than this one again
            if event == "look_again":
                glimpses = self.glimpses(began_ns)
                looks.sort(key=lambda q: -sum(abs(wrap(b - q["heading"])) <= math.pi / self.steps for b in glimpses))
            for n, look in enumerate(looks):
                if self.over() or self.nav.intake.final:
                    break
                if (n or event == "look_again") and not self.face(look["heading"]):
                    return False, ("failed", "no room to turn and look round")
                stood = self.nav.loc.pose()
                answers = self.look_here()
                look["answers"] += answers
                if answers:
                    self.looked_from.append(stood)
                self.explorer.note(event=event, step=look["step"], of=self.steps, heading_deg=round(math.degrees(self.nav.loc.pose()[2]), 1), answers=answers,
                                   confirmed=bool(self.known()))
                if self.known():
                    return True, None
        if self.from_further():
            return True, None
        self.looked_from = []       # the round is complete: the search counts all the floor round here
        unanswered = sum(q["answers"] == 0 for q in looks)
        if self.search_on and not self.over() and not self.nav.intake.final and self.nav.intake.counts["placed"]:
            return self.search(unanswered)
        return False, self.nothing(unanswered)

    def costs(self):
        return self.nav.grid().with_points(self.nav.blocked + self.nav.semantic_points())

    def search(self, unanswered: int) -> tuple:
        """(whether the kind is confirmed, why not): from place to place, each the one that shows the most unseen floor for the way to it, looking only along the headings that show some (or that
        had a sighting), until the kind is confirmed, no place is worth the drive, or the time or the calls are spent."""
        nav = self.nav
        self.unanswered += unanswered
        half = math.radians(nav.perception_hfov_deg) / 2
        costs = self.costs()
        views = self.views
        if views is None:
            views = self.views = Viewpoints(nav._map_raw, SURE * float(nav.perception_info["range_m"]), nav.pivot_obstacle_m, lambda p: self.within is None or inside(p, self.within))
            if self.looked_from:        # the round was left for an object: only the headings it had an answer for are seen
                for x, y, heading in self.looked_from:
                    views.seen |= views.sector((x, y), heading, half)
            else:
                views.seen |= views.view(nav.loc.pose()[:2])
        began_ns = self.now_ns()
        while not self.over() and not nav.intake.final and self.lost < LEGS_LOST:
            costs = self.costs()
            best = views.next(costs, nav.loc.pose()[:2])
            if best is None:
                break
            stand, gain = best
            self.explorer.note(event="search", to=[round(v, 2) for v in stand], seen=round(views.share(), 3), places=self.places,
                               decision=decision("search", f"no {self.name} yet: the place that shows the most unseen floor for the way to it", gain=round(gain, 3), seen=round(views.share(), 3)))
            out = nav.go_to(stand, max(self.end - time.monotonic(), 0.0))
            if self.known():
                return True, None
            if out["status"] != "reached":
                self.lost += 1
                views.drop(costs, stand)
                self.explorer.note(event="search_leg_failed", to=[round(v, 2) for v in stand], why=out.get("why") or out["status"])
                continue
            self.places += 1
            at, yaw = nav.loc.pose()[:2], nav.loc.pose()[2]
            headings = [wrap(yaw + 2 * math.pi * k / self.steps) for k in range(self.steps)]
            for heading in headings:
                glimpsed = any(abs(wrap(b - heading)) <= math.pi / self.steps for b in self.glimpses(began_ns))
                shows = views.sector(at, heading, half)
                if not shows and not glimpsed:
                    continue
                if self.over() or nav.intake.final:
                    break
                if not self.face(heading):
                    break
                stood = nav.loc.pose()          # where the turn really ended: up to `face_tol` from the heading asked
                answers = self.look_here()
                self.explorer.note(event="look_round", step=headings.index(heading) + 1, of=self.steps, heading_deg=round(math.degrees(nav.loc.pose()[2]), 1), answers=answers,
                                   confirmed=bool(self.known()))
                if answers:
                    views.seen |= views.sector(stood[:2], stood[2], half)
                self.unanswered += not answers and not self.known()
                stepped = len(self.near)
                if self.known() or self.from_further():
                    return True, None
                if len(self.near) > stepped:
                    break       # it drove off to look: the headings left are another place's
            views.drop(costs, stand)
        return False, self.nothing(self.unanswered, self.places)

    def nothing(self, unanswered: int, places: int = 0) -> tuple:
        """(state, reason) of a search that confirmed nothing; `places`: how many it looked from, 0 for the look round from the start alone."""
        intake = self.nav.intake
        if intake.final:
            return "failed", self.model_failed() + (f"; {self.looked(places)}" if places else "")
        if unanswered and intake.counts["unavailable"] or not intake.counts["placed"]:
            return "failed", self.model_failed()
        far = any(k in self.wanted for k in intake.far)
        over = "the time is spent" if time.monotonic() >= self.end else "the robot looked all round twice from where it stood"
        if places:
            over = self.looked(places) + ("; the time is spent" if time.monotonic() >= self.end else "")
        return "not_found", f"no {self.name} found; {over}" + ("; one was seen, too far to say where" if far else "") + (f"; {unanswered} headings had no answer" if unanswered else "")

    def looked(self, places: int) -> str:
        return f"looked from {places} place{'s' * (places != 1)} and saw {self.views.share():.0%} of the floor that can be seen" + (f"; {self.lost} places could not be reached" if self.lost else "")

    def model_failed(self) -> str:
        """The reason of a goal the model let down (RFC-0053 Q39): whose limit it was when no further call is allowed (the goal's time, the mission's money, the key's own cap: each is put right elsewhere), else the latest cause it gave."""
        intake = self.nav.intake
        reasons = intake.counts["unavailable"]
        why = intake.final if intake.final and intake.final != "answer" else intake.why
        code = {"goal_cap": "perception_over_budget", "mission_budget": "perception_mission_budget", "over_budget": "perception_key_budget"}.get(why)
        if code:
            return f"{code}: no further call to the model is allowed in this goal, and no {self.name} is confirmed"
        return f"perception_{why or 'no_answer'}: the model did not answer for all the robot looked at, so nothing can be said of what is there ({reasons or 'no answer at all'})"

    # ---- going -----------------------------------------------------------------------------------------------------------
    def go(self, obj) -> dict:
        """To a place to stand at the object. When that one could not be reached and the range sensor reads the object nearer than the camera placed it, once more to one that much farther back."""
        nav, back = self.nav, 0.0
        while True:
            try:
                costs = self.costs()
            except EmptyMap:
                return {"status": "refused", "why": "the map is empty"}
            out = self.explorer.go_to_object(obj, nav.loc.pose(), costs, timeout_s=max(self.end - time.monotonic(), 0.0), face=self.face, back_m=back)
            if not back and out["status"] in ("refused", "stalled") and not self.over():
                back = nav.nearer_than_placed(obj)
                if back:
                    self.explorer.note(event="stand_back", object=obj.oid, back_m=round(back, 3), why=out.get("why"),
                                       decision=decision("stand_back", "the range sensor reads the object nearer than it was placed: a place to stand that much farther back", back_m=round(back, 3)))
                    continue
            if out["status"] != "refused" or self.over() or not nav.second_look(nav.loc.pose(), (obj.x, obj.y)):
                return out

    def still_there(self, obj) -> str | None:
        """None when an answer to a picture taken after the arrival has the target within `assoc_m` of where it was tracked, cut by the picture's side or not; else why not."""
        self.nav.intake.moving = False
        t_ns, at, until = self.now_ns(), (obj.x, obj.y), time.monotonic() + self.wait_s * ARRIVAL_ANSWERS
        self.arrived_ns = t_ns
        while not self.over() and time.monotonic() < until:
            got = self.since(t_ns)
            if any(k == obj.kind and math.dist((x, y), at) <= self.nav.limits.assoc_m for a in got for k, x, y in [*a["at"], *a.get("toward", ())]):
                return None
            if len(got) >= ARRIVAL_ANSWERS:
                return f"target_not_where_it_was: the robot stands where the {self.wanted[obj.kind]} was seen and {len(got)} answers do not have it there"
            if self.nav.intake.final:
                break
            self.nav.keep_lease()
            time.sleep(POLL_S)
        return f"target_not_checked: the robot stands where the {self.wanted[obj.kind]} was seen and no answer after its arrival says it is still there"

    def beside(self, kind: str) -> None:
        """The arrival's answers have the kind, but not where it was tracked: from far off a small error of the heading puts a thing beside its place, and the robot now stands near the real one. Hold still
        until that one is seen often enough to be gone to, so that the search does not drive away from what it is looking at (free-place-1, 2026-12-30: 0.30 m from the cube, seen 0.19 m from its place)."""
        if not any(k == kind and (self.within is None or inside((x, y), self.within)) for a in self.since(self.arrived_ns) for k, x, y in a["at"]):
            return
        self.nav.intake.moving = False
        n, until = len(self.since(self.arrived_ns)), time.monotonic() + self.wait_s
        most = n + LOOK_ANSWERS
        while not self.over() and time.monotonic() < until and n < most and not self.nav.intake.final and not any(o.kind == kind for o in self.known()):
            got = len(self.since(self.arrived_ns))
            if got > n:
                n, until = got, time.monotonic() + self.wait_s
            self.nav.keep_lease()
            time.sleep(POLL_S)
        self.explorer.note(event="seen_beside", kind=kind, answers=n, found=any(o.kind == kind for o in self.known()))

    def run(self) -> tuple:
        """(state, reason, result) of the goal. While it runs the vision process is told when the robot drives and when it stands to look, so that few pictures are spent on the way."""
        self.began_ns = self.now_ns()
        try:
            return self.find_several() if self.several else self.find()
        finally:
            self.nav.intake.moving = False

    def find(self) -> tuple:
        if self.is_named(next(iter(self.wanted))):
            return self.find_named()
        ok, why = self.look_round()
        if not ok:
            return (*why, None)
        last = None
        for _ in range(TARGETS):
            known = self.known()
            if not known or self.over():
                break
            stood, last = self.visit(known)
            if stood:
                return "reached", None, stood
        return "failed", last or "the time was spent before the robot could go to it", None

    def visit(self, known: list) -> tuple:
        """Go to the nearest of the known objects and look once more: (what the goal answers of it, None), or (None, why not), and it is not tried again."""
        obj, others = known[0], [{"id": o.oid, "kind": o.kind, "x": round(o.x, 3), "y": round(o.y, 3), "frame": "site"} for o in known[1:]]
        name = self.wanted[obj.kind]
        self.on_target((obj.x, obj.y))
        self.explorer.note(event="target", object=obj.summary(), candidates=others,
                           decision=decision("target", f"the nearest {name} of {len(known)} confirmed", object=obj.oid, known=len(known)))
        self.nav.intake.moving = True
        if self.is_named(obj.kind):
            stood, last = self.visit_named(obj)
            return ({**stood, "candidates": others}, None) if stood else (None, last)
        out = self.go(obj)
        if out["status"] == "reached":
            last = self.still_there(obj)
            if last is not None:
                self.gone.setdefault(obj.oid, obj.n)
                if last.startswith("target_not_where_it_was"):
                    with self.nav._sem_lock:
                        self.nav.semantic.drop(obj.oid, obj.last_t)
            else:
                with self.nav._sem_lock:
                    self.nav.semantic.stood_at(obj.oid)
                stand = out["stand"]
                return {"object": {"id": obj.oid, "seed": None, "kind": obj.kind, "x": round(obj.x, 3), "y": round(obj.y, 3), "label": None, "frame": "site"},
                        "stand": {"x": stand[0], "y": stand[1], "yaw": stand[2], "frame": "site"}, "candidates": others, "seen_on_arrival": True}, None
        else:
            last = f"the {name} was found but the robot could not get to it: {out.get('why') or out['status']}"
        self.explorer.note(event="target_failed", object=obj.oid, why=last, decision=decision("target_failed", last, object=obj.oid))
        self.failed.add(obj.oid)
        if last.startswith("target_not_where_it_was"):
            self.beside(obj.kind)
        return None, last

    def find_several(self) -> tuple:
        """One tour for every kind wanted: each object confirmed on it is driven up to and checked as one alone is, and the tour goes on from there with the kinds left and the floor not seen yet.
        `not_found` only when the tour is complete; one cut short by the time, the calls or places the robot could not get to has failed, and says what it did find."""
        found, missed = [], {}
        ok, why = self.look_round()
        while ok and self.wanted and not self.over():
            known = self.known()
            if not known:
                ok, why = self.search(0)
                continue
            stood, last = self.visit(known)
            if stood:
                found.append({k: stood[k] for k in ("object", "stand")})
                missed.pop(known[0].kind, None)
                del self.wanted[known[0].kind]
            else:
                missed[known[0].kind] = last
        share = self.views.share() if self.views else None
        result = {"found": found, "missing": list(self.wanted), "seen_share": None if share is None else round(share, 3), "seen_but": missed}
        if not self.wanted:
            return "reached", None, result
        state, reason = why or ("failed", f"the time was spent, and no {self.name} is found")
        cut = time.monotonic() >= self.end or self.lost >= LEGS_LOST
        return "failed" if state == "not_found" and (cut or self.unchecked()) else state, reason + "".join(f"; {w}" for w in missed.values()), result
