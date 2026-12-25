# Arms in the lab: the plan

Status: **proposed, not decided.** Every decision this plan names is the operator's: the list
"What you decide" below. Nothing in it is built. Written 2026-12-25 against `main` at `476851fb`;
the research it rests on is [ARM-RESEARCH.md](ARM-RESEARCH.md), kept as written, with its
corrections in the table at its top. Companion pages: [the steps' files, tests and review
areas](ARM-STEPS.md) and [the Gemini experiment](ARM-GEMINI-EXPERIMENT.md).

**The operator's ask, 2026-12-25:** "Make a plan for how to bring all of this in while we wait on
the computer vision work": (1) bring arms (MuJoCo Menagerie) into the simulator; (2) figure out how
to integrate Gemini Robotics-ER 2; (3) in the plan, get a few cheap arms; (4) also improve our other
things with what we learned here, not just arms; (5) have the robotics lab session review it.

## What you decide

Sixteen questions, in five groups: arms (Q1 to Q9), STOP (Q10), the model gateway and Gemini (Q11
and Q12), buying (Q13)
and the rest of the lab (Q14 to Q16). **Q1, Q2, Q4 and Q5 block the first step** (A0, the RFC);
the others can wait until their step. Reply "go with the recommendations", or name the exceptions.

Terms the table uses:

- **Gate program:** the small program between a robot, simulated or real, and the lab's tools. It
  takes commands, reports state, holds the one lease and obeys STOP.
- **Kind (host kind):** the lab's name for a type of simulator: `pollen-duck-sim`, `mujoco`, `real`.
- **Core path:** the one route every robot runs: the host service brings it up, the runner places
  it, a navigator drives it through its gate, and the run is recorded.
- **Truth:** what a simulator knows and a real robot does not, such as a cube's exact position.
  Only the runner reads it (ADR-0022).
- **Seam 7:** the navigator's camera interface, `camera.detect` (ADR-0042 decision 4).
- **Model gateway:** the one library through which the lab calls a model over a network (3.3); a
  **segment** is one capability in it (vision, planning, language) with a typed contract.
- **Perception process:** a small program a navigator asks for detections over a socket, which
  holds the gateway's key so the navigator does not.
- **`libs/armcore`:** the planned shared library that plans an arm's motion (step A7), as `navcore`
  does for driving.

