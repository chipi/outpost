"""A world asked for in words, at work in the Workshop (RFC-0063 W4): each ask is one `worlds.designer.Designer` on a thread of its own, so the page can show each step as it comes, answer a question
and stop it. What was made is saved only when the ask ends done: a new world, or the next version of the one it was asked about. An ask is kept as a file, with everything that was said and refused."""

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from worlds import build, designer

from .madeworlds import Refusal, Worlds, robot_of

ID = re.compile(r"[0-9]{13}-[0-9a-f]{8}")
AT_ONCE, KEEP_S, MAX_TEXT = 3, 3600, 4000
BUDGET = {"thoughts": 10}
OPEN = ("proposed", "running", "asking", "waiting")


class Asks:
    def __init__(self, worlds: Worlds, folder: Path, model=None, why_none: str = "", clock=time.time):
        """`model`: what `designer.planner` asks (chat, model), or None with the reason no model is there."""
        self.worlds, self.folder, self.model, self.why_none, self.clock = worlds, folder, model, why_none, clock
        self._live: dict = {}
        self._lock = threading.Lock()

    def about(self) -> dict:
        return {"model": getattr(self.model, "model", None), "why_none": None if self.model else self.why_none, "tools": ["build"], "budget": BUDGET, "detail": designer.DETAIL}

    # ---- reading ----
    def read(self, aid) -> dict:
        if not isinstance(aid, str) or not ID.fullmatch(aid):
            raise Refusal(404, "not_found", "there is no such ask")
        live = self._live.get(aid)
        if live is not None:
            with live.lock:
                return live.view()
        try:
            got = json.loads((self.folder / f"{aid}.json").read_text())
        except (OSError, ValueError):
            raise Refusal(404, "not_found", "there is no such ask") from None
        if got["state"] in OPEN:            # the Workshop was stopped in the middle of it
            got.update(state="failed", answer="The Workshop was stopped while this was being made. Nothing was saved.", thinking=False, over=True)
        return got

    def list(self, world: str | None = None) -> dict:
        ids = sorted({p.stem for p in self.folder.glob("*.json")} | set(self._live), reverse=True) if self.folder.is_dir() else []
        rows = []
        for a in ids:
            try:
                q = self.read(a)
            except Refusal:
                continue
            if world is None or q.get("world") == world:
                rows.append({k: q.get(k) for k in ("id", "text", "state", "world", "version", "created_at", "ended_at", "answer", "planner")})
            if len(rows) == 50:
                break
        return {"asks": rows, **self.about()}

    def scene(self, aid) -> dict:
        """The world as the ask has it now: what it is building, or what it saved."""
        q = self.read(aid)
        if q.get("draft"):
            return {"scene": build.build(q["draft"]), "size_m": build.size(q["draft"])}
        if q.get("version"):
            return {"scene": self.worlds.store.scene(q["world"], q["version"]), "size_m": build.size(self.worlds.store.description(q["world"], q["version"]))}
        raise Refusal(404, "nothing_built", "nothing has been built yet")

    # ---- writing ----
    def start(self, body: dict, client: str) -> dict:
        if not isinstance(body, dict) or set(body) - {"text", "world", "base", "robot", "detail", "style"} or not isinstance(body.get("text"), str) or not body["text"].strip():
            raise Refusal(400, "bad_request", "an ask is {text, world?, base?, robot?, detail?, style?}")
        detail, style = body.get("detail"), body.get("style", "")
        if (detail is not None and detail not in list(designer.DETAIL)) or not isinstance(style, str) or len(style) > 500:
            raise Refusal(400, "bad_request", f"detail is {', '.join(designer.DETAIL)}, and style at most 500 letters")
        if len(body["text"]) > MAX_TEXT:
            raise Refusal(400, "bad_request", f"at most {MAX_TEXT} letters")
        if self.model is None:
            raise Refusal(503, "no_model", self.why_none)
        wid, base, description = body.get("world"), None, None
        if wid is not None:
            w = self.worlds.read(wid)
            base = body.get("base", w["version"])
            if base != w["version"]:
                raise Refusal(409, "world_stale", f"the world is at version {w['version']}, not {base}")
            description = w["description"]
        robot = robot_of(body.get("robot"))
        with self._lock:
            running = [q for q in self._live.values() if q.d.state in OPEN]
            if any(wid is not None and q.wid == wid for q in running):
                raise Refusal(409, "busy", "this world is being worked on already")
            if len(running) >= AT_ONCE:
                raise Refusal(429, "too_many", f"{AT_ONCE} worlds are being made already")
            for a in [a for a, q in self._live.items() if q.finished_for(self.clock()) > 60]:
                del self._live[a]
            aid = f"{int(self.clock() * 1000):013d}-{uuid.uuid4().hex[:8]}"
            q = self._live[aid] = _Ask(self, aid, body["text"].strip(), wid, base, description, robot, client, detail, style)
        with q.lock:
            q.keep()
            first = q.view()
        q.thread.start()
        return first

    def _of(self, aid) -> "_Ask":
        q = self._live.get(aid) if isinstance(aid, str) else None
        if q is None:
            self.read(aid)
            raise Refusal(409, "ended", "this ask has ended")
        return q

    def reply(self, aid, body) -> dict:
        q = self._of(aid)
        with q.lock:
            try:
                q.d.reply(body.get("answer") if isinstance(body, dict) else None, self.clock())
            except designer.PlanError as exc:
                raise Refusal(409 if exc.code == "not_waiting" else 400, exc.code, str(exc)) from None
            q.keep()
            q.woken.notify_all()
            return q.view()

    def stop(self, aid) -> dict:
        q = self._of(aid)
        with q.lock:
            q.d.stop("you stopped it", self.clock())
            q.keep()
            q.woken.notify_all()
            return q.view()


