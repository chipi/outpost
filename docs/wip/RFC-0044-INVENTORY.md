# RFC-0044 inventory: where a robot value is named outside its profile

**Status:** Built 2026-12-18 (RFC-0044 step 1), on main `bce4ef17`; for the operator's review before
step 2. Read-only: no profile, value or consumer changed.
**From:** `scripts/check_profile_sources.py` (report mode, exit 0), regenerated with
`python3 scripts/check_profile_sources.py > report.txt` and diffed against the report at the end of
this note. Each line below is sorted into [RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md)
section 2's P1 to P10, a new P-number, or "not a robot value" with the reason. The plan:
[RFC-0044-PLAN.md](RFC-0044-PLAN.md), step 1.

**Live record (2026-12-19, step 7):** the report below is step 5's, kept as history. The record that
stays true is `scripts/profile_sources.allow.json`: one
entry per finding with its class (`tracked`, `held_equal`, `not_a_value`) and a reason, checked by
`make lint` (RFC-0044 decision 20, amended 2026-12-19). When a line closes, its entry goes and
`tracked_max` drops; RFC-0044 closes when no entry is `tracked`. On 2026-12-19 the P10 and fake
lines closed ("The last P10 and fake lines" below); ten `tracked` remain, all step 6b's.

## What the checker looks for, and what it does not

A profile's keys are the numeric, boolean or list-of-number leaves of the five `profile.json`
(188 keys; the variants folded in; a text such as `measured` is not a value). Three kinds of line:

- **A**: an argparse option named for a key (dashes as underscores), an alias of one (the odometry
  geometry, `--sim-params`, `--depth-impairment`, `--local-controller`, `--model-rate`), or a
  removed
  name (`full_speed_mps`, `full_turn_rps`, `battery_empty_mv`, `battery_full_mv`,
  `odom_sprocket_diameter_m`, `odom_track_width_m`, `sim_params`).
- **B**: a JSON key of the same kinds in `apps/mission-control/robots.example` and `robots.real`,
  every `registration.json`, and every `robots/*/calibration/*.json`.
- **C**: a module-level `NAME = literal` whose lower-cased name holds a key's name (keys of five
  letters or more). A name match is a lead, not a verdict: most are another quantity with the same
  words.