| # | Question | Options | Recommendation | If you say no |
| --- | --- | --- | --- | --- |
| Q1 | Do arms join the lab's core model (AGENTS.md line 1, "a library of robots")? | yes, you add one line there; no, a side project outside the core path | yes: an arm is a robot with no drive and a manipulator, as ADR-0035 says a robot is a type of robot | Arms stay outside the core path, which the repo's rules call a gap. The plan shrinks to A1 and Track D |
| Q2 | Which arms in the simulator? | first: SO-101, SO-100 or UR5e; second: UR5e, Franka FR3 or Kinova Gen3 | SO-101 first (F1), UR5e second | A first arm that is not the one you buy (SO-100, UR5e) loses the "same arm" benefit. No second arm leaves `libs/armcore` unproven as robot-neutral |
| Q3 | Model files: fetched or committed? | commit about 18 MB of STL for the SO-101; or pin, fetch and build, as for the duck and the LEGO robots | fetch, pinned by commit and sha256 | The repository grows by about 18 MB per arm and the habit of no STL in git ends |
| Q4 | How does the profile describe an arm? | no drive, plus a `manipulator` block and a new plugin interface, and Mission Control's goal refusal learns which goal kinds a robot takes; or a new `drive` value for fixed bases | the first | The second gives a wheels field a non-wheel meaning, and the bench rig's refusal still blocks goals |
| Q5 | Where does the arm's simulator run? | as a third gate program of the existing `mujoco` kind; or as a new kind | the gate program (ADR-0040 decision 10: one approach, the gate program differs) | A new kind means a fourth entry in the host's table, repeated bring-up code and a second contract to keep |
| Q6 | Where is the reach map shown? | the Workshop (as you asked; needs an RFC-0042 amendment); Mission Control's robot page; the Observatory | the runner writes it, Mission Control shows it first, the Workshop shows sensor coverage | Workshop first needs the amendment (it is the sensors' app) and loses the "is this target reachable" mark while dragging |
| Q7a | Which inverse-kinematics solver? | mink (two more packages, in the arm's own project, Python 3.11 or later); ikpy; our own damped least squares | mink | ikpy is weak on limits and collisions; our own is about a day of work with no collision avoidance |
| Q7b | Where does the shared arm code live? | `libs/armcore` from the start, with two arms; or inside `robots/so101/` until a third arm | `libs/armcore` now | Later extraction costs a session of moving code (a guess) |
| Q8 | Vendor three.js's `TransformControls.js` (MIT) for the drag handle? | yes; no | yes | No gizmo in A4, Track D2 is dropped, targets are typed as numbers |
| Q9a | Goal kinds | `reach`, `pick` and `place` apart; or one `manipulate` kind with steps | three kinds | One kind has a bigger parameter schema and harder end states |
| Q9b | How does `pick` name its object? | a point first, a detected label later; or the label first | a point first | Label first needs the seam 7 detection contract amended before pick works |
| Q10 | What does STOP do to the real arm? | hold the present position and end the lease; or torque off | hold; "limp" is a separate action | Torque off drops an SO-101 under gravity onto the table or itself |
| Q11a | May a cloud model be used at all? | no; yes, in the simulator only | yes, in the simulator only | Track B and Track D6 are dropped; the gateway can still serve local models |
| Q11b | Which frames may leave the lab, and on which tier? | rendered frames only, on the free tier; recorded real frames, on the paid tier | rendered frames first; real frames are your call | Real frames need the paid tier and a privacy decision of yours (Google asks that the models run away from identifiable persons) |
| Q11c | The model gateway's transport | the homelab's LiteLLM, plus a native adapter for ER 2; LiteLLM only (ER 2 waits until it is served); direct to each provider | LiteLLM plus the native adapter | LiteLLM only: ER 2 cannot be tried until a route is tested. Direct: a key per provider in the lab and no shared budget |
| Q11d | Which segments first | vision first; planning in the simulator after A9; language later | that order | Starting with planning needs A9's arm first; language first is a smaller, safer first use |
| Q11e | Which models first, per segment | vision: ER 2, with the gateway's Qwen3-VL as a comparator; planning: ER 2; language: the gateway's assistant alias | those | Without a comparator the experiment cannot say whether ER 2 is better than an open model |
| Q11f | Budget per segment | a cap on each LiteLLM key, for example $5 for vision and $5 for planning to start | $5 each, raised on request | No cap: a loop can spend without limit; the gateway stops a key at its cap |
| Q12a | Write the ADR "one model gateway, segmented by capability"? | yes; no, keep it inside the Workshop | yes | Without it, the next model integration decides its own route |
| Q12b | Amend ADR-0028 so a remote model has an identity (replay only, 3.5)? | as 3.5 says; or never allow a remote model | 3.5 | Only recording without evaluation remains: no remote model can be promoted |
| Q13a | What to buy? | the SO-101 pair; or a follower only | the pair | A follower only saves about $108 and leaves no leader for demonstrations or as a physical gizmo |
| Q13b | Printed parts or an assembled kit? | print the parts yourself (the $229.88 bill of materials); an assembled kit (about $220 to $299 per the research) | your call; a kit if you would rather not print | Printing needs a printer or a print service and time |
| Q14 | Where does the arms lesson live? | amend RFC-0049 so a lesson can apply to a robot; or give the servo's encoder a sensor page | amend RFC-0049 | The sensor page is a page for something that is not a sensor, and lists the lesson under the wrong catalog |
| Q15 | Add a fifth footer word, "not checked", derived from data, amending UXS-003? | yes; no | yes | Track D4 is dropped; the prose "Not verified" sections remain |
| Q16 | Order against the computer vision session | start now on what it does not own (6.2); or wait for it | start now | Waiting delays the arm work by the length of that session; the Workshop-touching parts wait either way |

**Words.** "The arm" is a manipulator. RFC-0045 also says "arm" for the system under test in an
evaluation; this plan writes "evaluation arm" for that one. "The post's arm" is the arm in the
Instagram posts the research read. "The reviewer" is the robotics lab session, which owns the
shared areas named in [ARM-STEPS.md](ARM-STEPS.md).

**How to read it.** Track A (section 2) says, step by step, what is built, what it needs first and
what needs an RFC, ADR or amendment first; the files, tests and review areas are in ARM-STEPS.md.
Effort is in sessions and is a rough guess (6.3).

## 1. Goal and non-goals

**Goal.** An arm is a robot of the library like the LEGO robots and the duck: described by its
profile and registration, driven in a simulator first through the same core path (bring-up,
placement, gate, runner, Observatory), seen in the same 3D views, and set goals in Mission Control.
Menagerie's models give the simulator an arm without building one. Then a cheap real arm follows
the simulated one, under the lab's rule for real robots. One model gateway, with segments for
vision,
planning and language, gives the lab a single audited route to any model; Gemini Robotics-ER 2 is
its first model, tried in the simulator under rules that make a remote model auditable. What the arm
work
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

## 2. Track A: arms in the simulator, step by step

### 2.1 What the check of 2026-12-25 changed

The research left RFC-0021, RFC-0028, the run format and the Mission Control robot page unread.
They were read now, with the code at `476851fb`. Six findings change the research's fit.

- **F1. Menagerie has the SO-101.** The folder `robotstudio_so101` is Apache-2.0, has 19 STL
  meshes, was added 2025-12-18 and last changed 2026-09-27; `trs_so_arm100` is the SO-100.
  Evidence: `gh api repos/google-deepmind/mujoco_menagerie/contents` at its head `0b8773ab` of
  2026-12-22. *Effect:* the first simulated arm is the SO-101, the arm to be bought; the SO-100
  stand-in is dropped.
- **F2. "No drive" blocks goals, but through an adapter attribute, not the profile.** Mission
  Control refuses a goal run with `409 no_drive` when `getattr(rt.adapter, "drive", True)` is false
  (`core.py` lines 230, 514 and 678), and only `LegoAdapter` sets it, from `body.drive` (`lego.py`
  line 355). The kind-aware check already exists: `capability_refusal` (`goals.py` lines 26 to 35)
  refuses a goal whose kind is not in the navigator's `goal_kinds`. The real coupling is in the
  page: `app.js` lines 250 to 258 disable every `[data-needs-fresh]` control, the drive pad and map
  taps with them, when `driveable` is false. *Effect:* an arm adapter sets no `drive` and declares
  `goal_kinds` of `reach`, `pick` and `place`; `test_no_drive.py` stays unchanged. The page must
  separate "hand-drive" from "takes goals" (step A5). Guardrails matter too: a robot's, a site's
  and a goal's are merged and a run is refused if the robot cannot enforce one (`goals.py` lines
  57 to 60), so a site `max_speed` would refuse every arm run, and the guardrail names are a closed
  tuple in three places (step A8).
- **F3. The simulator kind `mujoco` is shaped around a driven base.** The kinds are
  `pollen-duck-sim`, `mujoco` and `real`; the LEGO robots are one `mujoco` kind with the gate
  program as a parameter (ADR-0040 decision 10). Its truth reader requires a base `pose` and `z`
  (`mujoco.py` lines 95 to 99); its reset check compares `x, y, yaw` (`_at_start`, lines 255 to
  261); `MujocoHost.start` and `GATE_PROGRAMS` (`host.py` lines 70 and 254) and the three tables
  `SETTLE_S`, `POSE_TOL`, `SIMULATES` (`mujoco.py` lines 29 to 33) are keyed by two gate programs;
  its contact source is the footprint circle; its world is a `scene.json` of boxes. A reset is a
  restart of the gate program, so an arm pays a restart per goal. The kind's `gate_is_robot` says
  which socket the referee talks to. The simulator's truth sample already carries joints and
  touches (`truth.py` lines 33 to 43, `truthcopy.py` lines 45 to 56). *Effect:* the arm is most
  likely a third gate program of the `mujoco` kind, and those base-shaped places change for it
  (steps A3 and A9).
- **F4. Joints are already in a run.** They are signals (`joint_<name>`, radians, ADR-0016) and
  Mission Control already carries `status.joints` and a `body` block. What is new is the truth of
  objects (the cube), which the one `/truth/pose` channel cannot hold. *Effect:* no joint channel
  to add (the research said one was needed); one additive channel for object poses (ADR-0034
  decision 3: an optional field needs no new version), in step A9.
