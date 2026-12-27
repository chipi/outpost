# Finding a cube: what four sets of runs showed

**Date:** 2026-12-27. **Robot and world:** ev3-base-oak in MuJoCo, `apartment-objects`, four cubes.
Each set had its rule written before its first run. "Stand-in" is a free program that names a cube
from the picture's colours; it tests our code, not a vision model.

**Pass** means the goal ended `reached` and, by the simulator's truth, the nearest cube was the one
asked for. "Error" is how far the robot believed itself to be from where it was, at the end.

| Set | Commit | Model | Passed | Vision calls per goal |
| --- | --- | --- | --- | --- |
| Cube in line of sight, 24 goals, 0.9 to 3.0 m away, random heading | 81728157 | stand-in | 24 of 24 | 7 to 16 |
| The same, 2 goals per cube | 81728157 | paid, `robot-er2` | 6 of 8 | 8 to 19 |
| Cube in another room, 8 goals (`search`) | 7e0d008e | stand-in | 6 of 8 | 19 to 46 |
| The same 8 goals, today's turning against slowing down towards the heading | 69bba05f, a815d91b | stand-in | 5, 7 of 8 | median 27.5, 26.5 |

## What each set says

**In line of sight, our part works.** The object was placed 0.00 to 0.10 m from the truth, and the
robot stopped 0.29 to 0.48 m from its centre, facing it within 8 degrees. In one run the stand-in
gave 3 false detections, and the robot still reached the right cube.

**The paid model never named a wrong cube.** All 60 of its detections were within 0.25 m of a real
cube of that kind. Both misses ended `not_found` after a look all round: for the blue one, 1.5 m
away, the model named nothing in 10 pictures; for the yellow one, 1.9 m away, 2 detections of any
cube in 10. The check counts 4 and 5 cubes in view and not named in those two runs. Which cubes
they were was not worked out. Eight goals are a first look, not a rate.

**Across rooms, two things stop it:** the 50-call cap (a search that starts in the bedroom spends
it before it reaches the cube), and position drift, which makes a doorway look narrower than it is.
Pictures taken while driving are 46 % of the calls (107 of 231).

**Slowing down in turns helps in this sample:** the median error at the end fell from 0.20 to
0.14 m, lower in 6 of 8 pairs, and two more cubes were reached. Eight pairs show a large effect
only. The change is not on main: the NXT shares the rule and must be no worse first.

## Not covered

A real robot. The paid model on a search across rooms. A cube that is nowhere (the task bench has
it, [TASK-SENTENCES](TASK-SENTENCES.md)). Objects other than the four cubes. Contacts were not
judged in these runs. The runs record no real-time factor for this robot, and the machine was
loaded (20 to 31) through the first set.
