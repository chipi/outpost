"""One simulated clock for the programs of a stepped run (RFC-0062 step 2), for a simulator only.

Time stands still while any member runs. A member is a thread that waits on the clock, announced by name with `expect` before it starts and counted from then on. When every
member waits and no message is held, the clock jumps to the earliest moment waited for and lets that one member go on; two of the same moment go in the order of their names.
So one member runs at a time, and what the machine does between two waits changes how long a run takes, not what happens in it.

A message to a thread that is no member (a socket's reader) is held from before it is sent until it is dealt with, `hold` and `release`: the clock does not pass it.

A member that never waits again would stop the clock for ever: after `limit_s` of real time without a turn every waiter raises `Stalled`, which names who was running."""

import threading
import time


class Stalled(RuntimeError):
    """The clock stood for longer than its limit in real time."""


class SteppedClock:
    def __init__(self, start: float = 1000.0, epoch_ns: int = 1_700_000_000_000_000_000, limit_s: float = 60.0):
        self._start, self._now, self._epoch_ns, self.limit_s = start, start, epoch_ns, limit_s
        self._cond = threading.Condition()
        self._expected: set = set()
        self._names: dict = {}           # thread ident -> member name
        self._waits: dict = {}           # member name -> (until, event or None)
        self._go: str | None = None      # the member whose turn it is, until it has taken it
        self._held = 0
        self._turns = 0
        self._broken: str | None = None

    # ---- reading ------------------------------------------------------------------------------------------------------------------------------------------
    def monotonic(self) -> float:
        with self._cond:
            return self._now

    def time_ns(self) -> int:
        with self._cond:
            return self._epoch_ns + round((self._now - self._start) * 1e9)

    def time(self) -> float:
        return self.time_ns() / 1e9

    # ---- who is counted -----------------------------------------------------------------------------------------------------------------------------------
    def expect(self, name: str) -> None:
        """A member is about to start: the clock stands until it has joined and waits."""
        with self._cond:
            if name in self._expected or name in self._names.values():
                raise ValueError(f"the clock has a member {name!r} already")
            self._expected.add(name)

    def join(self, name: str) -> None:
        """This thread is the member `name`."""
        with self._cond:
            if name not in self._expected:
                raise ValueError(f"the clock does not expect {name!r}")
            if threading.get_ident() in self._names:
                raise ValueError(f"this thread is {self._names[threading.get_ident()]!r} already")
            self._expected.discard(name)
            self._names[threading.get_ident()] = name

    def leave(self) -> None:
        """This thread is no member any more; the clock no longer waits for it."""
        with self._cond:
            self._names.pop(threading.get_ident(), None)
            self._turn()

    # ---- messages ---------------------------------------------------------------------------------------------------------------------------------------
    def hold(self) -> None:
        with self._cond:
            self._held += 1

    def release(self) -> None:
        with self._cond:
            if self._held < 1:
                raise ValueError("a message released that was not held")
            self._held -= 1
            self._turn()

    # ---- waiting ----------------------------------------------------------------------------------------------------------------------------------------
    def sleep(self, seconds: float) -> None:
        self._wait(None, seconds)

    def wait(self, event, seconds: float) -> bool:
        """Until `event` is set or `seconds` of this clock have passed; whether it is set."""
        if event.is_set():
            return True
        self._wait(event, seconds)
        return event.is_set()

    def _wait(self, event, seconds: float) -> None:
        with self._cond:
            name = self._names.get(threading.get_ident())
            if name is None:
                raise RuntimeError(f"thread {threading.current_thread().name!r} waits on the stepped clock and is not counted: `expect` and `join` it")
            self._waits[name] = (self._now + max(0.0, seconds), event)
            self._turn()
            while self._go != name:
                if self._broken:
                    raise Stalled(self._broken)
                turns = self._turns
                if not self._cond.wait(self.limit_s) and self._turns == turns and self._go != name:
                    self._broken = self._broken or f"no turn in {self.limit_s} s of real time at {self._now:.3f}: {self._why()}"
                    self._cond.notify_all()
            self._go = None
            del self._waits[name]

    def _why(self) -> str:
        busy = sorted(set(self._names.values()) - set(self._waits)) + ([self._go] if self._go else [])
        return "; ".join([f"running: {', '.join(busy) or 'nobody'}"] + ([f"not started: {', '.join(sorted(self._expected))}"] if self._expected else [])
                         + ([f"messages held: {self._held}"] if self._held else []))

    def _turn(self) -> None:
        """The next member's turn, when nobody runs. Called with the lock held."""
        if self._go is not None or self._held or self._expected or not self._waits or len(self._waits) < len(self._names):
            return
        at, name = min((self._now if event is not None and event.is_set() else until, name) for name, (until, event) in self._waits.items())
        self._now, self._go = max(self._now, at), name
        self._turns += 1
        self._cond.notify_all()