- **F5. Few profile blocks are required, but more code assumes a base than the profile says.**
  `footprint`, `plugins`, `control` and `factsheet` are required (with the identity fields;
  `locomotion` too, unless `drive` is `none`); `error_budget`, `looking`, `localisation` are not,
  and the bench rig runs with a `footprint` only. But `NEEDS` ties a `sensors` block to a
  `range_sensing` plugin (`profile.py` line 191, enforced at lines 776 to 778), so a wrist camera
  would demand a range plugin; `reach_m` cannot be `derived` unless a function for it is kept in
  `DERIVED` (`_check_derived`, lines 668 to 700); and the runner's `TruthGuard` and `Evaluator`
  read `footprint.radius_m` and `evaluator.fall_z_m` directly (`guard.py` line 51,
  `evaluator.py` line 36). *Effect:* relaxing works and no new robot type is needed, but the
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
which A1 checks is needed at all (F6). Operator decision Q2.

**The licence check, per model, as a step of A1.** For each model the fetch step reads three things
and a test fails when they disagree: the Menagerie folder's `LICENSE` (its SPDX id is recorded in
the pin file), the upstream's licence (for the SO-101 the open SO-ARM100 repository's, Apache-2.0
by the repository's licence field), and a note in `NOTICE.md` on what was changed (the duck's
`NOTICE.md` is the shape). The duck shows why the upstream is read too: Pollen's models and its
meshes carry different licences. For the SO-101 and the UR5e the meshes' own licences are **not
read** in this plan; A1 reads them before anything is fetched.

### 2.3 The steps

The whole arm work is one batch with one pull request (AGENTS.md section 2; 6.3 below): each step
is a set of commits on one branch, never a pull request of its own. Each step lists what it builds,
what it needs first and its effort is in 6.3; its files, tests and review areas are in
[ARM-STEPS.md](ARM-STEPS.md). Names of RFCs and ADRs are by subject: numbers are taken when they
are written.

#### S0. A throwaway grasp probe, first

- **Built:** nothing that stays. A script in a scratch folder, outside the core path and labelled
  so, fetches the Menagerie SO-101 and tries to lift a 25 mm cube with its gripper in MuJoCo, N
  times. It answers the question every later step stands on and the plan could not answer: can
  this model grasp at all? It writes no run and registers no robot.
- **Needs first:** nothing. It is the operator's go to fetch one public model into a scratch
  folder.

#### A0. Decide and write the RFC (no code)

- **Built:** one RFC, "Arms in the lab", that records the operator's answers Q1 to Q9, given on
  this page (the list "What you decide" at the top), and fixes: the arm in the core model; the
  profile's `manipulator` block and the `manipulation`
  plugin interface; the host's arm gate program; the arm's `arm.*` gate methods; goal kinds
  `reach`, `pick`, `place`; contract 1.13; the objects' truth channel; the arm evaluator.
- **Needs first:** Q1, Q2, Q4, Q5 (the four that block this step). Amendments the RFC names, each
  its own small text: ADR-0035 (a manipulation core, `libs/armcore`, is a second core beside
  `navcore`), ADR-0040
  (the arm gate program), ADR-0007 (objects' truth, additive), RFC-0042 (the reach map's home, if it
  is the Workshop), RFC-0049 (a lesson with no sensor), ADR-0028 (Track B).

#### A1. Fetch and build the arm models

- **Built:** `robots/so101/` with a pin file (the Menagerie commit, the folder, the SPDX id and a
  sha256 for each file), `NOTICE.md`, a converter `from_mjcf.py` that writes `robot.urdf`, meshes
  (not committed) and `fk_fixture.json`, and `make build-robot ROBOT=so101`. The converter is the
  duck's, generalised: the duck, the LEGO robots (`from_ldraw.py`) and the arms are three cases of
  "a description from a model", which is ADR-0031's number. The UR5e follows in A10 on the same
  path.
- **Needs first:** Q2 (the model), Q3 (fetch, not commit). No ADR: it follows the duck's pattern.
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
  - `ik` (`pos_tol_m`, `ori_tol_deg`, damping), and the limits the hand-drive sliders use and the
    default `done_when` of a `reach` goal (`missions/goals.py` lines 18 to 24): rule 1, so they
    come from here, not from code;
  - `reach_m`, whose provenance is `measured` or `chosen`, never `derived` (a `derived` number
    needs a function in `runfile.profile.DERIVED`), and whose `measured` note names the reach
    sweep file (A6) it came from.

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
  wheeled robot rolls on (`profile.py`: `DRIVES` at line 32, the `body` entry of `SCHEMA`).
- **Needs first:** Q4 and the RFC of A0. Adding a block is additive: no profile version, as the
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
  The `arm.*` names reuse the namespace RFC-0003 proposed for the NXT's arm robot. The kind's
  `gate_is_robot` and the host's robot socket decide what serves the referee for the arm; A3 says
  which. The base-shaped places of F3 change for it: the truth reader's `pose` and `z`, the reset
  check, `start`, and the three tables keyed by gate program.
- **STOP.** The gate's STOP sends `robot.stop` and then a zero `robot.move` (`_gate_stop` in
  `robotgate`, `libs/gate/src/robotgate/__init__.py` lines 345 to 361, shared with the duck). A
  robot that declares `drive` none answers `robot.move` with the gate's `no_drive` error (RFC-0042
  B1), so an arm's STOP would log `stop_failed` for the second call (inferred, not run). The
  simplest fix touches nothing shared: the arm gate answers a zero move as a no-op. What STOP does
  to an arm (hold, or torque off) is Q10.
- **Placement, decided before A3.** `runner.place` validates a `start_pose {x, y, yaw}`
  (`navapi.py` lines 529 to 534) and an arm's home is a joint state. Options: the scene gives the
  arm a `home` and the objects' starts and `runner.place` takes the scene alone (it already takes a
  scene without a start pose); or a new place shape. The RFC of A0 chooses.
- **Needs first:** Q5; the ADR-0040 amendment; the placement decision above.

#### A4. The 3D view: joint inspector and gizmo

- **Built:** the Observatory's and Mission Control's body view show the arm from its `robot.urdf`
  (they already draw any robot from its description). New: a pose readout per selected link
  (position, quaternion and roll-pitch-yaw, from `linkPoses`), the joint's axis and limits (the
  description's `joints` already carry `axis`, `lower`, `upper`), and a **gizmo at the tool** that
  drags a target pose. In A4 the gizmo moves a ghost of the arm only (the body has a `ghost` style);
  it commands nothing until A7 gives it IK. The gizmo is three.js's `TransformControls`.
- **Needs first:** Q8 (the operator's approval of the vendored file, as for the other vendored
  code). Collides with the computer vision session in `libs/web` only if it edits `libs/web/viewer`;
  A4 does not (section 6.2). The same inspector work is Track @@Q1.

#### A5. Mission Control: the arm adapter and its goals

