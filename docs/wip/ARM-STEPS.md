# Arms in the lab: the steps

Status: **proposed, not decided.** The one home of each step of [the arm plan](ARM-PLAN.md): what
it builds, what it needs first, the files it touches, the tests and gates that cover it and the
shared areas the robotics lab session reviews. The plan keeps one table of the steps; this page
holds the rest. A step is a section with the same five parts, so a change from the review is one
edit in one place.

Code facts here were read in the code at `476851fb` on 2026-12-25 and are named by symbol where one
exists; a
line number is given only where the symbol is too common to find. Terms are in the plan's
glossary.

## What the check found

The research left RFC-0021, RFC-0028, the run format and the Mission Control robot page unread.
They were read with the code at `476851fb` (later commits of `main` changed only documents). Six
findings change the research's fit.

- **F1. Menagerie has the SO-101.** The folder `robotstudio_so101` is Apache-2.0, has 19 STL
  meshes, was added 2025-12-18 and last changed 2026-09-27; `trs_so_arm100` is the SO-100.
  Evidence: `gh api repos/google-deepmind/mujoco_menagerie/contents` at its head `0b8773ab` of
  2026-12-22. *Effect:* the first simulated arm is the SO-101, the arm to be bought; the SO-100
  stand-in is dropped.
- **F2. "No drive" blocks goals, but through an adapter attribute, not the profile.** Mission
  Control refuses a goal run with `409 no_drive` when `getattr(rt.adapter, "drive", True)` is false
  (two places in `core.py`), and only `LegoAdapter` sets it, from `body.drive`. The kind-aware
  check already exists: `capability_refusal` in `goals.py` refuses a goal whose kind is not in the
  navigator's `goal_kinds`. The real coupling is in the page: `app.js`'s freshness code disables
  every `[data-needs-fresh]` control, the drive pad and map taps with them, when `driveable` is
  false. *Effect:* an arm adapter sets no `drive` and declares `goal_kinds` of `reach`, `pick` and
  `place`; `test_no_drive.py` stays unchanged. The page must separate "hand-drive" from "takes
  goals" (step A5). Guardrails matter too: a robot's, a site's and a goal's are merged and a run
  is refused if the robot cannot enforce one, so a site `max_speed` would refuse every arm run,
  and the guardrail names are a closed tuple in three places (step A8).
- **F3. The simulator kind `mujoco` is shaped around a driven base.** The kinds are
  `pollen-duck-sim`, `mujoco` and `real`; the LEGO robots are one `mujoco` kind with the gate
  program as a parameter (ADR-0040 decision 10). Its truth reader (`Truth.read` in
  `outpost_host/mujoco.py`) requires a base `pose` and `z`; its reset check `_at_start` compares
  `x, y, yaw`; `MujocoHost.start` and `GATE_PROGRAMS` (`host.py`) and the tables `SETTLE_S`,
  `POSE_TOL`, `SIMULATES` are keyed by two gate programs; its contact source is the footprint
  circle; its world is a `scene.json` of boxes. A reset is a restart of the gate program, so an
  arm pays a restart per goal. The kind's `gate_is_robot` says which socket the referee talks to.
  The simulator's truth sample already carries joints and touches (`Sample` in `truth.py`, and
  `truthcopy.py`). *Effect:* the arm is most likely a third gate program of the `mujoco` kind, and
  those base-shaped places change for it (steps A3 and A9).
- **F4. Joints are already in a run.** They are signals (`joint_<name>`, radians, ADR-0016) and
  Mission Control already carries `status.joints` and a `body` block. What is new is the truth of
  objects (the cube), which the one `/truth/pose` channel cannot hold. *Effect:* no joint channel
  to add (the research said one was needed); one additive channel for object poses (ADR-0034
  decision 3: an optional field needs no new version), in step A9.
- **F5. Few profile blocks are required, but more code assumes a base than the profile says.**
  `footprint`, `plugins`, `control` and `factsheet` are required (with the identity fields;
  `locomotion` too, unless `drive` is `none`); `error_budget`, `looking`, `localisation` are not,
  and the bench rig runs with a `footprint` only. But `NEEDS` ties a `sensors` block to a
  `range_sensing` plugin (`profile.py`, enforced), so a wrist camera
  would demand a range plugin; `reach_m` cannot be `derived` unless a function for it is kept in
  `DERIVED` (`_check_derived`); and the runner's `TruthGuard` and `Evaluator`
  read `footprint.radius_m` and `evaluator.fall_z_m` directly (`guard.py`,
  `evaluator.py`). *Effect:* relaxing works and no new robot type is needed, but the
  profile work is larger than the research feared (step A2) and the arm needs an evaluator and a
  guard of its own (step A9).
- **F6. The lab already turns a MuJoCo model into a description.** For the duck it writes
  `robot.urdf`, STL meshes (not committed) and an FK fixture that the Observatory's kinematics
  must reproduce, with a pin file and a `NOTICE.md`. Evidence: `robots/duck/from_mjcf.py`,
  `robots/duck/sim/pollen-pins.json`, `robots/duck/NOTICE.md`; `git ls-files` lists no `.stl`.
  *Effect:* vendoring is "pin, fetch, build", not "commit meshes". Menagerie's OBJ visuals (UR5e,
  Franka) should need no OBJ loader if the duck's converter generalises, since it writes STL from
  the compiled vertices; A1 checks.

