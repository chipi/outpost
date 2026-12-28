"""One simulated clock for the programs of a stepped run (RFC-0062 step 2), for a simulator only.

Time stands still while any member runs. A member is a thread that waits on the clock, announced by name with `expect` before it starts and counted from then on. When every
member waits and no message is held, the clock jumps to the earliest moment waited for and lets that one member go on; two of the same moment go in the order of their names.
So one member runs at a time, and what the machine does between two waits changes how long a run takes, not what happens in it.

A message to a thread that is no member (a socket's reader) is held from before it is sent until it is dealt with, `hold` and `release`: the clock does not pass it.

The programs of one run are several: the one that holds the world makes the clock and serves it on a Unix socket (`serve`), and the others follow it through a `Remote`, which
answers as the clock itself does. A member's connection is its membership: a program that ends leaves the clock with it.

With `idle_after_s` the clock runs that long by itself, for the programs to come up, and then stands until a member that drives a run joins (`join(name, drives=True)`: the
referee, for one goal). Between goals nothing moves and nothing is spent, and every goal starts at the same moment of the others' rhythm.

A member that asks another program for something which itself waits on the clock (`goal.start`) lends it its turn: `with lent(clock, "its name")`. The clock goes on while the
borrower is a member, and stands again from the borrower's leaving to the lender's return.

A member that never waits again would stop the clock for ever: after `limit_s` of real time without a turn every waiter raises `Stalled`, which names who was running."""

import json
import socketserver
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import jsonrpc


LEAST_S = 1e-6          # the shortest wait: one the clock's number is too coarse for would leave the time as it was, and the loop that asked would ask for ever


class Stalled(RuntimeError):
    """The clock stood for longer than its limit in real time."""


