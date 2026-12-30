"""The worlds people make, over the API (RFC-0063). The store and the builder are `worlds`; this turns their answers and refusals into the Workshop's. A world is kept here, in the Workshop's state;
Mission Control reads it through the Observatory's /workshop/ and sends its content to a robot's host service, and each run keeps its own copy for the replay.

What a robot can do in a world depends on the robot, which the Workshop does not know: who asks gives the four numbers of its profile (`robot=height,lethal,inflate,cell`, metres)."""

import math
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as NotYet
from pathlib import Path

from worlds import build, check, cli
from worlds.store import WorldError, WorldStore

STATUS = {"not_found": 404, "stale": 409, "too_many": 409, "bad_request": 400, "broken": 500}
ROBOT = ("height_m", "lethal_m", "inflate_m", "cell_m")
KEPT = 200
ANSWER_S = 2.0         # a list waits this long for the checks it lacks: the Observatory, which forwards it, gives the whole answer 5 s


class Refusal(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def robot_of(text: str | None) -> dict | None:
    if text is None:
        return None
    try:
        v = [float(x) for x in text.split(",")]
        ok = len(v) == 4 and all(math.isfinite(x) and 0.001 <= x <= 10 for x in v) and v[3] >= 0.01
    except ValueError:
        ok = False
    if not ok:
        raise Refusal(400, "bad_request", "robot is four numbers in metres from its profile: height, lethal, inflate, cell")
    return dict(zip(ROBOT, v))


class Worlds:
    def __init__(self, root: Path, clock=None):
        self.store = WorldStore(root, clock)
        self._facts: dict = {}          # (world file, robot) -> the check, done or still running: a world file never changes, so neither does what it says
        self._lock = threading.Lock()
        self._checks = ThreadPoolExecutor(1, "world-check")     # one at a time: a warehouse takes seconds, and two pages asking are not twice the work

    def _said(self, fn):
        try:
            return fn()
        except build.StepError as exc:
            raise Refusal(422, "bad_step", str(exc)) from None
        except WorldError as exc:
            raise Refusal(STATUS[exc.code], "world_" + exc.code if exc.code != "bad_request" else exc.code, str(exc)) from None
        except (ValueError, KeyError, TypeError) as exc:
            raise Refusal(400, "bad_request", str(exc)) from None
        except OSError as exc:
            raise Refusal(500, "worlds_unreadable", str(exc)) from None

    def facts(self, scene: str, description: dict, robot: dict) -> dict:
        return self._check(scene, description, robot).result()

    def _check(self, scene: str, description: dict, robot: dict) -> Future:
        """The check of one world for one robot, started if it was not. One that failed is started again."""
        key = (scene, *robot.values())
        with self._lock:
            f = self._facts.get(key)
            if f is None or (f.done() and f.exception() is not None):
                if key not in self._facts and len(self._facts) >= KEPT:
                    self._facts.pop(next(iter(self._facts)))
                f = self._facts[key] = self._checks.submit(check.check, description, robot)
            return f

    def list(self, robot: str | None = None) -> dict:
        """The worlds, each with its `facts` for `robot`; `checking: true` in their place where the check is not done within ANSWER_S. It goes on, so asking again gets them."""
        r = robot_of(robot)

        def go():
            out = self.store.list()
            if r is None:
                return out
            asked = [(w, self._check(w["scene"], self.store.description(w["id"]), r)) for w in out["worlds"]]
            until = time.monotonic() + ANSWER_S
            for w, f in asked:
                try:
                    w["facts"] = f.result(max(0.0, until - time.monotonic()))
                except NotYet:
                    w["checking"] = True
            return out
        return self._said(go)

    def read(self, wid: str, version: str | None = None, robot: str | None = None) -> dict:
        r = robot_of(robot)

        def go():
            n = int(version) if version is not None else None
            w = self.store.read(wid)
            d = self.store.description(wid, n)
            out = {**w, "description": d, "size_m": build.size(d), "shown": n or w["version"], "scene": self.store.scene(wid, n)}
            return {**out, "facts": self.facts(out["scene"]["id"], d, r)} if r is not None else out
        return self._said(go)

    def by_scene(self, scene: str) -> dict:
        return self._said(lambda: self.store.by_scene(scene))

    # in the order the page shows them, each with a line under its name; an example with none is shown last, with no line
    LINES = {"family-flat": "Home, 6 rooms with furniture", "childs-room": "Home, toys all over the floor", "two-storey-house": "Home, with stairs", "office": "Work, desks and plants", "warehouse": "Work, rows of racks",
             "maze": "Test, narrow corridors", "park": "Outdoors, trees and a path", "stadium": "Outdoors, a full pitch with stands", "hilly-field": "Outdoors, rough ground",
             "showroom-things": "Test, things to recognise", "showroom-shapes": "Test, shapes and colours", "shut-in-room": "Test, a room nobody can reach"}

    TURNS = {"childs-room": -45}      # degrees round the world for its picture: from the usual side the wardrobe hides the toys

    def examples(self) -> dict:
        order = list(self.LINES)
        found = sorted((p.stem for p in cli.EXAMPLES.glob("*.json")), key=lambda i: (order.index(i) if i in order else len(order), i))
        return {"examples": [{"id": i, "name": (d := cli.read(i))["name"], "kind": d.get("kind"), "line": self.LINES.get(i), "turn": self.TURNS.get(i, 0)} for i in found]}

    def example(self, eid: str) -> dict:
        """One example, built: what the page draws before anything is saved."""
        if eid not in {e["id"] for e in self.examples()["examples"]}:
            raise Refusal(404, "not_found", f"there is no example {eid!r}")
        return {"id": eid, "scene": self._said(lambda: build.build(cli.read(eid)))}

    def plan(self, wid: str, version: str | None = None) -> str:
        """The floor plan of a saved world, or of an example (`example:NAME`)."""
        if wid.startswith("example:"):
            if wid[8:] not in {e["id"] for e in self.examples()["examples"]}:
                raise Refusal(404, "not_found", f"there is no example {wid[8:]!r}")
            return self._said(lambda: cli.plan_svg(build.build(cli.read(wid[8:]))))
        return self._said(lambda: cli.plan_svg(self.store.scene(wid, int(version) if version is not None else None)))

    FIELDS = {"": {"description", "said", "example", "copy", "name"}, "steps": {"base", "steps", "said"}, "back": {"base", "to"}, "name": {"name"}, "away": {"away"}}

    def write(self, rest: list, body, client: str | None) -> tuple:
        verb = rest[1] if len(rest) == 2 else "" if not rest else None
        if verb not in self.FIELDS or (rest and not verb):
            raise Refusal(404, "not_found", f"no such API route /api/v1/worlds/{'/'.join(rest)}")
        if not isinstance(body, dict) or set(body) - self.FIELDS[verb]:
            raise Refusal(400, "bad_request", f"the body is an object with {', '.join(sorted(self.FIELDS[verb]))}")
        s, b, who = self.store, body, client or ""
        if verb == "":
            if sum(k in b for k in ("description", "example", "copy")) != 1:
                raise Refusal(400, "bad_request", "a new world is one of a description, an example or a copy")
            if "example" in b:
                if b["example"] not in {e["id"] for e in self.examples()["examples"]}:
                    raise Refusal(404, "not_found", f"there is no example {b['example']!r}")
                return 201, self._said(lambda: s.create({**cli.read(b["example"]), **({"name": b["name"]} if "name" in b else {})}, b.get("said") or "", who))
            if "copy" in b:
                c = b["copy"]
                if not isinstance(c, dict) or set(c) - {"world", "version"} or "world" not in c:
                    raise Refusal(400, "bad_request", "copy is {world, version?}")
                return 201, self._said(lambda: s.copy(c["world"], c.get("version"), b.get("name"), who))
            return 201, self._said(lambda: s.create(b["description"], b.get("said") or "", who))
        if verb == "steps":
            return 201, self._said(lambda: s.change(rest[0], b["base"], b["steps"], b.get("said") or "", who))
        if verb == "back":
            return 201, self._said(lambda: s.back(rest[0], b["base"], b["to"], who))
        if verb == "name":
            return 200, self._said(lambda: s.rename(rest[0], b["name"], who))
        return 200, self._said(lambda: s.away(rest[0], b["away"], who))