- **Built:** `ADAPTERS` (`apps/mission-control/src/mission_control/environments.py`) gains the
  `arm-gate` backend and an `arm` adapter that reads `robot.state`; the robot page shows the tool
  pose beside the joints (`status.tool`, additive). The adapter sets no `drive` attribute and
  declares `goal_kinds` `reach`, `pick`, `place` and the guardrails it can enforce, so the
  existing `capability_refusal` refuses a `point` goal and `core.py`, and `test_no_drive.py`, are
  untouched. The page's freshness code (`app.js` lines 250 to 258) is split: hand-drive (sliders
  for the joints, over the lease) and goals are different controls, and the drive pad and the
  map-tap goal are off for an arm. Site guardrails: a site's `max_speed` would otherwise refuse
  every arm run, so the arm declares which guardrails apply to it. STOP is unchanged and always
  there.
- **Needs first:** A2, A3, Q4.

#### A6. The reach map

- **Built:** `outpost-runner measure reach ROBOT`, beside `measure range` and the other `measure`
  commands: it brings the arm up through the host service, and for each cell of a grid (radius by
  height, and the tool's tilt) it asks IK for a pose and records success and the joint-limit
  margin. It writes a file keyed by the profile's checksum and the model's sha256, so a changed
  profile marks the map stale the way a registration's `verified` goes stale. The file also gives
  `manipulator.reach_m` (a `derived` value, written into the profile by a recorded change, never
  by hand). Cells are sampled with a fixed seed. The post's arm has a map of 102 cells and 25 maps;
  this
  plan copies the idea, not the numbers.
- **Where it is shown** is Q6. Options: (1) a view in the Workshop, as the operator asked, which
  needs an RFC-0042 amendment (the Workshop is the sensors' app and imports `runfile` only, so the
  file is read through `runfile`); (2) a tab on Mission Control's robot page, next to the gizmo
  and the goal form, where a target can be marked reachable or not as it is dragged; (3) the
  Observatory. Recommendation: the runner writes the file in A6, Mission Control shows it first
  (that is where a target is set), and the Workshop shows the sensor-shaped version (Track @@Q3).
- **Needs first:** A7 (IK), Q6. The sweep needs no hardware.

#### A7. Inverse kinematics with mink

- **Built:** `libs/armcore`, the arm's navigator core, robot-neutral like `navcore` (ADR-0035):
  IK with limits through mink, a target pose to a joint path under the profile's `vmax`, and the
  guards. The navigator loads the **arm's own** MJCF (`so101.xml`), never the host's scene file:
  a table and a cube in the model the navigator reads would be the scene (ADR-0022). A test
  holds the loaded model to the arm's bodies only. A second core beside `navcore` is against
  ADR-0035's "one navigator
  for every robot", so A0 amends ADR-0035 first. ADR-0031 says generalise at three cases;
  `libs/armcore` is written for the SO-101 and checked on the UR5e (A10), so it has two. Q7 asks
  whether the operator accepts two, or wants it inside `robots/so101/` until a third.
- **The dependency.** mink 1.5.0 (Apache-2.0, 2026-12-20) needs Python 3.11 or later,
  mujoco 3.10.0 or later (the lab pins exactly 3.10.0) and the package `qpsolvers` with its `daqp`
  extra. The lab's libraries say Python 3.10 or later; the arm's core has its own venv and
  says 3.11; `libs/mujoco` and `libs/runfile`
  do not take mink, so a Pi and a real robot never install it. Alternatives: `ikpy`, pure Python
  and weak on limits and collisions; a small damped-least-squares solver of our own on numpy
  (about a day, no collision avoidance). Recommendation: mink; the operator's approval is
  required (AGENTS.md: no new dependency without approval, and installing is the operator's call).
- **Needs first:** Q7. The gizmo (A4) is wired to IK here: dragging commands nothing until a goal
  is run, so the lease and STOP rules are unchanged.

#### A8. The goal kinds `reach`, `pick`, `place`, and contract 1.13

- **Built:** in `libs/missions/src/missions/goals.py`: `KINDS` gains the three; `_params` takes
  `reach {x, y, z, qw?, qx?, qy?, qz?, frame}` with `frame` `base` or `world`; `pick {point}`
  (a point on a surface the goal names, `surface_z_m`, which a real arm does not know otherwise)
  or later `{object}` resolved by a camera detection (seam 7); `place {point}`; `DEFAULT_DONE_WHEN`
  with the arm's tolerances, from `manipulator.ik` (rule 1; today `_done_when` accepts only
  `within_m`, `facing_deg` and `within_s`). Guardrails the arm can enforce beside `contact`,
  `fall`, `stuck`: `joint_limit`, `table_contact`, `drop_held` and a `keep_out` volume (ADR-0024
  decision 5 refuses a goal needing a guardrail the robot cannot enforce). The guardrail names are
  a closed tuple in three places that a test holds equal: `missions/guardrails.py` lines 19 to 27,
  `runfile/navcontract.py` `GUARDRAILS` and `TRUTH_GUARDRAILS` (lines 37 to 40); and the goal kinds
  likewise, `missions` `KINDS` and `navcontract.GOAL_KINDS` (line 29).
  The navigator contract goes to 1.13, additive: the new kinds in `hello.kinds`, and `goal.status`
  gains `tool` and `grasp`; a new versioned schema file `navigator-api-1.13.json` beside
  `navigator-api-1.12.json` (`CONTRACT.md` line 135). The end states stay: `reached` for
  `reach`; `done` for `pick` and `place` with the result saying what was held or put. Seam 7's
  `camera.detect` result has exactly the keys `kind, x, y, radius, z0, z1, range_m, confidence,
  source` (`runfile.cameracontract`), a ground-plane shape: a pick by label needs that contract
  amended. Missions and the contract are read by the duck, the NXT and the EV3, so AGENTS.md rule
  5 applies: a before and after run on each.
- **Needs first:** Q9a, Q9b and the RFC. The runner contract's 1.10 was "raised with the operator's
  go" (`libs/runner/CONTRACT.md`), so this bump is asked the same way.

#### A9. Pick and place in the simulator, with the truth rule kept

- **Built:** a table and cubes in the arm's scene (the scene file gains an additive `objects`
  list; a scene with none loads as before); an **arm evaluator** and a replacement for
  `TruthGuard` in the runner (its footprint disc against the layout's obstacles would break an arm
  against its own table at tick 0, if a `contact` guardrail is in force). The evaluator reads the
  cube's true pose and answers "placed within X mm of the target" and "held until the end".
  How the cube's truth travels, which is what keeps ADR-0022:
  - the cube's pose rides **the gate's truth port** (`/api/sim/truth`, read-only, token stripped
    from navigators, `remote.py`); the referee counts connections to that port to say the
    navigator read no truth (`truth_connections`, lines 124 to 150, counted by port), so a second
    port for objects would escape the count unless `navapi.py` routes it (lines 167 to 172);
  - the run records it as a new channel: a `CHANNELS` entry (`wire.py` lines 21 to 35), its schema,
    the store's frames column (`store.py` lines 39 and 109), the Observatory's reader and
    `truthcopy`'s pairing (lines 210 to 226). ADR-0034 decision 3 only removes the version bump;
  - the truth sample already carries joints and touches (`truth.py` lines 33 to 43), so only the
    objects are new, and the base-shaped reader of F3 changes.

  What the navigator gets: joints, the tool pose, and what a camera gives. **The camera seam is
  detections, not images** (`camera.py`, lines 1 to 14: the camera server reads the pose truth and
  answers `camera.detect` with detections). An image for a vision model is a new method, and the
  renderer lives on the truth side, in the camera server, never in the navigator. A **grasp** in
  `goal.status` comes from the gripper's position or load, never from MuJoCo contacts, which are
  the truth's.