class SteppedClock:
    def __init__(self, start: float = 1000.0, epoch_ns: int = 1_700_000_000_000_000_000, limit_s: float = 60.0, idle_after_s: float | None = None):
        self._start, self._now, self._epoch_ns, self.limit_s = start, start, epoch_ns, limit_s
        self._idle_at = None if idle_after_s is None else start + idle_after_s
        self._drivers: set = set()
        self._lent: dict = {}            # lender -> borrower
        self._cond = threading.Condition()
        self._expected: set = set()
        self._names: dict = {}           # thread ident -> member name
        self._waits: dict = {}           # member name -> (until, event or None)
        self._go: str | None = None      # the member whose turn it is, until it has taken it
        self._held = 0
        self._turns = 0
        self._broken: str | None = None
        self._woke = threading.local()   # .at: when, in real time, a member's last wait ended

    # ---- reading ------------------------------------------------------------------------------------------------------------------------------------------
    def monotonic(self) -> float:
        with self._cond:
            return self._now

    def time_ns(self) -> int:
        with self._cond:
            return self._epoch_ns + round((self._now - self._start) * 1e9)

    def time(self) -> float:
        return self.time_ns() / 1e9

    def real_since_wait(self) -> float | None:
        """Real seconds since this thread's last wait on the clock ended: what it has worked for while the clock stood. None before its first."""
        at = getattr(self._woke, "at", None)
        return None if at is None else time.perf_counter() - at

    # ---- who is counted -----------------------------------------------------------------------------------------------------------------------------------
    def expect(self, name: str, free: bool = False) -> str:
        """A member is about to start: the clock stands until it has joined and waits. The name it joins by: `name`, or with `free` the first of `name`, `name.2`, ... that nobody has (the last
        goal's thread of that name may still wait for a clock that stands)."""
        with self._cond:
            taken, asked, n = self._expected | set(self._names.values()), name, 1
            while free and name in taken:
                n += 1
                name = f"{asked}.{n}"
            if name in taken:
                raise ValueError(f"the clock has a member {name!r} already")
            self._expected.add(name)
            return name

    def join(self, name: str, drives: bool = False, new: bool = False) -> None:
        """This thread is the member `name` from its first turn, which this waits for: several that start at one moment go in the order of their names. `drives`: it is a run's,
        and an idle clock goes on while it is a member. `new`: it need not have been expected (a turn that may have been lent to it, or not)."""
        with self._cond:
            if name in self._names.values():
                raise ValueError(f"the clock has a member {name!r} already")
            if name not in self._expected and not new:
                raise ValueError(f"the clock does not expect {name!r}")
            if threading.get_ident() in self._names:
                raise ValueError(f"this thread is {self._names[threading.get_ident()]!r} already")
            self._expected.discard(name)
            self._names[threading.get_ident()] = name
            if drives:
                self._drivers.add(name)
            begins = max(0.0, self._idle_at - self._now) if drives and self._idle_at is not None else 0.0      # never before the clock's own first seconds are over
        self._wait(None, begins)

    def leave(self) -> None:
        """This thread is no member any more; the clock no longer waits for it."""
        with self._cond:
            name = self._names.pop(threading.get_ident(), None)
            self._drivers.discard(name)
            self._lent.pop(name, None)
            self._turn()

    def lend(self, to: str) -> None:
        """This member's turn is `to`'s, who is expected from now on, until `returned`."""
        with self._cond:
            name = self._names[threading.get_ident()]
            if to in self._expected or to in self._names.values():
                raise ValueError(f"the clock has a member {to!r} already")
            self._expected.add(to)
            self._lent[name] = to
            self._turn()

    def returned(self) -> None:
        """The turn is this member's again. A borrower that never came (it refused at once) is not waited for."""
        with self._cond:
            to = self._lent.pop(self._names[threading.get_ident()])
            self._expected.discard(to)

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
            self._waits[name] = (self._now + (max(LEAST_S, seconds) if seconds > 0.0 else 0.0), event)
            self._turn()
            while self._go != name:
                if self._broken:
                    raise Stalled(self._broken)
                turns = self._turns
                if not self._cond.wait(self.limit_s) and self._turns == turns and self._go != name and not self._idle():
                    self._broken = self._broken or f"no turn in {self.limit_s} s of real time at {self._now:.3f}: {self._why()}"
                    self._cond.notify_all()
            self._go = None
            del self._waits[name]
        self._woke.at = time.perf_counter()

    def _running(self) -> set:
        """The members neither waiting nor lending to one who is here."""
        here = set(self._names.values())
        return {n for n in here - set(self._waits) if self._lent.get(n) not in here}

    def _idle(self) -> bool:
        """Whether the clock stands for want of a run."""
        return self._idle_at is not None and not self._drivers and not self._running() and not self._held and not self._expected

    def _why(self) -> str:
        busy = sorted(self._running()) + ([self._go] if self._go else [])
        return "; ".join([f"running: {', '.join(busy) or 'nobody'}"] + ([f"not started: {', '.join(sorted(self._expected))}"] if self._expected else [])
                         + ([f"messages held: {self._held}"] if self._held else []))

    def _turn(self) -> None:
        """The next member's turn, when nobody runs. Called with the lock held."""
        if self._go is not None or self._held or self._expected or not self._waits or self._running():
            return
        at, name = min((self._now if event is not None and event.is_set() else until, name) for name, (until, event) in self._waits.items())
        if self._idle_at is not None and not self._drivers and at >= self._idle_at:
            return
        self._now, self._go = max(self._now, at), name
        self._turns += 1
        self._cond.notify_all()


def thread(clock, name: str, target, args: tuple = (), expected: bool = False) -> threading.Thread:
    """A thread that runs `target`, not started. On a stepped clock it is counted as the member `name` from now on, so start it; on the standard `time` module it is a plain one.
    `expected`: the program that made the clock expects it already."""
    if not hasattr(clock, "expect"):
        return threading.Thread(target=target, args=args, name=name, daemon=True)
    member = name if expected else clock.expect(name, free=True)

    def run():
        clock.join(member, new=expected)
        try:
            target(*args)
        finally:
            clock.leave()
    return threading.Thread(target=run, name=name, daemon=True)


NAV_REQUEST = "nav-request"                 # the navigator's member while a `goal.start` waits for the robot's first state: its caller lends its turn to this name
PAYLOAD_WAITS = ("localise", "goal.start", "stop")       # the payload contract's methods that may wait on the clock before they answer: called with a turn lent
CONNECTOR = "outpost-connector-state"       # the connector's member: a gate program expects it, so the clock starts when both are there


@contextmanager
def counted(clock, name: str, drives: bool = False):
    """This thread is the member `name` for a while (a request's thread that has to wait on the clock); nothing on the standard `time` module."""
    if not hasattr(clock, "expect"):
        yield
        return
    clock.join(name, drives, new=True)
    try:
        yield
    finally:
        clock.leave()


