# The sensor scan: sharp limits, and reactions that change nothing

2026-12-29, the operator's order: scan every robot's sensors for the two kinds of fault behind the
duck's repeated stops and the camera robot's closed office door, plan both, and fix them before the
other work goes on. Everything here was read from saved runs and code; no run was made for the scan.

## What was scanned

- 4,234 saved runs for a reaction repeated in place (within 6 s, 4 cm and 10 degrees).
- 226 camera-robot goals: 60,662 echoes put to the wall rule by the belief and by the truth.
- 342 safety stops of the duck in 161 runs against the true scene.
- The code: every distance or angle limit in `navcore` and the duck's plugins, and every place that
  stores an obstacle.

**Not covered:** real robots; the Track3r and the Spike3r (no saved goals of theirs were read); the
NXT's 593 runs have no safety stop, and their echoes were not replayed; 122 duck runs with stops but
no truth file; the lidar and the depth camera, which only feed the vision answers; runs that were
deleted. The echo replay uses the pose of the tick, not of the frame, so its counts are close, not
exact. "Failed" counts are what happened together, not proof of cause, except where a cause is named.

## Family 1: a sharp limit with no room for error

The camera robot's belief is off by 0.040 m (median), 0.124 m (95 %).

| Id | Where | Evidence | Plan |
| --- | --- | --- | --- |
| 1a | The wall rule stops at the cone's edge (`range1d.map_explains`; all LEGO robots) | false points stored: 2,499 of 5,907; with one cell of margin 1,602 of 4,915 | built; kept 2026-12-29: camera robot 12 of 12 against 11 of 12, no refusal against 2, no second look against 6; NXT and EV3 challenges 36 of 36 on both sides of each, no contact |
| 1b | A safety stop stores its echo without the wall rule (`navigator.py`, the reflex) | 445 of 669 stops had a wall to explain them; 94 of those points false, in 12 runs, none of which reached its goal | built and kept: camera robot (`stop-wall`, 39 runs a side): goals 39 of 39 on both sides; stops that stored a known wall 7 before, 0 after; no repeated stops. It failed its rule on one start (2.7 cm from the bed after, 5.3 cm before), where no run on either side made a safety stop, so the fix never acted; the operator kept it on 2026-12-29 |
| 1c | A cube off the axis is stored on the axis | 1,191 of the 1,602 left after 1a | built otherwise than planned and kept (43ca3d45): the echo is remembered at the confirmed object, at the echo's range, towards the object's nearest point in the cone; with no such object it stays on the axis. Replayed over 242 saved camera robot runs with the places the robot had confirmed itself: 879 of 1,708 false points now stand on something real, 14 of 3,504 true ones no longer do, 107 echoes of something else were moved to a cube. No echo is dropped, so the object needs no blocking of its own. The first plan, to drop the echo, lost 3,137 true points of the cube. Comparison `echo-object` (camera robot, sentences 3, 5 and 15, 15 answers a side): right 15 and 15, nothing touched, no refusal or stall; 40 echoes moved to a cube, all 40 on something real; false points 66 of 235 before, 39 of 152 after, a small gain in the share (28 to 26 %). One round before timed out with no answer (load about 60) and was repeated. The robot was about 3 cm off in the saved runs; on a long drive it was 10 cm off, which this does not test |
| 1d | The search counts floor as seen for the heading asked, not the one the robot stopped at (`seen.search`) | by reading: up to 4.5 degrees off; a cube on floor counted as seen but in no picture: 18 of 678, roughly (the headings were rebuilt, half of them over 6 degrees off), so inconclusive | built (f64475b6): the floor counts along the heading reached, in the search and in a look round left early; test `test_search_floor.py`. Its effect on a whole search is not measured |
| 1e | The duck's stop strip, 0.123 m each side | 30 of 342 stops up to 3 cm outside it; 12 of the 30 in failed runs, against 102 of 305 for real ones | leave: no sign that it costs runs |
| 1g | The ultrasonic's cone is 30 degrees in the profiles, assumed; LEGO's kit gives the EV3's receiver about 90 (`lessons/echo-ranging`), and the usable cone is not published | a wider real cone makes 1a to 1c worse on a real robot | measure it on the bench; the value is the operator's |
| 1f | The Spike3r's infrared declares no cone, so 1a never applies | profile | leave until it is registered; the value is the operator's |
| 1h | An echo of a mapped wall misses the wall rule by a little on a long drive, and one is enough to shut an open way | the paid drive of 2026-12-29: four echoes, 2 cm or less past the rule, the belief 10 cm off | not built. Allowing more at the cone's edge is not safe: even 1 cm more and an obstacle standing in a doorway 0.4 m ahead is taken for the door frame (`test_range_memory.py`). Nor is that slack only for an echo that follows on from one the wall explained (within 5 cm of range, 10 cm of driving, 5 degrees of turn): it keeps the gap open in both recorded searches, but over 186 saved drives it hides 261 echoes of a real cube and 89 of something else, because a cube in the way often comes up at the range of the wall beside it. Both are dropped. The cause is the belief's drift, so the fix is a position corrected on known walls; until then a way shut by mistake costs a detour (2f), not the goal |