- **Needs first:** the ADR-0007 amendment; A3 and A8. Rendering a camera on the X3 needs a working
  headless GL: the Observatory's `video/engines/mujoco_engine.py` renders MuJoCo today, which is
  the evidence it can; it was not run for this plan.

#### A10. A second arm, then the real environment

- **Built:** the UR5e from Menagerie on the same path as A1 to A9 (its OBJ visuals should go through
  the
  converter to STL), with a gripper composed from `robotiq_2f85` if its Menagerie model does not
  include one (not checked). It proves `armcore` is robot-neutral and gives the reach sweep a
  second shape. Then the SO-101's `real` entry, which Track C describes.
- **Needs first:** A9 passing for the SO-101; Q2.

## 3. Track B: one model gateway, with Gemini Robotics-ER 2 as its first model

The operator's direction, 2026-12-25: "I want a generic gateway and then segments per capability
inside. Some are vision and some are planning and some are others." Track B is therefore not a
Gemini integration. It is one model gateway for the lab, with Gemini Robotics-ER 2 as the first
model registered in it. Pages and navigators never call a provider.

**Overlap.** [The navigator v2 plan](NAVIGATOR-V2-PLAN.md), Track C (C1 to C3), proposes Gemini
Robotics-ER for the LEGO robots' perception and missions, with the same ADR-0028 amendment. The two
tracks share this gateway and that amendment, and neither builds a client of its own; the
reviewer is asked to reconcile the two plans before B1 starts.

### 3.1 What the first model is (re-read 2026-12-25)

