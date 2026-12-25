# Arms in the lab: the steps' files, tests and review

Status: **proposed, not decided.** The detail behind [the arm plan](ARM-PLAN.md), step by step:
the files each step touches, the tests and gates that cover it, and the shared areas the robotics
lab session reviews. What each step builds, what it needs first and its effort are in the plan.
Written 2026-12-25 against `main` at `e52d3f54` (the code is the same as at `476851fb`, which the
first draft read); nothing here is built. The robotics lab session's code review of the same day
is folded in; each point was checked against the code before it was used.

## S0. A throwaway grasp probe (outside the core path)

- **Files:** none in the repository: a script in the session's scratch folder, fetching the
  Menagerie SO-101 into a temporary folder and using the MuJoCo already installed.
- **Tests and gates:** none. Its output is a number (grasps that lifted a 25 mm cube out of N
  tries) and a note in the plan's section 8. It writes no run and registers nothing.
- **Reviewer:** that it is labelled as outside the core path, and that nothing from it is kept.

## A0. Decide and write the RFC (no code)

- **Files:** `docs/rfc/RFC-NNNN-arms-in-the-lab.md`, `docs/rfc/README.md`, `mkdocs.yml`; an
  amendment to `docs/adr/ADR-0035-a-robot-is-a-type-of-robot.md` (a manipulation core beside
  `navcore`). AGENTS.md's core model is the operator's ground truth: the operator adds or approves
  one line there (Q1).
- **Tests and gates:** `make docs-validate`.
- **Reviewer:** the core model text; ADR-0035 (one navigator for every robot, plugins by
  capability: `libs/armcore` is a second core); ADR-0040 decision 10.

## A1. Fetch and build the arm models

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

- **Files:** `libs/runfile/src/runfile/profile.py`, its tests, `robots/so101/{profile.json,
  registration.json}`, `docs/` reference for the profile, `libs/runfile/CONTRACT.md` if it lists the
  blocks.
- **Tests and gates:** a profile of an arm validates; a profile with `manipulator` but no
  `manipulation` plugin is refused; a wrist camera under `sensors` no longer forces a
  `range_sensing` plugin; `reach_m` carries a kind the schema accepts; no existing profile's
  checksum changes (as B1 of RFC-0042 showed); the MJCF-equals-profile test; `make test-libs`,
  `make check-boundaries`.
- **Reviewer:** `runfile.profile` (read by every app and every navigator): `NEEDS` (line 191,
  enforced at lines 776 to 778), `REQUIRED` (line 366), `DERIVED` (lines 668 to 700), `PLUGIN`
  (line 196); `scripts/check_profile_pages.py`; the registry (`runfile.registry`).

## A3. The arm's gate program and its host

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
  Makefile refuses `ROBOT=bench-rig` by name (line 486) and picks the suite by robot (`SUITE_FILE`,
  line 497), so the arm needs its own branch and suite, not the lifting of a rule about `drive`
  none. Runs under `outpost-host lock`.
- **Reviewer:** `libs/simhost` and `libs/gateserver` (the LEGO robots and the bench rig run on
  them: their tests must pass unchanged); the `Makefile`'s core-path target; ADR-0040 decisions 3
  (placement) and 10; `robotgate` (`libs/gate`, shared with the duck), only if the zero move is
  changed there.

## A4. The 3D view: joint inspector and gizmo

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

- **Files:** `apps/mission-control/src/mission_control/{robots.py,environments.py,<arm adapter>,
  goals.py,web/app.js}`, `apps/mission-control/CONTRACT.md`. `core.py` (lines 230, 514 and 678) and
  `tests/test_no_drive.py` are **not** changed.
- **Tests and gates:** Mission Control's tests reach a simulated robot only through the host
  service (`TESTS_EXTRA["mission_control"]`); `make check-boundaries` fails a test that starts a
  gate
  itself (`scripts/check_test_stacks.py`); `test_no_drive.py` passes unchanged (the bench rig
  still answers `409 no_drive`); a `point` goal on the arm is refused by `capability_refusal`;
  a site `max_speed` guardrail does not refuse an arm run; a page test that the hand-drive pad is
  off and the goal controls on for the arm.
- **Reviewer:** `no_drive` is an adapter attribute (`getattr(rt.adapter, "drive", True)`), set only
  by `LegoAdapter` (`lego.py` line 355), so the arm adapter sets none; `capability_refusal`
  (`goals.py` lines 26 to 35) is the kind-aware check that already exists; `app.js` lines 250 to
  258 tie every `[data-needs-fresh]` control to `driveable`; the Mission Control CONTRACT.

## A6. The reach map

- **Files:** `libs/runner/src/outpost_runner/measure_reach.py`, `cli.py`, a schema in `runfile`,
  the page that shows it, `docs/guides/command-line.md`.
- **Tests and gates:** on a planar two-link arm with known links the sweep's reachable cells equal
  the annulus the formula gives; the result is the same twice (fixed seed); a stale map is
  reported. A comparison before and after for any IK setting (AGENTS.md rule 5) uses the sweep as
  its dataset.
- **Reviewer:** `libs/runner` (`cli.py` is shared); `runfile` (a new file schema, ADR-0034).

