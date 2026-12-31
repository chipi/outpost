# RFC-0069: Our own map and place: SLAM from a depth camera, a small depth sensor or a lidar

**Status:** Accepted by the operator, 2026-12-31, with Rust in the repository: the whole design
and its plan. The operator asked for a module of our own, on settled principles, that works
without a lidar, runs in the simulator without knowing the map, can be watched and compared in the
Observatory, and whose mapper can be changed for another. The robotics lab and an advisor reviewed
it the same day. **Built:** step 0 (`maploc` is the base) and the module of step 1 with its
made-up homes, on the branch `map-module`. Not built: the rest.
**Belongs to:** [RFC-0068](RFC-0068-the-robot-knows-the-home.md), whose first day needs a map.
**Builds on:** [RFC-0040](RFC-0040-locations-and-prior-maps.md) (a site holds its maps),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (localisation as a plugin),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the robot never sees the truth).
**Changes:** RFC-0039's "SLAM Toolbox first" becomes "our module first".

## 1. What we want to see

A person puts a robot into a home it does not know, in the simulator. It drives, and its own map
grows on the screen, over a faint drawing of the true home that only the person sees. It finds
rooms, says when it is unsure, and pulls the map straight when it recognises a place. At the end
the page says how good the map is. Later the same module does it in a real home, where there is no
true drawing.

## 2. Is a lidar needed?

**No.** It makes the work easier and more exact.

| Robot | Measures distance with | Can it draw a map? |
| --- | --- | --- |
| The duck | an 8 by 8 depth sensor, 45 degrees, to 4 m. Its other camera gives colour only | it does today, standing still, through Pollen's `mapd` |
| The camera robot | the OAK's depth picture, 69 degrees, set here to 0.8 to 4 m | yes, with this module |
| The same with the RPLIDAR C1 | a full turn, to 12 m | yes, the easiest case |
| The NXT and the EV3 with one sound beam | one distance, 30 degrees wide | not planned: it says too little |

What a narrow view costs:

- **It sees little at once.** The robot stops and turns round once, with 8 to 10 pictures that
  overlap and are matched to each other. The wheels alone would bend the circle: in the simulator
  this robot is carried backwards as it turns, and its gyro drifts by up to 0.5 degrees a second.
  Turning also needs room.
- **One flat wall says nothing about the place along it.** The matching must say so, and the
  wheels carry the robot until a corner is seen.
- **It is blind up close.** The OAK starts at 0.8 m. In a hall 0.7 m wide it sees neither side
  wall beside it.
- **It is less exact.** RTAB-Map's authors found a worst error of 0.05 to 0.10 m with a lidar,
  wheels and a motion sensor, and of 0.7 to 0.9 m with a depth camera's own motion estimate, in a
  large building (read in a summary).

## 3. What we base it on

**On `maploc`, the library inside the duck's `mapd`.** We take its core as the start of our own
module and change what is the duck's. It is Pollen's, Apache 2.0, about 5,000 lines of Rust with
its tests. It has what is hard and slow to get right: matching that says how sure it is in each
direction, the net of places, loop closure with its checks, being lost and finding itself again,
and going on from a saved map.

| Part of `maploc` | We |
| --- | --- |
| voting views into one place, matching, the net, loop closure, lost, saved sessions | keep. They know no sensor and no duck |
| its input: the duck's messages, head joints and 64 distances | replace: movement and points from any sensor |
| its rule for a new place: only while the robot stands | change: after some driving or turning. A stop stays the best case, since our robot also turns round to look |

**Why not write it anew.** The experiment of section 9 did, and left out two things that `maploc`
has: every view counts, not one in five, and the last few places are put right after every match,
not only at a loop. That is most likely why it was half a metre off on the way.

**What it costs: Rust in our repository.** Building it and its tests becomes a job on GitHub, and
changes need someone who reads Rust, which the agents do. Cargo is on this machine, and the lab
already compiles Pollen's programs for the simulator. The licence text stays with the code, and
changed files say so.