What is **not** changed: the truth rule. Joint states and the tool pose are what a real arm gives,
so they reach the navigator; the cube's true pose and any contact are the runner's alone
(ADR-0022).

## The arm choice and licences

| Model (Menagerie folder) | Role | Joints | Licence read from the model's README and `LICENSE` | Visual meshes |
| --- | --- | --- | --- | --- |
| `robotstudio_so101` | first arm; the SO-101 to be bought (Track C) | 5 and a gripper | Apache-2.0 | STL |
| `universal_robots_ur5e` | one industrial arm for reach | 6 | BSD-3-Clause (ROS Industrial Consortium, 2018) | OBJ |
| `franka_fr3` | alternative industrial arm, 7-DOF | 7 | Apache-2.0 | OBJ and STL |
| `kinova_gen3` | alternative with STL meshes only | 7 | BSD-3-Clause | STL |
| `trs_so_arm100` | the SO-100: not recommended, F1 | 5 and a gripper | Apache-2.0 | STL |
| `robotiq_2f85` | gripper to pair with an arm that has none | 1 | BSD-2-Clause | STL |

**Recommendation.** The SO-101 first (`robotstudio_so101`), because the real arm of Track C is the
same arm and one model then serves the simulator, the view, the reach map and the real robot's
joint names. The UR5e second, for reach and for a test that the arm path is not the SO-101's: it
is a different size, joint count and controller convention. The Franka (7-DOF) is what a lesson on
redundancy would want; Kinova Gen3 is the choice only if the operator wants no OBJ-to-STL step,
which A1 checks is needed at all (F6). Operator decision Q2.

**The licence check, per model, as a step of A1.** For each model the fetch step reads three things
and a test fails when they disagree: the Menagerie folder's `LICENSE` (its SPDX id is recorded in
the pin file), the upstream's licence (for the SO-101 the open SO-ARM100 repository's, Apache-2.0
by the repository's licence field), and a note in `NOTICE.md` on what was changed (the duck's
`NOTICE.md` is the shape). The duck shows why the upstream is read too: Pollen's models and its
meshes carry different licences. For the SO-101 and the UR5e the meshes' own licences are **not
read** in this plan; A1 reads them before anything is fetched.

## S0. A throwaway grasp probe, first

- **Built:** nothing that stays. A script in a scratch folder, outside the core path and labelled
  so, fetches the Menagerie SO-101 and tries to lift a 25 mm cube with its gripper in MuJoCo, N
  times. It answers the question every later step stands on and the plan could not answer: can
  this model grasp at all? It writes no run and registers no robot.
- **Needs first:** nothing. It is the operator's go to fetch one public model into a scratch
  folder.

- **Files:** none in the repository: a script in the session's scratch folder, fetching the
  Menagerie SO-101 into a temporary folder and using the MuJoCo already installed.
- **Tests and gates:** none. Its output is a number (grasps that lifted a 25 mm cube out of N
  tries) and a note in the plan's section 8. It writes no run and registers nothing.
- **Reviewer:** that it is labelled as outside the core path, and that nothing from it is kept.

## A0. Decide and write the RFC (no code)

- **Built:** one RFC, "Arms in the lab", that records the operator's answers Q1 to Q10, given on
  this page (the list "What you decide" at the top), and fixes: the arm in the core model; the
  profile's `manipulator` block and the `manipulation`
  plugin interface; the host's arm gate program; the arm's `arm.*` gate methods; goal kinds
  `reach`, `pick`, `place`; contract 1.13; the objects' truth channel; the arm evaluator.
- **Needs first:** Q1, Q2, Q4, Q5 (the four that block this step). Amendments the RFC names, each
  its own small text: ADR-0035 (a manipulation core, `libs/armcore`, is a second core beside
  `navcore`), ADR-0040
  (the arm gate program), ADR-0007 (objects' truth, additive), RFC-0042 (the reach map's home, if it
  is the Workshop), RFC-0049 (a lesson with no sensor), ADR-0028 (Track B).

