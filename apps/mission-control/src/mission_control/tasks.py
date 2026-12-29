"""Tasks: one sentence, worked through as goal runs (RFC-0061 S2). The plan and its rules are the library's (missions.tasks, through planning.py); here is
what they need from Mission Control: the sentence read against the site's words, each step started through the same entry as a goal made by hand, its
result turned into facts, the record in the store, and the STOP latch.

- **The phrases plan first; a language model** (planner.json, off without it) plans only the sentences they do not understand. It is asked between the steps, on a
  thread of its own, so nothing waits for it, a STOP least of all.
- **One Start** runs the whole plan on a simulated robot. A robot that runs real waits for a yes before every step, and no field of the API says otherwise.
- **A step after the first carries on** from where the robot believes it is (the last step's `progress.pose`): it is not placed again.
- **A STOP, a cancelled step or a restart of Mission Control ends the task.** Nothing resumes one."""

import contextlib
import threading

from . import planning, robotscene
from .errors import ApiError, conflict, invalid, not_found
from .geometry import area, point_in_polygon
from .goals import TERMINAL, map_request, start_pose
from .store import dumps, loads

FIELDS = {"text", "robot", "start_pose", "map_mode", "map", "site", "target", "client", "spend_usd"}
SAID_KEPT = 5       # the latest decisions of the step that runs, for a reader


class Held:
    """A task a robot has now. `halt` is set by a STOP before anything else: no lock is waited for."""

    def __init__(self, tid: int, task, body: dict, rooms: list, client, sim_only: bool):
        self.id, self.task, self.body, self.rooms, self.client, self.sim_only = tid, task, body, rooms, client, sim_only
        self.halt: str | None = None
        self.thinking = False       # the planner is being asked now, on a thread of its own


