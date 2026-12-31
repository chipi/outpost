# RFC-0069: Our own map and place: SLAM from a depth camera, a small depth sensor or a lidar

**Status:** Proposed, 2026-12-31, second version: the whole design and its plan, for the
operator's review. The operator asked for a module of our own, on settled principles, that works
without a lidar, runs in the simulator without knowing the map, and can be watched and compared in
the Observatory. The robotics lab reviewed the first version the same day; its findings are in
this text. Only an experiment exists (section 9).
**Belongs to:** [RFC-0068](RFC-0068-the-robot-knows-the-home.md), whose first day needs a map.
**Builds on:** [RFC-0040](RFC-0040-locations-and-prior-maps.md) (a site holds its maps),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (localisation as a plugin),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the robot never sees the truth).
**Changes, if accepted:** RFC-0039's "SLAM Toolbox first" becomes "our module first".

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

| Known work | Licence | What it is | Use here |
| --- | --- | --- | --- |
| **`maploc`**, in Pollen's `microduck` | Apache 2.0 | the library inside the duck's `mapd`: matching, a net of places, loop closure, being lost, going on from a saved map. Rust, about 5,000 lines with its tests | **our base for the method, and the one to beat.** Translated parts name their source |
| Cartographer, SLAM Toolbox, RTAB-Map | Apache 2.0, LGPL 2.1, BSD | complete systems. The first is no longer maintained, the second needs ROS, the third has no Python package that we found | principles; RTAB-Map perhaps to compare with |
| GTSAM | BSD | solves large nets, has a Python package | only if our own small solver is too slow |
| small_gicp, KISS-SLAM | MIT | made for dense 3D clouds | none: our views have 8 to 360 points |

**Why not `maploc` as it is:** it maps only at stops, because 64 distances say too little in
passing. A depth camera can map while driving. It also reads the duck's own messages and joints,
and the lab builds no Rust today. **Why not from scratch:** its order of work is right, and its
authors have already met the failures.

**The way out:** if our module is not at least as good as `maploc` on the duck's own drives, we
stop and take `maploc` itself, with an input of our own. That is known after step 2.

No new software is needed for this plan. `numpy` is used in the repository already.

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

**What happens with a view:**

1. **Guess.** The movement says where the robot was at the moment the view was taken. The lab lost
   a degree of heading to 0.1 s of error in time.
2. **Match.** The view is placed on what was seen in the last few metres, on cells finer than the
   map's. The answer carries how sure it is in each direction.
3. **Keep.** After some driving or turning the view is kept as a place in the net, tied to the one
   before.
4. **Recognise.** Near an old place, the view is compared with that one too. The tie counts only
   if it fits well, no other placing fits nearly as well, and the rest of the net agrees. A large
   jump waits for a second view from another place: the duck once jumped 0.9 m and touched
   something.
5. **Put right.** The net is pulled straight, and the map is drawn again from it.
6. **Lost.** When nothing fits, it says so. The robot stops and turns to look, and never drives on
   a guess.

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
reaches the robot: ADR-0022's count of connections to the truth stays 0, and the same drive in a
scene with another name gives the same map.

**The simulator is too kind,** so a second setting makes it worse: holes in the depth on blank
walls, noise that grows with distance, slipping wheels. It is set from the real camera once there
is a recording of it.

## 6. What a person sees

**In Mission Control, while it drives:** the robot's own map, growing; where it believes it is,
with a ring as wide as its doubt; "I am lost" in words.

**In the Observatory, live and afterwards:** the same drive with the truth beside it.

| Shown | How |
| --- | --- |
| The true home | faint lines under everything, with a switch |
| The robot's map | grows over it as the time bar moves. A wall where there is none is marked, and so is a missing one |
| Two paths | where it was, and where it believed it was; the gap between them is the error |
| The moment it recognises a place | a mark on the time bar. Before and after can be flicked between |
| What each view gave | the points of that moment on the map, and what they were matched to |
| In front, in words | "It has seen 86 % of the home. Its walls are 3 cm off. It was once 21 cm wrong, for 8 seconds, before it recognised the hall." |
| Two drives side by side | depth camera and lidar on the same route, or before and after a change |

The numbers above are examples. **The map and the comparison are drawn only where the truth is
known.** For a real home the page shows the robot's map, its doubt and its recognised places, and
says that there is no truth to compare with.