**The trial, 2026-12-31.** 45 drives in made-up homes. The core builds alone, and closes loops
while driving. At first the depth camera got lost by metres: a wall never seen before counted as
proof against the map. Now only a wall on floor that was seen clear does. With the 8 by 8 sensor
it was hardly better than the wheels, so the duck keeps `mapd`.

**The module, the same day,** with the wheels' and the gyro's faults of the simulated robot, three
drives each. No drive got lost and no door was shut.

| Home | Sensor | Largest error on the way | Wheels alone, at the end |
| --- | --- | --- | --- |
| Four rooms | Lidar | 0.04 to 0.12 m | 0.87 to 0.94 m |
| Four rooms | Depth camera | 0.37 to 0.46 m | the same |
| Two alike rooms | Lidar | 0.03 to 0.13 m | 0.49 to 0.50 m |
| Two alike rooms | Depth camera | 0.22 to 0.46 m | the same |
| Long hall | either | 0.01 to 0.26 m | 0.01 to 0.27 m: no help |

The depth camera is not good enough on the way yet.

| Others looked at | Licence | Why not the base |
| --- | --- | --- |
| Cartographer | Apache 2.0 | no longer maintained |
| SLAM Toolbox | LGPL 2.1 | needs ROS |
| RTAB-Map | BSD | large, C++, no Python package that we found. A good one to compare with |
| GTSAM | BSD | only solves nets |
| small_gicp, KISS-SLAM | MIT | for dense 3D clouds; our views have 8 to 360 points |

## 4. The parts

```mermaid
flowchart LR
  W[Wheels and gyro] --> M
  D[Depth picture] --> A1[Adapter] --> M
  T[8 by 8 sensor] --> A2[Adapter] --> M
  L[Lidar] --> A3[Adapter] --> M
  subgraph M[libs/slam]
    direction TB
    G[Guess from the movement] --> P[Match the view] --> N[Net of places] --> R[Draw the map]
    N --> O[Know an old place again] --> N
  end
  M --> V[Navigator: where am I, what is free]
  M --> S[Site: the saved home]
  M --> F[Recording] --> Q[Observatory: beside the true home]
```

`libs/slam` knows no robot, no simulator and no page. It runs in a process of its own, as `mapd`
does, so that a long sum never holds up a stop.

| In | Out |
| --- | --- |
| Movement, with its time and how sure | corrections of the place, each with its time; how sure; `ok`, `unsure` or `lost` |
| A view: points with their height, how far each ray was free, where the sensor stands, and when | the map: wall, free, not seen |
| A saved home, if there is one | the saved home; "the map was put right", with what moved |

**The mapper can be changed for another.** Everything outside speaks only the two tables'
language: movement and views in, corrections and a map out. No Pollen type, name or file format
passes that line. The navigator, Mission Control, the Observatory, the recordings and the tests
know the line and not what is behind it. So we can change parts of `maploc`, grow past it, or put
another mapper in its place.

**One set of tests for any mapper.** The homes and bars of section 7 run through that line. A new
mapper plays the same recorded drives, and takes over only when it is better there. A saved home
keeps its views, so another mapper can draw it again. The run says which mapper, and which
version, drew the map.

**What happens with a view:**

1. **Guess.** The movement says where the robot was at the moment the view was taken. The lab lost
   a degree of heading to 0.1 s of error in time.
2. **Match.** The view is placed on what was seen in the last few metres, on cells finer than the
   map's. The answer carries how sure it is in each direction.
3. **Vote.** Every view adds to the place being kept, so that one bad picture counts little. After
   some driving or turning a new place begins, tied to the one before.
4. **Straighten the near.** The last few places are put right together after every match, not only
   at a loop.
5. **Recognise.** Near an old place, the view is compared with that one too. The tie counts only
   if it fits well, no other placing fits nearly as well, and the rest of the net agrees. A large
   jump waits for a second view from another place: the duck once jumped 0.9 m and touched
   something.