- **Files:** `docs/rfc/RFC-NNNN-arms-in-the-lab.md`, `docs/rfc/README.md`, `mkdocs.yml`; an
  amendment to `docs/adr/ADR-0035-a-robot-is-a-type-of-robot.md` (a manipulation core beside
  `navcore`), and an amendment to ADR-0042 decision 4 for the camera contract
  (`runfile.cameracontract`, `CAMERA_CONTRACT` 1 to 2, with its own schema: an image method
  returning an image and its depth, so a perception process can ask the camera server for a frame;
  this is not the navigator contract's 1.13) and for the model call record's topic and schema in
  `runfile.sensors`. AGENTS.md's core model is the operator's ground truth: the operator adds or
  approves
  one line there (Q1).
- **Tests and gates:** `make docs-validate`.
- **Reviewer:** the core model text; ADR-0035 (one navigator for every robot, plugins by
  capability: `libs/armcore` is a second core); ADR-0040 decision 10.

## A1. Fetch and build the arm models

- **Built:** `robots/so101/` with a pin file (the Menagerie commit, the folder, the SPDX id and a
  sha256 for each file), `NOTICE.md`, a converter `from_mjcf.py` that writes `robot.urdf`, meshes
  (not committed) and `fk_fixture.json`, and `make build-robot ROBOT=so101`. The converter is the
  duck's, generalised: the duck, the LEGO robots (`from_ldraw.py`) and the arms are three cases of
  "a description from a model", which is ADR-0031's number. The UR5e follows in A10 on the same
  path.
- **Needs first:** Q2 (the model), Q3 (fetch, not commit). No ADR: it follows the duck's pattern.
  The operator's go on fetching third-party model files from a pinned commit.

- **Files:** `robots/so101/{menagerie-pin.json,NOTICE.md,.gitignore,fk_fixture.json}`,
  `robots/duck/from_mjcf.py` (moved or shared), the `Makefile`'s `build-robot` target and its help
  line.
- **Tests and gates:** `apps/observatory/tests/test_kinematics.py` gains the SO-101 against its
  fixture (the duck's test is the shape; it already tests a two-link arm). A test that every
  pinned file's sha256 and SPDX id match. `make test-viewer`, `make docs-validate`. If
  `from_mjcf.py` moves, the duck's description and FK fixture must come out byte-identical
  (AGENTS.md rule 5: the same before and after, on the duck, the NXT and the EV3).
- **Reviewer:** the `Makefile` (`build-robot` is shared by the duck and the LEGO robots);
  `apps/observatory/src/observatory/kinematics.py` and `robots.py`; the repository's size policy
  (no STL committed).

## A2. The registration and the profile

- **Built:** `robots/so101/registration.json` (`mujoco` and `real`, both `draft`, placement
  `workstation`, no `payload` and no `navigator_api` yet) and `profile.json` with `body.drive`
  `"none"`. Schema changes in `runfile.profile`: a `manipulator` block, a `manipulation` entry in
  `INTERFACES`, and `NEEDS["manipulator"] = "manipulation"`, the way `locomotion` is needed by its
  block (ADR-0035 decision 4: capabilities follow what the robot has; no robot-kind branch).
- **The `manipulator` block** (every value from the profile, rule 1, each with `provenance` and a
  `measured` note as RFC-0044 section 4.1 asks):
  - `tool_frame` (a link name) and `base_frame`;
  - `home` (joint name to radians, a `num_map`);
  - per joint `lower`, `upper`, `vmax` (the schema needs a table keyed by joint name, like
    `sensors`'s: the existing `num_map` and `pos_map` hold numbers only);
  - `gripper` (`open_m`, `closed_m`, `force_n`) and `payload_kg`;
  - `ik` (`pos_tol_m`, `ori_tol_deg`, damping), and the limits the hand-drive sliders use and the
    default `done_when` of a `reach` goal: rule 1, so they
    come from here, not from code;
  - `reach_m`, whose provenance kind is `sim-measured` (from the reach sweep in the simulator;
    the schema's kinds are `real-measured`, `sim-measured`, `datasheet`, `derived`, `chosen`,
    `assumed`), never `derived`: a `derived` number needs a function in `runfile.profile.DERIVED`.
    At A2 it is `assumed` (a figure taken from the model and noted as such); A6 replaces it with
    `sim-measured` and its `measured` note names the sweep file it came from.

  The joint **names** stay in the existing `joints.names` (ADR-0016's signal names and the
  anomalies' limits); the block refers to them rather than repeating them. The MJCF's joint ranges
  and the profile's limits are one value kept in two files: a test holds them equal, as the bench
  rig's test holds the site equal to the profile's mount.
- **The open question, answered from the code.** How the navigation-shaped blocks apply to
  `drive: "none"`:

  | Block | Rule today | For an arm |
  | --- | --- | --- |
  | `locomotion` | forbidden when `drive` is `none` | absent |
  | `footprint` | required; the run header's robot radius and height; the body a start pose is tested against | the base's disc; `reach_m` here is the walking reach, so the arm's reach goes in `manipulator.reach_m`, not here |
  | `sensors` | `NEEDS` ties the block to a `range_sensing` plugin | a wrist camera is not a range sensor: `NEEDS` becomes per sensor kind, or a `perception` interface is added |
  | `error_budget`, `looking`, `localisation` | optional | absent; an arm's budget (tool error against a target) is the RFC's to define |
  | `evaluator` | optional, but the runner's `Evaluator` and `TruthGuard` read `evaluator.fall_z_m` and the footprint circle | the arm gets an evaluator and a guard of its own (A9) |
  | `joints` (names, limits), `anomalies` | optional | present; the joint anomalies of ADR-0016 already read them |
  | `control` | required | `deadman_s` and `lease_s` apply as they are |

  The remaining conflict is F2, and it is in the adapter and the page, not in the profile. Options
  for Q4: (1) keep `drive: "none"`, add `manipulator`, and let the arm adapter declare its
  `goal_kinds` so the existing `capability_refusal` decides (recommended: it follows ADR-0035's
  "capabilities follow what a robot has");
  (2) a new `DRIVES` value for a fixed base, which bends a field the schema describes as what a
  wheeled robot rolls on (`profile.py`: `DRIVES`, the `body` entry of `SCHEMA`).
- **Needs first:** Q4 and the RFC of A0. Adding a block is additive: no profile version, as the
  sensors block's comment says of kinds.

- **Files:** `libs/runfile/src/runfile/profile.py`, its tests, `robots/so101/{profile.json,
  registration.json}`, `docs/` reference for the profile, `libs/runfile/CONTRACT.md` if it lists the
  blocks.
- **Tests and gates:** a profile of an arm validates; a profile with `manipulator` but no
  `manipulation` plugin is refused; a wrist camera under `sensors` no longer forces a
  `range_sensing` plugin; `reach_m` carries a kind the schema accepts; no existing profile's
  checksum changes (as B1 of RFC-0042 showed); the MJCF-equals-profile test; `make test-libs`,
  `make check-boundaries`.
- **Reviewer:** `runfile.profile` (read by every app and every navigator): `NEEDS` and its check,
  `REQUIRED`, `DERIVED`, `PLUGIN`; `scripts/check_profile_pages.py`; the registry
  (`runfile.registry`).

## A3. The arm's gate program and its host

- **Built:** an arm world in `libs/mujoco` (`MjArmWorld` beside `MjWorld`, in the same optional
  `mujoco` extra, so a Pi never installs it): a fixed base, position-controlled joints, the
  model's own actuators. A gate program `apps/arm-gate` on the shared gate server
  (`libs/gateserver`, `outpost_gate`): `robot.state` (joints, targets, tool pose by FK, no
  base pose), `arm.set_joints`, `arm.grip` and `robot.stop`. There is no `arm.set_tool`: IK is the
  navigator's (A7), and the gate takes joint targets only, as a real arm's controller does.
  The `mujoco` kind gains `gate_program: "arm-gate"` with its own settle time, tolerance and
  `simulates` entry (three tables in `mujoco.py` are keyed by gate program).
  The `arm.*` names reuse the namespace RFC-0003 proposed for the NXT's arm robot. The kind's
  `gate_is_robot` makes the referee talk to the host's `robot` socket, which for the LEGO robots
  `outpost-connect` serves; a `drive` none host has no connector, so nothing serves it for the arm.
  A3 decides: a small arm connector relaying `gate.*`, or the arm gate program listening on that
  socket itself (recommended: no new connector). The base-shaped places of F3 change for it: the
  truth reader's `pose` and `z`, the reset
  check, `start`, and the three tables keyed by gate program.
- **STOP.** The gate's STOP sends `robot.stop` and then a zero `robot.move` (`_gate_stop` in
  `robotgate`, `libs/gate/src/robotgate/__init__.py`, shared with the duck). A
  robot that declares `drive` none answers `robot.move` with the gate's `no_drive` error (RFC-0042
  B1), so an arm's STOP would log `stop_failed` for the second call (inferred, not run). The
  simplest fix touches nothing shared: the arm gate answers a zero move as a no-op. What STOP does
  to an arm (hold, or torque off) is Q10.
- **Placement, decided before A3.** `runner.place` validates a `start_pose {x, y, yaw}`
  and an arm's home is a joint state. Options: the scene gives the
  arm a `home` and the objects' starts and `runner.place` takes the scene alone (it already takes a
  scene without a start pose); or a new place shape. The RFC of A0 chooses.
- **Needs first:** Q5; the ADR-0040 amendment; the placement decision above.

- **Files:** `libs/mujoco/src/outpost_mujoco/mj_arm.py`, `apps/arm-gate/`,
  `libs/simhost/src/outpost_host/{mujoco.py,host.py,kinds.py,truth.py}` (the base-shaped places:
  `Truth.read` needs `pose` and `z`, `_at_start` compares `x, y, yaw`, `MujocoHost.start`,
  `GATE_PROGRAMS`, `SETTLE_S`, `POSE_TOL`, `SIMULATES`; `gate_is_robot` for the arm's robot
  socket), `robots/so101/robot.json` (`{"backend": "arm-gate"}`), the `Makefile` (`SUITE_FILE`
  gets an arm branch) and a core-path suite file for the arm.
- **Tests and gates:** the gate conformance tests the LEGO programs pass; STOP from any connection
  latches and ends the lease, and a zero `robot.move` is answered without a `stop_failed`;
  `robot.state` joints equal the model's after a move; a command beyond the profile's limits is
  refused in a sentence. The core path: `make test-core-path ROBOT=so101 ENV=mujoco`. Today the
  Makefile refuses `ROBOT=bench-rig` by name and picks the suite by robot (`SUITE_FILE`,
 ), so the arm needs its own branch and suite, not the lifting of a rule about `drive`
  none. Runs under `outpost-host lock`.
- **Reviewer:** `libs/simhost` and `libs/gateserver` (the LEGO robots and the bench rig run on
  them: their tests must pass unchanged); the `Makefile`'s core-path target; ADR-0040 decisions 3
  (placement) and 10; `robotgate` (`libs/gate`, shared with the duck), only if the zero move is
  changed there.

## A4. The 3D view: joint inspector and gizmo

- **Built:** the Observatory's and Mission Control's body view show the arm from its `robot.urdf`
  (they already draw any robot from its description). New: a pose readout per selected link
  (position, quaternion and roll-pitch-yaw, from `linkPoses`), the joint's axis and limits (the
  description's `joints` already carry `axis`, `lower`, `upper`), and a **gizmo at the tool** that
  drags a target pose. In A4 the gizmo moves a ghost of the arm only (the body has a `ghost` style);
  it commands nothing until A7 gives it IK. The gizmo is three.js's `TransformControls`.
- **Needs first:** Q8 (the operator's approval of the vendored file, as for the other vendored
  code). Collides with the computer vision session in `libs/web` only if it edits `libs/web/viewer`;
  A4 does not (the plan's "Order" section). The same inspector work is Track D1.

- **Files:** `libs/web/vendor/controls/TransformControls.js` (and a line in the vendor README, as
  the other vendored code has), `libs/web/body/{inspector.js,body.js,robot.js}`, the two apps'
  body-view scripts (`apps/mission-control/src/mission_control/web/{bodyview.js,bodypanels.js}`,
  `apps/observatory/web/three/`), `libs/web/tests/`.
- **Tests and gates:** a JavaScript check that the readout equals the FK fixture; the page tests
  (Playwright) of both apps; `libs/web/tests/test_viewer_imports.py` and `test_shared_ui.py`;
  `make test-viewer`.
- **Reviewer:** `libs/web/body` and `libs/web/stage`, shared by the Observatory, Mission Control
  and the Workshop's viewer; ADR-0021 (one design system and 3D stage) and ADR-0032 (three.js
  only: a file of three.js's own `examples` is still three.js; the reviewer confirms). The
  vendored file's licence is three.js's MIT, which the repository's `three.module.js` header
  carries for r187; `TransformControls.js` is a separate file whose header is **not read** here.

## A5. Mission Control: the arm adapter and its goals

- **Built:** `ADAPTERS` (`apps/mission-control/src/mission_control/environments.py`) gains the
  `arm-gate` backend and an `arm` adapter that reads `robot.state`; the robot page shows the tool
  pose beside the joints (`status.tool`, additive). The adapter sets no `drive` attribute and
  declares `goal_kinds` `reach`, `pick`, `place` and the guardrails it can enforce, so the
  existing `capability_refusal` refuses a `point` goal and `core.py`, and `test_no_drive.py`, are
  untouched. The page's freshness code is split: hand-drive (sliders
  for the joints, over the lease) and goals are different controls, and the drive pad and the
  map-tap goal are off for an arm. Site guardrails: a site's `max_speed` would otherwise refuse
  every arm run, so the arm declares `max_speed` enforceable (its joint speed limit), as the plan's
  Q9 recommends. STOP is unchanged and always
  there.
- **Needs first:** A2, A3, Q4.

- **Files:** `apps/mission-control/src/mission_control/{robots.py,environments.py,<arm adapter>,
  goals.py,web/app.js}`, `apps/mission-control/CONTRACT.md`. `core.py` (the `no_drive` refusals) and
  `tests/test_no_drive.py` are **not** changed.
- **Tests and gates:** Mission Control's tests reach a simulated robot only through the host
  service (`TESTS_EXTRA["mission_control"]`); `make check-boundaries` fails a test that starts a
  gate
  itself (`scripts/check_test_stacks.py`); `test_no_drive.py` passes unchanged (the bench rig
  still answers `409 no_drive`); a `point` goal on the arm is refused by `capability_refusal`;
  a site `max_speed` guardrail does not refuse an arm run; a page test that the hand-drive pad is
  off and the goal controls on for the arm.
- **Reviewer:** `no_drive` is an adapter attribute (`getattr(rt.adapter, "drive", True)`), set only
  by `LegoAdapter`, so the arm adapter sets none; `capability_refusal`
  is the kind-aware check that already exists; `app.js`'s freshness code ties every
  `[data-needs-fresh]` control to `driveable`; the Mission Control CONTRACT.

## A6. The reach map

- **Built:** `outpost-runner measure reach ROBOT`, beside `measure range` and the other `measure`
  commands: it brings the arm up through the host service, and for each cell of a grid (radius by
  height, and the tool's tilt) it asks IK for a pose and records success and the joint-limit
  margin. It writes a file keyed by the profile's checksum and the model's sha256, so a changed
  profile marks the map stale the way a registration's `verified` goes stale. The file also gives
  `manipulator.reach_m` (a `sim-measured` value, written into the profile by a recorded change,
  never
  by hand). Cells are sampled with a fixed seed. The post's arm has a map of 102 cells and 25 maps;
  this
  plan copies the idea, not the numbers.
- **Where it is shown** is Q6. Options: (1) a view in the Workshop, as the operator asked, which
  needs an RFC-0042 amendment (the Workshop is the sensors' app and imports `runfile` only, so the
  file is read through `runfile`); (2) a tab on Mission Control's robot page, next to the gizmo
  and the goal form, where a target can be marked reachable or not as it is dragged; (3) the
  Observatory. Recommendation: the runner writes the file in A6, Mission Control shows it first
  (that is where a target is set), and the Workshop shows the sensor-shaped version (Track D3).
- **Needs first:** A7 (IK), Q6. The sweep needs no hardware.

- **Files:** `libs/runner/src/outpost_runner/measure_reach.py`, `cli.py`, a schema in `runfile`,
  the page that shows it, `docs/guides/command-line.md`.
- **Tests and gates:** on a planar two-link arm with known links the sweep's reachable cells equal
  the annulus the formula gives; the result is the same twice (fixed seed); a stale map is
  reported. A comparison before and after for any IK setting (AGENTS.md rule 5) uses the sweep as
  its dataset.
- **Reviewer:** `libs/runner` (`cli.py` is shared); `runfile` (a new file schema, ADR-0034).

## A7. Inverse kinematics with mink

- **Built:** `libs/armcore`, the arm's navigator core, robot-neutral like `navcore` (ADR-0035):
  IK with limits through mink, a target pose to a joint path under the profile's `vmax`, and the
  guards. The navigator loads the **arm's own** MJCF (`so101.xml`), never the host's scene file:
  a table and a cube in the model the navigator reads would be the scene (ADR-0022). A test
  holds the loaded model to the arm's bodies only. A second core beside `navcore` is against
  ADR-0035's "one navigator
  for every robot", so A0 amends ADR-0035 first. ADR-0031 says generalise at three cases;
  `libs/armcore` is written for the SO-101 and checked on the UR5e (A10), so it has two. Q7 asks
  whether the operator accepts two, or wants it inside `robots/so101/` until a third.
- **The dependency.** mink 1.5.0 (Apache-2.0, 2026-12-20; its requirements are read from its
  repository's `pyproject.toml` and **unverified**: nothing was installed or run) needs Python 3.11
  or later,
  mujoco 3.10.0 or later (the lab pins exactly 3.10.0) and the package `qpsolvers` with its `daqp`
  extra. The lab's libraries say Python 3.10 or later; the arm's core has its own venv and
  says 3.11; `libs/mujoco` and `libs/runfile`
  do not take mink, so a Pi and a real robot never install it. Alternatives: `ikpy`, pure Python
  and weak on limits and collisions; a small damped-least-squares solver of our own on numpy
  (about a day, no collision avoidance). Recommendation: mink; the operator's approval is
  required (AGENTS.md: no new dependency without approval, and installing is the operator's call).
- **Needs first:** Q7. The gizmo (A4) is wired to IK here: dragging commands nothing until a goal
  is run, so the lease and STOP rules are unchanged.

- **Files:** `libs/armcore/` with a venv of its own (mink needs Python 3.11; the lab's libraries
  say 3.10), its `pyproject.toml` and lock, `scripts/check_boundaries.py` (the import table:
  `armcore` may not import `outpost_host`; `FORBIDDEN_MODULES` gains the arm scene), `Makefile`
  `sync-armcore`.
- **Tests and gates:** `FK(IK(target))` within the profile's tolerance for a thousand targets drawn
  from the reach map; no joint beyond its limits; unreachable targets are refused with a reason, not
  clipped; the result is deterministic; the navigator's process opens no connection to the truth
  (`truth_connections` 0).
- **Reviewer:** `scripts/check_boundaries.py`; the Makefile's sync targets; the dependency itself;
  the ADR-0035 amendment of A0.

## A8. The goal kinds `reach`, `pick`, `place`, and contract 1.13

- **Built:** in `libs/missions/src/missions/goals.py`: `KINDS` gains the three; `_params` takes
  `reach {x, y, z, qw?, qx?, qy?, qz?, frame}` with `frame` `base` or `world`; `pick {point}`
  (a point on a surface the goal names, `surface_z_m`, which a real arm does not know otherwise)
  or later `{object}` resolved by a camera detection (seam 7); `place {point}`; `DEFAULT_DONE_WHEN`
  with the arm's tolerances, from `manipulator.ik` (rule 1; today `_done_when` accepts only
  `within_m`, `facing_deg` and `within_s`). Guardrails the arm can enforce beside `contact`,
  `fall`, `stuck`: `joint_limit`, `table_contact`, `drop_held` and a `keep_out` volume (ADR-0024
  decision 5 refuses a goal needing a guardrail the robot cannot enforce). The guardrail names are
  a closed tuple in three places that a test holds equal: `missions/guardrails.py`,
  `runfile/navcontract.py` `GUARDRAILS` and `TRUTH_GUARDRAILS`; and the goal kinds
  likewise, `missions` `KINDS` and `navcontract.GOAL_KINDS`.
  The navigator contract goes to 1.13, additive: the new kinds in `hello.kinds`, and `goal.status`
  gains `tool` and `grasp`; a new versioned schema file `navigator-api-1.13.json` beside
  `navigator-api-1.12.json`. The end states stay: `reached` for
  `reach`; `done` for `pick` and `place` with the result saying what was held or put. Seam 7's
  `camera.detect` result has exactly the keys `kind, x, y, radius, z0, z1, range_m, confidence,
  source` (`runfile.cameracontract`), a ground-plane shape: a pick by label needs that contract
  amended. Missions and the contract are read by the duck, the NXT and the EV3, so AGENTS.md rule
  5 applies: a before and after run on each.
- **Needs first:** Q9 and the RFC. The runner contract's 1.10 was "raised with the operator's
  go" (`libs/runner/CONTRACT.md`), so this bump is asked the same way.

- **Files:** `libs/missions/src/missions/{goals.py,guardrails.py}`, `libs/runner/CONTRACT.md`,
  `libs/runfile/src/runfile/navcontract.py` (`GOAL_KINDS`, `GUARDRAILS` and
  `TRUTH_GUARDRAILS`), `libs/runfile/src/runfile/schemas/navigator-api-1.12.json`
  (a new `navigator-api-1.13.json`, `CONTRACT.md`), `apps/mission-control/CONTRACT.md`,
  `apps/mission-control/src/mission_control/goals.py`.
- **Tests and gates:** `libs/missions` unit tests; the test that `navcontract.GOAL_KINDS` and
  `GUARDRAILS` equal missions' lists; the schema test for 1.13; the contract test
  (`robots/duck/tests/test_contract.py`) runs the same checks against every navigator, and the arm
  navigator joins it; `make test-libs`; the duck's, the NXT's and the EV3's navigators answer
  `hello` unchanged, and a before and after run on each (AGENTS.md rule 5) shows missions' change
  moved nothing.
- **Reviewer:** `libs/missions` (every robot's goals), the runner contract, Mission Control's
  contract, `docs/guides/command-line.md`.

## A9. Pick and place in the simulator, with the truth rule kept

- **Built:** a table and cubes in the arm's scene (the scene file gains an additive `objects`
  list; a scene with none loads as before); an **arm evaluator** and a replacement for
  `TruthGuard` in the runner (its footprint disc against the layout's obstacles would break an arm
  against its own table at tick 0, if a `contact` guardrail is in force). The evaluator reads the
  cube's true pose and answers "placed within 15 mm of the target" (the plan recommends 15) and
  "held until the end".
  How the cube's truth travels, which is what keeps ADR-0022:
  - the cube's pose rides **the gate's truth port** (`/api/sim/truth`, read-only, token stripped
    from navigators, `remote.py`); the referee counts connections to that port to say the
    navigator read no truth (`truth_connections`, counted by port), so a second
    port for objects would escape the count unless `navapi.py` routes it;
  - the run records it as a new channel: a `CHANNELS` entry, its schema,
    the store's frames column, the Observatory's reader and
    `truthcopy`'s pairing. ADR-0034 decision 3 only removes the version bump;
  - the truth sample already carries joints and touches, so only the
    objects are new, and the base-shaped reader of F3 changes.

  What the navigator gets: joints, the tool pose, and what a camera gives. **The camera seam is
  detections, not images** (`camera.py`: the camera server reads the pose truth and
  answers `camera.detect` with detections). An image for a vision model is a new method, and the
  renderer lives on the truth side, in the camera server, never in the navigator. A **grasp** in
  `goal.status` comes from the gripper's position or load, never from MuJoCo contacts, which are
  the truth's.
- **Needs first:** the ADR-0007 amendment; A3 and A8. Rendering a camera on the X3 needs a working
  headless GL: the Observatory's `video/engines/mujoco_engine.py` renders MuJoCo today, which is
  the evidence it can; it was not run for this plan.

- **Files:** `libs/mujoco`, `libs/simhost/.../{mujoco.py,truth.py}`, `scenes/arm-table/`,
  `libs/runner/src/outpost_runner/{arm_evaluator.py,navapi.py,guard.py,camera.py,remote.py}`,
  `libs/runfile` (`wire.py` `CHANNELS`, the schema, `store.py` frames column, `truthcopy.py`
  pairing), `apps/observatory` (a cube drawn
  from truth, as the robot's truth pose is).
- **Tests and gates:** a navigator that connects to the truth port is caught (the duck's second
  payload `straight.py` is the precedent); the import table; `truth_connections` is 0 in a pick run,
  counted on the truth port the cube's pose is served from (`remote.py` counts by
  port); `TruthGuard` is off or replaced for the arm, with a test that the arm against its own table
  does not break a guardrail at tick 0; an old run still opens; a run with objects replays in the
  Observatory; the verdict equals the cube's measured final pose in a test that moves the cube by
  hand; a grasp reported in `goal.status` follows the gripper's position or load, with a test
  where MuJoCo contacts say "held" and the gripper says "open".
- **Reviewer:** `libs/runfile` (the run format, ADR-0007, ADR-0034 decision 3: it removes the
  version bump, not the work of a channel), `libs/runner`, `libs/simhost`, the Observatory's
  three.js builder.

## A10. A second arm, then the real environment

- **Built:** the UR5e from Menagerie on the same path as A1 to A9 (its OBJ visuals should go through
  the
  converter to STL), with a gripper composed from `robotiq_2f85` if its Menagerie model does not
  include one (not checked). It proves `armcore` is robot-neutral and gives the reach sweep a
  second shape. Then the SO-101's `real` entry, which Track C describes.
- **Needs first:** A9 passing for the SO-101; Q2.

- **Files:** `robots/ur5e/`, `robots/so101/registration.json`.
- **Tests and gates:** the same five stages for each arm; `make test-core-path ROBOT=ur5e
  ENV=mujoco VERIFY=1` writes the registration's `verified` record as for the others.
- **Reviewer:** the verification records (`runfile.registry.states_of`).

## H1. The hand-off of a recording to the run merge

- **Builds:** the runner and the host service give a goal run's merge the recording of a program
  beside the navigator (a sensor reader today, the perception process later) and call
  `TruthCopy.add_part` for it. Today `add_part` (`libs/runfile`, `truthcopy.py`) has only tests as
  callers (`test_part_merge.py`, the runner's `tests/fake_reader.py`), so the hand-off is not
  built, as `libs/runner/CONTRACT.md` says. `ADR-0022`'s amendment of 2026-12-17 it follows is
  accepted (the contract's "Proposed" word was corrected).
- **Owner and status:** the robotics lab session, in `libs/runner` and `libs/simhost`. **Not
  started.** It builds it after the operator accepts the plan and after its milestone A's final
  round, unless the operator orders it sooner.
- **Needs first:** nothing from this plan; B4 and the recording of model calls into a run wait for
  it.
- **Files:** the host service's reader row and recordings folder (`libs/simhost`, `reader.py`),
  `libs/runner` `hostsession.py` and the navigator API's `reader_routes` and run setup
  (`navapi.py`, where `TruthCopy` is built), `remote.py`.
- **Tests and gates:** a goal run with a fake reader attached on the core path has the reader's
  records in its official run, placed by the navigator's clock; with no reader the official run is
  byte for byte what it was (`test_part_merge.py` holds the digests). The rule-5 check is the
  existing sensor-recording tests plus that run.
- **Reviewer:** `libs/runfile` (`truthcopy.py`), the runner and host service, ADR-0022.

## B1 to B5. The model gateway

Timing: B1 and B2 do not wait for A9; B4 and B5 do (they need the arm's scene, camera and goals).
The contracts, boundaries and amendments are in [ARM-MODELGATE.md](ARM-MODELGATE.md).

- **Builds:**
  - B1 the library `libs/modelgate` (package `outpost_modelgate`, standard library only):
    registry, the vision segment, the OpenAI-compatible transport, recorder and cache, limits; and
    moving Mission Control's `LlmPlanner` onto it (or exempting it).
  - B2 the ER 2 adapter and two commands: one in `libs/modelgate` that calls the model on recorded
    and rendered frames and writes the results file, and one in `outpost-runner` that scores it
    (the runner may not import the gateway).
  - B3 the Workshop's server route and the detections view's overlay, after the computer vision
    session lands.
  - B4 the perception process, `apps/perception` (package `outpost_perception`): a host-service
    program started before the referee as a sibling of the navigator, serving the camera socket,
    with the new image method on the camera server's side.
  - B5 the planning segment, checked on the arm side, simulator only; it needs its own seam, since
    seam 7 carries detections only.
  - The language segment is deferred to a later RFC (the plan recommends), so it has no step.
- **Needs first:** B1 the plan's Q12a, Q12b and Q13b and the new ADR with the ADR-0028 amendment
  (the library does not wait for H1); B2 B1, a key, Q11 and Q13a; B3 B2, Q11 and the computer
  vision session landed; B4 B1, H1, A9 and the camera-contract amendment of A0; B5 B4, A7 and
  Q13c.
- **Files:** B1 `libs/modelgate`; `scripts/check_boundaries.py` (a `MODULES` entry for each new
  unit, the `ALLOWED` rows of the consumers, each consumer's `pyproject.toml` path entry);
  `libs/missions` (`planner.py`) and Mission Control's planner settings; `runfile.profile` (four
  places). B2 a command beside the others of `outpost-runner`. B3 `apps/workshop`. B4
  `apps/perception`, `libs/runner/.../camera.py` (the image method), `hostsession.py` (the
  camera socket in `reader_routes`) and the navigator's environment (`runfile.childenv`, which
  replaced `remote.py`'s `NOT_INHERITED`).
- **Tests and gates:** a recorded response replays byte for byte and a cache miss in replay mode is
  "no answer: cache_miss", not a call (a test with the network blocked); the parser maps `[y, x]`
  in 0 to 1000 to pixels (a test with a known image size) and keeps the raw answer; no file in a
  run or a log holds the key; every navigator's environment lacks the key's names and any `*_KEY`
  or `*_TOKEN` name (a canary test); a navigator unit that imports `outpost_modelgate` fails
  `make check-boundaries`; a segment's contract has no field of one model's format; a timeout and a
  capped key give "no answer"; `truth_connections` is 0 for the navigator and the perception
  process in a pick run.
- **Reviewer:** `scripts/check_boundaries.py` (an unmapped unit is skipped, so each new unit needs a
  `MODULES` entry first); the navigator's environment (`runfile.childenv`); the Workshop's and the
  Observatory's contracts (egress
  and
  a key are new for both); Mission Control's planner; `runfile.profile` (the `remote@` name in four
  places).

## What the reviewer is asked to read

1. The findings of [what the check found](#what-the-check-found): are they
   right about the profile's `NEEDS`, the `mujoco` kind's base-shaped parts, the truth port and
   the evaluator?
2. The shared areas by step: `libs/simhost` and `libs/gateserver` (A3), `libs/runfile` (A2, A8, A9),
   `libs/missions` and the runner contract (A8), `libs/web` (A4, Track D1 and D4), `Makefile`
   (A1, A3), `scripts/check_boundaries.py` (A7, B1), Mission Control's adapters and goal checks
   (A5), the three apps' footer (Track D4).
3. Whether an arm belongs in the core model's (Q1), whether a manipulation core beside
   `navcore` needs the ADR-0035 amendment (A0, A7), and whether the `mujoco` kind or a new kind is
   the better host (Q5).
4. Whether the amendment of ADR-0028 in the gateway page leaves a way for a remote model to have the
   last word, or for a key to reach a navigator.
