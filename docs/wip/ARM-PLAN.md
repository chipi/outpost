# Arms in the lab: the plan

Status: **proposed, not decided.** Every decision this plan names is the operator's (section 7).
Nothing in it is built. Written 2026-12-25 against `main` at `476851fb`; the research it rests on is
[ARM-RESEARCH.md](ARM-RESEARCH.md), kept as written, with its corrections in its section 8.

**The operator's ask, 2026-12-25:** "Make a plan for how to bring all of this in while we wait on
the computer vision work": (1) bring arms (MuJoCo Menagerie) into the simulator; (2) figure out how
to integrate Gemini Robotics-ER 2; (3) in the plan, get a few cheap arms; (4) also improve our other
things with what we learned here, not just arms; (5) have the robotics lab session review it.

**Words.** "The arm" is a manipulator. RFC-0045 also says "arm" for the system under test in an
evaluation; this plan writes "evaluation arm" for that one. "The reviewer" is the robotics lab
session, which owns the shared areas named in each step.

**How to read it.** Each step of Track A says what is built, the files, the tests and gates, the
shared areas the reviewer must read, and what needs an RFC, ADR or amendment first. Effort is in
sessions and is a rough guess (section 6).

## 1. Goal and non-goals

**Goal.** An arm is a robot of the library like the LEGO robots and the duck: described by its
profile and registration, driven in a simulator first through the same core path (bring-up,
placement, gate, runner, Observatory), seen in the same 3D views, and set goals in Mission Control.
Menagerie's models give the simulator an arm without building one. Then a cheap real arm follows
the simulated one, under the lab's rule for real robots. Gemini Robotics-ER 2 is tried as a
perception aid, in the simulator, under rules that make a remote model auditable. What the arm work
teaches improves the lab's other robots and views (Track D).

**Non-goals.**

- No second way to run a robot. An arm that works only in a test or a script is a gap in the core
  path (AGENTS.md, core model). The plan does not add one.
- No ROS, MoveIt or cuRobo. ADR-0001 and ADR-0018 keep ROS out of the foundation; ideas from MoveIt
  (named poses, a planning scene) are borrowed, the stack is not.
- No learned arm policy (LeRobot's ACT, Diffusion, SmolVLA). ADR-0028 decision 6 keeps learned
  controllers in the simulator until the real-robot safety review; an arm policy is the track after
  this one.
- No Gemini in a real arm's loop, and none on a real arm at all before the safety review.
- No robot hardware moved, bought or calibrated by an agent (AGENTS.md rule 6; section 5).
- No change to the computer vision session's files while it runs (section 6.2).
- No change to the navigator contract for a navigator that takes no arm goal: new goal kinds are
  additive, and `hello.kinds` already says which a navigator takes.
- No push. This plan is a local commit; the review is the reviewer's, then the operator's.

## 2. Track A: arms in the simulator, step by step

### 2.1 What the check of 2026-12-25 changed

The research left RFC-0021, RFC-0028, the run format and the Mission Control robot page unread. They
were read now, with the code at `476851fb`. Six findings change the research's fit.

| # | Finding | Evidence | Effect on the plan |
| --- | --- | --- | --- |
| F1 | Menagerie has the SO-101: `robotstudio_so101` (Apache-2.0, 19 STL meshes, added 2025-12-18, last changed 2026-09-27) beside `trs_so_arm100` (the SO-100) | `gh api repos/google-deepmind/mujoco_menagerie/contents`, at its head `0b8773ab` of 2026-12-22 | The first simulated arm is the SO-101 itself, the arm to be bought. The SO-100 stand-in is dropped |
| F2 | `body.drive: "none"` also makes Mission Control refuse every goal run on the robot (`409 no_drive`), and the page disables its goal controls | `apps/mission-control/CONTRACT.md` (error table and `GET /robots`); RFC-0042 amendment B1 | An arm that takes goals cannot be a bare `drive: "none"` robot: the refusal must become aware of the goal kinds a robot takes (step A5) |
| F3 | The host kinds are `pollen-duck-sim`, `mujoco` and `real`; the LEGO robots are one `mujoco` kind with the gate program as a parameter. Its truth reader answers a base pose `(pose, z, quat, sim_time)`, its contact source is the footprint circle, its world is a `scene.json` of boxes and a planar start `(x, y, yaw)` | `libs/simhost/src/outpost_host/kinds.py`, `mujoco.py`; ADR-0040 decision 10; `libs/mujoco/.../world.py` | RFC-0028's contract is built and base-shaped. The arm is most likely a third gate program of the `mujoco` kind, with an additive truth for objects (steps A3, A9) |
| F4 | The joints are already run signals (`joint_<name>`, radians, ADR-0016) and Mission Control already carries `status.joints` and a `body` block. What is new is the truth of objects (the cube), which the one `/truth/pose` channel cannot hold | ADR-0016; `apps/mission-control/CONTRACT.md` (`GET /robots/{id}`); ADR-0007 | No joint channel to add (the research said one was needed). One additive channel for object poses; ADR-0034 decision 3 says an optional field needs no new version (step A9) |
| F5 | `error_budget`, `looking`, `localisation` and `locomotion` are not required and `footprint`, `plugins`, `control`, `factsheet` are; the bench rig already runs with `footprint` only. The evaluator reads `profile.evaluator.fall_z_m` and the footprint circle directly | `libs/runfile/src/runfile/profile.py` (`REQUIRED`, `_check_one`); `robots/bench-rig/profile.json`; `libs/runner/.../evaluator.py` | The profile question is smaller than the research feared; the evaluator question is larger: an arm needs an evaluator of its own (step A9) |
| F6 | The lab already turns MuJoCo's compiled model into `robot.urdf`, STL meshes (not committed) and an FK fixture that the Observatory's kinematics must reproduce, with a pin file and a `NOTICE.md`, for the duck | `robots/duck/from_mjcf.py`, `robots/duck/sim/pollen-pins.json`, `robots/duck/NOTICE.md`; `git ls-files` lists no `.stl` | Vendoring is "pin, fetch, build", not "commit meshes". Menagerie's OBJ visuals (UR5e, Franka) need no OBJ loader: the converter writes STL from the compiled vertices |

What is **not** changed: the truth rule. Joint states and the tool pose are what a real arm gives,
so they reach the navigator; the cube's true pose and any contact are the runner's alone
(ADR-0022).

### 2.2 The arm choice and licences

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
which F6 already removes. Operator decision D2.

**The licence check, per model, as a step of A1.** For each model the fetch step reads three things
and a test fails when they disagree: the Menagerie folder's `LICENSE` (its SPDX id is recorded in
the pin file), the upstream's licence (for the SO-101 the open SO-ARM100 repository's, Apache-2.0
by the repository's licence field), and a note in `NOTICE.md` on what was changed (the duck's
`NOTICE.md` is the shape). The duck shows why the upstream is read too: Pollen's models and its
meshes carry different licences. For the SO-101 and the UR5e the meshes' own licences are **not
read** in this plan; A1 reads them before anything is fetched.