6. **Put right.** The whole net is pulled straight, and the map is drawn again from it.
7. **Lost.** When nothing fits, it says so. What the robot then does is the navigator's: it stops
   and looks, and never drives on a guess.

**Time comes from the messages, never from the module's own clock.** The simulator can run in
steps, and the navigator then waits for the answer. Otherwise the result depends on how busy the
machine is.

**The sensor's noise and the wheels' faults are the robot's values.** They come with the views and
the movement, from its profile. Only the method's own settings live in the module, in one place.

**What moves with the map.** When the net is put right, each part moves differently. So everything
remembered is tied to the kept place it was seen from. The navigator gets two additions: the
question "where is this spot now?", and `lost` as a state.

**Rooms** are found in the finished map at its narrow places, the doors. That is a part of
RFC-0068.

## 5. In the simulator, without knowing the map

| | The robot | The person |
| --- | --- | --- |
| Today | is handed the scene's walls | sees them too |
| New: "It does not know this home" | gets nothing: no map, no size, no start | sees the true home faintly, if they switch it on |

The choice stands where a mission chooses its map today. A test proves that nothing of the scene
reaches the robot: ADR-0022's count of connections to the truth stays 0, and a wall moved in the
scene is moved in the robot's map.

**The simulator is too kind.** Holes in the depth on blank walls and noise like the real camera's
are added once there is a recording of the real one. Before that we would invent them.

## 6. What a person sees

**In Mission Control, while it drives:** the robot's own map, growing; where it believes it is,
with a ring as wide as its doubt; "I am lost" in words.

**In the Observatory, live and afterwards:** the same drive with the truth beside it.

| Shown | How |
| --- | --- |
| The true home | faint lines under everything, with a switch |
| The robot's map | grows over it as the time bar moves. A wall where there is none is marked, and so is a missing one |
| Two paths | where it was, and where it believed it was; the gap between them is the error |
| The moment it recognises a place | a mark on the time bar |
| What each view gave | the points of that moment on the map, and what they were matched to |
| In front, in words | "It has seen 86 % of the home. Its walls are 3 cm off. It was once 21 cm wrong, for 8 seconds, before it recognised the hall." |

The numbers above are examples. **The map and the comparison are drawn only where the truth is
known.** For a real home the page shows the robot's map, its doubt and its recognised places, and
says that there is no truth to compare with.

The numbers are worked out by the Observatory from the recording and the scene: the share of the
true walls shown, how far the drawn walls are from true ones, false walls, doors shut or walls
opened by mistake, and the largest and the last error of the place.
The robot's map is laid on the true one at its start only. It is never fitted, since that would
hide its error; a small error of the start's heading turns the whole map, so it is shown beside
it. How far walls are off is never shown without how many are there: one good wall alone would
look perfect.

**Recorded:** the views as the module took them, its answers, the kept places and every "put
right". So a drive can be played again through a newer module, and the two maps compared.

## 7. The plan

| Step | What | Done when | What the operator sees |
| --- | --- | --- | --- |
| **0. The trial** | `maploc`'s core alone, with points from any sensor, keeping places while driving | it builds, its own tests still pass, and it plays a made-up home with 8 by 8, depth and lidar. Then the base is decided | which base, and why |
| **1. The module** | the input, the settings, the process; made-up homes with the wheels' faults from the robot's profile | the bars below | the made-up homes and their maps |
| **2. Is depth enough?** | three simulated homes recorded, one with a hall 0.7 m wide; the same drives with depth only and with the lidar only | for depth alone: every room there, no doorway shut, no false opening | **the answer in one picture: the maps over the true home** |
| **3. The Observatory** | the map over the true home, the two paths, the moments, the numbers. A mockup first | the page's checks; its numbers equal the test's | the page |
| **4. It drives by itself** | four parts, below | below | a mission in an unknown home, live |
| **5. The next day** | saving, finding its place again, things that moved | placed in a known home it finds its place in at least a share of tries fixed beforehand, says "lost" in the rest, and is never sure of a wrong one | "I know this home" |
| **6. For real** | the OAK on the robot in a real room | a bar fixed with the operator, who is there | the first real map |