class Tasks:
    def __init__(self, mc):
        self.mc = mc
        self.held: dict = {}        # robot id -> Held, the task it works on or was last proposed
        self._create = threading.Lock()
        for row in mc.store.all("SELECT id, doc FROM tasks WHERE ended_at IS NULL"):
            doc = loads(row["doc"])
            doc.update(state="stopped", answer="Stopped: Mission Control restarted, and a task is not resumed by itself.", ended_at=mc.wall())
            for s in doc["steps"]:
                if s["state"] in ("now", "next"):
                    s["state"] = "failed" if "run" in s else "dropped"
            self._write(row["id"], doc)

    # --- the operator's calls ------------------------------------------------------------------------------------------------
    def create(self, body, client: str | None, sim_only: bool) -> dict:
        """The sentence as a plan, nothing moved: the task is `proposed`, or `impossible` with what is in the way."""
        if not isinstance(body, dict) or set(body) - FIELDS or not isinstance(body.get("text"), str) or not body["text"].strip():
            raise invalid("body is {text, robot, start_pose?, map_mode?, map?, site?, target?, spend_usd?}")
        spend = planning.spend_of(body)
        mc, rt = self.mc, self.mc.robot(body.get("robot"))
        target = body.get("target", "real" if rt.cfg.runs_real else "sim")
        if target not in ("sim", "real"):
            raise invalid("target is 'sim' or 'real'")
        mc._sim_only([rt], target, sim_only)
        if rt.navigator is None:
            raise conflict("no_navigator", f"{rt.cfg.id} has no navigator: it cannot take a task", robot=rt.cfg.id)
        site = mc._site_of(body, rt)
        real = mc._real(rt, target) or rt.cfg.runs_real
        ctx = mc.plan_context(rt, site)
        seen = {k for r in rt.cfg.capabilities.get("recognisers", []) if r.get("interface") == "perception" for k in r.get("kinds", [])}
        run = {"target": target, **({"site": site} if site else {}), **self._where(rt, body, real, bool(seen))}
        home = run.get("start_pose") or ((rt.status or {}).get("pose") if ((rt.status or {}).get("pose") or {}).get("frame") == "site" else None)
        steps, must_not, why_not = planning.parse_task(body["text"], ctx, home=home)
        within = self._within(rt, real, run)
        why_not = why_not or next((w for w in (planning.outside(s, within) for s in steps) if w), None)
        llm = mc.planner if planning.beyond(why_not) else None      # the phrases first; the model only for a sentence they do not understand
        task = planning.Task(body["text"], planning.thinker(llm, ctx, home, seen) if llm else planning.rules(steps, why_not), planning.tools_of(rt.cfg.capabilities["navigator"].get("goal_kinds", [])), now=mc.wall(),
                             confirm_each=real, seen_kinds=seen, must_not=must_not, within=within, any_name=ctx.any_name, kinds=ctx.kinds, areas=[a["id"] for a in ctx.areas],
                             labels=[o["label"] for o in ctx.objects if o.get("label")], later=llm is not None, by=llm.model if llm else "phrases", budget={"usd": spend})
        task.propose(mc.wall())
        self._think_out(task)
        rooms = self._rooms(rt, site)
        with self._create, rt.mutex:
            now = self.held.get(rt.cfg.id)
            if now is not None and now.task.busy():
                raise conflict("robot_busy", f"task {now.id} holds {rt.cfg.id}", task=now.id)
            if now is not None and now.task.ended is None:
                now.task.stop("another task was asked for before this one was started", mc.wall())
                self._save(now)
            tid = mc.store.execute("INSERT INTO tasks (robot, text, state, doc, run, client, created_at, ended_at) VALUES (?,?,?,?,?,?,?,?)",
                                   (rt.cfg.id, task.text, task.state, dumps(task.to_json()), dumps(run), client, task.created, task.ended))
            self.held[rt.cfg.id] = Held(tid, task, run, rooms, client, sim_only)
        self._say(tid, rt.cfg.id, task.state)
        return self.get(tid)

    def read(self, body) -> dict:
        """What a sentence would be read as, for a page that says it while it is typed: {steps: [words], why_not, model}. Nothing is made, stored or asked of a model;
        `model` says one will be asked, if the sentence is sent."""
        if not isinstance(body, dict) or set(body) - {"text", "robot", "site"} or not isinstance(body.get("text"), str) or not body["text"].strip():
            raise invalid("body is {text, robot, site?}")
        rt = self.mc.robot(body.get("robot"))
        steps, _, why_not = planning.parse_task(body["text"], self.mc.plan_context(rt, self.mc._site_of(body, rt)), home={"x": 0.0, "y": 0.0, "yaw": 0.0})
        return {"steps": [s["say"] for s in steps], "why_not": why_not, "model": self.mc.planner is not None and planning.beyond(why_not)}

    def tools(self, rid: str) -> dict:
        """What a sentence can ask of this robot now: its tools, the kinds of thing it can find by sight, the places it knows by name, and the model asked when the phrases do
        not understand (None: none is)."""
        rt = self.mc.robot(rid)
        nav = rt.cfg.capabilities.get("navigator") or {}
        ctx = self.mc.plan_context(rt, self.mc._site_of({}, rt))
        sees = any(q.get("interface") == "perception" for q in rt.cfg.capabilities.get("recognisers", []))
        return {"tools": planning.tools_of(nav.get("goal_kinds", [])), "sees": sees, "kinds": ctx.kinds, "any_name": ctx.any_name, "areas": [a["name"] for a in ctx.areas],
                "model": self.mc.planner.model if self.mc.planner is not None else None, "spend_usd": self._last_spend(rid)}

    def _last_spend(self, rid: str) -> float:
        """What the page offers as the spending limit: what this robot's last request was given."""
        row = self.mc.store.one("SELECT doc FROM tasks WHERE robot = ? ORDER BY id DESC LIMIT 1", (rid,))
        usd = loads(row["doc"])["budget"].get("usd") if row else None
        return planning.SPEND_USD if usd is None else usd

    def start(self, tid: int, sim_only: bool, body=None) -> dict:
        """Start, and for a robot that runs real the yes to the step that waits. A yes names its step: one that comes late, or twice, is never the yes to the step after it."""
        body = body or {}
        if not isinstance(body, dict) or set(body) - {"step"}:
            raise invalid("body is {step?}")
        held, rt = self._live(tid)
        self.mc._sim_only([rt], held.body["target"], sim_only)
        if not rt.online():
            raise ApiError(503, "robot_offline", f"{rt.cfg.id} is offline: nothing was started", robot=rt.cfg.id)
        with rt.mutex:
            if rt.active:
                raise conflict("robot_busy", f"goal run {rt.active.id} holds {rt.cfg.id}", goal_run=rt.active.id)
            waits = held.task.current()
            if held.task.confirm_each and body.get("step") is None:
                raise invalid(f"{rt.cfg.id} runs real: name the step this is the yes to (`step`)", "step_unnamed", step=waits and waits["id"])
            if body.get("step") is not None and (waits is None or body["step"] != waits["id"]):
                raise conflict("step_moved", f"that was the yes to step {body['step']}, and the task is not waiting for it", step=waits and waits["id"])
            planning.task_start(held.task, self.mc.wall())
            self._save(held)
        return self.get(tid)

    def answer(self, tid: int, body) -> dict:
        """The operator's answer to the task's question. Before Start the plan is made while the caller waits; after it, on the robot's next tick."""
        if not isinstance(body, dict) or set(body) != {"answer"}:
            raise invalid("body is {answer}")
        held, rt = self._live(tid)
        with rt.mutex:
            planning.task_reply(held.task, body["answer"], self.mc.wall())
            self._save(held)
        if not held.task.busy():
            self._think_out(held.task, rt.mutex)
            with rt.mutex:
                self._save(held)
        return self.get(tid)

    def stop(self, tid: int, client: str) -> dict:
        """The robot is stopped, not only the task: the same STOP as the robot's."""
        held, rt = self._live(tid)
        with rt.mutex:          # asked again under the lock: a Start that came between is a robot that drives, and that is stopped below
            if not held.task.busy():
                held.task.stop("it was not started", self.mc.wall())
                self._save(held)
                return {"task": self.get(tid), "stop": None}
        answer = self.mc.stop(rt.cfg.id, client)
        return {"task": self.get(tid), "stop": answer}

    def get(self, tid: int) -> dict:
        row = self.mc.store.one("SELECT * FROM tasks WHERE id = ?", (tid,))
        if row is None:
            raise not_found("task", tid)
        return self._view(row)

    def list(self, robot: str | None, limit: int) -> list:
        where, args = ("WHERE robot = ?", (robot,)) if robot else ("", ())
        return [self._view(r) for r in self.mc.store.all(f"SELECT * FROM tasks {where} ORDER BY id DESC LIMIT ?", (*args, limit))]

    # --- the robot's loop, and STOP ------------------------------------------------------------------------------------------
    def holds(self, rid: str) -> int | None:
        """The task that has this robot between its steps as well as in them."""
        held = self.held.get(rid)
        return held.id if held is not None and held.task.busy() else None

    def halt(self, rid: str, why: str) -> None:
        """Before the STOP goes out: from here no step is started. Takes no lock."""
        held = self.held.get(rid)
        if held is not None and held.task.busy():
            held.halt = why

    def step(self, rt) -> None:
        """One tick, with the robot's lock held: end the task a STOP latched, take in the result of a step that ended, start the one that is ready."""
        held = self.held.get(rt.cfg.id)
        if held is None or not held.task.busy():
            return
        task = held.task
        if held.halt:
            task.stop(held.halt, self.mc.wall())
            self._save(held)
            return
        if task.overdue(self.mc.wall()):
            self._save(held)
            return
        if task.wants:
            if not held.thinking:
                held.thinking = True
                threading.Thread(target=self._think, args=(held, rt, task.view(self.mc.wall())), name=f"task-{held.id}-plan", daemon=True).start()
            return
        step = task.current()
        if step is not None and "run" in step:
            run = self.mc.get_run(step["run"])
            if run["state"] in TERMINAL:
                task.finished(self._facts(held, rt, run), self.mc.wall(), spend=self._spend(run))
                self._save(held)
            return
        if task.ready() and rt.active is None:
            self._launch(held, rt)

    def _think_out(self, task, lock=None) -> None:
        """Ask the planner until a task that is not started has a step, a question or an end. Only the taking-in is under the lock."""
        while task.wants:
            out = task.think(task.view(self.mc.wall()))
            with lock or contextlib.nullcontext():
                task.take(out, self.mc.wall())

    def _think(self, held: Held, rt, view: dict) -> None:
        """One question to the planner for a task that runs, with no lock held: the robot's ticks and a STOP go on, and what comes back after a STOP is not used."""
        out = held.task.think(view)
        with rt.mutex:
            held.thinking = False
            if held.halt or held.task.ended is not None:
                return
            held.task.take(out, self.mc.wall())
            self._save(held)

    def _launch(self, held: Held, rt) -> None:
        body, last = dict(held.body), self._last_pose(held.task)
        if last and "start_pose" in body:
            body["start_pose"] = last
        try:
            run = self.mc._start_run(held.task.goal(), {**body, "robots": [rt.cfg.id], "spend_usd": held.task.money_left()}, None, held.client, held.sim_only, task=held.id, carry_on=last is not None)
        except ApiError as exc:
            if exc.code == "robot_offline":         # a link that blinks between two steps: the next tick asks again, and the time budget is the limit
                left = held.task.left(self.mc.wall())["minutes"]
                if left > 0:
                    return
            held.task.current()["run"] = None
            held.task.finished({"state": "failed", "reason": str(exc)}, self.mc.wall())
        else:
            held.task.launched(run["id"])
        self._save(held)

    # --- inside ----------------------------------------------------------------------------------------------------------------
    def _live(self, tid: int) -> tuple:
        row = self.get(tid)
        held = self.held.get(row["robot"])
        if held is None or held.id != tid or held.task.ended is not None:
            raise conflict("task_ended", f"task {tid} already ended {row['state']}")
        return held, self.mc.robot(row["robot"])

    def _where(self, rt, body: dict, real: bool, needs_map: bool) -> dict:
        """The map and the start pose of the first step: what the caller says, else for a robot that finds things by perception the map its goal panel takes first,
        and in a simulator the place its world starts it at. A real robot's place is only ever the operator's word."""
        mode, ref = map_request(body)
        pose = start_pose(body.get("start_pose"))
        if mode is None and needs_map:
            choices = self.mc.map_choices(rt.cfg.id)
            pick = next((c for c in choices["choices"] if c["key"] == choices["default"]), None)
            if pick is None or pick["mode"] == "live":
                pick = next((c for c in choices["choices"] if c["mode"] != "live"), None)
            if pick is None:
                raise invalid(f"{rt.cfg.id} finds things on a map it is given, and there is none for it here: import one into its site", "no_map")
            mode, ref = pick["mode"], pick.get("map")
        if mode in ("scene", "prior") and pose is None:
            spawn = None if real else robotscene.of_robot(self.mc, rt.cfg.id)["spawn"]
            if spawn is None:
                raise invalid("say where the robot stands: a start_pose {x, y, yaw}", "no_start_pose")
            pose = start_pose(dict(zip(("x", "y", "yaw"), spawn)) if isinstance(spawn, (list, tuple)) else {k: spawn[k] for k in ("x", "y", "yaw")})
        return {**({"map_mode": mode} if mode else {}), **({"map": ref} if ref else {}), **({"start_pose": pose} if pose else {})}

    def _within(self, rt, real: bool, run: dict) -> tuple | None:
        """(name, bounds) of the simulated world whose own frame the run is placed in: a point beyond it is nowhere. None when the frame is another map's or not known."""
        if real or run.get("map_mode") != "scene" or self.mc.environments is None:
            return None
        scene = robotscene.of_robot(self.mc, rt.cfg.id).get("scene") or {}
        return (scene.get("name") or "the world", scene["bounds"]) if scene.get("bounds") else None

    def _rooms(self, rt, site) -> list:
        """(name, outline) to say a place by: the site's areas, else the rooms of the world the robot is up in. For the answer's words only."""
        if site and self.mc.sites.areas(site):
            return [(a["name"], a["outline"]) for a in self.mc.sites.areas(site)]
        rooms = ((robotscene.of_robot(self.mc, rt.cfg.id).get("scene") or {}).get("rooms") or []) if self.mc.environments is not None else []
        return [(r["name"], [[r["x0"], r["y0"]], [r["x1"], r["y0"]], [r["x1"], r["y1"]], [r["x0"], r["y1"]]]) for r in rooms if isinstance(r, dict) and {"name", "x0", "x1", "y0", "y1"} <= set(r)]

    def _facts(self, held: Held, rt, run: dict) -> dict:
        """A run's end as a step's result: what the robot reported, never the simulator's truth."""
        out = {"state": run["state"], **({"reason": run["reason"]} if run["reason"] else {})}
        result = run["result"] or {}
        obj = result.get("object")
        if obj:
            place = self._place(held, obj)
            out["object"] = {k: v for k, v in place.items() if k != "area"}
            if "area" in place:
                out["area"] = place["area"]
        if "found" in result:           # a search for several kinds (navigator contract 1.15)
            out.update(found=[self._place(held, f["object"]) for f in result["found"]], missing=result.get("missing") or [])
        pose = (run["progress"] or {}).get("pose")
        if pose:
            out["pose"] = {k: pose[k] for k in ("x", "y", "yaw")}
        return out

    @staticmethod
    def _spend(run: dict) -> dict | None:
        """What a step's run spent on a model: as its referee said, {} when nobody said, None when it could not have spent."""
        if "spend_usd" not in run["conditions"] or run["state"] == "refused":
            return None
        return (run["progress"] or {}).get("spend") or {}

    @staticmethod
    def _place(held: Held, obj: dict) -> dict:
        """An object the robot found, with the room it is in: of nested areas the smallest, as sites.area_at: the kitchen, not the flat it is in."""
        hit = [(area(o), name) for name, o in held.rooms if point_in_polygon([obj["x"], obj["y"]], o)]
        return {**{k: obj[k] for k in ("id", "kind", "x", "y") if k in obj}, **({"area": min(hit)[1]} if hit else {})}

    @staticmethod
    def _last_pose(task) -> dict | None:
        return next((s["result"]["pose"] for s in reversed(task.steps) if s.get("result", {}).get("pose")), None)

    def _save(self, held: Held) -> None:
        self._write(held.id, held.task.to_json())
        self._say(held.id, self.mc.store.one("SELECT robot FROM tasks WHERE id = ?", (held.id,))["robot"], held.task.state)

    def _write(self, tid: int, doc: dict) -> None:
        self.mc.store.execute("UPDATE tasks SET state = ?, doc = ?, ended_at = ? WHERE id = ?", (doc["state"], dumps(doc), doc["ended_at"], tid))

    def _say(self, tid: int, rid: str, state: str) -> None:
        self.mc.bus.emit("task", robot=rid, task=tid, state=state)

    def _view(self, row: dict) -> dict:
        doc = {"id": row["id"], "robot": row["robot"], "client": row["client"], "run": loads(row["run"]), **loads(row["doc"])}
        for s in doc["steps"]:
            if (s.get("result") or {}).get("reason"):
                s["note"] = planning.plain(s["result"]["reason"])       # for the page: the planner and the record keep the navigator's own words
        step = next((s for s in doc["steps"] if s["state"] == "now" and s.get("run")), None)
        if step is not None:
            said = self.mc.store.all("SELECT n, at, text, data FROM decisions WHERE run_id = ? ORDER BY n DESC LIMIT ?", (step["run"], SAID_KEPT + 1))
            said = [d for d in said if loads(d["data"]).get("rule") != "placed"][:SAID_KEPT]      # where it was placed is in the plan already
            step["said"] = [{"n": d["n"], "at": d["at"], "text": d["text"]} for d in reversed(said)]
        return doc
