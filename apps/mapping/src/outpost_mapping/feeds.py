"""The two streams in: the robot's odometry and the view socket's views, each on a thread of its own, both ending in `Mapping`.

The robot's state stream is the navigator's (`robot.subscribe`, `robot.state`: `t_ns`, `odom.position`, `odom.yaw`). The views are asked for at VIEW_HZ; one with the same instant as the last is not new and is not passed on.
An odometry stream that breaks is said and not retried: the mapper is then without movement, and the state is `lost` for good. A view that does not come, or is refused, is said once for each reason."""

import threading
import time

from runfile import jsonrpc
from slam.line import Moved

from outpost_mapping.views import ViewRefused, to_view

VIEW_HZ = 5.0


def moved_of(state: dict) -> Moved:
    o = state["odom"]
    return Moved(int(state["t_ns"]), float(o["position"][0]), float(o["position"][1]), float(o["yaw"]))


class Odometry:
    def __init__(self, path, mapping, say, hz: float):
        self.mapping, self.say, self.failed = mapping, say, None

        def on_state(s):
            try:
                mapping.moved(moved_of(s))
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                if self.failed is None:
                    self.failed = f"a robot.state that is not odometry: {type(exc).__name__}: {exc}"
                    say(self.failed)

        def on_refused(why):
            self.failed = f"the robot refused its odometry: {why}"
            say(self.failed)
            mapping.gone(self.failed)

        def on_end(why):
            self.failed = f"the robot's odometry ended: {why}"
            say(self.failed)
            mapping.gone(self.failed)

        # a robot takes a whole number of states a second, and refuses any other
        self.stream = jsonrpc.Stream(path, "robot.subscribe", {"hz": max(1, int(hz))}, "robot.state", on_state, on_refused=on_refused, on_end=on_end)

    def close(self) -> None:
        self.stream.close()


class Views(threading.Thread):
    def __init__(self, path, mapping, cfg, say, hz: float = VIEW_HZ):
        super().__init__(name="mapping-views", daemon=True)
        self.path, self.mapping, self.cfg, self.say, self.period = path, mapping, cfg, say, 1.0 / hz
        self.stop_event = threading.Event()
        self._said, self._last = set(), -1
        self._rpc = None

    def _once(self, why: str) -> None:
        if why not in self._said:
            self._said.add(why)
            self.say(why)

    def ask(self) -> dict | None:
        """The newest answer, or None with the reason said."""
        try:
            if self._rpc is None:
                self._rpc = jsonrpc.Client(self.path, timeout=5.0)
            got = self._rpc.call("range.view", {"map": True})
        except Exception as exc:                                    # noqa: BLE001 - a view that does not come leaves the mapper with the odometry
            self._rpc = None
            self._once(f"the view socket: {type(exc).__name__}: {exc}")
            return None
        if got.get("status") != "answer":
            self._once(f"no view: {got.get('reason') or got.get('status')}")
            return None
        return got

    def step(self) -> bool:
        got = self.ask()
        if got is None or got.get("captured_at_ns") == self._last:
            return False
        try:
            view = to_view(got, self.cfg)
        except ViewRefused as exc:
            self._once(f"a view refused: {exc}")
            return False
        self._last = view.t_ns
        self.mapping.view(view)
        return True

    def run(self) -> None:
        due = time.monotonic() + self.period
        while not self.stop_event.wait(max(0.0, due - time.monotonic())):
            self.step()
            due = max(due + self.period, time.monotonic())      # from when it was due, not from when the answer came: waited after it, 5 a second were 2.7 (2027-01-01)

    def close(self) -> None:
        self.stop_event.set()
        if self._rpc is not None:
            self._rpc.close()
