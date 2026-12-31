# The navigation plan: what standard robots have and ours lack

Status: **plan, 2026-12-29.** The operator approved the steps on that day, for the
simulator only, with the settings they need in the robots' profiles. The table says what is built. It
comes from two reviews of that day (how the robots know where they are; which standard parts are
missing), checked against the code.

What the operator asked for: a robot that finds its way in a flat it knows, with the sensors it has.
Not every robot has a lidar; most have a camera and some depth sensor. So every step takes
"distances over a field of view" from whatever gives them, and a lidar is an extra.

## The steps, in order

| Step | What changes | What it is for | How it is proved | State |
| --- | --- | --- | --- | --- |
| 1 | The position is corrected against the known map from the depth camera (`map_fix@1`) | the robot lost track: up to 24 cm off, an echo then shut a doorway | 18 drives a side, then 3 three-box searches a side | built and kept: passed 13 of 18 before, 18 of 18 after; error at the end 7.4 cm before, 2.6 after; worst on the way 24 cm before, 11 after. The first six searches showed that each correction also moved what the robot remembered (fixed, `test_memory_on_a_map.py`); six new ones are running |
| 2 | The same for the duck, from the depth sensor and camera it has | the duck has no lidar; what we build must work with cameras | first on its recorded runs, then before and after in its simulator | **dropped (the operator, 2026-12-31):** its position has no error to put right (below) |
| 3 | A speed that rises gently, and a stop that begins in time | wheels spin at every start; the robot rolls past its goal | shortfall on straight drives; distance past the goal | built and kept, on for the camera robot in the simulator (1.0 m/s² both ways, a goal reached at 0.08 m). First comparison not kept: 16 of 18 passed against 18, it stopped at the 0.15 m it called reached. Second, nearer to the goal: 18 of 18 against 17, roll 1 cm against 8, no full-power starts against 7 a drive, distance from the goal the same (0.079 m, 0.081) |
| 4 | A simulated gyro that drifts like a real one; then the turn-slip constant goes | today's gyro is perfect, so the tests are too kind | steps 1 and 2 hold with it | the gyro's drift is built (`sensors.gyro.noise`) and on for the camera robot in the simulator: 0.5 deg/s and clockwise turns 2.5 % short, the worst one experimenter measured on a real EV3 gyro by hand (`ROBOT-DEFAULTS.md` C6); this robot's own gyro is not measured. Step 1 holds with it: 17 of 18 passed against 1 of 18 by the odometry alone, position error 13 cm at worst against 55. The turn-slip constant stays: without it 4 of 6 replayed searches were more than 15 cm off, with it 2 of 6 (short drives 18 of 18 either way). Standing still, the drift turned the believed heading (3 degrees in 6 s in a search of 2026-12-30, and its box was placed 0.23 m off): `localisation.odometry.gyro_rest_deg_s` keeps the heading while the wheels stand, learns the drift there and takes it off in the drive; built, and on for the camera robot in the simulator (`gyro_rest_deg_s` 1.5; the operator's go of 2026-12-30). Compared in 16 searches a side: 13 found their box against 10, the heading 0.5 degrees off when the box was confirmed against 5.4. The duck's odometry: not built |
| 5 | Backing out when wedged, then turning and trying again (wheeled robots) | "no room to turn" ends the goal at once | the two kitchen drives, and the saved starts that ended so | built, and on for the camera robot in the simulator (`locomotion.back`: at most 0.4 m at 0.1 m/s; the operator's go of 2026-12-30). The keys are `retrace_m` and `retrace_mps`. Compared at the place where the searches wedge, 12 a side: 11 found their box against 6; wedged 5 times it backed out 4 times, 0.14 m each, and all 4 went on to the box. After that comparison the driven ground was moved from the map's frame to the wheels': in the one failure a correction of the robot's place had left it ahead of the robot |
| 6 | The depth camera sees obstacles too, and clears those that are gone | one narrow distance sensor sees everything today; an echo stays for good | saved drives: doorways shut by something not there | the small version is built and driven twice in the three-box test, no harm seen: in a search by camera a thing is in the way of the route from its first sighting, and out of it when pictures from two places show where it stood without it (the depth view starts 0.08 m above the floor, too high to show a 0.1 m box gone). All 19 times the robot had no room to turn in the searches of 2026-12-30 it was beside a box it had seen before, mostly 20 s earlier; the 39 things seen and not confirmed in the last 24 were all real. A real model will misread more |
| 7 | More distance kept while the position is unsure, less when it is sure | margins are fixed however lost the robot is | touches and goals reached on the long drives | dropped (the operator, 2026-12-30): the position is good enough that it would only add a number to tune |
| 8 | One safety stop for every movement, with a slow zone before it | the stops sit in several places; turning and backing have their own | no more touches, no more stops than before | not built |
| 9 | One ordered list of what to try when stuck, with a count for each | the attempts are spread through one long loop | same drives, same or better; each attempt told in the run | not built |
| 10 | The same from a lidar, for a robot that has one | the camera sees one side only | the same drives, camera alone against camera and lidar | not built, last by the operator's order |

## The order from 2026-12-30

The operator's, after an advisor read the code and the recordings:

1. The three-box test with the free stand-in for the AI, watched in Mission Control. Done: passed
   3 of 3 on main (0aa9c1f9), the first passes it has had, one touch of the yellow box; then 2 of
   2 with points 2 and 3 below (7835dac4), no touch. Before it, the eight searches three times
   with steps 4 and 5 on: 21 of 24. The 3 that failed stood beside the right box, had no room to
   turn to it and looked past it. The robot now backs out there too, then faces the box; no
   arrival in the two drives needed it, so it is tested without the simulator only.
2. Step 6, the small version. Built, driven twice, no harm seen; two drives cannot show that it
   helps. Every "no room to turn" of the searches of 2026-12-30 was beside a box the robot had
   seen and not confirmed; backing out frees it, step 6 keeps it from going there.
3. The odometry's time stamp. Built and driven: the EV3's gate says how old its reading is and the
   state is stamped with when the wheels were read. Over about 0.1 s the heading's change is now
   0.17 degrees from the truth's (two drives), 1.00 before (three), and no other delay fits
   better. It was 0.03 s late, not the 0.08 s written here before: that number took a steady 0.02
   m, there at a stand too and not explained, for a part of the delay. So the certainty keeps its
   allowance (`UNRECKONED_SD`).
4. One three-box run with the real AI, with the operator's go for the cost. Done, 2026-12-30:
   passed, by Computer vision's rule written before it (on 95a94c8d, 0.30 USD, 597 s). Yellow, blue
   and red were reached, green, which is not there, was not found, and nothing was touched. The
   yellow box was again kept as two.
5. Changed later that day (the operator): with the paid run passed, this work is closed and it goes
   back to milestone A ([the plan](LEARNING-ARC-PLAN.md)). Step 8 is built during milestone C and
   is there before the real duck; step 9 only if robots still get stuck after milestone A; step 10
   has no date. The whole order: [open items](OPEN-ITEMS.md), "The order of the work".

Left from the five drives, for step 9: a look round with no room to turn does not back out (3
times, late in one drive). The 15 s lost beside the sofa in every drive, and at the red box in
four of five, had one cause: a place to stand nearer something than the safety stop lets the robot
come. It stopped 24 to 47 times in one place until the time without progress ran out. Such a leg
now ends at the sixth stop (built, not yet driven): in 91 searches and the duck's 160 last drives
no robot got on after a fourth. Someone who stands in a robot's only way ends its leg after about
3 s now, not 15. For the camera's side: a first sighting from 3 m lands up to 0.26 m off, so one
box is listed twice and doubted on arrival; three answers to one picture count as three.

**The steady 3 cm behind, its cause found (2026-12-30), not fixed.** In five drives the corrected
position lay 3.2 cm behind the robot whichever way it faced (1836 views). The map the views are
matched against marks a whole 5 cm cell as wall as soon as a wall touches it (`scenemap.to_grid`):
right for planning, but its walls are too thick, so the robot places itself too far back.
Calculated with perfect distances from 86 true positions in the flat: 3.0 cm behind on the 5 cm
map, 0.1 cm ahead on a 2 cm map; the typical miss 4.5 and 1.4 cm. The fix: match the views against
a finer map of the same scene and leave the planner's as it is. Not built, and not driven. It is
most of why a first sighting from 3 m lands to one side.

No more long rounds of single searches: 16 a side cannot tell 13 from 10.

## Why this order

- **Cameras before the lidar** (the operator, 2026-12-29): the duck has no lidar, and it must work well
  with the camera and the depth sensor it has.
- **Position first.** Steps 5 to 7 all act on where the robot believes it is and where it believes
  the obstacles are. Built on a wrong position they move the fault.
- **Backing out before the rest of the new behaviour.** It is small and it ended both kitchen drives.
- **Clearing only from a sensor that can clear.** The single wide echo sensor cannot say that a place
  is empty: a slanted wall gives no echo either. The depth camera and a lidar can.
- **Step 6 takes in what a search sees.** Until its small version, no object the robot had
  recognised in a search by camera was in the way the route is planned; the echo sensor's memory
  and the stand-off kept it off them, or nothing did. The small version puts an outline of the
  thing's size there; the full one puts in the depth camera's points, which measure where it
  stands. In both, the target itself must stay reachable, and a false sighting must not shut a
  way.
- **What the echo sensor adds near by,** where the depth camera is blind (nearer than 0.8 m). It
  sits 0.05 m above the floor, nine flat rays over 30 degrees in the simulator. Calculated for a
  thing in the robot's way at 0.3 to 0.8 m: a cube, a mug, a tennis ball, a bottle and a teddy
  bear are always heard, a book standing edge on in about 6 to 9 of 10 places, a book lying flat
  never. A soft toy may swallow a real sensor's sound; the simulator does not show that.
- **Step 8 before 9.** Whatever is tried when stuck then passes the same stop.

## The duck, checked first (2026-12-29)

- The duck builds its own map with its 8x8 depth sensor (`mapd@1`); step 1 corrects against a map
  that is given. So step 2 is not a copy of step 1.
- In 29 of the 30 runs of the final round finished by 21:56, its position was within 7 cm of the
  truth at worst, 4 cm in the middle run. In the other, `ch26-s4`, the two agreed within about 4 cm
  until its control program stopped for 5.7 s and it fell.
- Its simulated odometry is nearly the truth, so today there is nothing for a correction to correct.
  A real duck's will drift. So the duck's odometry gets a realistic drift first (step 4), and step 2
  is judged with it.
- No camera picture is used by its navigator today; step 6 is where its sensors gain most.

**Checked again on 2026-12-30, before building step 2:**

- In 159 drives (the last final round and ten recorded ones) the corrected position and the plain
  odometry are equally good: at worst 3.8 cm off in the middle drive for both. The map service's
  corrections helped in 155 of 353 cases, which is no better than chance.
- A real duck was measured by its maker (`mapping-design.md` in Pollen's checkout): in a scanned room
  with a camera as judge, its odometry alone stayed within about 5 cm over four minutes; between two
  stops a few centimetres and about 1 degree. One duck, one session.
- So step 2 has no error to put right, in the simulator or in what is known of the real robot. The
  operator dropped it on 2026-12-31.
- Of the ten recorded drives two did not arrive, both for a rule that was wrong (branch
  `stuck-after-a-look`, not driven before and after): ch27-s4 "stuck" while it had stood for a look;
  ch26-s3 "no room to turn" in the middle of a turn. The careful turn is allowed once per spot, and
  its clock stood still while the room was just over the usual 0.17 m, so one turn counted as two.
  Seven drives of the last two final rounds and these ten ended "no room to turn": three by this
  rule (ch26-s2, ch30-s502, ch26-s3), one that fits but is not shown by its record (ch25-s2), one
  after a reflex stop (ch26-s2, not explained), two with truly under 0.15 m by the robot's own map
  (ch30-s503; ch29-s505, by a point that is not there).

**The duck's three common endings, read on 2026-12-31 from about 400 saved drives:**

| It says | Drives | What was found | State |
| --- | --- | --- | --- |
| 15 s without getting closer | 22 | in 14 it was going down a longer way, taken because the short one closed, and was measured against the short one | `detour` was tested in these rooms and is not kept: 6 such endings became 4, arrivals went from 64 to 59 of 76, "no room to turn" from 6 to 12 |
| no room to turn | 7 in the two last final rounds and ten recorded drives | one turn counted as two (3, perhaps 4); an obstacle that is not there (1); really too little room by its own map (1); not explained (1) | two fixed, see below |
| stuck | 4 | 3 had stood for a look; 1 was really held by a pillar | fixed |

The obstacle that is not there: after a look down the nearest return was the floor in front of the
duck, and the stop put a point there. Twice in 425 drives, both ended for it. Fixed; the fix was not
part of the comparison below.

**The comparison of the turn and the stuck rule (2026-12-31), 64 drives a side in the rooms where
these endings happen, the rule written before:** kept. "No room to turn" and "stuck" together 6
before and 2 after (at most half was asked, and 6 was the fewest that could be judged); arrivals 52
and 52; touches 0 and 2, neither drive with a careful turn in it. **So the endings are fewer and the
arrivals are not more:** "15 s without getting closer" ended 6 drives before and 8 after.

Of the two endings left, one had too little room by its own map. In the other the duck stopped in
the middle of a careful turn and stood for three seconds; the same turn, going on, counted as a
second one at that place. Not fixed: the next thing to look at for this ending.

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
