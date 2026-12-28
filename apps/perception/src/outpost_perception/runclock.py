"""The clock of a stepped run (RFC-0062) as this process follows it: the simulated world's, served by the simulator's gate program on a Unix socket (`runfile.steppedclock`).

An ask takes its picture and has its answer while the clock stands, however long the model really takes; the answer then arrives the profile's `answer_delay_s` later. A placement restarts the
program that serves the clock, so each goal begins with a new connection, and a reading between goals finds the new clock by itself."""

from runfile import steppedclock

ASKS = "perception-asks"        # the asks' member of the clock


class RunClock:
    def __init__(self, path):
        self.path, self._now = path, None

    def fresh(self) -> steppedclock.Remote:
        self._now = steppedclock.Remote(self.path)
        return self._now

    def _read(self, name: str):
        try:
            return getattr(self._now or self.fresh(), name)()
        except (OSError, RuntimeError, ValueError):       # the program that served it is gone: the one that serves it now
            return getattr(self.fresh(), name)()

    def time_ns(self) -> int:
        return self._read("time_ns")

    def monotonic(self) -> float:
        return self._read("monotonic")

    def monotonic_ns(self) -> int:
        return round(self.monotonic() * 1e9)

    def sleep(self, seconds: float) -> None:
        self._now.sleep(seconds)