### 2.3 The steps

Each step is one batch of commits on a branch; the batch has one pull request (AGENTS.md section 2).
Names of RFCs and ADRs are by subject: numbers are taken when they are written.

#### A0. Decide and write the RFC (no code)

- **Built:** a proposal for operator answers D1 to D9 (section 7), as one RFC, "Arms in the lab",
  that fixes: the arm in the core model; the profile's `manipulator` block and the `manipulation`
  plugin interface; the host's arm gate program; the arm's `arm.*` gate methods; goal kinds
  `reach`, `pick`, `place`; contract 1.13; the objects' truth channel; the arm evaluator.
- **Files:** `docs/rfc/RFC-NNNN-arms-in-the-lab.md`, `docs/rfc/README.md`, `mkdocs.yml`. AGENTS.md's
  core model is the operator's ground truth: the operator adds or approves one line there (D1).
- **Tests and gates:** `make docs-validate`.
- **Reviewer:** the core model text; ADR-0035 (a robot is a type of robot); ADR-0040 decision 10.
- **Needs first:** D1, D2, D4, D5. Amendments the RFC names, each its own small text: ADR-0040
  (the arm gate program), ADR-0007 (objects' truth, additive), RFC-0042 (the reach map's home, if it
  is the Workshop), RFC-0049 (a lesson with no sensor), ADR-0028 (Track B).

#### A1. Fetch and build the arm models

- **Built:** `robots/so101/` with a pin file (the Menagerie commit, the folder, the SPDX id and a
  sha256 for each file), `NOTICE.md`, a converter `from_mjcf.py` that writes `robot.urdf`, meshes
  (not committed) and `fk_fixture.json`, and `make build-robot ROBOT=so101`. The converter is the
  duck's, generalised: the duck, the LEGO robots (`from_ldraw.py`) and the arms are three cases of
  "a description from a model", which is ADR-0031's number. The UR5e follows in A10 on the same
  path.
- **Files:** `robots/so101/{menagerie-pin.json,NOTICE.md,.gitignore,fk_fixture.json}`,
  `robots/duck/from_mjcf.py` (moved or shared), the `Makefile`'s `build-robot` target and its help
  line.
- **Tests and gates:** `apps/observatory/tests/test_kinematics.py` gains the SO-101 against its
  fixture (the duck's test is the shape; it already tests a two-link arm). A test that every
  pinned file's sha256 and SPDX id match. `make test-viewer`, `make docs-validate`.
- **Reviewer:** the `Makefile` (`build-robot` is shared by the duck and the LEGO robots);
  `apps/observatory/src/observatory/kinematics.py` and `robots.py`; the repository's size policy
  (no STL committed).
- **Needs first:** D2 (the model), D3 (fetch, not commit). No ADR: it follows the duck's pattern.
  The operator's go on fetching third-party model files from a pinned commit.

#### A2. The registration and the profile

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
  - `ik` (`pos_tol_m`, `ori_tol_deg`, damping), and `reach_m`, whose provenance is `derived` from
    the reach sweep (A6) and names the sweep that made it.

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
  | `error_budget`, `looking`, `localisation`, `evaluator` | optional | absent; an arm's budget (tool error against a target) is the RFC's to define; `evaluator` is base-shaped (F5) and the arm gets its own in A9 |
  | `joints` (names, limits), `anomalies` | optional | present; the joint anomalies of ADR-0016 already read them |
  | `control` | required | `deadman_s` and `lease_s` apply as they are |

  The remaining conflict is F2: `none` means "no goals" to Mission Control. Options for D4:
  (1) keep `drive: "none"`, add `manipulator`, and make the refusal depend on the goal kinds the
  robot's plugins take (recommended: it follows ADR-0035's "capabilities follow what a robot has");
  (2) a new `DRIVES` value for a fixed base, which bends a field meant for "what a wheeled robot
  rolls on" (ADR-0034 decision 3).
- **Files:** `libs/runfile/src/runfile/profile.py`, its tests, `robots/so101/{profile.json,
  registration.json}`, `docs/` reference for the profile, `libs/runfile/CONTRACT.md` if it lists the
  blocks.
- **Tests and gates:** a profile of an arm validates and a profile with `manipulator` but no
  `manipulation` plugin is refused; no existing profile's checksum changes (as B1 of RFC-0042
  showed); the MJCF-equals-profile test; `make test-libs`, `make check-boundaries`.
- **Reviewer:** `runfile.profile` (read by every app and every navigator);
  `scripts/check_profile_pages.py`; the registry (`runfile.registry`).
- **Needs first:** D4 and the RFC of A0. Adding a block is additive: no profile version, as the
  sensors block's comment says of kinds.

#### A3. The arm's gate program and its host

- **Built:** an arm world in `libs/mujoco` (`MjArmWorld` beside `MjWorld`, in the same optional
  `mujoco` extra, so a Pi never installs it): a fixed base, position-controlled joints, the
  model's own actuators. A gate program `apps/arm-gate` on the shared gate server
  (`libs/gateserver`, `outpost_gate`): `robot.state` (joints, targets, tool pose by FK, no
  base pose), `arm.set_joints`, `arm.grip` and `robot.stop`. There is no `arm.set_tool`: IK is the
  navigator's (A7), and the gate takes joint targets only, as a real arm's controller does.
  The `mujoco` kind gains `gate_program: "arm-gate"` with its own settle time, tolerance and
  `simulates` entry (three tables in `mujoco.py` are keyed by gate program).
  The `arm.*` names reuse the namespace RFC-0003 proposed for the NXT's arm robot.