Walked: `apps/*/src`, `libs/*/src`, `robots/*/src`, `robots/*/sim`, `scripts/`, `apps/ev3-gate`
(tests, `.venv` and `test_*.py` left out). `nav2/` is gone and is reported as `SKIP`. Installation
entries and host files are the machine's: run with `--extra ~/.config/outpost/installation.json
--extra ~/.config/outpost/host.json` on this machine (2026-12-18) they gave no line; they are not
in the regenerated report, so it does not depend on the machine.

**Not seen by it** (found by the RFC, kept here so the list is whole): a constant that is a class
field or sits in a function (`WorldParams.us_cone_deg`, `us_forward_m`, `us_max_cm`, `speed_m_s`,
`body_radius_m`: P4); `MIN_RANGE_CM` in `apps/ev3-gate/ev3_gate.py`, `MIN_CM` in
`robots/nxt-shooterbot/src/outpost_brick/deadman.py` and `robotd.nxc` (P9: their names are not the
key's `emergency_mm`); the learned controller's constants in
`robots/duck/src/duck/plugins/learned.py`
(P7: no profile key shares a name); `HFOV` and `RANGE` in `robots/duck/tests/test_forget_replay.py`
(P5; tests are not walked); a number written as a literal in an expression; `robots/*/robot.json`
and `kinematics.json`; the EV3 base's `robot.xml`; the NXC programs. The perturbation tests of the
plan guard those.

## Counts

| Class | A options | B file keys | C constants | Total |
| --- | --- | --- | --- | --- |
| P1 (the factsheet's speeds, the part still open) | 0 | 2 | 0 | 2 |
| P2 | 0 | 0 | 0 | 0 |
| P3 (odometry geometry) | 4 | 0 | 0 | 4 |
| P4 (simulated world) | 1 | 0 | 0 | 1 |
| P5 (the duck's `calibration/sim.json`) | 0 | 10 | 0 | 10 |
| P6 (learned-model flags) | 4 | 0 | 0 | 4 |
| P7 | 0 | 0 | 0 | 0 |
| P8 (`--depth-impairment`) | 6 | 0 | 0 | 6 |
| P9 (gate constants: stop, deadman, lease) | 1 | 0 | 5 | 6 |
| **P10 (new)** | 0 | 0 | 10 | 10 |
| Not a robot value | 5 | 6 | 27 | 38 |
| **Total** | 21 | 18 | 42 | 81 |

P7 shows 0 because the checker cannot see it, not because it is closed.

## Already closed (the code shows it)

- **P1, the profile's robots.** `LegoAdapter` (`apps/mission-control/src/mission_control/lego.py`,
  lines 342 and 357) refuses an adapter block that names `full_speed_mps`, `full_turn_rps` or the
  battery's span; the speeds are `locomotion.cruise_mps` and `yaw_max_rad_s`. Closed by f8225dca
  (2026-12-13, "no robot-file speeds or battery"); the battery's span moved to the LEGO profiles in
  0daa7c81 (2026-12-15). What is left of P1 is the factsheet fallback (`limits.get("maximumSpeed")`)
  for a robot with no profile: only the fake robot's example file reaches it (B lines below).
  Step 4c closed it for the LEGO robots (a profile without the speeds is refused).
- **P2, the speed half.** `libs/legoconnect/src/outpost_connect/settings.py` takes `full_speed_mps`
  and `full_turn_rps` from the profile's `locomotion` and has no flag for them; 0daa7c81 ("the
  connector reads the profile only"). `libs/legoconnect/tests/test_profile_only.py` holds it. Open
  half: it reads the base raw, no variant merged. No profile has a `variants.sim` locomotion number,
  so the two are equal (the step's equal-today test). Closed by step 4b: the connector reads the
  merged variant.

## A: options (21)

| Where | Option | P | Reason |
| --- | --- | --- | --- |
| `apps/observatory/src/observatory/cli.py:541` | `--sprocket-diameter` | P3 | the import's geometry, no profile key yet |
| `apps/observatory/src/observatory/cli.py:542` | `--track-width` | P3 | same |
| `libs/legoconnect/src/outpost_connect/cli.py:28` | `--odom-sprocket-diameter-m` | P3 | the connector's geometry; also a removed name in the denylist |
| `libs/legoconnect/src/outpost_connect/cli.py:29` | `--odom-track-width-m` | P3 | same |
| `robots/nxt-shooterbot/src/outpost_brick/web.py:612` | `--sim-params` | P4 | the NXT gate's world parameters |
| `libs/navcore/src/navcore/generic_payload.py:97` | `--local-controller` | P6 | |
| `libs/runner/src/outpost_runner/remote.py:56` | `--local-controller` | P6 | |
| `robots/duck/src/duck/nav/controller_args.py:12` | `--local-controller` | P6 | |
| `robots/duck/src/duck/nav/controller_args.py:17` | `--model-rate` | P6 | |
| `libs/navcore/src/navcore/generic.py:110` | `--depth-impairment` | P8 | |
| `libs/navcore/src/navcore/generic_payload.py:89` | `--depth-impairment` | P8 | |
| `libs/runner/src/outpost_runner/remote.py:50` | `--depth-impairment` | P8 | |
| `libs/runner/src/outpost_runner/scenarios.py:385` | `--depth-impairment` | P8 | the export freezes it into each item |
| `robots/duck/src/duck/nav/server.py:99` | `--depth-impairment` | P8 | |
| `robots/duck/src/duck/payload.py:61` | `--depth-impairment` | P8 | |
| `libs/runner/src/outpost_runner/gate.py:437` | `--lease-s` | P9 | the gate's lease, default `LEASE_SECONDS` 20.0 = every profile's `control.lease_s` |
| `libs/runner/src/outpost_runner/challenge.py:270` | `--seed` | not a robot value | the first seed of a batch; the profile's `seed` is the impairment's, a P8 matter that step 6b settles |
| `libs/runner/src/outpost_runner/evaluate.py:61` | `--seed` | not a robot value | same |
| `libs/runner/src/outpost_runner/measure_range.py:217` | `--rows` | not a robot value | which zone rows see the wall in one measurement (default `0-7`) |
| `libs/runner/src/outpost_runner/measure_range.py:218` | `--cols` | not a robot value | same |
| `apps/observatory/src/observatory/cli.py:607` | `--n` | not a robot value | a sample count; the keys named `n` are error-budget counts |

## B: file keys (18)

| Where | Key | P | Reason |
| --- | --- | --- | --- |
| `robots/duck/calibration/sim.json` (10 keys) | `at_speed_mps`, `camera.*` (6), `pivot.vx_mps`, `straight_rad_s`, `tof.pitch_offset_deg` | P5 | a copy of the duck's sim variant, held equal by `test_profile.py`; removed in step 5 (below) |
| `apps/mission-control/robots.example/fake-1.json` `factsheet.physicalParameters.maximumSpeed`, `maximumAngularSpeed` | | P1 (open part) | the fake robot has no profile, so its adapter takes the factsheet's limits |
| `fake-1.json` `capabilities.map.resolution_m`, `control.deadman_s`, `control.lease_s`, `rates.map_hz`, `rates.max_state_hz`, `rates.state_hz` | | not a robot value | the fake is a test double with no profile: its file is its definition; the names collide with the duck's profile keys |

`apps/mission-control/robots.real/duck-real.json` and every `registration.json` gave no line.

## C: constants (42)

| Where | Name = value | P | Reason |
| --- | --- | --- | --- |
| `apps/ev3-gate/ev3_gate.py:355` | `DEADMAN_S = 0.6` | P9 | equals `control.deadman_s` of the three EV3 profiles (0.6); the gate runs on the brick |
| `apps/ev3-gate/ev3_gate.py:51` | `LEASE_S = 20.0` | P9 | equals every profile's `control.lease_s`; RFC-0017 section 3.3 |
| `libs/gate/src/robotgate/__init__.py:23` | `LEASE_SECONDS = 20.0` | P9 | same, the protocol's default |
| `libs/gateserver/src/outpost_gate/core.py:26` | `LEASE_S = 20.0` | P9 | same |
| `robots/nxt-shooterbot/src/outpost_brick/deadman.py:9` | `DEADMAN_S = 0.5` | P9 | the brick program's own deadman, equal to the NXT profile's `control.deadman_s` (0.5) since `0821bb4a` (it was 0.6, nxt-web's watchdog's number); `DEADMAN_MS` is 500 (`robotd.nxc:19`); held equal for sim and real by `robots/nxt-shooterbot/tests/test_deadman.py` |
| `apps/mission-control/src/mission_control/sites.py:25` | `ASSOC_M = 0.5` | P10 | equals the duck's `error_budget.assoc_m`; a second copy beside `worldmodel.DUCK_LIMITS` |
| `apps/mission-control/src/mission_control/sites.py:26` | `UNIQUE_M = 1.5` | P10 | equals `error_budget.unique_m` |
| `apps/observatory/src/observatory/cli.py:452` | `VALID_STATUS = (5, 9)` | P10 | equals `sensors.tof8x8.valid_status` |
| `libs/runner/src/outpost_runner/scene.py:16` | `TOF_RANGE_M = 4.0` | P10 | equals `sensors.tof8x8.range_m`; the simulated depth sensor's range in the runner's scene |
| `robots/duck/src/duck/nav/recovery.py:19` | `ARC_CLEAR_MM = 300` | P10 | equals `locomotion.arc.clear_mm`; the comment says `run.ARC_CLEAR_MM` has the same number |
| `robots/duck/sim/probes/glance_floor.py:22` | `FLOOR_Z_M = -0.116` | P10 | equals `looking.floor_z_m`; a probe |
| `robots/duck/sim/probes/refusals.py:23` | `TIGHT_M = 0.15` | P10 | equals `locomotion.pivot.tight_m`; a probe |
| `apps/mission-control/src/mission_control/duck.py:33` | `STATE_STALE_S = 2.0` | P10 | the duck's `anomalies.state_stale_s` is 3.0. Not the same check (read 2026-12-18): this is the age of the last state on Mission Control's own gate stream, past which the adapter closes and reopens that stream (`duck.py:304`); `anomalies.state_stale_s` is the navigator's watchdog on its own stream, raising `stale_stream` (`navcore/navigator.py:343`, `:606`). Left open and unchanged |
| `libs/runfile/src/runfile/profile.py:39` | `DEFAULT_DEADMAN_S = 0.5` | P10 | the format's default for an omitted `control.deadman_s`; only the duck's profile is 0.5 |
| `libs/runfile/src/runfile/profile.py:40` | `DEFAULT_LEASE_S = 20.0` | P10 | the format's default for `control.lease_s` |
| `apps/ev3-gate/ev3_sim_mujoco.py:30` | `MAX_STEP_S` | not a robot value | the simulator's step bound; matched `max_s` |
| `apps/mission-control/src/mission_control/alarms.py:6` | `WINDOW_S` | not a robot value | an alarm rule's window |
| `apps/mission-control/src/mission_control/robots.py:47` | `MAX_SESSIONS` | not a robot value | a session cap; matched `max_s` |
| `apps/observatory/src/observatory/video/engines/mujoco_engine.py:32` | `EYE_AHEAD_M` | not a robot value | a viewer camera's inset; matched `ahead_m` |
| `libs/navcore/src/navcore/explore.py:12` | `STANDOFF_M = 0.15` | not a robot value | the explorer's stand-back from a frontier; the profile's `standoff_m` is 0.25 for objects |
| `libs/navcore/src/navcore/explorer.py:22` | `CLEAR_M` | not a robot value | a forgetting radius; matched `clear_m` of side drops |
| `libs/runfile/src/runfile/floorplan.py:27` | `MAX_SIDE_CELLS` | not a robot value | image size bound; matched `max_s` |
| `libs/runfile/src/runfile/floorplan.py:28` | `MAX_SAMPLE` | not a robot value | same |
| `libs/runfile/src/runfile/lag.py:14` | `PERIOD_S` | not a robot value | a measurement's tick |
| `libs/runfile/src/runfile/profile.py:185` | `PROFILE_VERSION` | not a robot value | the format's version; matched the key `profile_version` |
| `libs/runner/src/outpost_runner/explore_score.py:57` | `MATCH_M` | not a robot value | the scorer's object match, not the landmark gate |
| `libs/runner/src/outpost_runner/measure_range.py:46` | `MIN_ZONES` | not a robot value | a fit's minimum, not the sensor's `min_zones` |
| `libs/runner/src/outpost_runner/measure_score.py:33` | `GAP_MAX_S` | not a robot value | a scorer's gap; matched `max_s` |
| `libs/runner/src/outpost_runner/measure_score.py:34` | `STRAIGHT_RAD_S` | not a robot value | the measure tool's selection threshold (its comment names `scale_by_speed.py`) |
| `libs/runner/src/outpost_runner/measure_walk.py:44` | `MAX_SPEED_MPS` | not a robot value | a measuring walk's cap; matched `max_s` |
| `libs/runner/src/outpost_runner/scenarios.py:59` | `REFLEX_WINDOW_S` | not a robot value | a classifier's window, "a guess, not read from runs" |
| `libs/sensor/src/outpost_sensor/recorder.py:36` | `MAX_S` | not a robot value | a recording's length cap |
| `libs/sensor/src/outpost_sensor/stats.py:11` | `RATE_WINDOW_S` | not a robot value | a statistics window |
| `libs/worldmodel/src/worldmodel/semantic_map.py:19` | `ROOM_RADIUS_M` | not a robot value | the room vote's radius; matched `radius_m` |
| `robots/duck/sim/contacts.py:34` | `REACH_M = 0.15` | not a robot value | a contact sampler's cut; the profile's `reach_m` is 0.1175 |
| `robots/duck/sim/probes/gate_scenarios.py:34` | `LEASE_S = 10.0` | not a robot value | a probe's own lease for a scenario |
| `robots/duck/sim/probes/head_after_glance.py:13` | `WINDOW_S` | not a robot value | a probe's window |
| `robots/duck/sim/probes/scale_by_speed.py:16` | `WINDOW_S` | not a robot value | a probe's window |
| `robots/duck/src/duck/nav/recovery.py:20` | `ARC_MOVE_M = 0.06` | not a robot value | what an arc may spend of the room, measured in runs; the key `move_m` is the localiser's |
| `robots/duck/src/duck/nav/recovery.py:24` | `DROP_AHEAD_M = 0.6` | not a robot value | the cliff stop distance; matched `ahead_m` of the arc |
| `scripts/stabilize/drift.py:15` | `WINDOW_S` | not a robot value | a script's window |
| `scripts/stabilize/map_agree.py:13` | `SCALES` | not a robot value | a sweep of candidate scales |

## The new P-number

**P10: a robot's number copied as a constant in a consumer, beside the profile's key.** Ten lines,
nine equal to the profile today, one (`STATE_STALE_S`) not. None is the navigator's input, so
RFC-0044 section 2 did not list them; each is a second copy of a value that has one home (rule 1).
Proposal for the operator to decide, not built: the consumers join step 4, 5 or 6 by what they are
(Mission Control's `sites.py` and `duck.py`, the Observatory's `VALID_STATUS` and the runner's
`TOF_RANGE_M` read the profile; the duck's `recovery.py` constant and the two probes join step 5;
`profile.py`'s two defaults are a format question, since a profile that omits `control` would take
them). The guard of step 7 would take them with an alias table entry each. P9 is widened by the
lease and deadman constants of the gates, for the same reason the plan gives (they run without the
profile); the lease constants are equal everywhere.

## Questions for the operator

1. **The NXT's deadman.** Decided by the operator (2026-12-18): the profile's `control.deadman_s`
   is 0.5, the brick program's own (`robotd.nxc` `DEADMAN_MS 500`, `deadman.py` `DEADMAN_S 0.5`),
   in the base, with no sim or real override. The 0.6 was nxt-web's host watchdog
   (`WATCHDOG_SECONDS`, `web.py:48`), a different quantity that stays the gate's backstop
   (RFC-0044 decision 18); no NXT code read the profile's value. Done in `0821bb4a`, with a test.
2. **P10**: accepted by the operator (2026-12-18): each moves to read the profile in step 4 or 5.
3. **`STATE_STALE_S`** in Mission Control's `duck.py` (2.0) against `anomalies.state_stale_s` (3.0):
   open. The code answers the first half: they are two checks (the C table's note above). Whether
   the 2.0 should be the profile's is still the operator's.

## Step 4 (2026-12-18, branch `rfc0044-step4`): the lines it closed

Step 1's report had A=21 B=18 C=42 over 188 profile keys; after step 4 the checker says A=16 B=18
C=42 over 190 keys (the two new `localisation.odometry` keys of each of the NXT and the EV3 base
fold to two leaf names). Five lines closed, all A, and nothing else left the report:

- `apps/observatory/src/observatory/cli.py` `--sprocket-diameter` and `--track-width` (P3): the import
  reads `--profile` and `--variant`; the geometry is the profile's `localisation.odometry`
  (4a, `1783430d`).
- `libs/legoconnect/src/outpost_connect/cli.py` `--odom-sprocket-diameter-m` and
  `--odom-track-width-m` (P3): removed; `settings.load(profile, variant)` reads the geometry and
  the speeds from the merged profile (4a, 4b `2b29fc2f`: P2's open half, the variant, is closed
  too, with `test_settings_profile.py`).
- `robots/nxt-shooterbot/src/outpost_brick/web.py` `--sim-params` (P4): removed with
  `WorldParams.from_dict`; the NXT's and the EV3's gates build `WorldParams.from_profile`
  (4d `20ed5d07`).

Closed without leaving a line (the checker does not see them): the gate config's `odom_*` keys
(refused, 4a); the host service's connector geometry (refused, 4a) and `params` (refused, 4d);
the LEGO factsheet fallback in `LegoAdapter` (refused, 4c `23f6f8de`: P1's rest, for the LEGO
robots); the EV3 gate's `WorldParams()` with no profile (4d); P9's stop and deadman constants,
which stay constants (the bricks' programs cannot read a profile) and are held equal to
`emergency_mm` and `deadman_s` by tests (4e `475a64da`; their C lines remain in the report).

Still in the report, not closed by step 4: the two `factsheet.physicalParameters` B lines of
`robots.example/fake-1.json`. They are the fake robot's own limits (`fake.py:752` reads them for a
robot that has no profile), not a LEGO fallback; whether the fake takes a profile is not decided
here. P10 has no LEGO line: all ten are Mission Control's duck and site constants, the
Observatory's and the runner's duck sensor constants, the duck's probes and the format's two
defaults, so step 4 closed none of them.

## Step 5 (2026-12-19, branch `rfc0044-step5`): the lines it closed

After step 4 the checker said A=16 B=18 C=42; after step 5 it says A=16 B=8 C=39 over the same 190
keys. Thirteen lines closed, none A:

- **P5, ten B lines**: `robots/duck/calibration/sim.json` is removed (5a `4d837de5`). Its readers,
  `robots/duck/sim/probes/floor_fit.py` and the tests `test_cliff.py`, `test_profile.py` and
  `test_forget_replay.py`, read `duck.profile.load("sim")`. `test_profile.py` holds the numbers
  the file held as literals (`-0.06`, `2.5`, the camera's six) and its `measured` and `why` as the
  profile's only copy. `test_calibration_records.py`'s reader list loses `floor_fit.py` and keeps the
  inventory script.
- **P10, three C lines of the duck**: `ARC_CLEAR_MM` in `robots/duck/src/duck/nav/recovery.py` (5b
  `23be3341`: the navigator already held `locomotion.arc.clear_mm` as `arc_clear_mm`; the kit's copy
  is gone and `recovery.choose` takes it as a keyword), and `FLOOR_Z_M` and `TIGHT_M` of the two probes
  (5c `797bec1d`).

Not closed, and why: the other P10 lines the table above lists as "read the profile", Mission
Control's `sites.py` `ASSOC_M` and `UNIQUE_M`, the Observatory's `VALID_STATUS` and the runner's
`TOF_RANGE_M`, are robot-neutral consumers (a site's objects come from several robots; the
Observatory prints any run's depth frame; the runner's scene is the course's). Which robot's profile
each reads is a choice the code does not hold, so they are the operator's, not made here.
`STATE_STALE_S` stays open (above) and `profile.py`'s two defaults are the format question. The B
lines of `fake-1.json` are unchanged. The alias table gained `hfov` (a name, not a constant: the
checker does not walk `tests/`, so `test_forget_replay.py`'s `HFOV` is held by the test reading the
profile, not by the guard); `RANGE` is not aliased, a bare "range" matches every range key.

## The last P10 and fake lines, decided and built (2026-12-19)

The operator decided the seven open entries on 2026-12-19; the allow-list went from 19 `tracked` (6
`held_equal`, 38 `not_a_value`) to 10 `tracked` (6, 42). The ten left are step 6b's flags
(`--depth-impairment` 6, `--local-controller` 3, `--model-rate`). Each row below is closed, in
place of its row above.

| Line | Decision | What it became |
| --- | --- | --- |
| `fake-1.json` `maximumSpeed`, `maximumAngularSpeed` | the fake is a test double | `not_a_value`: its file is its definition; said in `fake.py` and the file's `description` |
| `sites.py` `ASSOC_M`, `UNIQUE_M` | the reporting robot's profile | gone: `sites.match_limits` reads the reporting robot's `error_budget.assoc_m` and `unique_m`; none, no report to a site |
| `cli.py` `VALID_STATUS` | the run's own robot's profile | gone: `_valid_status` reads `sensors.tof8x8.valid_status` of the run key's robot; none, no stars |
| `scene.py` `TOF_RANGE_M` | the robot under test | gone: `challenges.tof_drop_m` reads `sensors.tof8x8.range_m` through `geometry.profile()`; a robot with none gets the scene's `NO_SENSOR_DROP_M` (4.5 m) |
| `duck.py` `STATE_STALE_S` | not a robot value | renamed `GATE_STREAM_RECONNECT_S`, with its why; the new name matches no profile key, so the guard has no finding and no entry |
| `profile.py` `DEFAULT_DEADMAN_S`, `DEFAULT_LEASE_S` | require both keys | gone: a profile or robot file without `control.deadman_s` or `control.lease_s` is refused |

New `not_a_value` lines: `fake-1.json` `error_budget.assoc_m` and `unique_m` (a robot file that
holds the robot itself may carry an `error_budget`, which the fake needs to report to a site).

## Not covered by the guard (step 7)

The guard is a name guard over an allow-list. It does not see:

- Class fields and function locals: `WorldParams.us_cone_deg`, `us_forward_m`, `us_max_cm`,
  `speed_m_s`, `body_radius_m` (P4).
- Names that are not a key's: `MIN_RANGE_CM` (`ev3_gate.py`), `MIN_CM` (`deadman.py`), `learned.py`'s
  constants (P7), `HFOV` and `RANGE` in tests. The held-equal tests cover them.
- A copy written as a literal inside an expression, or under a name no alias covers.
- Everything outside the walk: `robot.json`, `kinematics.json`, `robot.xml`, the NXC programs,
  `tests/`.
- A wrong `not_a_value` reason: the file records a judgment a reviewer must read; an entry added in
  the same change as the code it excuses gets the same review as the code.
- A `held_equal` test that names the constant but does not compare it: the guard checks the name is
  in the file (a substring, so `LEASE_S` is also found inside `LEASE_SECONDS`), not that the test
  holds the value.
- A key under five letters; a profile key only counts once a `profile.json` holds it.
- The `tracked_max` ceiling can be raised in a diff; only review stops that.
- A file that does not parse is printed as `UNREADABLE` by `--report` and does not fail the guard.

## The report (`scripts/check_profile_sources.py`, rfc0044-step5 head, after step 5)

```text
A apps/observatory/src/observatory/cli.py:623 --n -> error_budget.terms.cross_track_m.n, error_budget.terms.normal_error_m.n, error_budget.terms.plan_loss_m.n
A libs/navcore/src/navcore/generic.py:110 --depth-impairment -> sensors.*.impairment (P8)
A libs/navcore/src/navcore/generic_payload.py:89 --depth-impairment -> sensors.*.impairment (P8)
A libs/navcore/src/navcore/generic_payload.py:97 --local-controller -> plugins.local_controller (P6)
A libs/runner/src/outpost_runner/challenge.py:270 --seed -> sensors.tof8x8.impairment.seed
A libs/runner/src/outpost_runner/evaluate.py:61 --seed -> sensors.tof8x8.impairment.seed
A libs/runner/src/outpost_runner/gate.py:437 --lease-s -> control.lease_s
A libs/runner/src/outpost_runner/measure_range.py:217 --rows -> sensors.tof8x8.rows
A libs/runner/src/outpost_runner/measure_range.py:218 --cols -> sensors.tof8x8.cols
A libs/runner/src/outpost_runner/remote.py:50 --depth-impairment -> sensors.*.impairment (P8)
A libs/runner/src/outpost_runner/remote.py:56 --local-controller -> plugins.local_controller (P6)
A libs/runner/src/outpost_runner/scenarios.py:385 --depth-impairment -> sensors.*.impairment (P8)
A robots/duck/src/duck/nav/controller_args.py:12 --local-controller -> plugins.local_controller (P6)
A robots/duck/src/duck/nav/controller_args.py:17 --model-rate -> models.local_controller (P6)
A robots/duck/src/duck/nav/server.py:99 --depth-impairment -> sensors.*.impairment (P8)
A robots/duck/src/duck/payload.py:61 --depth-impairment -> sensors.*.impairment (P8)
B apps/mission-control/robots.example/fake-1.json:capabilities.map.resolution_m resolution_m -> capabilities.map.resolution_m
B apps/mission-control/robots.example/fake-1.json:control.deadman_s deadman_s -> control.deadman_s
B apps/mission-control/robots.example/fake-1.json:control.lease_s lease_s -> control.lease_s
B apps/mission-control/robots.example/fake-1.json:factsheet.physicalParameters.maximumAngularSpeed maximumAngularSpeed -> factsheet.physicalParameters.maximumAngularSpeed
B apps/mission-control/robots.example/fake-1.json:factsheet.physicalParameters.maximumSpeed maximumSpeed -> factsheet.physicalParameters.maximumSpeed
B apps/mission-control/robots.example/fake-1.json:rates.map_hz map_hz -> rates.map_hz
B apps/mission-control/robots.example/fake-1.json:rates.max_state_hz max_state_hz -> rates.max_state_hz
B apps/mission-control/robots.example/fake-1.json:rates.state_hz state_hz -> rates.state_hz
C apps/ev3-gate/ev3_gate.py:355 DEADMAN_S -> control.deadman_s
C apps/ev3-gate/ev3_gate.py:51 LEASE_S -> control.lease_s
C apps/ev3-gate/ev3_sim_mujoco.py:31 MAX_STEP_S -> locomotion.rest.max_s, looking.max_s
C apps/mission-control/src/mission_control/alarms.py:6 WINDOW_S -> localisation.landmarks.window_s, locomotion.rest.window_s, locomotion.stuck.window_s
C apps/mission-control/src/mission_control/duck.py:33 STATE_STALE_S -> anomalies.state_stale_s
C apps/mission-control/src/mission_control/robots.py:47 MAX_SESSIONS -> locomotion.rest.max_s, looking.max_s
C apps/mission-control/src/mission_control/sites.py:25 ASSOC_M -> error_budget.assoc_m
C apps/mission-control/src/mission_control/sites.py:26 UNIQUE_M -> error_budget.unique_m
C apps/observatory/src/observatory/cli.py:468 VALID_STATUS -> sensors.tof8x8.valid_status
C apps/observatory/src/observatory/video/engines/mujoco_engine.py:32 EYE_AHEAD_M -> locomotion.arc.ahead_m
C libs/gate/src/robotgate/__init__.py:23 LEASE_SECONDS -> control.lease_s
C libs/gateserver/src/outpost_gate/core.py:26 LEASE_S -> control.lease_s
C libs/navcore/src/navcore/explore.py:12 STANDOFF_M -> footprint.standoff_m
C libs/navcore/src/navcore/explorer.py:22 CLEAR_M -> sensors.tof8x8.side_drops.clear_m
C libs/runfile/src/runfile/floorplan.py:27 MAX_SIDE_CELLS -> locomotion.rest.max_s, looking.max_s
C libs/runfile/src/runfile/floorplan.py:28 MAX_SAMPLE -> locomotion.rest.max_s, looking.max_s
C libs/runfile/src/runfile/lag.py:14 PERIOD_S -> sensors.camera.period_s
C libs/runfile/src/runfile/profile.py:185 PROFILE_VERSION -> profile_version
C libs/runfile/src/runfile/profile.py:39 DEFAULT_DEADMAN_S -> control.deadman_s
C libs/runfile/src/runfile/profile.py:40 DEFAULT_LEASE_S -> control.lease_s
C libs/runner/src/outpost_runner/explore_score.py:57 MATCH_M -> localisation.landmarks.match_m
C libs/runner/src/outpost_runner/measure_range.py:46 MIN_ZONES -> sensors.tof8x8.min_zones
C libs/runner/src/outpost_runner/measure_score.py:33 GAP_MAX_S -> locomotion.rest.max_s, looking.max_s
C libs/runner/src/outpost_runner/measure_score.py:34 STRAIGHT_RAD_S -> localisation.odometry.straight_rad_s
C libs/runner/src/outpost_runner/measure_walk.py:44 MAX_SPEED_MPS -> locomotion.rest.max_s, looking.max_s
C libs/runner/src/outpost_runner/scenarios.py:59 REFLEX_WINDOW_S -> localisation.landmarks.window_s, locomotion.rest.window_s, locomotion.stuck.window_s
C libs/runner/src/outpost_runner/scene.py:16 TOF_RANGE_M -> localisation.landmarks.range_m, sensors.camera.range_m, sensors.infrared.range_m, sensors.range.range_m, sensors.tof8x8.range_m, sensors.ultrasonic.range_m
C libs/sensor/src/outpost_sensor/recorder.py:36 MAX_S -> locomotion.rest.max_s, looking.max_s
C libs/sensor/src/outpost_sensor/stats.py:11 RATE_WINDOW_S -> localisation.landmarks.window_s, locomotion.rest.window_s, locomotion.stuck.window_s
C libs/worldmodel/src/worldmodel/semantic_map.py:19 ROOM_RADIUS_M -> footprint.radius_m
C robots/duck/sim/contacts.py:34 REACH_M -> footprint.reach_m, locomotion.arc.reach_m
C robots/duck/sim/probes/gate_scenarios.py:34 LEASE_S -> control.lease_s
C robots/duck/sim/probes/head_after_glance.py:13 WINDOW_S -> localisation.landmarks.window_s, locomotion.rest.window_s, locomotion.stuck.window_s
C robots/duck/sim/probes/scale_by_speed.py:16 WINDOW_S -> localisation.landmarks.window_s, locomotion.rest.window_s, locomotion.stuck.window_s
C robots/duck/src/duck/nav/recovery.py:19 ARC_MOVE_M -> localisation.fix.move_m
C robots/duck/src/duck/nav/recovery.py:23 DROP_AHEAD_M -> locomotion.arc.ahead_m
C robots/nxt-shooterbot/src/outpost_brick/deadman.py:9 DEADMAN_S -> control.deadman_s
C scripts/stabilize/drift.py:15 WINDOW_S -> localisation.landmarks.window_s, locomotion.rest.window_s, locomotion.stuck.window_s
C scripts/stabilize/map_agree.py:13 SCALES -> localisation.odometry.scale, sensors.tof8x8.impairment.scale
SKIP nav2 (not in this checkout)
SUMMARY A=16 B=8 C=39 profile_keys=190 skipped=1 unreadable=0
```
