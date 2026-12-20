# RFC-0044: the build plan and its test plan

**Status:** Accepted, 2026-12-18, by the operator. Drafted 2026-12-11; updated 2026-12-18 with
[the advisor's review](RFC-0044-REVIEW-2026-12-11.md) applied and every path checked against main
`e130ca31`. Step 0 (the reference passes) is built; step 1 is built (2026-12-18, read-only); step 2
is built, the stores' conversion waiting for the operator (below, "Step 2: as built"); step 6a is
built (below, "Step 6a: as built"); 6b is split: its additive half (`--profile-version` and
`profile candidate`) is built (below, "Step 6b, additive half: as built"), and the flags' removal
is built (below, "Step 6b: as built", 2026-12-20, `tracked_max` 0);
step 7 is built (below, "Step 7: as built").
**As of 2026-12-20 all of steps 1 to 5, 6a and 7 are on main (`94c5af55`), and the allow-list
has 10 `tracked` entries** (phase E's decisions of 2026-12-19 closed 9 of the 19), all step 6b's.
**RFC:** [RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md), sections 4 (the contracts), 8
(what the build must show) and 9 (the steps). This note holds the detail the steps need: what
changes, which tests are written first, how each step is compared before and after, and how it is
undone. A name marked "to be created by step N" does not exist on main yet; every other path,
command and test name here does.

## What changed since 2026-12-11

The first plan was written before the core path was built. Read these before any step.

| Then | Now |
| --- | --- |
| `robots.nxt/nxt-1.json`, `robots.ev3/ev3-1.json`, `robots.ev3-mujoco/ev3-mj-1.json` | gone. A simulated robot has installation `environments` entries (ADR-0040 decisions 4 and 11; `apps/mission-control/src/mission_control/environments.py`); the real NXT and EV3 are `real` entries on `nxt-shooterbot` and `ev3-track3r`. `apps/mission-control/robots.example/` and `robots.real/` hold the fake and the duck's real robot file only |
| P1 and P2 (speeds from a robot file or a flag) | closed (f8225dca, 0daa7c81); `libs/legoconnect/tests/test_profile_only.py` and `apps/mission-control/tests/test_nxt_registered.py` hold them closed |
| `nxt-web --sim`, `apps/nxt-web/src/nxt_lab/*` | the NXT's brick program is `robots/nxt-shooterbot/src/outpost_brick` (ADR-0041); `apps/nxt-web/` keeps the NXC programs and the Docker files |
| the EV3 gate's world, `apps/nxt-web/tests/test_mj_world.py` | the MuJoCo world is `libs/mujoco/src/outpost_mujoco` (`WorldParams` in `world.py`, `MjWorld` in `mj_world.py`), tested in `libs/mujoco/tests/test_mj_world.py`; the gate programs share `libs/gateserver` |
| `scripts/sim-lock` | `outpost-host lock -- COMMAND` (`libs/simhost`) |
| `lego-connect`, `nxt-web`, the old runner commands | `outpost-connect`, `outpost-gate --robot R --env E`, `outpost-runner referee`; Mission Control's variables are `MISSION_CONTROL_*` |
| `make control-sync libs-sync nxt-sync duck-sync` | `make sync-mission-control sync-libs sync-gate sync-robots` |
| `make test-lego-connector test-simhost-nxt test-lego test-control test-unit test-nxt-page test-ev3 test-duck` | see the table below |
| `nav2/bridge.py` read the duck's `calibration/sim.json` | gone; `robots/duck/sim/probes/floor_fit.py`, `robots/duck/tests/test_cliff.py` and `test_profile.py` read it |
| a candidate model needs a runner path | the host service takes `profile_version` in `up` for the connector only (`libs/simhost/src/outpost_host/drivers.py`); the referee, the course and `evaluation run` took none (RFC-0045 Amendment 1) until step 6b's additive half (2026-12-20), which gives all three `--profile-version` |
| the profile store | copied before each deploy (8a70e6a4); this machine's store, `~/.local/state/outpost/profiles`, holds no version file (checked 2026-12-18); the lab does not run on the Mac mini (the operator, 2026-12-20) |
| ad-hoc before and after runs | `outpost-runner evaluation run profile-check` and `evaluation compare`, against the reference passes (below) |

The Make targets a step names, and what each runs:

| Target | Runs |
| --- | --- |
| `make test-libs` | each library's tests, from `LIBS_TESTS`: `libs/runfile/tests`, `libs/legoconnect/tests`, `libs/simhost/tests`, `libs/runner/tests` and the others |
| `make test-mujoco` | `libs/mujoco/tests` (the world and the odometry) |
| `make test-host` | the host kinds, with `libs/simhost/tests/test_nxt_connector.py` |
| `make test-gate` and `make test-gate ROBOT=ev3-base` | the NXT's gate tests (`robots/nxt-shooterbot/tests`) and the EV3 gate's (`apps/ev3-gate/tests`) |
| `make test-robot ROBOT=duck`, `ROBOT=nxt-shooterbot`, `ROBOT=ev3-base` | `ROBOT_TESTS` of the duck (`robots/duck/tests`), or the LEGO capability plugins in `libs/navcore` |
| `make test-mission-control` | `CONTROL_TESTS` of `apps/mission-control/tests` |
| `make test-runner-sim` | `libs/runner/tests/test_nxt_navigator_sim.py` and `test_ev3_navigator_sim.py` on MuJoCo |
| `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco`, `ROBOT=ev3-base ENV=mujoco`, `ROBOT=duck ENV=pollen` | not in CI: the core path over HTTP; the simulator is the operator's |
| `make test-evaluation`, `make test-evaluation-goals` | not in CI: a smoke pass |

A new test file joins its Make list (`LIBS_TESTS`, `CONTROL_TESTS` or `ROBOT_TESTS`) in the commit
that creates it; one that is not listed does not run in `ci-fast`.

## The rule for every step

1. Write the step's tests first. Run them on the step's base and keep the failing output: a test
   that passes before the change does not test the change (the "equal today" tests of step 1 are
   the one exception, and say so).
2. Make the change. The step's tests pass; `make ci-fast` passes; docs changes pass
   `make docs-validate`.
3. Where the step moves where a value comes from (steps 4 to 6): the resolved-values dump before and
   after is equal, and the before and after passes are made (below).
4. The commit message carries the failing-then-passing test output, the dump comparison and the
   pass comparison's table. EV3-NOPATH.md's "What comparing two runs needed" gets a line for what
   the comparison needed.
5. Push, then watch CI on the pushed commit until it is green.

## The two techniques the tests use

- **Equality:** a consumer's number equals the merged profile's (`load_profile(robot, "sim")`).
  It catches a wrong value, not a bypass that happens to agree (the NXT cone: the world's constant
  30 equals the profile's 30).
- **Perturbation:** copy the profile to a temporary folder under the session's scratch (never
  `/tmp`; `scripts/check_test_tmp.py` fails a test that names it), change one value (the cone to
  25 deg, `cruise_mps` to 0.21), start the consumer on the copy, and check it follows. A consumer
  that reads a constant, a flag or another file fails. This is the guard's real test, written for
  every path in RFC section 2's table. A removed flag being a usage error is not evidence by
  itself: it passes without the profile being read; the perturbation test is the evidence.

## Step 1: the inventory and the guard, read-only

### Step 1: changes

- `scripts/check_profile_sources.py` (to be created by step 1): walks `apps/*/src`, `libs/*/src`,
  `robots/*/src`, `robots/*/sim`, `scripts/`, `apps/ev3-gate`, the robot files in
  `apps/mission-control/robots.example` and `robots.real`, every `registration.json`, and the
  installation's entries. It matches an explicit alias table (a flag or file key to the profile key
  it names, for example `--odom-track-width-m` to `localisation.odometry.track_width_m`) and a
  denylist of removed options and keys (`full_speed_mps`, `full_turn_rps`, `battery_empty_mv`,
  `battery_full_mv`, `odom_sprocket_diameter_m`, `odom_track_width_m`, `--sim-params`). It does not
  match constants by name: they are guarded by the perturbation tests. It generalises
  `libs/legoconnect/tests/test_profile_only.py`, which stays. Report mode only in this step
  (exit 0).
- `docs/wip/RFC-0044-INVENTORY.md` (to be created by step 1): the report, each line sorted into the
  RFC's P1 to P9, a new P-number, or "not a robot value" with the reason.
- The resolved-values tests for what agrees today (equality only).

### Step 1: tests, written first

| Test | File | Asserts | On main |
| --- | --- | --- | --- |
| the checker's self-test | `scripts/test_check_profile_sources.py` (to be created by step 1; run from `make lint` as `scripts/test_check_test_tmp.py` is) | fixture files: a parser with `--odom-track-width-m` is reported; a robot file with `full_speed_mps` is reported; a key in the alias table is reported; `us_cone_deg = 30.0` is not; a clean module is not | fails (no script) |
| the adapters, NXT and EV3 base | `apps/mission-control/tests/test_profile_resolved.py` (to be created by step 1; in `CONTROL_TESTS`) | the LEGO adapter made as `environments.py` makes it for each of `nxt-shooterbot` and `ev3-base`, in `sim` and in `real`, has `max_vx` and `max_vyaw` equal to the merged profile's `cruise_mps` and `yaw_max_rad_s` | passes (equal today; stated; `test_nxt_registered.py` already holds the NXT's 0.3 and 1.85) |
| the connector | `libs/legoconnect/tests/test_profile_only.py` (extended) | `settings.load(profile, ...)` has the speeds of the merged sim profile | passes (equal today; stated) |
| the duck's navigator kit | `robots/duck/tests/test_profile.py` (extended) | the kit's ToF mount, pivot and odometry equal the merged sim profile | passes (equal today; stated; the file already holds the sim variant equal to `calibration/sim.json`) |
| the NXT cone, equality | `robots/nxt-shooterbot/tests/test_sim.py` (exists) | the profile's `fov_deg` equals `WorldParams().us_cone_deg` | passes (stated: it is the equality that hides P4) |

