# RFC-0044: The simulator and the real robot: one value until a measurement separates them

**Status:** Accepted, 2026-12-18, by the operator, with the eight decisions of section 11 as
recommended. Drafted 2026-12-11; the advisor's review is applied (section 10). Step 0 (the
reference passes) is built, see its section at the end of section 9. **As of 2026-12-20 (checked
on main `94c5af55`):** steps 1 to 5, 6a and 7 are built on main. **Step 6b is built too
(2026-12-20)**: the six learned-controller flags are gone and the guard's
allow-list has 0 `tracked` entries ([the plan](../wip/RFC-0044-PLAN.md), "Step 6b: as built"); its
before-and-after pass on the duck's five items is within band, and decision 16 is amended
(section 11, "Amendment, 2026-12-20"). Section 9 is the build
plan; it changes no number a run uses (section 8).
**Date:** 2026-12-11, revised 2026-12-18
**Builds on:** [RFC-0020](RFC-0020-robot-profiles-and-plugins.md) (profiles and `variants`),
[RFC-0034](RFC-0034-onboarding-a-robot.md) (a measured term: value, stat, n, procedure),
[RFC-0043](RFC-0043-sensor-profiles-and-units.md) (unit records, per-machine profile versions),
[RFC-0045](RFC-0045-datasets-arms-and-passes.md) (the passes that compare before and after),
[ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (a model is its checksums),
[ADR-0034](../adr/ADR-0034-one-version-of-each-file-format.md) (one version of a format is read),
[ADR-0039](../adr/ADR-0039-lego-simulated-in-mujoco-only.md) (LEGO simulated in MuJoCo only),
[ADR-0040](../adr/ADR-0040-the-core-path.md) (environments entries, the host service),
[ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md) (naming).

## 1. Problem

1. **No value is measured on a real robot, and it is unclear which to trust.** The profiles'
   values are simulator measurements, datasheet figures or assumptions
   ([ROBOT-DEFAULTS.md](../wip/ROBOT-DEFAULTS.md), 88 values), and nothing on a value says which.
2. **There is no agreed way to bring a real measurement in:** where it is recorded, whether it
   replaces the shared value, what it does to the simulator.
3. **Values reach the code around the profile,** so the profile does not say what a robot runs
   with. The NXT's turn rate was one (fixed in 501f9889, and in the robot file in f8225dca);
   section 2 lists the others found and which are closed.
4. **Learned policies are chosen and configured around the profile** (section 2), and nothing
   records which robot values a policy was trained on.

## 2. What there is (main, 2026-12-11; rechecked against main `e130ca31`, 2026-12-18)

**The profile.** A base, `variants.sim` and `variants.real`, merged by `merge_variant`
(`libs/runfile/src/runfile/profile.py`). A block whose number differs between variants must
carry `measured` and `why`. A block mixes kinds: the NXT's `locomotion` holds
robot values (`cruise_mps`), navigator tuning (`lookahead_m`) and a policy (`goal_tol_m`).

**Paths around the profile.** Since 2026-12-11 the robot files of the simulated robots are gone
(an installation's `environments` entries replace them, ADR-0040 decisions 4 and 11), the real
NXT and EV3 are `real` entries on their registered profiles, and the speeds and the battery's
span are read from the profile only (f8225dca, 0daa7c81). What is left:

| # | Path | Where | What it sets today |
| --- | --- | --- | --- |
| P1 | a LEGO adapter's speeds: once the robot file's `adapter.full_speed_mps` and `full_turn_rps`, then the factsheet's limits | `apps/mission-control/src/mission_control/lego.py` (`LegoAdapter`) | **Closed for the profile's robots.** An adapter block that names a speed or the battery's span is refused; the real NXT turns on 1.85. Left: a robot with no profile still takes the factsheet's `maximumSpeed` and `maximumAngularSpeed`; the Track3r's profile declares no speed, so its adapter is refused (4.5) |
| P2 | lego-connect's speeds: flags and a robot file | `libs/legoconnect/src/outpost_connect/settings.py` | **Closed for the speeds.** `settings.load` reads `locomotion.cruise_mps` and `yaw_max_rad_s` from the profile; `libs/legoconnect/tests/test_profile_only.py` keeps it so. Left: it reads the profile's base raw, no variant merged, so a `variants.sim` locomotion number would not reach it (no profile has one today) |
| P3 | odometry geometry, no profile key | `--odom-sprocket-diameter-m` and `--odom-track-width-m` of lego-connect (`libs/legoconnect/src/outpost_connect/cli.py`); the host service's `connector` geometry (`libs/simhost/src/outpost_host/host.py`: given, or measured from the running simulator); the real NXT's `odom_sprocket_diameter_m` and `odom_track_width_m` in its gate's `config.json` (`robots/nxt-shooterbot/src/outpost_brick/config.py`), read by the recorder (`libs/runfile/src/runfile/adapters/nxt.py`, `geometry_from`); the Observatory import's `--sprocket-diameter` and `--track-width` (`apps/observatory/src/observatory/cli.py`) | the host's numbers, or the simulator's own, which `MjWorld.track_geometry` (`libs/mujoco/src/outpost_mujoco/mj_world.py`) measures from the model at bring-up (the EV3 gate serves it at `/api/sim/geometry`): a skid-steered track's effective width is wider than its rows are apart |
| P4 | the NXT gate's `--sim-params`, and the world's own constants | `robots/nxt-shooterbot/src/outpost_brick/web.py`; `libs/mujoco/src/outpost_mujoco/world.py` (`WorldParams`) | `us_cone_deg` 30, a constant; the profile declares `fov_deg` 30 and the world does not read it. `WorldParams` also holds the NXT's speed (`speed_m_s`), the ultrasonic's mount (`us_forward_m`, `us_height_m`) and range (`us_max_cm`) and the body radius. The EV3 gate builds `WorldParams()` with no profile (`apps/ev3-gate/ev3_sim_mujoco.py`): its speed (`no_load_rad_s`) and the sensor's mount come from `robots/ev3-base/robot.xml`, its cone and rays from the defaults. `us_rays`, `step_s` and `tacho_deg_s_per_power` are simulator parameters and stay |
| P5 | the duck's `calibration/sim.json`, a copy of its sim variant | read by `robots/duck/sim/probes/floor_fit.py`, `robots/duck/tests/test_cliff.py` and `test_profile.py` (the Nav2 bridge that read it is gone) | equal to the profile (`test_profile.py` holds them equal). `robots/duck/tests/test_forget_replay.py` holds copies of the camera's numbers as constants (`HFOV`, `RANGE`): a grep catches them, a perturbation test does not |
| P6 | the navigator's and runner's `--local-controller learned --model PATH`, `--model-rate`, `--lateral`, `--floor`, `--pivot` | `robots/duck/src/duck/nav/controller_args.py`, `libs/runner/src/outpost_runner/remote.py` | any model, on a profile naming `rules@1` |
| P7 | the learned controller's training constants in code | `robots/duck/src/duck/plugins/learned.py` (its module constants) | limits, slew, frame age, lateral ratio, floor validity depth, default pose, rate table |
| P8 | `--depth-impairment SEED` on the runner and the navigator, and on `outpost-runner scenarios export` | `libs/runner/src/outpost_runner/remote.py`, `navapi.py`, `scenarios.py`; `libs/navcore/src/navcore/generic.py`, `generic_payload.py` | turns on the profile's impairment block whatever its `enabled` says; the export freezes the choice into each item's `sensor.impairment` |
| P9 | the gates' stop, deadman and lease constants, the brick programs' own (decision 18): the stop equals the profile's `emergency_mm` 150, the deadman and the lease equal `control.deadman_s` and `control.lease_s` | `MIN_RANGE_CM` 15.0, `DEADMAN_S` 0.6 and `LEASE_S` 20.0 in `apps/ev3-gate/ev3_gate.py`; `MIN_CM` 15 and `DEADMAN_S` 0.5 in `robots/nxt-shooterbot/src/outpost_brick/deadman.py`, `MIN_CM` and `DEADMAN_MS` 500 in the brick's NXC program `apps/nxt-web/programs/robotd.nxc`; `LEASE_SECONDS` in `libs/gate/src/robotgate/__init__.py`, `LEASE_S` in `libs/gateserver/src/outpost_gate/core.py` | equal today (the NXT's deadman since `0821bb4a`); these programs run on the brick without the profile, and the profiles' `measured` texts cite them. nxt-web's host watchdog (`WATCHDOG_SECONDS` 0.6, `web.py`) is the gate's own backstop, not the profile's deadman |
| P10 | a robot's number copied as a constant beside its profile key; each moves to read the profile in step 4 or 5 | Mission Control's `sites.py` (`ASSOC_M`, `UNIQUE_M`) and `duck.py` (`STATE_STALE_S`); the Observatory's `VALID_STATUS`; the runner's `TOF_RANGE_M`; the duck's `recovery.py` `ARC_CLEAR_MM` and two probes; the format's `DEFAULT_DEADMAN_S` and `DEFAULT_LEASE_S` (`profile.py`) | all equal to the profile but `STATE_STALE_S` (2.0 against the duck's `anomalies.state_stale_s` 3.0, two different checks); the list is in `docs/wip/RFC-0044-INVENTORY.md`; accepted by the operator 2026-12-18 |

P1 was the largest: a real NXT driven from Mission Control turned on 1.5, not the one value 1.85
the operator set, because 501f9889 did not reach the robot file. It is closed.

**Learned policies.** A profile can name a learned plugin by checksum for any of its five
interfaces: `plugins.<interface>` `learned@<sha8>`, `models.<interface>.sha256`; loading refuses
another file; a real variant naming one is refused (ADR-0028 decisions 2 and 6,
`validate_profile`). The model's own facts (robot, layer, observation layout, policy step, lateral
limit) are in its ONNX metadata or sidecar `<model>.onnx.json` (`learned.py`, `model_spec`,
`declaration`). The duck's walker is a policy from Pollen's `microduck_rl`, pinned by commit in
`robots/duck/sim/pollen-pins.json`. The navigator never reads the installation (the allowlist of
`libs/runfile/src/runfile/childenv.py`, which `navigator_env` in
`libs/runner/src/outpost_runner/remote.py` calls: the operator's decision i, ADR-0022): what it needs
reaches it as an argument, as `--profile` does.

**Derived values.** The NXT's `yaw_gain` 2.87 is described by its text as `yaw_max_rad_s` over
`pivot_first_deg`, which at 1.85 is 3.53. The EV3's 3.0 was chosen in runs, against the rule's 8.02.

## 3. The position

1. **The simulator stands in for one real robot.** A difference between them is a defect of the
   simulator's model, to be made smaller.
2. **One value per robot value.** The base holds it; simulator and real robot both use it.
   `variants` hold a robot value only after a real measurement differs and the simulator cannot
   follow, and the duck's three sim values the operator accepted (ToF pitch, pivot creep, joint
   current).
3. **No value changes without a measurement.**
4. **The profile is the only source** of a robot value and of the choice of a learned policy,
   merged for its variant. No constant, flag, robot, host or calibration file sets one.

## 4. Contracts

### 4.1 `provenance` on every value

`source` is already a field: a string in every declared sensor (the gate's name, `nxt-web`) and in
`localisation` (the duck's `mapd`), and the NXT's `sensors.ultrasonic`, the EV3's `sensors.range`
and the Track3r's and Spike3r's `sensors.infrared` carry both `measured` and that string. The
per-number map is therefore `provenance`.

Every block that carries `measured` gains `provenance`, an object naming each number in the block
and its kind:

```json
"locomotion": {"cruise_mps": 0.3, "yaw_max_rad_s": 1.85, "yaw_gain": 2.87, "goal_tol_m": 0.15,
  "provenance": {"cruise_mps": "assumed", "yaw_max_rad_s": "assumed", "yaw_gain": "chosen",
                 "goal_tol_m": "chosen"},
  "measured": "...", "why": "..."}
```

Kinds: `real-measured`, `sim-measured`, `datasheet`, `derived`, `chosen`, `assumed`.

Which numbers have an entry:

- a number the block holds directly, except a term's `n` (a sample count): an error-budget term
  names `value` only, and keeps its own fields (value, stat, n, procedure);
- a list or a table of numbers (`by_speed`, a limits list) is one entry, under its key;
- a number that configures rather than describes the robot (`seed`, `invalid_status`,
  `latency_frames_max`, a count) is `chosen`;
- a nested object with no `measured` of its own is covered by its parent's `provenance`, under
  dotted keys (`pivot.vx_mps`); one with its own `measured` carries its own.

How a variant merges: `_merge` lays a variant's sub-objects on the base's key by key, so
`provenance` does too. A variant that changes a number names that number's kind in its own
`provenance`; the others keep the base's. An error-budget term is the exception the code already
has: a variant's term replaces the base's whole, and its `provenance` goes with it.

The validator (`validate_profile`):

- refuses a block with `measured` whose numbers are not all in `provenance`, a kind outside the
  set, or a `provenance` key that is not a number of the block;
- needs, for `real-measured` and `sim-measured`, a record (4.2) naming that value; a repo test
  checks it;
- keeps `derived` values in code, `runfile.profile.DERIVED`, each a function of the merged
  profile; a test checks each equals its function. Today one entry: the duck's
  `min_passage_width_m`. `slowest_mps` and `pivot_done_deg` are `chosen`, the rule in their `why`:
  the NXT's `slowest_mps` is a third of its cruise, but the EV3's 0.17 is not 0.497 / 3;
- treats `chosen` as covering tuning and the lab's own policy values alike; their `why` says why.

Requiring `provenance` changes what a valid file is, so `profile_version` becomes 4 (ADR-0034
decision 3: an optional field needs no new version, a required one does). Every existing file is
converted once, in the same change, as the 2 to 3 bump was (32a2ba17): the five repo profiles, every
fixture that holds a profile, and every machine's profile store. No reader converts a version
(ADR-0034 decisions 1 and 2; `_check_version` in `profile.py`). The converter marks every number
`assumed`, except a value Mission Control's calibration keep wrote (4.2), which keeps its kind. A
run recorded before the bump still opens in the Observatory and in the duck's replay.

### 4.2 The calibration record

One file per session, never read at run time:

- `robots/<robot>/calibration/real/<date>-<protocol>.json` for robot values on the real robot;
- `robots/<robot>/calibration/sim/<date>-<protocol>.json` for the same protocol run in the
  simulator;
- a sensor unit's reading: RFC-0043's unit record instead.

```json
{"protocol": "nxt-d1-turn", "protocol_rev": 1, "date": "2026-12-22", "by": "operator",
 "robot": "nxt-shooterbot", "units": ["NXT-1"],
 "conditions": {"battery_mv_start": 8120, "battery_mv_end": 7950},
 "raw": "<path of the raw data>",
 "values": {"locomotion.yaw_max_rad_s": {"value": 1.71, "stat": "median", "n": 10,
                                          "tolerance": 0.05}}}
```

The tolerance is the protocol's, copied into the record. A repo test checks every record against
this shape and that each value it names exists in that robot's profile. A second repo test checks
that no code reads a file of a `calibration/` folder: it greps the folder literals (`calibration/`
path strings and `/ "calibration"` joins) under `apps/*/src`, `libs/*/src`, `robots/*/src`,
`robots/*/sim` and `scripts/`. Mission Control's `/calibration` routes and `calibration.py` are
the operator's calibration procedure, not the folder, and are not matched.

**Mission Control's calibration keep** (`mission_control.calibration.keep`) writes the measured
`localisation.odometry.scale`, and the `by_speed` entry at the speed walked, into a stored profile
version under `variants.<the robot's environment>`. It also writes their `provenance`:
`real-measured` when the environment is `real`, `sim-measured` when it is a simulator. Its record
is the `measured` line it already writes into that version (date, run, speed, the odometry's and
the reference's distances, by truth or by tape). A stored version belongs to one machine
(RFC-0043), so it is not a repo record and the repo's record test does not see it.

### 4.3 The model record

A learned plugin's model file lives in the installation's model folder (a new installation key,
`models`), as `<sha256>.onnx` with its record `<sha256>.onnx.json`. The profile never holds a path.
The record holds everything the model is:

```json
{"sha256": "...", "robot": "duck", "layer": "local_controller", "task": "Mjlab-Nav-MicroDuck",
 "obs_layout": "nav-1343-v1", "policy_step_s": 0.02, "lateral_limit": 0.12,
 "residual": {"limits": [0.35, 0.12, 0.75], "slew": [1.0, 1.0, 3.0], "max_age_s": 0.25,
              "lateral_ratio": 0.35},
 "floor_validity_m": 0.556, "default_pose": {"left_hip_yaw": 0.0, "...": 0.0},
 "trained_on": {"profile_checksum": null, "values": {}}}
```

- The folder reaches the navigator as an argument, `--models DIR`: the runner reads the
  installation's `models` key and hands the folder on as it hands `--profile`, because the
  navigator never reads the installation. The navigator finds the file by the checksum the profile
  names.
- The loader reads the limits, slew, age, pose and floor depth from the record; the module
  constants of `learned.py` go. A record missing a field is refused.
- `trained_on` names the profile checksum and the values training read. Empty for the models
  trained so far (it was not recorded). When a value in `trained_on.values` differs from the
  current profile, the profile's validation reports the model as trained on other values; a
  promotion then needs a retrain or the operator's accepted `why`.

### 4.4 The profile names the policy and its options

```json
"plugins": {"local_controller": "learned@1a2b3c4d"},
"models": {"local_controller": {"sha256": "<64 hex>",
                                "options": {"lateral": false, "floor": false, "pivot": false}}}
```

The options are booleans, `chosen` by definition: they carry no `provenance`.

A candidate model is evaluated under a stored sim profile version that names it, so the run's
profile checksum records the model and its options. A real variant naming a learned plugin is
refused, so the candidate names it in `variants.sim`; `merge_variant` replaces `plugins` and
`models` whole, so the variant lists all five interfaces:

```json
"variants": {"sim": {"plugins": {"locomotion": "duck-walk@1", "range_sensing": "tof8x8@1",
                                 "localisation": "mapd@1", "looking": "duck-head@1",
                                 "local_controller": "learned@1a2b3c4d"},
                     "models": {"local_controller": {"sha256": "<64 hex>",
                                "options": {"lateral": false, "floor": false, "pivot": false}}}}}
```

Today the runner reads the store's `current` version only (`profile_file` in
`libs/runner/src/outpost_runner/robots.py`), so each candidate would flip `current` for everything
else on the machine. The host service already starts the LEGO connector on a stored version
(`profile_version` in `up`), but the referee, the evaluator and the navigator take none
(RFC-0045 Amendment 1 deferred it). Step 6b adds `--profile-version N` to `outpost-runner referee`,
`challenge` and `evaluation run`, reading `<store>/<robot>/N.json` without touching `current`, and a
command that writes a candidate version into the store. robotics-evals' pre-registered runs and
microduck-nav use today's flags, so removing them is a change in other repositories: step 6b waits
for it (section 11).

### 4.5 New profile keys

- `localisation.odometry.sprocket_diameter_m` and `track_width_m` (P3), for the tracked and wheeled
  robots (the NXT and the EV3 base). The recorder, lego-connect and the Observatory import read
  them; the flags, the host service's `connector` geometry and a gate config's `odom_*` keys go.
  `track_width_m` is `sim-measured`: the simulator's own measurement (`MjWorld.track_geometry`)
  becomes the protocol whose record in `calibration/sim/` names the value, and a test runs it and
  checks the profile within the protocol's tolerance. `sprocket_diameter_m` is `datasheet`. The
  values are those the simulator measures today, read at step 4a, so no simulated run changes
  (section 11, decision 3).
- The Track3r's `locomotion` keeps declaring no speed (ADR-0040 amendment 3, built in f8225dca):
  its adapter is refused until a speed is measured, which is a phase E measurement. The earlier
  draft's 0.3 and 1.5, `assumed`, are dropped (section 11, decision 2).

## 5. The process for a real value (when sessions start)

1. Run the protocol on the real robot; write the record (4.2).
2. **Within tolerance:** the value's `provenance` becomes `real-measured`; no number changes.
3. **Outside it:** the real value goes into the base profile; derived values are recomputed in
   the same change; models whose `trained_on` holds it are marked.
4. **The simulator follows.** Retune the model values (`robot.xml`, Pollen's setup) once against
   the whole session; accept the retune only if every value measured before still agrees within
   its tolerance when the protocol is run in the simulator. The duck's retune is a recorded patch
   in `robots/duck/sim/patches/`; one that would be large or touch the walker becomes a sim variant.
5. **Only if the simulator cannot follow:** the simulator's value goes in `variants.sim`, with `why`.
6. **A difference in one unit, not the model** (one brick's motors): RFC-0043's per-machine profile
   version, not the repo's profile.
7. Every step that changes a number is landed with a before and after pass (section 8).

## 6. Decisions

Made by the operator: sections 3.2 to 3.4; the three duck sim values stay; the simulator using
another value is a bug fixed outside this RFC; no real sessions before about 2026-12-21; learned
policies belong in the profile.

Taken by the author, 2026-12-11, for review (as revised 2026-12-18; 18 to 20 were added with the
review):

1. Records by kind (4.2): robot values beside the robot, sensor units in RFC-0043's records.
2. Retune first; a sim variant only when the model cannot follow (section 5, items 4 and 5).
3. One retune per session, accepted only if earlier values stay in tolerance.
4. Small recorded Pollen patches are acceptable; large ones become sim variants.
5. A simulator number is `sim-measured` only with a record, `assumed` until then.
6. Derived values are listed in code and checked (4.1). The NXT's `yaw_gain` stays 2.87 as
   `chosen`: every run used it and section 3.3 forbids a change without a measurement; its text
   loses the rule. `slowest_mps` and `pivot_done_deg` are `chosen` too.
7. A tolerance per protocol, copied into each record.
8. Per-unit corrections on the machine; battery voltage in every LEGO record.
9. `provenance` per number, from a fixed set (4.1).
10. `calibration/sim.json` removed (P5).
11. Odometry geometry in `localisation.odometry` (4.5): the simulated width `sim-measured`, the
    sprocket `datasheet`.
12. The factsheet fallback removed: a LEGO robot with no profile is refused (P1; the robot-file
    speeds are already refused). The real NXT turns on 1.85 (done). The Track3r declares no speed
    until one is measured (ADR-0040 amendment 3).
13. `--sim-params` removed; the NXT's and the EV3's simulated worlds read the profile's cone, range
    and body radius, and the NXT's speed and sensor mount (P4). The EV3 base's speed and mount come
    from `robot.xml`, and a test holds them equal to the profile's.
14. ROBOT-DEFAULTS.md kept as research input, its section 7 marked superseded.
15. Learned policies: 4.3 and 4.4; the model folder handed to the navigator by the runner
    (`--models DIR`); a candidate is a stored version read through `--profile-version`; the
    flags removed (P6, P7).
16. *Amended 2026-12-20 (section 11, "Amendment, 2026-12-20"): the flag stays a per-run seed.*
    `--depth-impairment` keeps only the seed; whether the impairment is on is the profile's
    `enabled` (P8), so an impaired run is a profile version. `scenarios export` takes the seed
    only, and a frozen item whose `sensor.impairment` disagrees with the profile's `enabled` is
    refused when it is played (section 11, decision 5).
17. The runner's `--clearance` stays: it is a goal's condition in the navigator contract (1.9),
    recorded with the goal, not a robot value.
18. The gates' stop constants (P9) are the brick programs' own and are never read as a robot
    value: they are listed in the inventory, and a test in `make test-gate` holds each equal to
    the profile's `emergency_mm`.
19. A stored profile version at version 3 is converted once with the repo's files, never read in
    two shapes (4.1, ADR-0034).
20. The guard (step 1) matches an explicit alias table (a flag or file key to the profile key it
    names) and a denylist of removed options and keys, and (step 1, class C) the module-level
    constants whose name holds a profile key's name. *Amended 2026-12-19 by the operator*: the guard
    matches by name, and a finding passes only if the reviewed allow-list,
    `scripts/profile_sources.allow.json`, names it (path, name, a class and a reason; no line
    number). A finding with no entry, an entry with no finding, an empty reason, a `held_equal`
    entry whose test lacks the name, and more `tracked` entries than the file's `tracked_max` fail
    `make lint`. What the name rule cannot see (class fields, locals, literals in expressions) is
    guarded by perturbation tests (the plan); the list is in the inventory, "Not covered by the
    guard".

## 7. Out of scope

- The measuring protocols (ROBOT-DEFAULTS section 6 drafts them; each is reviewed with its
  tolerance before a session).
- The test-tier RFC.
- The duck's walker as a named policy: how Pollen's code loads it was not read; it gets its own
  step once read.
- microduck-nav writing the full model record and reading the lab's profile (another repo).
- robotics-evals' and microduck-nav's use of the flags step 6b removes (other repositories).
- The real-robot safety review for learned policies (ADR-0028 decision 6).
- The NXT's odometry reading 9 to 11 % short at low power in MuJoCo.

## 8. What the build must show

The build moves where values come from; it changes no number any simulated run uses. On a real
robot nothing changes either: the real NXT's turn rate became the profile's 1.85 before this build
(P1), and the odometry geometry (4.5) is the one place a real robot's number could move, which the
operator decides first (section 11, decision 3).

Each step is validated three ways:

1. **Its tests,** written first, failing on main, passing after (the Make target named in the step).
2. **Resolved values unchanged.** A test, built in step 1, brings each simulated robot's stack up
   the way Mission Control does (NXT and EV3 on MuJoCo through the host service, the duck's
   navigator against its profile) and reads back the numbers each consumer uses: the adapter's
   `max_vx` and `max_vyaw`, the connector's `Settings`, the world's parameters, the navigator's
   kit. It compares them with the merged sim profile. It lands green on main where the paths
   already agree, and each step adds the consumers it moves. The same dump, taken before and after
   a step, must be equal.
3. **Before and after passes** ([RFC-0045](RFC-0045-datasets-arms-and-passes.md)):
   `outpost-runner evaluation run profile-check` from the step's checkout, then
   `outpost-runner evaluation compare` against the reference passes of step 0 (A with the `duck-ch1`
   rerun, and B). Each item is read within its band, and against the seeds step 0 lists to read,
   not against exact equality. Step 4 plays the LEGO items, steps 5 and 6 the duck's. If main's
   behaviour has moved since `6309ac75` for a reason outside this RFC, the step's "before" is a
   fresh pass on the step's base commit instead, and the reference passes show the run-to-run
   spread. A seed outside its band stops the step until its cause is found. Each comparison adds
   to EV3-NOPATH.md's "What comparing two runs needed".

Every step passes `make ci-fast`; docs changes pass `make docs-validate`. The tests each step
writes first, and how each is undone, are in [the build plan](../wip/RFC-0044-PLAN.md).

## 9. Steps

| Step | Changes | Validation |
| --- | --- | --- |
| 1. The guard, read-only | `scripts/check_profile_sources.py`: an alias table (a flag or file key to the profile key it names) and a denylist of removed options and keys; its self-test on fixtures. Run in report mode to complete section 2's table (`docs/wip/RFC-0044-INVENTORY.md`). The resolved-values test (section 8, item 2), for what agrees today | Self-test passes; the inventory reviewed by the operator before step 2; resolved-values test green on main |
| 2. `provenance`, `profile_version` 4 | Validator (4.1), `DERIVED`, `provenance` for every number in every block with `measured`, in all five profiles; the converter run on the repo's profiles and fixtures and on each machine's store; the NXT's `yaw_gain` text; ROBOT-DEFAULTS section 7 marked superseded | `make test-libs` (validator cases: missing, unknown kind, stray key, variant merge, derived mismatch); every profile validates; profile checksums change, no value does (a test compares every numeric leaf before and after); a run recorded before the bump still opens |
| 3. Calibration records | The format (4.2), its two repo tests, `calibration/real/` and `calibration/sim/`; records for the duck's sim values whose text already holds value, stat, n, procedure and date; calibration keep sets `provenance`; the rest `assumed` | `make test-libs`, `make test-robot ROBOT=duck`, `make test-mission-control` |
| 4. LEGO paths (P1 to P4, P9) | One commit each: odometry keys (4.5), their record, and the readers of the flags and configs; lego-connect reads the variant-merged profile, `--odom-*` gone; the adapters without the factsheet fallback; the simulated worlds read the profile, `--sim-params` gone; the gates' constants held equal | the Make targets named in the plan; resolved values equal; a pass of the LEGO items |
| 5. Duck `calibration/sim.json` (P5) | `floor_fit.py`, `test_cliff.py`, `test_profile.py` and `test_forget_replay.py` read the merged sim profile; the file removed | `make test-robot ROBOT=duck`; resolved values equal; a pass of the duck's items |
| 6a. Learned policies, additive | Installation key `models`; model folder and `outpost-runner model import`; the record (4.3) and its loader, existing models' records written from today's constants; `--models DIR`; `models.<interface>.options` (4.4) | `make test-robot ROBOT=duck test-libs`; `test_local_controller.py`'s parity fixtures pass unchanged |
| 6b. Learned policies, the flags go | `--profile-version` on the referee, the course and `evaluation run`; the command that writes a candidate version; the six flags and `learned.py`'s constants removed; `--depth-impairment` seed only; frozen items against `enabled` | the same targets; one candidate run before (flags) and after (profile version), same seeds, same per-tick commands on a recorded run's replay; a pass of the duck's items on the candidate |
| 7. The guard lands | `check_profile_sources.py` in `make lint`, failing on any new path | `make ci-fast`; the script reports nothing unlisted (decision 20, amended 2026-12-19); RFC-0044 closes when no allow-list entry is `tracked` |

Steps 2 and 3 touch no running code path. Steps 4 to 6 each land with their before and after
comparison in the commit message and a line in EV3-NOPATH.md's list. Step 1's inventory may add
paths; each joins step 4, 5 or 6 before step 7. Steps 4 and 5 come before 6: 6 needs the profile
store's candidate path, and 4 and 5 are the smaller moves.

Cost: a pass takes about an hour (the reference passes ran 22:30 to 23:34 and 23:34 to 00:35), needs
the simulator lock and a quiet machine (the 1-minute load under 8, checked per seed), and the duck's
items need Pollen's simulator with the operator's duck down. Each step needs a before pass (the
reference, or a fresh one) and an after pass. No GPU, no DGX, no paid API.

### Step 0, the reference pass: as built (2026-12-18)

This records what was run; it decides nothing, and the RFC stays Draft. Step 0 is two passes of
`datasets/profile-check.json` rev 2 ([RFC-0045](RFC-0045-datasets-arms-and-passes.md)) on main
`6309ac75`, the arm checkout `/work/robotics-lab/ref-pass`, one after the other on a quiet machine,
each seed judged only if the 1-minute load stayed under 8 (RFC-0045 Amendment 1, "Reference
passes, as built"):

- A: `20261217-223004-rfc-0044-reference-1-main-6309ac75-2026-12-17` (22:30 to 23:34).
- B: `20261217-233413-rfc-0044-reference-2-main-6309ac75-2026-12-17` (23:34 to 00:35).
- A's `duck-ch1` was set aside for load (peak 14.22), so no seed had a verdict. It was rerun as
  `20261218-074742-rfc-0044-reference-1-duck-ch1-again-main-6309ac75-2026-12-18` (peak 6.17) and
  compared with B.
- Where: the installation's data folder, `data/evaluations/<id>` for each id above (moved there
  2026-12-18; `compare-reference.md` and `ref.log` in B's folder, `compare-duck-ch1.md` in the
  rerun's), their runs in `data/runs/`, each tagged `pass:<id>/<item>/<seed>` (the old tag). The
  data folder is outside the repo and not backed up by git (OPEN-ITEMS);
  `outpost-runner evaluation compare <id A> <id B>` finds the records by id.
- Not counted: two earlier attempts on 2026-12-17 (on `d0d154a1`; pass B there ran at load up to
  27, with only a check at the start of the pass) and one stopped by the coordinator after 15
  minutes.

Result: all 17 items are within their bands. "Passed" is out of the item's seeds (duck 10, the
LEGO robots 6); for `duck-ch1`, A is the rerun.

| Item | Band | Passed A | Passed B | Within band |
| --- | ---: | ---: | ---: | --- |
| duck-ch1 | 2 | 10 (rerun) | 10 | yes |
| duck-ch2 | 2 | 10 | 10 | yes |
| duck-ch3 | 2 | 10 | 10 | yes |
| duck-ch4 | 2 | 10 | 10 | yes |
| duck-ch5 | 2 | 10 | 8 | yes |
| ev3-ch1 | 1 | 6 | 6 | yes |
| ev3-ch2 | 1 | 6 | 6 | yes |
| ev3-ch3 | 1 | 6 | 6 | yes |
| ev3-ch4 | 1 | 6 | 6 | yes |
| ev3-ch5 | 1 | 6 | 6 | yes |
| ev3-gap | 1 | 6 | 6 | yes |
| nxt-ch1 | 1 | 6 | 6 | yes |
| nxt-ch2 | 1 | 5 | 5 | yes |
| nxt-ch3 | 1 | 6 | 6 | yes |
| nxt-ch4 | 1 | 6 | 6 | yes |
| nxt-ch5 | 1 | 5 | 6 | yes |
| nxt-gap | 1 | 6 | 6 | yes |

Seeds to read, not hide:

- Verdict differs between A and B: `duck-ch5` seeds 7 and 10 (pass in A, fail in B; the largest
  error in B is 1.319 m) and `nxt-ch5` seed 2 (fail in A, pass in B).
- `nxt-ch2` seed 4 fails in both passes (largest error about 1.8 m), so it is in the "before".
- Set aside for load: A's ten `duck-ch1` seeds (peak 14.22); their verdicts under load (nine
  pass, seed 4 fail) are kept for reading and are not compared.
- Thin passes: `nxt-ch4` seeds 4 and 5 (errors 0.127 to 0.225 m).
- `compare-duck-ch1.md` exits 1 only because the other 16 items are absent from the rerun.

These passes (A with the `duck-ch1` rerun, and B) are the "before" for steps 1 to 7: each step's
"after" pass uses the same dataset rev, and its comparison is read against the seeds above, not
against exact equality. What the steps change is still decided, not built.

## 10. Review applied (2026-12-18)

[The advisor's review of 2026-12-11](../wip/RFC-0044-REVIEW-2026-12-11.md), every finding, checked
against main `e130ca31`. Applied 29, moot 2, not applied 1.

### A. Contracts

- A1, `source` is already a field: applied; the map is `provenance` (4.1; the name is item 1 of
  section 11).
- A2, the numbers a map names: applied; the rule and the variant merge are in 4.1.
- A3, the navigator never reads the installation: applied; the runner hands `--models DIR` (4.3).
- A4, a candidate has no runner path: applied, with today's facts (4.4). The host service takes
  `profile_version` for the connector only; the referee, the course and `evaluation run` get
  `--profile-version` in step 6b, and the candidate shape is shown.
- A5, the robot files and the Track3r: moot. Both robot files are gone (f8225dca), the real NXT
  turns on 1.85, and `robots/ev3-track3r/registration.json` exists. The review's "overrule the
  Track3r's `locomotion.why`" is not applied: see decision 12.
- A6, "no code reads `calibration/`" false-positives: applied (4.2, the folder literals).
- A7, upgrade on read contradicts ADR-0034: applied; converted once, no reader converts (4.1).
- A8, options are booleans: applied; no `provenance` on `options` (4.4).

### B. Paths the table missed

- B1, calibration keep's kind: applied (4.2); a test in step 3.
- B2, the real NXT's geometry in its config and the Observatory import's flags: applied, in P3.
- B3, the simulated width measured from the model: applied; `sim-measured`, the sprocket
  `datasheet` (4.5).
- B4, `WorldParams` duplicates: applied, in P4; the EV3 gate's `WorldParams()` is named, and
  `us_rays`, `step_s` and `tacho_deg_s_per_power` stay.
- B5, the battery span with a robot-file override: moot. The span is in the three LEGO profiles
  (0daa7c81) and no constant is left in `lego.py`.
- B6, gate stop constants equal to `emergency_mm`: applied; P9 and decision 18.
- B7, `scenarios export --depth-impairment`: applied, in P8 and decision 16 (decision 5 of section 11).
- B8, `test_forget_replay.py`'s copied constants: applied, in P5; a grep catches them.

### C. The plan's five open items

- C1, stored version 3: applied; converted once with the repo's files (4.1, decision 19). This
  machine's store (`~/.local/state/outpost/profiles`) has no version file, checked 2026-12-18;
  the Mac mini's is not checked (decision 8 of section 11).
- C2, the guard's rules: applied; an alias table and a denylist, no match by constant name
  (decision 20).
- C3, the runs: applied, reshaped by RFC-0045. The dump and the replay are the primary evidence;
  the passes (section 8) are the smoke, played for steps 4 to 6 only, over the items of the robots
  a step moves.
- C4, the order: applied; 4 and 5 before 6, and 6 split in 6a and 6b (section 9).
- C5, anything in section 4 that cannot be built as written: applied, A1 to A6 above.

### D. Test-plan gaps

- D1, the cone test must go through the profile-to-world path: applied, in the plan's step 4d.
- D2, the missing tests: applied, in the plan (calibration keep's kind, frozen items against
  `enabled`, a pre-bump run opening, `test_forget_replay.py`'s constants, the recorder's geometry).
- D3, a removed flag being a usage error passes trivially: applied; the plan names the
  perturbation tests as the evidence.
- D4, step 1's "equal today" tests partly exist: applied; the plan names which.

### E. Decisions it would change

- Decision 6, `slowest_mps` and `pivot_done_deg` are `chosen`: applied.
- Decision 9, rename the map: applied.
- Decision 11, the simulator's geometry: applied.
- Decision 12, pointer files, the Track3r's registration: not applied for the Track3r's speeds. The
  pointer files are moot (the robot files are gone) and the registration exists, but ADR-0040
  amendment 3 left the Track3r with no speed until one is measured, so 4.5 no longer gives it 0.3
  and 1.5. The operator's call (decision 2 of section 11).
- Decision 13, the EV3 gate's world, speed, mount, range: applied.
- Decision 15, the folder handed by the runner, a candidate by version file, no `options` kind: applied.
- Decision 16, against `scenarios export`: applied (decision 5 of section 11).

No change to decisions 1 to 5, 7, 8, 10, 14 and 17, as the review said.

## 11. Decisions taken (2026-12-18)

The operator accepted the RFC on 2026-12-18 and decided each of these as recommended.

1. **The per-number map's name:** `provenance` (`source` is taken). Decided, as recommended.
2. **The Track3r's speed:** left undeclared until measured (ADR-0040 amendment 3, as built); the
   draft's 0.3 and 1.5 are dropped. Decided, as recommended.
3. **The odometry geometry's values (4.5, step 4a):** the profile's base holds the numbers the
   simulator measures today (`sim-measured`); a real brick whose `config.json` differs keeps its
   own number in a per-machine version (RFC-0043), not the repo. Decided, as recommended. A real
   brick's `config.json` was not read.
4. **Calibration keep (4.2):** the stored version's `measured` line counts as the record, and the
   kind follows the robot's environment. Decided, as recommended.
5. **Frozen items against `enabled` (decision 16):** refused when played if they disagree;
   `scenarios export` takes the seed only. Decided, as recommended.
6. **Step 6b waits for the other repositories:** the six flags go only after robotics-evals and
   microduck-nav name stored versions; until then only 6a lands. Decided, as recommended.
7. **Where the new commands live:** `outpost-runner model import` and `outpost-runner profile
   candidate`, not a robot-named command (ADR-0041 decision 2). Decided, as recommended.
8. **Stored versions (4.1):** converted once in step 2, every machine's store; the operator checks
   the Mac mini's store before it lands. Decided, as recommended.

### Amendment, 2026-12-20: the impairment's seed is per run

The operator's decision (2026-12-20, "Seed per run"), replacing decision 16: `--depth-impairment
SEED` stays a per-run setting that turns the simulated depth sensor's impairments on for that run,
with that seed (run `i` of a batch uses `SEED + i`). The impairment's numbers stay the profile's
(`sensors.tof8x8.impairment`), and a profile version may still have it on by itself. There is no
usage error when the profile's `enabled` is false, and no refusal of a frozen item whose
`sensor.impairment` differs from the profile's `enabled`: the item plays with its recorded seed.
The guard lists the flag's six lines as `not_a_value` (a seed, not a robot value).
