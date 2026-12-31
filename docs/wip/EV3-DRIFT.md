# Why the EV3 loses its place

Written 2026-12-28. The camera robot (`ev3-base-oak`) is 10 to 30 cm off its own belief at the end
of a search across rooms, and one search failed for it
([FIND-CUBES-RUNS](FIND-CUBES-RUNS.md)). Its position is dead reckoning and nothing else
(`dead_reckoning@1`): the wheels' counts along the gyro's heading.

## What it is

**The simulated robot is carried backwards about 14 mm for every radian it turns, and its wheels do
not count it.** A full turn is 9 cm. The heading has no error at all in the simulator, so everything
that is wrong is position, and this one number is most of it.

`scripts/measure_turn_slip.py` over the 24 recorded searches across rooms of 2026-12-27 (8 starts),
each start left out in turn while the number is fitted:

| | No correction | With it, on the start left out |
| --- | --- | --- |
| Error at the end, median | 17.0 cm | 4.6 cm |
| Error at the end, worst | 31.9 cm | 12.1 cm |
| Largest error on the way, median | 19.6 cm | 6.1 cm |

The number is 0.0138 m per radian (0.0134 to 0.0150 over the eight fits). No run is worse with it.
It is the same before the change that slows a turn near its end (0.0138) and after it (0.0143), so
that change does not cure this.

On 49 other recorded runs of the same robot, with 0.0138 fixed and nothing fitted: worst 16.4 to
5.3 cm, median 5.8 to 2.9 cm, 3 of 49 worse.

Taken apart by what the robot was doing: in a turn on the spot at 3 rad/s or more it slips back 7 to
12 mm a radian against its counts, at 2 to 3 rad/s about 6, below 1 rad/s none that shows. Drives
come out 3 to 4 % short of the counts, turns while driving included; with the slip taken off, a
separate distance term adds nothing (it moves the held-out median from 4.6 to 4.4 cm). There is
also a fixed offset of 9 to 10 mm between the chassis' origin and the point it turns about, known
since 2026-12-24; it does not add up over a run and is left alone.

These are replays of recorded runs: a corrected robot would have driven differently. So it was
driven.

## Driven, before against after (2026-12-28)

The eight searches across rooms, two runs a side, interleaved, the value and the rule fixed before
the first run (311a020b against the same with 0.0138 for `ev3-base-oak` in the simulator). The
image-reading stand-in, not a real model. **Better, by the rule:**

| | Off | On |
| --- | --- | --- |
| Error at the end, median of 16 | 21.8 cm | 4.2 cm |
| Error at the end, worst | 69 cm | 23 cm |
| Cube reached | 12 of 16 | 13 of 16 |

- `office-red` is what it wins: both times without it the robot gave the office up after two places,
  both times with it the cube was reached.
- One run is lost: `bedroom-blue`, once of two, "no path on the map" with the robot 2 cm off.
- `bath-red` fails all four times, "15 s without getting closer", and with it on the robot is still
  20 to 23 cm off there. Not looked into.
- One more cube of 16 is no proof that it finds more; the smaller error is the result.

## What is built

`localisation.odometry.turn_slip_m_per_rad` in the profile, which `outpost-connect` takes off the
distance for each radian turned, only while a wheel turns, and only on a robot with a gyro. **The
camera robot's simulator profile names it, 0.0138 (the operator's go of 2026-12-28); no other does.**

## What it needs before another profile names it

1. **The value, for each body.** 0.0138 is `ev3-base-oak`'s, with its kit's weight. The plain EV3
   has no recorded searches; its number may differ. `test_kit_variants` holds the two profiles
   equal but for a short list, which now holds this value for the kit, in the simulator (the
   operator's go of 2026-12-28). Its kind is `chosen`: it has no calibration record.
2. **The EV3's own suite with it on**, not run yet (AGENTS.md rule 5). The searches are above, two
   runs a side.
3. **Never into `real` from here.** The slip is the simulated floor's and wheels'. A real EV3 has its
   own, measured on its own floor: turn it ten times on the spot and measure how far it moved.

## And after it

What is left (4 to 5 cm, up to 12) grows with the run, and on a real robot the gyro drifts too. The
lasting answer is to correct the position against the known walls. The kit has a lidar in its
profile and in the simulator, which the navigator does not read and the gate does not serve. That is
a design of its own, not written.

## Right turns put right (2026-12-31)

The simulated gyro reads a right turn 2.5 % short (`cw_under`).
`localisation.odometry.gyro_cw_short` (0.02, the simulator's variant of the camera robot only, the
operator's go of 2026-12-31) puts it back in the connector. Four routes a side,
`apps/mission-control/tests/sim_route.py`: eight goals through the six rooms of
`scenes/apartment`, map known, 8 s of standing before each goal, the same code on both sides, the
rule written first.

| | Without | With |
| --- | --- | --- |
| Goals reached | 32 of 32 | 32 of 32 |
| Contacts | 0 | 0 |
| Heading of wheels and gyro alone, off at the end, degrees | 26 to 33 | 2 to 4 |
| Belief on the known map, 95th percentile (median of four), degrees and cm | 4.2, 8.3 | 3.7, 7.6 |

**What it does not show:** the fault is one we set, so this says that the correction works, not
that 0.02 is a real gyro's. The real robot's is not measured. **Found on the way:** on a trial
without the stands the heading ended 68 degrees off with the correction on, 75 of it the drift in
time: the robot learns its drift only while it stands. On a known map that did no harm (8 of 8
goals); a robot that draws its own map has to stop now and then. The rule was changed for this
after the trial and before the first counted route: it judges the share of right turns missed,
fitted beside the drift (median 4.2 % without, 1.9 % with; the fit takes some of the drift for
turns, so the difference counts and not the numbers).

**Since the evening of 2026-12-31 the value is 0.025** (the operator's yes): the robot measured it
itself, by a wall it saw with its own camera, five runs of five (`TURN-CALIBRATION.md`). The table
above is with 0.02.