- **STOP.** The gate's STOP sends `robot.stop` and then a zero `robot.move` (`_gate_stop` in
  `libs/gate`). A robot that declares `drive` none answers `robot.move` with the gate's `no_drive`
  error (RFC-0042 B1), so an arm's STOP would log `stop_failed` for the second call every time
  (inferred from the two, not run). A3 settles this: the arm gate answers a zero move as a
  no-op, or the gate skips it for a robot that declares `drive` none. What STOP does to an arm
  (hold, or torque off) is D10.
- **Files:** `libs/mujoco/src/outpost_mujoco/mj_arm.py`, `apps/arm-gate/`, `libs/simhost/src/
  outpost_host/{mujoco.py,host.py,kinds.py}`, `libs/gateserver/` (only if the zero move is
  skipped there), `robots/so101/robot.json` (`{"backend": "arm-gate"}`).
- **Tests and gates:** the gate conformance tests the LEGO programs pass; STOP from any connection
  latches and ends the lease; `robot.state` joints equal the model's after a move; a command beyond
  the profile's limits is refused in a sentence. The core path: a target `make test-core-path
  ROBOT=so101 ENV=mujoco` (today the Makefile refuses `drive` none robots and points to
  `test-bench-rig`; for an arm that refusal is lifted, since an arm must run the five stages: its
  "placement" is the scene's initial state, which the RFC defines). Runs under `outpost-host lock`.
- **Reviewer:** `libs/simhost` and `libs/gateserver` (the LEGO robots and the bench rig run on
  them: their tests must pass unchanged); the `Makefile`'s core-path target; ADR-0040 decisions 3
  (placement) and 10.
- **Needs first:** D5; the ADR-0040 amendment. Placement for an arm differs from `start_pose`
  `(x, y, yaw)`: the RFC says what `runner.place` means for a fixed base (reset to `home` and set
  the scene's objects).

#### A4. The 3D view: joint inspector and gizmo

- **Built:** the Observatory's and Mission Control's body view show the arm from its `robot.urdf`
  (they already draw any robot from its description). New: a pose readout per selected link
  (position, quaternion and roll-pitch-yaw, from `linkPoses`), the joint's axis and limits (the
  description's `joints` already carry `axis`, `lower`, `upper`), and a **gizmo at the tool** that
  drags a target pose. In A4 the gizmo moves a ghost of the arm only (the body has a `ghost` style);
  it commands nothing until A7 gives it IK. The gizmo is three.js's `TransformControls`.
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
- **Needs first:** D8 (the operator's approval of the vendored file, as for the other vendored
  code). Collides with the computer vision session in `libs/web` only if it edits `libs/web/viewer`;
  A4 does not (section 6.2). The same inspector work is Track D1.

#### A5. Mission Control: the arm adapter and the refusal

- **Built:** `ADAPTERS` (`apps/mission-control/src/mission_control/environments.py`) gains the
  `arm-gate` backend, an `arm` adapter that reads `robot.state`, and the robot page shows the
  tool pose beside the joints (`status.tool`, additive). The `no_drive` refusal becomes "this
  robot takes no goal of this kind" (D4 option 1). Hand-driving (sliders for the joints, over the
  lease) is the arm's equivalent of the drive pad. STOP is unchanged and always there.
- **Files:** `apps/mission-control/src/mission_control/{environments.py,robots.py,<arm adapter>,
  api.py}`, `apps/mission-control/CONTRACT.md`, the web files.
- **Tests and gates:** Mission Control's tests reach a simulated robot only through the host
  service (`TESTS_EXTRA["mission_control"]`); `make check-boundaries` fails a test that starts a gate
  itself (`scripts/check_test_stacks.py`); the bench rig still answers `409 no_drive` for a goal.
- **Reviewer:** the `no_drive` change touches the bench rig's behaviour; the Mission Control
  CONTRACT; the error table.
- **Needs first:** A2, A3, D4.

#### A6. The reach map

- **Built:** `outpost-runner measure reach ROBOT`, beside `measure range` and the other `measure`
  commands: it brings the arm up through the host service, and for each cell of a grid (radius by
  height, and the tool's tilt) it asks IK for a pose and records success and the joint-limit
  margin. It writes a file keyed by the profile's checksum and the model's sha256, so a changed
  profile marks the map stale the way a registration's `verified` goes stale. The file also gives
  `manipulator.reach_m` (a `derived` value, written into the profile by a recorded change, never
  by hand). Cells are sampled with a fixed seed. The A7 app's map has 102 cells and 25 maps; this
  plan copies the idea, not the numbers.
- **Where it is shown** is D6. Options: (1) a view in the Workshop, as the operator asked, which
  needs an RFC-0042 amendment (the Workshop is the sensors' app and imports `runfile` only, so the
  file is read through `runfile`); (2) a tab on Mission Control's robot page, next to the gizmo
  and the goal form, where a target can be marked reachable or not as it is dragged; (3) the
  Observatory. Recommendation: the runner writes the file in A6, Mission Control shows it first
  (that is where a target is set), and the Workshop shows the sensor-shaped version (Track D3).
- **Files:** `libs/runner/src/outpost_runner/measure_reach.py`, `cli.py`, a schema in `runfile`,
  the page that shows it, `docs/guides/command-line.md`.
- **Tests and gates:** on a planar two-link arm with known links the sweep's reachable cells equal
  the annulus the formula gives; the result is the same twice (fixed seed); a stale map is
  reported. A comparison before and after for any IK setting (AGENTS.md rule 5) uses the sweep as
  its dataset.
- **Reviewer:** `libs/runner` (`cli.py` is shared); `runfile` (a new file schema, ADR-0034).
- **Needs first:** A7 (IK), D6. The sweep needs no hardware.

#### A7. Inverse kinematics with mink

- **Built:** `libs/armcore`, the arm's navigator core, robot-neutral like `navcore` (ADR-0035):
  IK with limits through mink, a target pose to a joint path under the profile's `vmax`, and the
  guards. The navigator loads the **arm's own** MJCF (`so101.xml`), never the host's scene file:
  a table and a cube in the model the navigator reads would be the scene (ADR-0022). A test
  holds the loaded model to the arm's bodies only. ADR-0031 says generalise at three cases;
  `libs/armcore` is written for the SO-101 and checked on the UR5e (A10), so it has two. D7 asks
  whether the operator accepts two, or wants it inside `robots/so101/` until a third.
- **The dependency.** mink 1.5.0 (Apache-2.0, 2026-12-20) needs Python 3.11 or later,
  mujoco 3.10.0 or later (the lab pins exactly 3.10.0) and the package `qpsolvers` with its `daqp`
  extra. The lab's libraries say Python 3.10 or later; the arm's project has its own venv and
  says 3.11; `libs/mujoco` and `libs/runfile`
  do not take mink, so a Pi and a real robot never install it. Alternatives: `ikpy`, pure Python
  and weak on limits and collisions; a small damped-least-squares solver of our own on numpy
  (about a day, no collision avoidance). Recommendation: mink; the operator's approval is
  required (AGENTS.md: no new dependency without approval, and installing is the operator's call).
- **Files:** `libs/armcore/`, its `pyproject.toml` and lock, `scripts/check_boundaries.py` (the
  import table: `armcore` may not import `outpost_host`; `FORBIDDEN_MODULES` gains the arm scene),
  `Makefile` `sync-armcore`.
- **Tests and gates:** `FK(IK(target))` within the profile's tolerance for a thousand targets drawn
  from the reach map; no joint beyond its limits; unreachable targets are refused with a reason, not
  clipped; the result is deterministic; the navigator's process opens no connection to the truth
  (`truth_connections` 0).
- **Reviewer:** `scripts/check_boundaries.py`; the Makefile's sync targets; the dependency itself.
- **Needs first:** D7. The gizmo (A4) is wired to IK here: dragging commands nothing until a goal
  is run, so the lease and STOP rules are unchanged.

#### A8. The goal kinds `reach`, `pick`, `place`, and contract 1.13

- **Built:** in `libs/missions/src/missions/goals.py`: `KINDS` gains the three; `_params` takes
  `reach {x, y, z, qw?, qx?, qy?, qz?, frame}` with `frame` `base` or `world`; `pick {point}`
  (a point on a surface the goal names, `surface_z_m`, which a real arm does not know otherwise)
  or later `{object}` resolved by a camera detection (seam 7); `place {point}`; `DEFAULT_DONE_WHEN`
  with the arm's tolerances (`pos_tol_m`, `ori_tol_deg`, `within_s`: today's `_done_when` accepts
  only `within_m`, `facing_deg` and `within_s`); guardrails the arm can enforce, beside `contact`,
  `fall`, `stuck`: `joint_limit`, `table_contact`, `drop_held` and a `keep_out` volume (ADR-0024
  decision 5 refuses a goal needing a guardrail the robot cannot enforce).
  The navigator contract goes to 1.13, additive: the new kinds in `hello.kinds`, and `goal.status`
  gains `tool` and `grasp`. The goal's end states stay: `reached` for `reach`; `done` for `pick` and
  `place` with the result saying what was held or put (a minor version adds, never changes).
  Seam 7's `camera.detect` result has exactly the keys `kind, x, y, radius, z0, z1, range_m,
  confidence, source` (`runfile.cameracontract`), a ground-plane shape: a pick by label needs
  that contract amended.
- **Files:** `libs/missions/src/missions/{goals.py,guardrails.py}`, `libs/runner/CONTRACT.md`,
  `libs/runfile/src/runfile/navcontract.py`, `apps/mission-control/CONTRACT.md`,
  `apps/mission-control/src/mission_control/goals.py`.
- **Tests and gates:** `libs/missions` unit tests; the contract test
  (`robots/duck/tests/test_contract.py`) runs the same checks against every navigator, and the arm
  navigator joins it; `make test-libs`; the duck's, the NXT's and the EV3's navigators answer
  `hello` unchanged.
- **Reviewer:** `libs/missions` (every robot's goals), the runner contract, Mission Control's
  contract, `docs/guides/command-line.md`.
- **Needs first:** D9 and the RFC. The runner contract's 1.10 was "raised with the operator's go"
  (`libs/runner/CONTRACT.md`), so this bump is asked the same way.

#### A9. Pick and place in the simulator, with the truth rule kept

- **Built:** a table and cubes in the arm's scene (the scene file gains an additive `objects`
  list; a scene with none loads as before); the model's wrist camera (the SO-101 MJCF has a camera
  mount) rendered for seam 7; a contact source for the arm's guardrails; an **arm evaluator** in the
  runner that reads the cube's true pose and answers "placed within X mm of the target" and "held
  until the end"; and the objects' truth as an additive channel of the official run, written by
  the runner only. The arm navigator receives joints, the tool pose and the camera image: never
  the scene, the host file or the truth port. The cube's id and pose are the evaluator's; the
  navigator picks by a point or a detection.
- **Files:** `libs/mujoco`, `libs/simhost/.../mujoco.py` (`Truth` gains `objects`), `scenes/arm-table/`,
  `libs/runner/src/outpost_runner/{arm_evaluator.py,navapi.py}`, `libs/runfile` (the truth channel
  and `truthcopy`), `apps/observatory` (a cube drawn from truth, as the robot's truth pose is).
- **Tests and gates:** a navigator that connects to the truth port is caught (the duck's second
  payload `straight.py` is the precedent); the import table; `truth_connections` is 0 in a pick run;
  an old run still opens; a run with objects replays in the Observatory; the verdict equals the
  cube's measured final pose in a test that moves the cube by hand. The first spike measures
  whether the Menagerie SO-101 gripper picks a 25 mm cube at all; that is not known (section 8).
- **Reviewer:** `libs/runfile` (the run format, ADR-0007, ADR-0034 decision 3), `libs/runner`,
  `libs/simhost`, the Observatory's three.js builder.
- **Needs first:** the ADR-0007 amendment; A3 and A8. A rendered camera on the X3 needs a working
  headless GL: the Observatory's `video/engines/mujoco_engine.py` renders MuJoCo today, which is
  the evidence it can; it was not run for this plan.

#### A10. A second arm, then the real environment

- **Built:** the UR5e from Menagerie on the same path as A1 to A9 (its OBJ visuals go through the
  converter to STL), with a gripper composed from `robotiq_2f85` if its Menagerie model does not
  include one (not checked). It proves `armcore` is robot-neutral and gives the reach sweep a
  second shape. Then the SO-101's `real` entry, which Track C describes.
- **Files:** `robots/ur5e/`, `robots/so101/registration.json`.
- **Tests and gates:** the same five stages for each arm; `make test-core-path ROBOT=ur5e
  ENV=mujoco VERIFY=1` writes the registration's `verified` record as for the others.
- **Reviewer:** the verification records (`runfile.registry.states_of`).
- **Needs first:** A9 passing for the SO-101; D2.

## 3. Track B: Gemini Robotics-ER 2

### 3.1 What it does

Read from Google's robotics overview (cited in the research, not re-read for this plan; the model
and its prices are previews and change): `gemini-robotics-er-2-preview` takes an image and returns
points or boxes as normalised `[y, x]` in 0 to 1000 with labels, can track in video, plan
trajectories, run code on an image and orchestrate steps through custom robot APIs. ER 1.6 is
deprecated 2026-08-31: plan for the model id to change. Pricing per the research: a free tier
(inputs used to improve Google's products), and paid at $1.00 in and $5.00 out per million tokens
through 2026-12-31, doubling on 2027-01-01; batch half price. Google says users own robot safety.

### 3.2 Where it would plug in

| Place | What it is | Fit |
| --- | --- | --- |
| **B-a. A reader-side detector** | Like the OAK's on-device detections: the Workshop's reader records a `detections` channel (`foxglove.ImageAnnotations`, `libs/runfile/src/runfile/sensors.py`) beside the frames. Gemini's boxes or points are a second source of detections on a stream, labelled with their source | Cleanest. It follows ADR-0022's amendment of 2026-12-17: a reader's recording is a file of its own and the navigator never gets it |
| **B-b. A navigator plugin behind seam 7** | The arm navigator asks `camera.detect` and a plugin answers from Gemini. Needed when a pick is "the red cube" and not a point | It puts a remote, non-deterministic model in the navigator's loop: ADR-0028's rules (never the last word, the rules behind it, promotion by the operator, simulator only) apply in full |
| **B-c. A trajectory planner for pick** | Gemini proposes waypoints | Not recommended first. IK and the guards are deterministic; a proposal would be checked by them anyway. Keep it as a later experiment, evaluated against the rules on frozen scenes |

Recommendation: B-a first (it needs no change to a navigator), B-b only after the amendment of 3.3
and A9, and not B-c now.

### 3.3 The ADR-0028 amendment

ADR-0028 decision 2 names a model by the SHA-256 of its exported files and loading refuses a
mismatch. A remote model has no files and its id, a preview alias, can change under the lab's
feet. The amendment proposes **a remote model's identity is the identity of its call, and a run
keeps every answer**:

1. **Name.** `remote@<sha8>`, the first eight characters of the SHA-256 of a canonical JSON of the
   provider, the model id string exactly as sent, the sampling settings, the prompt template's own
   SHA-256 and the answer schema. The full hash is in the profile's `models` block, as for
   `learned@`; a `remote@` check beside the `learned@` one in `runfile.profile` ties the name to
   its hash and refuses a mismatch.
2. **Pin.** The model id alone is not a pin. The pin is a **recorded-response cache** keyed by
   the image's SHA-256, the prompt's SHA-256 and the model id: a run in replay mode reads only
   the cache and makes no call, so a promotion's frozen scenario set is repeatable offline. A cache
   miss in replay mode is an error, not a call.
3. **Record.** Each live call writes, into the run, the model id, the request's hashes, the raw
   response text, the latency and the token counts. No key and no header is recorded.
4. **Simulator only.** The refusal of a learned controller in a `real` variant
   (`validate_profile`: "variants.real merged: plugins.local_controller ... until the real-robot
   safety review") extends to a remote model by a new `perception` interface in `INTERFACES`.
   Promotion stays the operator's (decision 5); an agent may propose it.
5. **Never the last word** (decision 4): a point from the model passes the arm navigator's checks
   (inside the reach map, on the surface, away from the keep-out) before IK sees it.

Recommendation: accept 1 to 5 as an amendment of ADR-0028 (D12). The profile and registration
changes are in A2's schema work and A8's seam 7 amendment.

### 3.4 Cost and the API key

Both are the operator's decision (D11). **Cost** for the first experiment (3.5), as arithmetic
from assumed token counts that are **not measured**: 200 frames at about 1,500 input tokens and
300 output tokens is 0.3 M input and 0.06 M output, which is about $0.6 at today's paid prices
and about $1.2 after 2027-01-01. The number is a bound to check on the first ten frames. **Free or
paid:** the free tier uses what is sent to improve Google's products, so on it only rendered
frames of the simulator go; real frames of the operator's home go only on the paid tier, if at
all (the operator's choice; the paid tier's data terms are **not read**).

**The key** is created by the operator. It lives in a gitignored environment file read by the one
command that calls the API, is passed to that process by environment variable, is never given to a
browser, never written to a run or a log, and never committed (a key that lands is compromised and
rotated). A call is one HTTPS request: standard library `urllib` (AGENTS.md: standard library
first), so no Google SDK is added; the REST request's exact shape is **not verified** here.

### 3.5 The first experiment

**Question.** Does Gemini-ER's pointing find the objects the OAK's detections and the iPhone's
frames show, and how well, at what cost and how steadily?

**Ground truth is the problem.** The OAK's detections are another model's output, not truth, and
the OAK's driver has not run on real hardware (the handover of 2026-12-24: only the fake device
and a stub of the SDK). So the experiment has three tiers, and only the first two have ground truth:

| Tier | Frames | Truth | Needs |
| --- | --- | --- | --- |
| T1 | MuJoCo renders of the arm scene (A9's camera), cubes at known poses projected to pixels | exact | no hardware; starts when A9's scene exists, or earlier with a plain MuJoCo render |
| T2 | Recorded OAK and iPhone colour frames, with boxes labelled by hand (the operator, or an agent's proposal the operator confirms; about 50 frames) | the labels | the devices plugged in and recorded: the operator's, and Phase 2 of the handover (below) |
| T3 | The same frames, Gemini against the OAK's own boxes | none: agreement only | T2's frames and a real OAK stream |

Measures: a point inside the labelled box (rate), centre error in pixels, label agreement, five
repeats of one frame (spread: determinism), latency, and cost per frame. The 0 to 1000 `[y, x]`
points convert to pixels with the image's width and height; a test holds that conversion.

**Where it runs.** First as a command that reads recorded frames and writes a results file, run by
the operator, with the key in its environment. The Workshop's detections view then **shows** the
file (an overlay labelled with its source) and a bench of kind `detections` with a `labels` truth
source scores it; both are an RFC-0042 amendment (a bench's `truth.source` today is `sim`, `tape`,
`iphone`, `marker` or `calibration`). Serving a Gemini call from the Workshop's server would give
that app network egress and a key: not recommended. The view's `boxes` carry a `confidence`
(`apps/workshop/CONTRACT.md`) that Gemini does not give; the view must take a box with none, or
the comparison lives beside it.

**Phase 2.** The operator's ask puts the real arm on the X3 "per phase 2(a)". The handover of
2026-12-24 records Phase 2 (where the readers run) as **not decided**; this plan takes (a), a
Workshop on each machine with sensors, as the operator's current word and asks to confirm it (D13).

## 4. Track C: cheap real arms

**Recommendation (D13): two SO-101, a leader and a follower, as the first real arm.** The design is
open (Apache-2.0 repository, with URDF and MJCF), Menagerie carries its MJCF (F1), and LeRobot
(Apache-2.0) drives it. The leader is both the demonstration device for a later learned policy and,
for now, a physical gizmo: moving it sets the follower's target.

| Option | Price | Read from | Note |
| --- | --- | --- | --- |
| SO-101 leader and follower, parts | $229.88 (US prices) | the repository's bill of materials | parts only; the plastic parts are 3D-printed by the buyer; 12 servos, 2 control boards, 2 power supplies, clamps |
| SO-101 follower only | $121.94 | the same | enough for scripted pick and place; $108 less |
| SO-101 assembled kit, both arms | about $220 to $299 | the research (Seeed, CNX, retailer listings) | not re-read here; kit and parts prices differ by what is printed and shipped |
| myCobot 280 | $499 to $759 | the research (retailers) | optional, later; its simulator model was not checked |
| Lite 6, PiPER | $2,999 and up; $1,999 and up | the research | not cheap; both are in Menagerie |

"A few" arms, in an order: (1) the SO-101 pair; (2) only if (1) works end to end in the simulator
and then on the desk, a second follower ($122) for a second viewpoint or a handover; (3) a myCobot
280 for a different controller family, after A10 shows the arm path is not the SO-101's. An agent
buys nothing: the order is the operator's.

**What the order needs, all the operator's:** the purchase; the printing and assembly (or an
assembled kit); the 5 V supplies (the 12 V servo variant needs 12 V and 5 A); two USB-C cables to
the X3; and permission to open the serial ports on the X3, which this plan does not ask for and
lists as a thing to check. Where it is plugged in: the X3, as the operator said.

**What the real arm's program is.** The `real` driver of the host service gives the gate the
installation's `connections` and starts nothing, or, as amendment 8 of ADR-0040 has it, starts one
program beside it. For the arm that is a gate program speaking the servos' serial protocol. The
lab already approved `pyserial` for the lidar (2026-12-20). LeRobot is the alternative; it pulls
torch and its stack, which is more than the lab needs, and its calibration is **not read** here:
it may write homing offsets into the servos, which would be a calibration session (rule 6).

**The rules for a real arm.**

- AGENTS.md rule 6: never move a real robot, run a calibration session or change a real profile
  variant without the operator's go in this conversation.
- ADR-0027 decision 5: a goal on a real robot runs only after a passing simulator run of the same
  goal (`sim_first`).
- ADR-0028 decision 6: no learned controller and no remote model on the real arm.
- ADR-0024: one gate, a lease, STOP from any connection, always, latching; the deadman is the
  profile's `control.deadman_s`. **What STOP does is D10.** Torque off drops an SO-101 under
  gravity; holding the present position is safer for the arm and the table. Recommendation: STOP
  holds position and ends the lease; "limp" is a separate action the operator asks for.
- Software limits in the profile sit inside the model's joint ranges by a margin; speeds come from
  the profile's `vmax`.
- The research said the bus servos give position only, so joint torque truth would be missing.
  That is **not verified** and the STS3215 are said to report load, temperature and voltage; the
  first unit settles it, and with it whether ADR-0016's joint anomalies can be raised on this arm.

## 5. Track D: improve the existing lab with what was learned

Each item is tied to a post or to the research, says what the lab already has, and what is new.
Items D1 and D4 are cheap and independent of arms; D3 and D5 are medium; D6 and D7 wait on other
tracks.

**D1. The link and joint inspector, for the robots we have.** *Tie:* post 1 (a URDF viewer with a
link and joint inspector: position, quaternion, roll-pitch-yaw). *Have:* `libs/web/body/inspector.js`
lists the parts with the joint and its value, `body.js` draws solid, x-ray and ghost styles from the
description, and `robot.js` computes every link's pose and clamps to the limits; the description has
each joint's axis and limits. *New:* a selected link's world pose as numbers with a copy button, and
the joint's axis and limits next to its value, for the NXT, the EV3 and the duck first. Same work as
A4's readout. *Files:* `libs/web/body/`, both apps' body views. *Effort:* about one session,
shared with A4. *Not known:* whether the lab's view has a view cube (the post's); not searched.

**D2. A gizmo to set a pose in Mission Control.** *Tie:* post 1's translate gizmo. *Have:* the robot
page's map takes a tap for a point goal (`apps/mission-control/src/mission_control/web/app.js`:
"Tap the map to set a point goal"); a goal's `start_pose` places a simulated robot (`runner.place`).
*New:* a plane-constrained gizmo (translate x and y, rotate yaw) that sets a **start pose** for a
simulated run and the point goal's `x, y`. A goal **heading** is not in a `point` goal today
(`params {x, y, frame}`), so the gizmo's rotation sets only the start's yaw; a goal heading would
change the navigator's behaviour, which AGENTS.md rule 5 compares before and after, so it is its
own change. *Needs:* A4's vendored file (D8). *Effort:* about one session.

**D3. A coverage map for the mobile robots.** *Tie:* post 5 (workspace analysis: a sweep over
cells, a reach map, tilt cones). *Have:* the Observatory draws the current sighting's field of view
on the floor from the belief pose (`apps/observatory/web/three/build.js`), the profile has each
sensor's `range_m`, `fov_deg` and `mount`, and the scene gives the free space the robot's
footprint can pass (`error_budget.terms.min_passage_width_m`). *New:* an offline sweep, the
runner's, that writes for a robot and a scene (a) the **reachable area**: cells the footprint can
reach from the start with its `lethal_m` ring and its minimum passage, and (b) the **sensor's
coverage**: cells a range sensor's cone can see from reachable poses, and the blind zones. Drawn as
an overlay on the Observatory's map and on Mission Control's. Named "coverage" and not "reach", since
`footprint.reach_m` already means the walking reach. *Needs:* no hardware; the sweep shares A6's
grid and file design. *Effort:* about two sessions. *Gate:* a toy room with a known answer; the NXT
and EV3 maps compared with their challenge results where a robot failed for "no room to turn".

**D4. "NOT CHECKED" as a pattern.** *Tie:* post 5's NOT CHECKED box. *Have:* the lab says it in
prose (every document ends in "Not verified") and `libs/web/provenance.js` draws a footer of four
words: Real, Derived, Not shown, Example (UXS-003). "Not shown" is what a page could show and
leaves out; it is not what the page **claims without a check behind it**. *New:* a fifth word,
`notChecked`, **derived from data, not typed**: every number a page shows whose profile
`provenance` kind is `assumed`, and every environment whose registration `status` is `draft` or
`stale` (`runfile.registry.states_of`), with the reason. The arm's page then says "the gripper force
is assumed; the real environment is draft" with no author's help. *Files:*
`libs/web/provenance.js`, each app's call, UXS-003's amendment. *Reviewer:* the three apps share
the footer. *Effort:* about one session. *Needs:* D15, the operator's, since UXS-003 is the shared
design.

**D5. A robot-neutral replay check.** *Tie:* post 5's RUNS REPLAY. *Have:* the Observatory replays a
run visually; `robots/duck/src/duck/replay.py` re-runs the duck's perception code on a recorded
run and says `REPLAY PASS` when nothing the navigator derived differs from the log (ADR-0014);
RFC-0051 compares two evaluations. *New:* the same check for any robot's navigator through the
runner, and for the arm: re-run IK on the recorded tool targets and compare the joint targets. It
finds a decision that depended on something the run did not record. *First step:* look whether
`navcore` already has one: `replay` appears in six `navcore` files and in the runner and none was
read to see if it is a command. *Effort:* about two sessions. Lower value than D1 to D4.

**D6. Gemini pointing in the Workshop's detections view.** Part of Track B's experiment (3.5),
after the computer vision session lands the view's last changes.

**D7. An arms lesson, in RFC-0049's style, with charts.** *Tie:* the reach map and the inferred IK
behind post 1. *Have:* lessons are folders under `lessons/` with levels, inputs that come from a
sensor page's facts or the stream, formulas, examples with tolerances, charts from the API
(`:::chart NAME`) and a lint that "prose never types a value". *Gap found:* `lesson.json`'s
`sensors` list must be non-empty (`apps/workshop/src/outpost_workshop/lesson.py`), and a lesson's
inputs come from a **sensor** page. An arms lesson names a robot. D14's options: (1) amend RFC-0049
so a lesson may apply to a robot, listed on the robot's page and on Learn, with an input source
`from: "profile"` for link lengths and limits (recommended); (2) invent a sensor page for the
servo's encoder, which a joint angle is. *Content:* forward kinematics (a planar two-link chain:
`x = l1 cos q1 + l2 cos(q1 + q2)`), analytic inverse kinematics (the law of cosines, elbow up and
down), the Jacobian and damped least squares, singularities, and the workspace as the reach map
chart, every number the SO-101's own. *Checks:* examples with tolerance, like the other lessons.
*Needs:* A1, A2, A6 for the numbers; the Workshop is the computer vision session's area (6.2).
*Effort:* about two sessions.

## 6. Order and dependencies

### 6.1 What can start now, and what cannot

"Now" means before any decision except where the table says so. Hardware: none of Track A or D needs
any.

| Item | Needs a decision first | Needs hardware | Starts now |
| --- | --- | --- | --- |
| A0 (the RFC) | D1, D2, D4, D5 | no | yes: it is how they get decided |
| A1 (fetch and build the SO-101) | D2, D3, the operator's go on the fetch | no | after D2, D3 |
| A2 (profile) | D4 | no | after A0 |
| A3 (arm gate and host) | D5 | no | after A2 |
| A4 (viewer, gizmo) and D1 | D8 | no | D1's readout yes; the gizmo after D8 |
| A5 (Mission Control) | D4 | no | after A2, A3 |
| A6 (reach map) | D6 | no | after A7 |
| A7 (IK) | D7 | no | after the approval |
| A8 (goal kinds, 1.13) | D9 and the operator's go on the bump | no | after A0 |
| A9 (pick and place) | the ADR-0007 amendment | no | after A3, A7, A8 |
| A10 (second arm, real entry) | D2 | the real entry only | after A9 |
| B (Gemini T1) | D11, D12 | no | after A9 or with a plain MuJoCo render; the key |
| B (T2, T3) | D11, D13 | the OAK and the iPhone recorded | after the operator records |
| C (SO-101 pair) | D13 | yes: purchase, printing, assembly | the operator's |
| D1, D4 | D15 for D4 | no | now |
| D2 | D8 | no | after A4 |
| D3 | none beyond rule 5 | no | now |
| D5 | none | no | first the grep of "first step" above |
| D7 | D14 | no | after A6 |

### 6.2 What the computer vision session owns

While that session runs, this plan stays out of `apps/workshop`, `libs/sensor` and
`libs/web/viewer`. A1 to A3, A5 to A9, D3 and D5 touch none of them. A4, D1, D2 and D4 touch
`libs/web/body`, `libs/web/provenance.js` and the two other apps' body views, not the viewer. B's
Workshop parts (3.5, D6) and D7 wait until that session lands, or are asked of it.

### 6.3 Effort, in sessions, a rough guess

A session is one agent working session. No velocity data backs these; the ranges say how unsure
they are, and review rounds are not included.

| Step | Sessions | Why that much |
| --- | --- | --- |
| A0 RFC | 1 to 2 | the writing is short; the answers to D1 to D9 take time |
| A1 models | 1 | the duck's converter exists |
| A2 profile | 1 to 2 | schema, tests, the equal-to-MJCF test |
| A3 gate and host | 2 to 3 | a new world class, a gate program, the core path for a fixed base |
| A4 viewer and gizmo | 2 | includes the vendored file and the page tests |
| A5 Mission Control | 1 to 2 | the refusal touches the bench rig |
| A6 reach map | 2 | the sweep and one view |
| A7 IK | 1 to 2 | mink does the solving |
| A8 goal kinds | 2 | a contract bump and every navigator's test |
| A9 pick and place | 3 to 4 | the evaluator, the objects' channel, a camera, and whether grasping works at all |
| A10 UR5e and real entry | 1 to 2 | the path exists; the real program is separate |
| Track B first experiment | 1 to 2 | T1 and the results file; T2 waits on the operator |
| Track C bring-up | 2 to 3 | after the arm arrives: a serial program and a first move |
| Track D | 2 + 1 + 2 + 2 | D3, D4, D5, D7; D1 and D2 are inside A4's sessions |

Total: about 20 to 29 sessions for A to C, plus about 7 for D, over weeks. The critical path is A0,
A2, A3, A7, A8, A9.

Pull requests: the operator's rule is one pull request per repo per batch, never one per step.
The arm work is one batch: steps are commits on a branch, pushed without a pull request, and one
session assembles the single pull request when the operator calls the batch done.

### 6.4 What the reviewer is asked to read

1. The six findings of 2.1: is F2 to F5 right about `no_drive`, the `mujoco` kind's shape, the
   truth channel and the evaluator?
2. The shared areas by step: `libs/simhost` and `libs/gateserver` (A3), `libs/runfile` (A2, A9),
   `libs/missions` and the runner contract (A8), `libs/web` (A4, D1, D4), `Makefile` (A1, A3),
   `scripts/check_boundaries.py` (A7), Mission Control's `no_drive` (A5), the three apps' footer (D4).
3. Whether an arm belongs in the core model's line 1 (D1) and whether the `mujoco` kind or a new
   kind is the better host (D5).
4. Whether ADR-0028's amendment of 3.3 hides a way for a remote model to have the last word.

## 7. Decisions the operator must make

Each is the operator's. A recommendation is the plan's, not a decision.

| # | Decision | Options | Recommendation |
| --- | --- | --- | --- |
| D1 | Do arms enter the core model (AGENTS.md line 1: "a library of robots")? | yes, the operator adds a line; no, a side project outside the core path | yes: an arm is a robot with `drive` none and a manipulator, as ADR-0035 says a robot is a type of robot |
| D2 | Which arms | first: SO-101 / SO-100 / UR5e. second: UR5e / Franka FR3 / Kinova Gen3 | SO-101 first (F1), UR5e second |
| D3 | Models in git or fetched | commit about 18 MB of STL for the SO-101 (sizes from the folder's listing), or pin, fetch and build as the duck and the LEGO robots do | fetch, pinned by commit and sha256 |
| D4 | The arm's place in the profile | `drive` none plus `manipulator` and a `manipulation` plugin, with the `no_drive` refusal made kind-aware; or a new `DRIVES` value | the first |
| D5 | The arm's host | a third gate program of the `mujoco` kind; or a new kind `mujoco-arm` | the gate program (ADR-0040 decision 10: one approach, the gate program differs) |
| D6 | Where the reach map is shown | the Workshop (as asked; an RFC-0042 amendment); Mission Control's robot page; the Observatory | the runner writes it; Mission Control shows it first; the Workshop shows sensor coverage |
| D7 | IK | mink and its two packages in the arm's own project; `ikpy`; our own damped least squares; and `libs/armcore` now (two arms) or inside `robots/so101/` until a third | mink; `libs/armcore` with two arms |
| D8 | Vendor `TransformControls.js` (three.js's, MIT) | yes; no gizmo | yes |
| D9 | Goal kinds | `reach`, `pick`, `place` apart; or one `manipulate` kind with steps; `pick` by a point first or by a detected label | three kinds; a point first |
| D10 | What STOP does to a real arm | hold the present position and end the lease; or torque off | hold; "limp" is a separate action |
| D11 | A cloud model at all, and its cost | no; simulator renders only on the free tier; recorded real frames on the paid tier | renders only first; the operator decides on real frames; the operator creates and holds the key |
| D12 | ADR-0028's amendment for a remote model | 3.3 as written; a simpler "never" for remote models | 3.3 |
| D13 | The purchase and where it plugs in | SO-101 pair; follower only; assembled kit; Phase 2 option (a) confirmed or not | the pair, printed or a kit as the operator likes; confirm 2(a) |
| D14 | The arms lesson's home | amend RFC-0049 for a robot lesson; a sensor page for the servo's encoder | amend RFC-0049 |
| D15 | A fifth provenance word `notChecked`, derived from data | yes, amending UXS-003; no | yes |
| D16 | Order against the computer vision session | arms start now on the areas it does not own; or wait for it | start now, within 6.2 |

## 8. Not verified

- **Nothing was run.** No fetch of a model into the repository, no MuJoCo run, no test, no page. The
  Menagerie facts (folders, licences, mesh formats, dates) were read with `gh api` on 2026-12-25;
  the lab's facts were read in the code at `476851fb`.
- That the Menagerie SO-101 can grasp and lift a small cube in MuJoCo; that its gripper and the
  servos' force suit a 25 mm cube; that the URDF the SO-101's own repository ships has the same
  kinematics as the Menagerie MJCF (A1's fixture test settles it).
- The meshes' own licences for the SO-101 and the UR5e, three.js's `TransformControls.js` header,
  and the paid-tier data terms of the Gemini API.
- Gemini's request shape, its trajectory output, its rate limits and its image token counts; the
  cost in 3.4 is arithmetic on assumed counts.
- The posts, the A7 arm's identity and stack (the research could not open the posts).
- The prices of kits and of the myCobot, Lite 6 and PiPER (read from search snippets by the
  research); the SO-101 bill of materials was read from its repository on 2026-12-25 and is US
  prices, parts only.
- Whether the STS3215 servos report load and temperature, and what LeRobot's calibration writes
  to them.
- That the X3's serial ports are usable without a group or rule the operator would have to add.
- Whether `navcore` already has a replay check (D5), whether the Mission Control page has a view
  cube, and the five stages' names in `make test-core-path` for a fixed base: each is a first step
  of its item, not read here.
- The sampler's and the runner's code beyond the evaluator's head and the contact source: how many
  places read a base pose from the truth is **not counted**. A3's first task is that count.
- That a headless MuJoCo render works on the X3 for the arm's camera; the Observatory's video engine
  is the evidence that MuJoCo renders in the lab, not that this scene does.
- That a `robot.move` refused with `no_drive` makes the gate log `stop_failed` on an arm's STOP
  (A3): inferred from `_gate_stop` and RFC-0042 B1, not run.
- The effort figures: guesses.