class _Ask:
    def __init__(self, asks: Asks, aid: str, text: str, wid, base, description, robot, client: str, detail, style: str):
        self.asks, self.id, self.wid, self.base, self.client = asks, aid, wid, base, client
        self.lock = threading.RLock()
        self.woken = threading.Condition(self.lock)
        self.saved, self.problem, self.done_at = None, None, None
        self.steps: list = []           # every building step that was taken, in order: what the new version of a world is made with
        self.d = designer.Designer(text, designer.planner(asks.model), description=description, robot=robot, now=asks.clock(), by=asks.model.model, later=True, budget=BUDGET, detail=detail, style=style)
        self.thread = threading.Thread(target=self._run, name=f"world-ask-{aid}", daemon=True)

    def finished_for(self, now: float) -> float:
        return now - self.done_at if self.done_at is not None else 0.0

    def view(self) -> dict:
        return {"id": self.id, **self.d.to_json(), "world": self.saved["id"] if self.saved else self.wid, "base": self.base, "version": self.saved["version"] if self.saved else None,
                "client": self.client, "problem": self.problem, "draft": self.d.description if self.d.built and not self.saved else None, "cost_usd": None, "over": self.done_at is not None}

    def keep(self) -> None:
        self.asks.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.asks.folder / f".{self.id}.tmp"
        tmp.write_text(json.dumps(self.view(), ensure_ascii=False))
        os.replace(tmp, self.asks.folder / f"{self.id}.json")

    def _run(self) -> None:
        now, d = self.asks.clock, self.d
        try:
            with self.lock:
                d.propose(now())
            while True:
                with self.lock:
                    if d.state == "asking":
                        self.woken.wait(5.0)
                        if now() - d.created > KEEP_S:
                            d.stop("nobody answered for an hour", now())
                    if d.state not in OPEN:
                        break
                    if d.state == "asking":
                        continue
                    seen = d.view(now()) if d.wants else None
                if seen is not None:
                    out = d.think(seen)             # with no lock held: a STOP must not wait for a model
                    with self.lock:
                        d.take(out, now())
                        self.keep()
                with self.lock:
                    if d.state == "proposed" and not d.wants and d.current() is not None:
                        d.start(now())
                    if d.ready():
                        steps = d.current()["inputs"]["steps"]
                        d.work(now())
                        self.steps += steps
                    self.keep()
            with self.lock:
                self._save()
        except Exception as exc:            # noqa: BLE001 - whatever happened, the page must hear that it ended
            with self.lock:
                d.stop("the Workshop failed on it", now())
                self.problem = f"{type(exc).__name__}: {exc}"
        finally:
            with self.lock:
                self.done_at = now()
                self.keep()

    def _save(self) -> None:
        if self.d.state != "done" or not self.d.built:
            return
        store, text = self.asks.worlds.store, self.d.text[:500]
        try:
            self.saved = store.create(self.d.description, text, self.client) if self.wid is None else store.change(self.wid, self.base, self.steps, text, self.client)
        except ValueError as exc:           # the world moved on meanwhile, or the shelf is full
            self.problem = f"It was made, and could not be saved: {exc}"