The numbers are worked out by the Observatory from the recording and the scene: the share of the
true walls shown, how far the drawn walls are from true ones, false walls, doors shut or walls
opened by mistake, and the largest and the last error of the place. The robot's map is laid on the
true one at its start only. It is never fitted, since that would hide its error.

**Recorded:** the views as the module took them, its answers, the kept places and every "put
right". So a drive can be played again through a newer module, and the two maps compared.

## 7. The plan

| Step | What | Done when | What the operator sees |
| --- | --- | --- | --- |
| **1. The core** | matching, the net, recognising, drawing; made-up rooms with the wheels' real faults | made-up homes pass: a round of four rooms closes, two alike rooms are never mixed up, a long hall says "not sure along it", a person walking by is no wall, a wrong jump is held | a page with the made-up homes and their maps |
| **2. Is depth enough?** | recordings of three simulated homes, one with a hall 0.7 m wide; the same drives with depth only, 8 by 8 only, lidar only; the duck's old drives beside `mapd` | for depth alone: every room there, no doorway shut, no false opening. The 8 by 8 at least as good as `mapd` | **the answer in one picture: three maps over the true home** |
| **3. The Observatory** | the map over the true home, the two paths, the moments, the numbers. A mockup first | the page's checks; its numbers equal the test's | the page |
| **4. It drives by itself** | the plug for the navigator, turning round to look, "it does not know this home" in Mission Control | ten drives a home on its own map: at most 2 of 30 fewer arrive than on the true map, with no more touches | a mission in an unknown home, live |
| **5. The next day** | saving, finding its place again, things that moved | placed anywhere in a known home it finds its place or says "lost", and is never sure of a wrong one | "I know this home" |
| **6. For real** | the OAK on the robot in a real room | a bar fixed with the operator, who is there | the first real map |

Steps 1 to 3 move no robot, real or simulated, except to make the recordings. Bars that need a
trial are fixed before the counted run. The truth is read by the tests and never by the module.

**Who:** the computer vision session builds steps 1, 2, 3 and 5. The robotics lab builds step 4,
after its training goal, and the choice in Mission Control is built together. Step 6 is the
operator's.

## 8. What could go wrong

| Risk | What we do |
| --- | --- |
| Depth alone is not good enough | known after step 2, before a robot depends on it. The lidar is on hand |
| A wrong recognition bends the whole map | the four conditions of section 4; a test made to provoke it |
| The OAK measures blank walls badly | the worse simulator setting; the real answer is step 6 |
| Too slow for the robot's computer | time is measured from step 1. The module can run on another machine, as `mapd` does for the simulated duck |
| Ours is worse than `maploc` | section 3's way out |

## 9. What the experiment showed

About 500 lines, written on 2026-12-31, kept locally and not part of the repository. One made-up
home of four rooms, 8 by 6 m, 111 s of driving, three tries for each sensor.

| Sensor | Error at the end | Largest error on the way | Wheels alone, at the end |
| --- | --- | --- | --- |
| Lidar | 0.05 to 0.06 m | 0.27 to 0.35 m | 0.95 to 1.07 m |
| Depth camera | 0.04 to 0.09 m | 0.45 to 0.64 m | the same |
| 8 by 8 | 0.08 to 0.34 m | 0.75 to 0.99 m | the same |

So depth alone can close the round, and **the way there is not good enough yet**: half a metre
wrong is a missed door. The walls came out with gaps. The sums took a quarter of the driving time
for the depth camera and about half for the lidar. The robot was made up, and so was its noise:
this is a reason to go on, and no proof.

## 10. Not covered

Several floors, stairs and ramps. Outdoors. Several robots drawing one map. A map from a colour
camera alone. A full 3D model. Drawing while carried by hand.

## 11. Open questions

1. How small may the recorded depth pictures be, and how few, before the map gets worse? Whole
   ones are 0.6 MB each.
2. Is the OAK's depth on blank walls good enough? Only the real camera can say.
3. Does the duck change to our module if it is better, or keep `mapd`? Later, with the robotics
   lab.

Sources: [maploc](https://github.com/pollen-robotics/microduck) (read in the local copy at
094d4bb4), [RTAB-Map](https://arxiv.org/abs/2403.06341),
[Cartographer](https://github.com/cartographer-project/cartographer), [SLAM
Toolbox](https://github.com/SteveMacenski/slam_toolbox),
[GTSAM](https://github.com/borglab/gtsam), [small_gicp](https://github.com/koide3/small_gicp).