Read on 2026-12-25 from [Google's robotics
overview](https://aistudio.google.com/docs/robotics-overview):

- The model is in preview. Its ids are `gemini-robotics-er-2-preview` (built on Gemini 3.5 Flash)
  and `gemini-robotics-er-2-streaming-preview` (for the Live API). ER 1.6 was deprecated on
  2026-08-31.
- It points at objects, tracks them in video, detects with boxes, plans trajectories, runs code on
  an image and orchestrates tools. A point comes back as JSON `{"point": [y, x], "label": ...}`
  normalised to 0 to 1000.
- Prices per million tokens: free of charge on the free tier, where the page says inputs are used
  to improve Google's products; on the paid tier $1.00 in and $5.00 out through 2026-12-31, then
  $2.00 and $10.00; batch half of those; the page says the paid tier's inputs are not used that
  way. Its privacy notice says the models may collect data from identifiable persons, and asks that
  they be operated in areas without them where practicable. The page leaves robot safety to the
  user.
- **Its documented call is Google's `interactions` endpoint** (`/v1beta/interactions`). The page
  does not mention an OpenAI-compatible route.

### 3.2 What was checked about the route

- **Google's OpenAI-compatible endpoint** (`/v1beta/openai/`, read 2026-12-25 at
  [ai.google.dev/gemini-api/docs/openai](https://ai.google.dev/gemini-api/docs/openai)): its
  examples use other Gemini models, and it does not list the robotics-ER models. Whether ER 2 is
  served there, and whether its point and box output survives, is **unverified**. Testing it needs
  a Gemini key, which this plan does not ask for.
- **OpenRouter's public model list** (read 2026-12-25): 490 models, none named robotics or ER 2.
- **The homelab's LiteLLM gateway.** It exists, serves an OpenAI-compatible API on the mini at
  port 4001, and hands out per-project virtual keys with a model list and a budget
  (`agentic-ai-homelab/docs/recipes/agent-access.md`, section 9, commit `84bd6609`; the operator
  mints them, the `mint-credential` skill covers it). The robot already has one: the key
  `robotics-brain` (models `robot-vlm`, `robot-planner`, `robot-vlm-gemma`; $10 per 30 days;
  proven with an image; a copy on the X3), from RFC-0004. The aliases in the gateway's config file
  (`infra/litellm/config.yaml`, last changed in commit `e67ecf19`) are Qwen3-VL-30B-A3B and Gemma 4
  through OpenRouter, a `vision` and a `vision-cloud` alias, and the vision bake-off's aliases,
  which include Gemini 4 models through OpenRouter. **No alias serves a Gemini Robotics-ER model.**
  The live `/v1/models` needs a key; this plan did not request one, so the live list is not read.
- **So:** ER 2 can join the gateway in one of two ways, which are decision Q11c. Either LiteLLM is
  taught a route to it (its Gemini provider, or a pass-through to the `interactions` endpoint:
  neither tested), or the gateway library carries a small native adapter for it, behind the same
  segment contract, and LiteLLM carries the other models.

### 3.3 The gateway: one library, segments inside

**A library `libs/modelgate`** (package `outpost_modelgate`, standard library only). It is the only
place in the lab that calls a model over a network. Its parts:

| Part | What it does |
| --- | --- |
| Transport | OpenAI-compatible HTTP to the LiteLLM gateway by default (`chat/completions`, an image as a data URL); a native adapter for a model the gateway does not serve |
| Registry | which model is registered to which segment, with its thin adapter: prompt template, output parser, coordinate convention |
| Segments | the typed contracts below; a caller names a segment, never a model or a provider |
| Recorder and cache | every call written down; replay answers from the cache only |
| Limits | a timeout and a budget per segment; any failure becomes the state "no answer" with a reason, never an exception in a control loop |

**The segments** each have a contract that no model's format leaks into:

| Segment | Calls | In | Out |
| --- | --- | --- | --- |
| Vision | `detect`, `point`, `segment` (if a model offers it), `describe` | a frame (image bytes and a frame id) and a request | boxes or points in the frame's pixel coordinates, or text, each with the frame id |
| Planning | `propose` (a trajectory, a grasp, or the steps of a pick and place) | a frame, a task and its constraints | a **proposal**: waypoints or steps in a named frame, marked unchecked |
| Language | `explain` (a run debrief, a lesson's question and answer) | text context and a request | text, marked as model text |

Room is left for more segments: a segment is a contract and a registry entry, nothing else. A
planning proposal is never an order: the robot side checks it (reach map, keep-out, IK
feasibility) and the rules sit behind it, which is ADR-0028 decision 4. Gemini Robotics-ER 2 is
registered to vision and to planning. Qwen3-VL (the gateway's `robot-vlm`), a local model on the
DGX or another cloud model can be registered to the same segments later without a change to a
caller. Its parser turns Gemini's `[y, x]` in 0 to 1000 into pixels and keeps the raw answer.

**Shared by every segment:**

- **Recording.** Each call writes the segment, the model alias, the settings, a hash of the
  request (and of the image), the raw response, the parsed answer, latency, token counts and the
  status into a part file of the calling process, which the runner merges into the run as it does a
  reader's recording (ADR-0022, amended 2026-12-17). No key or header is recorded.
- **Replay.** A run in replay mode answers from the cache keyed by the request's hashes and makes no
  call; a miss is "no answer", not a call. Only a replay run is evaluated or promoted (3.5).
- **Keys and budgets.** One LiteLLM virtual key per segment, with its model list and budget, minted
  by the operator and stored in a mode-600 file, never in the repository. A second key for the
  native ER 2 adapter, if Q11c chooses it, is a Gemini key the operator creates.
- **The key stays out of navigators.** `NOT_INHERITED` (`remote.py` line 116) names four
  variables today; the gateway's key and base URL names join it, and the key is handed only to the
  process that calls the gateway.

**Where it sits under `scripts/check_boundaries.py`.** `ALLOWED` is a whitelist per unit, so a unit
that is not listed may not import `outpost_modelgate`. It imports nothing of the lab
(`ALLOWED["outpost_modelgate"]` is empty, as the sensor reader's is). The units that may import it:
`outpost_workshop` (vision, language), a perception process (below) and the Observatory's server
(language, optional). Not listed, so forbidden: `navcore`, `duck_nav`, `armcore`, `outpost_host`,
Mission Control, the runner. `FORBIDDEN_MODULES` gains `outpost_modelgate` for each navigator unit,
so ADR-0022's rule is also checked at the import table, not only by the process check.

**The navigator's route to a model is a process, not an import.** The arm's pick asks
`camera.detect`
(seam 7) of a **perception process** that imports the gateway and holds the key. From the
navigator it is a sensor on a socket, like the OAK; the navigator opens no network connection and
has no key. A model's answers are then the navigator's inputs, so they are recorded and replayed.
The network egress is the perception process's, and discussing it as a new trust boundary is part
of the ADR's review (3.6).

### 3.4 Where each segment is used first

| Segment | First use | Notes |
| --- | --- | --- |
| Vision | the Workshop's detections view (an overlay labelled with its source), then the arm's pick through the perception process | the Workshop's server calls the gateway, never the browser; pages hold no key and compute nothing (ADR-0005) |
| Planning | the arm's pick and place, simulator only | a proposal checked by the reach map, the keep-out and IK before anything moves |
| Language | the Observatory's debrief, as an optional companion | RFC-0050's debrief is rule-based, each sentence with its evidence; a model paragraph is shown beside it, labelled as model text with its call record, and never inside its claims. Coordinate with that RFC's owner; it is not replaced |

### 3.5 Identity, and the ADR-0028 amendment

ADR-0028 decision 2 names a model by the SHA-256 of its exported files. A remote model has none, and
a preview alias changes under the lab. A name built from a request, `remote@<sha8>`, would be a
name for a call and would not meet decision 2. The amendment therefore says:

1. **Only a cache-replay run can be evaluated or promoted.** The model a run names is the
   **cache's manifest**: the sorted list of (request hash, response hash) the run replays, hashed.
   `remote@<sha8>` is the first eight characters of that hash; the full hash is in the profile's
   `models` block. That is a pinned artefact in decision 2's sense.
2. **A live call is recorded, never named as a model.** It can be shown and compared; it cannot be
   promoted, because the alias it called may not answer the same tomorrow.
3. **Simulator only** (decision 6). The refusal of a learned controller in a `real` variant extends
   to a remote model.
4. **Never the last word** (decision 4): a point or a proposal passes the arm side's checks (reach
   map, surface, keep-out, IK) before anything acts on it.
5. **What `runfile.profile` must change, in four places** (the code was read for this): the `PLUGIN`
   pattern accepts `name@[1-9][0-9]*` only (`remote@<sha8>` fails it, line 196); the `learned@`
   exemption applies to `local_controller` alone (lines 770 to 772); `_check_models` (lines 786 to
   807) ties a name to its hash for `learned@` only; and the real-variant refusal (lines 829 to
   832) names `LEARNED`. A `perception` interface in `INTERFACES` carries the name.

### 3.6 Does it need an ADR

Yes, two decisions, and this plan drafts their points without writing them:

- **A new ADR, "One model gateway, segmented by capability".** Points: (1) one gateway library is
  the only caller of a model, and no page or navigator calls a provider; (2) capabilities are
  segments with model-neutral typed contracts, and a model is registered to segments through a
  thin adapter; (3) every call is recorded in the run and replay is the only evaluable mode; (4)
  keys
  and budgets are the homelab's LiteLLM virtual keys, minted by the operator, one per segment, and
  never in a repository or a navigator's environment; (5) the import table says who may import it;
  (6) a navigator reaches a model only through a perception process; (7) timeouts and "no answer".
- **The ADR-0028 amendment** of 3.5, which the new ADR refers to.
- **Not an amendment of ADR-0022.** The perception process is a sensor the navigator asks, as the
  camera seam is; the truth is untouched. The reviewer is asked whether that reading is right.

### 3.7 Cost, keys and privacy

Cost for the first experiment, as arithmetic on assumed token counts that are **not measured**:
200 frames at about 1,500 input tokens and 300 output tokens is 0.3 M in and 0.06 M out, about $0.6
at the paid prices read on 2026-12-25 and about $1.2 from 2027-01-01. Check it on the first ten
frames. The budget is set per segment on the LiteLLM key (Q11f); a key that reaches its cap stops
the calls, which the gateway turns into "no answer". The free tier uses what is sent to improve
Google's products, so only rendered frames of the simulator go on it. Real frames of the operator's
home go only on the paid tier, if at all, and the robotics page's privacy notice asks to operate
the models away from identifiable persons: Q11b. The keys are the operator's to create and are
handled under the global rules: a mode-600 file, an environment variable to the one process,
never a browser, a run, a log or a commit.

### 3.8 The first experiment, and the steps

The protocol, its three tiers of frames and where it runs are in
[ARM-GEMINI-EXPERIMENT.md](ARM-GEMINI-EXPERIMENT.md). The steps of the track:

| Step | Builds | Needs first | Sessions (rough) |
| --- | --- | --- | --- |
| B1 | `libs/modelgate`: registry, the vision segment, recorder and cache, limits; boundary rows; the profile's four places | Q11a, Q11c, Q12a, Q12b | 2 to 3 |
| B2 | the ER 2 adapter and the experiment command on rendered and recorded frames | B1, the key (Q11b, Q11f) | 1 to 2 |
| B3 | the Workshop's route and the detections view's overlay | B2, the computer vision session landed | 1 to 2 |
| B4 | the perception process behind seam 7, for the arm's pick | B1, A9 | 1 to 2 |
| B5 | the planning segment, checked by the arm side, simulator only | B4, A7 | 1 to 2 |
| B6 | the language segment as the debrief's companion | B1, RFC-0050's owner | 1 |

## 4. Track C: cheap real arms

**Recommendation (Q13a): two SO-101, a leader and a follower, as the first real arm.** The design is
open (Apache-2.0 repository, with URDF and MJCF), Menagerie carries its MJCF (F1), and LeRobot
(Apache-2.0) drives it. The leader is both the demonstration device for a later learned policy and,
for now, a physical gizmo: moving it sets the follower's target.

| Option | Price | Read from | Note |
| --- | --- | --- | --- |
| SO-101 leader and follower, parts | $229.88 (US prices) | the open design repository's bill of materials, read 2026-12-25 ([SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100)) | parts only; the plastic parts are 3D-printed by the buyer; 12 servos, 2 control boards, 2 power supplies, clamps |
| SO-101 follower only | $121.94 | the same, read the same day | enough for scripted pick and place; $108 less |
| SO-101 assembled kit, both arms | about $220 to $299 | the research (Seeed, CNX, retailer listings) | not re-read here; kit and parts prices differ by what is printed and shipped |
| myCobot 280 | $499 to $759 | the research (retailers) | optional, later; its simulator model was not checked |
| Lite 6, PiPER | $2,999 and up; $1,999 and up | the research | not cheap; both are in Menagerie |

"A few" arms, in an order: (1) the SO-101 pair; (2) only if (1) works end to end in the simulator
and then on the desk, a second follower ($122) for a second viewpoint or a handover; (3) a myCobot
280 for a different controller family, after A10 shows the arm path is not the SO-101's. An agent
buys nothing: the order is the operator's.

**What the order needs, all the operator's:** the purchase; the printing and assembly (or an
assembled kit); the supplies (5 V for the 7.4 V servos; the repository's README says the 12 V servo
variant needs
a 12 V supply of 5 A or more); two USB-C cables to
the X3; and permission to open the serial ports on the X3, which this plan does not ask for and
lists as a thing to check. Where it is plugged in: the X3. On 2026-12-24 the operator chose a
Workshop on each machine that
has sensors (the computer vision handover's "Phase 2, option (a)"); the real arm plugs into the X3.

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
  profile's `control.deadman_s`. **What STOP does is Q10.** Torque off drops an SO-101 under
  gravity; holding the present position is safer for the arm and the table. Recommendation: STOP
  holds position and ends the lease; "limp" is a separate action the operator asks for.
- Software limits in the profile sit inside the model's joint ranges by a margin; speeds come from
  the profile's `vmax`.
- The research said the bus servos give position only, so joint torque truth would be missing.
  That is **not verified** and the STS3215 are said to report load, temperature and voltage; the
  first unit settles it, and with it whether ADR-0016's joint anomalies can be raised on this arm.

## 5. Track D: improve the existing lab with what was learned

Track D's items are named D1 to D7; they are not the questions Q1 to Q16. Each item is tied to a
post or to the research, says what the lab already has, and what is new.
Items D1 and D4 are cheap and independent of arms; D3 and D5 are medium; D6 and D7 wait on other
tracks.

**D1. The link and joint inspector, for the robots we have.** *Tie:* post 1 (a URDF viewer with a
link and joint inspector: position, quaternion, roll-pitch-yaw). *Have:*
`libs/web/body/inspector.js`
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
own change. *Needs:* A4's vendored file (Q8). *Effort:* about one session.

**D3. A coverage map for the mobile robots.** *Tie:* post 5 (workspace analysis: a sweep over
cells, a reach map, tilt cones). *Have:* the Observatory draws the current sighting's field of view
on the floor from the belief pose (`apps/observatory/web/three/build.js`), the profile has each
sensor's `range_m`, `fov_deg` and `mount`, and the scene gives the free space the robot's
footprint can pass (`error_budget.terms.min_passage_width_m`). *New:* an offline sweep, the
runner's, that writes for a robot and a scene (a) the **reachable area**: cells the footprint can
reach from the start with its `lethal_m` ring and its minimum passage, and (b) the **sensor's
coverage**: cells a range sensor's cone can see from reachable poses, and the blind zones. Drawn as
an overlay on the Observatory's map and on Mission Control's. Named "coverage" and not "reach",
since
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
the footer. *Effort:* about one session. *Needs:* Q15, the operator's, since UXS-003 is the shared
design.

**D5. A robot-neutral replay check.** *Tie:* post 5's RUNS REPLAY. *Have:* the Observatory replays a
run visually; `robots/duck/src/duck/replay.py` re-runs the duck's perception code on a recorded
run and says `REPLAY PASS` when nothing the navigator derived differs from the log (ADR-0014);
RFC-0051 compares two evaluations. *New:* the same check for any robot's navigator through the
runner, and for the arm: re-run IK on the recorded tool targets and compare the joint targets. It
finds a decision that depended on something the run did not record. *First step:* look whether
`navcore` already has one: `replay` appears in six `navcore` files and in the runner and none was
read to see if it is a command. *Effort:* about two sessions. Lower value than D1 to D4.

**D6. Gemini pointing in the Workshop's detections view.** Part of Track B's experiment ([the
protocol](ARM-GEMINI-EXPERIMENT.md)),
after the computer vision session lands the view's last changes.

**D7. An arms lesson, in RFC-0049's style, with charts.** *Tie:* the reach map and the inferred IK
behind post 1. *Have:* lessons are folders under `lessons/` with levels, inputs that come from a
sensor page's facts or the stream, formulas, examples with tolerances, charts from the API
(`:::chart NAME`) and a lint that "prose never types a value". *Gap found:* `lesson.json`'s
`sensors` list must be non-empty (`apps/workshop/src/outpost_workshop/lesson.py`), and a lesson's
inputs come from a **sensor** page. An arms lesson names a robot. Q14's options: (1) amend RFC-0049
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

Each step of Track A says what it needs first, in its own "Needs first" line; none of A0 to A9
needs hardware, and A10 needs it only for the real entry. For the rest:

| Item | Needs a decision first | Needs hardware | Starts now |
| --- | --- | --- | --- |
| A0 (the RFC) | Q1, Q2, Q4, Q5 | no | yes; it carries Q1 to Q9 to you |
| S0 (grasp probe) | none; your go to fetch one public model | no | yes, first |
| B1, B2 (gateway, experiment on rendered frames) | Q11a, Q11c, Q12a, Q12b | no | after A9, or earlier with a plain MuJoCo render; needs the key |
| B3 and the real-frame tiers | Q11a, Q11b | the OAK and the iPhone, recorded | after the operator records |
| C (SO-101 pair) | Q13a, Q13b | yes: purchase, printing or kit, assembly | the operator's |
| Track D1, D4 | Q15 for D4 | no | now |
| Track D2 | Q8 | no | after A4 |
| Track D3 | none beyond AGENTS.md rule 5 | no | now |
| Track D5 | none | no | first the check named in its text |
| Track D7 | Q14 | no | after A6 |

### 6.2 What the computer vision session owns

While that session runs, this plan stays out of `apps/workshop`, `libs/sensor` and
`libs/web/viewer`. A1 to A3, A5 to A9, Track D3 and Track D5 touch none of them. A4 and Track D1,
D2 and D4 touch `libs/web/body`, `libs/web/provenance.js` and the two other apps' body views, not
the viewer. Track B's step B3, Track D6 and Track D7 wait until that session lands, or are
asked of it.

### 6.3 Effort, in sessions, a rough guess

A session is one agent working session. No velocity data backs these; the ranges say how unsure
they are, and review rounds are not included.

| Step | Sessions | Why that much |
| --- | --- | --- |
| A0 RFC | 1 to 2 | the writing is short; the answers to Q1 to Q9 take time |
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
| S0 grasp probe | 0.5 to 1 | one script, one answer |
| Track B, B1 to B6 | 7 to 12 | the table in 3.8; the first experiment is B2 |
| Track C bring-up | 2 to 3 | after the arm arrives: a serial program and a first move |
| Track D | 2 + 1 + 2 + 2 | D3, D4, D5, D7; D1 and D2 are inside A4's sessions |

Total: about 27 to 40 sessions for A to C and Track B, plus about 7 for D, over weeks. The critical
path is A0,
A2, A3, A7, A8, A9.

Pull requests: the operator's rule is one pull request per repo per batch, never one per step.
The arm work is one batch: steps are commits on a branch, pushed without a pull request, and one
session assembles the single pull request when the operator calls the batch done.

## 7. Decisions the operator must make

The questions, their options and the plan's recommendations are the list "What you decide" at the
top of this page, numbered Q1 to Q16. They are the operator's; a recommendation is the plan's. The
answers are recorded in A0's RFC (Q1 to Q10) and in the amendments it names (Q11, Q12, Q14,
Q15), not asked again there. Q13 and Q16 need no document.

## 8. Not verified

- **Nothing was run.** No fetch of a model into the repository, no MuJoCo run, no test, no page. The
  Menagerie facts (folders, licences, mesh formats, dates) were read with `gh api` on 2026-12-25;
  the lab's facts were read in the code at `476851fb`.
- That the Menagerie SO-101 can grasp and lift a small cube in MuJoCo; that its gripper and the
  servos' force suit a 25 mm cube; that the URDF the SO-101's own repository ships has the same
  kinematics as the Menagerie MJCF (A1's fixture test settles it).
- The meshes' own licences for the SO-101 and the UR5e, three.js's `TransformControls.js` header,
  and the paid-tier data terms of the Gemini API.
- **Gemini Robotics-ER 2** (model ids, the 2026-08-31 deprecation, prices, free-tier data use,
  the `[y, x]` 0 to 1000 point format) was re-read on 2026-12-25 from
  [Google's robotics overview](https://aistudio.google.com/docs/robotics-overview). Still not
  known: whether ER 2 is served by Google's OpenAI-compatible endpoint (its page does not list it,
  3.2), whether LiteLLM can route to it, its rate limits, its trajectory output format and its
  image token counts; the cost in 3.7 is arithmetic on assumed counts. The paid tier's full data
  terms were not read.
- **The homelab's LiteLLM** was read from `agentic-ai-homelab` at commit `84bd6609` (its recipe
  and `infra/litellm/config.yaml`), read-only. The live gateway's model list was not read (it
  needs a key), and no call was made.
- **That the grasp probe S0 succeeds**, and everything that stands on it.
- The posts, the post's arm's identity and stack (the research could not open the posts).
- The prices of kits and of the myCobot, Lite 6 and PiPER (read from search snippets by the
  research); the SO-101 bill of materials was read from
  [its repository](https://github.com/TheRobotStudio/SO-ARM100) on 2026-12-25 and is US prices,
  parts only.
- Whether the STS3215 servos report load and temperature, and what LeRobot's calibration writes
  to them.
- That the X3's serial ports are usable without a group or rule the operator would have to add.
- Whether `navcore` already has a replay check (Track @@Q5), whether the Mission Control page has a
  view
  cube, and the five stages' names in `make test-core-path` for a fixed base: each is a first step
  of its item, not read here.
- The sampler's and the runner's code beyond the evaluator's head and the contact source: how many
  places read a base pose from the truth is **not counted**. A3's first task is that count.
- That a headless MuJoCo render works on the X3 for the arm's camera; the Observatory's video engine
  is the evidence that MuJoCo renders in the lab, not that this scene does.
- That a `robot.move` refused with `no_drive` makes the gate log `stop_failed` on an arm's STOP
  (A3): inferred from `_gate_stop` and RFC-0042 B1, not run.
- The effort figures: guesses.