@contextmanager
def lent(clock, to: str):
    """While this member asks another program for something that waits on the clock there, as its member `to`; nothing on the standard `time` module."""
    if not hasattr(clock, "lend"):
        yield
        return
    clock.lend(to)
    try:
        yield
    finally:
        clock.returned()


class _Member(socketserver.StreamRequestHandler):
    """One connection to the served clock. A member's own: the thread that answers it is the member, to the clock, and leaves when the connection ends."""

    def handle(self) -> None:
        clock, joined = self.server.clock, False

        def call(method: str, params: dict):
            nonlocal joined
            if method == "clock.expect":
                return clock.expect(params["name"], bool(params.get("free")))
            elif method == "clock.join":
                clock.join(params["name"], bool(params.get("drives")), bool(params.get("new")))
                joined = True
            elif method == "clock.sleep":
                clock.sleep(params["seconds"])
            elif method == "clock.lend":
                clock.lend(params["to"])
            elif method == "clock.returned":
                clock.returned()
            elif method == "clock.leave":
                clock.leave()
                joined = False
            elif method != "clock.now":
                raise jsonrpc.UnknownMethod(method)
            return {"monotonic": clock.monotonic(), "time_ns": clock.time_ns()}

        try:
            for line in self.rfile:
                reply = jsonrpc.answer(line, call)
                if reply is not None:
                    self.wfile.write((json.dumps(reply) + "\n").encode())
        except (OSError, ValueError):
            pass
        finally:
            if joined:
                clock.leave()


class _Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


def serve(path, clock: SteppedClock) -> _Server:
    """`clock` on the Unix socket `path`, for the run's other programs; `shutdown()` and `server_close()` end it."""
    path = Path(path)
    if path.is_socket():
        path.unlink()
    server = _Server(str(path), _Member)
    server.clock = clock
    threading.Thread(target=server.serve_forever, name="stepped-clock", daemon=True).start()
    return server


class Remote:
    """The clock another program serves. A member's reading is the one its last wait ended with: time stands while it runs. A thread that is no member asks each time.

    `wait` sees its event when its time is up, not before: the event is this program's and the clock another's."""

    def __init__(self, path, limit_s: float = 60.0):
        self.path, self.limit_s = path, limit_s
        self._mine = threading.local()           # .link, .now of a member's thread
        self._ask, self._ask_lock = None, threading.Lock()

    def _shared(self, method: str, params: dict | None = None) -> dict:
        with self._ask_lock:
            self._ask = self._ask or jsonrpc.Client(self.path, timeout=self.limit_s)
            return self._ask.call(method, params)

    def _now(self) -> dict:
        return getattr(self._mine, "now", None) or self._shared("clock.now")

    def monotonic(self) -> float:
        return self._now()["monotonic"]

    def time_ns(self) -> int:
        return self._now()["time_ns"]

    def time(self) -> float:
        return self.time_ns() / 1e9

    def expect(self, name: str, free: bool = False) -> str:
        return self._shared("clock.expect", {"name": name, "free": free})

    def join(self, name: str, drives: bool = False, new: bool = False) -> None:
        self._mine.link = jsonrpc.Client(self.path, timeout=2 * self.limit_s)      # the clock's own limit speaks first
        self._mine.now = self._mine.link.call("clock.join", {"name": name, "drives": drives, "new": new})

    def leave(self) -> None:
        link, self._mine.link, self._mine.now = self._mine.link, None, None
        link.call("clock.leave")
        link.close()

    def lend(self, to: str) -> None:
        self._mine.link.call("clock.lend", {"to": to})

    def returned(self) -> None:
        self._mine.now = self._mine.link.call("clock.returned")

    def sleep(self, seconds: float) -> None:
        link = getattr(self._mine, "link", None)
        if link is None:
            raise RuntimeError(f"thread {threading.current_thread().name!r} waits on the stepped clock and is not counted: `expect` and `join` it")
        self._mine.now = link.call("clock.sleep", {"seconds": seconds})
        self._mine.woke = time.perf_counter()

    def real_since_wait(self) -> float | None:
        """As SteppedClock's."""
        at = getattr(self._mine, "woke", None)
        return None if at is None else time.perf_counter() - at

    def wait(self, event, seconds: float) -> bool:
        if not event.is_set():
            self.sleep(seconds)
        return event.is_set()
