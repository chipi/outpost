"""A process that ends when its parent does (OPEN-ITEMS, "a navigator outlived its run"). The referee and the runner start a navigator in a session of its own, and the host service
stops the referee with SIGTERM, a wait, then SIGKILL: a referee killed before its `close()` has stopped the navigator leaves it running. So the starter tells the navigator its own pid
in `OUTPOST_EXIT_WITH_PARENT`, and the navigator's server calls `start_from_env()`: a daemon thread looks once a second whether its parent is still that pid (a parent that dies hands
its children to init or a subreaper, so `os.getppid()` changes, however it died, SIGKILL included), and when it is not asks the process to end with SIGTERM and, if it is still there
after GRACE_S (a handler that waits, a signal that is ignored), ends it. A navigator run by hand is not told and is not watched. Standard library only.

    parentwatch.start_from_env()        # in a server's `serve`; the starter sets parentwatch.ENV in the child's environment
"""

import os
import signal
import threading
import time

ENV = "OUTPOST_EXIT_WITH_PARENT"
POLL_S = 1.0
GRACE_S = 5.0


def start_from_env(env=None, poll_s: float = POLL_S, grace_s: float = GRACE_S, getppid=os.getppid, kill=os.kill, die=os._exit, sleep=time.sleep):
    """Start the watch when `env` (default this process's) names a parent; the thread, or None when it does not. `getppid`, `kill`, `die` and `sleep` are for a test."""
    # popped from this process's own environment: a process it starts has another parent, and would end at once
    raw = os.environ.pop(ENV, None) if env is None else env.get(ENV)
    if not raw:
        return None
    parent = int(raw)

    def watch() -> None:
        while getppid() == parent:
            sleep(poll_s)
        kill(os.getpid(), signal.SIGTERM)
        sleep(grace_s)
        die(1)

    t = threading.Thread(target=watch, name="parent-watch", daemon=True)
    t.start()
    return t
