# RFC-0069: Our own map and place: a SLAM module for depth cameras, a small depth sensor or a lidar

**Status:** Proposed, 2026-12-31. The operator asked for a module of our own, on the principles that
research has settled, and that works with depth cameras alone. Not built.
**Reviewed 2026-12-31** by the robotics lab, from its drives; its findings are in this text.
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

- **It sees little at once.** The robot stops and turns round once, with 8 to 10 pictures of 69
  degrees, so that neighbours share enough to be matched to each other. The wheels alone would
  bend the circle: this robot is carried backwards as it turns, reads a clockwise turn 2.5 %
  short, and its gyro drifts by up to 0.5 degrees a second (in the simulator). Turning also needs
  room, which is not always there.
- **One flat wall says nothing about the place along it.** The match says so itself
  (`scanmatch.py` does), and the wheels carry the robot until a corner is seen.
- **It is blind up close.** The OAK starts at 0.8 m, so in a hall 0.7 m wide it sees neither side
  wall beside it. Homes have such halls, so the tests have one.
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
| A view belongs to the moment it was taken. 0.1 s of error gave the lab a degree in the heading | the lab's own drives | the module looks up the movement of that moment |
| A wrong jump is worse than none. The duck once moved its belief by 0.9 m while turning, and touched something | the lab's own drives | a jump over a set size waits until a view from another place agrees |
| Match on finer cells than the map shows: cells of 5 cm left the robot a steady 3 cm behind | the lab's own drives | two sizes, both settings |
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

It plugs in as a localisation with `live_map` true, in a process of its own, the place `mapd` has
today, so that a long sum never holds up a stop. The robot's own movement runs on without jumps,
and the module only gives corrections, each with its time. The numbers come from the robot's
profile. It needs `numpy`, which the repository already uses in other projects, and nothing else.

**The navigator needs two additions.** Today it moves all it remembers by one and the same step
after a correction, but a net that is put right moves each part differently. So it must be able to
ask "where is this place now?". And "lost" must reach it as a state, not only as a low certainty.

## 4. Tests

The truth is the simulator's, read by the test and never by the module (ADR-0022). Bars marked
"after a trial" are fixed before the counted run.

| Test | Passes when |
| --- | --- |
| **1. Drawn rooms,** no simulator: views made by sums, with wheel slip and noise | the right map and place; a round of four rooms closes; two alike rooms are never taken for one; in a long corridor it says that it does not know the place along it; what is there in one view and gone in the next does not become a wall; a wrong jump is held |
| **2. The same drives, three sensors:** three simulated homes, one with a hall 0.7 m wide, recorded once and played through the module with depth only, 8 by 8 only, lidar only | for depth only and for the lidar: every room is there, no doorway shut, no false opening; the largest position error is reported |
| **2b. The duck's old drives:** several hundred, recorded since 2026-12-30 with every frame, `mapd`'s answers and the truth | at least as good as `mapd` on the same drives. They are single rooms, and say nothing about closing a round |
| **3. Beside known software,** on the drives of test 2, if the operator allows installing it | reported. If ours is clearly worse, that is said, and the operator chooses |
| **4. Next day:** started somewhere in a saved home, without being told where | finds its place or says "lost"; never a wrong place held as sure; the bar for how often after a trial |
| **5. Something moved:** a chair, a door, a person walking through during the tour | the map follows, the place stays |
| **6. Driving on its own map** | RFC-0068's ten drives a home |

**A simulator's walls are too easy.** The OAK measures depth by comparing two pictures, and a
blank white wall gives it little to compare. Test 2 is repeated with holes and noise in the depth,
set from what the real camera shows. Until a drive with the real camera, nothing here says that it
works in a real home.

## 5. Order

1. The library with test 1: matching against the map as it grows.
2. The adapters, the recordings, tests 2 and 2b. **Here we know if depth alone is good enough.**
3. The net with loop closure, measured on the same drives before and after. It is the hard half;
   the measured drives say how much of it a home needs. Finding the place on the next day needs
   its saved views in any case.
4. The plug for the navigator, turning round to look, and test 6 in the simulator.
5. Things that move along when the map is put right.
6. The real camera on a real floor, with the operator there.

**Who:** the computer vision session builds the library, steps 1 to 3, which move no real robot.
The robotics lab builds the navigator's side from step 4, after its training goal. Agreed on
2026-12-31. Nothing starts before the operator accepts this text.

**The recordings are new.** The camera robot's old drives kept a thin slice of the depth picture,
60 columns twice a second, and not the whole. Whole pictures of 640 by 480 are 0.6 MB each, so the
size and the rate are fixed first. With them go the wheels and the gyro apart and raw, the time
and the camera's place of each picture, and the truth in a file of its own.

## 6. Not covered

Several floors, stairs and ramps. Outdoors. Several robots drawing one map. A map from a colour
camera alone. A full 3D model of the home. Drawing while carried by hand.

## 7. Open questions

1. How small can the recorded depth pictures be, and how few, before the map gets worse?
2. How large is a home before the sums take too long? Reckoned as fine for a few hundred kept
   views, not measured.
3. Is the OAK's depth on blank walls good enough? Only the real camera can say.
