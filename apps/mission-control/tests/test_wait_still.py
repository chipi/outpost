"""corepath.wait_still: a stop that lands late is a stop, one that never lands is not. The sim_nxt check "stands still once released" looked once, 0.6 s
after the release; on a loaded host the tracks' stop lands later than that (the gate or the simulator not scheduled), and the robot was still coasting.
A fake truth stands in for the simulator: no robot, no simulator."""

import math
import time

from common import check, finish
from corepath import stands_still, wait_still


def coasting(until_s):
    """A truth that moves along x until `until_s` seconds after the release, then rests."""
    t0 = time.monotonic()

    def truth():
        t = min(time.monotonic() - t0, until_s)
        return (0.1 * t, 2.0, math.pi / 2)
    return truth


late = coasting(1.0)
check("the old single look, 0.6 s after the release, sees a robot whose stop lands at 1 s still moving", stands_still(late) is False)
check("wait_still waits it out: the robot stands once the stop has landed", wait_still(coasting(1.0), 5.0) is True)
t0 = time.monotonic()
check("a robot that never stops is not still, and the wait is bounded", wait_still(coasting(1e9), 1.5) is False and time.monotonic() - t0 < 4.0)
check("a robot already at rest is still at once", wait_still(coasting(0.0), 5.0) is True)
finish("test_wait_still")
