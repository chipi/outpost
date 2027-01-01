"""One mapper behind the line, fed in order by one thread (RFC-0069 section 4). Odometry and views come from other threads; the worker is the only one that talks to the mapper, so a stop never waits on a sum that
another thread started and the line's order is kept.

Time is the messages': a view waits until the odometry has reached its instant (the mapper needs the movement round it), and a state that is not good is judged by how far the odometry has gone since the last
answer, never by this machine's clock. What is reported is never better than what is known:

    - the mapper ended, said something else than the line, or gave no answer in time: `lost`, with the reason, for good. It is not started again.
    - no view was answered in STALE_S of odometry: `lost`, with that.
    - a pose is given only with `ok` or `unsure`.
"""

import queue
import threading

from runfile import jsonrpc
from slam.line import Answer, LineError, Moved, View, check
from slam.process import MapperGone

STALE_S = 3.0           # the odometry may go this far with no view answered before the pose is called lost: the method's own setting, a few views at the 5 a second asked for
HOLD_VIEWS = 8          # views waiting for the odometry to reach them, at most; the oldest are dropped
WORK = 256              # items waiting for the worker, at most: past it what the robot sends is left out, never a map asked for or the stop


class Refused(Exception):
    """A request the process cannot answer, as the socket's refusal (`to_rpc`)."""

    def to_rpc(self) -> dict:
        return {"code": jsonrpc.REFUSED, "message": str(self)}