**What 1a costs** (the computer vision session's question, counted from the same goals after the
comparison had started, so it is not part of that comparison's rule): of about 3,400 echoes that
truly came from a cube, 123 were explained away as a wall's, against 53 before. 13 of 351 cubes met
in a run were then never stored in it, against none. The safety stop still reads the sensor and
stops for them; the planner does not know they are there. No cube stood nearer a wall than 0.34 m
(centre), so a chair leg against a wall is not covered.

## Family 2: a reaction that changes nothing

| Id | Where | Evidence | Plan |
| --- | --- | --- | --- |
| 2a | LEGO: a stop, the same route, "already facing it" (30 degrees), the same stop | 9 runs with 40 to 83 stops in place, all 9 failed; about 5 stops a second; 11 to 32 degrees were left to turn, and in all 9 the sensor was clear before the robot faced its route | turn all the way to the route. Duck: on main. LEGO (`lego-stop`, camera robot, 57 runs a side): goals reached 50 before, 55 after; runs with repeated stops 7 before, 2 after; stops 548 before, 143 after. It failed its own rule (2 runs still stuck, both against a cube its sensor had never seen) and the operator kept it on 2026-12-29. NXT and EV3 courses (`stop-lego`): 34 and 36 of 36 before, 35 and 36 after, no contact |
| 2b | The second look forgets an echo and does not move | 17 of 28 were refused within 5 s; replayed with 1a and 1b, 26 of 32 second looks would not have been needed; but three NXT runs of 2026-12-29 were refused 0.04 to 0.24 s after one, with 1a in, the belief up to 5 degrees off | built and kept: a doubted echo is believed again only from a new spot (the lethal ring away or half the cone round). NXT (`look-lego`): hard scenes 22 of 24 before, 24 of 24 after; the course 36 of 36 on both sides; no contact. Only 3 second looks came in all, and the plain EV3 and the camera robot were not run |
| 2c | No rule ends a reaction that repeats in place | 2a | built and kept: after three safety stops in one place the old route is dropped for the new one. Camera robot (`third-stop`, 16 hard starts and 19 others a side): hard goals reached 13 before, 14 after; runs jammed against a cube 3 before (60 to 72 stops), none after; the others 19 of 19 on both sides. It passed its rule on thin evidence: it acted in one run, which then ended refused, with no room to turn. Next: back away first. Not covered by it: wheels slipping against a cube outside the cone, with no stop at all (1 run) |
| 2d | The duck's side changes at a position correction | 54 of 163 side changes | built (`2160b0b6`), **not kept**. Comparison `keep-side`, 39 runs a side: side changes at a correction 5 before, 6 after; runs with a contact 0 before, 2 after; the two extreme scenes 12 of 22 and 14 of 24, the others 15 of 15 and 14 of 15; falls 2 before, 0 after. Two of the before runs had a pause over 1 s and were not repeated, as the rule asked: the duck is not tuned further (the gate of 2026-12-29). 15 of the 21 sound runs that failed ended "no room to turn" or "15 s without getting closer" |
| 2e | New obstacles, glances and floor looks repeated in place | failures no more than in the same scenes without: 71 against 75.5 expected, 7 against 8.4, 5 against 6.3 | leave |
| 2f | A new, longer way round is measured against the old way's best: "15 s without getting closer" while the robot gets closer | 23 of 35 such stops of the camera robot in 273 saved runs; both searches for the red cube in the paid drive of 2026-12-29 (8.3 m to 6.5 m left, 7.9 m to 4.7 m) | built and kept for the robots on navcore's own navigator (`detour` on in `CoreNavigator`; the duck keeps it off). Comparison `long-way`, 18 runs a side: with a cube shutting the gap between bed and wardrobe 0 of 12 arrived before, 12 of 12 after; ordinary goals 6 of 6 on both sides; nothing touched. By the truth 7 of the 12 stood more than 15 cm from the goal, up to 0.23 m: the belief's error on the longer drive |

The model to copy is `semantic_map.forget`: it leaves a margin at the picture's edge and counts a
second look only from a new place or heading.

## Order

1. 2a, then 2c if a stop can still repeat with the robot facing its route.
2. 1b, after `door-ab` has judged 1a.
3. 2b.
4. 1d and 1c: built; 1c kept by its comparison.
5. 2d's comparison.

Each has a failing test first, a rule written before its runs, and its own before and after. The runs
that go wrong are read with `run-analysis` before the next step.

## The Workshop and the Observatory

The operator asked for this side too: how these limits are shown, explained and tested. Agreed
with the computer vision session on 2026-12-29 as a split of work (they build the pages and lessons,
this side the recorded data and the simulated target); the operator has not approved it yet:

- **Explain:** `echo-ranging` says the nearest thing in the cone wins, not that the robot then puts
  it straight ahead; the door frame is the figure for it. `tof-zones`: a zone's width at 1 m.
- **Show:** the maker's angle and, for each robot that carries the sensor, the one its profile
  assumes, said to be different quantities (the receiver's sensitivity width; the simulator's
  cone); the cone, the stored point and
  whether a wall explained it, at the Observatory's playhead.
- **Test:** a bench step that moves a target across the beam at two distances or more and records where
  that target is lost: an angle per target, not "the cone". In the simulator it proves the bench only.
