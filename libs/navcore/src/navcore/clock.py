"""The navigator's one source of time (RFC-0062 step 1). Every module here reads it as `time` and waits on it; none imports the standard `time`.

By default it is the standard module, real time, and on a real robot always. A stepped clock is installed by `use` before a navigator is made, in a simulator only."""

import time as _wall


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
