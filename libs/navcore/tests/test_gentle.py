"""A start that rises gently and a goal that is braked for (docs/wip/NAVIGATION-PLAN.md step 3): off for a profile without the numbers; with them the forward speed rises by at most
accel_mps2, a stop is never held back, and the speed at the goal's edge is the slowest walk. No robot, no socket. Run: make test-navcore, or `uv run python tests/test_gentle.py` in libs/navcore."""

import copy
import math

from navcore.follow import FollowState, Twist, slowed, step
from navcore.plugins.diffdrive import DiffDrive
from runfile.profile import Profile
from support import check, finish, profile

EV3 = profile("ev3")
data = copy.deepcopy(EV3.data)
data["locomotion"].update(accel_mps2=1.0, brake_mps2=1.0)
GENTLE = Profile(data, "sim")

plain, soft = DiffDrive(EV3), DiffDrive(GENTLE)
check("a profile without the number starts at once", plain.eased(0.497, 0.0) == 0.497)

now, sent = 10.0, []
for _ in range(8):
    sent.append(soft.eased(0.497, now))
    now += 0.1
check("the speed rises a tenth of a metre per second each tick, up to what was asked",
      all(math.isclose(a, b) for a, b in zip(sent, (0.1, 0.2, 0.3, 0.4, 0.497, 0.497, 0.497, 0.497))), sent)
check("a stop is sent at once", soft.eased(0.0, now) == 0.0)
check("after the stop it rises from nothing again", math.isclose(soft.eased(0.497, now + 0.1), 0.1))
check("a lower speed is sent at once", soft.eased(0.05, now + 0.2) == 0.05)
soft.eased(0.0, now + 0.3)
check("a long pause is not time the wheels sped up in", math.isclose(soft.eased(0.497, now + 60.0), 0.1))
check("backwards is not held", soft.eased(-0.1, now + 60.1) == -0.1 and math.isclose(soft.eased(0.497, now + 60.2), 0.1))

loco, tol = GENTLE.locomotion, GENTLE.locomotion.goal_tol_m
full = Twist(0.497, 0.3)
check("without the number the walk is as it was", slowed(full, 0.0, EV3.locomotion) == full)
check("far from the goal it cruises", slowed(full, 1.0, loco) == full)
check("near it the speed is what stops in the way left", math.isclose(slowed(full, 0.05, loco).vx, math.sqrt(0.1)) and slowed(full, 0.05, loco).vyaw == 0.3)
check("at the edge it is the slowest walk, never less", slowed(full, 0.0, loco).vx == loco.slowest_mps and slowed(full, -1.0, loco).vx == loco.slowest_mps)
check("a turn on the spot stays one", slowed(Twist(0.0, 1.0), 0.0, loco) == Twist(0.0, 1.0))

tw, done = step([(0.0, 0.0), (0.5, 0.0), (1.0, 0.0)], (1.0 - tol - 0.02, 0.0, 0.0), 0.0, FollowState(), loco, soft)
check("the follower brakes for its goal", not done and math.isclose(tw.vx, max(loco.slowest_mps, math.sqrt(0.04)), rel_tol=1e-6), tw)

finish("a gentle start and an early brake")
