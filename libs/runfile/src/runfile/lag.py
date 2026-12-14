"""Says when a process was starved (W7, the load stalls): a thread that asks for 50 ms of sleep and gets over LAG_S more means every thread of the
process waited that long too, for the machine's CPU or for the interpreter's lock; a stall that never shows here is another process's. One line, with
the wall-clock time and the process's name, in the same form as the referee's and the truth sampler's logs, so the logs of the processes of one run
are compared by time. Standard library only.

    lag.watch("nxt-web")        # a daemon thread; the lines go to stderr
"""

import sys
import threading
import time

LAG_S = 0.25
PERIOD_S = 0.05


def stamp() -> str:
    return f"{time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}"


def watch(name: str, lag_s: float = LAG_S, period_s: float = PERIOD_S, say=None) -> threading.Thread:
    """Start the watch. `say(line)` takes the line (default: stderr)."""
    say = say or (lambda line: print(line, file=sys.stderr, flush=True))

    def run() -> None:
        while True:
            asked = time.monotonic()
            time.sleep(period_s)
            late = time.monotonic() - asked - period_s
            if late > lag_s:
                say(f"{stamp()} {name}: not scheduled for {late * 1000:.0f} ms (a {period_s * 1000:.0f} ms sleep took {(late + period_s) * 1000:.0f} ms)")

    t = threading.Thread(target=run, name="lag-watch", daemon=True)
    t.start()
    return t
