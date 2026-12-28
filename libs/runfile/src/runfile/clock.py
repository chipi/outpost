"""A program's one source of time (RFC-0062). A module reads it as `time` and waits on it, in place of the standard module, which it is by default: real time, and on a real
robot always. A stepped clock is installed by `use` when the program starts, in a simulator only."""

import time as _wall

from . import steppedclock


class _Now:
    """The clock in use, whichever it is when it is asked. What a stepped clock does not serve (a date's form, for a folder's name) is the standard module's."""

    def __getattr__(self, name):
        return getattr(_clock, name) if hasattr(_clock, name) else getattr(_wall, name)


_clock = _wall
time = _Now()


def current(name=None):
    """The clock in use itself, for a plugin that is handed one: the standard module by default. `name`: a module's own `time`, which a test may have replaced with its clock."""
    return _clock if name is None or name is time else name


def use(clock):
    """Make `clock` the navigator's; the one before it is given back, for a test to restore."""
    global _clock
    before, _clock = _clock, clock
    return before


def wait(event, seconds: float) -> bool:
    """Until `event` (a threading.Event) is set or `seconds` of the clock in use have passed; whether it is set."""
    return event.wait(seconds) if _clock is _wall else _clock.wait(event, seconds)


def stepped() -> bool:
    return _clock is not _wall


def made() -> dict:
    """What a run's record adds on a stepped clock, whose own date is a fixed one: when the run was really made. Nothing on real time."""
    return {"real_started_at_ns": _wall.time_ns()} if stepped() else {}


def thread(name: str, target, args: tuple = (), expected: bool = False):
    """A thread that waits on the clock, not started: counted when the clock in use is a stepped one."""
    return steppedclock.thread(_clock, name, target, args, expected)
