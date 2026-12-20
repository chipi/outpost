# LEGO v1: the LEGO robots in MuJoCo, in Mission Control, with sim runs

**Date:** 2026-12-08, rewritten 2026-12-20 in today's names (ADR-0041); the first pass's text is in
git (`git log -p -- docs/wip/LEGO-V1.md`, before 2026-12-20). **Asked by the operator:** "first
pass on these 3 models, build them into MuJoCo, integrate, define profiles in control tower, and we
try to do some sim runs ... prepare the ground so that later I can be more engaged on physically
playing with these robots and using our tooling while we are building MVP v2." Design:
[RFC-0037](../rfc/RFC-0037-lego-in-mujoco.md).

## Decisions of 2026-12-19 (the operator)

What LEGO v1 is, and is not, after the survey of 2026-12-19. "What is built" below is the state on
2026-12-20; [BEFORE-MVP2](BEFORE-MVP2.md) section 4 tracks what is left.

- **Done list: the two mobile robots, the NXT Shooterbot and the EV3 base** (and the Track3r's
  MuJoCo environment, verified 2026-12-20). **Outside the done list: the NXT arm** (deferred, below),
  **the Spike3r** (a parked model, below) and **the sensor kits** (RFC-0039, accepted, built after).
- **The Spike3r stays as a parked model, outside LEGO v1's done list.** `robots/ev3-spike3r/` holds
  the model (LDraw, URDF, kinematics) and a profile; it has no registration, no gate, no MuJoCo
  model and no navigator for legs, and none is planned in LEGO v1. A line in
  its README (`robots/ev3-spike3r/README.md`) says so.
- **The NXT arm is deferred** until the two mobile robots are calibrated at the robots (the days
  from 2026-12-21). It is not started and not in the done list; the build check and the parts list
  ([NXT-PARTS](NXT-PARTS.md)) wait with it.
- **The `sound` sensor kind waits** until the sensor is in hand: its output is measured first, then
  the kind is defined (no `sound` kind in the catalogue until then).
- **The LEGO course is challenges 1 to 20 and 24 to 31.** Challenges 21 to 23 (ten goals in a row;
  exploring one room and two) wait for the lidar map of
  [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md). Today the course also refuses 29 to 31 for the
  LEGO robots, because their profiles name no `error_budget.terms.min_passage_width_m`
  (`dataset.LEGO_CANNOT`): that is a gap to close with the calibration, not a decision to leave
  them out.
- **[RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) is accepted (2026-12-19) after a trim**: its steps
  3 and 4 and every overlap with the Workshop ([RFC-0042](../rfc/RFC-0042-the-workshop.md),
  [RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md)) are cut; the lidar-first order stands.
- **`footprint.overhead_clear_m` is set equal to `footprint.height_m`** in the NXT's and the EV3
  base's profiles (0.12 m and 0.115 m), provenance `assumed`. It changes nothing: the course and the
  evaluator already used the height for a profile that named none. The scene files the course builds
  for both robots (challenges 1 to 31, seeds 1 to 10, and 301 to 308 from 24) hash the same before
  and after (748 scenes, `f85d836eafd391d4`; 29 to 31 raise the same refusal on both sides).

### At the robot: what to measure, and where it goes

These are the operator's measurements (AGENTS.md rule 6: no agent moves a real robot or writes a
real profile value). Nothing below is measured; no profile value was changed for any of them. A
profile change needs its before and after (rule 5).

