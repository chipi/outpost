"""A process that ends when its parent does (OPEN-ITEMS, "a navigator outlived its run"). The referee and the runner start a navigator in a session of its own, and the host service
stops the referee with SIGTERM, a wait, then SIGKILL: a referee killed before its `close()` has stopped the navigator leaves it running. So the starter tells the navigator its own pid
in `OUTPOST_EXIT_WITH_PARENT`, and the navigator's server calls `start_from_env()`: a daemon thread looks once a second whether its parent is still that pid (a parent that dies hands
its children to init or a subreaper, so `os.getppid()` changes, however it died, SIGKILL included), and when it is not asks the process to end with SIGTERM and, if it is still there
after GRACE_S (a handler that waits, a signal that is ignored), ends it. A navigator run by hand is not told and is not watched. Standard library only.

A server started through `uv run` has uv for its parent, and uv stays when its own starter is killed (2027-01-01: two Observatories and two host services of cut-off tests, still
running after 4 to 15 days). Its starter tells it itself instead, `env.update(parentwatch.of_this_process())`: the watch then looks for that process, by pid and start time.

    parentwatch.start_from_env()        # in a server's `serve`; the starter sets parentwatch.ENV, or of_this_process(), in the child's environment
"""

import os
import signal
import threading
import time

ENV = "OUTPOST_EXIT_WITH_PARENT"
STARTER_ENV = "OUTPOST_EXIT_WITH_STARTER"       # pid:start time of the process to end with, when programs may stand between it and this one
POLL_S = 1.0
GRACE_S = 5.0


def started_at(pid: int) -> str | None:
    """The process's start time as the kernel counts it, None when it is gone (or a zombie): with the pid, one process and no later one of that pid."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            stat = f.read().rsplit(")", 1)[1].split()
    except OSError:
        return None
    return None if stat[0] == "Z" else stat[19]


def of_this_process() -> dict:
    """What a program this process starts, directly or through `uv run`, is told so that it ends with it. Empty where the system has no /proc: it is not watched there."""
    at = started_at(os.getpid())
    return {} if at is None else {STARTER_ENV: f"{os.getpid()}:{at}"}


def start_from_env(env=None, poll_s: float = POLL_S, grace_s: float = GRACE_S, getppid=os.getppid, kill=os.kill, die=os._exit, sleep=time.sleep):
    """Start the watch when `env` (default this process's) names a parent; the thread, or None when it does not. `getppid`, `kill`, `die` and `sleep` are for a test."""
    # popped from this process's own environment: a process it starts has another parent, and would end at once
    raw = os.environ.pop(ENV, None) if env is None else env.get(ENV)
    starter = os.environ.pop(STARTER_ENV, None) if env is None else env.get(STARTER_ENV)
    if raw:
        parent = int(raw)
        there = lambda: getppid() == parent                                        # noqa: E731
    elif starter:
        pid, _, at = starter.partition(":")
        there = lambda: started_at(int(pid)) == at                                 # noqa: E731
    else:
        return None

    def watch() -> None:
        while there():
            sleep(poll_s)
        kill(os.getpid(), signal.SIGTERM)
        sleep(grace_s)
        die(1)

    t = threading.Thread(target=watch, name="parent-watch", daemon=True)
    t.start()
    return t