**Validation:** the self-test passes; `make lint` and `make ci-fast`; the operator reviews the
inventory before step 2. The inventory may add paths; each joins step 4, 5 or 6.

**Undo:** revert; nothing reads the new files.

### Step 1: as built (2026-12-18)

Built on main `bce4ef17`, read-only: no profile, value or consumer changed.

- `scripts/check_profile_sources.py`, report mode (exit 0), and its self-test
  `scripts/test_check_profile_sources.py` (run from `make lint`). The self-test was written first and
  failed with no script (`ModuleNotFoundError: No module named 'check_profile_sources'`), then
  passed. Its report on main: 21 options (A), 18 file keys (B), 42 constants (C), `nav2/` skipped
  (gone).
- Deviation from the RFC's decision 20 and the changes list above: the report also matches module
  level constants by name (kind C), at the operator's instruction, as leads for the inventory. Most
  are another quantity with the same words (27 of 42); the step-7 guard decides whether any kind C
  rule stays. The alias table and the denylist are in the script.
- [`RFC-0044-INVENTORY.md`](RFC-0044-INVENTORY.md): the 81 lines sorted: P1 (the factsheet part,
  2), P3 (4), P4 (1), P5 (10), P6 (4), P8 (6), P9 (6), a new P10 (10: a robot's number copied as a
  constant beside the profile's key), 38 not a robot value; P2 and P7 none (P7 is not visible to
  the checker). P1 and the speed half of P2 are closed by f8225dca and 0daa7c81.
- The equal-today tests, all passing on main by design:
  `apps/mission-control/tests/test_profile_resolved.py`
  (in `CONTROL_TESTS`: the adapter made as `environments.py` makes it, `nxt-shooterbot` and
  `ev3-base`, `sim` and `real`; `robots.ev3-mujoco/ev3-mj-1.json` is gone, the entry replaces it),
  `libs/legoconnect/tests/test_profile_only.py` (`settings.load` against the merged sim profile) and
  `robots/duck/tests/test_profile.py` (the kit's ToF mount, the pivot creep and the odometry scale).
  The NXT cone's equality was already in `robots/nxt-shooterbot/tests/test_sim.py`.
- A finding the inventory raises, not tested here: the NXT brick's deadman is 0.5 s (`robotd.nxc`,
  `deadman.py`) and its profile says `control.deadman_s` 0.6.
- Next: the operator reviews the inventory; step 2 is not started.

## Step 2: `provenance`, profile_version 4

### Step 2: changes

- `libs/runfile/src/runfile/profile.py`: `PROFILE_VERSION` 4. `provenance` in every block with
  `measured` (RFC 4.1), with its counted numbers and its key-by-key merge in `_merge`; `DERIVED`
  with the duck's `min_passage_width_m`; `models.<interface>.options` (RFC 4.4) accepted, unused
  until step 6a. `_check_version` is unchanged: it refuses any other version.
- All five profiles (`robots/nxt-shooterbot`, `ev3-base`, `ev3-track3r`, `ev3-spike3r` and `duck`,
  each `profile.json`): `profile_version` 4, a `provenance` entry for every counted number, kinds
  from ROBOT-DEFAULTS.md's evidence classes. The NXT's `yaw_gain` text: `chosen`, the rule removed;
  `slowest_mps` and `pivot_done_deg` `chosen` with their rule in `why`. ROBOT-DEFAULTS.md section 7
  marked superseded. Texts edited here still pass `libs/runfile/tests/test_profile_texts.py`.
- The converter (to be created by step 2): a one-off script, not a reader. It converts the repo's
  files and every fixture that holds a profile (`git grep -l '"profile_version": 3' -- . ':!docs'`
  lists them: `libs/runfile/tests/helpers.py`, `test_profile_schema.py` and the profile fixtures
  under `libs/runner/tests`) and each machine's store (`<state>/profiles/<robot>/N.json`, where
  `state` is the installation's). Read how the 2 to 3 bump (32a2ba17) converted the stores and do
  the same. Every number is `assumed`, except a value Mission Control's calibration keep wrote.
  This machine's store has no version file; the Mac mini's is checked by the operator before the
  step lands. The script is deleted when every store is converted (ADR-0034 decision 2: no
  conversion code stays behind).
- The duck's own reader (`robots/duck/src/duck/profile.py`) takes `profile_version` from the file:
  no change expected, covered by `robots/duck/tests/test_profile.py`.

### Step 2: tests, written first (`libs/runfile/tests/test_profile_schema.py`)

| Test | Asserts |
| --- | --- |
| missing entry | a block with `measured` and a counted number not in `provenance` is refused, naming the path |
| counted numbers | an error-budget term's `n` has no entry; a list or a table is one entry; a `seed` is `chosen` |
| unknown kind | `"cruise_mps": "guess"` is refused |
| stray key | a `provenance` key that is not a number of the block is refused |
| variant merge | a variant that changes `cruise_mps` without its kind in its own `provenance` is refused; a variant's other numbers keep the base's kinds; a variant's error-budget term replaces the base's whole with its `provenance` |
| derived | `min_passage_width_m` not equal to its function of the merged profile is refused |
| version 3 | a stored version 3 file is refused with the message naming version 4 (ADR-0034 decision 1), not upgraded |
| options | `models.local_controller.options` with an unknown option, or a non-boolean, is refused |
| measured kinds need a record | in step 3's test file: until then no value carries `real-measured` or `sim-measured` |

**Validation:** every repo profile validates; a one-off comparison of every numeric leaf of the
five profiles at the base and at the head (`jq '[paths(numbers) as $p | {($p|join(".")):
getpath($p)}]'`) shows `profile_version` as the only number that changed; every profile checksum
changes (expected: the checksum covers the text). `make test-libs test-robot ROBOT=duck
test-mission-control`. A run recorded before the bump still opens: the Observatory's and the
duck's replay tests (`make test-observatory`, `robots/duck/tests/test_replay.py` in `make test-robot
ROBOT=duck`) pass unchanged on the run fixtures that name a version 3 checksum.

**Undo:** revert. A stored version 4 written on a machine after the change would not read on
version 3, so the step lands with no store write in between, and each store's pre-conversion copy
is kept until the step has been green for a day.

### Step 2: as built (2026-12-18)

Built on main `77707387`, branch `rfc0044-step2`. No value changed; no simulator was run (none was
needed: the resolved values are equal, so an evaluation would compare a robot with itself).

- `libs/runfile/src/runfile/profile.py`: `PROFILE_VERSION` 4; `KINDS`; `provenance` in every block
  with `measured` (a sensor's entry, a nested block with its own `measured` and an error-budget term
  included; `counted` is the rule for which numbers); `_merge` lays a variant's `provenance` on the
  base's key by key, and a number a variant changes or adds must name its kind in the variant's own
  (`_check_moved`); `DERIVED` with the duck's `min_passage_width_m` (checked only for a value whose
  kind is `derived`); `models.<interface>.options` (booleans among `lateral`, `floor`, `pivot`),
  unused until step 6a. `_check_version` is unchanged and refuses version 3 naming version 4.
- The five profiles are in version 4 with 171 entries: 155 `assumed`, 15 `chosen` and 1 `derived`
  (per robot: duck 66, NXT 48, EV3 base 47, Track3r 6, Spike3r 4). No `datasheet`, `real-measured` or
  `sim-measured` yet: no value has a record (step 3), and no ROBOT-DEFAULTS value is class 1 for a
  number in a block with `measured`. `chosen`:
  `slowest_mps`, `pivot_done_deg`, `yaw_gain`, `goal_tol_m`, `reached_m` and a seed, status code or
  count (the EV3 base's `pivot_first_deg` too: its text says so). The NXT's `locomotion` text no longer
  gives `yaw_gain`, `slowest_mps` or `pivot_done_deg` as derived; their rule is in its `why`. A block
  with no `measured` of its own (the duck's `footprint`, `looking`, most of the `tof8x8` entry) carries
  no `provenance`: RFC 4.1 asks for it in a block with `measured` only, and step 7's guard is where
  that is decided.
- Mission Control's calibration keep writes the kind of what it keeps, `real-measured` in the `real`
  variant and `sim-measured` in `sim` (`calibration.py`; `test_calibration_api.py`): without it a keep
  would write a profile the reader refuses.
- The converter, `scripts/convert_profiles_v4.py` (test: `libs/runfile/tests/test_convert_profiles_v4.py`,
  in `LIBS_TESTS`): a one-off, not a reader. Every number `assumed`, except what the calibration keep
  wrote (a `variants.<env>.localisation.odometry` whose `measured` is the keep's line: `scale` and
  `by_speed`, kind by the variant). Idempotent (a version 4 file is left as it is), all or nothing
  (every file converted and validated in memory first), a dry run by default, and it refuses a
  store it does not understand: a stray file or folder, a `current` that names no version, a file
  that is not JSON, not version 3 or 4, or that does not validate once converted. `--apply` copies
  the store to `<store>.before-v4` first and refuses if that copy exists. Delete it when every
  store is converted.
- The two other items of the branch: `scripts/check_notice_pins.py` (the duck's `NOTICE.md` against
  `robots/duck/sim/pollen-pins.json`, with its self-test, in `make lint`), and the "Before and after
  passes" section above, which now names the evaluations in the installation's data folder.
- ROBOT-DEFAULTS.md section 7 is marked superseded; ADR-0034 has a line for version 4.

**The operator's command for each store** (this machine: `~/.local/state/outpost/profiles`, empty on
2026-12-18; the Mac mini's: check it first, `ls` of `<its installation's state>/profiles/*`). From a
checkout at this step's commit or later, on the machine whose store it is:

```sh
cd libs/runfile && uv run --frozen python ../../scripts/convert_profiles_v4.py --store <state>/profiles          # a dry run: lists each file it would convert
uv run --frozen python ../../scripts/convert_profiles_v4.py --store <state>/profiles --apply  # converts; the store as it was is <state>/profiles.before-v4
```

Keep `profiles.before-v4` until the step has been green for a day. Run it before the deploy of this
step, not after: a version 3 file in the store is refused by the reader, naming version 4. A version's
checksum changes with its text, so an exported version's checksum no longer matches its old export.

## Step 3: calibration records

**Changes:** the record format (RFC 4.2); `robots/<robot>/calibration/real/` and `sim/`; `sim/`
records for the duck's values whose `measured` text holds value, stat, n, procedure and date (the
error-budget terms; the pivot's creep and the ToF pitch if their texts hold all five), their
`provenance` `sim-measured`; every other value stays `assumed`. Mission Control's calibration keep
(`apps/mission-control/src/mission_control/calibration.py`) writes `provenance` for the values it
keeps.

### Step 3: tests, written first

| Test | File | Asserts |
| --- | --- | --- |
| shape | `libs/runfile/tests/test_calibration_records.py` (to be created by step 3; in `LIBS_TESTS`) | each record has protocol, protocol_rev, date, by, robot, conditions, raw, values; each value value, stat, n, tolerance |
| names exist | same | each value a record names is a number in that robot's profile |
| kinds have records | same | each `real-measured` or `sim-measured` value has a record naming it, of the matching folder |
| LEGO battery | same | a LEGO robot's `real/` record has `battery_mv_start` and `battery_mv_end` |
| never read at run time | same | no file under `apps/*/src`, `libs/*/src`, `robots/*/src`, `robots/*/sim` or `scripts/` names a file of a `calibration/` folder (the folder literals, not Mission Control's `/calibration` routes); P5's reader `robots/duck/sim/probes/floor_fit.py` is the one exception until step 5, listed in the test and removed there |
| keep's kind | `apps/mission-control/tests/test_calibration_api.py` (exists) | after a keep, the stored version's `localisation.odometry` has `provenance` for `scale` and for the `by_speed` entry: `sim-measured` for a simulated robot, `real-measured` for a real one (fails: nothing is written today) |

**Validation:** `make test-libs test-robot ROBOT=duck test-mission-control`. No running code path
touched.

**Undo:** revert.

### Step 3: as built (2026-12-18)

Built on origin/main `8c51a289`, branch `rfc0044-step3`. No value changed (the resolved-values dump
of every robot, sim and real, minus `measured`, `why`, `provenance` and `profile_version`, is equal
before and after); no simulator was run.

- `robots/duck/calibration/sim/2026-12-03-observatory-clearance.json`: the one record. It names the
  three error-budget terms whose `measured` text holds value, stat, n, procedure and date
  (`error_budget.terms.plan_loss_m.value`, `normal_error_m` and `cross_track_m`: p95; n 192 runs,
  then 26,699 ticks twice; `observatory clearance`; 2026-12-03). Their `provenance` is `sim-measured`
  (`assumed` before). The record's fields the text does not hold are marked so: `by` says the text
  names no one, `tolerance` is null (no procedure sets one), `protocol_rev` is 1 (the first record of
  the procedure), and `raw` names baseline A's runs and the findings document, not a path. The
  profile texts are unchanged.
- Left `assumed` for an incomplete text: the pivot's `vx_mps` (the text has the creep, 0.27 m per
  turn, and one sample each at three speeds: no stat or n for -0.06, which its `why` took from a
  trial); the ToF `pitch_offset_deg` (a scan of 0 to 4 deg over 40 runs, 2.5 deg the smallest mean
  error: a fit, no stat of the value, and step 5's); `stand_turn.min_rad_s` (1.1 is 0.05 above the
  first rate that started 10 of 10: a rule on a sweep, no stat); the sim `joints.limits` (the text has
  what the runs saw, p99.9, and the limits are not those); the sim `odometry` and every sensor and
  guard value whose text says "not measured" or is a note. `min_passage_width_m` stays `derived`.
- `libs/runfile/tests/test_calibration_records.py` (in `LIBS_TESTS`): the shape, that each named value
  is a number of the robot's profile in the record's environment, that each `real-measured` or
  `sim-measured` value has a record in the matching folder, the LEGO battery fields (on fixtures: no
  `real/` record exists, nothing being measured on a real robot), and "never read at run time" by
  parsing each file (string constants, not docstrings, comments or Mission Control's routes). The
  plan's one exception, `robots/duck/sim/probes/floor_fit.py`, is listed; so is
  `scripts/check_profile_sources.py` (step 1's inventory, which scans `calibration/*.json` for
  constants and never runs with a robot): the plan did not know of it.
- Mission Control's calibration keep already wrote the kind (step 2: `real-measured` in the `real`
  variant, `sim-measured` in `sim`), so the plan's "fails: nothing is written today" no longer holds
  and no source changed. `test_calibration_api.py` gained the real variant with a table: `scale` and
  the table's entry both `real-measured`, `at_speed_mps` keeping its kind. It was seen failing against
  a keep that wrote `sim-measured` always.

## Step 4: the LEGO paths (P2, P3, P1's rest, P4, P9), one commit each