**Bars of step 1.** Each has its other half, so that doing nothing does not pass:

- The largest error **on the way** is under a bar fixed after a trial, and the map is judged as it
  was at each moment, not only at the end.
- A round of four rooms closes within a set distance, **and** two alike rooms are never mixed up.
- In a long hall it is unsure along it, **and** sure across it.
- A wrong jump is held, **and** a right one is taken within a few views.
- A person walking by does not become a wall, **and** a chair that stays does.

**Step 4 in its parts:**

1. The depth picture as an obstacle source (RFC-0068 section 8).
2. The plug: corrections, `lost` as a state, and "where is this spot now?".
3. Choosing where to go on a map that still grows. The camera robot has nothing for this yet.
4. The choice in Mission Control.

**Part 1, decided on the recordings of 2026-12-31:** the planner reads the growing map, and beside
it a short memory of the last seconds of depth. The map alone is not enough. On four routes
through the apartment, a thin leg was in the map 0.8 to 2.2 s after it was first seen (median of
each route), about 0.4 to 1.1 m of driving at cruise speed, and in 12 of 62 sightings nearer than
1.3 m it was not in the map. Of 28 legs that had been in the map, one was gone when it was last
seen. Nothing under 8 cm reaches the map at all: the view starts there, and the scene has four
things 7 cm high. The short memory therefore also takes what is lower, down to what the depth
camera can tell from the floor; that height is not measured yet. Still to be tested, with the
plug: a wall and the robot's place move in one update when the map is put right, and a chair taken
away leaves the map when it is looked at again.

The tour passes when it ends by itself and every reachable room is on the map. Driving passes with
three maps drawn in each of three homes and ten drives on each: of 90, at most 6 fewer arrive than
on the true map, by the truth and not by the robot's belief, with no more touches. This changes
how the robot drives, so it is compared before and after.

### Depth against lidar on real drives of the simulated robot (2026-12-31)

Ten saved drives of the camera robot in four made homes (14 to 59 m, 4 to 10 minutes, its gyro's
faults on) were seen again: its own odometry from the recording, its true pose from the
simulator's log, and what each sensor would have measured there, rendered. Both sensors so had the
same drives. The rendered depth has an error of 1 % of the distance, the lidar 15 mm; neither is
measured on the devices.

| Largest error of the place on a drive, m | Least of ten | Most of ten | Drives on which it was lost |
| --- | --- | --- | --- |
| Wheels and gyro alone | 0.40 | 4.49 | |
| Lidar | 0.05 | 0.17 | 0 |
| Depth camera | 0.20 | 3.31 | 3 |
| Depth camera, right turns corrected, 20 % too little | 0.09 | 0.40 | 0 |
| Depth camera, right turns corrected, 20 % too much | 0.09 | 0.59 | 0 |

**Why depth fails:** its field is 69 degrees wide. The lidar cut to that field fails alike, at 4 m
of reach and at 12 m; cut to a half circle, or to 0.8 to 4 m all round, it does not. **What bends
the drive:** the navigator already takes the gyro's drift out; what is left is that a right turn
reads 2.5 % short, the same on every drive measured, so it can be calibrated. **Tried and left
out:** counting a full turn on the spot as coming back to a known place. It halved depth's error
in the made-up homes and changed nothing clear on these ten drives.

### Both ways in Pollen's home: the depth camera alone, and the lidar (2026-12-31)

