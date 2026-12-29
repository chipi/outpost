# The navigation plan: what standard robots have and ours lack

Status: **plan, 2026-12-29.** The operator approved steps 1 to 4 on that day, for the simulator only,
and asked for a plan of the rest. Steps 5 to 9 are not built. It comes from two reviews of that day
(how the robots know where they are; which standard parts are missing), checked against the code.

What the operator asked for: a robot that finds its way in a flat it knows, with the sensors it has.
Not every robot has a lidar; most have a camera and some depth sensor. So every step takes
"distances over a field of view" from whatever gives them, and a lidar is an extra.

## The steps, in order

| Step | What changes | What it is for | How it is proved | State |
| --- | --- | --- | --- | --- |
| 1 | The position is corrected against the known map from the depth camera (`map_fix@1`) | the robot lost track: up to 24 cm off, an echo then shut a doorway | 18 drives a side, then 3 three-box searches a side | built, being compared |
| 2 | The same from the lidar, for a robot that has one | the camera sees one side only | the same drives, camera alone against camera and lidar | not built |
| 3 | A speed that rises gently, and a stop that begins in time | wheels spin at every start; the robot rolls past its goal | shortfall on straight drives; distance past the goal | not built |
| 4 | A simulated gyro that drifts like a real one; then the turn-slip constant goes | today's gyro is perfect, so the tests are too kind | steps 1 and 2 hold with it | not built |
| 5 | Backing out when wedged, then turning and trying again (wheeled robots) | "no room to turn" ends the goal at once | the two kitchen drives, and the saved starts that ended so | not built, needs a go |
| 6 | The depth camera sees obstacles too, and clears those that are gone | one narrow distance sensor sees everything today; an echo stays for good | saved drives: doorways shut by something not there | not built, needs a go |
| 7 | More distance kept while the position is unsure, less when it is sure | margins are fixed however lost the robot is | touches and goals reached on the long drives | not built, needs a go |
| 8 | One safety stop for every movement, with a slow zone before it | the stops sit in several places; turning and backing have their own | no more touches, no more stops than before | not built, needs a go |
| 9 | One ordered list of what to try when stuck, with a count for each | the attempts are spread through one long loop | same drives, same or better; each attempt told in the run | not built, needs a go |

## Why this order

- **Position first.** Steps 5 to 7 all act on where the robot believes it is and where it believes
  the obstacles are. Built on a wrong position they move the fault.
- **Backing out before the rest of the new behaviour.** It is small and it ended both kitchen drives.
- **Clearing only from a sensor that can clear.** The single wide echo sensor cannot say that a place
  is empty: a slanted wall gives no echo either. The depth camera and a lidar can.
- **Step 8 before 9.** Whatever is tried when stuck then passes the same stop.

## What each new behaviour must keep

- **Backing out:** no robot here has a sensor behind it. It backs only over ground it has just driven,
  a short way, slowly, and stops if its wheels turn and it does not move. The duck does not walk
  backwards (`navigator.py`, the note on its gait) and keeps its own recovery.
- **A real robot** gets none of this before the operator's go for that robot.
- **Values** (how far back, how fast, how gently) are the profile's, each with where it comes from.
- **One change per comparison,** its rule written before any drive, every unwanted drive read with
  the `run-analysis` skill.

## What we keep

The planner on the cost grid and its rule of keeping a good route; progress counted along the route;
the search that picks the next look by what it gains; before-and-after drives with alternating sides.

## Checked against the code, 2026-12-29

- The LEGO robots have no recovery: `NO_RECOVERY` in `navcore/generic.py`. The duck has one
  (`robots/duck/src/duck/nav/recovery.py`).
- Remembered echoes are taken away only by `second_look` (an echo that shuts the only way) and
  `forget_blocked_near`; there is no general clearing.
- `docs/wip/PRIOR-ART.md` named several of these gaps on 2026-11-18.

## Not covered

Navigation on a map the robot does not have; stairs and drops for the wheeled robots; people and
pets that move; the duck's gait; anything measured on a real robot.