| Commit | Change | Tests written first (fail on the base) |
| --- | --- | --- |
| 4a odometry keys | `localisation.odometry.sprocket_diameter_m` and `track_width_m` in `robots/nxt-shooterbot/profile.json` and `robots/ev3-base/profile.json`, at the numbers the simulator measures (RFC section 11, decision 3), with `provenance` and a record in `calibration/sim/`; the recorder (`libs/runfile/src/runfile/adapters/nxt.py`) and the Observatory import (`apps/observatory/src/observatory/cli.py`) read them; the host service passes none (`libs/simhost/src/outpost_host/host.py` loses the `connector` geometry); the gate config's `odom_*` keys (`robots/nxt-shooterbot/src/outpost_brick/config.py`) are refused | `libs/simhost/tests/test_nxt_connector.py` (exists; `make test-host`): perturb the profile's `track_width_m`, the connector's odometry follows; a host `connector` block naming the geometry is refused. `apps/observatory/tests/test_nxt.py` (exists): the geometry comes from the profile, a config naming `odom_*` is refused. `libs/mujoco/tests/test_mj_odometry.py` (exists; `make test-mujoco`): `MjWorld.track_geometry` equals the record, and the profile's key, within the record's tolerance |
| 4b lego-connect | `libs/legoconnect/src/outpost_connect/settings.py` reads the profile in the robot's variant (`runfile.registry.variant`), not the base raw; `--odom-sprocket-diameter-m` and `--odom-track-width-m` removed from `cli.py` | `libs/legoconnect/tests/test_settings_profile.py` (to be created by step 4; in `LIBS_TESTS`): a copy of the profile whose `variants.sim` changes `cruise_mps` to 0.21 gives the connector 0.21 in `sim` and the base's in `real` (fails: it reads the base); each removed flag is a usage error (the weak check, beside the perturbation) |
| 4c adapters | `LegoAdapter` (`apps/mission-control/src/mission_control/lego.py`) loses the factsheet fallback: a LEGO robot whose profile lacks `cruise_mps` or `yaw_max_rad_s` is refused, naming what is missing (the Track3r already is, with its profile's reason). The LEGO robot files in `apps/mission-control/tests/test_adapter_contract.py` and `test_robotfile.py` stop carrying `physicalParameters` for the LEGO adapter | `apps/mission-control/tests/test_nxt_adapter.py`, `test_ev3_adapter.py`, `test_nxt_registered.py` (exist): a profile without `cruise_mps` and a factsheet with `maximumSpeed` is refused (fails: the factsheet is used); the Track3r is refused; the perturbation of `yaw_max_rad_s` (exists in `test_nxt_registered.py`) stays green. The real NXT's 1.85 is already held there |
| 4d simulated worlds | `WorldParams.from_profile(profile)` (to be created by step 4d, in `libs/mujoco/src/outpost_mujoco/world.py`): the cone, the range, the body radius and, for the NXT, the speed and the mount come from the merged profile; the NXT's gate (`robots/nxt-shooterbot/src/outpost_brick/web.py`) and the EV3 gate (`apps/ev3-gate/ev3_sim_mujoco.py`) build it from their profile; `--sim-params`, its `REMOVED` note in `world.py` and the sentence in `apps/nxt-web/README.md` go; `us_rays`, `step_s` and `tacho_deg_s_per_power` stay | `libs/mujoco/tests/test_mj_world.py` (exists; `make test-mujoco`): a copy of the NXT's profile with `sensors.ultrasonic.fov_deg` 25, the world built the way the gate builds it, has a ray fan spanning 25 (fails: `from_profile` is missing; a test that builds `WorldParams(us_cone_deg=25)` directly passes today and proves nothing). `robots/nxt-shooterbot/tests/test_sim_mujoco.py` and `apps/ev3-gate/tests/test_sim_mujoco.py` (exist; `make test-gate`): the gate started on the copy follows it; `--sim-params` is refused. The EV3 base's `robot.xml` speed (`no_load_rad_s` and the wheel) and its `ultrasonic` site equal the profile's `cruise_mps` and mount |
| 4e gate constants | tests only: each gate's stop constant equals its profile's `emergency_mm` | `apps/ev3-gate/tests/test_constants.py` (exists): `MIN_RANGE_CM` times 10 equals `emergency_mm` of `ev3-base` and `ev3-track3r`; `robots/nxt-shooterbot/tests/test_deadman.py` (exists): `MIN_CM` times 10 equals the NXT's, and `apps/nxt-web/programs/robotd.nxc`'s `MIN_CM` read as text equals it. Pass today (equal today; stated) |

**Validation:** `make test-libs test-mujoco test-host test-mission-control test-runner-sim`,
`make test-gate`, `make test-gate ROBOT=ev3-base`, `make test-robot ROBOT=nxt-shooterbot`, `make
test-robot ROBOT=ev3-base`, `make check-boundaries`; the resolved-values dump equal before and
after for the simulated robots; `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` and `ROBOT=ev3-base
ENV=mujoco` (not in CI); the pass of the LEGO items (below). 4a is the one place a real robot's
number could move (the gate config's geometry against the profile's): its commit says whether a
real brick's number differs; per RFC section 11, decision 3, it then keeps its own number in a
per-machine version, and the repo's value does not change. Writing that per-machine version, and
reading the real brick's `config.json` to find the difference, are the operator's (AGENTS.md rule
6): an agent proposes the number, the operator writes it.

**Undo:** revert per commit; 4a and 4b go together if 4b is reverted (the connector needs the
geometry from somewhere).

### Step 4: as built (2026-12-18)

Built on origin/main `95494408`, branch `rfc0044-step4`; commits 4a `1783430d`, 4b `2b29fc2f`, 4c
`23f6f8de`, 4d `20ed5d07`, 4e `475a64da`, then the two CAT-5 commits (`fb1f58f2` for
`nxt-shooterbot`, `12847c99` for `ev3-base`) and this note. Each of 4a to 4d had its tests written
first and seen failing on the commit before it (the commit messages quote the failures); 4e is
equal-today and was not red-first, as stated above.

- **The values.** The resolved-values dump (every leaf of every robot, sim and real, minus
  `measured`, `why`, `provenance` and `profile_version`) before and after each commit: 4a added
  eight leaves and changed none (`localisation.odometry.sprocket_diameter_m` and `track_width_m` of
  `nxt-shooterbot` and `ev3-base`, in sim and real); 4b to 4e left the dump equal to 4a's. The
  numbers are what `MjWorld.track_geometry` measured, to the digit (NXT 0.03819718634205488 and
  0.15986157215339955; EV3 base 0.056002 and 0.11389471044356042), so no run's odometry moved.
- **The sprocket is `sim-measured`, not `datasheet`** (a deviation from RFC 4.5): the NXT's
  0.0382 m is what 0.3 m/s and 9 degrees of tacho per second per percent imply, the model's two
  assumed numbers, not a sprocket read off a datasheet. The records are
  `robots/<robot>/calibration/sim/2026-12-18-mujoco-track-geometry.json` (protocol
  `mujoco-track-geometry`, tolerance 0.0005 m); `test_mj_odometry.py` re-measures the world against
  them.
- **4a and a real brick.** No number to propose: the repo holds no real brick's geometry (the gate
  config's `odom_*` defaulted to unset, the two real recordings were made with none). What 4a
  changes for a real NXT: its recordings now get a pose from the profile's inherited sim-measured
  geometry where they had none, and a brick `config.json` whose `odom_*` are numbers is refused at
  the gate's start. Whether the operator's brick has numbers there was not read (rule 6); if it
  does, they go into a per-machine profile version, written by the operator, before this is
  deployed to that machine.
- **The simulated worlds (4d).** The effective `WorldParams` before (the defaults the gates used)
  and after (`from_profile`): none moved for the NXT. For the EV3 base `speed_m_s` (0.3 to 0.497)
  and `us_forward_m` (0.10 to 0.08609) moved but are not read (the model's `no_load_rad_s` and its
  `ultrasonic` site decide, and a test holds them equal to the profile's: top speed 0.4984 against
  0.497, within 1 percent); `body_radius_m` (0.10 to 0.11) and `body_height_m` (0.12 to 0.115)
  are read by the start-pose check only. The pass below was run because of those two.
- **Tests start a gate on the profile they name.** This machine's installation registers the main
  checkout's robots, whose `registration.json` this tree refuses (`status` is required), so a gate
  that took "its own profile on this machine" in a test failed. The tests that start a gate pass
  `--profile`, and the host service hands the gate the connector's profile file; a test must not
  read the machine's installation (as Mission Control's tests already do not).
- **P10 has no LEGO line** (the inventory's ten are the duck's, Mission Control's sites and the
  format's defaults): the plan's "LEGO lines of P10" are none, and no 4f was made.
- **The inventory:** five A lines closed (see its step 4 section); A=21 to 16.

**The pass of the LEGO items** (`outpost-runner evaluation run profile-check --only nxt-ch1 ...
ev3-gap`, under `outpost-host lock`, into the installation's data folder), arm `475a64da`, against
reference B `20261217-233413-rfc-0044-reference-2-main-6309ac75-2026-12-17`:

- `20261218-231144-rfc-0044-step4-lego` (load 5.08 at the start): every item but `ev3-ch2`. All six
  seeds of `ev3-ch2` were set aside for load (peak 9.62: other projects on this machine, not the
  lab's processes); their verdicts under load were pass, for reading only.
- `20261218-232953-rfc-0044-step4-lego-ev3-ch2` (load 6.64 at the start; the tree had two
  changed docs files): `ev3-ch2` alone, rerun.

| item | band | passed B (reference) | passed after | difference | within band |
| --- | ---: | ---: | ---: | ---: | --- |
| nxt-ch1 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| nxt-ch2 | 1 | 5 of 6 | 5 of 6 | 0 | yes (seed 4 fails in both) |
| nxt-ch3 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| nxt-ch4 | 1 | 6 of 6 | 6 of 6 | 0 | yes (seeds 4 and 5 thin in both) |
| nxt-ch5 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| nxt-gap | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| ev3-ch1 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| ev3-ch2 | 1 | 6 of 6 | 6 of 6 (the rerun) | 0 | yes |
| ev3-ch3 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| ev3-ch4 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| ev3-ch5 | 1 | 6 of 6 | 6 of 6 | 0 | yes |
| ev3-gap | 1 | 6 of 6 | 6 of 6 | 0 | yes |

No item is outside its band and no seed's verdict differs. The two comparisons exit 1 for what
they did not hold: the duck's five items (not played, by the brief), `ev3-ch2` in the first (set
aside for load) and the other eleven items in the second (not played again). The median errors
moved by under 0.04 m (`nxt-gap` 0.127 to 0.093, `nxt-ch2` 0.097 to 0.123, `ev3-ch1` 0.048 to
0.046). The load peaks of the passes (5 to 9.6) are higher than the reference's (1 to 2): the
error medians are read with that in mind. Not covered: the duck's items; `nxt-ch2` seed 4 (fails
in both passes, as before); any run on a machine with other work absent.

**CAT-5.** `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco VERIFY=1` and `ROBOT=ev3-base`:
every stage PASS; the verified blocks are rewritten on `475a64da` and `fb1f58f2`, both ancestors
of the head. The run needs a clean tree: the docs of this note were set aside for it.

## Step 5: the duck's `calibration/sim.json` (P5)

**Changes:** `robots/duck/sim/probes/floor_fit.py`, `robots/duck/tests/test_cliff.py`,
`robots/duck/tests/test_profile.py` and `robots/duck/tests/test_forget_replay.py` read the merged
sim profile (`duck.profile.load("sim")`); `robots/duck/calibration/sim.json` is removed; step 3's
exception list loses `floor_fit.py`. `test_forget_replay.py`'s `HFOV` and `RANGE` become reads of
`sensors.camera`, and the guard's alias table names them (a grep catches a copy, a perturbation
test does not).