**The operator's goal of 2026-12-31: a robot with a depth camera alone does SLAM too.** The lidar
is better; both are options, both are built and both are tested. Four routes through the six rooms
of `scenes/apartment` with the right turns corrected (docs/wip/EV3-DRIFT.md), driven on the known
map and mapped afterwards from the recording, the two sensors rendered:

| Error of the place, m, the four routes | Typical | Largest | Tilt of the whole map |
| --- | --- | --- | --- |
| Lidar, lined up by its start | 0.02 to 0.04 | 0.06 to 0.10 | not measured |
| Depth camera, lined up by its start | 0.27 to 0.31 | 0.44 to 0.57 | 4 to 5 degrees |
| Depth camera, the shape of the map alone | 0.03 to 0.04 | 0.17 to 0.18 | taken out |
| Depth camera, the first leg's drift taken out, lined up by its start | 0.03 to 0.11 | 0.14 to 0.27 | under 0.5 degrees |

Most of the depth camera's error was one tilt of the whole map: the robot set off before it had
learnt its gyro's drift. A tilted map is still a good map for the robot that drew it. So a robot
stands before its first move. The last row is computed (the measured drift of the first 12 s is
taken out), not driven. Without the correction of right turns the shape is off by up to 0.38 to
0.60: the depth camera needs it, the lidar does not. The mapper trusts a depth view less than a
lidar's (sigma 0.05 against 0.015); 0.02 for depth was worse (largest 0.14 to 0.34).

**Tried on the same routes and left out:** a full turn on the spot in each room, and several views
joined into a wide one before they are matched. The turns changed nothing clear; the joined views
made the map worse. **Not covered:** one home, one route, no driving on the map that is being
drawn, and no real depth camera: what an OAK-D Lite measures on blank walls is still unknown.

### Several robots, one unknown home: what limits each

The operator's test of the whole, 2026-12-31. Each robot is put in the simulated apartment,
Pollen's home of six rooms, at the same start and with no map. All get the same goal: map the
whole place and name the things in it. **It is there to learn each robot's limits. It is no
contest:** no winner, no ranking, no score over all.

| Robot | Draws the map with | Names things with |
| --- | --- | --- |
| Camera robot, depth only | its depth camera, `libs/slam` | its colour camera and vision model |
| Camera robot with the lidar | the lidar, `libs/slam` | the same |
| Duck | its 8 by 8 sensor, `mapd` | nothing: no picture of its camera is drawn today |
| Duck with vision (an idea, not approved) | the same | a picture as the real duck's camera gives it, and a vision model |

**In front, for each robot: what stopped it.** Places it did not see, and why: too narrow, no room
to turn, blind near, out of view. Things it could not see or name. Where it lost its place. How it
ended. Each limit is sorted, since that says what to do about it:

| The limit is | Then |
| --- | --- |
| the sensor's or the body's | other hardware |
| the software's | our work |
| the simulator's | say it, and do not blame the robot |

**Beneath, as evidence:** the share of true walls there, how far walls are off, doors shut and
walls opened by mistake; rooms seen; things found, named right and wrong, and how far from their
place; time, metres, touches, largest error of its own place; what the vision model cost.

**Three drives for each robot.** A robot that gets stuck is a result and is kept with its reason.
Only a drive that the simulator spoiled is repeated. The start, the time limit and the list of
things are fixed before the first drive. **First** the wheeled robot follows one given route with
both sensors, which tests the maps alone (step 2). **Then** each robot finds its own way (step 4).

**What to say beside the numbers:**

- Two simulator programs, one physics. The duck walks only in Pollen's and the wheeled robots only
  in ours. Both are MuJoCo and load this home from the same scene file.
- The duck knows its place too well: its simulated odometry is almost the truth, the camera
  robot's is not. A real duck would not have that advantage.
- The duck's exploring has ended early before: of five runs in this home on 2026-11-19, one saw
  five of six rooms and four ended trapped.
- The duck's simulated camera answers from the truth. It is off for these runs.
- The LEGO robots with one distance sensor cannot map and do not take part.

