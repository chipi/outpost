# A turning calibration for the camera robot (design, 2026-12-31)

**Status:** design, read by the Robotics lab on 2026-12-31 with its corrections in. Built and
proven in the simulator the same day (below); no real robot has run it.
The operator's go of 2026-12-31 covers building it in Mission Control and running it in the
simulator.

It is the `rotation_drift` motion that RFC-0034 lists and nobody built, for a robot with a gyro
and a depth camera.

## Why

`ev3-base-oak` still counts right turns about 0.5 in 100 short. With right turns made exact in the
recorded odometry, the largest error of depth-only mapping on five recorded routes fell from
0.20, 0.39, 0.24, 0.23 and 0.58 m to 0.13, 0.16, 0.07, 0.07 and 0.20 m. That replay used the
simulator's number, so it is a diagnosis and not a setting.

## The motion

The robot stands 1 to 2 m from a flat wall at least 2 m wide, with room to turn. The operator
places it.

1. Stand still, long enough for the connector to learn the gyro's drift, and fit a line to the
   wall in several depth views.
2. Turn right once on the spot, by its own odometry. Stand, and fit the wall again.
3. Work out a first correction. Turn right three times, correct again, then ten times.
4. The same to the left: one turn, three, ten.

It turns at the speed the robot drives its turns with, and the result names that speed: a gyro can
be short by another share at another speed.

The steps grow because walls repeat every 90 degrees: an error of 2.5 in 100 is 9 degrees after
one turn and 90 after ten, where the robot would take the next wall for the first. By the table
below, one turn leaves at most about 9 degrees of doubt over three turns, and three leave about 10
over ten: each more than four standard deviations from the 45 where the wrong wall begins. A step
is refused when its doubt could reach 45 degrees.

It fails, and says why, when: no straight wall is seen, the wall's distance changed by more than a
set limit, the wheels stop turning, or the two fits of one stand disagree.

## The value

- For each direction: turned by the wall, divided by turned by the odometry. The connector takes
  the drift off already (`GyroRest`), so it is not taken off again. The result says how long the
  turns took, since what is left of the drift acts over that time.
- Right turns give a new `localisation.odometry.gyro_cw_short`, worked out from the running value
  and this ratio.
- Left turns have no setting. Their ratio is shown. Outside a limit, the page says that a setting
  is missing, and nothing is kept for it.

## How exact it can be

Calculated, not driven: 60 rays over 69 degrees, ten views a stand, the wall 1 to 2 m away, noise
independent from ray to ray, and a bend of the whole picture drawn anew at each stand.

| Noise of a ray | Bend | One turn | Ten turns |
| --- | --- | --- | --- |
| 2 cm | none | 0.02 to 0.04 % | under 0.01 % |
| 5 cm | none | 0.05 to 0.09 % | under 0.01 % |
| 5 cm | 2 cm | 0.5 to 0.8 % | 0.05 to 0.08 % |

The numbers are one standard deviation. The simulated picture has no noise, so a simulator run
will look better than this. A real OAK camera on a blank wall is not measured.

## Who does what

- **The navigator** drives the motion and fits the wall from its own depth views. Its `measured`
  holds the turns by the odometry and by the wall, the seconds they took and the fits' spread. It
  never reads the truth. The procedure lives in `navcore`, offered only by a robot whose profile
  has a gyro correction and a depth camera.
- **The referee** has the simulator's truth. For this procedure it gives the turn between the
  marks as `check`, never as `reference`: Mission Control shows it beside the result and works no
  value out from it.
- **Mission Control** holds the procedure's guide, the rule from ratio to setting and its bounds.
  Its run view assumes a distance today (`_reference`, `_writes`, `keep`), so each procedure gets
  its own rule for these.

## Where the value is kept

In the profile version Mission Control writes, under the variant the robot runs: `variants.sim`
or `variants.real`, as `odometry_scale` does, with `sim-measured` or `real-measured` as its
provenance. The two never mix. The operator keeps or discards it. The connector reads the setting
at its start, so the page must say that the value applies after the connector's next start.

## The proof

1. Unit tests: the wall fit, the 90-degree trap, each refusal, and the rule from ratio to setting.
2. In the simulator, in a made room with one free wall, with the correction at 0, at 0.02 and at
   0.04: each must find the same value, and agree with `check` within 0.1 in 100. One more with
   noise put on the depth picture. Then one from a start in `apartment`, to see the fit refuse or
   cope with furniture; the proof is the made room's.
3. The operator sees the number before it goes into the committed profile.
4. A square, driven once each way, as a test of the result. Then the five routes and new drives.

The five replayed routes' numbers above are no part of the acceptance: they used the simulator's
turn.

## The simulator's run (2026-12-31, build 4c7294ae)

`apps/mission-control/tests/sim_turn_scale.py`: three bring-ups in an empty 5 by 6 m room, started
and kept in Mission Control. The rule was written before it. The picture had no noise.

| It ran with | It found | Ten turns right: wall, truth | Ten turns left: wall, truth |
| --- | --- | --- | --- |
| 0 | 0.025 | 3601.47, 3601.45 degrees | 3600.39, 3600.36 degrees |
| 0.02 | 0.025 | 3601.53, 3601.52 degrees | 3599.22, 3598.45 degrees |
| 0.04 | 0.025 | 3600.20, 3600.19 degrees | 3601.33, 3601.31 degrees |

Left turns were counted right each time. With 5 cm of noise on every ray and a 2 cm bend drawn anew
at each stand, in `test_turncal.py` and not in the simulator: 60 runs, none at the wrong wall, none
refused, the worst 0.12 in 100 off.

Again from 0.02 on build 2ee7628b (the lab's three findings fixed): 0.025 in the empty room, and
0.025 in `apartment`, 1.34 m from a wall in a furnished room, both within the rule.

The square (`sim_turn_square.py`), 2 m, three times round with a stand of 3 s at each corner.
Heading off at the end, degrees:

| | To the right | To the left |
| --- | --- | --- |
| 0.02 | 5.9 | -1.7 |
| 0.025 | 0.3 and 1.4 | 0.2 |

To the right it holds by the rule written before it (at most a third). To the left it does not: the
two values may differ by 1 degree and differ by 1.9. The value does not act on left turns; what the
stands leave of the drift differs by that much from drive to drive. Without the stands the drift,
about 35 degrees in 70 s, hides everything else.

The robot's profile has 0.025 since then, on the operator's yes. Not run yet: new drives with it.

## Settled with the lab

1. `check` is an optional field of the contract: in 1.18 if both reach main together, else in the
   next version. An older reader must not break on it, and a test says so.
2. The procedure lives in `navcore`, offered by what the profile has and never by a robot's name.
   The duck's stays in its kit, unchanged. A robot without the two sensors lists what it does today.
