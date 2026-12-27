"""Go to an object a remote model sees (RFC-0058 section 4, step a5): look round from where the robot stands, choose the nearest confirmed object of the kind asked, go and stand in front of it, and
look once more before saying so. The walls are the goal's prior map's; the object's place comes from the model's answers alone (`navcore.perception`, which fills the semantic map on its own thread).

Every wait counts answers by when their picture was taken, on the clock of the robot's states: an answer to an older picture says nothing about the heading, or the arrival, of now. An empty answer
never ends the search and no answer is never an empty room: a round with a heading nobody answered for is not `not_found`."""

import math
import time

from navcore.decision import decision
from navcore.explorer import Explorer, wrap
from navcore.follow import FollowState, Twist
from navcore.grid import EmptyMap
from worldmodel.site import inside

ARRIVAL_ANSWERS = 2     # RFC-0058 D6: a model answers nothing one time in five, so one empty answer after the arrival is not enough to call the target gone
TARGETS = 2             # D6: the target, and once another of its kind when the first fails
POLL_S = 0.05
TURN_S, TURN_TRIES = 8.0, 3     # one turn takes at most this long (explorer.turn's), and is corrected from rest this many times at most


class Seeker:
    def __init__(self, nav, explorer: Explorer, kind: str, name: str, seconds: float, within: list | None = None, on_target=lambda xy: None):
        """`within`: the outline of the area the goal is limited to, or None."""
        self.within = within
        self.nav, self.explorer, self.kind, self.name, self.on_target = nav, explorer, kind, name, on_target
        self.end = time.monotonic() + seconds
        info = nav.perception_info
        self.wait_s = float(info["period_s"]) + float(info["max_answer_age_s"])     # a picture is taken within a period and its answer is of use for this long
        self.steps = math.ceil(360.0 / nav.perception_hfov_deg)
        self.face_tol = math.radians(nav.perception_hfov_deg - 360.0 / self.steps) / 2     # two neighbouring looks, each this far off, still leave no gap between their fields
        self.failed = set()

    # ---- what is known ---------------------------------------------------------------------------------------------------
    def over(self) -> bool:
        return self.nav.abort is not None or time.monotonic() >= self.end

    def now_ns(self) -> int:
        return self.nav.state.latest["t_ns"]

    def since(self, t_ns: int) -> list:
        """The answers placed so far whose picture was taken after t_ns."""
        return [a for a in list(self.nav.intake.placed) if a["captured_ns"] > t_ns]

    def known(self) -> list:
        """The confirmed objects of the kind that have not failed, the nearest first."""
        pose = self.nav.loc.pose()
        with self.nav._sem_lock:
            found = [o for o in self.nav.semantic.confirmed() if o.kind == self.kind and o.oid not in self.failed and (self.within is None or inside((o.x, o.y), self.within))]
        return sorted(found, key=lambda o: math.dist((o.x, o.y), pose[:2])) if pose else found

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
        t_ns, until = self.now_ns(), time.monotonic() + self.wait_s
        n = 0
        while not self.over() and time.monotonic() < until and not self.known():
            if self.nav.intake.final:
                break
            got = self.since(t_ns)
            if len(got) > n:
                n, until = len(got), time.monotonic() + self.wait_s
                sightings = sum(any(k == self.kind for k, _, _ in a["at"]) for a in got)
                if sightings == 0 or n - sightings > 1:
                    break
            time.sleep(POLL_S)
        return n

    def glimpses(self, t_ns: int) -> list:
        """The bearings on the map, from where the robot stands, of every sighting of the kind in the pictures taken after t_ns."""
        x, y, _ = self.nav.loc.pose()
        return [math.atan2(oy - y, ox - x) for a in self.since(t_ns) for k, ox, oy in a["at"] if k == self.kind]

    def look_round(self) -> tuple:
        """(whether the kind is confirmed, why not): `steps` headings, a camera's field apart, each held until it is answered for. A round that confirms nothing is made once more, the headings
        towards a sighting first (one made while turning counts as well): a model misses an object in plain view (2 of 8 paid goals, 2026-12-27), so one empty answer is not an empty heading."""
        first, began_ns = self.nav.loc.pose()[2], self.now_ns()
        looks = [{"step": k + 1, "heading": wrap(first + 2 * math.pi * k / self.steps), "answers": 0} for k in range(self.steps)]
        for event in ("look_round", "look_again"):
            if event == "look_again":
                glimpses = self.glimpses(began_ns)
                looks.sort(key=lambda q: -sum(abs(wrap(b - q["heading"])) <= math.pi / self.steps for b in glimpses))
            for n, look in enumerate(looks):
                if self.over() or self.nav.intake.final:
                    break
                if (n or event == "look_again") and not self.face(look["heading"]):
                    return False, ("failed", "no room to turn and look round")
                answers = self.look_here()
                look["answers"] += answers
                self.explorer.note(event=event, step=look["step"], of=self.steps, heading_deg=round(math.degrees(self.nav.loc.pose()[2]), 1), answers=answers,
                                   confirmed=bool(self.known()))
                if self.known():
                    return True, None
        return False, self.nothing(sum(q["answers"] == 0 for q in looks))

    def nothing(self, unanswered: int) -> tuple:
        """(state, reason) of a search that confirmed nothing."""
        intake = self.nav.intake
        if intake.final:
            return "failed", self.model_failed()
        if unanswered and intake.counts["unavailable"] or not intake.counts["placed"]:
            return "failed", self.model_failed()
        far = any(k == self.kind for k in intake.far)
        over = "the time is spent" if time.monotonic() >= self.end else "the robot looked all round twice from where it stood"
        return "not_found", f"no {self.name} found; {over}" + ("; one was seen, too far to say where" if far else "") + (f"; {unanswered} headings had no answer" if unanswered else "")

    def model_failed(self) -> str:
        """The reason of a goal the model let down (RFC-0053 Q39): `perception_over_budget` when the calls were spent, else the latest cause it gave."""
        intake = self.nav.intake
        reasons = intake.counts["unavailable"]
        why = intake.final if intake.final and intake.final != "answer" else intake.why
        if why in ("goal_cap", "over_budget"):
            return f"perception_over_budget: no further call to the model is allowed in this goal, and no {self.name} is confirmed"
        return f"perception_{why or 'no_answer'}: the model did not answer for all the robot looked at, so nothing can be said of what is there ({reasons or 'no answer at all'})"

    # ---- going -----------------------------------------------------------------------------------------------------------
    def go(self, obj) -> dict:
        nav = self.nav
        try:
            costs = nav.grid().with_points(nav.blocked + nav.semantic_points())
        except EmptyMap:
            return {"status": "refused", "why": "the map is empty"}
        return self.explorer.go_to_object(obj, nav.loc.pose(), costs, timeout_s=max(self.end - time.monotonic(), 0.0), face=self.face)

    def still_there(self, obj) -> str | None:
        """None when an answer to a picture taken after the arrival has the target within `assoc_m` of where it was tracked; else why not."""
        t_ns, at, until = self.now_ns(), (obj.x, obj.y), time.monotonic() + self.wait_s * ARRIVAL_ANSWERS
        while not self.over() and time.monotonic() < until:
            got = self.since(t_ns)
            if any(k == self.kind and math.dist((x, y), at) <= self.nav.limits.assoc_m for a in got for k, x, y in a["at"]):
                return None
            if len(got) >= ARRIVAL_ANSWERS:
                return f"target_not_where_it_was: the robot stands where the {self.name} was seen and {len(got)} answers do not have it there"
            if self.nav.intake.final:
                break
            time.sleep(POLL_S)
        return f"target_not_checked: the robot stands where the {self.name} was seen and no answer after its arrival says it is still there"

    def run(self) -> tuple:
        """(state, reason, result) of the goal."""
        ok, why = self.look_round()
        if not ok:
            return (*why, None)
        last = None
        for _ in range(TARGETS):
            known = self.known()
            if not known or self.over():
                break
            obj, others = known[0], [{"id": o.oid, "kind": o.kind, "x": round(o.x, 3), "y": round(o.y, 3), "frame": "site"} for o in known[1:]]
            self.on_target((obj.x, obj.y))
            self.explorer.note(event="target", object=obj.summary(), candidates=others,
                               decision=decision("target", f"the nearest {self.name} of {len(known)} confirmed", object=obj.oid, known=len(known)))
            out = self.go(obj)
            if out["status"] == "reached":
                last = self.still_there(obj)
                if last is None:
                    stand = out["stand"]
                    return "reached", None, {"object": {"id": obj.oid, "seed": None, "kind": obj.kind, "x": round(obj.x, 3), "y": round(obj.y, 3), "label": None, "frame": "site"},
                                             "stand": {"x": stand[0], "y": stand[1], "yaw": stand[2], "frame": "site"}, "candidates": others, "seen_on_arrival": True}
            else:
                last = f"the {self.name} was found but the robot could not get to it: {out.get('why') or out['status']}"
            self.explorer.note(event="target_failed", object=obj.oid, why=last, decision=decision("target_failed", last, object=obj.oid))
            self.failed.add(obj.oid)
        return "failed", last or "the time was spent before the robot could go to it", None