**The duck with vision,** if the operator wants it: the plain duck drives first, so that the
difference is what vision brings. Then two things apart: vision only names what it sees; and the
AI also chooses where to look next. The AI proposes a place, and the navigator drives there or
refuses. It never steers and never overrules a stop.

**Who:** the computer vision session builds all steps (the operator, 2026-12-31); the robotics lab
reviews, and sees each change to shared driving code before it goes to main. The duck's driving
stays as it is until its training goal is tested. Step 6 is the operator's. Steps 0 to 3 move no
robot, except the simulated one for the recordings. The truth is read by the tests and never by
the module.

## 8. What could go wrong

| Risk | What we do |
| --- | --- |
| Depth alone is not good enough | known after step 2, before a robot depends on it. The lidar is on hand |
| A wrong recognition bends the whole map | the four conditions of section 4; a test made to provoke it |
| The OAK measures blank walls badly | a short recording with the camera, standing still, can say it early (the operator's); the full answer is step 6 |
| Too slow for the robot's computer | time is measured from step 0 |
| `maploc`'s core does not take to driving | known after step 0; then Python, on the same method |

## 9. What the experiment showed

About 500 lines, written on 2026-12-31, kept locally and not part of the repository. One made-up
home of four rooms, 8 by 6 m, 111 s of driving, three tries for each sensor.

| Sensor | Error at the end | Largest error on the way | Wheels alone, at the end |
| --- | --- | --- | --- |
| Lidar | 0.05 to 0.06 m | 0.27 to 0.35 m | 0.95 to 1.07 m |
| Depth camera | 0.04 to 0.09 m | 0.45 to 0.64 m | the same |
| 8 by 8 | 0.08 to 0.34 m | 0.75 to 0.99 m | the same |

So depth alone can close the round, and **the way there is not good enough**: half a metre wrong
is a missed door. The likely reasons are in section 3; they were read in the code, not measured.
The walls came out with gaps. The sums took a quarter of the driving time for the depth camera and
about half for the lidar.

The made-up wheels are also worse than the simulated robot's, which ended 32 searches a median of
about 0.2 m off with no correction at all. So this is a reason to go on, and no proof. The
experiment is not built on: the module starts from section 3.

## 10. Not covered

Several floors, stairs and ramps. Outdoors. Several robots drawing one map. A map from a colour
camera alone. A full 3D model. Drawing while carried by hand.

## 11. Open questions

1. How small may the recorded depth pictures be, and how few, before the map gets worse? Whole
   ones are 0.6 MB each.
2. Is the OAK's depth on blank walls good enough? Only the real camera can say.
3. Does the duck change to our module, or keep `mapd`? Its simulated drives cannot say: its wheels
   are almost the truth there, and in 159 of them `mapd`'s corrections helped no more often than
   chance. Later, with the robotics lab.

Sources: [maploc](https://github.com/pollen-robotics/microduck) (read in the local copy at
094d4bb4), [RTAB-Map](https://arxiv.org/abs/2403.06341),
[Cartographer](https://github.com/cartographer-project/cartographer), [SLAM
Toolbox](https://github.com/SteveMacenski/slam_toolbox),
[GTSAM](https://github.com/borglab/gtsam), [small_gicp](https://github.com/koide3/small_gicp).

**From building step 4 (2026-12-31):**

- **Leaving a map on a real robot.** A new map is begun there only when asked for, but a map being
  drawn can be left only by a restart of the referee. An act for it is needed before a real robot
  draws one.
- **The lidar's way in, after the depth camera's first drive.** Nothing serves the simulated
  lidar's scan yet. It goes the way the depth picture goes: the view server in the host service
  reads the truth port, and the mapper gets a socket. Only what a real lidar gives leaves that
  socket: distances by bearing, the time, the mount, the noise and the limits from the profile,
  never the simulator's true pose. A robot without a lidar gets nothing new, and no gate port gets
  a method only a simulator has.