**Tests, written first:** `robots/duck/tests/test_cliff.py`: the simulated sensor's mount follows
a copy of the sim profile with another ToF pitch (fails: the test reads the file);
`robots/duck/tests/test_profile.py`: `robots/duck/calibration/sim.json` does not exist (fails
today); `libs/runfile/tests/test_calibration_records.py`'s exception list is empty.

**Validation:** `make test-robot ROBOT=duck`; the resolved-values dump equal; the pass of the duck's
items (below).

**Undo:** revert.

### Step 5: as built (2026-12-19)

Built on origin/main `aef0a19a`, branch `rfc0044-step5`; commits 5a `4d837de5` (`calibration/sim.json`
removed, its readers on the merged sim profile), 5b `23be3341` (the duck's recovery reads the
profile's arc clearance, P10), 5c `797bec1d` (the two probes, P10), the inventory's closed lines
`bc17f3b3` and this note. Each of 5a to 5c had its tests written first and seen failing on the
commit before it (the commit messages quote the failures). Two things the plan did not name:
`libs/runfile/tests/test_profile_texts.py` counted the flat calibration files and needed a profile
count instead (5a), and the recovery change touched `navcore` (the `Recovery` protocol's
`ARC_CLEAR_MM` is gone and `choose` takes `arc_clear_mm`, which the navigator already held).

- **The values.** The resolved-values dump (every leaf of every robot, sim and real, minus
  `runfile.catalogstatus.NOT_VALUES`, 976 leaves) before the first commit and after 5a and after 5c:
  identical. No value moved, the duck's included.
- **The inventory:** thirteen lines closed (the ten P5 lines and three P10 lines of the duck); the
  checker reads A=16 B=8 C=39. Not done, and why, in the inventory's step 5 section: Mission
  Control's `sites.py`, the Observatory's `VALID_STATUS` and the runner's `TOF_RANGE_M` (P10), which
  have no robot of their own to read a profile from.
- **Gates.** `make ci-fast` was run in its parts: lint (with `check-boundaries`), test-deploy,
  test-makefile, test-libs, test-sensor, test-workshop, test-connect, test-host, test-web,
  test-mujoco, test-gate, test-observatory, test-runner-sim, `test-robot` for the NXT and the duck
  and `test-gate ROBOT=ev3-base`: every one EXIT=0. `test-mission-control` had one failure,
  `test_sim_first.py`, a 15-second request timeout with the machine's load at 17; it passes alone
  (EXIT=0). The first runs of `test-connect` failed for a worktree with no LEGO meshes (the
  ignored folders were copied in), not for a change.

**The pass of the duck's items: incomplete.** The arm was `bc17f3b3`, against reference B
`20261217-233413-rfc-0044-reference-2-main-6309ac75-2026-12-17`. The operator's duck was down from
09:05 to 10:19 (`outpost-host down duck`, then `up duck pollen`; it read up in pollen on
127.0.0.1:8050 before and after). The machine's load was 7 to 18 from other projects for most of
it, so most seeds were set aside:

| item | band | passed B | passed after | difference | load peak | evaluation |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| duck-ch1 | 2 | 10 of 10 (the rerun) | no verdict, 10 set aside for load | - | 10.18 | `20261219-090539-rfc-0044-step-5-duck` |
| duck-ch2 | 2 | 10 of 10 | 10 of 10 | 0 | 6.8 | same |
| duck-ch3 | 2 | 10 of 10 | no verdict, 10 set aside for load | - | 18.29 | same |
| duck-ch4 | 2 | 10 of 10 | 10 of 10 (the rerun) | 0 | 7.33 | `20261219-095629-rfc-0044-step-5-duck-ch4-rerun` |
| duck-ch5 | 2 | 8 of 10 | no verdict, 10 set aside for load | - | 10.96 | same as the first |

`duck-ch2` and `duck-ch4` are within their band (median errors 0.107 to 0.101 m and 0.107 to 0.124
m; largest 0.157 to 0.134 m and 0.173 to 0.231 m). `duck-ch1`, `duck-ch3` and `duck-ch5` have no
verdict in that first evaluation: its rerun
(`20261219-100624-rfc-0044-step-5-duck-ch1-ch3-ch5-rerun`, state `interrupted`) was stopped at
10:18 with no verdict in it.

**The later windows (the operator's go: "don't stop anything, don't skip anything").** The duck was
down again 11:19 to 12:05, 12:43 to 13:00 and 13:07 to 13:26, read up in pollen after each.

- `duck-ch3`: 10 of 10, load peak 6.21, `20261219-111921-rfc-0044-step-5-duck-round-1` (arm
  `e122b612`): within its band. `duck-ch1` and `duck-ch5` were set aside again there.
- `duck-ch1` and `duck-ch5` with the load limit raised to 16 (`--load-max 16`, the coordinator's
  proposal, the operator's go), arm `a3847b01`, `20261219-124336-rfc-0044-step-5-duck-window-4-load-max-16-round-1`:
  `duck-ch1` 8 of 10 (peak 11.11), `duck-ch5` 6 of 10 (peak 8.13). Both are at the edge of their
  band of 2; seeds 1 and 2 of `duck-ch1` and 1 and 3 of `duck-ch5` passed in B and failed here, each
  `stopped_by_guardrail` at a real-time factor of 1.0.
- **The control:** the same two items on main's code (`aef0a19a`, step 5's base) right after,
  `20261219-130715-rfc-0044-step-5-a-b-main`: `duck-ch1` 4 of 10 at peak 15.1, all six failures
  `stopped_by_guardrail` at a real-time factor of 1.0; `duck-ch5` set aside (peak 25.0), and step
  5's side of the A/B refused to start at load 25.

**The reading.** Main's own code loses more `duck-ch1` seeds under load than step 5's, with the same
failure, so the flips are the machine's load, not step 5's change (which is, by reading, the same
number in every running path: `ARC_CLEAR_MM` 300 and `locomotion.arc.clear_mm` 300). The
less favourable part stays open: `duck-ch1` and `duck-ch5` have not been read under the limit of 8
(a limit dropped 2026-12-20), so they are within band only as read under load. The runs at
limit 16 also show a real-time factor of 1.0 does not mean the navigator kept up (OPEN-ITEMS); the
load limit is gone since 2026-12-20 and the lag guard decides. `duck-ch1` and `duck-ch5` are to be
read again, with the lag guard, with step 6's evaluation; the duck's pollen environment is
verified (CAT-5, `robots/duck/verified-pollen.json`, on `e122b612`).

**CAT-5.** No value moved, so the merged profile's checksum is the same and `duck`'s `pollen` block
(draft) stays draft; nothing was verified. `make test-core-path ROBOT=duck ENV=pollen VERIFY=1` was
tried at the end of the window and stopped at its first stage (`OUTPOST_POLLEN_DIR` was not set in
the window's script); it is not run. Undone: the duck's `pollen` verification waits for a window.

## Step 6: learned policies (P6 to P8), in two parts

### Step 6a: additive, nothing removed

- `libs/runfile/src/runfile/installation.py`: `models` in `KEYS`; the model folder holds
  `<sha256>.onnx` and `<sha256>.onnx.json`.
- `outpost-runner model import PATH` (to be created by step 6a; the draft's `duck-model` is
  forbidden by ADR-0041 decision 2; RFC section 11, decision 7): checks the checksum, writes the record
  (RFC 4.3), copies both in. For the models trained so far, the record's numbers are today's
  constants in `robots/duck/src/duck/plugins/learned.py` (they were trained with them),
  `trained_on` empty.
- The runner reads `models` and hands the folder to the navigator as `--models DIR`
  (`libs/runner/src/outpost_runner/remote.py`, `navapi.py`; `robots/duck/src/duck/nav/controller_args.py`
  and `libs/navcore/src/navcore/generic_payload.py` take it). The navigator's environment still
  holds no installation (`NOT_INHERITED`).
- `learned.py` reads the record when there is one, the constants otherwise; a record missing a
  field is refused. The controller's options come from `models.local_controller.options` when the
  profile has them.

### Step 6b: the flags go

- `--profile-version N` on `outpost-runner referee`, `challenge` and `evaluation run`
  (`--profile-version R=N` as in RFC-0045 section 4.8): the file is `<store>/<robot>/N.json`
  (`runfile.profilestore.Store.path`), `current` untouched, the evaluator and the navigator reading
  one file. A command that writes a candidate version into the store, `outpost-runner profile
  candidate` (to be created by step 6b; RFC section 11, decision 7), with the shape of RFC 4.4's
  `variants.sim`.
- `--local-controller`, `--model`, `--model-rate`, `--lateral`, `--floor` and `--pivot` removed
  from the navigator and the runner; `learned.py`'s constants and `RATES` go. This step waits for
  robotics-evals and microduck-nav to name stored versions (RFC section 11, decision 6).
- `--depth-impairment SEED`: *replaced by the operator's decision of 2026-12-20 ("Seed per run",
  RFC-0044 section 11, "Amendment, 2026-12-20"): the flag stays a per-run seed that turns the
  impairment on, and neither rule below is built.* Before it: the seed only; a usage error when the
  profile's impairment is not `enabled`. `outpost-runner scenarios export` takes the seed only, and
  a frozen item whose `sensor.impairment` disagrees with the profile's `enabled` is refused when
  played.
- Validation of a profile naming a model: if the record's `trained_on.values` differ from the
  profile, it reports the model as trained on other values.

### Step 6: tests, written first

| Test | File | Asserts |
| --- | --- | --- |
| record loads | `robots/duck/tests/test_model_check.py` (exists) | the controller built from a record has the record's limits, slew, ages, pose (perturb one: it follows) |
| record refused | same | a record missing `floor_validity_m` is refused |
| by checksum | same | the profile's sha256 finds the file in the folder; a missing file is refused, naming the folder |
| the folder | `libs/runner/tests/test_models_folder.py` (to be created by step 6a; in `LIBS_TESTS`) | the command the runner builds for the navigator holds `--models` with the installation's folder, and its environment still lacks `OUTPOST_INSTALLATION` |
| import | `libs/runner/tests/test_model_import.py` (to be created by step 6a) | a file whose checksum is not its name is refused; the record written for an existing model equals `learned.py`'s constants |
| installation | `libs/runfile/tests/test_installation.py` (exists) | `models` is a key; a value that is not a folder is refused |
| options | `robots/duck/tests/test_local_controller.py` (exists) | `options.lateral` true in the profile turns the lateral command on |
| parity | same | the existing observation-parity fixtures pass unchanged |
| flags gone (6b) | `robots/duck/tests/test_navigator_construction.py`, `libs/runner/tests/test_remote_contract.py` (exist) | each removed flag is a usage error in the navigator and the runner (the weak check) |
| candidate (6b) | `libs/runner/tests/test_profile_source.py` (exists) | a run given `--profile-version N` naming `learned@<sha8>` in `variants.sim` loads that model, the run's profile checksum is that version's, and the store's `current` is unchanged |
| impairment (6b) | `libs/runner/tests` (a new file, `test_impairment_enabled.py`, to be created by step 6b) | `--depth-impairment 3` with `enabled` false is a usage error; with `enabled` true, seed 3 is used |
| frozen items (6b) | `libs/runner/tests/test_scenarios.py` (exists) | an item whose `sensor.impairment` disagrees with the profile's `enabled` is refused; the export takes the seed only |
| trained on | `libs/runfile/tests` (a new file, `test_trained_on.py`, to be created by step 6a) | a record whose `trained_on.values` differs from the profile is reported |

**Validation:** `make test-robot ROBOT=duck`, `make test-libs`; one recorded learned run replayed
through the old controller (flags, a worktree at the base) and the new (profile version), the
per-tick commands equal; the candidate's before is a `challenge-batch` on the base worktree with
the flags, its after the same challenges and seeds with `--profile-version` (a pass cannot carry
the flags); the pass of the duck's items on the unchanged profile (below).

**Undo:** revert; the model folder and imported files are left in place (nothing else reads them).
Step 6b's flags are restored by the revert; the stored candidate versions stay.

### Step 6a: as built (2026-12-19)

Built on origin/main `04aa31ac`, branch `rfc0044-step6a`; three commits, each with its tests written
first and seen failing on the commit before it (the messages quote the failures): 1 of 3 `0b3af543`
(the installation's `models` key, `runfile.modelrecord`), 2 of 3 `dbaca0bd` (the duck's controller),
3 of 3 `fdfd3d1a` (`outpost-runner model import`, `--models`). Step 6b is not touched: the six flags,
`learned.py`'s constants and `RATES` are all still there. No simulator was run and none was needed:
no value moved, and with no record the controller runs on the constants it ran on.

- **The installation.** `models` is a key (`installation.py`): a folder, a file there is refused, a
  missing folder is not (the navigator names it when it looks for a model). To use a models folder
  the operator adds one line to their installation, for example
  `"models": "~/.local/state/outpost/models"`. Nothing under `~/.config/outpost` was edited; the
  tests write their own installations.
- **The record** (`libs/runfile/src/runfile/modelrecord.py`, stdlib only): RFC 4.3's fields exactly;
  a missing or unknown field, a lateral limit that `residual.limits[1]` does not repeat, or a pose
  that lacks a joint is refused. A sidecar is a *record* when it holds any of `residual`,
  `floor_validity_m`, `default_pose`, `trained_on`; the bare sidecar of `outpost-runner model declare`
  is not one, so a model loaded by `--model` with such a sidecar behaves as before. The models
  trained so far get a record from today's constants (`modelrecord.for_model`), `trained_on` empty;
  `robots/duck/tests/test_model_check.py` holds those numbers equal to `learned.py`'s.
- **The folder** is `<sha256>.onnx` and `<sha256>.onnx.json`. `outpost-runner model import
  <sha256>.onnx [--installation FILE]` refuses a file whose checksum is not its name, a sidecar
  naming another sha256, a sidecar without `robot`, `layer`, `policy_step_s` or `lateral_limit`, and
  an installation with no `models`; nothing is written then. It cannot read the rates from ONNX
  metadata (the runner has no onnx reader and no new dependency was added): a model whose rates are
  only in its metadata needs them added to its sidecar first.
- **The runner and the navigator.** The referee's `NavRunner` and a course's `Remote` (for the
  robot's own navigator, as `--profile`) read the installation's `models` and pass `--models DIR`;
  the navigator's environment still lacks `OUTPOST_INSTALLATION` (`test_models_folder.py` checks
  both). `controller_args` (the duck's navigator and payload), `navcore.generic` and
  `navcore.generic_payload` take it; the last two ignore it. A folder alone (`{"models": DIR}`) is
  the navigator's setting for the profile's own controller, not an override, so the real duck is not
  refused for being handed one. A profile naming `learned@<sha8>` with a folder loads
  `<sha256>.onnx` from it, record required, the checksum checked against the file as before.
- **The controller** (`learned.py`): the limits, slew, age, lateral ratio, floor depth and pose come
  from the record when there is one; the ONNX metadata, when it names a rate, must agree with it. The
  profile's `models.local_controller.options` turn `lateral`, `floor` and `pivot` on (the flag of the
  same name too). A record whose `trained_on.values` differ from the profile is reported in the run's
  `local_controller.model.trained_on_other_values` (`modelrecord.trained_on_report`); validation of
  the profile itself is 6b's (RFC section 4.3 and the plan's 6b list).
- **The values.** The resolved-values dump (every leaf of every robot, sim and real, minus
  `runfile.catalogstatus.NOT_VALUES`, 974 leaves; the Track3r and the Spike3r have no `sim`
  variant) before the first commit and after the last: byte-identical (`cmp`). The controller's
  numbers with no record are held equal to today's constants by `test_local_controller.py` (literals).
- **The inventory:** no line closed (A=16 B=8 C=39 before and after); two lines of
  `controller_args.py` moved (10 and 13 to 12 and 17) and the inventory's two rows follow.
- **What the comparison needed:** no pass, because nothing a run does changed; the first pass that
  needs the new path is 6b's candidate run. No model is named in the repo or the data folder; none
  was imported.
- **Not done:** a recorded learned run replayed through the old and the new controller (the plan's
  6a validation names it for 6b's flags; with no record the code path is the old one, and with a
  record of today's numbers the tests compare the controller's numbers, not a replay); the
  Mac mini's installation; any real model's import.

### Step 6b, additive half: as built (2026-12-20)

Built on origin/main `94c5af55` (the runs below), rebased onto `20087c20` (no load limit), branch
`rfc0044-6b-additive`. Nothing is removed: the six flags,
`--model-rate` and `learned.py`'s constants are all still there. What is not built, and why:

- **The ten flags' removal** waits, as decided (section 11, decision 6), for robotics-evals and
  microduck-nav to name stored versions. `scripts/profile_sources.allow.json` still holds ten
  `tracked` entries.
- **`outpost-runner profile candidate`** was stopped on the choices RFC 4.4 leaves open, and the
  operator decided them on 2026-12-20, taking all four recommendations: a candidate changes only a
  model and its options; it is made from a named stored version (`--from N`); what changed, and
  from what, is a sidecar `N.candidate.json` in the store folder; a changed value's provenance is
  `chosen`. It is built (below).

What is built:

- **`runfile.registry`**: `profile_version_file(robot, N, inst)` (the file
  `<state>/profiles/<robot>/N.json`, refused when the installation names no `state`, the version is
  absent, or the file is not a valid profile; `current` is not read) and `pin_profile_version`,
  after which `profile_source` and `profile_file` of this process give that file. Unpinned, both
  are the code they were.
- **`outpost-runner referee` and `challenge`** take `--profile-version N` or `R=N`
  (`robots.add_profile_version_arg`, `robots.pin_profile_version`, before anything resolves the
  profile; a version that cannot be used exits naming the file). The navigator is handed the file
  (`--profile`), the evaluator reads the same one, and the run's `evaluator_profile` holds its
  path, version number and sha256. A course brings the robot up with `profile_version`
  (`hostsession.Session`), so the connector starts on the same file; the host service starts the
  referee it brings up with `--profile-version` (`drivers._referee_version_args`).
  `/environments` names the version an `up` runs (`profile_version`, null for the library
  profile); a course (`Session.up`, `restart`) and the referee refuse a robot already up on
  another one, naming both (`hostsession.version_mismatch`), so a record never names a version
  the robot is not running.
- **`outpost-runner evaluation run`** takes `--profile-version R=N` (repeatable; `N` alone for a
  one-robot dataset): the version is checked in this machine's store, copied into the arm's private
  store (`stage_versions`, no `current` there), passed to the course's children and to a goal
  item's `up`, and `evaluation.json`'s `profiles` name it.
- **`outpost-runner profile candidate --robot R --from N --model SHA256 [--option lateral|floor|pivot]`**
  (`outpost_runner/profile_cmd.py`; `Store.save_candidate`, `candidate_path`, `candidate`): the next
  version of R's store, made from version N, whose `variants.sim` lists every interface with
  `learned@<sha8>` for the local controller and `models.local_controller` holding the sha256 and the
  three options (those not given are off); the base blocks are the version it came from. The model must
  be imported: its file (checksum equal to its name) and its record, for this robot's `local_controller`,
  are in the installation's models folder. The sidecar `N.candidate.json` holds `from`, `from_checksum`,
  the candidate's `checksum` and `changes` (`path`, `from`, `to`, `provenance: chosen`). `current` and
  `robots/<robot>/profile.json` are not touched; a candidate that changes nothing is refused. The
  sidecar is not a version (`Store.versions` reads digit names only).
- **Not a robot value:** `--profile-version` is two `not_a_value` entries of the allow-list (the
  checker matches the profile's `profile_version`).

Tests written first and seen failing on the base: `libs/runner/tests/test_profile_version.py`
(`AttributeError: module 'runfile.registry' has no attribute 'profile_version_file'`),
`libs/simhost/tests/test_referee_version.py` (`no attribute '_referee_version_args'`);
`test_service.py` gained the referee's command with and without a version.

**Unchanged without the flag.** `make test-evaluation ROBOT=nxt-shooterbot LOAD_MAX=25` (MuJoCo;
the machine's load was 13 to 18, so a smoke run, over the usual limit of 8), the base `94c5af55`
against the branch: the profile checksum `sha256:fee556cb...470ee`, version `null`, the build id's
parts (`ctrl@rules@1+walker@unknown+sim@unknown+tof@off-s0`) and the verdict (pass) are the same;
the final error (0.098 and 0.116 on the base, 0.124 on the branch) varies between two runs of one
commit. With `EVAL_ARGS=--library-profile-version` (the library profile copied into a scratch store
as version 1, `--profile-version nxt-shooterbot=1`): the record names version 1 and the same
checksum, verdict pass, `current` still 1. The NXT's door-gap goal item, which brings the referee
up through the host service, did the same (4 runs with the flag, 2 without, pass each time); one of
the four left a navigator process holding the private host's folder (`PRIVATE HOST: processes
left`, killed by its pid), the next two did not, and its cause is not established. The duck's
`duck-ch1` was not run: Pollen's simulator was not run beside the operator's, and the load was over
13.

## Step 7: the guard lands

**Changes:** `scripts/check_profile_sources.py` in `make lint` (so in `ci-fast`), exit 1 on a
finding that the reviewed allow-list `scripts/profile_sources.allow.json` does not name (amended
2026-12-19 by the operator, RFC-0044 decision 20), with its self-test run beside it as
`scripts/test_check_test_tmp.py` is.

**Tests:** its self-test; run on the repo, it reports nothing unlisted. RFC-0044 closes when no
entry of the allow-list is `tracked`, not when step 7 lands (amended 2026-12-19 by the operator).

**Validation:** `make ci-fast`; CI green on the pushed commit.

### Step 6b: as built (2026-12-20)

Built on main from `a57a26ef` (branch `rfc0044-6b-flags`).

- **The flags.** `--local-controller`, `--model`, `--model-rate`, `--lateral`, `--floor` and
  `--pivot` are gone from the duck's navigator server and payload (`controller_args.py` keeps only
  `--models`), the generic payload, and `outpost-runner challenge`, `explore` and `referee`
  (`remote.py`'s `add_controller_args`, `controller_setting`, `controller_options` and
  `refuse_controller_unless_sim` are gone). The three navigator parsers set `allow_abbrev=False`:
  argparse otherwise reads a stale `--model PATH` as `--models PATH`, which the first run of the
  new test caught.
- **The controller.** `Learned(profile, model, tick_s)`: the model must have its record and the
  profile must name it by sha256 (a profile naming `rules@1` takes none); the options are the
  profile's `models.local_controller.options` only. `learned.py`'s `RATES`, `LIMITS`, `SLEW`,
  `MAX_AGE_S`, `LATERAL_RATIO`, `FLOOR_VALIDITY_M`, `DEFAULT_POSE` and `MODEL_STEP_S` are gone; the
  numbers live in `runfile.modelrecord` (what `model import` writes) and in each record.
- **A bug the step fixed.** The run's build id named the controller from the flag
  (`runfile.build.controller(setting)`), so a run on a version naming a model was recorded
  `rules@1`. `build.controller(profile)` now reads the profile, options included
  (`libs/runner/tests/test_build_record.py` failed on the old code: `ctrl` `rules@1`).
- **The impairment** (the operator's "Seed per run"): `--depth-impairment` unchanged in behaviour;
  its six guard entries are `not_a_value`. `tracked_max` is 0; `local_controller` and `model_rate`
  are denied names in `scripts/check_profile_sources.py`.
- **Tests:** `libs/runner/tests/test_flags_gone.py` (new, in `LIBS_TESTS`; failed on the old
  code: each of the six programs listed the flags), `test_build_record.py`,
  `robots/duck/tests/test_local_controller.py` and `test_model_check.py` (every model has a record;
  the old CLI paths are usage errors, `duck-payload --model` exits 2),
  `libs/runfile/tests/test_build.py`, `libs/navcore/tests/test_plugin_load.py`, `libs/runner/tests/test_navapi_end.py`.
  `make test-robot ROBOT=duck` and `make test-libs`: PASS.
- **The comparison (the controller).** No learned run is in the data folder, so the plan's replay of
  a recorded run was not possible. In its place: M2a's `model_1499.onnx` (sha256 `ec17cd32...`), 300
  constructed ticks (seeded frames, statuses, bodies, pivot, walk and idle requests) under five
  option sets (none, lateral, floor, pivot, all three), through the base worktree's controller built
  from the flags (`--model-rate 50`) and this branch's built from a record and a profile naming it:
  the 1500 lines (command and decision per tick) are byte-identical (`cmp`). The ticks' decisions:
  model 685, pivot 420, idle 395; no brake tick.
- **The comparison (the duck's items, rules@1).** `evaluation run profile-check --only
  duck-ch1,...,duck-ch5`, 10 seeds each, the base worktree (`a57a26ef`, evaluation
  `20261220-201602-rfc0044-6b-base`) and the branch (`32ac1fa0`, `20261220-205954-rfc0044-6b-6b-flags`),
  the operator's duck down and up between (20:16 to 21:46). Base 50 of 50 passed; branch 47
  passed, 2 failed, 1 no verdict; `evaluation compare`: "BAND CHECK: every item within its band"
  (band 2). The three: ch1 seed 2 no verdict (the state 3.12 s old, load peak 10.7); ch3 seed 3
  stalled, "walking without moving" (load peak 14.8); ch5 seed 2 refused, "no room to turn (0.16 m
  to an obstacle)" (load peak 3.4). Each kind is in earlier evaluations of the unchanged rules@1
  code (ch5's refusal at 0.15 to 0.17 m five times, last in `20261220-165038-lag-guard-reread`
  seed 10; the stall in `20261219-111921` ch1 seed 9), and the branch changes nothing on the
  rules@1 path. Each arm's runs read its own checkout's profile (`evaluator_profile.path`, the same
  checksum); the build's `brain` is the evaluator's checkout (`133828051aaf`) in both, by RFC-0045
  Amendment 1, so it does not tell the arms apart.
- **Not done:** a learned challenge batch through `--profile-version` (no model is imported in the
  operator's installation, and the store is the operator's); the Mac mini.

### Step 7: as built (2026-12-19)

Built on origin/main `ae2a837a`, branch `rfc0044-step7`. The checker now fails (exit 1) on an
unlisted finding, a stale entry, an empty reason or an unknown class, a duplicate entry, a
`held_equal` entry whose `test` file lacks the name, a `tracked` entry with no `closes`, and more
`tracked` entries than the file's `tracked_max`; `--report` keeps the old output. `make lint` runs it
on the repo beside its self-test. The self-test's guard cases were written first and failed on the
base (`AttributeError: module 'check_profile_sources' has no attribute 'guard'`).

The allow-list has one entry per finding, measured by the checker on `ae2a837a`
(A=16, B=8, C=39: 63 findings):

| Class | A | B | C | Total |
| --- | --- | --- | --- | --- |
| `tracked` (an open bypass, with its `closes`) | 10 | 2 | 7 | 19 |
| `held_equal` (P9, each with a `test`) | 1 | 0 | 5 | 6 |
| `not_a_value` | 5 | 6 | 27 | 38 |
| Total | 16 | 8 | 39 | 63 |

`tracked_max` is 19. The 19: `--depth-impairment` (6), `--local-controller` (3) and `--model-rate`
(step 6b); the fake's two factsheet speeds (the operator's question whether the fake takes a
profile); `ASSOC_M`, `UNIQUE_M`, `VALID_STATUS` and `TOF_RANGE_M` (the operator's P10 decision),
`STATE_STALE_S` (open item 3) and the format's two defaults. A fix deletes its entry and lowers
`tracked_max`. The six `held_equal`: the lease constants (`ev3_gate.py`, `robotgate`,
`outpost_gate`, and the runner's `--lease-s`) are held by `apps/ev3-gate/tests/test_constants.py`,
which gained the check that each equals every profile's `control.lease_s` and that `--lease-s`
defaults to `LEASE_SECONDS` (written for this step: no test held the lease against the profile
before; it passes on the base because the values are equal, and fails when the default is changed);
the two deadman constants by it and by `robots/nxt-shooterbot/tests/test_deadman.py`.

What the guard does not see is in the inventory, "Not covered by the guard".

## Gate E: the last seven entries (2026-12-19)

Branch `phase-e-close`, from origin/main `74e424fb`. The operator decided the seven `af-*` entries on
2026-12-19. **Gate E is not shut: the guard's `tracked` went from 19 to 10, and the ten left are all
step 6b's** (`--depth-impairment` 6, `--local-controller` 3, `--model-rate`). RFC-0044 stays open.

The guard on the repo, before: `check_profile_sources PASS (0 problems)`, 63 entries (19 `tracked`,
6 `held_equal`, 38 `not_a_value`), `tracked_max` 19. After: PASS (0 problems), 58 entries (10, 6,
42), `tracked_max` 10. Each fix was written test first and seen failing on the base.

| Item | What it is now | Red on the base, then green | A reading |
| --- | --- | --- | --- |
| af-fake-speeds a | the fake's two speeds are `not_a_value` (the fake is a test double; its file is its definition); said in `fake.py` and the example file's `description` | `tracked_max` lowered to 10 first: the guard failed (17 tracked against 10) until the entries moved | no behaviour change; no code path moved |
| af-p10-sites b | `sites.match_limits` takes `error_budget.assoc_m` and `unique_m` from the reporting robot; a robot without both cannot report (`no_error_budget`; Mission Control's core says so once in the run's decisions and drops the objects); an import's gate is the widest budget among the robots that saw the object (a named object no robot with a budget saw: the same spot only; an unnamed one: the file's object is skipped and reported); the matching rule is the old one | `test_sites.py` (a robot with `assoc_m` 0.1 takes a 0.3 m sighting for a new object; four refusals), `test_core.py` (a fake with no budget), `test_robotfile.py` | the duck reports 0.5 and 1.5 as before; only the duck and the fake report to a site, and the fake's file now states the same two numbers. |
| af-p10-valid-status a | `cmd_sensor` reads `sensors.tof8x8.valid_status` of the run key's robot; a robot with none prints no stars and says so in the header | `test_depth_frames.py`: two runs (`nxt-shooterbot/...`, `nobody/...`) printed stars on the base | the Observatory may import `runfile.registry` and `runfile.profile` (`check_boundaries` PASS). One duck run (`duck/ch1-s1/run-20261116-144336`, `--at 3` and `--at 20`) printed byte for byte the same before and after (`cmp`) |
| af-p10-tof-range a | challenge 12's drop is `geometry.profile()`'s `sensors.tof8x8.range_m` + 0.5 m; a robot with no tof8x8 gets `NO_SENSOR_DROP_M` 4.5, a scene value | `test_course_scene_map.py`: a robot whose range is 2.0 m got a 4.5 m drop on the base | the duck's scene content for seeds 1 to 100, hashed together: `a106ac6e...8827` before and after (seed 1 `7f085b9f...0578`) |
| af-state-stale a | `STATE_STALE_S` is `GATE_STREAM_RECONNECT_S`, with a comment saying it is not `anomalies.state_stale_s` | `test_duck_adapter.py`: the new name is there, the old gone | value 2.0 unchanged. The new name matches no profile key, so the guard has no finding and its entry is deleted, not re-marked (the guard fails a stale entry) |
| af-format-defaults a | `DEFAULT_DEADMAN_S` and `DEFAULT_LEASE_S` are gone; `parse_control` refuses an omitted `deadman_s` or `lease_s` | `test_profile_schema.py` (six checks) and `test_robotfile.py` (three) | the operator's installation names three robots (duck, nxt-shooterbot, ev3-base), each registered with a `profile.json` that states both keys, and no robot file: nothing relied on the defaults. The lease limit 10 to 30 s stays |
| af-d4-real-value a | MACRO-PLAN's timeline point 3 follows RFC-0044 section 5 step 3; DUCK-BRINGUP records D4 as decided | docs only | `make docs-validate` |

**Not covered:** no simulator run. The guard, the unit tests and the two before and after comparisons
(the ch12 scene content, one duck run's `sensor` output) are what was checked; a challenge
batch on the duck was not run, because nothing a navigator sees changed. The fake's `error_budget`
is a new block in a robot file that holds the robot itself (Mission Control's boundary does not
let it import `worldmodel.Limits`, so it reads the two numbers from the profile directly).

## Before and after passes

The mechanism is RFC-0045's. The "before" is the reference evaluations of RFC-0044 step 0, on main
`6309ac75`, in the installation's data folder, `data/evaluations/<id>` (the ids and the result are in
the RFC, "Step 0, the reference pass: as built"; the data folder is outside the repo and not backed
up, OPEN-ITEMS). The "after" is an evaluation of the same dataset rev (`datasets/profile-check.json`,
rev 2) from the step's checkout; it lands in the same folder, so `evaluation compare` finds both by
id.

```sh
# the arm: a git worktree at the step's head, synced, the ignored mesh folders copied in
make sync-libs sync-gate sync-robots
# the evaluation, under the simulator lock; the record goes to <data>/evaluations/<id>, the data folder
# being the installation's (`--data` only to name another)
OUTPOST_POLLEN_DIR=/work/pollen outpost-host lock -- outpost-runner evaluation run profile-check \
  --arm ARM --label "RFC-0044 step N after" --only ITEM,ITEM
# the comparison, against reference evaluation B and against reference evaluation A, by id
outpost-runner evaluation compare B_ID AFTER_ID
```

A smoke of the whole path, not a reference: `make test-evaluation ROBOT=nxt-shooterbot` (one seed of
challenge 1, compared with itself; `ROBOT=ev3-base` or `duck`) and `make test-evaluation-goals`. Neither
is in CI.

| Step | Items (`--only`) | Against |
| --- | --- | --- |
| 4 | `nxt-ch1,nxt-ch2,nxt-ch3,nxt-ch4,nxt-ch5,nxt-gap,ev3-ch1,ev3-ch2,ev3-ch3,ev3-ch4,ev3-ch5,ev3-gap` | B, and A |
| 5, 6a, 6b | `duck-ch1,duck-ch2,duck-ch3,duck-ch4,duck-ch5` | B, and A (for `duck-ch1`, A is the rerun, whose id is in the RFC) |

- Each item is read within its band (the difference in its passed count): 2 for the duck, 1 for
  the LEGO robots. Exit 0 means within every band of the seeds both passes judged; read "Seeds set
  aside for load" before trusting it. Exit 1 is a band exceeded: the step does not land until the
  cause is found.
- Read the seeds step 0 names, not only the counts: `duck-ch5` seeds 7 and 10 and `nxt-ch5` seed 2
  differ between A and B; `nxt-ch2` seed 4 fails in both, so it is in the "before"; `nxt-ch4` seeds
  4 and 5 are thin. A seed that moves among them is the spread, not the step; a seed that moves and
  is not among them is opened in the Observatory (`evaluation:<evaluation id>/<item>/<seed>` is its
  tag).
- A pass is refused above a 1-minute load of 8, and a seed that runs above it is set aside; it
  needs a quiet machine and, for the duck, Pollen's simulator with the operator's duck down. About
  an hour per pass. No GPU, DGX or paid API.
- If main's behaviour has moved since `6309ac75` for a reason outside this RFC, take a fresh
  "before" pass on the step's base commit in a worktree: the reference passes then show only the
  spread. The passes are a smoke test: the dump and the replay are the primary evidence, as they
  were for EV3-NOPATH.md.

## The review's answers to the five open items (2026-12-18)

The first plan asked the advisor five questions; the answers are applied above, and the RFC's
section 10 lists every finding.

1. Stored version 3: converted once with the repo's files, not upgraded on read (step 2).
2. The checker's constants rule: dropped; an alias table and a denylist instead (step 1).
3. The runs: the dump and the replay are the gate; the passes are the smoke, for steps 4 to 6 over
   the items of the robots a step moves.
4. Order: 4 and 5 before 6, and 6 in two parts.
5. The contracts of RFC section 4: the findings A1 to A8 are applied there.