class Mapping:
    def __init__(self, mapper, start, answer_timeout_s: float = 10.0, command: str = "mapper"):
        self._mapper, self._timeout, self.command = mapper, answer_timeout_s, command
        self._work: queue.Queue = queue.Queue(WORK)
        self._lock = threading.Lock()
        self._answer: Answer | None = None
        self._stands: list = []
        self._gone: str | None = None
        self._first_odom_ns = self._odom_ns = None
        self._heard_ns = None           # the newest odometry the robot sent, whether the worker got to it or not: how old an answer is
        self._pending: list = []
        self._last_view_ns = -1
        self.counts = {"views": 0, "moved": 0, "refused": 0, "dropped": 0}
        self.refused_last: str | None = None
        self.events = {"recognised": 0, "put_right": 0, "held": 0, "lost": 0, "found": 0, "restarted": 0}
        self._stopped = False
        try:
            mapper.start(start)
        except MapperGone as exc:
            self._gone = str(exc)
        self._thread = threading.Thread(target=self._run, name="mapping-worker", daemon=True)
        self._thread.start()

    # ---- what comes in: from any thread ------------------------------------------------------------------------------
    def moved(self, m: Moved) -> None:
        with self._lock:
            self._heard_ns = m.t_ns
        self._put(("moved", m))

    def view(self, v: View) -> None:
        self._put(("view", v))

    def gone(self, why: str) -> None:
        """What the map is drawn from will never come: `lost`, with the reason, for good."""
        self._work.put(("gone", why))

    def _put(self, item) -> None:
        try:
            self._work.put_nowait(item)
        except queue.Full:
            with self._lock:
                self.counts["dropped"] += 1

    # ---- the worker ---------------------------------------------------------------------------------------------------
    def _run(self) -> None:
        while True:
            kind, item = self._work.get()
            if kind == "stop":
                return
            if self._gone is not None:
                if kind == "map":
                    item["error"] = self._gone
                    item["done"].set()
                continue
            try:
                if kind == "gone":
                    self._end(item)
                elif kind == "moved":
                    self._do_moved(item)
                elif kind == "view":
                    self._pending = [*self._pending, item][-HOLD_VIEWS:]
                    self._flush()
                elif kind == "map":
                    item["map"], item["answer"] = self._mapper.map(), self._answer
                    item["done"].set()
            except (MapperGone, Exception) as exc:      # noqa: B014 - a bug here must end in a reason on the socket, not in a worker that is silently gone
                self._end(str(exc) if isinstance(exc, MapperGone) else f"the mapping process failed: {type(exc).__name__}: {exc}")
                if kind == "map":
                    item["error"] = self._gone
                    item["done"].set()

    def _end(self, why: str) -> None:
        with self._lock:
            self._gone = why
        try:
            self._mapper.close()
        except Exception:                               # noqa: BLE001 - it has ended already; what is left is the reason
            pass

    def _do_moved(self, m: Moved) -> None:
        try:
            check(m)
        except LineError as exc:
            self._refuse(f"odometry: {exc}")
            return
        self._mapper.moved(m)
        with self._lock:
            self.counts["moved"] += 1
            self._odom_ns = m.t_ns
            if self._first_odom_ns is None:
                self._first_odom_ns = m.t_ns
        self._flush()

    def _flush(self) -> None:
        while self._pending and self._odom_ns is not None and self._pending[0].t_ns <= self._odom_ns:
            v = self._pending.pop(0)
            if v.t_ns <= self._last_view_ns:
                continue                                # not newer than the last one the mapper had
            try:
                check(v)
            except LineError as exc:
                self._refuse(f"view: {exc}")
                continue
            a = self._mapper.view(v)
            self._last_view_ns = v.t_ns
            with self._lock:
                self._answer = a
                self._stands = self._stands if a.stands is None else a.stands
                self.counts["views"] += 1
                for e in a.events:
                    self.events[e["what"]] += 1

    def _refuse(self, why: str) -> None:
        with self._lock:
            self.counts["refused"] += 1
            self.refused_last = why

    # ---- what goes out ------------------------------------------------------------------------------------------------
    def status(self) -> dict:
        with self._lock:
            a, gone, odom, first = self._answer, self._gone, self._heard_ns, self._first_odom_ns
            since = (odom - (a.t_ns if a else first)) / 1e9 if odom is not None and (a or first is not None) else 0.0
            if gone is not None:
                state = {"pose": None, "t_ns": None, "state": "lost", "why": gone, "spread": None}
            elif since > STALE_S:
                state = {"pose": None, "t_ns": a.t_ns if a else None, "state": "lost", "spread": None,
                         "why": f"no view was answered in the last {since:.1f} s of odometry" + (f" (the last refused: {self.refused_last})" if self.refused_last else "")}
            elif a is None:
                state = {"pose": None, "t_ns": None, "state": "unsure", "why": "no view has been answered yet", "spread": None}
            elif a.state == "lost":
                state = {"pose": None, "t_ns": a.t_ns, "state": "lost", "why": "the mapper's own: nothing fits", "spread": a.spread}
            else:
                x, y, yaw = a.pose
                state = {"pose": {"x": x, "y": y, "yaw": yaw}, "t_ns": a.t_ns, "state": a.state, "spread": a.spread}
            return {"state": state, "map": a.map if a else 0, "stands": self._stands, "events": dict(self.events), "counts": dict(self.counts),
                    "mapper": {"command": self.command, "ended": gone}}

    def grid(self) -> dict:
        got = {"done": threading.Event()}
        self._work.put(("map", got))
        if not got["done"].wait(self._timeout + 2.0):
            raise Refused("the map was not given in time")
        if "error" in got:
            raise Refused(f"no map: {got['error']}")
        m, a = got["map"], got["answer"]
        at = None if a is None or a.state == "lost" else {"pose": dict(zip(("x", "y", "yaw"), a.pose)), "t_ns": a.t_ns}
        return {"res_m": m.res_m, "origin": list(m.origin), "width": m.width, "height": m.height, "cells": m.cells, "map": m.map, "t_ns": m.t_ns, "at": at}

    def stop(self) -> None:
        self._work.put(("stop", None))
        self._thread.join(self._timeout + 5.0)
        if self._gone is None:
            try:
                self._mapper.close()
            except Exception:                           # noqa: BLE001
                pass
