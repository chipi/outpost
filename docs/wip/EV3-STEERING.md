# Why the camera robot swings, and gentler steering

Written 2026-12-28. In a corridor the camera robot (`ev3-base-oak`, simulated) can swing about 70
degrees to each side at its full turn rate instead of driving straight. Each swing also slides it
backwards uncounted ([EV3-DRIFT](EV3-DRIFT.md)). In one run it was 0.65 m from where it believed
after 39 s ([TASK-SENTENCES](TASK-SENTENCES.md), sentence 2).

## What it is

- The robot follows a turn command late. A first-order lag fitted to the recorded runs is 0.12 to
  0.25 s, longest in the runs that swing most. The age of its heading is the same in every run, 40
  to 80 ms, so the machine's load is not the cause.
- Near an obstacle it heads for a point only 0.15 m ahead (`lookahead_near_m`, assumed), so a small
  offset is a large heading error. Over 60 degrees it turns on the spot at the full rate, passes the
  heading, and turns back.
- A model of the follower with that lag does the same: 10 to 22 rad turned in 10 s of a straight
  line at 0.15 to 0.20 m ahead, almost none at 0.30 m.

## Compared, before and after

The eight searches across rooms, two runs a side, interleaved, in MuJoCo with the image-reading
stand-in. The values and the rule were fixed before the first run; the drift correction was off on
both sides. "After" is the one-line change that slows a turn on the spot towards its heading
(`navcore/plugins/diffdrive.py`), `yaw_gain` 1.5 instead of 3.0 and `lookahead_near_m` 0.20 instead
of 0.15, for this robot in the simulator. **Better, by the rule:**

| | Before | After |
| --- | --- | --- |
| Cube reached | 10 of 16 | 14 of 16 |
| Turned per metre, median | 5.1 rad | 3.4 rad |
| Error at the end, median | 22.0 cm | 13.3 cm |

- It is slower: `bedroom-yellow` 99 and 105 s against 84 s, `office-yellow` 117 and 105 s against 84.
- Two runs failed after the change: `bath-yellow`, "no room to turn (0.07 m to an obstacle)", and
  `kitchen-green`, "no path on the map". Neither goal failed both times.
- The same "before" reached 12 of 16 an hour earlier (`EV3-DRIFT.md`), so one or two cubes are
  chance.
- Which of the three changes does it was not taken apart. Contacts were not checked.

## The NXT, with the one-line change alone

Challenges 1 to 5 and 14 to 18, seeds 1 to 5, three times a side, interleaved: 150 runs a side in
MuJoCo (2742b734 against cb183b6c). The rule was fixed before the first run. **No worse:**

| | Before | After |
| --- | --- | --- |
| Passed | 147 of 150 | 146 of 150 |
| Runs with a contact | 0 | 0 |
| Distance to the goal at the end, median | 12.1 cm | 11.9 cm |

- All seven failures, on both sides, are "no path on the map".
- One condition of the rule was dropped after nine runs of "before" (thrown away) and before any of
  "after": the LEGO simulator reports no clock, so its real-time factor could not be checked. A
  simulator that ran slow would not have been seen.
- The plain EV3 and the Track3r were not run with it; the camera robot was, above, with the values.

## Not done

- **The one-line change is on main (2026-12-28)**, for every LEGO robot, after the NXT's own test,
  below. The two values are not: they are the camera robot's in the simulator only, and
  `test_kit_variants` holds its profile equal to the plain EV3's, so they need the operator's go, or
  the plain EV3's own test.
- A real EV3's lag is not measured. Nothing here goes into `real`.
