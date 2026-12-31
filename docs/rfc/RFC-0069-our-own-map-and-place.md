# RFC-0069: Our own map and place: a SLAM module for depth cameras, a small depth sensor or a lidar

**Status:** Proposed, 2026-12-31. The operator asked for a module of our own, on the principles that
research has settled, and that works with depth cameras alone. Not built. Not reviewed yet.
**Belongs to:** [RFC-0068](RFC-0068-the-robot-knows-the-home.md), whose first day needs a map.
**Builds on:** [RFC-0040](RFC-0040-locations-and-prior-maps.md) (a site holds its maps),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (localisation as a plugin),
[RFC-0067](RFC-0067-playback-a-recorded-drive-through-todays-navigator.md) (recorded drives).
**Changes, if accepted:** RFC-0039's "SLAM Toolbox first" becomes "our module first, SLAM Toolbox to
compare with".

## 1. Is a lidar needed?

**No.** A map can be drawn from a depth camera alone. A lidar makes it easier and more exact.

| Robot | What it measures distance with | Can it draw a map? |
| --- | --- | --- |
| The duck | an 8 by 8 depth sensor, 45 degrees wide, to 4 m. Its other camera gives colour only | it does today, standing still, through Pollen's `mapd` |
| The camera robot | the OAK's depth picture, 69 degrees, 0.8 to 4 m as set here | yes, with this module |
| The same with the RPLIDAR C1 | a full turn, to 12 m | yes, the easiest case |
| The NXT and the EV3 with one sound beam | one distance, 30 degrees wide | not planned: one wide beam says too little |

What a narrow view costs, and what makes up for it:

- **It sees little at once.** The robot stops and turns round once: six pictures of 69 degrees
  make a full view. The wheels and the gyro say how the pictures lie to each other.
- **One flat wall says nothing about the place along it.** The match says so itself
  (`scanmatch.py` does), and the wheels carry the robot until a corner is seen.
- **It is less exact.** RTAB-Map's authors compared both in one large building: with a lidar, the
  wheels and a motion sensor their worst error was 0.05 to 0.10 m, with a depth camera's own
  motion estimate 0.7 to 0.9 m. We read those numbers in a summary, and ours will differ: homes
  are smaller, and we use the wheels.

A colour camera alone can do it too, but needs features to hold on to and fails on a blank wall.
It is not in this plan.

## 2. The principles, taken from others

| Principle | From | Here |
| --- | --- | --- |
| The wheels and the gyro guess, the view corrects the guess | all of them | as `map_fix` does today |
| Match the view to a local map, not to the last view, which drifts | Cartographer, RTAB-Map | small maps of the last few metres |
| Keep a view only after some driving or turning | SLAM Toolbox | a setting, so that neighbours overlap |
| A net of places tied by measured distances (pose graph). The map is drawn from it, and drawn again when it changes | all of them | the module's memory |
| Know a place again after a round (loop closure), and pull the whole net straight | all of them | match against older small maps close by, then the whole home when lost |
| One wrong tie ruins a map: ask for a clear winner, count doubtful ties for less, and drop a tie that the net disagrees with | RTAB-Map, SLAM Toolbox | required, with a test of its own: two alike rooms |
| Say "I am lost" | RTAB-Map | the navigator stops and turns to look; it never drives on a guess |
| Save the net and not only the picture, and find the place in it on the next day | SLAM Toolbox | kept with the site |
| Do not wipe out what the sensor merely stopped seeing | RTAB-Map | free only where a ray went through at that height |

Sources: [RTAB-Map](https://arxiv.org/abs/2403.06341) (partly through a summary),
[Cartographer](https://research.google/pubs/real-time-loop-closure-in-2d-lidar-slam/) (its
abstract, and what RTAB-Map's paper says of it), [SLAM
Toolbox](https://github.com/SteveMacenski/slam_toolbox). Their code is not copied.

## 3. The module

`libs/slam`: a library of its own, tested by itself. It knows no robot, no simulator and no page.

| In | Out |
| --- | --- |
| Movement since the last time, from wheels and gyro, and how sure | where the robot is, how sure, or "lost" |
| A view: points in the robot's frame with their height, where the sensor stands, and how far it can see | the map: wall, free, not seen |
| A saved home, if there is one | the saved home; and "the map was put right", with what moved |

**A view is points, whatever made it.** A depth picture, 64 distances or a lidar's turn become the
same thing, each through a small adapter. That is what makes one module do for every robot. A
robot with a lidar and a depth camera gives both.

**It keeps heights in bands.** A lidar sees one height. A depth picture sees a table's top and its
legs. The matching uses walls and tall furniture. For driving, all in the robot's height counts
(RFC-0068 section 8).

**When the map is put right, everything on it moves along.** Each remembered thing hangs on the
place it was seen from, not on the map's corner. Without that, a loop closed late would leave
every thing beside where it is.

It plugs in as a localisation with `live_map` true, the place `mapd` has today. The navigator does
not change its contract for it. The numbers come from the robot's profile. It runs beside the
navigator, so that a long sum never holds up a stop. It needs `numpy`, which the repository
already uses in other projects, and nothing else.

## 4. Tests

The truth is the simulator's, read by the test and never by the module (ADR-0022). Bars marked
"after a trial" are fixed before the counted run.

| Test | Passes when |
| --- | --- |
| **1. Drawn rooms,** no simulator: views made by sums, with wheel slip and noise | the right map and place; a round of four rooms closes; two alike rooms are never taken for one |
| **2. The same drives, three sensors:** three simulated homes, recorded once, played through the module with depth only, 8 by 8 only, lidar only | RFC-0068's map test for depth only and for the lidar. The 8 by 8 at least as good as `mapd` on the same drives |
| **3. Beside known software,** on the same drives, if the operator allows installing it | reported. If ours is clearly worse, that is said, and the operator chooses |
| **4. Next day:** started somewhere in a saved home, without being told where | finds its place or says "lost"; never a wrong place held as sure; the bar for how often after a trial |
| **5. Something moved:** a chair, a door | the map follows, the place stays |
| **6. Driving on its own map** | RFC-0068's ten drives a home |

**A simulator's walls are too easy.** The OAK measures depth by comparing two pictures, and a
blank white wall gives it little to compare. Test 2 is repeated with holes and noise in the depth,
set from what the real camera shows. Until a drive with the real camera, nothing here says that it
works in a real home.

## 5. Order

1. The library with test 1.
2. The adapters, and test 2 on recorded drives. **Here we know if depth alone is good enough.**
3. The plug for the navigator, turning round to look, and test 6 in the simulator.
4. Saving, the next day, and things that move along.
5. The real camera on a real floor, with the operator there.

Steps 1 and 2 move no robot, and can be built while the robotics lab finishes its training goal.
From step 3 on it is the robotics lab's part of the code. Who builds what is to be agreed.

## 6. Not covered

Several floors, stairs and ramps. Outdoors. Several robots drawing one map. A map from a colour
camera alone. A full 3D model of the home. Drawing while carried by hand.

## 7. Open questions

1. Do the recorded drives hold full depth pictures, or must new ones be recorded?
2. How large is a home before the sums take too long? Reckoned as fine for a few hundred kept
   views, not measured.
3. Is the OAK's depth on blank walls good enough? Only the real camera can say.