## A7. Inverse kinematics with mink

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

- **Files:** `libs/missions/src/missions/{goals.py,guardrails.py}`, `libs/runner/CONTRACT.md`,
  `libs/runfile/src/runfile/navcontract.py` (`GOAL_KINDS` line 29, `GUARDRAILS` and
  `TRUTH_GUARDRAILS` lines 37 to 40), `libs/runfile/src/runfile/schemas/navigator-api-1.12.json`
  (a new `navigator-api-1.13.json`, `CONTRACT.md` line 135), `apps/mission-control/CONTRACT.md`,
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

- **Files:** `libs/mujoco`, `libs/simhost/.../{mujoco.py,truth.py}`, `scenes/arm-table/`,
  `libs/runner/src/outpost_runner/{arm_evaluator.py,navapi.py,guard.py,camera.py,remote.py}`,
  `libs/runfile` (`wire.py` `CHANNELS` lines 21 to 35, the schema, `store.py` frames column at
  lines 39 and 109, `truthcopy.py` pairing at lines 210 to 226), `apps/observatory` (a cube drawn
  from truth, as the robot's truth pose is).
- **Tests and gates:** a navigator that connects to the truth port is caught (the duck's second
  payload `straight.py` is the precedent); the import table; `truth_connections` is 0 in a pick run,
  counted on the truth port the cube's pose is served from (`remote.py` lines 124 to 150 count by
  port); `TruthGuard` is off or replaced for the arm, with a test that the arm against its own table
  does not break a guardrail at tick 0; an old run still opens; a run with objects replays in the
  Observatory; the verdict equals the cube's measured final pose in a test that moves the cube by
  hand; a grasp reported in `goal.status` follows the gripper's position or load, with a test
  where MuJoCo contacts say "held" and the gripper says "open".
- **Reviewer:** `libs/runfile` (the run format, ADR-0007, ADR-0034 decision 3: it removes the
  version bump, not the work of a channel), `libs/runner`, `libs/simhost`, the Observatory's
  three.js builder.

## A10. A second arm, then the real environment

- **Files:** `robots/ur5e/`, `robots/so101/registration.json`.
- **Tests and gates:** the same five stages for each arm; `make test-core-path ROBOT=ur5e
  ENV=mujoco VERIFY=1` writes the registration's `verified` record as for the others.
- **Reviewer:** the verification records (`runfile.registry.states_of`).

## B1 to B6. The model gateway

- **Files:** B1 the library `libs/modelgate` (package `outpost_modelgate`, standard library only:
  registry, the vision segment's contract, the OpenAI-compatible transport, recorder and cache,
  limits) and the `scripts/check_boundaries.py` rows (`ALLOWED["outpost_modelgate"]` empty; the
  units that may import it; `FORBIDDEN_MODULES` for the navigators); the profile's four places
  (below). B2 the ER 2 adapter and a command that runs the experiment on recorded frames. B3 the
  Workshop's server route and the detections view's overlay (`apps/workshop`, after the computer
  vision session lands). B4 a perception process behind seam 7 (`libs/runner/.../camera.py` for
  the new image method on the truth side, `remote.py` `NOT_INHERITED`, which gains the gateway's
  key and base-URL names). B5 the planning segment. B6 the language segment, with the Observatory's
  server calling it, coordinated with RFC-0050.
- **Tests and gates:** a recorded response replays byte for byte and a cache miss in replay mode is
  "no answer", not a call; the parser maps `[y, x]` in 0 to 1000 to pixels (a test with a known
  image size) and keeps the raw answer; no file in a run or a log holds the key; a navigator's
  environment lacks the key's names; a navigator unit that imports `outpost_modelgate` fails
  `make check-boundaries`; a segment's contract has no field of one model's format; a timeout and a
  capped key give "no answer".
- **Reviewer:** `scripts/check_boundaries.py`; `NOT_INHERITED`; the Workshop's contract (egress and
  a
  key are new for that app); RFC-0050 (B6); `runfile.profile` (the `remote@` name, four places:
  `PLUGIN` line 196, the `local_controller` exemption near line 770, `_check_models` lines 786 to
  807, the real-variant refusal lines 829 to 832).

## What the reviewer is asked to read

1. The findings of [the plan's 2.1](ARM-PLAN.md#21-what-the-check-of-2026-12-25-changed): are they
   right about the profile's `NEEDS`, the `mujoco` kind's base-shaped parts, the truth port and
   the evaluator?
2. The shared areas by step: `libs/simhost` and `libs/gateserver` (A3), `libs/runfile` (A2, A8, A9),
   `libs/missions` and the runner contract (A8), `libs/web` (A4, Track D1 and D4), `Makefile`
   (A1, A3), `scripts/check_boundaries.py` (A7, B1), Mission Control's adapters and goal checks
   (A5), the three apps' footer (Track D4).
3. Whether an arm belongs in the core model's line 1 (Q1), whether a manipulation core beside
   `navcore` needs the ADR-0035 amendment (A0, A7), and whether the `mujoco` kind or a new kind is
   the better host (Q5).
4. Whether the amendment of ADR-0028 in the plan's 3.5 leaves a way for a remote model to have the
   last word, or for a key to reach a navigator.