| # | At the robot | What to measure | Where the value goes |
| --- | --- | --- | --- |
| 1 | The NXT colour sensor | Read the part number printed on the sensor and on the set's box: the notes say 9694, LEGO's archived NXT 2.0 parts list says "10286 Color Sensor" | `sensors/nxt-col/sensor.json` (it cites 10286), [NXT-PARTS](NXT-PARTS.md) row "Second colour sensor" (9694, "checked"), and the line in [the Workshop's waiting list](WORKSHOP-WAITING-ON-YOU.md) |
| 2 | The NXT ultrasonic | Face a wall at known distances (a tape, as the bench does): where the reading stops giving an echo, and its error at each distance; not the register's 255 cm | `robots/nxt-shooterbot/profile.json` `sensors.ultrasonic.range_m` (2.55 today, the register's ceiling), provenance `measured`; the sensor page's range and the RFC-0043 "0 to 255 cm, plus or minus 3 cm" line; [ROBOT-DEFAULTS](ROBOT-DEFAULTS.md) N18 |
| 3 | The EV3 infrared sensor | Read the 0 to 100 percent value of `IR-PROX` against known distances: what distance 100 percent is | `robots/ev3-track3r/profile.json` `sensors.infrared.range_m` (0.7 today), provenance `measured`, and `apps/ev3-gate/ev3_gate.py:495` (the gate's own "about 70 cm" factor, a constant the profile cannot reach); [ROBOT-DEFAULTS](ROBOT-DEFAULTS.md) T5 |

## Done when (proposed in BEFORE-MVP2, not yet confirmed by the operator)

Every LEGO robot in the done list has a registration with a `mujoco` entry verified by
`make test-core-path VERIFY=1`, a goal run through Mission Control, the course (challenges 1 to 20
and 24 to 31) and a dataset pass; one set of sensor kinds (RFC-0039); the `real` entries measured
by the operator.

## What is built (2026-12-20)

| Robot | Folder | Driven through | `mujoco` | `real` |
| --- | --- | --- | --- | --- |
| NXT Shooterbot (tracked) | `robots/nxt-shooterbot/` (its brick program in `src/outpost_brick/`, ADR-0041) | the gate server `outpost-gate` (`libs/gateserver`) over the LEGO connector `outpost-connect` (`libs/legoconnect`) | verified 2026-12-19 | draft: nothing run (rule 6) |
| EV3 two-wheel base | `robots/ev3-base/` | the EV3 gate (`apps/ev3-gate`), its MuJoCo hardware `ev3_sim_mujoco.py` | verified 2026-12-19 | draft: nothing run |
| EV3 Track3r (tracked) | `robots/ev3-track3r/` | the EV3 gate, the robot's own `robot.xml` (from its URDF by `from_ldraw.py`) | verified 2026-12-20, on assumed values in `variants.sim` only (cruise 0.39 m/s: the motor's no-load speed times the sprocket's radius) | draft; Mission Control refuses its adapter until a real speed is measured |

- **One path for all three** (AGENTS.md's core model): the host service (`outpost-host serve`)
  brings a robot up in `mujoco` (the one host kind for LEGO, ADR-0039) and places it; the
  navigator is `navcore.generic` behind the referee (`outpost-runner referee`, RFC-0038); Mission
  Control lists each robot's environments from the host services and gives goals to the referee;
  every run lands in the Observatory, recorded by the navigator (RFC-0038 D13). No robot file:
  a robot with environments is its registration and profile.
- **The course:** challenges 1 to 20 run on the NXT and the EV3 base (OPEN-ITEMS W6, W7); 24 to 28
  draw with each robot's profile; 29 to 31 are refused for want of
  `error_budget.terms.min_passage_width_m` (`dataset.LEGO_CANNOT`), a gap the calibration closes;
  21 to 23 wait for RFC-0039's lidar.
- **Door-gap goal items and a pass on the NXT and the EV3 base** (`0ede33df`, phase `d2`).
- **The profiles** hold battery, geometry and stops (`0daa7c81`, `1783430d`, `475a64da`);
  `footprint.overhead_clear_m` equals `height_m` (above). Every physical number is assumed until
  the operator weighs and measures the built robots (RFC-0037 step 6).
- **The EV3 infrared's full scale (100 %) is "nothing in range"** in MuJoCo as on the brick
  (`ev3_gate.py:495`); the EV3 base carries an ultrasonic, so its readings did not change.

## What is left

In [BEFORE-MVP2](BEFORE-MVP2.md) section 4: the sensor kits (RFC-0039, the lidar first), the
measurements at the robots (above), level-2 physics (RFC-0037 step 6: masses, motor model, brake),
the real work days (calibration, a goal per robot, the brick's deadman, the EV3 gyro's sign, the
Track3r's speed), and the LEGO half of F1 and F2 (one gate rules implementation, one scene model).

## The first pass (2026-12-08), in brief

What the first pass built, under the names it had then, so older notes can be read:

| Then | Now |
| --- | --- |
| host kinds `nxt-mujoco-sim`, `ev3-mujoco-sim` (and `nxt-kinematic-sim`) | the host kind `mujoco`; the 2D kinematic world retired (ADR-0039) |
| robot files `robots.nxt-mujoco/nxt-mj-1.json`, `robots.ev3-mujoco/ev3-mj-1.json` | the registrations' `mujoco` entries, no robot file (ADR-0040) |
| `simhost` (`libs/simhost/src/simhost/`) | `outpost_host` (ADR-0041) |
| nxt-web's recorder, `record_nxt_run.py`, `record_ev3_run.py` | the navigator records goal runs (RFC-0038 D13) |
| `sim.truth` on the EV3 gate's port | the truth on a port of its own (ADR-0040 decision 8) |
| "control tower" | Mission Control |

Its findings that still hold: the model's effective track widths (NXT 0.160 m, EV3 base 0.114 m,
measured on the model; `test_mj_odometry.py` guards them); the EV3 base pitches onto its nose when
braked hard from speed, so the MuJoCo hardware slews a falling power at 250 per second (assumed;
the real brake is unmeasured); the gyro is clockwise positive as ev3dev's is believed to be, not
verified on a brick. The 2D-against-MuJoCo comparison ([COMPARISON.md](lego-v1/COMPARISON.md))
is kept as a record; with the kinematic world retired it is not continued.
